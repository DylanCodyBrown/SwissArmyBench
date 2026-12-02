"""Projects guarded by the app (the owner, 2026-11-28: "So users cant destroy a project from within a folder
without the application"; asked, "Folder, guarded by the app"; domain/project_guard.py has the rules). Every
project, shared or local: the open one is looked at as it opens and every few seconds after (off the loop);
a file changed, deleted or added outside Swiss Army Bench is said in one short notice (`project_guard`), with
each file's choices.

  look      the open project: its first look takes every file as it is (.sab/guard/ made); then the plan
            against the fingerprints, said when it changes
  status    the open project's (or a named one's) files outside the app's word, the words, who is here
  keep      Keep their change: the file as it is now is the new fingerprint (a deleted one is let go)
  restore   Put mine back: the version the app last wrote or saw written back (a deleted one too). A write:
            in the open project, no Allow; in another project, the agent's waits for the user's Allow
  diff      Show the difference: the kept version's text beside the file's now
  keeps     does an app write of this file keep its bytes before as a version (another feature's own backup
            needed only where it does not: a rebase's)
  held      the looks wait while another feature writes many files of the open project (a rebase), so none of
            its writes is ever seen half done and said as made outside the app
  pinned    the versions a rebase keeps (and its .sab/backup/ copy) pinned in .sab/pinned.json: never pruned
            (10 a file, 50 MB a project) until unpin, the project's next release (the owner, 2026-11-29: "Pin
            until next release")
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from typing import Any, Protocol

from swissarmybench.domain import project_guard as rules
from swissarmybench.domain.project_guard import Print
from swissarmybench.domain.project_paths import key
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, NotFound, Workspace


class Files(Protocol):
    """adapters/project_guard.py GuardFiles."""

    def read(self, folder: str) -> dict[str, Print] | None: ...

    def walk(self, folder: str) -> dict[str, Print]: ...

    def replace(self, folder: str, prints: dict[str, Print]) -> None: ...

    def update(self, folder: str, prints: dict[str, Print], gone: list[str]) -> None: ...

    def keep_version(self, folder: str, rel: str, data: bytes) -> bool: ...

    def versions(self, folder: str, rel: str) -> list[tuple[str, str]]: ...

    def version_bytes(self, folder: str, rel: str, sha: str) -> bytes | None: ...

    def restore(self, folder: str, rel: str, data: bytes) -> Print: ...

    def text(self, folder: str, rel: str, most: int = 1_000_000) -> str | None: ...

    def bytes_of(self, folder: str, rel: str) -> bytes | None: ...

    def unwatch(self) -> None: ...

    def keeps(self, folder: str, rel: str) -> bool: ...

    def pinning(self, folder: str, rebase: str, backup: str | None) -> AbstractContextManager[None]: ...

    def unpin(self, folder: str) -> bool: ...


class ProjectGuard:
    def __init__(
        self,
        ws: Workspace,
        files: Files,
        project: Callable[[], str | None],
        approvals: Approvals,
        saved_by: Callable[[str], str | None] = lambda path: None,
        every: float = 5.0,
    ) -> None:
        self.ws = ws
        self._files = files
        self._project = project
        self._approvals = approvals
        self._saved_by = saved_by  # presence: who saved a file (a path inside the project) just now
        self._every = every
        self._said: tuple[str | None, tuple[str, ...]] = (None, ())
        self._quiet = threading.Lock()  # held while another feature writes many files (held)
        # Told of each look's files changed outside the app (the project's history: services/history.py
        # outside), off the loop: (folder, the plan, the fingerprints the app last wrote or saw).
        self.outside_heard: list[Callable[[str, rules.Plan, dict[str, Print]], None]] = []

    # ===== another feature's writes =====

    def keeps(self, folder: str, rel: str) -> bool:
        return self._files.keeps(folder, rel)

    @contextlib.contextmanager
    def held(self) -> Iterator[None]:
        """Looks wait until the block ends (a look already running ends first)."""
        with self._quiet:
            yield

    def pinned(self, folder: str, rebase: str, backup: str | None) -> AbstractContextManager[None]:
        """Every version kept while the block runs (a rebase's) pinned until unpin: never pruned meanwhile."""
        return self._files.pinning(folder, rebase, backup)

    def unpin(self, folder: str) -> bool:
        """The project's next release went: the rebase's versions age out like any other from now."""
        return self._files.unpin(folder)

    # ===== the look =====

    def _plan(self, folder: str, first: bool) -> tuple[rules.Plan, dict[str, Print]]:
        with self._quiet:
            return self._planned(folder, first)

    def _planned(self, folder: str, first: bool) -> tuple[rules.Plan, dict[str, Print]]:
        kept = self._files.read(folder)
        now = self._files.walk(folder)
        if kept is None and first:
            # The first look of a project the app has not guarded yet: every file as it is now, each kept.
            self._files.replace(folder, now)
            for rel, printed in now.items():
                if rules.versioned(rel, printed.size):
                    data = self._bytes(folder, rel)
                    if data is not None:
                        self._files.keep_version(folder, rel, data)
            kept = now
        return rules.plan(kept or {}, now), kept or {}

    def _bytes(self, folder: str, rel: str) -> bytes | None:
        return self._files.bytes_of(folder, rel)

    def _answer(self, folder: str, found: rules.Plan, kept: dict[str, Print]) -> dict[str, Any]:
        outside = found.outside
        versions = {p: [sha for _, sha in self._files.versions(folder, p)] for p in outside if p in kept}
        listed = rules.entries(found, versions, kept)
        for entry in listed:
            by = self._saved_by(entry["path"])
            if by:
                entry["by"] = by
        return {
            "project": folder,
            "files": listed,
            "count": len(listed),
            "words": rules.words(outside),
            "guarded": len(found.changed) + len(found.unchanged) + len(found.deleted),
        }

    async def look(self) -> dict[str, Any] | None:
        """The open project looked at (off the loop); said to every window when what is outside changed."""
        folder = self._project()
        if not folder:
            if self._said[0] is not None:  # the project closed: its notice goes too
                await self.ws.live.broadcast(
                    {"type": "project_guard", "files": [], "count": 0, "words": None}
                )
            self._said = (None, ())
            return None
        found, kept = await asyncio.to_thread(self._plan, folder, True)
        answer = await asyncio.to_thread(self._answer, folder, found, kept)
        if found.outside:
            for heard in list(self.outside_heard):
                with contextlib.suppress(Exception):  # a listener never fails the look
                    await asyncio.to_thread(heard, folder, found, kept)
        outside = tuple(found.outside)
        if (key(folder), outside) != (key(self._said[0] or ""), self._said[1]):
            self._said = (folder, outside)
            await self.ws.live.broadcast({"type": "project_guard"} | answer)
        return answer

    async def run_forever(self) -> None:
        while True:
            with contextlib.suppress(Exception):  # a folder that went away: the next look again
                await self.look()
            await asyncio.sleep(self._every)

    def stop(self) -> None:
        self._files.unwatch()

    # ===== status and the choices =====

    def _folder(self, body: Any) -> tuple[str, bool]:
        raw = body.get("project") if isinstance(body, dict) else None
        open_now = self._project()
        if raw:
            return str(raw), bool(open_now) and key(str(raw)) == key(open_now or "")
        if not open_now:
            raise Conflict("No project is open: open one, or name its folder (project).")
        return open_now, True

    async def status(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        named = body.get("project") if isinstance(body, dict) else None
        if not named and not self._project():
            # No project open: nothing is guarded, so nothing is outside (a plain empty answer, never a
            # refusal every page would log; the visual review's finding 30).
            return {"project": None, "files": [], "count": 0, "words": None}
        folder, is_open = self._folder(body)
        if is_open:
            answer = await self.look()
            return answer or {"project": folder, "files": [], "count": 0, "words": None}
        found, kept = await asyncio.to_thread(self._plan, folder, False)
        return await asyncio.to_thread(self._answer, folder, found, kept)

    @staticmethod
    def _paths(body: Any) -> list[str]:
        raw = body.get("paths") if isinstance(body, dict) else None
        if raw is None and isinstance(body, dict) and body.get("path"):
            raw = [body["path"]]
        if not isinstance(raw, list) or not raw or not all(isinstance(p, str) and p for p in raw):
            raise ValueError('Send {"action": "keep" | "restore" | "diff", "paths": ["orders.sql", ...]}.')
        paths = [p.replace("\\", "/").lstrip("/") for p in raw]
        if any(not rules.guarded(p) for p in paths):
            raise ValueError("Name files inside the project that the guard keeps (not .sab/ or sandbox/).")
        return paths

    async def act(self, body: Any, who: str = "user") -> dict[str, Any]:
        action = body.get("action") if isinstance(body, dict) else None
        if action in (None, "status"):
            return await self.status(body, who)
        if action not in ("keep", "restore", "diff"):
            raise ValueError('action is "status", "keep", "restore" or "diff".')
        folder, is_open = self._folder(body)
        paths = self._paths(body)
        if action == "diff":
            return await asyncio.to_thread(self._diff, folder, paths[0])
        if action == "restore" and not is_open:
            await self._approvals.allowed(
                who,
                subject="Project",
                action="put files back",
                detail=f"Put back {', '.join(paths[:5])} in {folder}: the versions the app last saved.",
                otherwise="nothing was written",
            )
        done = await asyncio.to_thread(self._keep if action == "keep" else self._restore, folder, paths)
        self.ws.audit.write(who, f"guard_{action}", folder, files=len(paths))
        if is_open:
            self._said = (None, ())  # said again, as it is now
            await self.look()
        return done | await self.status({"project": folder} if not is_open else None, who)

    def _keep(self, folder: str, paths: list[str]) -> dict[str, Any]:
        now = self._files.walk(folder)
        taken = {p: now[p] for p in paths if p in now}
        for rel in taken:
            data = self._bytes(folder, rel)
            if data is not None and rules.versioned(rel, taken[rel].size):
                self._files.keep_version(folder, rel, data)
        self._files.update(folder, taken, [p for p in paths if p not in now])
        return {"kept": sorted(paths)}

    def _restore(self, folder: str, paths: list[str]) -> dict[str, Any]:
        kept = self._files.read(folder) or {}
        put: list[str] = []
        for rel in paths:
            printed = kept.get(rel)
            data = self._files.version_bytes(folder, rel, printed.sha) if printed else None
            if data is None:
                raise NotFound(f"No version of {rel} is kept: Keep their change instead.")
            self._files.restore(folder, rel, data)
            put.append(rel)
        return {"restored": put}

    def _diff(self, folder: str, rel: str) -> dict[str, Any]:
        printed = (self._files.read(folder) or {}).get(rel)
        mine = self._files.version_bytes(folder, rel, printed.sha) if printed else None
        try:
            mine_text = mine.decode("utf-8") if mine is not None else None
        except UnicodeDecodeError:
            mine_text = None
        return {
            "path": rel,
            "mine": mine_text,
            "theirs": self._files.text(folder, rel),
            "by": self._saved_by(rel),
        }
