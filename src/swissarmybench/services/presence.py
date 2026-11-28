"""Who is in the open project now (the owner, 2026-11-28: "I need something else for real time
collaborations"; domain/presence.py has the rules): each open app writes its own small file in the project's
.sab/presence/ every 30 seconds and removes it on close; every few seconds the others' files are read and the
fresh ones (within 90 seconds) said: the Collaboration panel's header and Home's "Sam is in this project:
orders.sql" (the `presence` notice). Names only: the page and a file's path inside the project.

  tick       one look: this app's file written when due (or when what it shows changed), the others read,
             stale ones cleaned up, said when who is here changed
  wrote      the app's own write of a file (code_files' listeners): kept two minutes in its file, so a
             teammate's app says "Sam saved orders.sql"
  saved_by   who saved this file just now (the file_changed notice and the guard name them)
  others_in  who else has a project folder open now, by name (never this app's own file): Releases asks
             before a rebase
  status     the others here, their words (the agent's: presence, read only)
  stop       this app's file taken away (the project closed, the app closing)
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Callable
from typing import Any, Protocol

from swissarmybench.domain import presence as rules
from swissarmybench.domain.project_paths import key
from swissarmybench.services.workspace import Workspace


class Files(Protocol):
    def write(self, project: str, name: str, text: str) -> None: ...

    def remove(self, project: str, name: str) -> None: ...

    def read_all(self, project: str) -> dict[str, str | None]: ...


class Presence:
    def __init__(
        self,
        ws: Workspace,
        files: Files,
        project: Callable[[], str | None],
        me: Callable[[], str],
        computer: str,
        screen: Callable[[str], dict[str, Any]] | None = None,
        now: Callable[[], float] = time.time,
        every: float = 5.0,
    ) -> None:
        self.ws = ws
        self._files = files
        self._project = project
        self._me = me
        self._computer = computer
        self._screen = screen
        self._now = now
        self._every = every
        self._written: tuple[str | None, str, float, tuple[str, str]] = (None, "", 0.0, ("", ""))
        self._saved: list[tuple[str, float]] = []
        self._others: list[rules.Here] = []
        self._said: tuple[str | None, tuple[tuple[str, str, str], ...]] = (None, ())

    def _own(self) -> str:
        return rules.file_name(self._me(), self._computer)

    def _showing(self, folder: str) -> tuple[str, str]:
        if self._screen is None:
            return "", ""
        try:
            state = self._screen("focused")
        except Exception:
            return "", ""
        raw = state.get("tab")
        tab: dict[str, Any] = raw if isinstance(raw, dict) else {}
        path = str(tab.get("path") or "")
        return str(state.get("kind") or state.get("page") or "")[:40], rules.inside(
            path, folder
        ) if path else ""

    # ===== the app's own writes =====

    def wrote(self, path: str, who: str) -> None:
        folder = self._project()
        if not folder or who == "outside":
            return
        top = folder.replace("\\", "/").rstrip("/").casefold() + "/"
        if not path.replace("\\", "/").casefold().startswith(top):
            return  # a file outside the project
        rel = rules.inside(path, folder)
        now = self._now()
        self._saved = [(p, t) for p, t in self._saved if now - t <= rules.SAVED_FOR and p != rel]
        self._saved.append((rel, now))
        self._written = (
            self._written[0],
            self._written[1],
            0.0,
            self._written[3],
        )  # written at the next tick

    def saved_by(self, path: str) -> str | None:
        folder = self._project()
        if not folder:
            return None
        return rules.saved_by(self._others, rules.inside(path, folder), self._now())

    def others_in(self, folder: str) -> list[str]:
        """The names of the others with this project folder open now (their files within 90 seconds; this
        app's own never counted). Read from the folder, so it holds for a project not looked at yet."""
        found = {name: rules.read(text) for name, text in self._files.read_all(folder).items()}
        return list(dict.fromkeys(h.name for h in rules.fresh(found, self._own(), self._now())))

    # ===== the look =====

    def _tick(self, folder: str | None) -> list[rules.Here]:
        own, now = self._own(), self._now()
        was_folder, was_name, at, was_showing = self._written
        if was_folder and (not folder or key(was_folder) != key(folder) or was_name != own):
            self._files.remove(was_folder, was_name)
            self._written = (None, "", 0.0, ("", ""))
            at = 0.0
        if not folder:
            return []
        showing = self._showing(folder)
        if now - at >= rules.EVERY or showing != was_showing or was_folder is None:
            text = rules.record(self._me(), self._computer, now, showing[0], showing[1], self._saved)
            self._files.write(folder, own, text)
            self._written = (folder, own, now, showing)
        found = {name: rules.read(text) for name, text in self._files.read_all(folder).items()}
        for name in rules.stale(found, now):
            if name != own:
                self._files.remove(folder, name)
        return rules.fresh(found, own, now)

    async def tick(self) -> dict[str, Any]:
        folder = self._project()
        self._others = await asyncio.to_thread(self._tick, folder)
        answer = self.status()
        said = (folder, tuple((h.name, h.computer, h.file) for h in self._others))
        if said != self._said:
            self._said = said
            await self.ws.live.broadcast({"type": "presence"} | answer)
        return answer

    def status(self) -> dict[str, Any]:
        now = self._now()
        return {
            "project": self._project(),
            "here": [h.to_json(now) for h in self._others],
            "words": rules.words(self._others),
            "me": self._me(),
        }

    async def run_forever(self) -> None:
        while True:
            with contextlib.suppress(Exception):  # a share that went away: the next look again
                await self.tick()
            await asyncio.sleep(self._every)

    def stop(self) -> None:
        folder, name = self._written[0], self._written[1]
        if folder:
            with contextlib.suppress(Exception):
                self._files.remove(folder, name)
        self._written = (None, "", 0.0, ("", ""))
