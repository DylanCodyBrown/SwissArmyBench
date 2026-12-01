"""The screen state for the agent (services/screen.py): what each window shows, read from memory.

  GET /screen                 every window in brief, the focused one first
  GET /screen/{window}        one window in full: its id (w1), `focused`, or its kind (tables, scripts...); a
                              Connections window's chosen connection with what of its catalog is loaded and
                              how fresh (schemas by name only: services/catalog_loading.py pieces)

The pages report over their live socket (/ws, server/app.py): there is no route to report by, so nothing but
a window says what a window shows.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from swissarmybench.server.http import json_response
from swissarmybench.services.screen import Screens


def routes(screens: Screens, catalog: Callable[[str], dict[str, Any]] | None = None) -> list[BaseRoute]:
    async def every(request: Request) -> Response:
        return json_response(screens.read())

    async def one(request: Request) -> Response:
        found = screens.read(request.path_params["window"])
        chosen = (found.get("connections") or {}).get("selected") if isinstance(found, dict) else None
        if catalog is not None and isinstance(chosen, str) and chosen:
            try:
                found["connections"] = dict(found["connections"]) | {"catalog": catalog(chosen)}
            except Exception:  # noqa: S110 (a connection the library no longer has: nothing to add)
                pass
        return json_response(found)

    return [
        Route("/screen", every, methods=["GET"]),
        Route("/screen/{window}", one, methods=["GET"]),
    ]
