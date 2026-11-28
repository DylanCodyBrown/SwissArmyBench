"""The Git feature as the base reads it (swissarmybench/extensions.py): its description, its rail area (the
Releases page; the owner, 2026-11-28: "the git page becomes a way to bump versions only not track progress") and the
footer's mark as data, its door, its agent commands and its Session page words.
This is the extension's composition root: it builds its adapters and hands them to its service.

The app never runs git: GitHub's web API does the work (adapters/github.py), signed in with the user's GitHub
account (the token in the keyring only). Real GitHub is api.github.com and github.com/login (the device flow);
SWISSARMYBENCH_GITHUB_API and SWISSARMYBENCH_GITHUB_WEB name a stand-in on 127.0.0.1 instead (tests only).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from swissarmybench_git import __version__

if TYPE_CHECKING:
    from swissarmybench.services.hooks import Seams

ID = "git"
NAME = "Git"
VERSION = __version__
DESCRIPTION = (
    "Releases: a project's versions released to GitHub (a snapshot, a tag, notes), new ones noticed, a rebase "
    "onto them, any version opened as a copy; and GitHub sync for a team library."
)
ADDS = [
    "Sign in to GitHub (a token, or Sign in with GitHub)",
    "Point a project at a GitHub repository",
    "Release a new version: patch, minor or major, with a line of notes",
    "The released versions, what changed in each, a file's difference",
    "New releases noticed by themselves; Rebase onto a newer release",
    "Open any version as a read-only copy, or copy it into a new project",
    "Join or start a team: one repository for the team library",
]
# The OAuth App's client id for Sign in with GitHub (the device flow): the owner registered the app on GitHub and
# filled it in (2026-11-18). Empty: Use a token only (Settings says so).
CLIENT_ID = "Ov23liqU3fkSNKrLtfQ7"  # public: a device flow needs no client secret
API = "https://api.github.com"
WEB = "https://github.com"
# Its commands' areas (cli/commands.py AREAS: the prefix, then what it works on).
AREAS = (
    ("github", "GitHub: sign-in status, repositories, and pull and push of a team library held in one"),
    (
        "releases",
        "Releases: a project's versions on GitHub, connect, release, rebase, a file's difference, open a copy",
    ),
)
# The rail's area it adds (the page draws it from this; web/ never names the extension), and the footer's mark.
# Releases (the owner, 2026-11-28: "the git page becomes a way to bump versions only"); its id stays scm.
RAIL = ({"area": "scm", "name": "Releases", "icon": "tag", "mark": "/git/mark"},)


def _area(what: str) -> tuple[str, str, dict[str, Any]]:
    return what, "scm", {"place": "area", "area": "scm"}


def _which(x: Any) -> str:
    return "the team library" if x.get("which") == "library" else "the shared projects"


# The Session page's words for each audit entry (names and counts only, never a value or the token).
SESSION_RULES: dict[str, Any] = {
    "github_sign_in": lambda d, x: _area("Signed in to GitHub"),
    "github_sign_out": lambda d, x: _area("Signed out of GitHub"),
    "github_pull": lambda d, x: _area(
        f"Pulled {_which(x)} ({x.get('files')} files, {x.get('conflicts')} conflicts)"
    ),
    "github_push": lambda d, x: _area(f"Pushed {x.get('files')} files of {_which(x)}"),
    "releases_connect": lambda d, x: _area(
        (
            "Made a repository and connected the project"
            if x.get("made")
            else "Connected the project to GitHub"
        )
        if x.get("connected")
        else "Disconnected the project from GitHub"
    ),
    "releases_release": lambda d, x: _area(f"Released {x.get('version')} ({x.get('files')} files)"),
    "releases_rebase": lambda d, x: _area(
        f"Rebased onto {x.get('version')} ({x.get('files')} files, {x.get('conflicts')} conflicts)"
    ),
    "releases_resolve": lambda d, x: _area(f"Resolved a conflict: kept {x.get('keep')}"),
    "releases_open": lambda d, x: _area(f"Opened release {x.get('version')} as a read-only copy"),
    "releases_copy": lambda d, x: _area(f"Copied release {x.get('version')} into a new project"),
    "releases_check": lambda d, x: _area(f"Check for new releases {'on' if x.get('on') else 'off'}"),
}


def _env(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def routes(seams: Seams) -> list[Any]:
    """Its routes, its services built from the base's (the audit log, the live updates, the agent's approvals,
    the team library folder, the shared projects folder, the open project) and its own adapters."""
    from datetime import date

    from swissarmybench_git.adapters import github
    from swissarmybench_git.adapters.releases import ReleaseFolders
    from swissarmybench_git.server import routes as door
    from swissarmybench_git.services.releases import Releases
    from swissarmybench_git.services.sync import GitHubSync

    api = _env("SWISSARMYBENCH_GITHUB_API", API)
    web = _env("SWISSARMYBENCH_GITHUB_WEB", WEB)

    def folders(which: str) -> str | None:
        if which == "library":
            return str(seams.library.info()["folder"])
        shared = seams.project_explorer.shared_folder()
        return str(shared) if shared else None

    async def use_folder(which: str, folder: str) -> None:
        # A clone made this folder: Settings points at it (the agent's Allow was asked for the clone).
        if which == "library":
            await seams.library.set_folder({"folder": folder}, "user")
        else:
            await seams.project_explorer.set_folder({"which": "shared", "folder": folder}, "user")

    async def pulled(which: str) -> None:
        # Files changed here: the shared catalog reads the team library again; the cards are drawn again.
        if which == "library":
            await seams.shared_catalog.refresh("user")
        else:
            await seams.ws.live.broadcast({"type": "projects_changed"})

    service = GitHubSync(
        seams.ws,
        lambda token: github.GitHubClient(api, web, token),
        github.GitHubToken(),
        github.SyncLinks(Path(seams.settings.state_dir) / "sync.json"),
        github.SyncFolder(),
        seams.approvals,
        folders,
        use_folder,
        client_id=_env("SWISSARMYBENCH_GITHUB_CLIENT_ID", CLIENT_ID),
        pulled=pulled,
        known_secrets=lambda: github.known_secrets(seams.blades.everything, seams.variables.listing),
        project=seams.project_folder,
    )
    releases = Releases(
        service,
        ReleaseFolders(str(seams.settings.state_dir)),
        seams.sab_projects,
        seams.project_folder,
        web,
        today=lambda: date.today().isoformat(),
        others=seams.presence.others_in,  # who else is here: never this app's own presence file
        guard=seams.project_guard,  # a rebase's writes kept as versions, never said as made outside the app
    )
    seams.extension[ID] = service  # its own place on the record (tests)
    seams.extension[f"{ID}.releases"] = releases
    # The base's Team box (Settings): one repository for the team library and its projects/.
    from swissarmybench_git.services.team import TeamPort

    seams.hooks.team = TeamPort(service, web)

    async def changed(*_: Any) -> None:
        await seams.ws.live.broadcast({"type": "sync_changed"})

    async def opened(*_: Any) -> None:
        # A project opened: the footer's dot drawn again, and the look for new releases (its own rules).
        await changed()
        releases.every()
        releases.soon("opened")

    def heard(notice: dict[str, Any]) -> None:
        # A file saved anywhere: the footer's dot and the Releases page count the unreleased changes again.
        if notice.get("type") == "file_changed":
            try:
                from swissarmybench.services import background

                background.keep(changed(), "releases: a file saved")
            except RuntimeError:  # no running loop
                pass

    seams.project_saved.append(changed)
    seams.project_opened.append(opened)
    seams.live_listeners.append(heard)
    seams.ws.live.focused.append(lambda: releases.soon("focus"))
    return door.routes(service, releases)


async def stop(seams: Seams) -> None:
    releases = seams.extension.get(f"{ID}.releases")
    if releases is not None:
        await releases.stop()


def commands() -> dict[str, Any]:
    """Its agent commands, for the base's registry (cli/commands.py adds them when this is on)."""
    from swissarmybench_git.commands import COMMANDS

    return COMMANDS


def gone_commands() -> dict[str, str]:
    """Its commands that went with the Source Control page (2026-11-28), each with the Releases way."""
    from swissarmybench_git.commands import GONE

    return GONE
