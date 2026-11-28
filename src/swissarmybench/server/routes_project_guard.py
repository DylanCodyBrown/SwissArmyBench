"""Projects guarded by the app (services/project_guard.py): files changed outside Swiss Army Bench.

GET   /project/guard   ?project=: the open project's (or that folder's) files outside the app's word
POST  /project/guard   {"action": "status" | "keep" | "restore" | "diff", "paths"?, "project"?}
                       (both: projects_guard)
                       (restore outside the open project: the agent's on Allow)
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response, with_body
from swissarmybench.services.project_guard import ProjectGuard


def routes(guard: ProjectGuard) -> list[BaseRoute]:
    async def status(request: Request) -> Response:
        project = request.query_params.get("project")
        return json_response(await guard.status({"project": project} if project else None, actor(request)))

    return [
        Route("/project/guard", status),
        Route("/project/guard", with_body(guard.act), methods=["POST"]),
    ]
