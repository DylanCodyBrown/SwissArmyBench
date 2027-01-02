"""A repository opened as a workspace (domain/repository.py: the rules). The open workspace's folder is looked
at (off the loop, bounded) for its Databricks bundles, its .sql files and its data model JSON; the Files pane
draws them as groups (project_scope's tree asks `groups`); a .sql file with no `-- connection:` line gets a
connection proposed in one line, saved only on the user's (or the agent's) accept; the data model is opened
in the ERD by itself when the repository holds exactly one, else listed for the user to pick.

  look        the walk (cached a few seconds; again on a project opened and on Refresh)
  listing     {bundles, sql, models, projects, branch, cut}: the agent's repository_scan
  groups      the Files pane's "Databricks bundles" and "Data model" groups
  bundles     the bundles found (services/bundles.py acts on them), each read again when asked by path
  propose     a .sql file's connection proposal (services/sql files' header left as it is)
  accept      the proposal taken: the file's `-- connection:` line written (only when its bytes change)
  model       open: a model file into the ERD (merged); project: a nested workspace opened; save: the ERD's
              model written as a relationship set inside the repository (only when its bytes change)
  opened      a project opened: looked at, the one data model opened by itself
"""

from __future__ import annotations

import asyncio
import posixpath
import threading
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any, Protocol

from swissarmybench.domain import bundles as bundle_rules
from swissarmybench.domain import connections as connection_rules
from swissarmybench.domain import project_paths
from swissarmybench.domain import repository as rules
from swissarmybench.domain.blades import Blade
from swissarmybench.domain.relationships import Model, read_set, write_set
from swissarmybench.services.bundles import databricks_rows
from swissarmybench.services.workspace import NotFound, Refused, Workspace

FRESH_SECONDS = 3.0


class Files(Protocol):
    """adapters/repository.py RepositoryFiles."""

    def names(self, folder: str) -> list[str]: ...

    def head(self, folder: str) -> str | None: ...

    def walk(self, folder: str) -> tuple[list[tuple[str, str]], bool]: ...

    def read(self, folder: str, relative: str) -> str: ...

    def write(self, folder: str, relative: str, text: str) -> bool: ...


class YamlFiles(Protocol):
    """adapters/bundles.py BundleFiles."""

    def read(self, path: str) -> tuple[str, Any, str | None]: ...


class Models(Protocol):
    """services/relationships.py's current model."""

    model: Model

    async def apply(self, model: Model, who: str) -> dict[str, Any]: ...


class Repository:
    def __init__(
        self,
        ws: Workspace,
        files: Files,
        yaml_files: YamlFiles,
        folder: Callable[[], str | None],
        known: Callable[[], list[dict[str, Any]]],
        models: Models,
        open_project: Callable[[dict[str, Any], str], Awaitable[Any]],
        touched: Callable[[str, str], Awaitable[Any]],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ws = ws
        self._files = files
        self._yaml = yaml_files
        self._folder = folder
        self._known = known
        self._models = models
        self._open_project = open_project
        self._touched = touched
        self._clock = clock
        self._lock = threading.Lock()
        self._seen: dict[str, Any] = {}  # folder, at, found, cut, bundles

    # ===== look =====

    def where(self) -> str:
        """The open workspace's folder (refused in one sentence when none is open)."""
        return self._where()

    def _where(self) -> str:
        folder = self._folder()
        if not folder:
            raise Refused("Open a workspace (a repository's folder) first: its folder is what is looked at.")
        return str(folder).replace("\\", "/").rstrip("/")

    def look(self, again: bool = False) -> dict[str, Any]:
        """The walk, kept a few seconds (blocking: called off the loop)."""
        folder = self._where()
        with self._lock:
            seen = self._seen
            if (
                not again
                and seen.get("folder") == folder
                and self._clock() - seen.get("at", 0) < FRESH_SECONDS
            ):
                return seen
            found, cut = self._files.walk(folder)
            bundles = [self._bundle(folder, path, found) for path, kind in found if kind == "bundle"]
            self._seen = {
                "folder": folder,
                "at": self._clock(),
                "found": found,
                "cut": cut,
                "bundles": bundles,
            }
            return self._seen

    def _bundle(self, folder: str, path: str, found: list[tuple[str, str]]) -> bundle_rules.Bundle:
        text, document, error = self._yaml.read(f"{folder}/{path}")
        if error is not None:
            return bundle_rules.read(
                None, path, problems=[{"severity": "error", "message": error, "line": 1}]
            )
        yaml_files = [p for p, kind in found if kind in ("yaml", "bundle")]
        included: dict[str, Any] = {}
        for name in rules.included(path, bundle_rules.include_patterns(document), yaml_files):
            _, more, _ = self._yaml.read(f"{folder}/{name}")
            included[name] = more
        return bundle_rules.read(document, path, included, bundle_rules.problems(document, text))

    def bundles(self, again: bool = False) -> list[bundle_rules.Bundle]:
        return list(self.look(again)["bundles"])

    def bundle(self, path: Any) -> tuple[str, bundle_rules.Bundle]:
        """One bundle, read again now: (the project's folder, the bundle), by its databricks.yml's path."""
        folder = self._where()
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Name the bundle by its databricks.yml's path: path.")
        relative = _inside(path, folder) if path.strip() not in (".", "./") else ""
        if relative is None:
            raise Refused(f"{path} is not inside the open workspace.")
        if posixpath.basename(relative) != bundle_rules.FILE:
            relative = posixpath.join(relative, bundle_rules.FILE) if relative else bundle_rules.FILE
        seen = self.look(again=True)
        if (relative, "bundle") not in seen["found"]:
            raise NotFound(f"There is no bundle at {relative}.")
        return folder, next(b for b in seen["bundles"] if b.path == relative)

    def _model_files(self, seen: Mapping[str, Any]) -> list[rules.ModelFile]:
        return [rules.model_file(p, k) for p, k in seen["found"] if k in ("project", "model", "set")]

    def listing(self) -> dict[str, Any]:
        """{folder, repository, branch, bundles, sql, models, projects, cut}: every bundle (targets,
        resources, the files they use, problems), .sql file and data model file the look found."""
        folder = self._where()
        seen = self.look(again=True)
        names = self._files.names(folder)
        repository = rules.is_repository(names)
        files = self._model_files(seen)
        return {
            "folder": folder,
            "repository": repository,
            "branch": rules.branch_of(self._files.head(folder)) if repository else None,
            "bundles": [b.to_json() for b in seen["bundles"]],
            "sql": [p for p, k in seen["found"] if k == "sql"],
            "models": [f.to_json() for f in rules.models_of(files)],
            "projects": [f.to_json() for f in files if f.kind == "project"],
            "cut": seen["cut"],
        }

    def groups(self, groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The Files pane's groups (blocking; project_scope's tree is off the loop) with Databricks bundles
        and Data model after them, and each .sql file with no `-- connection:` line its proposal: its line
        says why (or asks), its actions Use <connection> (the file written only on that click)."""
        if not self._folder():
            return groups
        try:
            seen = self.look()
        except OSError:
            return groups
        known = rules.known_of(self._known())
        folder = seen["folder"]
        for group in groups:
            if group.get("kind") != "sql":
                continue
            for item in group["files"][: rules.MAX_PROPOSED]:
                try:
                    text = self._files.read(folder, item["path"])
                except OSError:
                    continue
                item.update(rules.proposal_entry(rules.propose(item["path"], text, seen["bundles"], known)))
        out = [rules.bundle_group(seen["bundles"]), rules.model_group(self._model_files(seen))]
        return groups + [g for g in out if g is not None]

    # ===== a .sql file's connection =====

    def _sql(self, path: Any) -> tuple[str, str, str]:
        folder = self._where()
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Name the .sql file: path.")
        relative = _inside(path, folder)
        if relative is None or not relative.lower().endswith(".sql"):
            raise Refused(f"{path} is not a .sql file of the open workspace.")
        try:
            return folder, relative, self._files.read(folder, relative)
        except OSError:
            raise NotFound(f"{relative} is not there.") from None

    def propose(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path}: the connection proposed for a .sql file (blocking: off the loop)."""
        path = body.get("path") if isinstance(body, dict) else body
        _, relative, text = self._sql(path)
        known = rules.known_of(self._known())
        return rules.propose(relative, text, self.bundles(), known)

    async def accept(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path, connection}: the file's `-- connection:` line written (only when its bytes change)."""
        if not isinstance(body, dict) or not isinstance(body.get("connection"), str):
            raise ValueError('Send {"path": the .sql file, "connection": a saved connection\'s name}.')
        folder, relative, text = await asyncio.to_thread(self._sql, body.get("path"))
        names = [str(r["name"]) for r in self._known()]
        try:
            new = rules.accepted(text, body["connection"], names)
        except ValueError as error:
            raise Refused(str(error)) from None
        written = await asyncio.to_thread(self._files.write, folder, relative, new)
        if written:
            await self._touched(f"{folder}/{relative}", who)
        self.ws.audit.write(who, "sql_connection_accepted", relative, connection=body["connection"])
        words = f"{relative} runs on {body['connection']} now."
        return {"path": relative, "connection": body["connection"], "written": written, "words": words}

    # ===== the data model =====

    async def model(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{action: open | project | save, path}: a model file opened in the ERD, a nested workspace opened,
        or the ERD's model saved as a relationship set inside the repository."""
        if not isinstance(body, dict):
            raise ValueError('Send {"action": "open" | "project" | "save", "path"}.')
        action, path = body.get("action"), body.get("path")
        folder = self._where()
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Name the file: path (relative to the repository).")
        relative = _inside(path, folder)
        if relative is None:
            raise Refused(f"{path} is not inside the open workspace.")
        if action == "open":
            try:
                text = await asyncio.to_thread(self._files.read, folder, relative)
                model = read_set(text)
            except OSError:
                raise NotFound(f"{relative} is not there.") from None
            except ValueError as error:
                raise Refused(f"{relative}: {error}") from None
            changed = await self._models.apply(model, who)
            count = len(model.relationships)
            words = f"Opened {relative} in the ERD ({count} relationship{'' if count == 1 else 's'})."
            return {"opened": relative, "relationships": count, "words": words} | {
                "changed": changed.get("changed")
            }
        if action == "project":
            project = (
                posixpath.dirname(posixpath.dirname(relative))
                if relative.endswith("project.json")
                else relative
            )
            await self._open_project({"path": f"{folder}/{project}" if project else folder}, who)
            return {
                "opened_project": project or ".",
                "words": f"Opened {project or 'the top'} as the workspace.",
            }
        if action == "save":
            if not relative.endswith(rules.SET_SUFFIX):
                raise Refused(f"A relationship set's file ends with {rules.SET_SUFFIX}: {relative} does not.")
            written = await asyncio.to_thread(
                self._files.write, folder, relative, write_set(self._models.model)
            )
            if written:
                await self._touched(f"{folder}/{relative}", who)
            self.ws.audit.write(who, "relationship_set_saved", relative)
            said = (
                f"Saved the ERD's model to {relative}."
                if written
                else f"{relative} already holds the ERD's model."
            )
            return {"saved": relative, "written": written, "words": said}
        raise ValueError("action is open, project or save.")

    async def opened(self, folder: str, extra: Mapping[str, Any]) -> None:
        """A project opened: looked at; the repository's one data model (none loaded with the project, one
        model file or relationship set found) opened in the ERD by itself."""
        try:
            seen = await asyncio.to_thread(self.look, True)
        except (OSError, Refused):
            return
        models = rules.models_of(self._model_files(seen))
        if len(models) != 1 or self._models.model.relationships:
            return
        only = models[0]
        if only.kind == "model" and only.project == "":
            return  # the project's own: its open read it
        try:
            await self.model({"action": "open", "path": only.path}, "app")
        except (Refused, NotFound, ValueError):
            return


def _inside(path: str, folder: str) -> str | None:
    """A path inside the folder, relative to it (a whole one, or one already relative); None: outside."""
    relative = project_paths.relative_in(path, folder)
    if relative is None:
        given = path.replace("\\", "/")
        if given.startswith("/") or ":" in given:
            return None
        relative = given
    relative = posixpath.normpath(relative)
    return None if relative.startswith("..") or relative == "." else relative


def known_rows(
    blades: Iterable[Blade],
    tables: Iterable[tuple[Any, Any]],
    lookup: Callable[[str], str | None],
) -> list[dict[str, Any]]:
    """Every saved connection as a proposal reads it: its name and starter, a Databricks one's host and HTTP
    path, and the tables its shared catalog knows (catalog.schema.table, schema.table, table)."""
    saved = [b for b in blades if connection_rules.is_connection(b.kind, b.template)]
    places = {r["name"]: r for r in databricks_rows(saved, lookup)}
    known: dict[str, set[str]] = {}
    for catalog, table in tables:
        known.setdefault(str(catalog.connection).casefold(), set()).update(
            rules.table_keys(table.database, table.schema, table.name)
        )
    return [
        {
            "name": b.name,
            "template": b.template or "",
            "host": places.get(b.name, {}).get("host", ""),
            "http_path": places.get(b.name, {}).get("http_path", ""),
            "tables": sorted(known.get(b.name.casefold(), set())),
        }
        for b in saved
    ]
