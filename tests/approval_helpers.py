"""The user at the page answering the agent's approval requests, for the tests that need it. Made-up data."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any


@contextmanager
def answering(
    pending: Callable[[], list[dict[str, Any]]], answer: Callable[[str, bool], Any], approve: bool = True
) -> Iterator[list[dict[str, Any]]]:
    """The user at the page while the block runs: each approval request the agent makes is answered
    (Allow, or Deny), and kept, as the page's prompt showed it."""
    asked: list[dict[str, Any]] = []
    done = threading.Event()

    def watch() -> None:
        while not done.is_set():
            # A request answered a moment ago can still be listed until its asker moves on.
            for request in [r for r in pending() if r["id"] not in {a["id"] for a in asked}]:
                asked.append(request)
                answer(request["id"], approve)
            time.sleep(0.02)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield asked
    finally:
        done.set()
        watcher.join(5)
