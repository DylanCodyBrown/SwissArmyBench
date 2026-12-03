"""sab.run(api, action, inputs) and sab.records(answer): any API's action through api_adapter, by the app.

    answer = sab.run("Orders", "GET /orders", {"limit": 10})
    rows = sab.records(answer)       # its records as an Arrow table

A refusal (a status of 400 or more) raises ApiCallError with its status and words. Standard library only
(the project's local sandbox API and sab.api() went, the owner, 2026-12-03).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from swissarmybench.client.push_client import ensure_server

_TIMEOUT_SECONDS = 180


class ApiCallError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status = status
        self.message = message


def run(
    api: str, action: str, inputs: dict[str, Any] | None = None, required: list[str] | tuple[str, ...] = ()
) -> dict[str, Any]:
    """Any API's action through api_adapter (Plans/api-adapter.plan.md), through the app (POST /actions/run):
    the library's APIs by name. Its one envelope: ok, status,
    kind, records / record / value / file, paging, shape (with its drift), raw, error. `required`: field paths
    that must be there (only these fail a call when the API's answer changes)."""
    info = ensure_server()
    sent = {"api": api, "action": action, "inputs": inputs or {}, "required": list(required)}
    request = urllib.request.Request(
        f"http://127.0.0.1:{info['port']}/actions/run",
        data=json.dumps(sent, default=str).encode("utf-8"),
        method="POST",
        headers={"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310 (127.0.0.1)
            answer: dict[str, Any] = json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            said = json.loads(error.read() or b"{}").get("error") or error.reason
        except ValueError:
            said = error.reason
        raise ApiCallError(int(error.code), str(said)) from None
    return answer


def records(answer: dict[str, Any]) -> Any:
    """An envelope's records as an Arrow table, through the adapter (api_adapter's table)."""
    from swissarmybench.adapters import adapter, api_adapter

    return api_adapter.table(answer, adapter)
