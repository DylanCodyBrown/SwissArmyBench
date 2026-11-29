"""The agent's team_* commands: settings' Team box: join, start or leave a team folder (a file share).

Registered into cli/commands.py's REGISTRY when it imports this module (the tool list's order is the areas',
then each command's place here). Standard library only.
"""

from __future__ import annotations

from typing import Any

from swissarmybench.cli import api
from swissarmybench.cli.api import CommandError
from swissarmybench.cli.command_kit import command, opt, req

# A team held in a GitHub repository went (the owner, 2026-11-29: "Remove it"): one release, an old call's
# repository (or owner) is answered in one sentence instead of "unknown argument".
GONE_REPOSITORY = opt("repository", "Gone (2026-11-29): name folder, a team folder on a file share.")
REPOSITORY_GONE = (
    "A team held in a GitHub repository went (2026-11-29): teams live in a team folder on a file share now: "
    "pass folder (its whole path); a project's versions go to GitHub through releases_release."
)


def _no_repository(a: dict[str, Any]) -> None:
    if a.get("repository") or not a.get("folder"):
        raise CommandError(REPOSITORY_GONE)


@command(
    "team_status",
    "The Team box: none or joined (a team folder), the folders. "
    "The Team box: none or a team folder joined (its name, path, whether it answers), the folders; moved once "
    "after an older GitHub team was put away",
)
def team_status(a: dict[str, Any]) -> Any:
    return api.call("GET", "/team")


@command(
    "team_join",
    "Join a team folder on a file share (on Allow). "
    "Join a team folder (a share) used directly; the library and shared projects folder pointed at it, the "
    "checklist; waits for Allow",
    opt("folder", "The team folder's whole path."),
    GONE_REPOSITORY,
)
def team_join(a: dict[str, Any]) -> Any:
    _no_repository(a)
    return api.call("POST", "/team/join", {"folder": a["folder"]}, timeout=600)


@command(
    "team_start",
    "Start a team folder on a file share (on Allow). "
    "Start a team folder: its marker, README, projects/ written; this library copied in on copy; waits for "
    "Allow",
    opt("folder", "The team folder's whole path (a share's)."),
    req("name", "The team's name."),
    opt("copy", "true copies this library in once; none asks.", "bool"),
    GONE_REPOSITORY,
)
def team_start(a: dict[str, Any]) -> Any:
    _no_repository(a)
    body: dict[str, Any] = {"folder": a["folder"], "name": a["name"]}
    if a.get("copy") is not None:
        body["copy"] = bool(a["copy"])
    return api.call("POST", "/team/start", body, timeout=600)


@command(
    "team_leave",
    "Leave the team; the folders go back (on Allow). "
    "Leave the team: both folders back as they were (the copy stays); no keep: the question; waits for Allow",
    opt("keep", "true: copy the team's items into this library first.", "bool"),
)
def team_leave(a: dict[str, Any]) -> Any:
    body = {} if a.get("keep") is None else {"keep": bool(a["keep"])}
    return api.call("POST", "/team/leave", body, timeout=200)


@command(
    "team_find",
    "Find team folders on this computer (on Allow). "
    "Find team folders: network drives, shares, synced folders, known ones; name, path, reachable, projects",
    opt("cancel", "true: stop the running search.", "bool"),
)
def team_find(a: dict[str, Any]) -> Any:
    if a.get("cancel"):
        return api.call("POST", "/team/find/cancel")
    return api.call("POST", "/team/find", {}, timeout=60)
