"""Nothing holds the event loop (the owner, 2026-12-01: "slow to open, slow to click anything even the Claude
code
button took 10 seconds"): every request waits for whatever the loop is doing, so a route that reads files,
walks a
folder, imports a package or starts a process on it holds every window. server/loop_watch.py watches the
loop's
beat; here its mark is 100 ms, and each of the pages' main GET routes is asked with a project of seven made-up
tables
open. A route that holds the loop past the mark fails, with what it was running.
"""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path
from typing import Any

import pyarrow as pa
from starlette.routing import Route

from tests.conftest import AUTH, make_client, push

MARK_SECONDS = 0.1

# Routes that are asked elsewhere, wait on purpose or need a page or process to answer.
SKIPPED = {
    "/processes",
    "/workbench/window",
    "/snapshots",
    "/claude/context/prompt",
    "/shutdown",
    "/session",
    "/",
    "/catalog",
    "/workbench",
}


def _made_up(rows: int, seed: int) -> pa.Table:
    return pa.table(
        {
            "id": list(range(rows)),
            "region": [f"R{(i * seed) % 7}" for i in range(rows)],
            "amount": [round((i * 37 + seed) % 1000 / 3.0, 2) for i in range(rows)],
        }
    )


def _routes(app: Any) -> list[str]:
    return sorted(
        r.path
        for r in app.routes
        if isinstance(r, Route)
        and "GET" in (r.methods or ())
        and "{" not in r.path
        and not r.path.startswith("/blazor")
        and r.path not in SKIPPED
    )


def _held(client: Any, watch: Any, path: str) -> str:
    """What one GET of `path` held the loop with ("" when nothing)."""
    watch.reset()
    client.get(path, headers=AUTH)
    time.sleep(0.12)  # the beat after the answer: the episode is reported once the loop is free
    for episode in watch.state()["episodes"]:
        ran = [f"{Path(f[0]).name}:{f[1]}" for f in episode["frames"] if "swissarmybench" in f[0]][-3:]
        return f"{episode['ms']} ms ({', '.join(ran) or 'no frame of ours'})"
    return ""


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def test_no_main_route_holds_the_event_loop(tmp_path: Path) -> None:
    with make_client(tmp_path, loop_lag_seconds=MARK_SECONDS) as client:
        watch = client.app.state.loop_watch  # type: ignore[attr-defined]
        watch.episodes = deque(maxlen=200)
        ok(
            client.post(
                "/project/new", json={"name": "larkfield", "path": str(tmp_path / "larkfield")}, headers=AUTH
            )
        )
        for n, name in enumerate(
            ("orders", "customers", "products", "stores", "regions", "returns", "suppliers")
        ):
            push(client, name, _made_up(2000 + n * 300, n + 3))
        ok(client.post("/project/save", json={}, headers=AUTH))
        ok(client.post("/project/close", json={"discard": True}, headers=AUTH))
        ok(client.post("/project/open", json={"path": str(tmp_path / "larkfield")}, headers=AUTH))
        held: list[str] = []
        for path in _routes(client.app):
            # Asked twice: a route doing slow work on the loop holds it each time; a moment the whole
            # computer was busy (the suite runs on several workers) holds it once.
            said = [_held(client, watch, path) for _ in range(2)]
            if all(said):
                held.append(f"{path}: {said[-1]}")
        assert held == []


def test_the_watch_reports_a_held_loop_with_what_ran(tmp_path: Path) -> None:
    """A route that sleeps on the loop: one `lag` line in the beta log, its frames and the request waiting."""
    with make_client(tmp_path, loop_lag_seconds=MARK_SECONDS) as client:
        app, beta = client.app, client.app.state.ctx.beta  # type: ignore[attr-defined]

        async def holds(request: Any) -> Any:
            from starlette.responses import JSONResponse

            time.sleep(0.4)  # the very thing the watch is for
            return JSONResponse({"held": True})

        app.router.routes.insert(0, Route("/test/holds", holds))  # type: ignore[attr-defined]
        client.get("/test/holds", headers=AUTH)
        time.sleep(0.2)
        lags = [e for e in beta._files.read() if e.get("kind") == "lag"]
        assert lags and lags[-1]["ms"] >= 300
        assert any(f.endswith(" in holds") for f in lags[-1]["frames"])
        assert "/test/holds" in lags[-1]["during"]
        assert ok(client.get("/beta", headers=AUTH))["loop"]["worst_ms"] >= 300
