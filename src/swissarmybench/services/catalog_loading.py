"""Catalogs that never slow a project's open (the owner, 2026-12-01: "I have a hunch our catalog builder is
what's killing the projects when I open. It could probably use a bit of dynamic SQL magic to speed it up and
load one schema at a time"; domain/catalog_loading.py has the rules).

  KNOWN        the first answer: the library's shared catalog (catalog/<connection>.json: what was last listed
               here or on a teammate's computer), put into the catalog store once the app's first window has
               settled and as a project opens, on the catalogs' own lane, marked known from the library
  A PIECE      from the source, through the connection's warm worker (one child process a connection, signed
               in once, closed when idle: services/blade_runs.py catalog_piece) and one of its slots, behind
               the user's own queries: its schemas (names and counts), then one schema's tables and columns
               when the tree opens it, a query or the agent names it, or the open project's own tables live in
               it (after the open, behind everything else). A kind that lists whole (its record's
               whole_listing) is read whole, lazily, on first use
  NEVER        at the app's start or a project's open from the source; nor a sign-in that opens a window by
               itself (the user's or the agent's own ask does); nor a failed connection again by itself: its
               one sentence is kept for the session with Retry

A catalog that arrives tells the pages (catalogs_changed; catalog_loading with each piece's state), so the SQL
cell's completion, the Connections tree, the Data Explorer, the ERD and the agent read it at once. Catalogs
stay in memory only; the shared catalog's file is written per schema (services/shared_catalog.py).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from swissarmybench.domain import catalog_loading as rules
from swissarmybench.domain import connection_kinds
from swissarmybench.domain import connections as connection_rules
from swissarmybench.domain.blades import Blade, BladeError
from swissarmybench.services.background import keep
from swissarmybench.services.blades import BladeService, NeedsValues
from swissarmybench.services.catalogs import CatalogService
from swissarmybench.services.connection_slots import BACKGROUND, calling_as
from swissarmybench.services.workspace import TimedOut, Workspace

# The known names wait for the app's first window (its page connected), then SETTLE_SECONDS more; with no
# window, START_WAIT_SECONDS from the start. A project's own schemas wait AFTER_OPEN_SECONDS past its open.
START_WAIT_SECONDS: float = 15.0
SETTLE_SECONDS: float = 2.0
AFTER_OPEN_SECONDS: float = 5.0
_POLL_SECONDS: float = 0.25

Rows = list[tuple[str, str, str, str, str, str, bool | None]]
Piece = Callable[[Blade, dict[str, Any]], Awaitable[dict[str, Any]]]
Known = Callable[[str], Awaitable[tuple[list[str], list[list[Any]]] | None]]


@dataclass
class _Connection:
    """What this session knows of one connection's catalog."""

    by_schema: bool = False
    listed: bool = False  # its schemas listed from the source
    read: dict[str, float] = field(default_factory=dict)  # schema (as the source spells it) -> read at
    failed: rules.Failure | None = None
    waiting: bool = False


class CatalogLoading:
    def __init__(
        self,
        ws: Workspace,
        blades: BladeService,
        catalogs: CatalogService,
        windows: Callable[[], int] = lambda: 1,
        piece: Piece | None = None,
        known: Known | None = None,
        forget: Callable[[str | None], Awaitable[None]] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.ws = ws
        self._windows = windows  # how many of the app's windows are open: the known names wait for the first
        self._blades = blades
        self._catalogs = catalogs
        self._enabled = ws.settings.auto_load_catalogs
        self._gate = asyncio.Semaphore(max(1, ws.settings.catalogs_at_once))
        self._piece = piece  # a piece from the connection's warm worker (services/blade_runs.py)
        self._known = known  # the shared catalog's rows of a connection (None: nothing known)
        self._forget = forget  # a connection's warm worker closed
        self._clock = clock
        self._of: dict[str, _Connection] = {}  # by name, case folded
        self._running: dict[tuple[str, str], asyncio.Task[Any]] = {}  # (name, piece) -> its load
        self._lock = asyncio.Lock()
        self._all_known: asyncio.Task[Any] | None = None
        # A catalog asked for (the completion's search, the agent's catalog_*) before anything of it is
        # here: the library's known names first, and every connection's put in behind it.
        catalogs.first_ask = self._first_ask
        catalogs.first_list = self._first_list

    # ===== what is known =====

    def _conn(self, name: str) -> _Connection:
        return self._of.setdefault(name.casefold(), _Connection())

    def state(self, name: str) -> dict[str, Any] | None:
        """loading, waiting (a window's sign-in: Load), failed (its sentence, its kind, Retry), or None:
        loaded, or never asked."""
        key = name.casefold()
        if any(k == key for k, _ in self._running):
            return {"state": "loading"}
        found = self._of.get(key)
        if found is None:
            return None
        if found.failed is not None:
            return found.failed.to_json()
        return rules.waiting_words() if found.waiting else None

    def pieces(self, name: str) -> dict[str, Any]:
        """What is loaded of a connection's catalog and how fresh, by name only (the agent's catalog_schemas,
        the screen, context.md): read a schema at a time or whole, each schema read when or known."""
        found = self._of.get(name.casefold()) or _Connection()
        info = self._catalogs.info(name)
        now = self._clock()
        known = info.known if info is not None else ""
        try:
            by_schema = found.by_schema or self._by_schema(self._blades.get(name))
        except KeyError:
            by_schema = found.by_schema
        return {
            "by_schema": by_schema,
            "known": known or ("source" if info is not None else "none"),
            "read": {s: rules.fresh_words(t, now) for s, t in sorted(found.read.items())},
        } | ({"state": self.state(name)} if self.state(name) else {})

    def _blade(self, name: str) -> Blade:
        blade = self._blades.get(name)
        if not connection_rules.has_catalog(connection_rules.connection_kind(blade.kind, blade.template)):
            raise BladeError(f"{blade.name} has no catalog to load.")
        if not blade.has_catalog:
            raise BladeError(f"{blade.name} has no catalog to load.")
        return blade

    def _by_schema(self, blade: Blade) -> bool:
        record = connection_kinds.engine(blade.dialect)
        return record is not None and record.by_schema and self._piece is not None

    # ===== the first answer: what the library already knows =====

    async def known(self, name: str) -> bool:
        """The shared catalog's names put in the store when nothing of the connection is there yet: whether
        anything is there now. Nothing is read from the source."""
        if self._catalogs.info(name) is not None:
            return True
        if self._known is None:
            return False
        found = await self._known(name)
        if not found or not found[1]:
            return False
        blade = self._blades.get(name)
        async with self._lock:
            if self._catalogs.info(name) is None:
                await self._catalogs.whole(blade.name, *found, blade.dialect, rules.KNOWN_SHARED)
        await self._catalogs.blade_refreshed()
        return True

    async def known_later(
        self, wait: float = START_WAIT_SECONDS, settle: float = SETTLE_SECONDS
    ) -> list[str]:
        """Every connection's known names, once the first window is open and its page has settled: the SQL
        cell's completion, the tree and the agent have names from the first minute, read from no source."""
        if not self._enabled:
            return []
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait
        while self._windows() == 0 and loop.time() < deadline:
            await asyncio.sleep(_POLL_SECONDS)
        if self._windows():
            await asyncio.sleep(settle)
        return await self.known_all()

    async def _first_ask(self, name: str) -> bool:
        try:
            self._blades.get(name)
        except KeyError:
            return False
        return await self.known(name)

    def _first_list(self) -> None:
        if self._enabled and self._all_known is None:
            self._all_known = keep(self.known_all(), "every connection's known catalog names")

    async def known_all(self) -> list[str]:
        """Every connection's known names put in the store (not one the user took away this session)."""
        made = []
        taken_away = self._catalogs.taken_away()
        for listed in self._blades.listing()["blades"]:
            if listed.get("connection") and listed.get("has_catalog"):
                name = str(listed["name"])
                if name.casefold() in taken_away:
                    continue
                if self._catalogs.info(name) is None and await self.known(name):
                    made.append(name)
        return made

    # ===== from the source, a piece at a time =====

    def load(self, name: str, who: str = "app", schema: str | None = None) -> dict[str, Any]:
        """Load a connection's catalog in the background now: one schema, or (none named) its schemas and
        every schema read before, or its whole listing for a kind that lists whole. Its state."""
        blade = self._blade(name)
        conn = self._conn(blade.name)
        conn.failed, conn.waiting = None, False
        self._start(blade.name, who, schema)
        return {"name": blade.name, **(self.state(blade.name) or {"state": "loaded"})}

    def retry(self, name: str, who: str = "user") -> dict[str, Any]:
        """A failed or waiting connection tried again on the user's or the agent's word."""
        return self.load(name, who)

    def _start(
        self, name: str, who: str, schema: str | None, wanted: bool = False
    ) -> asyncio.Task[Any] | None:
        """A piece's load started (or the one running); `wanted`: someone waits for it (a query, the tree),
        so it runs even with the loads by themselves switched off."""
        if not self._enabled and not wanted:
            return None
        piece = (name.casefold(), schema.casefold() if schema is not None else "")
        running = self._running.get(piece)
        if running is not None:
            return running
        with calling_as(BACKGROUND):  # behind the user's own queries on the connection's slots
            task = keep(self._load(name, who, schema), f"the catalog of a connection ({piece[1] or 'all'})")
        self._running[piece] = task
        task.add_done_callback(lambda done: self._running.pop(piece, None))
        return task

    async def ready(self, name: str, schemas: Sequence[str] = (), who: str = "user") -> bool:
        """Something of a connection's catalog there to answer with (a swap matches its tables there; a query
        resolves a name): known names, else its schemas listed (or its whole listing); `schemas`: those read
        from the source too, waited for. Whether anything is there now."""
        blade = self._blades.get(name)
        if not connection_rules.has_catalog(connection_rules.connection_kind(blade.kind, blade.template)):
            return False
        if not blade.has_catalog:
            return False
        if self._catalogs.info(blade.name) is None and not await self.known(blade.name):
            await self._wait(blade.name, who, None)
        for schema in schemas:
            if schema not in self._conn(blade.name).read:
                await self._wait(blade.name, who, schema)
        return self._catalogs.info(blade.name) is not None

    async def _wait(self, name: str, who: str, schema: str | None) -> None:
        task = self._start(name, who, schema, wanted=True)
        if task is not None:
            await asyncio.shield(task)

    async def schemas(self, name: str, who: str = "user") -> list[str]:
        """A connection's schemas as its source lists them (listed now when they are not yet)."""
        blade = self._blade(name)
        conn = self._conn(blade.name)
        if self._by_schema(blade) and not conn.listed:
            await self._wait(blade.name, who, None)
        found = await self._catalogs.schema_names(blade.name) or []
        return [str(s["schema"]) for s in found]

    async def load_schema(self, name: str, schema: str, who: str = "user") -> dict[str, Any]:
        """One schema read from the source now, waited for (the tree opening it): its state."""
        blade = self._blade(name)
        await self._wait(blade.name, who, schema)
        return {"name": blade.name, "schema": schema, **(self.state(blade.name) or {"state": "loaded"})}

    async def _load(self, name: str, who: str, schema: str | None) -> None:
        blade = self._blades.get(name)
        conn = self._conn(blade.name)
        if who == "app" and connection_rules.signs_in_interactively(blade.code):
            conn.waiting = True  # a window's sign-in never starts by itself
            await self._said(blade.name, "waiting")
            return
        if who == "app" and conn.failed is not None:
            return  # remembered for the session: Retry tries it again
        async with self._gate:
            await self._said(blade.name, "loading", schema)
            try:
                await self._read(blade, conn, schema)
                conn.failed = None
            except TimedOut:
                # Its slot's wait ran out, or it was cancelled (services/connection_slots.py): not the
                # catalog's failure; the one who asked hears why.
                await self._said(blade.name, "none", schema)
                raise
            except Exception as error:  # the source's own failure: kept to show, never raised here
                conn.failed = rules.failure(
                    str(error),
                    list(getattr(error, "missing", []) or []),
                    getattr(error, "missing_module", None),
                )
                await self._said(blade.name, "failed", schema)
                return
        await self._catalogs.blade_refreshed()
        await self._said(blade.name, "loaded", schema)

    async def _read(self, blade: Blade, conn: _Connection, schema: str | None) -> None:
        wanted = await asyncio.to_thread(self._blades.wanted_values, blade)  # the keyring: off the loop
        if wanted:
            raise NeedsValues(dict.fromkeys(wanted, ""))
        conn.by_schema = self._by_schema(blade)
        if not conn.by_schema:
            await self._whole(blade, conn)
            return
        if schema is None or not conn.listed:
            await self._list_schemas(blade, conn)
        if schema is None:
            schemas = [s for s in conn.read]  # Load: every schema read before, again
        else:
            schemas = [schema]
        for one in schemas:
            await self._one_schema(blade, conn, one)

    async def _whole(self, blade: Blade, conn: _Connection) -> None:
        answer = await self._ask(blade, {"op": "whole"})
        await self._catalogs.whole(blade.name, answer["columns"], answer["rows"], blade.dialect)
        conn.read = {"": self._clock()}
        conn.listed = True
        await self._listed(blade.name, None)

    async def _list_schemas(self, blade: Blade, conn: _Connection) -> None:
        answer = await self._ask(blade, {"op": "schemas"})
        if answer.get("whole"):  # its listing is the user's own: read whole
            conn.by_schema = False
            await self._whole(blade, conn)
            return
        listed = tuple((str(d or ""), str(s or ""), int(n or 0)) for d, s, n in answer["schemas"])
        await self._catalogs.declare(blade.name, blade.dialect, listed)  # known names stay till each is read
        conn.listed = True

    async def _one_schema(self, blade: Blade, conn: _Connection, schema: str) -> None:
        answer = await self._ask(blade, {"op": "schema", "schema": schema})
        await self._catalogs.put_schema(blade.name, schema, answer["columns"], answer["rows"])
        conn.read[schema] = self._clock()
        await self._listed(blade.name, schema)

    async def _ask(self, blade: Blade, request: dict[str, Any]) -> dict[str, Any]:
        if self._piece is None:
            raise BladeError("Catalogs are not read here (no catalog worker is wired).")
        return await self._piece(blade, request)

    async def _listed(self, name: str, schema: str | None) -> None:
        """A successful listing told (the shared catalog's file, per schema), never holding the load."""
        for listed in self._blades.tables_listed:
            keep(_awaited(listed(name, schema)), "the shared catalog after a listing")

    async def _said(self, name: str, state: str, schema: str | None = None) -> None:
        message: dict[str, Any] = {"type": "catalog_loading", "name": name, "state": state}
        if schema is not None:
            message["schema"] = schema
        found = self.state(name)
        if state == "failed" and found:
            message |= {k: v for k, v in found.items() if k != "state"}
        await self.ws.live.broadcast(message)

    # ===== the project and the library =====

    def project_opened(self, places: Iterable[tuple[str, str]], wait: float = AFTER_OPEN_SECONDS) -> None:
        """The open project's own tables, (connection, schema) each: their schemas read from the source after
        the open has finished, behind everything else (never a window's sign-in, never a failed one)."""
        wanted = sorted({(c, s) for c, s in places if c and s})
        if wanted and self._enabled:
            keep(self._after_open(wanted, wait), "the open project's catalogs")

    async def _after_open(self, wanted: list[tuple[str, str]], wait: float) -> None:
        await asyncio.sleep(wait)
        names = {str(b["name"]).casefold(): str(b["name"]) for b in self._blades.listing()["blades"]}
        for connection, schema in wanted:
            saved = names.get(connection.casefold())
            if saved is None:
                continue
            try:
                blade = self._blade(saved)
            except BladeError:
                continue
            if not await self.known(saved) and not self._by_schema(blade):
                continue  # a kind that lists whole waits for its first use
            if self._by_schema(blade) and schema not in self._conn(saved).read:
                task = self._start(saved, "app", schema)
                if task is not None:
                    try:
                        await asyncio.shield(task)
                    except Exception:  # noqa: S112 (said by its state; the next one goes on)
                        continue

    def saved(self, name: str) -> None:
        """A connection was saved: what was known of it goes (its code may name another server), its warm
        worker closes, and its schemas are listed again (the user is there, so any sign-in is too)."""
        self._of.pop(name.casefold(), None)
        if self._forget is not None:
            keep(_awaited(self._forget(name)), "a connection's catalog worker closed")
        try:
            self.load(name, "user")
        except BladeError:
            pass  # a vault, or code with no catalog command

    async def rescope(self, moved: bool = False) -> list[str]:
        """Another project's connections are in use (or this computer's): the catalogs of connections it
        does not have go. Nothing is read from a source (the owner, 2026-12-01: never at open); a failure
        stays remembered with its Retry. `moved`: the library folder moved: every warm worker closes too."""
        if moved and self._forget is not None:
            await self._forget(None)
        names = {str(b["name"]).casefold() for b in self._blades.listing()["blades"]}
        gone = []
        for loaded in self._catalogs.listing()["catalogs"]:
            if loaded.get("source") == "blade" and str(loaded["name"]).casefold() not in names:
                await self._catalogs.remove(str(loaded["name"]), "app")
                self._of.pop(str(loaded["name"]).casefold(), None)
                gone.append(str(loaded["name"]))
        return gone

    async def stop(self) -> None:
        """The app stopping: every warm catalog worker closed."""
        for task in list(self._running.values()):
            task.cancel()
        if self._forget is not None:
            await self._forget(None)


async def _awaited(work: Awaitable[None]) -> None:
    await work
