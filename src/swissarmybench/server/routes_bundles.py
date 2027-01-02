"""Databricks Asset Bundles (services/bundles.py): the Databricks CLI, the open project's bundles and their
actions.

GET   /bundles               every bundle: targets (each one's connection and sign-in), resources, problems
POST  /bundles/check         {path}: the app's own check of a bundle's shape                  bundles_check
POST  /bundles/choose        {path, target, connection}: the connection a target signs in with bundles_targets
POST  /bundles/do            {path, action, target?, resource?}: validate, deploy, run, summary, destroy
                             (the agent's on Allow; production Deploy and every Destroy asked
                             first)                                                      bundles_do
GET   /bundles/runs          the last actions' outcomes and output (memory only)              bundles_do
POST  /bundles/stop          {run}: a running action's child stopped                          bundles_do
GET   /bundles/cli           the CLI: found, where, its version, the pinned release            bundles_cli
POST  /bundles/cli/install   the pinned release installed (the agent's on Allow)               bundles_cli
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import actor, json_response, with_actor, with_body
from swissarmybench.services.bundles import Bundles


def routes(bundles: Bundles) -> list[BaseRoute]:
    async def listing(request: Request) -> Response:
        return json_response(await bundles.listing(None, actor(request)))

    async def runs(request: Request) -> Response:
        return json_response(await bundles.runs(None, actor(request)))

    async def cli(request: Request) -> Response:
        return json_response(await bundles.status(None, actor(request)))

    return [
        Route("/bundles", listing),
        Route("/bundles/check", with_body(bundles.check), methods=["POST"]),
        Route("/bundles/choose", with_body(bundles.choose), methods=["POST"]),
        Route("/bundles/do", with_body(bundles.do), methods=["POST"]),
        Route("/bundles/runs", runs),
        Route("/bundles/stop", with_body(bundles.stop), methods=["POST"]),
        Route("/bundles/cli", cli),
        Route("/bundles/cli/install", with_actor(lambda who: bundles.install(None, who)), methods=["POST"]),
    ]
