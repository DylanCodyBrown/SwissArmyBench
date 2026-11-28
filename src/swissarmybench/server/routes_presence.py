"""Who is in the open project now (services/presence.py): read only, for the pages and the agent.

GET   /presence   the others here (name, computer, page, file, seconds ago) and the words   projects_guard
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import json_response
from swissarmybench.services.presence import Presence


def routes(presence: Presence) -> list[BaseRoute]:
    async def status(request: Request) -> Response:
        return json_response(await presence.tick())

    return [Route("/presence", status)]
