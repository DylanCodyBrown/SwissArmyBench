"""Releases (the owner, 2026-11-28: "I think we should approach git as a version release control. Where you point
the app at git and the git page becomes a way to bump versions only not track progress"; chosen: "Releases only",
"Snapshot, tag, notes", "Open as a copy"; then "Essentially we can treat the file share as a checked out branch.
And we need to know when rebase is needed", and "Web should auto pull to detect changes and releases"). The rules
are domain/releases.py's; GitHub's web API does the work (adapters/github.py) through the sign-in and links of
services/sync.py. No Git on this computer.

  status    the open project: its repository (or none), its base (the release it was last released from or rebased
            onto), its released versions newest first with what changed since the one before, the changes since
            the base, behind (a newer release: what it changed, which of those you changed too), the next numbers
  check     the look by itself (as a project opens, a window comes to the front, every 10 minutes; never more than
            once a minute; only signed in and with the switch on): one conditional read of the Releases (an ETag:
            an unchanged answer costs nothing); a new one said once, `releases_changed` to the pages. It never
            writes the project
  connect   the open project pointed at one of the user's repositories, a new private one, or none (the link in
            sync.json; no file moves); the agent's on Allow
  release   the project as it is: its version and base written into .sab/project.json, then one commit "Release
            1.3.0: <notes>" of every file that goes, the tag v1.3.0, a GitHub Release with the notes, the branch
            moved fast-forward only; refused while behind ("Rebase onto 1.4.0 first"), while a conflict waits, or
            when a file looks like it holds a secret; the agent's on Allow
  rebase    the newer release's changes into the folder, file by file (taken, kept, merged, conflict beside the
            file); each file it touches keeps the bytes it had as a version (the project guard's .sab/versions/:
            every write goes through the atomic writer, the guard's looks held meanwhile, so none is said as
            changed outside the app), and only what the guard does not keep (.sab/, builds/, a data file, a file
            over 5 MB) is copied into .sab/backup/<date>/; both pinned (.sab/pinned.json) until the next release,
            never pruned meanwhile; a dry run writes nothing; someone else with the project open (presence, never
            this app's own file) is asked about first; the base is then the newer
  resolve   a conflict: Take theirs or Keep mine
  diff      a file's two sides: a release against the one before, the base against here, yours against theirs
  open      a released version as a read-only copy (the state folder's releases/), opened as the project
  copy      a released version written as a new project in the projects folder, opened; never over the working one
  mark      the footer's dot: behind, or the unreleased changes (no GitHub asked)
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import Any, Protocol

from swissarmybench.services import background
from swissarmybench.services.workspace import Conflict, NotFound, Refused
from swissarmybench_git.domain import releases as words
from swissarmybench_git.domain import sync as rules
from swissarmybench_git.services.sync import GitHubSync, _sync

MAX_BLOB_CACHE: int = 64 * 1024 * 1024  # blobs kept in memory for line counts and diffs (they never change)
CHECK_SECONDS: float = 60.0  # the look by itself, never more often than once a minute
EVERY_SECONDS: float = 600.0  # and every 10 minutes while the app is open
SWITCH: str = "check_releases"  # sync.json's switch: Check for new releases (on by default)


class Projects(Protocol):
    """The open project (the base's services/sab_projects.py, through Seams)."""

    def setting(self, key: str) -> Any: ...

    async def set_setting(self, key: str, value: Any, who: str = "user") -> dict[str, Any]: ...

    async def open(self, body: Any, who: str = "user") -> dict[str, Any]: ...

    def projects_folder(self) -> str | None: ...


class Folders(Protocol):
    """adapters/releases.py ReleaseFolders."""

    def copy_place(self, project: str, version: str) -> str: ...

    def project_place(self, projects_folder: str, name: str) -> str: ...

    def exists(self, folder: str) -> bool: ...

    def is_copy(self, folder: str) -> bool: ...

    def write(self, folder: str, files: Mapping[str, bytes], fresh: bool) -> None: ...

    def mark(self, folder: str, fields: Mapping[str, Any], drop: tuple[str, ...] = ()) -> None: ...

    def backup(self, folder: str, paths: list[str], day: str) -> str: ...

    def present(self, folder: str, fresh_seconds: float = 120.0) -> list[str]: ...


class Guard(Protocol):
    """The base's project guard (services/hooks.py GuardSeam)."""

    def keeps(self, folder: str, rel: str) -> bool: ...

    def held(self) -> AbstractContextManager[None]: ...

    def pinned(self, folder: str, rebase: str, backup: str | None) -> AbstractContextManager[None]: ...

    def unpin(self, folder: str) -> bool: ...


class History(Protocol):
    """The base's project history (services/hooks.py HistorySeam)."""

    def released(self, version: str, notes: str, who: str = "user", github: str = "") -> dict[str, Any]: ...

    def draft(self) -> str: ...


def _name(folder: str) -> str:
    return folder.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


class Releases:
    def __init__(
        self,
        sync: GitHubSync,
        folders: Folders,
        projects: Projects,
        project: Callable[[], str | None],
        web: str,
        today: Callable[[], str],
        others: Callable[[str], list[str]] | None = None,
        guard: Guard | None = None,
        history: History | None = None,
    ) -> None:
        self._sync = sync
        self._folders = folders
        self._projects = projects
        self._project = project
        self._web = web.rstrip("/")
        self._today = today
        self._others = others or folders.present  # who else has the project open (the base's presence)
        self._guard = guard  # the base's project guard: it keeps each written file's version
        self._history = history  # the base's project history: every release recorded there (2026-12-02)
        self._listed: dict[str, list[dict[str, Any]]] = {}  # repository -> its releases, as last read
        self._etags: dict[str, list[str]] = {}  # repository -> the Releases answer's ETag
        self._checked: dict[str, float] = {}  # repository -> when the look by itself last asked
        self._blobs: dict[str, bytes] = {}
        self._blob_bytes = 0
        self._also = tuple(words.left_out())
        self._loop: Any = None

    # ===== the open project and its link =====

    def _folder(self) -> str | None:
        raw = self._project()
        return str(self._sync._files.full(raw)) if raw else None

    def area_state(self) -> dict[str, Any]:
        """The rail's Releases (the owner, 2026-11-29: "Show when relevant"): shown while the open project is
        connected to a repository (or is a released version's copy); an open project not connected offers
        Connect to releases (Home's project card, the palette). No GitHub asked."""
        folder = self._folder()
        if folder is None:
            return {"shown": False}
        if self._link(folder) is not None or self._copy_of(folder) is not None:
            return {"shown": True}
        return {"shown": False, "action": {"title": "Connect to releases", "to": "x-scm"}}

    def _need_folder(self) -> str:
        folder = self._folder()
        if not folder:
            raise rules.SyncError("Open a project first: its releases are its own.")
        return folder

    def _copy_of(self, folder: str) -> dict[str, Any] | None:
        found = self._sync._links.read().get("copies")
        held = found.get(folder) if isinstance(found, dict) else None
        return dict(held) if isinstance(held, dict) and self._folders.is_copy(folder) else None

    def _link(self, folder: str) -> rules.Link | None:
        link = self._sync._link(folder)
        return link if link is not None and link.mode == "release" else None

    def _working(self) -> tuple[str, rules.Link]:
        """The project releases are made for (a copy's own working project) and its link."""
        folder = self._need_folder()
        copy = self._copy_of(folder)
        if copy is not None:
            folder = str(copy["project"])
        link = self._link(folder)
        if link is None:
            raise rules.SyncError("Connect the project to a GitHub repository first: the Releases page.")
        return folder, link

    def _own(self, doing: str) -> tuple[str, rules.Link]:
        """The open working project (not a copy) and its link, for what writes it or GitHub."""
        folder = self._need_folder()
        if self._copy_of(folder) is not None:
            raise Refused(f"This is a read-only copy of a release: open the working project to {doing}.")
        link = self._link(folder)
        if link is None:
            raise rules.SyncError("Connect the project to a GitHub repository first.")
        return folder, link

    async def _allow(self, who: str, action: str, detail: str, otherwise: str) -> None:
        await self._sync._approvals.allowed(
            who, subject="GitHub", action=action, detail=detail, otherwise=otherwise
        )

    async def _said(self, extra: dict[str, Any] | None = None) -> None:
        await self._sync._changed()
        await self._sync.ws.live.broadcast({"type": "releases_changed"} | (extra or {}))

    # ===== the switch =====

    def checking(self) -> bool:
        return self._sync._links.read().get(SWITCH) is not False

    async def set_checking(self, on: bool, who: str = "user") -> None:
        if on == self.checking():
            return
        await self._allow(
            who,
            "check for new releases" if on else "stop checking for new releases",
            f"Turn Check for new releases {'on' if on else 'off'}.",
            "the switch was not changed",
        )
        data = self._sync._links.read()
        data[SWITCH] = on
        self._sync._links.write(data)
        self._sync.ws.audit.write(who, "releases_check", None, on=on)
        await self._said()

    # ===== reading GitHub =====

    def _blob(self, client: Any, repository: str, sha: str) -> bytes:
        held = self._blobs.get(sha)
        if held is not None:
            return held
        data: bytes = _sync(lambda: client.blob(repository, sha))
        if self._blob_bytes + len(data) <= MAX_BLOB_CACHE:
            self._blobs[sha] = data
            self._blob_bytes += len(data)
        return data

    def _tree_files(self, client: Any, repository: str, commit: str | None) -> dict[str, tuple[str, int]]:
        if not commit:
            return {}
        tree = _sync(lambda: client.tree(repository, client.tree_of(repository, commit)))
        return {p: (sha, size) for p, (sha, size, _m) in tree.items() if rules.safe_path(p)}

    def _counts(self, client: Any, repository: str, was: Any, now: Any) -> tuple[int, int] | None:
        sides: list[bytes | None] = []
        for side in (was, now):
            if side is None:
                sides.append(None)
            elif isinstance(side, tuple):
                if side[1] > words.MAX_COUNTED_BYTES:
                    return None
                sides.append(self._blob(client, repository, side[0]))
            else:
                sides.append(side)  # here: the bytes themselves
        return words.line_counts(sides[0], sides[1])

    def _rows(
        self, client: Any, repository: str, before: Mapping[str, tuple[str, int]], after: Mapping[str, Any]
    ) -> list[dict[str, Any]]:
        """What changed between two versions' files (path -> (sha, size); here, path -> its bytes or (sha, size))."""
        shas_before = {p: s for p, (s, _z) in before.items()}
        shas_after = {p: (v[0] if isinstance(v, tuple) else rules.blob_sha(v)) for p, v in after.items()}
        out = []
        for n, (path, change) in enumerate(words.changed_files(shas_before, shas_after)):
            counts = None
            if client is not None and n < words.MAX_COUNTED:
                counts = self._counts(client, repository, before.get(path), after.get(path))
            out.append(words.change_row(path, change, counts))
        return out

    def _list(self, client: Any, repository: str, notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The releases (tags that are versions with a GitHub Release, newest first) and what each changed."""
        tags = _sync(lambda: client.tags(repository))
        said = {r["tag"]: r for r in notes if not r["draft"]}
        found = sorted(
            ((v, tag, sha) for tag, sha in tags.items() if (v := words.parse(tag)) and tag in said and sha),
            reverse=True,
        )[: words.MAX_LISTED + 1]
        trees = [self._tree_files(client, repository, sha) for _v, _t, sha in found]
        rows: list[dict[str, Any]] = []
        for i, (version, tag, sha) in enumerate(found[: words.MAX_LISTED]):
            since = str(found[i + 1][0]) if i + 1 < len(found) else None
            changes = self._rows(client, repository, trees[i + 1] if i + 1 < len(trees) else {}, trees[i])
            one = said[tag]
            rows.append(
                {
                    "version": str(version),
                    "tag": tag,
                    "commit": sha,
                    "date": one["date"],
                    "who": one["who"],
                    "notes": one["notes"],
                    "url": one["url"] or f"{self._web}/{repository}/releases/tag/{tag}",
                    "since": since,
                    "files": changes,
                    "words": f"{rules.plural(len(changes), 'file')} changed since {since}"
                    if since
                    else f"The first release: {rules.plural(len(changes), 'file')}",
                }
            )
        return rows

    def _look(
        self, token: str, folder: str, link: rules.Link, notes: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        """GitHub asked: the releases listed, the link's head and latest version brought up to date (never the
        base, never a file of the project)."""
        client = self._sync._client(token)
        if notes is None:
            notes = _sync(lambda: client.releases(link.repository)) or []
        rows = self._list(client, link.repository, notes)
        link.commit = _sync(lambda: client.head(link.repository, link.branch))
        link.version = rows[0]["version"] if rows else None
        self._sync._save(folder, link)
        self._listed[link.repository] = rows
        return rows

    def _rows_of(self, token: str | None, folder: str, link: rules.Link) -> list[dict[str, Any]]:
        rows = self._listed.get(link.repository)
        if rows is None and token:
            rows = self._look(token, folder, link)
        return rows or []

    def _theirs(
        self, client: Any, folder: str, link: rules.Link, rows: list[dict[str, Any]]
    ) -> dict[str, tuple[str, int]]:
        """The latest release's files that would come into the folder (what never goes left out)."""
        ignore = self._sync._files.ignore(folder, self._also)
        latest = next((r for r in rows if r["version"] == link.version), None)
        tree = self._tree_files(client, link.repository, latest["commit"] if latest else None)
        return {p: v for p, v in tree.items() if not ignore.ignored(p)}

    # ===== status =====

    def _unreleased(self, folder: str, link: rules.Link, client: Any | None) -> dict[str, Any]:
        local, large = self._sync._files.files(folder, self._also)
        changed = {p for p, s in local.items() if link.files.get(p) != s}
        after: dict[str, Any] = {
            p: (self._sync._files.read(folder, p) if p in changed and client is not None else (s, 0))
            for p, s in local.items()
        }
        rows = self._rows(client, link.repository, {p: (s, 0) for p, s in link.files.items()}, after)
        return {
            "count": len(rows),
            "files": rows,
            "words": words.changes_words(len(rows), link.base),
            "going": len(local),
            "large": large,
        }

    def _behind(
        self,
        client: Any | None,
        folder: str,
        link: rules.Link,
        rows: list[dict[str, Any]],
        unreleased: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not words.is_behind(link.base, link.version):
            return None
        out: dict[str, Any] = {
            "version": link.version,
            "base": link.base,
            "words": words.behind_words(str(link.version), unreleased["count"]),
            "line": words.REBASE_LINE,
            "conflicts": [
                p for p in link.conflicts if self._sync._files.exists(folder, rules.theirs_path(p))
            ],
        }
        if client is not None:
            theirs = self._theirs(client, folder, link, rows)
            base = {p: (s, 0) for p, s in link.files.items()}
            changed = self._rows(client, link.repository, base, theirs)
            yours = {r["path"] for r in unreleased["files"]}
            out |= {"files": changed, "overlap": sorted(r["path"] for r in changed if r["path"] in yours)}
        return out

    def _base(self, token: str | None) -> dict[str, Any]:
        return {
            "signed_in": bool(token),
            "account": self._sync._account() if token else None,
            "device": bool(self._sync._client_id),
            "token_steps": list(rules.TOKEN_STEPS),
            "left_out": list(words.LEFT_OUT_WORDS),
            "checking": self.checking(),
        }

    async def status(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        """{"remote"?: ask GitHub now; "check"?: true or false, the switch (the agent's on Allow)}: the Releases
        page's whole picture."""
        body = body if isinstance(body, dict) else {}
        if isinstance(body.get("check"), bool):
            await self.set_checking(body["check"], who)
        token = self._sync._token.get()
        out = self._base(token)
        folder = self._folder()
        if not folder:
            return out | {"project": None}
        copy = self._copy_of(folder)
        working = str(copy["project"]) if copy else folder
        out |= {"project": {"name": _name(working), "folder": working}, "copy": copy}
        if copy is not None:
            return out | {"connected": self._link(working) is not None}
        link = self._link(folder)
        if link is None:
            return out | {"connected": False} | self._local()

        def gather() -> dict[str, Any]:
            error = ""
            try:
                if token and (body.get("remote") or link.repository not in self._listed):
                    self._look(token, folder, link)
                rows = self._rows_of(token, folder, link)
            except Exception as failed:  # GitHub not reached: the last look, and why
                error, rows = str(failed)[:300], self._listed.get(link.repository) or []
            client = self._sync._client(token) if token and not error else None
            unreleased = self._unreleased(folder, link, client)
            behind = self._behind(client, folder, link, rows, unreleased)
            latest = words.parse(link.version)
            return {
                "connected": True,
                "repository": link.repository,
                "branch": link.branch,
                "url": f"{self._web}/{link.repository}",
                "version": link.version,
                "base": link.base,
                "recorded": self._projects.setting("version"),
                "next": words.next_versions(latest),
                "default": words.default_bump(latest),
                "first": latest is None,
                "releases": rows,
                "unreleased": unreleased,
                "behind": behind,
                "conflicts": [
                    p for p in link.conflicts if self._sync._files.exists(folder, rules.theirs_path(p))
                ],
                "top": behind["words"] if behind else unreleased["words"],
                "error": error,
            }

        return out | await asyncio.to_thread(gather)

    def _local(self) -> dict[str, Any]:
        """A project not connected releases here (the owner, 2026-12-02: "Yes, local releases too"): its
        recorded version, the next numbers, the notes to start from."""
        latest = words.parse(self._projects.setting("version"))
        return {
            "local": True,
            "version": str(latest) if latest else None,
            "recorded": self._projects.setting("version"),
            "next": words.next_versions(latest),
            "default": words.default_bump(latest),
            "first": latest is None,
            "draft": self._history.draft() if self._history is not None else "",
            "releases": [],
            "conflicts": [],
        }

    async def mark(self, who: str = "user") -> dict[str, Any] | None:
        """The footer's dot: behind (a newer release than yours), else the unreleased changes; GitHub not asked."""
        folder = self._folder()
        link = self._link(folder) if folder else None
        if folder is None or link is None:
            return None
        if words.is_behind(link.base, link.version):
            return {"state": "behind", "words": f"● Behind {link.version}: rebase", "name": _name(folder)}
        local, _large = await asyncio.to_thread(self._sync._files.files, folder, self._also)
        count = len(words.changed_files(link.files, local))
        if not count:
            return None
        return {"state": "changes", "words": f"● {count} unreleased", "name": _name(folder)}

    # ===== the look by itself =====

    def soon(self, reason: str) -> None:
        """A look started off the caller (a project opened, a window to the front); its own rules decide."""
        try:
            background.keep(self.check(reason), f"releases: the look ({reason})")
        except RuntimeError:  # no running loop (a test's thread): nothing to look at
            pass

    def every(self) -> None:
        """The look every 10 minutes, started once while the app runs."""
        if self._loop is None:
            self._loop = background.keep(self._every(), "releases: every 10 minutes")

    async def _every(self) -> None:
        while True:
            await asyncio.sleep(EVERY_SECONDS)
            await self.check("timer")

    async def stop(self) -> None:
        if self._loop is not None:
            self._loop.cancel()
            self._loop = None

    async def check(self, reason: str = "asked") -> dict[str, Any]:
        """One look: the Releases asked once (conditionally), only signed in, with the switch on, a project open
        and connected, and not in the last minute. A new release is said once. Nothing of the project written."""
        token = self._sync._token.get()
        folder = self._folder()
        link = self._link(folder) if folder else None
        if not token or not self.checking() or folder is None or link is None or self._copy_of(folder):
            return {"looked": False}
        now = self._sync._now()
        if now - self._checked.get(link.repository, -CHECK_SECONDS) < CHECK_SECONDS:
            return {"looked": False, "recent": True}
        self._checked[link.repository] = now

        def look() -> dict[str, Any] | None:
            client = self._sync._client(token)
            etag = self._etags.setdefault(link.repository, [])
            notes = client.releases(link.repository, etag)
            if notes is None:
                return None
            before = link.version
            rows = self._look(token, folder, link, notes)
            newest = rows[0] if rows else None
            if newest is None or (newest["version"] == before and before is not None):
                return {"new": None}
            fresh = words.is_behind(link.base, newest["version"]) and newest["version"] != link.announced
            if fresh:
                link.announced = newest["version"]
                self._sync._save(folder, link)
            return {"new": newest if fresh else None}

        try:
            found = await asyncio.to_thread(look)
        except Exception as error:  # GitHub not reached: tried again on the next moment
            return {"looked": True, "error": str(error)[:300]}
        if found is None:
            return {"looked": True, "changed": False}
        new = found["new"]
        extra: dict[str, Any] = {}
        if new is not None:
            extra = {
                "text": words.new_release_words(new["who"], new["version"], new["notes"]),
                "version": new["version"],
                "actions": [
                    {"label": "See what changed", "to": f"x-scm?version={new['version']}"},
                    {"label": "Open as a copy", "to": f"x-scm?open={new['version']}"},
                ],
            }
            await self._sync.ws.live.broadcast({"type": "action_notice"} | extra)
        await self._said({"new": extra.get("version")} if extra else None)
        return {"looked": True, "changed": True, "new": extra.get("version"), "reason": reason}

    # ===== connect =====

    async def connect(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"repository": owner/name} or {"create": a new private repository's name, "owner"?, "private"?} or
        {"repository": null}: the open project pointed at it (or at none). No file moves."""
        if not isinstance(body, dict):
            raise rules.SyncError(
                'Send {"repository": owner/name}, {"create": name} or {"repository": null}.'
            )
        folder = self._need_folder()
        if self._copy_of(folder) is not None:
            raise Refused("This is a read-only copy of a release: connect the working project instead.")
        name = _name(folder)
        if not body.get("create") and not body.get("repository"):
            if self._link(folder) is not None:
                self._sync._save(folder, None)
                self._sync.ws.audit.write(who, "releases_connect", None, connected=False)
                await self._said()
            return {"connected": False}
        token = self._sync._signed_in()
        create = str(body.get("create") or "").strip()
        repository = "" if create else rules.check_repository(body.get("repository"))
        if create:
            rules.check_repository(f"owner/{create}")
        what = f"a new private repository {create}" if create else repository
        await self._allow(
            who,
            "connect the project",
            f"Point {name} at {what} for its releases.",
            "the project was not connected",
        )
        recorded = self._projects.setting("base")

        def link_it() -> dict[str, Any]:
            client = self._sync._client(token)
            repo = repository
            if create:
                owner = str(body.get("owner") or "") or None
                account = self._sync._account()
                private = body.get("private") is not False
                made = _sync(
                    lambda: client.create_repository(
                        None if owner in (None, account) else owner, create, private
                    )
                )
                repo = str(made["repository"])
            branch = _sync(lambda: client.default_branch(repo))
            link = rules.Link(repo, branch, None, {}, [], [], "release")
            self._listed.pop(repo, None)
            self._etags.pop(repo, None)
            rows = self._look(token, folder, link)
            # The base: the release this project says it is (its .sab/project.json `base`), when GitHub has it.
            row = next((r for r in rows if r["version"] == recorded), None)
            if row is not None:
                ignore = self._sync._files.ignore(folder, self._also)
                tree = self._tree_files(client, repo, row["commit"])
                link.base = row["version"]
                link.files = {p: s for p, (s, _z) in tree.items() if not ignore.ignored(p)}
            link.announced = link.version
            self._sync._save(folder, link)
            return {
                "connected": True,
                "repository": repo,
                "made": bool(create),
                "releases": len(rows),
                "base": link.base,
            }

        async with self._sync._lock:
            done = await asyncio.to_thread(link_it)
        self._sync.ws.audit.write(who, "releases_connect", None, connected=True, made=done["made"])
        await self._said()
        return done

    # ===== release =====

    async def release(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"bump": patch | minor | major, "notes"}: the project as it is, released as the next version."""
        if not isinstance(body, dict):
            raise rules.SyncError('Send {"bump": "patch", "notes": "What changed"}.')
        folder = self._need_folder()
        if self._copy_of(folder) is None and self._link(folder) is None:
            return await self._release_here(folder, body, who)
        folder, link = self._own("release")
        notes = words.check_notes(body.get("notes"))
        if words.is_behind(link.base, link.version):
            raise Conflict(words.behind_refusal(str(link.version)))
        bump, version = words.check_bump(body.get("bump"), words.parse(link.version))
        token = self._sync._signed_in()
        await self._allow(
            who,
            "release a version",
            f"Release {_name(folder)} {version} to {link.repository} ({bump}): {notes}",
            "nothing was released",
        )
        async with self._sync._lock:
            await asyncio.to_thread(self._moved, token, folder, link)
            was = (self._projects.setting("version"), self._projects.setting("base"))
            await self._projects.set_setting("version", str(version), who)
            await self._projects.set_setting("base", str(version), who)
            try:
                done = await asyncio.to_thread(self._release, token, folder, link, version, notes)
            except BaseException:
                await self._projects.set_setting("version", was[0], who)
                await self._projects.set_setting("base", was[1], who)
                raise
        if self._guard is not None:  # a rebase's pinned versions age out like any other from now
            with contextlib.suppress(OSError):
                self._guard.unpin(folder)
        self._sync.ws.audit.write(who, "releases_release", None, version=str(version), files=done["files"])
        if self._history is not None:  # the history's release: the changes since the one before are its own
            await asyncio.to_thread(
                self._history.released, str(version), notes, who, str(done.get("url") or "")
            )
        await self._said()
        return done | {"bump": bump}

    async def _release_here(self, folder: str, body: dict[str, Any], who: str) -> dict[str, Any]:
        """A release of a project not connected to GitHub: its version in .sab/project.json and the history's
        record; nothing leaves the computer. The agent's on Allow."""
        notes = words.check_notes(body.get("notes"))
        bump, version = words.check_bump(body.get("bump"), words.parse(self._projects.setting("version")))
        await self._sync._approvals.allowed(
            who,
            subject="History",
            action="release a version",
            detail=f"Release {_name(folder)} {version} here ({bump}): {notes}",
            otherwise="nothing was released",
        )
        await self._projects.set_setting("version", str(version), who)
        if self._history is not None:
            await asyncio.to_thread(self._history.released, str(version), notes, who)
        if self._guard is not None:
            with contextlib.suppress(OSError):
                self._guard.unpin(folder)
        self._sync.ws.audit.write(who, "releases_release", None, version=str(version), files=0)
        await self._said()
        return {
            "version": str(version),
            "bump": bump,
            "local": True,
            "words": f"Released {version} here: the history's Unreleased changes are its own now.",
        }

    def _moved(self, token: str, folder: str, link: rules.Link) -> None:
        """Refused while behind, after GitHub is asked again (someone released since the page looked), and while a
        rebase's conflict waits."""
        waiting = [p for p in link.conflicts if self._sync._files.exists(folder, rules.theirs_path(p))]
        if waiting:
            raise Conflict(
                f"{rules.plural(len(waiting), 'conflict')} to resolve first: Take theirs or Keep mine "
                f"({', '.join(waiting[:5])})."
            )
        self._look(token, folder, link)
        if words.is_behind(link.base, link.version):
            raise Conflict(words.behind_refusal(str(link.version)))

    def _release(
        self, token: str, folder: str, link: rules.Link, version: words.Version, notes: str
    ) -> dict[str, Any]:
        client = self._sync._client(token)
        repo = link.repository
        local, large = self._sync._files.files(folder, self._also)
        if not local:
            raise words.ReleaseError("The project has no file to release.")
        head = _sync(lambda: client.head(repo, link.branch))
        if head is None:
            raise words.ReleaseError(f"{repo} has no commit yet: add a README on GitHub first.")
        there = _sync(lambda: client.tree(repo, client.tree_of(repo, head)))
        known = {s for s, _z, _m in there.values()}
        secrets = [v for v in [*self._sync._known(), self._sync._token.get() or ""] if v]
        datas: dict[str, bytes] = {}
        for path, sha in local.items():
            if sha in known:
                continue
            data = self._sync._files.read(folder, path)
            why = rules.secret_in(data.decode("utf-8", errors="ignore"), secrets)
            if why:
                raise words.ReleaseError(
                    f"Not released: {path} looks like it holds {why}. Take it out (a connection names where its "
                    "password comes from) and release again."
                )
            datas[path] = data
        modes = {p: m for p, (_s, _z, m) in there.items()}
        entries = []
        for path, sha in sorted(local.items()):
            if path in datas:
                sha = _sync(lambda d=datas[path]: client.create_blob(repo, d))  # type: ignore[misc]
            entries.append({"path": path, "mode": modes.get(path, "100644"), "type": "blob", "sha": sha})
        tree = _sync(lambda: client.create_tree(repo, None, entries))
        commit = _sync(lambda: client.create_commit(repo, words.message(version, notes), tree, head))
        try:
            client.move_ref(repo, link.branch, commit)
        except Exception as error:
            if getattr(error, "status", None) == 422:
                raise Conflict(
                    "GitHub moved while releasing: nothing was released. Look again, then release."
                ) from None
            raise rules.SyncError(str(error)) from None
        try:
            client.create_tag(repo, version.tag, commit)
            url = client.create_release(repo, version.tag, str(version), notes)
        except Exception as error:
            raise Conflict(
                f"The commit went to {repo}, but its tag or Release did not ({str(error)[:200]}): look again."
            ) from None
        link.commit = commit
        link.version = link.base = link.announced = str(version)
        link.files = dict(local)
        self._sync._save(folder, link)
        self._listed.pop(repo, None)
        return {
            "version": str(version),
            "tag": version.tag,
            "commit": commit,
            "url": url or f"{self._web}/{repo}/releases/tag/{version.tag}",
            "files": len(local),
            "large": large,
            "words": words.release_words(version, repo, len(local)),
        }

    # ===== rebase =====

    def _plan(
        self, token: str, folder: str, link: rules.Link
    ) -> tuple[list[rules.Step], dict[str, bytes | None], dict[str, str], list[str]]:
        """The rebase's steps (base -> the newer release, against here), each merge worked out, theirs' files,
        and the files only you changed."""
        client = self._sync._client(token)
        rows = self._rows_of(token, folder, link)
        theirs = {p: s for p, (s, _z) in self._theirs(client, folder, link, rows).items()}
        local, _large = self._sync._files.files(folder, self._also)
        steps = rules.pull_plan(link.files, local, theirs)
        merged: dict[str, bytes | None] = {}
        for step in steps:
            if step.action == "merge" and step.theirs:
                was = link.files.get(step.path)
                original = self._blob(client, link.repository, was) if was else None
                merged[step.path] = rules.merge3(
                    original,
                    self._sync._files.read(folder, step.path),
                    self._blob(client, link.repository, step.theirs),
                )
        stepped = {s.path for s in steps}
        yours = [p for p, s in local.items() if link.files.get(p) != s and p not in stepped]
        yours += [p for p in link.files if p not in local and p not in stepped]
        return steps, merged, theirs, yours

    async def rebase(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"dry_run"?: the plan only, nothing written; "anyway"?: rebase though someone else has the project open}:
        the newer release's changes brought into the open project's folder; the base is then that release."""
        body = body if isinstance(body, dict) else {}
        folder, link = self._own("rebase")
        token = self._sync._signed_in()
        dry = bool(body.get("dry_run"))
        locking = self._sync.ws.locks.held("Rebasing the project onto the newer release…", who=who)
        async with self._sync._lock, contextlib.nullcontext() if dry else locking:
            await asyncio.to_thread(self._look, token, folder, link)
            if not words.is_behind(link.base, link.version):
                return {
                    "rebased": False,
                    "words": f"Up to date with {link.version or 'GitHub'}: nothing to rebase",
                }
            target = str(link.version)
            steps, merged, theirs, yours = await asyncio.to_thread(self._plan, token, folder, link)
            rows = words.rebase_rows(steps, merged, yours)
            others = await asyncio.to_thread(self._others, folder)
            out: dict[str, Any] = {"version": target, "base": link.base, "files": rows, "others": others}
            if dry:
                return out | {"dry_run": True, "words": words.rebase_words(target, rows, True)}
            if others and not body.get("anyway"):
                raise Conflict(words.others_words(others))
            done = await asyncio.to_thread(self._rebase, token, folder, link, steps, merged, theirs)
            await self._projects.set_setting("version", target, who)
            await self._projects.set_setting("base", target, who)
        self._sync.ws.audit.write(
            who, "releases_rebase", None, version=target, files=len(rows), conflicts=len(done["conflicts"])
        )
        await self._said()
        said = words.rebase_words(target, rows, False, done["versions"], done["backup"])
        return out | done | {"words": said}

    def _rebase(
        self,
        token: str,
        folder: str,
        link: rules.Link,
        steps: list[rules.Step],
        merged: Mapping[str, bytes | None],
        theirs: Mapping[str, str],
    ) -> dict[str, Any]:
        client = self._sync._client(token)
        touched = [
            s.path
            for s in steps
            if s.action in ("take", "delete", "merge") and self._sync._files.exists(folder, s.path)
        ]
        guarded = [p for p in touched if self._guard is not None and self._guard.keeps(folder, p)]
        copied = [p for p in touched if p not in guarded]
        backup = self._folders.backup(folder, copied, self._today()) if copied else None
        with self._held(), self._pinned(folder, str(link.version), backup):
            conflicts = self._write_steps(client, folder, link, steps, merged)
        link.files = dict(theirs)
        link.base = link.announced = link.version
        link.conflicts = sorted(conflicts)
        self._sync._save(folder, link)
        return {"rebased": True, "conflicts": link.conflicts, "backup": backup, "versions": len(guarded)}

    def _held(self) -> AbstractContextManager[None]:
        return self._guard.held() if self._guard is not None else contextlib.nullcontext()

    def _pinned(self, folder: str, rebase: str, backup: str | None) -> AbstractContextManager[None]:
        """The rebase's versions (and its backup) pinned until the next release (the owner, 2026-11-29)."""
        if self._guard is None:
            return contextlib.nullcontext()
        return self._guard.pinned(folder, rebase, backup)

    def _write_steps(
        self,
        client: Any,
        folder: str,
        link: rules.Link,
        steps: list[rules.Step],
        merged: Mapping[str, bytes | None],
    ) -> list[str]:
        conflicts: list[str] = []
        for step in steps:
            path = step.path
            if step.action in ("take", "restore") and step.theirs:
                self._sync._files.write(folder, path, self._blob(client, link.repository, step.theirs))
            elif step.action == "delete":
                self._sync._files.remove(folder, path)
            elif step.action == "merge" and step.theirs:
                together = merged.get(path)
                if together is None:
                    self._sync._files.write(
                        folder, rules.theirs_path(path), self._blob(client, link.repository, step.theirs)
                    )
                    conflicts.append(path)
                else:
                    self._sync._files.write(folder, path, together)
        return conflicts

    async def resolve(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"path", "keep": "theirs" | "mine"}: a rebase's conflict ended: theirs written over yours, or yours kept;
        its <name>.theirs goes either way."""
        folder, link = self._own("resolve a conflict")
        found = rules.check_paths(body.get("path") if isinstance(body, dict) else None)
        keep = body.get("keep") if isinstance(body, dict) else None
        if len(found) != 1 or keep not in ("theirs", "mine"):
            raise rules.SyncError('Send {"path", "keep": "theirs" or "mine"}.')
        path = found[0]
        beside = rules.theirs_path(path)
        if path not in link.conflicts or not self._sync._files.exists(folder, beside):
            raise NotFound(f"{path} has no conflict waiting.")

        def end() -> None:
            with self._held():
                if keep == "theirs":
                    self._sync._files.write(folder, path, self._sync._files.read(folder, beside))
                self._sync._files.remove(folder, beside)
            link.conflicts = [p for p in link.conflicts if p != path]
            self._sync._save(folder, link)

        await asyncio.to_thread(end)
        self._sync.ws.audit.write(who, "releases_resolve", None, keep=keep)
        await self._said()
        return {"path": path, "kept": keep, "conflicts": link.conflicts}

    # ===== a release's files: the difference, a copy =====

    def _find(self, token: str, folder: str, link: rules.Link, version: str) -> dict[str, Any]:
        rows = self._listed.get(link.repository)
        if rows is None or not any(r["version"] == version for r in rows):
            rows = self._look(token, folder, link)
        found = next((r for r in rows if r["version"] == version), None)
        if found is None:
            raise NotFound(f"{link.repository} has no release {version}.")
        return found

    async def diff(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"path", "version"?: a release (against the one before; none: the base against here), "conflict"?:
        yours against theirs, "unified"?}: the diff editor's two sides, or the agent's unified text."""
        body = body if isinstance(body, dict) else {}
        folder, link = self._working()
        found = rules.check_paths(body.get("path"))
        if len(found) != 1:
            raise rules.SyncError("Name one file.")
        path = found[0]
        version = str(words.check_version(body["version"])) if body.get("version") else None
        token = self._sync._signed_in()
        files = self._sync._files

        def here(rel: str) -> bytes | None:
            return files.read(folder, rel) if files.exists(folder, rel) else None

        def sides() -> tuple[bytes | None, bytes | None, str, str]:
            client = self._sync._client(token)
            if body.get("conflict"):
                return (
                    here(path),
                    here(rules.theirs_path(path)),
                    f"{path} (Yours)",
                    f"{path} (Theirs, {link.version})",
                )
            if version is None:
                sha = link.files.get(path)
                before = self._blob(client, link.repository, sha) if sha else None
                return before, here(path), f"{path} ({link.base or 'not released'})", f"{path} (here)"
            row = self._find(token, folder, link, version)
            after = self._tree_files(client, link.repository, row["commit"]).get(path)
            before_tree = (
                self._tree_files(
                    client, link.repository, self._find(token, folder, link, row["since"])["commit"]
                )
                if row["since"]
                else {}
            )
            was = before_tree.get(path)
            return (
                self._blob(client, link.repository, was[0]) if was else None,
                self._blob(client, link.repository, after[0]) if after else None,
                f"{path} ({row['since'] or 'nothing'})",
                f"{path} ({version})",
            )

        before, after, left, right = await asyncio.to_thread(sides)
        binary = any(s is not None and not rules.is_text(s) for s in (before, after))
        original = "" if before is None or binary else before.decode("utf-8")
        modified = "" if after is None or binary else after.decode("utf-8")
        facts = {
            "path": path,
            "version": version,
            "binary": binary,
            "added": before is None,
            "deleted": after is None,
        }
        if body.get("unified"):
            return facts | {
                "diff": "Binary files differ\n" if binary else rules.unified(original, modified, path)
            }
        return facts | {
            "original": original,
            "modified": modified,
            "original_label": left,
            "modified_label": right,
        }

    def _files_of(self, token: str, folder: str, link: rules.Link, version: str) -> dict[str, bytes]:
        row = self._find(token, folder, link, version)
        client = self._sync._client(token)
        return {
            p: self._blob(client, link.repository, sha)
            for p, (sha, _z) in self._tree_files(client, link.repository, row["commit"]).items()
        }

    async def open(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"version"}: that release's files as a read-only copy in the state folder, opened as the project."""
        folder, link = self._working()
        version = str(words.check_version(body.get("version") if isinstance(body, dict) else None))
        token = self._sync._signed_in()
        project = _name(folder)
        place = str(self._sync._files.full(self._folders.copy_place(words.project_name(project), version)))
        said = words.copy_words(version, project)
        if self._folder() == place:  # open already: its folder refuses every write, and nothing needs one
            return {"folder": place, "version": version, "files": 0, "words": said, "project": None}

        def fetch() -> int:
            files = self._files_of(token, folder, link, version)
            self._folders.write(place, files, fresh=True)
            self._folders.mark(place, {"read_only": said, "version": version, "base": version})
            return len(files)

        count = await asyncio.to_thread(fetch)
        data = self._sync._links.read()
        held = data.get("copies")
        copies: dict[str, Any] = dict(held) if isinstance(held, dict) else {}
        copies[place] = {"project": folder, "repository": link.repository, "version": version, "words": said}
        data["copies"] = copies
        self._sync._links.write(data)
        opened = await self._projects.open({"path": place}, who)
        self._sync.ws.audit.write(who, "releases_open", None, version=version, files=count)
        await self._said()
        return {
            "folder": place,
            "version": version,
            "files": count,
            "words": said,
            "project": opened.get("project"),
        }

    async def copy(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"version", "name"?: the new project's folder name (default: <project> <version>), "open"?: false to
        leave it closed}: that release written as a new project in the projects folder."""
        body = body if isinstance(body, dict) else {}
        folder, link = self._working()
        version = str(words.check_version(body.get("version")))
        project = _name(folder)
        name = words.copy_name(body.get("name"), project, version)
        top = self._projects.projects_folder()
        if not top:
            raise rules.SyncError("Set the projects folder in Settings first.")
        place = self._folders.project_place(top, name)
        if self._folders.exists(place):
            raise Conflict(f"{place} is there already: pick another name.")
        token = self._sync._signed_in()

        def fetch() -> int:
            files = self._files_of(token, folder, link, version)
            self._folders.write(place, files, fresh=False)
            self._folders.mark(
                place,
                {"copied_from": f"{project} {version}", "version": version, "base": version},
                drop=("read_only",),
            )
            return len(files)

        count = await asyncio.to_thread(fetch)
        self._sync.ws.audit.write(who, "releases_copy", None, version=version, files=count)
        out: dict[str, Any] = {"folder": place, "version": version, "files": count, "name": name}
        if body.get("open") is not False:
            out["project"] = (await self._projects.open({"path": place}, who)).get("project")
        await self._said()
        return out
