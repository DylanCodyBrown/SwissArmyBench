"""A repository opened as a workspace (services/repository.py): what the look found, a .sql file's connection
proposed and accepted, the data model opened in the ERD or saved into the repository.

GET   /repository                 bundles, .sql files, data model files, projects, branch      repository_scan
POST  /repository/sql/propose     {path}: the connection proposed for a .sql file             repository_sql
POST  /repository/sql/accept      {path, connection}: its -- connection: line written          repository_sql
POST  /repository/model           {action: open | project | save, path}               repository_model
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response, off_loop, read_json, with_body
from swissarmybench.services.repository import Repository


def routes(repository: Repository) -> list[BaseRoute]:
    async def listing(request: Request) -> Response:
        return json_response(await off_loop(repository.listing))

    async def propose(request: Request) -> Response:
        return json_response(await off_loop(repository.propose, await read_json(request), actor(request)))

    return [
        Route("/repository", listing),
        Route("/repository/sql/propose", propose, methods=["POST"]),
        Route("/repository/sql/accept", with_body(repository.accept), methods=["POST"]),
        Route("/repository/model", with_body(repository.model), methods=["POST"]),
    ]
