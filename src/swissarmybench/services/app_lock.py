"""ONE way the whole app is locked while something the user must wait for runs (the owner, 2026-12-01:
"work on one uniform way to lock the whole app when something is processing in the background").

The server owns the long operations: a use case holds a lock for as long as its work runs (`async with
locks.held("Opening larkfield…", who=who) as lock:`), and every window hears it over the live socket as the
`app_lock` notice (start, progress, end, each with its id and its words). The shell draws it once, over every
page, the rail and the status bar (the Blazor AppLock): dimmed, inert, its words, a step or a percentage when
known, how long it has run and Cancel when the operation can stop. Locks nest: the app is locked while any is
held. A lock always ends (the context's exit), a failure with its one sentence. Background work the user
need not wait for (catalog loads, checks, previews) never locks: it shows the thin progress bar at the top of
the page.

The agent's own long calls lock the user's windows the same way (`who: agent`, the words say so); `app_screen`
says the locks held; the agent cancels one through `app_lifecycle`'s `cancel` where the user can.
"""

from __future__ import annotations

import asyncio
import itertools
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

NOTICE = "app_lock"
_ids = itertools.count(1)


class Notifier(Protocol):
    async def broadcast(self, message: dict[str, Any]) -> None: ...


@dataclass
class Lock:
    """One lock held: what is happening in words, who started it, its step and its share when known."""

    id: str
    words: str
    who: str
    started: float
    cancel: Callable[[], Awaitable[None] | None] | None = None
    step: str = ""
    percent: int | None = None
    _locks: AppLocks | None = field(default=None, repr=False)

    def to_json(self, now: float) -> dict[str, Any]:
        return {
            "id": self.id,
            "words": self.words,
            "who": self.who,
            "seconds": round(now - self.started, 1),
            "step": self.step,
            "percent": self.percent,
            "cancellable": self.cancel is not None,
        }

    async def progress(self, step: str = "", percent: float | None = None, words: str | None = None) -> None:
        """A step said (and its share, 0 to 100, when known) to every window."""
        self.step = step[:200]
        self.percent = None if percent is None else max(0, min(100, round(percent)))
        if words:
            self.words = words[:200]
        if self._locks is not None:
            await self._locks.tell("progress", self)


class AppLocks:
    def __init__(
        self, live: Notifier, clock: Callable[[], float] = time.monotonic, least: float = 0.0
    ) -> None:
        self._live = live
        self._clock = clock
        self._held: dict[str, Lock] = {}
        # A stand-in for tests (SWISSARMYBENCH_LOCK_LEAST): every lock lasts at least this long, so a browser
        # test
        # sees one whatever the speed of the computer. 0 in the app.
        self._least = least

    def listing(self) -> dict[str, Any]:
        """The locks held now (a window that opens meanwhile, app_screen), oldest first."""
        now = self._clock()
        return {"locks": [lock.to_json(now) for lock in self._held.values()], "locked": bool(self._held)}

    async def tell(self, event: str, lock: Lock, error: str | None = None) -> None:
        message = {"type": NOTICE, "event": event, **lock.to_json(self._clock())}
        if error:
            message["error"] = error[:300]
        await self._live.broadcast(message)

    @asynccontextmanager
    async def held(
        self,
        words: str,
        who: str = "user",
        cancel: Callable[[], Awaitable[None] | None] | None = None,
    ) -> AsyncIterator[Lock]:
        """The app locked while the block runs; its end said with the failure's one sentence if it failed."""
        lock = Lock(f"lock{next(_ids)}", words[:200], who, self._clock(), cancel, _locks=self)
        if who == "agent" and not lock.words.startswith("The agent"):
            lock.words = f"The agent: {lock.words}"
        self._held[lock.id] = lock
        await self.tell("start", lock)
        error: str | None = None
        try:
            yield lock
        except BaseException as failed:
            error = (
                str(failed).strip().splitlines()[0][:300] if str(failed).strip() else type(failed).__name__
            )
            raise
        finally:
            left = self._least - (self._clock() - lock.started)
            if left > 0:
                await asyncio.sleep(left)
            self._held.pop(lock.id, None)
            await self.tell("end", lock, error)

    async def cancel(self, lock_id: str, who: str = "user") -> dict[str, Any]:
        """The lock's operation asked to stop (where it can); refused in one sentence where it cannot."""
        lock = self._held.get(str(lock_id))
        if lock is None:
            raise LookupError(f"No lock {lock_id} is held now.")
        if lock.cancel is None:
            raise ValueError(f"{lock.words} cannot be stopped: it ends by itself.")
        stopped = lock.cancel()
        if stopped is not None:
            await stopped
        await self.tell("progress", lock)
        return {"cancelled": lock.id, "by": who}
