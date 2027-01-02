"""An API's actions in the app (Plans/api-adapter.plan.md): every API of the library as api_adapter's
actions, each endpoint's learned shape kept beside the API.

  shapes    where an endpoint's shape is kept (apis/<name>/shapes/<action>.json: types only)
  words     the drift note said once ("Orders list_orders: 2 fields new since 2026-11-20")

Build's notebook cell and script function, Discover and its Allow, and sab.run and sab.records went with API
building (the owner, 2027-01-01: "apis connections stay but building goes away"). Standard library only; no
I/O.
"""

from __future__ import annotations

SHAPES_FOLDER = "shapes"  # beside an API in the library: apis/<name>/shapes/<action>.json


def drift_said(api: str, action: str, words: str) -> str:
    return f"{api} {action}: {words}"
