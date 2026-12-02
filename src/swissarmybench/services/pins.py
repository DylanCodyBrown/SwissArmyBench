"""Pinned documents on the project's Home (the owner, 2026-12-02; domain/pins.py has the rules): the open
project's pinned Markdown files as cards, read off the loop, and pin, unpin and move for anyone, the agent too
(`project_pins`).

The pins live in `.sab/project.json` (`pins`), written at once and only when they change; they are read from
the file on disk each time, so a teammate's pin on a team folder shows without a reopen (and the next Save
keeps it). A rename anywhere (the Scripts page's, `workbench_file` rename) takes its pin along. Each card says
who changed its document last where it is known: a teammate's save (presence), this app's own save (by the
user, or by the agent under its own name), else only when.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from swissarmybench.domain import pins as rules
from swissarmybench.domain import project_paths
from swissarmybench.services.background import keep
from swissarmybench.services.changes import raised
from swissarmybench.services.workspace import Conflict, Refused, Workspace


class Files(Protocol):
    """adapters/pins.py PinFiles."""

    def read(self, path: str) -> str | None: ...

    def modified(self, path: str) -> float | None: ...

    def manifest_pins(self, project: str) -> Any: ...


class Projects(Protocol):
    """services/sab_projects.py SabProjects: the open project and its project.json's own fields."""

    def open_folder(self) -> str | None: ...

    def writable_folder(self) -> str | None: ...

    def setting(self, key: str) -> Any: ...

    async def set_setting(self, key: str, value: Any, who: str = "user") -> dict[str, Any]: ...

    def adopt_setting(self, key: str, value: Any) -> None: ...


class Pins:
    def __init__(
        self,
        ws: Workspace,
        projects: Projects,
        files: Files,
        counts: Callable[[], dict[str, int]],
        saved_by: Callable[[str], str | None],
        me: Callable[[], str],
    ) -> None:
        self.ws = ws
        self._projects = projects
        self._files = files
        self._counts = counts  # each document's open annotations (services/annotations.py counts_now)
        self._saved_by = saved_by  # a teammate's recent save (services/presence.py saved_by)
        self._me = me
        self.agent_name: Callable[[], str] = lambda: (
            "The agent"
        )  # the server's door sets the agent's own name
        self._by: dict[str, str] = {}  # this session's own saves of a pinned file: who
        self._following: asyncio.Task[None] | None = None  # a rename's pins being written

    async def _settled(self) -> None:
        """A rename's pins written before the pins are read or changed again."""
        if self._following is not None and not self._following.done():
            await asyncio.shield(self._following)

    def _root(self) -> str:
        folder = self._projects.open_folder()
        if not folder:
            raise Conflict("Open a project first: its pins are kept in its .sab/project.json.")
        return folder

    def _whole(self, project: str, relative: str) -> str:
        return f"{project.rstrip(chr(92) + '/')}/{relative}"

    def pinned(self, project: str) -> list[str]:
        """The pins as the file on disk has them now (adopted into the open project, so a Save keeps them)."""
        on_disk = rules.read(self._files.manifest_pins(project))
        if on_disk != rules.read(self._projects.setting(rules.KEY)):
            self._projects.adopt_setting(rules.KEY, on_disk or None)
        return on_disk

    def _cards(self, project: str) -> list[dict[str, Any]]:
        counts = {k.casefold(): v for k, v in self._counts().items()}
        out = []
        for path in self.pinned(project):
            whole = self._whole(project, path)
            text = self._files.read(whole)
            by = self._saved_by(whole) or self._by.get(path.casefold())
            out.append(
                rules.card(path, text, counts.get(path.casefold(), 0), self._files.modified(whole), by)
            )
        return out

    async def cards(self) -> dict[str, Any]:
        """Home's cards, in the pinned order; with none, the words that say how to pin."""
        await self._settled()
        project = self._projects.open_folder()
        if not project:
            return {"pins": [], "how": rules.HOW, "project": None}
        found = await asyncio.to_thread(self._cards, project)
        return {"pins": found, "how": "" if found else rules.HOW, "project": project}

    async def change(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{action: pin | unpin | move, path, to?}: the pins written at once; the cards as they are then."""
        if not isinstance(body, dict):
            raise ValueError('Send {"action": "pin", "path": "docs/plan.md"}.')
        action = body.get("action")
        await self._settled()
        project = self._root()
        if not self._projects.writable_folder():
            raise Refused("This project opened read-only: its pins are not changed.")
        path = body.get("path")
        if isinstance(path, str):
            path = project_paths.relative_in(path, project) or path
        now = await asyncio.to_thread(self.pinned, project)
        try:
            if action == "pin":
                wanted = rules.entry(path)
                if await asyncio.to_thread(self._files.read, self._whole(project, wanted)) is None:
                    raise rules.PinError(f"{wanted} is not in the project.")
                after = rules.pin(now, wanted)
            elif action == "unpin":
                after = rules.unpin(now, path)
            elif action == "move":
                after = rules.move(now, path, body.get("to"))
            else:
                raise rules.PinError('action is "pin", "unpin" or "move".')
        except rules.PinError as error:
            raise ValueError(str(error)) from None
        await self._write(after, who)
        said = {"pin": "Pinned", "unpin": "Unpinned", "move": "Moved on Home:"}[action]
        change = raised("pin", str(path), {"pins": now}, {"pins": after}, f"{said} {path}")
        self.ws.audit.write(who, f"project_{action}", str(path), **change)
        return await self.cards()

    async def _write(self, pins: list[str], who: str) -> None:
        if pins == rules.read(self._projects.setting(rules.KEY)):
            return
        await self._projects.set_setting(rules.KEY, pins or None, who)
        await self.ws.live.broadcast({"type": "pins_changed"})

    # ===== heard =====

    def wrote(self, path: str, who: str) -> None:
        """The app wrote a file (services/code_files.py touched): who, for a pinned file's card."""
        project = self._projects.open_folder()
        relative = project_paths.relative_in(path, project) if project else None
        if not relative or not relative.lower().endswith(".md"):
            return
        if who == "agent":
            self._by[relative.casefold()] = self.agent_name()
        elif who in ("user", "autosave"):
            self._by[relative.casefold()] = self._me()

    def heard(self, message: Mapping[str, Any]) -> None:
        """A live notice: a document renamed or moved takes its pin along."""
        if message.get("type") != "code_file_moved" or not message.get("to"):
            return
        project = self._projects.writable_folder()
        if not project:
            return
        before = project_paths.relative_in(str(message.get("from") or ""), project)
        after = project_paths.relative_in(str(message.get("to") or ""), project)
        if not before or not after:
            return
        now = rules.read(self._projects.setting(rules.KEY))
        moved = rules.renamed(now, before, after)
        if moved != now:
            self._following = keep(self._write(moved, "user"), "pins follow a rename")
