"""Settings' Team box (domain/team.py has the rules; the owner, 2026-11-19: "you have made linking a
meta store and shared project folder way too difficult; the settings menu makes no sense"): ONE GitHub
repository holds the team library (at its top) and the team's shared projects (its projects/). The GitHub
work is the built-in Git feature's, which fills services/hooks.py's `team`; this service points the library
folder and the shared projects folder, keeps team.json and gives
the steps' words.

  status      no team (Join a team…, Start a team…) or joined (owner/repo, its sync words when something is to
              do); a step kept over a restart, taken up; the local projects folder; the two folders
              for Advanced
  join        the repository's local copy made in the state folder's team/<owner>-<repo>/ (no path asked),
              the library pointed at it, the shared projects folder at its projects/ (made), then Set up this
              computer's checklist (the agent's on Allow)
  start       a new private repository on GitHub with the layout (README.md, .gitignore, projects/), this
              computer's library copied in (it holds no secret), pushed; then as Join (the agent's on Allow)
  leave       asked first: keep a copy of the team's items? The library and the shared projects folder go back
              to what they were before joining; the local copy stays on disk, said where (the agent's on
              Allow)
  pull, push  the team library's (the extension asks the agent's Allow)
  show        Show its folder: the user's own (403 for the agent), as a project's Show in folder
  pending     a step kept over a restart of the app: in team.json, never in the page

A team folder (the owner, 2026-11-28: "I think we should just let the share live in a file share"; asked,
"File share; Git optional"; domain/team_folder.py): join and start take {"folder"} instead of a repository.
  join        the folder's marker read (or an older team library told by its names), the library and the
              shared projects folder pointed straight at it (no local copy, nothing to pull or push), this
              computer's path added to the marker's used_at, its library's last read copy made in the state
              folder's team-folders/
  start       the marker, README.md, .gitignore and projects/ written there; this computer's library copied in
              once on the user's word ({"copy": true}; {} asks first; never local/); then as Join
  look        every 10 seconds while joined: the folder asked (2 seconds at most); not answering, the library
              moves to the last read copy and both are frozen (every write refused in one sentence, never to a
              stale guess) and said once; answering again, back to the folder by itself; the copy kept fresh
  find        Find team folders: this computer's drives, shares, synced folders and known folders walked for a
              marker (adapters/team_scan.py; on the user's click, the agent's on Allow; Cancel)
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
from swissarmybench.services.hooks import Hooks
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, Refused, Workspace


class TeamSync(Protocol):
    """What the extension that syncs with GitHub hands over (hooks.team)."""

    def signed_in(self) -> dict[str, Any]: ...

    def url(self, repository: str) -> str: ...

    def linked(self, folder: str) -> str | None: ...

    async def repositories(self) -> list[dict[str, Any]]: ...

    async def owners(self) -> list[str]: ...

    async def create(self, owner: str | None, name: str, private: bool = True) -> str: ...

    async def copy(self, repository: str, folder: str) -> dict[str, Any]: ...

    async def push_all(self, folder: str, message: str) -> dict[str, Any]: ...

    async def status(self, remote: bool = False) -> dict[str, Any] | None: ...

    async def pull(self, who: str) -> dict[str, Any]: ...

    async def push(self, who: str) -> dict[str, Any]: ...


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
        hooks: Hooks,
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
        self._hooks = hooks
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

    def _sync(self) -> TeamSync | None:
        found: TeamSync | None = getattr(self._hooks, "team", None)
        return found

    def _needed(self) -> TeamSync:
        sync = self._sync()
        if sync is None:
            raise Conflict(f"{rules.NEEDS_WORDS}.")
        return sync

    def _joined(self) -> dict[str, Any] | None:
        """The team this computer is in: team.json's, while the library folder is still its local copy (a team
        folder's: the folder itself, or its last read copy while it does not answer)."""
        team = self._read().get("team")
        if not isinstance(team, dict) or not team.get("folder"):
            return None
        library = str(self._library.info()["folder"])
        if team.get("kind") == "folder":
            mirror = str(team.get("mirror") or "")
            on = self._files.same(str(team["folder"]), library) or bool(
                mirror and self._files.same(mirror, library)
            )
            return team if on else None
        if not team.get("repository"):
            return None
        return team if self._files.same(str(team["folder"]), library) else None

    async def _changed(self) -> None:
        await self.ws.live.broadcast({"type": "team_changed"})

    async def _allow(self, who: str, action: str, detail: str) -> None:
        await self._approvals.allowed(
            who, subject="Team", action=action, detail=detail, otherwise="nothing changed"
        )

    def _signed(self, sync: TeamSync) -> None:
        if not sync.signed_in().get("signed_in"):
            raise Refused("Sign in to GitHub first: Settings, Team (the user's own).")

    # ===== status =====

    async def status(self, remote: bool = False, who: str = "user") -> dict[str, Any]:
        sync = self._sync()
        signed = (
            sync.signed_in()
            if sync
            else {"signed_in": False, "account": None, "device": False, "token_steps": []}
        )
        library = self._library.info()
        folders = self._explorer.folders()
        team = self._joined()
        out: dict[str, Any] = {
            "state": "joined" if team else "none",
            "sync_on": sync is not None,
            **signed,
            "pending": rules.resume(
                self._read().get("pending"), sync is not None, bool(signed.get("signed_in")), self._now()
            ),
            "local_projects": folders["local_folder"],
            "local_projects_default": folders["local_folder"] == folders["default_folder"],
            "library_folder": library["folder"],
            "library_default": library["is_default"],
            "shared_folder": folders["shared_folder"],
        }
        if team and team.get("kind") == "folder":
            out["team"] = self._folder_status(team)
        elif team:
            found = await sync.status(remote) if sync else None
            out["team"] = {
                "kind": "repository",
                "repository": team["repository"],
                "folder": team["folder"],
                "projects": self._files.under(str(team["folder"]), rules.PROJECTS),
                "url": sync.url(team["repository"]) if sync else None,
                "sync": rules.sync_words(found),
            }
        return out

    async def set_pending(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"action": "join" | "start", "step"?}: kept over a restart; {"action": null}: gone."""
        data = self._read()
        action = body.get("action") if isinstance(body, dict) else None
        if action is None:
            data.pop("pending", None)
        else:
            step = str(body.get("step") or "sign_in")
            data["pending"] = rules.pending(rules.check_action(action), step, self._now())
        self._write(data)
        return {"pending": data.get("pending")}

    async def repositories(self, search: str = "", who: str = "user") -> dict[str, Any]:
        sync = self._needed()
        self._signed(sync)
        found = await sync.repositories()
        return {"repositories": rules.newest_first(found, search), "account": sync.signed_in().get("account")}

    async def owners(self, who: str = "user") -> dict[str, Any]:
        sync = self._needed()
        self._signed(sync)
        return {"owners": await sync.owners()}

    # ===== join, start =====

    async def join(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"repository": "owner/name"}: its local copy made (or pulled), the folders pointed, the
        checklist. {"folder": a team folder}: joined there."""
        if isinstance(body, dict) and body.get("folder"):
            return await self.join_folder(body, who)
        sync = self._needed()
        repository = rules.check_repository(body.get("repository") if isinstance(body, dict) else None)
        self._signed(sync)
        await self._allow(
            who,
            "join a team",
            f"Join {repository}: its library becomes this computer's library and its projects/ the shared "
            "projects folder.",
        )
        folder = self._files.under(self._state, *rules.local_copy(repository))
        done = await sync.copy(repository, folder)
        await self._use(str(done.get("repository") or repository), folder, who)
        self.ws.audit.write(who, "team_join", None, files=int(done.get("files") or 0))
        return await self._answer(who) | {"joined": repository, "files": int(done.get("files") or 0)}

    async def start(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"name", "owner"? (an organisation; default the account), "private"? (default true)}: the
        repository made with the layout, this computer's library copied in and pushed; then joined.
        {"folder", "name", "copy"?}: a team folder started there."""
        if isinstance(body, dict) and body.get("folder"):
            return await self.start_folder(body, who)
        sync = self._needed()
        if not isinstance(body, dict):
            raise rules.TeamError('Send {"name": the new repository\'s name, "owner"?}.')
        name = rules.check_name(body.get("name"))
        owner = rules.check_owner(body.get("owner"))
        private = body.get("private") is not False
        self._signed(sync)
        account = sync.signed_in().get("account")
        await self._allow(
            who,
            "start a team",
            f"Make the {'private' if private else 'public'} repository {owner or account}/{name} on GitHub "
            "and copy this computer's library into it (it holds no password, token or row).",
        )
        repository = await sync.create(owner, name, private)
        folder = self._files.under(self._state, *rules.local_copy(repository))
        await sync.copy(repository, folder)
        own = str(self._library.info()["folder"])
        self._files.copy(own, folder, rules.copied_to_new_team(self._files.hashes(own)))
        self._files.write(folder, rules.layout())
        pushed = await sync.push_all(folder, "Start the team library")
        await self._use(repository, folder, who)
        self.ws.audit.write(who, "team_start", None, files=int(pushed.get("pushed") or 0))
        return await self._answer(who) | {"started": repository, "pushed": int(pushed.get("pushed") or 0)}

    async def _use(self, repository: str, folder: str, who: str) -> None:
        """The library folder pointed at the local copy and the shared projects folder at its projects/
        (made when missing); what they were before kept, for Leave."""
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
        # The user's Join (or the agent's, Allowed once above): the two folders follow without asking again.
        await self._library.set_folder({"folder": folder}, "user")
        await self._explorer.set_folder({"which": "shared", "folder": projects}, "user")
        data["team"] = {"repository": repository, "folder": folder, "before": before}
        data.pop("pending", None)
        self._write(data)
        await self._changed()

    async def _answer(self, who: str) -> dict[str, Any]:
        return await self.status(False, who) | {"setup": await self._setup.checklist(False, who)}

    # ===== leave =====

    async def leave(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"keep": true | false}: asked first ({} answers the question). The library goes back to this
        computer's own, the shared projects folder to what it was; the local copy stays where it is."""
        team = self._joined()
        if team is None:
            raise Conflict("This computer is not in a team.")
        keep = body.get("keep") if isinstance(body, dict) else None
        if keep is None:
            return {"ask": rules.leave_question(str(team["repository"]))}
        if not isinstance(keep, bool):
            raise rules.TeamError('Send {"keep": true} or {"keep": false}.')
        repository, folder = str(team.get("repository") or team.get("name") or ""), str(team["folder"])
        await self._allow(
            who,
            "leave the team",
            f"Leave {repository}: the library goes back to this computer's own"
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
            "left": repository,
            "folder": folder,
            "copied": len(plan["copy"]),
            "kept": len(plan["kept"]),
            "words": (
                folder_rules.leave_folder_words(repository, folder, len(plan["copy"]), len(plan["kept"]))
                if team.get("kind") == "folder"
                else rules.leave_words(repository, folder, len(plan["copy"]), len(plan["kept"]))
            ),
        }

    # ===== pull, push, show =====

    def _team(self) -> tuple[TeamSync, dict[str, Any]]:
        team = self._joined()
        if team is None:
            raise Conflict("This computer is not in a team: Settings, Team, Join a team.")
        if team.get("kind") == "folder":
            raise Conflict(
                "A team folder has nothing to pull or push: everyone reads and writes it directly."
            )
        return self._needed(), team

    async def pull(self, who: str = "user") -> dict[str, Any]:
        sync, _team = self._team()
        done = await sync.pull(who)
        await self._changed()
        return done

    async def push(self, who: str = "user") -> dict[str, Any]:
        sync, _team = self._team()
        done = await sync.push(who)
        await self._changed()
        return done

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
            "repository": None,
            "name": name,
            "folder": folder,
            "projects": self._files.under(folder, rules.PROJECTS),
            "url": None,
            "sync": None,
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
        if team.get("kind") == "folder":
            self._files.thaw([str(team["folder"]), str(team.get("mirror") or "")])
            self._offline = None

    def known_folders(self) -> list[dict[str, str]]:
        return folder_rules.known(self._read().get("known"), None)

    async def look(self) -> str | None:
        """A joined team folder asked whether it answers: its state now (online, offline), or None."""
        team = self._joined()
        if team is None or team.get("kind") != "folder":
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
        here = str(joined["folder"]) if joined and joined.get("kind") == "folder" else None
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
