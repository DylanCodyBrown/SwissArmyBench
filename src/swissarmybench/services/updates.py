"""Updates: is there a newer release, the Settings switch "Check for updates", and "Update to X".

The check is the one request that leaves the computer, by the owner's call (2026-11-16): at start and
every 30 minutes, PyPI's JSON for `swissarmybench`, then GitHub's latest release if PyPI cannot be read.
Nothing is sent but that request. With the switch off, nothing is sent at all.

"Update to X" (a page's status bar, the agent): it asks first only when something would be
lost (a notebook's unsaved changes, a running kernel), and the agent's always waits for the user's
Allow (it restarts the app). It saves nothing for the user. The helper (server/updater.py) waits for the
app to stop, installs with uv, and starts the new version; this server stops right after handing over.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from swissarmybench.domain import updates as rules
from swissarmybench.domain.updates import Release, UpdateError
from swissarmybench.services import background
from swissarmybench.services.ports import Approvals, Audit, Notifier
from swissarmybench.services.whats_new import WhatsNew, WhatsNewPort
from swissarmybench.services.workspace import Conflict


class ReleaseFeed(Protocol):
    """One GET of a release list's JSON (adapters/updates.py). Raises when it cannot be had."""

    def fetch(self, url: str) -> Any: ...


class UpdateSwitch(Protocol):
    """Check for updates, kept across restarts (update.json); None: never set (on)."""

    def read(self) -> bool | None: ...

    def write(self, on: bool) -> None: ...


class UpdateHelper(Protocol):
    """Starts the helper that installs `version` once this server has stopped (server/updater.py)."""

    def launch(self, version: str, source: str) -> None: ...


# What is open, for the question before an update:
# {"tables": [{"grid", "name"}], "documents": [{"key", "title", "unsaved"}], "unsaved": [titles],
#  "kernels": n}
OpenWork = Callable[[], Awaitable[dict[str, Any]]]

# The kinds of a Workbench window's document whose unsaved changes an update would lose.
DOCUMENT_KINDS = ("notebook", "script", "app")


async def what_is_open(
    tables: Callable[[], list[dict[str, Any]]],
    workbench_open: Callable[[], bool],
    ask_documents: Callable[[], Awaitable[Any]],
    unsaved: Callable[[], list[str]],
    kernels: Callable[[], int],
    wait: float = 3.0,
) -> dict[str, Any]:
    """What is open and what an update would lose (OpenWork): the open tables, the Workbench window's
    documents (when one is open and answers within `wait` seconds), the titles with unsaved changes (the
    window's, then what the extensions hold), the kernels running."""
    documents: list[dict[str, Any]] = []
    if workbench_open():
        try:
            answer = await asyncio.wait_for(ask_documents(), wait)
            listed = answer.get("documents", []) if isinstance(answer, dict) else []
            documents = [
                {
                    "key": d.get("index"),
                    "title": d.get("title"),
                    "unsaved": d.get("unsaved_changes") is True,
                }
                for d in listed
                if isinstance(d, dict) and d.get("kind") in DOCUMENT_KINDS
            ]
        except Exception:  # noqa: S110 (a window that does not answer lists nothing)
            pass
    titles = [str(d["title"]) for d in documents if d["unsaved"]] + unsaved()
    return {
        "tables": tables(),
        "documents": documents,
        "unsaved": list(dict.fromkeys(titles)),
        "kernels": kernels(),
    }


# Long enough for the answer to reach the asker before the server stops.
STOP_AFTER_SECONDS: float = 0.5


class Updates:
    # The app's lock (services/app_lock.py), set by the server: held from Update to X until the app stops.
    locks: Any = None

    async def _locked_until_stop(self, version: str, who: str) -> None:
        async with self.locks.held(
            f"Updating to {version}: Swiss Army Bench starts again by itself…", who=who
        ):
            await asyncio.sleep(STOP_AFTER_SECONDS + 120)

    def __init__(
        self,
        *,
        current: str,
        feeds: tuple[str, ...],
        feed: ReleaseFeed,
        switch: UpdateSwitch,
        helper: UpdateHelper,
        open_work: OpenWork,
        approvals: Approvals,
        audit: Audit,
        live: Notifier,
        stop: Callable[[], None],
        failed: dict[str, Any] | None = None,
        every_seconds: float = rules.CHECK_EVERY_SECONDS,
        clock: Callable[[], float] = time.time,
        whats_new: WhatsNewPort | None = None,
    ) -> None:
        self.current = rules.parse_version(current)
        # What's New (services/whats_new.py): the window after an update, read from the package's WHATSNEW.md.
        self.whats_new = WhatsNew(current, whats_new, live, audit) if whats_new is not None else None
        self.feeds = feeds
        self._feed = feed
        self._switch = switch
        self._helper = helper
        self._open_work = open_work
        self._approvals = approvals
        self._audit = audit
        self._live = live
        self._stop = stop
        self._every = every_seconds
        self._clock = clock
        self._offer: Release | None = None
        self._latest: Release | None = None
        self._checked: float | None = None
        self._error: str | None = None
        self._updating: str | None = None
        # The last update's failure (the helper's note), said until the next update or restart.
        self._failed = failed

    # ===== reading =====

    @property
    def on(self) -> bool:
        return self._switch.read() is not False

    def state(self) -> dict[str, Any]:
        offer = self._offer
        said: dict[str, Any] = {
            "current": str(self.current),
            "latest": str(self._latest.version) if self._latest else None,
            "available": offer is not None,
            "version": str(offer.version) if offer else None,
            "url": rules.release_page(str(offer.version)) if offer else None,
            "source": offer.source if offer else None,
            "check": self.on,
            "checked": self._checked,
            "updating": self._updating,
        }
        if self._error:
            said["error"] = self._error
        if self._failed:
            said["failed"] = self._failed
        return said

    async def open_work(self) -> dict[str, Any]:
        return await self._open_work()

    # ===== the switch and the check =====

    async def set(self, body: Any, who: str) -> dict[str, Any]:
        on = body.get("check") if isinstance(body, dict) else None
        if not isinstance(on, bool):
            raise ValueError('Send {"check": true} or {"check": false}.')
        self._switch.write(on)
        self._audit.write(who, "update_check", None, on=on)
        if not on and self._offer is not None:
            self._offer = None
            await self._tell()
        elif on:  # turned on: ask now
            await self.check()
        return self.state()

    async def check(self, asked: bool = False) -> dict[str, Any]:
        """Ask the release lists now. The six-hourly check sends nothing with the switch off; `asked`
        (Settings' Check for updates button, the agent's now) asks all the same: the user asked for it."""
        if (not self.on and not asked) or not self.feeds:
            return self.state()
        before = self._offer
        releases: list[Release] | None = None
        error = "No release list could be reached."
        for url in self.feeds:
            try:
                document = await asyncio.to_thread(self._feed.fetch, url)
                releases = rules.releases_from(url, document)
                break
            except UpdateError as problem:
                error = str(problem)
            except Exception:  # the network, a refused or slow answer: the next feed
                error = "No release list could be reached."
        self._checked = self._clock()
        if releases is None:
            self._error = error
        else:
            self._error = None
            allowed = [r for r in releases if self.current.is_prerelease or not r.version.is_prerelease]
            self._latest = max(allowed, key=lambda r: r.version._key()) if allowed else None
            self._offer = rules.offered(self.current, releases)
        if (before and str(before.version)) != (self._offer and str(self._offer.version)):
            await self._tell()
        return self.state()

    async def run_forever(self, after: float = 0.0) -> None:
        """`after` seconds from start (the first window drawn first: 2026-12-01), then every 30 minutes (the
        server's lifespan runs it; nothing with no feeds)."""
        if not self.feeds:
            return
        await asyncio.sleep(after)
        while True:
            try:
                await self.check()
            except Exception:  # noqa: S110 (a failed check is tried again at the next turn)
                pass
            await asyncio.sleep(self._every)

    async def _tell(self) -> None:
        await self._live.broadcast({"type": "update_changed", **self.state()})

    # ===== Update to X =====

    async def install(self, body: Any, who: str) -> dict[str, Any]:
        """Update to the offered version: {"version"?, "confirmed"?}. The user's always first answers
        {"confirm": {...}} (the restart warned of, with what would be lost; sent again with "confirmed": true:
        the owner, 2026-11-18); the agent's waits for the user's Allow."""
        body = body if isinstance(body, dict) else {}
        if self._updating:
            raise Conflict(f"Updating to {self._updating} already.")
        offer = self._offer
        if offer is None:
            raise Conflict("No update is available.")
        version = str(offer.version)
        asked = body.get("version")
        if asked is not None and (rules.try_version(asked) != offer.version):
            raise Conflict(f"The update available is {version}.")
        work = await self._open_work()
        at_risk = {"unsaved": list(work.get("unsaved", [])), "kernels": int(work.get("kernels", 0))}
        if who != "agent" and body.get("confirmed") is not True:
            return {"confirm": at_risk, "version": version}
        await self._approvals.allowed(
            who,
            subject=version,
            action="update the app to",
            detail=rules.update_question(version, at_risk),
            otherwise=f"the app was not updated to {version}",
        )
        self._helper.launch(version, offer.source)
        self._updating = version
        self._failed = None
        self._audit.write(who, "update", None, version=version, current=str(self.current))
        await self._live.broadcast({"type": "app_updating", "version": version})
        if self.locks is not None:  # every window locked until the app stops for the update
            background.keep(self._locked_until_stop(version, who), "the update's lock")
        asyncio.get_running_loop().call_later(STOP_AFTER_SECONDS, self._stop)
        return {"updating": version}
