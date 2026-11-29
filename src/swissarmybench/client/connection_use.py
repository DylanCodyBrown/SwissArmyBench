"""A Workbench kernel tells the app it used a connection (the Connections page counts its calls this
session): `%%sql`, `%%dax`, `sab.sql` and `sab.dax` are queries, `sab.read` a table read, `sab.blade` and
`sab.connection` a connect.

Only inside a Workbench kernel (SWISSARMYBENCH_KERNEL is set there): code in the user's own Jupyter or
terminal is not counted. Fire and forget: a daemon thread sends one small POST and nothing waits for it
or hears about a failure. It carries the connection's name and the kind of call, nothing else (no SQL,
no rows). Standard library only, like the rest of the client.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from typing import Any

from swissarmybench.client.push_client import _read_info

_TIMEOUT_SECONDS = 2.0


def _send(name: str, kind: str, ok: bool) -> None:
    try:
        info = _read_info()
        if not info or not info.get("port") or not info.get("token"):
            return
        request = urllib.request.Request(
            f"http://127.0.0.1:{int(info['port'])}/connections/{urllib.parse.quote(name, safe='')}/used",
            data=json.dumps({"kind": kind, "ok": ok}).encode(),
            method="POST",
            headers={"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS):  # noqa: S310 (fixed http://127.0.0.1 URL)
            pass
    except Exception:  # noqa: S110 (fire and forget: a count that did not arrive changes nothing)
        pass


def report(name: str, kind: str, ok: bool = True) -> None:
    """Tell the app a connection was used (`name`: the connection; a Power BI dataset's `Finance/Sales
    model` counts for Finance). Nothing happens outside a Workbench kernel."""
    if not os.environ.get("SWISSARMYBENCH_KERNEL", ""):
        return
    base = name.split("/")[0].strip()
    if base:
        threading.Thread(target=_send, args=(base, kind, ok), daemon=True, name="sab-connection-use").start()


def _send_ran(body: dict[str, Any]) -> None:
    try:
        info = _read_info()
        if not info or not info.get("port") or not info.get("token"):
            return
        kernel = os.environ.get("SWISSARMYBENCH_KERNEL", "")
        request = urllib.request.Request(
            f"http://127.0.0.1:{int(info['port'])}/queries/history/ran",
            data=json.dumps(body).encode(),
            method="POST",
            headers={
                "Authorization": f"Bearer {info['token']}",
                "Content-Type": "application/json",
                "X-Kernel": kernel[:32],
            },
        )
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS):  # noqa: S310 (fixed http://127.0.0.1 URL)
            pass
    except Exception:  # noqa: S110 (fire and forget: an entry that did not arrive changes nothing)
        pass


def _rows_of(answer: Any) -> int | None:
    shape = getattr(answer, "shape", None)
    if isinstance(shape, tuple) and shape and isinstance(shape[0], int):
        return shape[0]
    return len(answer) if isinstance(answer, list) else None


class Ran:
    """`with connection_use.ran(text, "sql", connection) as said: said.answer = ...`: the query history told
    (in a Workbench kernel only) as the query ends: its time, its rows, or its error's words."""

    def __init__(self, text: str, language: str = "sql", connection: str | None = None) -> None:
        self.body: dict[str, Any] = {"text": text.rstrip(), "language": language, "connection": connection}
        self.answer: Any = None

    def __enter__(self) -> Ran:
        self._started = time.perf_counter()
        return self

    def __exit__(self, kind: Any, error: Any, trace: Any) -> None:
        if not os.environ.get("SWISSARMYBENCH_KERNEL", ""):
            return
        self.body["ms"] = round((time.perf_counter() - self._started) * 1000)
        if error is not None:
            self.body["error"] = str(error).strip().split("\n", 1)[0][:300] or type(error).__name__
        else:
            self.body["rows"] = _rows_of(self.answer)
        threading.Thread(target=_send_ran, args=(self.body,), daemon=True, name="sab-query-ran").start()


def ran(text: str, language: str = "sql", connection: str | None = None) -> Ran:
    return Ran(text, language, connection)
