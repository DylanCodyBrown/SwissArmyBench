"""Settings' Team box (the owner, 2026-11-19: "you have made linking a meta store and shared project
folder way too difficult; the settings menu makes no sense"): a team is ONE team folder on a file share
(the owner, 2026-11-28: "I think we should just let the share live in a file share";
domain/team_folder.py), its library at its top and its shared projects in its projects/. A team held in a
GitHub repository went (the owner, 2026-11-29: "Remove it"): Git is Releases only. This service points the
library folder and the shared projects folder, keeps team.json and gives the words.

  status      no team (Join a team folder…, Start a team folder…, Find team folders) or joined (its name
              and path, one line while it does not answer); the local projects folder; the two folders for
              Advanced; `moved` once, after an older GitHub team was put away
  join        {"folder"}: the folder's marker read (or an older team library told by its names), the
              library and the shared projects folder pointed straight at it (no local copy, nothing to pull
              or push), this computer's path added to the marker's used_at, its library's last read copy
              made in the state folder's team-folders/ (the agent's on Allow). {"repository"}: refused in
              one sentence
  start       {"folder", "name", "copy"?}: the marker, README.md, .gitignore and projects/ written there;
              this computer's library copied in once on the user's word ({"copy": true}; {} asks first;
              never local/); then as Join (the agent's on Allow). A repository: refused in one sentence
  leave       asked first: keep a copy of the team's items? The library and the shared projects folder go
              back to what they were before joining; the team folder stays (the agent's on Allow)
  show        Show its folder: the user's own (403 for the agent), as a project's Show in folder
  look        every 10 seconds while joined: the folder asked (2 seconds at most); not answering, the
              library moves to the last read copy and both are frozen (every write refused in one sentence,
              never to a stale guess) and said once; answering again, back to the folder by itself
  find        Find team folders: this computer's drives, shares, synced folders and known folders walked
              for a marker (adapters/team_scan.py; on the user's click, the agent's on Allow; Cancel)
  put_away    an older GitHub team (team.json without kind folder), at the next start: the library and the
              shared projects folder put back as Leave would, nothing deleted, said once ("Teams now live in
              a team folder on a file share; your GitHub team's copy is left at <path>")
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from swissarmybench.domain import team as rules
from swissarmybench.domain import team_folder as folder_rules
from swissarmybench.domain import team_scan as scan_rules
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, Refused, Workspace


class Files(Protocol):
    """adapters/team.py TeamFiles."""

    def hashes(self, folder: str) -> dict[str, str]: ...

    def copy(self, source: str, target: str, paths: list[str]) -> None: ...

    def write(self, folder: str, files: dict[str, bytes]) -> None: ...

    def make(self, folder: str) -> None: ...

    def show(self, folder: str) -> None: ...

    def under(self, folder: str, *parts: str) -> str: ...

    def same(self, one: str, other: str) -> bool: ...

    def reachable(self, folder: str) -> bool: ...

    def marker(self, folder: str) -> str | None: ...

    def names(self, folder: str) -> list[str]: ...

    def projects(self, folder: str) -> int: ...

    def mirror(self, source: str, target: str, keep: Callable[[str], bool]) -> int: ...

    def freeze(self, folders: list[str], words: str) -> None: ...

    def thaw(self, folders: list[str]) -> None: ...


class Finder(Protocol):
    """adapters/team_scan.py TeamFinder."""

    def scan(self, cancel: threading.Event | None = None) -> Any: ...


class Record(Protocol):
    def read(self) -> Any: ...

    def write(self, data: Any) -> None: ...


class LibraryPort(Protocol):
    def info(self) -> dict[str, Any]: ...

    async def set_folder(self, body: Any, who: str = "user") -> dict[str, Any]: ...

    def notice(self, kind: str, text: str) -> None: ...


class ExplorerPort(Protocol):
    def folders(self) -> dict[str, Any]: ...

    def shared_folder(self) -> str | None: ...

    async def set_folder(self, body: Any, who: str = "user") -> dict[str, Any]: ...


class SetupPort(Protocol):
    async def checklist(self, check: bool = False, who: str = "user") -> dict[str, Any]: ...


class Team:
    def __init__(
        self,
        ws: Workspace,
        library: LibraryPort,
        explorer: ExplorerPort,
        setup: SetupPort,
        record: Record,
        files: Files,
        state_dir: str,
        approvals: Approvals,
        now: Callable[[], float] = time.time,
        finder: Finder | None = None,
        me: Callable[[], str] = lambda: "",
    ) -> None:
        self.ws = ws
        self._library = library
        self._explorer = explorer
        self._setup = setup
        self._record = record
        self._files = files
        self._state = state_dir
        self._approvals = approvals
        self._now = now
        self._finder = finder
        self._me = me  # the name a new team folder's marker says it was made by
        self._cancel: threading.Event | None = None
        self._offline: str | None = None  # the team folder that did not answer at the last look
        self._mirrored = 0.0

    # ===== what is kept =====

    def _read(self) -> dict[str, Any]:
        found = self._record.read()
        return dict(found) if isinstance(found, dict) else {}

    def _write(self, data: dict[str, Any]) -> None:
        self._record.write({k: v for k, v in sorted(data.items()) if v is not None})

    def _joined(self) -> dict[str, Any] | None:
        """The team folder this computer is in: team.json's, while the library folder is still the folder
        itself, or its last read copy while it does not answer."""
        team = self._read().get("team")
        if not isinstance(team, dict) or not team.get("folder") or team.get("kind") != "folder":
            return None
        library = str(self._library.info()["folder"])
        mirror = str(team.get("mirror") or "")
        on = self._files.same(str(team["folder"]), library)
        on = on or bool(mirror and self._files.same(mirror, library))
        return team if on else None

    async def _changed(self) -> None:
        await self.ws.live.broadcast({"type": "team_changed"})

    async def _allow(self, who: str, action: str, detail: str) -> None:
        await self._approvals.allowed(
            who, subject="Team", action=action, detail=detail, otherwise="nothing changed"
        )

    # ===== status =====

    async def status(self, remote: bool = False, who: str = "user") -> dict[str, Any]:
        """No team or joined; `remote` is read for an older caller and changes nothing."""
        library = self._library.info()
        folders = self._explorer.folders()
        team = self._joined()
        out: dict[str, Any] = {
            "state": "joined" if team else "none",
            "local_projects": folders["local_folder"],
            "local_projects_default": folders["local_folder"] == folders["default_folder"],
            "library_folder": library["folder"],
            "library_default": library["is_default"],
            "shared_folder": folders["shared_folder"],
        }
        if team:
            out["team"] = self._folder_status(team)
        data = self._read()
        if data.get("moved"):  # an older GitHub team put away at the start: said once
            out["moved"] = str(data["moved"])
            if who == "user":
                data.pop("moved", None)
                self._write(data)
        return out

    # ===== join, start =====

    async def join(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"folder": a team folder}: joined there. A repository is refused in one sentence."""
        if isinstance(body, dict) and body.get("folder"):
            async with self.ws.locks.held("Joining the team folder…", who=who):
                return await self.join_folder(body, who)
        raise Refused(folder_rules.REPOSITORY_GONE)

    async def start(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"folder", "name", "copy"?}: a team folder started there; a repository refused in one sentence."""
        if isinstance(body, dict) and body.get("folder"):
            async with self.ws.locks.held("Starting the team folder…", who=who):
                return await self.start_folder(body, who)
        raise Refused(folder_rules.REPOSITORY_GONE)

    async def _answer(self, who: str) -> dict[str, Any]:
        return await self.status(False, who) | {"setup": await self._setup.checklist(False, who)}

    # ===== an older GitHub team, put away at the next start =====

    async def put_away(self) -> str | None:
        """team.json's team held in a GitHub repository (no kind folder): the library and the shared
        projects folder put back as Leave would, the local copy left where it is, nothing deleted; said once.
        Its words, or None when there was none."""
        data = self._read()
        team = data.get("team")
        if not isinstance(team, dict) or team.get("kind") == "folder":
            return None
        copy = str(team.get("folder") or "")
        kept = team.get("before")
        before: dict[str, Any] = kept if isinstance(kept, dict) else {}
        if copy and self._files.same(copy, str(self._library.info()["folder"])):
            await self._library.set_folder({"folder": before.get("library")}, "user")
        shared = self._explorer.shared_folder()
        if copy and shared and self._files.same(self._files.under(copy, rules.PROJECTS), shared):
            back = before.get("shared")
            await self._explorer.set_folder(
                {"which": "shared", "folder": back} if back else {"which": "shared", "default": True}, "user"
            )
        words = folder_rules.moved_words(copy or str(team.get("repository") or "its old folder"))
        data.pop("team", None)
        data.pop("pending", None)
        data["moved"] = words
        self._write(data)
        self._library.notice("team", words)
        self.ws.audit.write("user", "team_moved", None)
        return words

    # ===== leave =====

    async def leave(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"keep": true | false}: asked first ({} answers the question). The library goes back to this
        computer's own, the shared projects folder to what it was; the local copy stays where it is."""
        team = self._joined()
        if team is None:
            raise Conflict("This computer is not in a team.")
        keep = body.get("keep") if isinstance(body, dict) else None
        if keep is None:
            return {"ask": rules.leave_question(str(team.get("name") or team["folder"]))}
        if not isinstance(keep, bool):
            raise rules.TeamError('Send {"keep": true} or {"keep": false}.')
        name, folder = str(team.get("name") or ""), str(team["folder"])
        await self._allow(
            who,
            "leave the team",
            f"Leave {name}: the library goes back to this computer's own"
            + (", with a copy of the team's items." if keep else ", without a copy."),
        )
        kept = team.get("before")
        before: dict[str, Any] = kept if isinstance(kept, dict) else {}
        source = str(self._library.info()["folder"])  # a team folder that does not answer: its last read copy
        self._thaw(team)
        await self._library.set_folder({"folder": before.get("library")}, "user")
        own = str(self._library.info()["folder"])
        plan = rules.leave_plan(self._files.hashes(source), self._files.hashes(own), keep)
        self._files.copy(source, own, plan["copy"])
        shared = before.get("shared")
        await self._explorer.set_folder(
            {"which": "shared", "folder": shared} if shared else {"which": "shared", "default": True}, "user"
        )
        data = self._read()
        data.pop("team", None)
        self._write(data)
        self.ws.audit.write(who, "team_leave", None, copied=len(plan["copy"]), kept=len(plan["kept"]))
        await self._changed()
        if plan["copy"]:
            await self.ws.live.broadcast({"type": "library_changed"})
        return await self.status(False, who) | {
            "left": name,
            "folder": folder,
            "copied": len(plan["copy"]),
            "kept": len(plan["kept"]),
            "words": folder_rules.leave_folder_words(name, folder, len(plan["copy"]), len(plan["kept"])),
        }

    # ===== show =====

    async def show(self, who: str = "user") -> dict[str, Any]:
        if who == "agent":
            raise Refused("Show its folder is the user's own: it opens on the user's screen.")
        team = self._joined()
        if team is None:
            raise Conflict("This computer is not in a team.")
        self._files.show(str(team["folder"]))
        return {"shown": team["folder"]}

    # ===== a team folder (2026-11-28) =====

    def _folder_status(self, team: dict[str, Any]) -> dict[str, Any]:
        folder, name = str(team["folder"]), str(team.get("name") or "")
        offline = self._offline is not None and self._files.same(self._offline, folder)
        return {
            "kind": "folder",
            "name": name,
            "folder": folder,
            "projects": self._files.under(folder, rules.PROJECTS),
            "reachable": not offline,
            "words": folder_rules.joined_words(name, folder),
            "offline": folder_rules.unreachable_words(folder) if offline else None,
        }

    def _check_reachable(self, folder: str) -> None:
        if not self._files.reachable(folder):
            raise Conflict(
                f"{folder} cannot be reached from this computer (off the network, or the VPN is down)."
            )

    async def join_folder(self, body: dict[str, Any], who: str = "user") -> dict[str, Any]:
        """{"folder"}: a team folder joined: the library and the shared projects folder pointed at it."""
        folder = folder_rules.check_folder(body.get("folder"))
        await asyncio.to_thread(self._check_reachable, folder)
        text = await asyncio.to_thread(self._files.marker, folder)
        base = folder.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        marker = folder_rules.read_marker(text, base)
        if marker is None and not folder_rules.is_older_library(
            await asyncio.to_thread(self._files.names, folder)
        ):
            raise Conflict(folder_rules.not_a_team_words(folder))
        name = marker.name if marker else base
        await self._allow(
            who,
            "join a team folder",
            f"Join the team folder {name} ({folder}): its library becomes this computer's library and its "
            "projects/ the shared projects folder.",
        )
        if marker is not None:
            updated = folder_rules.joined_at(marker, folder)
            if updated is not None:  # how the scan finds it from another computer; a failure changes nothing
                with contextlib.suppress(OSError):
                    self._files.write(
                        folder, {folder_rules.MARKER: folder_rules.marker_text(updated).encode()}
                    )
        await self._use_folder(name, folder)
        self.ws.audit.write(who, "team_join", None, kind="folder")
        return await self._answer(who) | {"joined": name, "folder": folder}

    async def start_folder(self, body: dict[str, Any], who: str = "user") -> dict[str, Any]:
        """{"folder", "name", "copy"?}: a new team folder: its marker, README.md, .gitignore and projects/;
        this computer's library copied in once when copy is true ({} without copy: the question)."""
        folder = folder_rules.check_folder(body.get("folder"))
        name = folder_rules.check_name(body.get("name"))
        existing = folder_rules.read_marker(await asyncio.to_thread(self._files.marker, folder))
        if existing is not None:
            raise Conflict(folder_rules.already_words(folder, existing.name))
        own = str(self._library.info()["folder"])
        paths = [
            p for p in rules.copied_to_new_team(self._files.hashes(own)) if p.split("/", 1)[0] != "local"
        ]
        copy = body.get("copy")
        if copy is None:
            return {
                "ask": folder_rules.start_question(name, folder, sum(1 for p in paths if rules.is_item(p)))
            }
        if not isinstance(copy, bool):
            raise folder_rules.TeamFolderError('Send {"copy": true} or {"copy": false}.')
        await self._allow(
            who,
            "start a team folder",
            f"Make {folder} the team folder {name}"
            + (
                " and copy this computer's library into it (it holds no password, token or row)."
                if copy
                else "."
            ),
        )
        now = datetime.fromtimestamp(self._now(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        marker = folder_rules.made(name, self._me(), now, folder)
        self._files.make(folder)
        if copy:
            self._files.copy(own, folder, paths)
        self._files.write(folder, folder_rules.layout(marker))
        await self._use_folder(name, folder)
        self.ws.audit.write(who, "team_start", None, kind="folder", files=len(paths) if copy else 0)
        return await self._answer(who) | {
            "started": name,
            "folder": folder,
            "copied": len(paths) if copy else 0,
        }

    async def _use_folder(self, name: str, folder: str) -> None:
        projects = self._files.under(folder, rules.PROJECTS)
        self._files.make(projects)
        data = self._read()
        before = (data.get("team") or {}).get("before") if self._joined() else None
        if before is None:
            library = self._library.info()
            before = {
                "library": None if library["is_default"] else str(library["folder"]),
                "shared": self._explorer.shared_folder(),
            }
        mirror = self._files.under(self._state, *folder_rules.mirror_parts(folder))
        await asyncio.to_thread(self._files.mirror, folder, mirror, folder_rules.mirrored)
        self._mirrored, self._offline = self._now(), None
        await self._library.set_folder({"folder": folder}, "user")
        await self._explorer.set_folder({"which": "shared", "folder": projects}, "user")
        data["team"] = folder_rules.team_record("folder", folder, name, before, mirror)
        data["known"] = folder_rules.known(data.get("known"), data["team"])
        data.pop("pending", None)
        self._write(data)
        await self._changed()

    def _thaw(self, team: dict[str, Any]) -> None:
        self._files.thaw([str(team["folder"]), str(team.get("mirror") or "")])
        self._offline = None

    def known_folders(self) -> list[dict[str, str]]:
        return folder_rules.known(self._read().get("known"), None)

    async def look(self) -> str | None:
        """A joined team folder asked whether it answers: its state now (online, offline), or None."""
        team = self._joined()
        if team is None:
            return None
        folder, mirror = str(team["folder"]), str(team.get("mirror") or "")
        answering = await asyncio.to_thread(self._files.reachable, folder)
        on_mirror = bool(mirror) and self._files.same(mirror, str(self._library.info()["folder"]))
        if answering:
            if on_mirror or self._offline:
                self._files.thaw([folder, mirror])
                self._offline = None
                await self._library.set_folder({"folder": folder}, "user")
                await self.ws.live.broadcast(
                    {
                        "type": "library_notice",
                        "kind": "team",
                        "text": f"{team.get('name')} is back: the team folder answers again.",
                    }
                )
                await self._changed()
            elif self._now() - self._mirrored >= 30:
                self._mirrored = self._now()
                await asyncio.to_thread(self._files.mirror, folder, mirror, folder_rules.mirrored)
            return "online"
        if self._offline is None:
            self._offline = folder
            words = folder_rules.unreachable_words(folder)
            self._files.freeze([folder, mirror], words)
            if mirror and not on_mirror:
                await self._library.set_folder({"folder": mirror}, "user")
            await self.ws.live.broadcast({"type": "library_notice", "kind": "team", "text": words})
            await self._changed()
        return "offline"

    async def run_forever(self, every: float = 10.0) -> None:
        with contextlib.suppress(Exception):  # an older GitHub team, put away once at the start
            await self.put_away()
        while True:
            with contextlib.suppress(Exception):  # the next look again
                await self.look()
            await asyncio.sleep(every)

    async def find(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        """Find team folders on this computer (the user's click; the agent's on Allow): each found folder's
        name, path, whether it answers, its projects and whether this computer is in it."""
        if self._finder is None:
            raise Conflict("Find team folders is not available here.")
        await self._approvals.allowed(
            who,
            subject="Team",
            action="find team folders",
            detail="Look through this computer's network drives, shares and synced folders for team folders "
            "(names only; nothing but a team's marker is read).",
            otherwise="nothing was looked at",
        )
        if self._cancel is not None:
            raise Conflict("A search is running already: wait for it, or Cancel it.")
        cancel = threading.Event()
        self._cancel = cancel
        try:
            scan = await asyncio.to_thread(self._finder.scan, cancel)
        finally:
            self._cancel = None
        joined = self._joined()
        here = str(joined["folder"]) if joined else None
        folders = [f.to_json(here) for f in scan.found]
        self.ws.audit.write(who, "team_find", None, found=len(folders))
        return {
            "folders": folders,
            "words": scan_rules.words(sum(1 for f in folders if f["reachable"]), scan.stopped),
            "stopped": scan.stopped,
            "roots": scan.roots,
        }

    async def cancel_find(self, who: str = "user") -> dict[str, Any]:
        running = self._cancel
        if running is not None:
            running.set()
        return {"cancelled": running is not None}
