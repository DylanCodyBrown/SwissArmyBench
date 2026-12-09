"""Catalogs (plan decision 17): a source database's names and types, loaded by the user (sab.load or
a blade's Refresh), browsed as a tree and searched. Readable by the agent: names and types, never
values. Only the user loads or removes one.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from swissarmybench.domain.catalogs import CatalogInfo, select_sql
from swissarmybench.services.datasets import TableReader
from swissarmybench.services.ports import BACKGROUND, INTERACTIVE
from swissarmybench.services.workspace import Workspace


class Workers(Protocol):
    """A pool that runs work by priority (adapters/database.py PriorityWorkers)."""

    async def run(self, priority: int, fn: Callable[..., Any], *args: Any) -> Any: ...


class Catalogs(Protocol):
    """The loaded catalogs in the locked database (adapters/catalogs.py). Each query takes the
    cursor it runs on."""

    def cursor(self) -> Any: ...

    def text_table(self, columns: list[str], rows: list[list[Any]]) -> Any: ...

    def load(
        self,
        cur: Any,
        name: str,
        table: Any,
        dialect: str | None = None,
        source: str = "load",
        known: str = "",
        listed_schemas: tuple[tuple[str, str, int], ...] = (),
    ) -> CatalogInfo: ...

    def put_schema(self, cur: Any, name: str, schema: str, table: Any, known: str = "") -> CatalogInfo: ...

    def declare(
        self, cur: Any, name: str, dialect: str | None, listed_schemas: tuple[tuple[str, str, int], ...]
    ) -> CatalogInfo: ...

    def remove(self, cur: Any, name: str) -> None: ...

    def all(self) -> list[CatalogInfo]: ...

    def get(self, name: str) -> CatalogInfo: ...

    def schemas(self, cur: Any, name: str) -> list[dict[str, Any]]: ...

    def shared_tables(self, cur: Any, name: str) -> set[str]: ...

    def places(self, cur: Any, name: str, limit: int = 50_000) -> list[tuple[str, str, str]]: ...

    def listing_rows(
        self, cur: Any, name: str, schema: str | None = None
    ) -> list[tuple[str, str, str, str, str, str, bool | None]]: ...

    def tables(
        self,
        cur: Any,
        name: str,
        schema: str,
        database: str | None = None,
        offset: int = 0,
        limit: int = 1000,
    ) -> dict[str, Any]: ...

    def columns(
        self, cur: Any, name: str, schema: str, table: str, database: str | None = None
    ) -> list[dict[str, Any]]: ...

    def search(self, cur: Any, name: str, text: str, limit: int = 50) -> dict[str, Any]: ...


class CatalogService:
    def __init__(
        self, ws: Workspace, catalogs: Catalogs, reader: TableReader, workers: Workers | None = None
    ) -> None:
        self.ws = ws
        self._catalogs = catalogs
        self._reader = reader
        # The catalogs' own lane (one thread of its own: a catalog's write never holds a grid's worker).
        self._workers = workers or ws.workers
        # A catalog asked for before anything of it is here: what the library already knows of it, put in
        # first (services/catalog_loading.py sets them: known, then every connection's in the background).
        self.first_ask: Callable[[str], Awaitable[bool]] | None = None
        self.first_list: Callable[[], None] | None = None
        # The catalogs the user or the agent took away this session, case folded: start-up's known names
        # leave them (services/catalog_loading.py); Load and first use still bring one.
        self._taken_away: set[str] = set()

    async def _first(self, name: str) -> None:
        if self.first_ask is not None and self.info(name) is None and name.casefold() not in self._taken_away:
            await self.first_ask(name)

    async def _on_worker(self, fn: Callable[[Any], Any]) -> Any:
        def job() -> Any:
            cursor = self._catalogs.cursor()
            try:
                return fn(cursor)
            finally:
                cursor.close()

        return await self._workers.run(INTERACTIVE, job)

    async def _behind(self, fn: Callable[[Any], Any]) -> Any:
        """A catalog's write on its lane, behind every read the pages wait on."""

        def job() -> Any:
            cursor = self._catalogs.cursor()
            try:
                return fn(cursor)
            finally:
                cursor.close()

        return await self._workers.run(BACKGROUND, job)

    async def _changed(self) -> None:
        await self.ws.live.broadcast({"type": "catalogs_changed"})

    def loaded_names(self) -> set[str]:
        return {i.name.casefold() for i in self._catalogs.all()}

    def taken_away(self) -> set[str]:
        """The catalogs the user or the agent removed this session (names case folded)."""
        return set(self._taken_away)

    def listing(self) -> dict[str, Any]:
        if self.first_list is not None:
            self.first_list()
        return {"catalogs": [i.to_json() for i in self._catalogs.all()]}

    async def load(
        self, name: str, arrow: bytes | None, payload: Any, dialect: str | None, who: str
    ) -> CatalogInfo:
        """Load one (sab.load): an Arrow stream or split JSON, like a push."""
        ws = self.ws
        if arrow is not None:
            table = await ws.workers.run(
                BACKGROUND, self._reader.arrow_stream_to_table, arrow, ws.settings.max_dataset_bytes
            )
        else:
            table = await ws.workers.run(BACKGROUND, self._reader.split_json_to_arrow, payload)
        info: CatalogInfo = await self._on_worker(
            lambda cur: self._catalogs.load(cur, name, table, dialect, "load")
        )
        ws.audit.write(who, "load_catalog", info.name)
        await self._changed()
        return info

    async def load_from_blade(
        self, name: str, columns: list[str], rows: list[list[Any]], dialect: str
    ) -> CatalogInfo:
        """A blade's Refresh: the rows its catalog command gave, as that blade's catalog."""
        table = await self._workers.run(BACKGROUND, self._catalogs.text_table, columns, rows)
        info: CatalogInfo = await self._behind(
            lambda cur: self._catalogs.load(cur, name, table, dialect, "blade")
        )
        return info

    async def whole(
        self,
        name: str,
        columns: list[str],
        rows: list[list[Any]],
        dialect: str,
        known: str = "",
        listed_schemas: tuple[tuple[str, str, int], ...] = (),
    ) -> CatalogInfo:
        """A connection's catalog as a whole (its rows, maybe none yet with its listed schemas), made on the
        catalogs' own lane, behind the pages' reads: the shared catalog's known names, or a whole listing."""
        table = await self._workers.run(BACKGROUND, self._catalogs.text_table, columns, rows)
        info: CatalogInfo = await self._behind(
            lambda cur: self._catalogs.load(cur, name, table, dialect, "blade", known, listed_schemas)
        )
        return info

    async def put_schema(
        self, name: str, schema: str, columns: list[str], rows: list[list[Any]], known: str = ""
    ) -> CatalogInfo:
        """One schema's rows in place of the ones the catalog had for it: one Arrow append, on the catalogs'
        own lane, behind the pages' reads."""
        table = await self._workers.run(BACKGROUND, self._catalogs.text_table, columns, rows)
        info: CatalogInfo = await self._behind(
            lambda cur: self._catalogs.put_schema(cur, name, schema, table, known)
        )
        return info

    async def declare(
        self, name: str, dialect: str, listed_schemas: tuple[tuple[str, str, int], ...]
    ) -> CatalogInfo:
        """A catalog's schemas as its source lists them, its rows kept (none yet: an empty one made)."""
        info: CatalogInfo = await self._behind(
            lambda cur: self._catalogs.declare(cur, name, dialect, listed_schemas)
        )
        return info

    def info(self, name: str) -> CatalogInfo | None:
        try:
            return self._catalogs.get(name)
        except KeyError:
            return None

    async def blade_refreshed(self) -> None:
        await self._changed()

    async def remove(self, name: str, who: str) -> dict[str, Any]:
        await self._on_worker(lambda cur: self._catalogs.remove(cur, name))
        if who != "app":
            self._taken_away.add(name.casefold())
        self.ws.audit.write(who, "remove_catalog", name)
        await self._changed()
        return {"removed": name}

    async def schemas(self, name: str) -> dict[str, Any]:
        await self._first(name)
        info = self._catalogs.get(name)
        found = await self._on_worker(lambda cur: self._catalogs.schemas(cur, name))
        return {"catalog": info.to_json(), "schemas": found}

    async def shared_tables(self, name: str) -> set[str]:
        """The table names several of the catalog's schemas hold, casefolded; none when the catalog
        is not loaded (a Power BI workspace's tables open under their own names until it is)."""
        try:
            self._catalogs.get(name)
        except KeyError:
            return set()
        found: set[str] = await self._on_worker(lambda cur: self._catalogs.shared_tables(cur, name))
        return found

    async def titles(self, name: str) -> dict[tuple[str, str, str], str]:
        """What the source said of each table, by (database, schema, table): a Dataverse table's display
        name, a Delta table's version and size. None said: {}."""
        try:
            info = self._catalogs.get(name)
        except KeyError:
            return {}
        return {(d, s, t): words for d, s, t, words in info.titles}

    async def places(self, name: str) -> list[tuple[str, str, str]] | None:
        """Every table of a loaded catalog as (database, schema, table); None when it is not loaded."""
        try:
            self._catalogs.get(name)
        except KeyError:
            return None
        found: list[tuple[str, str, str]] = await self._on_worker(
            lambda cur: self._catalogs.places(cur, name)
        )
        return found

    async def listing_rows(
        self, name: str, schema: str | None = None
    ) -> list[tuple[str, str, str, str, str, str, bool | None]] | None:
        """Every column of a loaded catalog (database, schema, table, kind, column, type, nullable): names and
        types only (`schema`: that one schema's); None when it is not loaded."""
        try:
            self._catalogs.get(name)
        except KeyError:
            return None
        found: list[tuple[str, str, str, str, str, str, bool | None]] = await self._on_worker(
            lambda cur: self._catalogs.listing_rows(cur, name, schema)
        )
        return found

    async def schema_names(self, name: str) -> list[dict[str, Any]] | None:
        """The loaded catalog's schemas (a Power BI workspace's datasets), each with its note; None
        when the catalog is not loaded."""
        try:
            self._catalogs.get(name)
        except KeyError:
            return None
        found: list[dict[str, Any]] = await self._on_worker(lambda cur: self._catalogs.schemas(cur, name))
        return found

    async def tables(
        self, name: str, schema: str, database: str | None, offset: int, limit: int
    ) -> dict[str, Any]:
        await self._first(name)
        found: dict[str, Any] = await self._on_worker(
            lambda cur: self._catalogs.tables(cur, name, schema, database, offset, limit)
        )
        return found

    async def columns(
        self, name: str, schema: str, table: str | None, database: str | None
    ) -> dict[str, Any]:
        """A table's columns, with a first SELECT in the source's dialect."""
        await self._first(name)
        info = self._catalogs.get(name)
        if not table:
            raise ValueError("Name the table: ?schema=...&table=...")
        found = await self._on_worker(lambda cur: self._catalogs.columns(cur, name, schema, table, database))
        if not found:
            raise LookupError(f"No table {table!r} in schema {schema!r} of the catalog {info.name!r}.")
        # Unity Catalog's three parts always: a warehouse's default catalog need not be the table's.
        named = info.databases > 1 or info.dialect == "databricks"
        named_database = database if database and named else ""
        select = select_sql(info.dialect, named_database, schema, table, [c["column"] for c in found])
        return {
            "dialect": info.dialect,
            "schema": schema,
            "table": table,
            "columns": found,
            "select": select,
        }

    async def search(self, name: str, text: str, limit: int) -> dict[str, Any]:
        await self._first(name)
        found: dict[str, Any] = await self._on_worker(
            lambda cur: self._catalogs.search(cur, name, text, limit)
        )
        return found
