"""A repository opened as a workspace (the owner, 2027-01-01: "I should be able to open a repo as a workspace
in sab and then it detect and let me explore asset packages and .sql files. I should be able to open files
it can autodetect connections for me to run that query"; then "we should store everything in the repo
related to the data model json as we already do and autodetect them"). Pure rules: the caller walks the
folder and reads the files; nothing here touches the disk.

  1. Walk      what the look keeps (databricks.yml, .sql files, the data model's JSON: a project's
               .sab/project.json and .sab/model.json at any depth, every *.relationships.json) and what it
               skips (.git, .venv, node_modules, caches, what .gitignore ignores), its caps
  2. Groups    the Files pane's "Databricks bundles" (each bundle, its targets, jobs and pipelines, the files
               they use) and "Data model" groups, as the Files pane draws any group
  3. Propose   a .sql file with no `-- connection:` line gets a connection proposed, never saved by itself:
               (a) the bundle that uses it: its target's workspace host and the SQL task's warehouse matched
               to
               a saved Databricks connection's server and HTTP path; (b) the tables the query names (sqlglot)
               matched against each saved connection's known catalog (catalog.schema.table; `[Conn].table`
               names one outright); (c) else the connections listed to pick from. Several good ones: ranked,
               none chosen
"""

from __future__ import annotations

import fnmatch
import posixpath
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from swissarmybench.domain import bundles as bundle_rules
from swissarmybench.domain import sql_files

# ===== 1. Walk =====

SKIP_FOLDERS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".idea",
        ".vscode",
        "dist",
        "build",
        ".databricks",
        "site-packages",
        ".ipynb_checkpoints",
    }
)
SAB_FILES: frozenset[str] = frozenset({".sab/project.json", ".sab/model.json"})
SET_SUFFIX = ".relationships.json"
MAX_DEPTH = 8
MAX_FILES = 20_000  # entries looked at, at most
MAX_FOUND = 2_000  # files kept, at most
MAX_SECONDS = 5.0


def is_repository(names: Iterable[str]) -> bool:
    """A folder that is a Git repository: a .git folder (or, in a worktree, a .git file) at its top. Its
    .git/HEAD may be read as text; git is never run."""
    return ".git" in set(names)


def branch_of(head: str | None) -> str | None:
    """The branch .git/HEAD names (`ref: refs/heads/main`), or None (a detached head, no file)."""
    found = re.match(r"ref:\s*refs/heads/(\S+)", head or "")
    return found.group(1) if found else None


def ignore_patterns(text: str | None) -> list[str]:
    """.gitignore's plain patterns (comments, blank lines and negations left out: a look, not Git)."""
    out: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "!")):
            out.append(line)
    return out


def ignored(relative: str, patterns: Sequence[str], folder: bool = False) -> bool:
    """Whether .gitignore's patterns leave this path out (a name anywhere, a path from the top, a folder/)."""
    name = posixpath.basename(relative)
    for pattern in patterns:
        only_folder = pattern.endswith("/")
        bare = pattern.strip("/")
        if only_folder and not folder:
            continue
        if "/" in bare:
            if fnmatch.fnmatch(relative, bare) or relative.startswith(bare + "/"):
                return True
        elif fnmatch.fnmatch(name, bare):
            return True
    return False


def skip_folder(relative: str, name: str, patterns: Sequence[str]) -> bool:
    if name in SKIP_FOLDERS or (name.startswith(".") and name != ".sab"):
        return True
    return ignored(relative, patterns, folder=True)


def wanted(relative: str) -> str | None:
    """What kind of file the look keeps: bundle, sql, project, model, set; None for the rest."""
    lowered = relative.lower()
    name = posixpath.basename(lowered)
    if name == bundle_rules.FILE:
        return "bundle"
    if name.endswith(".sql"):
        return "sql"
    if lowered.endswith(".sab/project.json"):
        return "project"
    if lowered.endswith(".sab/model.json"):
        return "model"
    if name.endswith(SET_SUFFIX):
        return "set"
    if name.endswith((".yml", ".yaml")) and "/.sab/" not in f"/{lowered}":
        return "yaml"  # a bundle's include: may name it
    return None


def included(root: str, patterns: Sequence[str], yaml_files: Iterable[str]) -> list[str]:
    """The YAML files a bundle's include: patterns name (relative to its databricks.yml's folder)."""
    folder = posixpath.dirname(root)
    out: list[str] = []
    for path in sorted(yaml_files):
        inside = posixpath.relpath(path, folder) if folder else path
        if inside.startswith("../") or path == root:
            continue
        if any(fnmatch.fnmatch(inside, p.lstrip("./")) for p in patterns):
            out.append(path)
    return out


# ===== 2. Groups =====

BUNDLES_GROUP = "bundles"
MODEL_GROUP = "datamodel"


def _entry(path: str, text: str = "", actions: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "path": path,
        "name": posixpath.basename(path),
        "folder": posixpath.dirname(path),
    }
    if text:
        entry["text"] = text
    if actions:
        entry["actions"] = list(actions)
    return entry


def bundle_actions(bundle: bundle_rules.Bundle) -> list[dict[str, Any]]:
    """The actions the Files pane offers on a bundle, as data: each a route the server answers and its body
    (the server asks first where it must: a Destroy, a Deploy to production, the agent's every one)."""
    out: list[dict[str, Any]] = []
    for target in bundle.targets:
        for action in ("validate", "deploy", "summary", "destroy"):
            body = {"path": bundle.path, "action": action, "target": target.name}
            item: dict[str, Any] = {
                "id": f"bundle:{action}:{target.name}",
                "label": f"{bundle_rules.ACTION_WORDS[action]} {target.name}",
                "post": "/bundles/do",
                "body": body,
            }
            out.append(item)
        for resource in bundle.resources:
            if resource.kind in bundle_rules.RUNNABLE:
                out.append(
                    {
                        "id": f"bundle:run:{target.name}:{resource.key}",
                        "label": f"Run {resource.key} on {target.name}",
                        "post": "/bundles/do",
                        "body": {
                            "path": bundle.path,
                            "action": "run",
                            "target": target.name,
                            "resource": resource.key,
                        },
                    }
                )
    return out


def bundle_group(bundles: Sequence[bundle_rules.Bundle]) -> dict[str, Any] | None:
    """The Files pane's "Databricks bundles": each databricks.yml (its targets and resources in its line, its
    actions), then the files its jobs and pipelines use, each under it."""
    files: list[dict[str, Any]] = []
    for bundle in sorted(bundles, key=lambda b: b.path.casefold()):
        targets = (
            ", ".join(t.name + (f" ({t.mode})" if t.mode else "") for t in bundle.targets) or "no targets"
        )
        jobs = [r.key for r in bundle.resources if r.kind == "jobs"]
        pipelines = [r.key for r in bundle.resources if r.kind == "pipelines"]
        said = [f"{bundle.name}: targets {targets}"]
        if jobs:
            said.append(f"jobs {', '.join(jobs)}")
        if pipelines:
            said.append(f"pipelines {', '.join(pipelines)}")
        errors = [p for p in bundle.problems if p.get("severity") == "error"]
        if errors:
            said.append(f"{len(errors)} problem{'' if len(errors) == 1 else 's'}")
        files.append(_entry(bundle.path, "; ".join(said), bundle_actions(bundle)))
        for include in bundle.includes:
            files.append(_entry(include, f"included by {bundle.name}"))
        for resource in bundle.resources:
            for used in resource.files:
                files.append(_entry(used, f"{resource.kind[:-1]} {resource.key} of {bundle.name}"))
    if not files:
        return None
    return {"id": BUNDLES_GROUP, "name": "Databricks bundles", "files": files, "kind": "bundle"}


@dataclass(frozen=True)
class ModelFile:
    path: str  # relative to the repository
    kind: str  # project, model, set
    project: str = ""  # the project folder it belongs to ("" the repository's top)

    def words(self) -> str:
        where = self.project or "the repository's top"
        return {
            "project": f"the saved state of a workspace at {where}",
            "model": f"the data model of the workspace at {where}",
            "set": "a relationship set",
        }[self.kind]

    def to_json(self) -> dict[str, Any]:
        return {"path": self.path, "kind": self.kind, "project": self.project, "words": self.words()}


def model_file(path: str, kind: str) -> ModelFile:
    project = posixpath.dirname(posixpath.dirname(path)) if kind in ("project", "model") else ""
    return ModelFile(path, kind, project)


def models_of(files: Iterable[ModelFile]) -> list[ModelFile]:
    """The files that hold a data model to open in the ERD: each project's .sab/model.json and every
    relationship set, in order."""
    return sorted((f for f in files if f.kind in ("model", "set")), key=lambda f: f.path.casefold())


def model_group(files: Sequence[ModelFile]) -> dict[str, Any] | None:
    entries = []
    for found in sorted(files, key=lambda f: (f.kind != "project", f.path.casefold())):
        actions = []
        if found.kind in ("model", "set"):
            actions.append(
                {
                    "id": f"model:open:{found.path}",
                    "label": "Open in the ERD",
                    "post": "/repository/model",
                    "body": {"action": "open", "path": found.path},
                }
            )
        elif found.project:
            actions.append(
                {
                    "id": f"project:open:{found.project}",
                    "label": "Open as the workspace",
                    "post": "/repository/model",
                    "body": {"action": "project", "path": found.path},
                }
            )
        entries.append(_entry(found.path, found.words(), actions))
    if not entries:
        return None
    return {"id": MODEL_GROUP, "name": "Data model", "files": entries, "kind": "structure"}


# ===== 3. Propose a connection for a .sql file =====


@dataclass(frozen=True)
class Known:
    """A saved connection as a proposal reads it: its name, starter, and (Databricks) host and HTTP path."""

    name: str
    template: str = ""
    host: str = ""
    http_path: str = ""
    tables: frozenset[str] = field(default_factory=frozenset)  # catalog.schema.table, schema.table, table

    @property
    def warehouse(self) -> str:
        found = re.search(r"/warehouses/([^/?\s]+)", self.http_path or "")
        return found.group(1) if found else ""


def table_keys(database: str, schema: str, name: str) -> set[str]:
    """Every way a query may name this table: catalog.schema.table, schema.table, table (lowercased)."""
    parts = [p.casefold() for p in (database, schema, name) if p]
    return {".".join(parts[i:]) for i in range(len(parts))}


def named_tables(sql: str, dialect: str | None = "databricks") -> tuple[list[str], list[str]]:
    """The tables a query names (catalog.schema.table as written, lowercased; CTE names left out) and the
    connections it names outright (`[Conn].table`, the app's own way)."""
    outright = sorted({m.strip() for m in re.findall(r"\[([^\]]+)\]\s*\.", sql)})
    text = re.sub(r"\[([^\]]+)\]\s*\.", "sab_named_connection.", sql)
    names: list[str] = []
    try:
        trees = sqlglot.parse(text, read=dialect)
    except (SqlglotError, ValueError):
        return [], outright
    for tree in trees:
        if tree is None:
            continue
        ctes = {c.alias_or_name.casefold() for c in tree.find_all(exp.CTE)}
        for table in tree.find_all(exp.Table):
            parts = [p for p in (table.catalog, table.db, table.name) if p]
            key = ".".join(parts).casefold()
            if key and key not in ctes and key not in names and not key.startswith("sab_named_connection"):
                names.append(key)
    return names, outright


def _host(value: str) -> str:
    return re.sub(r"^https?://", "", (value or "").strip()).rstrip("/").casefold()


def _by_bundle(
    path: str, bundles: Sequence[bundle_rules.Bundle], known: Sequence[Known]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for bundle in bundles:
        for resource in bundle.resources:
            if path not in resource.files:
                continue
            for target in bundle.targets:
                host = _host(bundle.host_of(target))
                if not host:
                    continue
                for one in known:
                    if _host(one.host) != host:
                        continue
                    same_warehouse = bool(one.warehouse) and one.warehouse in resource.warehouses
                    short = host if len(host) <= 40 else host[:37] + "…"
                    why = (
                        f"Chosen because the bundle {bundle.name}'s {target.name} target runs on {short}"
                        + (f" and its SQL warehouse {one.warehouse}." if same_warehouse else ".")
                    )
                    score = 100 + (20 if same_warehouse else 0) + (5 if target.default else 0)
                    out.append({"connection": one.name, "why": why, "score": score, "by": "bundle"})
    return out


def _by_tables(names: Sequence[str], known: Sequence[Known]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not names:
        return out
    for one in known:
        hits = [n for n in names if n in one.tables]
        if not hits:
            continue
        shown = ", ".join(hits[:3]) + (f" and {len(hits) - 3} more" if len(hits) > 3 else "")
        if len(hits) == len(names):
            why = f"Chosen because {one.name}'s catalog has every table the query names: {shown}."
        else:
            why = f"{one.name}'s catalog has {len(hits)} of the {len(names)} tables the query names: {shown}."
        score = 50 + round(40 * len(hits) / len(names)) + min(len(hits), 5)
        out.append({"connection": one.name, "why": why, "score": score, "by": "tables"})
    return out


def propose(
    path: str,
    sql: str,
    bundles: Sequence[bundle_rules.Bundle],
    known: Sequence[Known],
    dialect: str | None = "databricks",
) -> dict[str, Any]:
    """The proposal for a .sql file (path relative to the repository): {current, proposals: ranked, each
    {connection, why, score, by}, chosen: the one clear first (never saved by itself), ask: the words when
    none is clear, connections: every name to pick from}."""
    current = sql_files.connection_of(sql)
    names, outright = named_tables(sql, dialect)
    ranked: dict[str, dict[str, Any]] = {}
    lower = {k.name.casefold(): k for k in known}
    for name in outright:
        if name.casefold() in lower:
            one = lower[name.casefold()]
            ranked[one.name] = {
                "connection": one.name,
                "why": f"Chosen because the query names [{one.name}].",
                "score": 200,
                "by": "named",
            }
    for found in _by_bundle(path, bundles, known) + _by_tables(names, known):
        was = ranked.get(found["connection"])
        if was is None or found["score"] > was["score"]:
            ranked[found["connection"]] = found
    proposals = sorted(ranked.values(), key=lambda p: (-p["score"], p["connection"].casefold()))
    top = proposals[0] if proposals else None
    clear = top is not None and (len(proposals) == 1 or proposals[1]["score"] < top["score"])
    answer: dict[str, Any] = {
        "path": path,
        "current": current,
        "tables": names,
        "proposals": proposals,
        "chosen": top["connection"] if clear and top else None,
        "connections": sorted((k.name for k in known), key=str.casefold),
    }
    if current:
        answer["words"] = f"{path} runs on {current} (its -- connection: line)."
    elif top is None:
        answer["ask"] = (
            "No saved connection matches this query: pick one to run it on, or leave it on DuckDB over "
            "the open tables."
        )
    elif not clear:
        answer["ask"] = f"{len(proposals)} connections match equally: pick the one to run it on."
    else:
        answer["words"] = top["why"]
    return answer


MAX_PROPOSED = 200  # .sql files given a proposal in the Files pane, at most (the agent asks for any)


def proposal_entry(proposal: Mapping[str, Any]) -> dict[str, Any]:
    """A .sql file's line and actions in the Files pane: nothing when it names its connection; else why (or
    the question) and Use <connection> for each of the best three, the chosen one first."""
    if proposal.get("current"):
        return {}
    text = str(proposal.get("words") or proposal.get("ask") or "")
    actions = [
        {
            "id": f"sql:use:{p['connection']}",
            "label": f"Use {p['connection']}",
            "post": "/repository/sql/accept",
            "body": {"path": proposal["path"], "connection": p["connection"]},
        }
        for p in list(proposal.get("proposals") or [])[:3]
    ]
    return {"text": text, "actions": actions} if text or actions else {}


def accepted(text: str, connection: str, names: Iterable[str]) -> str:
    """The file's text with its `-- connection:` line naming `connection` (one that is saved), as the
    dropdown beside Run file writes it."""
    known = {n.casefold(): n for n in names}
    if connection.casefold() not in known:
        raise ValueError(
            f"{connection} is not a saved connection: pick one of {', '.join(sorted(known.values()))}."
        )
    return sql_files.with_connection(text, known[connection.casefold()])


def known_of(rows: Iterable[Mapping[str, Any]]) -> list[Known]:
    return [
        Known(
            str(r["name"]),
            str(r.get("template") or ""),
            str(r.get("host") or ""),
            str(r.get("http_path") or ""),
            frozenset(r.get("tables") or ()),
        )
        for r in rows
    ]
