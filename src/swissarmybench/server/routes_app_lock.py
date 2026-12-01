"""The ONE lock of the whole app (services/app_lock.py), for every window and the agent.

GET  /app/locks                 the locks held now (a window opening meanwhile)    app_lifecycle, app_screen
POST /app/locks/{lock}/cancel   its operation asked to stop, where it can               app_lifecycle cancel
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response
from swissarmybench.services.app_lock import AppLocks


def routes(locks: AppLocks) -> list[BaseRoute]:
    async def listing(request: Request) -> Response:
        return json_response(locks.listing())

    async def cancel(request: Request) -> Response:
        return json_response(await locks.cancel(request.path_params["lock"], actor(request)))

    return [
        Route("/app/locks", listing),
        Route("/app/locks/{lock}/cancel", cancel, methods=["POST"]),
    ]
