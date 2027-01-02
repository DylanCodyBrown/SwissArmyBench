"""Delta tables modeled and lakes browsed on a lake connection (services/lake_tables.py).

POST  /connections/{name}/delta/state    {"path", "from_table"?}: the Delta table there as a design
                                                                              connections_delta state
POST  /connections/{name}/delta/plan     {"path", "design"}: the dry run, in words   connections_delta plan
POST  /connections/{name}/delta/apply    {"path", "design"}: written as the next version (agent: on Allow)
                                                                              connections_delta apply
POST  /connections/{name}/lake/browse    {"action": list | find, "path", "depth", "limit"}   connections_lake
POST  /connections/{name}/lake/cancel    the running look stopped              connections_lake cancel
POST  /connections/{name}/lake/add       {"paths"}: written into the connection's code  connections_lake add
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response, read_json
from swissarmybench.services.lake_tables import LakeTables


def routes(lakes: LakeTables) -> list[BaseRoute]:
    def named(run: Callable[[str, Any, str], Awaitable[Any]]) -> Callable[[Request], Awaitable[Response]]:
        async def handle(request: Request) -> Response:
            return json_response(
                await run(request.path_params["name"], await read_json(request), actor(request))
            )

        return handle

    async def cancel(request: Request) -> Response:
        return json_response(lakes.cancel(request.path_params["name"]))

    return [
        Route("/connections/{name}/delta/state", named(lakes.state), methods=["POST"]),
        Route("/connections/{name}/delta/plan", named(lakes.plan), methods=["POST"]),
        Route("/connections/{name}/delta/apply", named(lakes.apply), methods=["POST"]),
        Route("/connections/{name}/lake/browse", named(lakes.browse), methods=["POST"]),
        Route("/connections/{name}/lake/cancel", cancel, methods=["POST"]),
        Route("/connections/{name}/lake/add", named(lakes.add), methods=["POST"]),
    ]
