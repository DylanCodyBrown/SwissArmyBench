"""The Git feature's HTTP door: Releases (services/releases.py) and the GitHub sign-in and team sync beneath it
(services/sync.py). Every route serves the agent too but the sign-in's (the user's own): each one's command is
named here (swissarmybench_git/commands.py).

GET   /git                       signed in (the login, never the token), each team folder's link and status
                                 (?remote=1: GitHub asked, at most once a minute)                      github_status
POST  /git/sign-in/token         {"token"}: Use a token (the user's only: 403 for the agent)
POST  /git/sign-in/device        Sign in with GitHub: the device flow's code (the user's only)
POST  /git/sign-in/device/poll   has the code been typed? (the user's only)
POST  /git/sign-out              (the user's only)
GET   /git/repositories          the signed-in user's repositories                               github_repositories
POST  /git/pull                  {"which"}: the team library or its shared projects pulled (on Allow)  github_pull
POST  /git/push                  {"which", "message"?, "path"?}: pushed (on Allow)                     github_push
GET   /git/mark                  the footer's dot: behind, or unreleased changes (?focus=1: the window came
                                 to the front, and the look by itself may run)
GET   /git/releases              ?remote=1&check=on|off: the Releases page                         releases_status
POST  /git/releases/check        a look for new releases now (its own rules: once a minute...)    releases_status
POST  /git/releases/connect      {"repository"} | {"create", "owner"?, "private"?} | {"repository": null}
                                 (on Allow)                                                       releases_connect
POST  /git/releases/release      {"bump", "notes"} (on Allow)                                     releases_release
POST  /git/releases/rebase       {"dry_run"?, "anyway"?}                                           releases_rebase
POST  /git/releases/resolve      {"path", "keep": "theirs" | "mine"}                               releases_rebase
GET   /git/releases/diff         ?path=&version=&conflict=&unified=                                  releases_diff
POST  /git/releases/open         {"version"}: a read-only copy, opened                               releases_open
POST  /git/releases/copy         {"version", "name"?, "open"?}: a new project                        releases_copy
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response, with_actor, with_body
from swissarmybench_git.services.releases import Releases
from swissarmybench_git.services.sync import GitHubSync

Handler = Callable[[Request], Awaitable[Response]]
SWITCHES = ("remote", "conflict", "unified")


def with_query(run: Callable[[Any, str], Awaitable[Any]]) -> Handler:
    """A route that runs `run(its query, who is asking)`: remote, conflict and unified read as switches."""

    async def handle(request: Request) -> Response:
        query: dict[str, Any] = dict(request.query_params)
        for key in SWITCHES:
            query[key] = query.get(key) in ("1", "true")
        if "check" in query:
            query["check"] = query["check"] in ("1", "true", "on")
        return json_response(await run(query, actor(request)))

    return handle


def routes(sync: GitHubSync, releases: Releases) -> list[BaseRoute]:
    async def status(request: Request) -> Response:
        remote = request.query_params.get("remote") in ("1", "true")
        return json_response(await sync.status(remote, actor(request)))

    async def mark(request: Request) -> Response:
        if request.query_params.get("focus") in ("1", "true"):
            releases.soon("focus")
        return json_response({"mark": await releases.mark(actor(request))})

    async def check(request: Request) -> Response:
        return json_response(await releases.check("asked"))

    return [
        Route("/git", status),
        Route("/git/mark", mark),
        Route("/git/sign-in/token", with_body(sync.sign_in_token), methods=["POST"]),
        Route("/git/sign-in/device", with_actor(sync.device_start), methods=["POST"]),
        Route("/git/sign-in/device/poll", with_actor(sync.device_poll), methods=["POST"]),
        Route("/git/sign-out", with_actor(sync.sign_out), methods=["POST"]),
        Route("/git/repositories", with_actor(sync.repositories)),
        Route("/git/pull", with_body(sync.pull), methods=["POST"]),
        Route("/git/push", with_body(sync.push), methods=["POST"]),
        Route("/git/releases", with_query(releases.status)),
        Route("/git/releases/check", check, methods=["POST"]),
        Route("/git/releases/connect", with_body(releases.connect), methods=["POST"]),
        Route("/git/releases/release", with_body(releases.release), methods=["POST"]),
        Route("/git/releases/rebase", with_body(releases.rebase), methods=["POST"]),
        Route("/git/releases/resolve", with_body(releases.resolve), methods=["POST"]),
        Route("/git/releases/diff", with_query(releases.diff)),
        Route("/git/releases/open", with_body(releases.open), methods=["POST"]),
        Route("/git/releases/copy", with_body(releases.copy), methods=["POST"]),
    ]
