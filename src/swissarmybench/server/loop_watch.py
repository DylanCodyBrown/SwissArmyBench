"""The event loop's lag, watched (the owner, 2026-12-01: "slow to click anything"): a request waits for
every other piece of work the loop is doing, so one route doing slow work on it holds every window.

A beat on the loop every TICK seconds says it is free; a thread of its own looks a little more often. When
the beat is late past the threshold, the thread takes the loop thread's stack there and then (what was
running), and once the beat comes back the episode is reported: how long the loop was held, the frames
(file:line, as the beta log writes them) and the routes in flight (their patterns). Nothing else is kept
but the worst lag since start and the last few episodes (GET /beta's `loop`; the tests' guard).
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import traceback
from collections import deque
from collections.abc import Callable
from typing import Any

TICK = 0.05

Report = Callable[[float, list[tuple[str, int | None, str]], list[str]], None]


class LoopWatch:
    def __init__(
        self,
        report: Report,
        threshold: float = 0.25,
        in_flight: Callable[[], list[str]] = list,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.threshold = threshold
        self._report = report
        self._in_flight = in_flight
        self._clock = clock
        self._beat = clock()
        self._loop_thread: int | None = None
        self._caught: tuple[float, list[tuple[str, int | None, str]], list[str]] | None = None
        self._stop = threading.Event()
        self._task: asyncio.Task[None] | None = None
        self._thread: threading.Thread | None = None
        self.worst_ms = 0.0
        self.episodes: deque[dict[str, Any]] = deque(maxlen=20)

    def start(self) -> None:
        """On the running loop: the beat as a task, the look as a thread (both end with stop())."""
        self._loop_thread = threading.get_ident()
        self._beat = self._clock()
        self._task = asyncio.get_running_loop().create_task(self._beating(), name="loop-watch")
        self._thread = threading.Thread(target=self._looking, name="sab-loop-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()

    async def _beating(self) -> None:
        while True:
            now = self._clock()
            late = now - self._beat - TICK
            self._beat = now
            if late * 1000 > self.worst_ms:
                self.worst_ms = late * 1000
            caught, self._caught = self._caught, None
            if caught is not None and late >= self.threshold:
                self._ended(late, caught)
            await asyncio.sleep(TICK)

    def _ended(self, late: float, caught: tuple[float, list[tuple[str, int | None, str]], list[str]]) -> None:
        _, frames, during = caught
        self.episodes.append({"ms": round(late * 1000), "frames": frames[-12:], "during": during})
        try:
            self._report(late * 1000, frames, during)
        except Exception:  # noqa: S110 (a watch must never break what it watches)
            pass

    def _looking(self) -> None:
        while not self._stop.wait(TICK / 2):
            held = self._clock() - self._beat
            if held >= self.threshold and self._caught is None:
                self._caught = (held, self._stack(), self._routes())

    def _routes(self) -> list[str]:
        try:
            return list(self._in_flight())[:10]
        except Exception:
            return []

    def _stack(self) -> list[tuple[str, int | None, str]]:
        frame = sys._current_frames().get(self._loop_thread or 0)
        if frame is None:
            return []
        return [(f.filename, f.lineno, f.name) for f in traceback.extract_stack(frame)]

    def reset(self) -> None:
        """The worst lag and the episodes forgotten (a test's guard, before each request)."""
        self.worst_ms = 0.0
        self.episodes.clear()

    def state(self) -> dict[str, Any]:
        return {
            "worst_ms": round(self.worst_ms),
            "threshold_ms": round(self.threshold * 1000),
            "episodes": list(self.episodes),
        }
