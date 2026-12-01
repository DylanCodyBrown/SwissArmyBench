"""The ONE lock of the whole app (services/app_lock.py; the owner, 2026-12-01: "one uniform way to lock the
whole app when something is processing"): the server announces each long operation over the live socket
(start, progress, end, with its id and words), locks nest, a failure ends its lock with its sentence, Cancel
reaches the operation where it can stop, the agent's own lock says so, and the agent reads and cancels it.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from swissarmybench.services.app_lock import AppLocks

from .conftest import AUTH, make_client


class Heard:
    def __init__(self) -> None:
        self.notices: list[dict[str, Any]] = []

    async def broadcast(self, message: dict[str, Any]) -> None:
        self.notices.append(message)


def test_a_lock_says_start_progress_and_end_and_locks_nest() -> None:
    heard = Heard()
    locks = AppLocks(heard)

    async def run() -> None:
        async with locks.held("Opening larkfield…") as outer:
            async with locks.held("Installing 3 libraries…", who="agent") as inner:
                await inner.progress("pandas", 40)
                assert [lock["words"] for lock in locks.listing()["locks"]] == [
                    "Opening larkfield…",
                    "The agent: Installing 3 libraries…",
                ]
            assert locks.listing()["locked"] is True
            assert outer.id != inner.id
        assert locks.listing() == {"locks": [], "locked": False}

    asyncio.run(run())
    said = [(n["event"], n["words"], n.get("step"), n.get("percent")) for n in heard.notices]
    assert said == [
        ("start", "Opening larkfield…", "", None),
        ("start", "The agent: Installing 3 libraries…", "", None),
        ("progress", "The agent: Installing 3 libraries…", "pandas", 40),
        ("end", "The agent: Installing 3 libraries…", "pandas", 40),
        ("end", "Opening larkfield…", "", None),
    ]
    assert all(n["type"] == "app_lock" and n["id"].startswith("lock") for n in heard.notices)


def test_a_failure_ends_its_lock_with_its_one_sentence() -> None:
    heard = Heard()
    locks = AppLocks(heard)

    async def run() -> None:
        async with locks.held("Opening larkfield…"):
            raise ValueError("The folder is not there.\nTraceback lines never said")

    with pytest.raises(ValueError):
        asyncio.run(run())
    assert heard.notices[-1]["event"] == "end" and heard.notices[-1]["error"] == "The folder is not there."
    assert locks.listing()["locked"] is False


def test_cancel_reaches_the_operation_only_where_it_can_stop() -> None:
    heard = Heard()
    locks = AppLocks(heard)
    stopped: list[bool] = []

    async def stop() -> None:
        stopped.append(True)

    async def run() -> None:
        async with locks.held("Installing…", cancel=stop) as lock:
            assert lock.to_json(0)["cancellable"] is True
            assert (await locks.cancel(lock.id))["cancelled"] == lock.id
        async with locks.held("Opening…") as lock:
            with pytest.raises(ValueError, match="cannot be stopped"):
                await locks.cancel(lock.id)
        with pytest.raises(LookupError):
            await locks.cancel("lock999999")

    asyncio.run(run())
    assert stopped == [True]


def test_opening_a_project_locks_every_window_and_the_agent_reads_it(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        folder = tmp_path / "larkfield"
        assert client.post(
            "/project/new", json={"name": "larkfield", "path": str(folder)}, headers=AUTH
        ).is_success
        with client.websocket_connect(
            "/ws?page=home", headers={"Host": "127.0.0.1:8765"} | AUTH, subprotocols=["swissarmybench"]
        ) as socket:
            assert client.post("/project/close", json={"discard": True}, headers=AUTH).is_success
            assert client.post("/project/open", json={"path": str(folder)}, headers=AUTH).is_success
            locks: list[dict[str, Any]] = []
            while len([n for n in locks if n["event"] == "end"]) < 2:
                notice = json.loads(socket.receive_text())
                if notice.get("type") == "app_lock":
                    locks.append(notice)
        said = [(n["event"], n["words"]) for n in locks]
        assert said == [
            ("start", "Closing larkfield…"),
            ("end", "Closing larkfield…"),
            ("start", "Opening larkfield…"),
            ("end", "Opening larkfield…"),
        ]
        assert client.get("/app/locks", headers=AUTH).json() == {"locks": [], "locked": False}
        refused = client.post("/app/locks/lock1/cancel", headers=AUTH)
        assert refused.status_code >= 400
