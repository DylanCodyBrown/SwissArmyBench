"""The query history (services/query_history.py), for the Queries window's History tab, a table's query panel,
the palette and the agent (connections_queries' history actions).

GET    /queries/history                 ?search, filter (made, failed, agent), connection, table, n
GET    /queries/history/diff            ?a, b?: a run beside its script now, or a newer run of its table
GET    /queries/history/{id}            one run: its text as written and formatted for reading
GET    /queries/history/{id}/copy       its text as written (`${NAME}` never resolved): Copy
POST   /queries/history/ran             a Workbench kernel's SQL or DAX cell (X-Kernel): {text, language, ...}
POST   /queries/history/script          {id} or {table}: Open as script (its own file, else a new .sql file)
POST   /queries/history/run             {id} or {table}: Run again as its table, the table's steps kept
GET    /queries/stale                   each open table out of date, with the reason (the tabs' marks)
GET    /queries/table/{name}            a table's query: made by, formatted, the three staleness lines
POST   /queries/table/{name}/check      Check now: its sources asked again
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.domain.query_history import HistoryError
from swissarmybench.server.http import actor, json_response, read_json, refusal
from swissarmybench.services.query_history import QueryHistory


def routes(history: QueryHistory) -> list[BaseRoute]:
    async def listing(request: Request) -> Response:
        try:
            return json_response(history.listing(dict(request.query_params)))
        except HistoryError as error:
            return refusal(str(error), 400)

    async def one(request: Request) -> Response:
        return json_response(history.entry(request.path_params["id"]))

    async def copy(request: Request) -> Response:
        return json_response(history.copy(request.path_params["id"]))

    async def diff(request: Request) -> Response:
        return json_response(history.diff(dict(request.query_params)))

    async def ran(request: Request) -> Response:
        kernel = (request.headers.get("x-kernel") or "").strip()[:32]
        return json_response(history.kernel_ran(await read_json(request), kernel))

    async def script(request: Request) -> Response:
        return json_response(await history.open_script(await read_json(request), actor(request)))

    async def again(request: Request) -> Response:
        return json_response(await history.run_again(await read_json(request), actor(request)))

    async def stale(request: Request) -> Response:
        return json_response(history.stale())

    async def table(request: Request) -> Response:
        return json_response(history.table_query(request.path_params["name"]))

    async def check(request: Request) -> Response:
        return json_response(await history.check(request.path_params["name"]))

    return [
        Route("/queries/history", listing),
        Route("/queries/history/diff", diff),
        Route("/queries/history/ran", ran, methods=["POST"]),
        Route("/queries/history/script", script, methods=["POST"]),
        Route("/queries/history/run", again, methods=["POST"]),
        Route("/queries/history/{id}", one),
        Route("/queries/history/{id}/copy", copy),
        Route("/queries/stale", stale),
        Route("/queries/table/{name}", table),
        Route("/queries/table/{name}/check", check, methods=["POST"]),
    ]
