"""Settings' Team box (services/team.py): a team folder on a file share for the team library and its shared
projects (a team held in a GitHub repository went, the owner 2026-11-29: "Remove it").

GET   /team               no team or joined (its name and path, one line while it does not answer), the
                          folders, `moved` once after an older GitHub team was put away          team_status
POST  /team/join          {"folder"} (the agent's on Allow; a repository refused)                 team_join
POST  /team/start         {"folder", "name", "copy"?} (the agent's on Allow; a repository refused) team_start
POST  /team/leave         {"keep"?}: {} asks first (the agent's on Allow)                         team_leave
POST  /team/show          Show its folder (the user's only: 403 for the agent)
POST  /team/find          Find team folders on this computer (the agent's on Allow)             team_find
POST  /team/find/cancel   the running search stopped                                             team_find
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response, read_json, with_actor, with_body
from swissarmybench.services.team import Team


def routes(team: Team) -> list[BaseRoute]:
    async def status(request: Request) -> Response:
        remote = request.query_params.get("remote") in ("1", "true")
        return json_response(await team.status(remote, actor(request)))

    async def find(request: Request) -> Response:
        body = await read_json(request) if int(request.headers.get("content-length") or 0) else {}
        return json_response(await team.find(body, actor(request)))

    return [
        Route("/team", status),
        Route("/team/join", with_body(team.join), methods=["POST"]),
        Route("/team/start", with_body(team.start), methods=["POST"]),
        Route("/team/leave", with_body(team.leave), methods=["POST"]),
        Route("/team/show", with_actor(team.show), methods=["POST"]),
        Route("/team/find", find, methods=["POST"]),
        Route("/team/find/cancel", with_actor(team.cancel_find), methods=["POST"]),
    ]
