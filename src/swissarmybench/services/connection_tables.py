"""A connection's tables (domain/connection_tables.py: what a connection is): the contract's two calls,
`places` (list its tables) and `read` (read one), for every kind of connection, and on them DuckDB SQL
that names a table by its connection (`SELECT * FROM [Finance Captive].model_Report`), the Connections
page's tree, and Open all of a dataset's tables.

Listing is the connection's loaded catalog (catalog_loading loads it on first use, its state visible);
reading is the same path as Open as grid (services/connections.py read_place: the connection's own query,
DAX on Power BI, T-SQL on Dataverse's SQL endpoint, a Python connection's Read a table, a file's reader),
with the connection's Rows to open. Each read is kept for the session by (connection, place, limit), with
when it was read; Refresh drops them. Nothing is written to disk; no secret is in a query or an answer.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from swissarmybench.domain import catalog_loading as catalog_rules
from swissarmybench.domain import connection_kinds, lakes
from swissarmybench.domain import connection_sql as sql_rules
from swissarmybench.domain import connection_tables as rules
from swissarmybench.domain import connection_usage as usage_rules
from swissarmybench.domain.blades import BladeError
from swissarmybench.domain.catalogs import normalize_dialect
from swissarmybench.domain.connection_swap import Place
from swissarmybench.services.connections import ConnectionService, TableRead
from swissarmybench.services.ports import BACKGROUND
from swissarmybench.services.workspace import Workspace

MAX_KEPT: int = 64  # reads kept for the session (the oldest goes first)
MAX_OPEN_ALL: int = 200  # tables Open all opens at once
ALIAS = "alias"  # a project's dataset connection name, resolved through its setting (services/hooks.py)
ALIASED = frozenset({ALIAS, "sandbox"})  # read through an alias object: the project's own (the Sandbox too)


class Places(Protocol):
    """The loaded catalogs (services/catalogs.py)."""

    async def schema_names(self, name: str) -> list[dict[str, Any]] | None: ...

    async def places(self, name: str) -> list[tuple[str, str, str]] | None: ...

    async def shared_tables(self, name: str) -> set[str]: ...

    async def titles(self, name: str) -> dict[tuple[str, str, str], str]: ...

    async def columns(
        self, name: str, schema: str, table: str | None, database: str | None
    ) -> dict[str, Any]: ...


class Loading(Protocol):
    """Catalogs that load themselves (services/catalog_loading.py)."""

    async def ready(self, name: str, schemas: Sequence[str] = (), who: str = "user") -> bool: ...

    def state(self, name: str) -> dict[str, Any] | None: ...

    def pieces(self, name: str) -> dict[str, Any]: ...

    async def load_schema(self, name: str, schema: str, who: str = "user") -> dict[str, Any]: ...


@dataclass
class Kept:
    id: str
    connection: str
    place: Place
    read: TableRead
    read_at: float
    pushed: sql_rules.Pushed = field(default_factory=sql_rules.Pushed)

    def to_json(self, cached: bool) -> dict[str, Any]:
        return {
            "id": self.id,
            "connection": self.connection,
            "place": self.place.to_json(),
            "sent": self.pushed.to_json(),  # its columns, filters and LIMIT, as the source was asked
            "rows": self.read.shown,
            "total": self.read.total,
            "cut": isinstance(self.read.total, int) and self.read.total > self.read.shown,
            "read_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.read_at)),
            "cached": cached,
        } | ({"read_with": lakes.read_with(self.read.how)} if self.read.how else {})


@dataclass
class Prepared:
    """A query with its connections' tables read: the SQL to run (each named as `__sab_conn_<n>`), the
    tables by those names, and what was read (for the answer: rows, read at, from the session's reads)."""

    sql: str
    tables: dict[str, Any] = field(default_factory=dict)
    reads: list[dict[str, Any]] = field(default_factory=list)


class ConnectionTables:
    def __init__(
        self,
        ws: Workspace,
        connections: ConnectionService,
        catalogs: Places,
        loading: Loading,
        to_bytes: Callable[[Any], bytes] = lambda table: b"",
        aliases: Callable[[], Mapping[str, Any]] = lambda: {},
    ) -> None:
        self.ws = ws
        self._to_bytes = to_bytes  # a table as an Arrow IPC stream (adapters/datasets.py)
        # A project's dataset connection names resolving through its own setting (services/hooks.py).
        self._aliases = aliases
        self._connections = connections
        self._catalogs = catalogs
        self._loading = loading
        self._kept: OrderedDict[tuple[str, str, str, str, str], Kept] = OrderedDict()
        self._by_id: dict[str, Kept] = {}
        self._lock = asyncio.Lock()
        self._next = 0

    # ===== which connections, and what kind =====

    def names(self) -> list[str]:
        """Every saved connection's name (a key vault's too, so naming one in SQL says it has no tables),
        and the open project's dataset connection names (an alias resolving through its setting)."""
        saved = [str(c["name"]) for c in self._connections.listing()["connections"]]
        taken = {n.casefold() for n in saved}
        return saved + [a for a in self._aliases() if a.casefold() not in taken]

    def alias(self, name: str) -> tuple[str, Any] | None:
        """A dataset connection name that resolves through the open project's setting (not a saved one)."""
        if any(
            str(c["name"]).casefold() == name.casefold() for c in self._connections.listing()["connections"]
        ):
            return None
        for key, value in self._aliases().items():
            if key.casefold() == name.casefold():
                return key, value
        return None

    async def alias_dax(self, name: str, query: str) -> tuple[Any, str]:
        """DAX on the project's dataset connection, through what it reads now: the rows and its words."""
        found = self.alias(name)
        if found is None:
            raise LookupError(f"No dataset connection is named {name!r} in the open project.")
        key, alias = found
        table = await alias.dax(query)
        self.ws.audit.write("app", "dataset_alias_dax", key, rows=int(table.num_rows))
        return table, str(alias.words())

    def kind(self, name: str) -> tuple[str, str]:
        """A connection's saved name and its tables kind (domain/connection_tables.py TABLE_KINDS)."""
        aliased = self.alias(name)
        if aliased is not None:  # the project's dataset alias, or the Sandbox (its own kind)
            return aliased[0], str(getattr(aliased[1], "tables_kind", ALIAS))
        blade, _ = self._connections.blade(name)
        found = rules.tables_kind(
            blade.kind, blade.template, blade.dialect, blade.catalog_language, blade.tags, blade.code
        )
        if found is None:
            reason = rules.no_tables_reason(blade.kind, blade.template)
            raise sql_rules.ConnectionSqlError(f"{blade.name} has no tables: {reason}.")
        return blade.name, found

    # ===== the contract: list, read =====

    async def places(self, name: str, parts: Sequence[str] = ()) -> list[Place]:
        """A connection's tables (its catalog, what is known of it first; the schemas `parts` names read from
        the source now, a schema at a time)."""
        saved, kind = self.kind(name)
        alias = self.alias(saved) if kind in ALIASED else None
        if alias is not None:
            return [Place("", "", t) for t in await alias[1].tables()]
        found = await self._catalogs.places(saved)
        if found is None or parts:
            listed = [str(s["schema"]) for s in await self._catalogs.schema_names(saved) or []]
            await self._loading.ready(saved, catalog_rules.schemas_named(parts, listed))
            found = await self._catalogs.places(saved)
        if found is None:
            state = self._loading.state(saved) or {}
            why = f": {state['error']}" if state.get("error") else ""
            raise sql_rules.ConnectionSqlError(
                f"{saved}'s tables could not be listed (its catalog did not load{why})."
            )
        return [Place(*p) for p in found]

    async def resolved(self, name: str, kind: str, parts: Sequence[str]) -> Place:
        """The table `[name].<parts>` names: from what is known, else each schema not read yet read from the
        source in turn until it is found (a bare name in a database of many schemas)."""
        try:
            return rules.resolve(name, kind, parts, await self.places(name, parts))
        except sql_rules.ConnectionSqlError:
            if not self._loading.pieces(name).get("by_schema"):
                raise
        for group in await self._catalogs.schema_names(name) or []:
            if group.get("loaded") is False:
                await self._loading.load_schema(name, str(group["schema"]))
                try:
                    return rules.resolve(
                        name, kind, parts, [Place(*p) for p in await self._catalogs.places(name) or []]
                    )
                except sql_rules.ConnectionSqlError:
                    continue
        return rules.resolve(name, kind, parts, await self.places(name))

    async def listed(self, name: str, most: int = 500) -> list[str] | None:
        """A connection's tables as DuckDB SQL names them (`[Conn].table`), only when its catalog is
        already loaded (None: not yet; nothing is loaded for asking): a picker's list."""
        saved, kind = self.kind(name)
        found = await self._catalogs.places(saved)
        if found is None:
            return None
        places = [Place(*p) for p in found]
        shared = [
            t
            for t in {p.table.casefold() for p in places}
            if sum(q.table.casefold() == t for q in places) > 1
        ]
        return sorted({rules.copy_name(saved, p, kind, shared) for p in places})[:most]

    async def read_named(self, reference: str) -> Any:
        """One table named as DuckDB SQL names it (`[Conn].table`) read whole, through the same read as a
        query's (so through that connection's query limit and its line): its Arrow table."""
        if not re.fullmatch(r"\[[^\[\];]{1,120}\]\.[^;]{1,300}", reference or ""):
            raise sql_rules.ConnectionSqlError("Name a connection's table as [Connection].table.")
        # One reference, checked above (no statement of its own), read as a query names it.
        prepared = await self.prepare(f"SELECT * FROM {reference}")  # noqa: S608
        if len(prepared.tables) != 1:
            raise sql_rules.ConnectionSqlError(f"{reference[:120]} names no connection's table.")
        return next(iter(prepared.tables.values()))

    async def read(
        self, name: str, place: Place, pushed: sql_rules.Pushed | None = None
    ) -> tuple[Kept, bool]:
        """One table read for a query: every row it needs, with what was sent to the source (`pushed`: its
        columns, filters, a safe LIMIT), or the session's read of it by the same request to the source:
        the read, and whether it was kept from before. Never the connection's first rows only: past the
        query limit (settings) it is refused, with how to narrow it."""
        saved, kind = self.kind(name)
        sent = pushed or sql_rules.Pushed()
        alias = self.alias(saved) if kind in ALIASED else None
        key = (
            (saved + (" · " + str(alias[1].words()) if alias else "")).casefold(),
            place.database.casefold(),
            place.schema.casefold(),
            place.table.casefold(),
            sent.key(),
        )
        async with self._lock:
            kept = self._kept.get(key)
            if kept is not None:
                self._kept.move_to_end(key)
                return kept, True
        most = self.ws.settings.max_connection_query_rows
        if alias is not None:  # read whole, through what the alias reads now
            table = await alias[1].read(place.table)
            shown = int(table.num_rows)
            if shown > most:
                raise BladeError(sql_rules.too_many(saved, place.table, shown, most, False))
            read = TableRead(place.table, table, None, shown, shown, saved, dax=True)
        else:
            read = await self._connections.read_for_query(saved, place.to_json(), sent, most)
        async with self._lock:
            self._next += 1
            kept = Kept(f"r{self._next}", saved, place, read, time.time(), sent)
            self._kept[key] = kept
            self._by_id[kept.id] = kept
            while len(self._kept) > MAX_KEPT:
                _, old = self._kept.popitem(last=False)
                self._by_id.pop(old.id, None)
        self.ws.audit.write("app", "connection_table_read", saved, rows=read.shown)
        return kept, False

    def kept(self, read_id: str) -> Kept:
        found = self._by_id.get(read_id)
        if found is None:
            raise LookupError("That read is no longer kept: run the query again.")
        return found

    async def arrow(self, read_id: str) -> bytes:
        """A kept read as an Arrow IPC stream, for a Workbench kernel's DuckDB (client/sql_cell.py)."""
        table = self.kept(read_id).read.table
        found: bytes = await self.ws.workers.run(BACKGROUND, self._to_bytes, table)
        return found

    async def to_arrow(self, table: Any) -> bytes:
        found: bytes = await self.ws.workers.run(BACKGROUND, self._to_bytes, table)
        return found

    def reads(self) -> dict[str, Any]:
        """The session's reads, newest first (what Refresh would drop)."""
        return {"reads": [k.to_json(True) for k in reversed(self._kept.values())]}

    async def refresh(self, name: str | None = None) -> dict[str, Any]:
        """Drop the session's reads (one connection's, or every one): the next query reads again."""
        async with self._lock:
            dropped = [
                k for k, v in self._kept.items() if name is None or v.connection.casefold() == name.casefold()
            ]
            for key in dropped:
                self._by_id.pop(self._kept.pop(key).id, None)
        return {"dropped": len(dropped)}

    # ===== DuckDB SQL naming a connection's table =====

    async def prepare(self, text: str) -> Prepared:
        """Each connection's table the query names read (or kept from before), and the query pointed at
        them. A query naming none comes back as it was."""
        names = self.names()
        if not names or not sql_rules.might_name(text, names):
            return Prepared(text)
        quoted = sql_rules.quote_brackets(text, names)
        found = sql_rules.references(quoted, names)
        if not found:
            return Prepared(text)
        targets: dict[tuple[str, ...], str] = {}
        prepared = Prepared("")
        for number, ref in enumerate(found):
            _, kind = self.kind(ref.connection)
            place = await self.resolved(ref.connection, kind, ref.parts)
            known = await self._known(ref.connection, place)
            # Columns and filters go to a SQL source, and to the lake and SharePoint kinds' own reads
            # (DuckDB's pushdown, Graph's $select and $filter); DAX, Python, files and the Web API read whole.
            how = connection_kinds.get(kind)  # its record: read in its own SQL, or filters its own read takes
            sql_source = how is not None and (how.reads_with == "sql" or how.filters == "structured")
            pushed = (
                sql_rules.pushdown(quoted, names, ref, known, self._dialect(ref.connection))
                if sql_source
                else sql_rules.Pushed()
            )
            kept, cached = await self.read(ref.connection, place, pushed)
            target = sql_rules.target_name(number)
            targets[ref.key] = target
            prepared.tables[target] = kept.read.table
            prepared.reads.append(
                kept.to_json(cached)
                | {"name": target, "as": "[" + ref.connection + "]." + ".".join(ref.parts)}
            )
        prepared.sql = sql_rules.rewrite(quoted, names, targets)
        return prepared

    async def columns_of(self, name: str, parts: Sequence[str]) -> list[str]:
        """The columns of the table `[name].<parts>` names, as its catalog spells them (none known: []): a
        Power Query file's source (services/m_files.py) asks before anything is read."""
        saved, kind = self.kind(name)
        place = await self.resolved(saved, kind, tuple(parts))
        return await self._known(saved, place)

    async def _known(self, name: str, place: Place) -> list[str]:
        """The table's columns as its catalog spells them (none known: every column is read)."""
        try:
            found = await self._catalogs.columns(name, place.schema, place.table, place.database or None)
        except (KeyError, LookupError, ValueError):
            return []
        return [
            str(c["column"])
            for c in found.get("columns", [])
            if c.get("column") and "measure" not in str(c.get("type") or "")
        ]

    def _dialect(self, name: str) -> str:
        blade, _ = self._connections.blade(name)
        return normalize_dialect(blade.dialect)

    # ===== the Connections page's tree =====

    async def describe(self, name: str, place: Place) -> dict[str, Any]:
        """One table of a loaded catalog for the Catalog page's detail side: its name in DuckDB SQL and its
        columns (name, type, nulls, description), as the catalog has them. Names only."""
        saved, kind = self.kind(name)
        if await self._catalogs.places(saved) is None:
            raise LookupError(f"{saved}'s catalog is not loaded yet: load it (connections_load_catalog).")
        shared = await self._catalogs.shared_tables(saved)
        found = await self._catalogs.columns(saved, place.schema, place.table, place.database or None)
        return {
            "connection": saved,
            "kind": kind,
            "sql": rules.copy_name(saved, place, kind, shared),
            "columns": [
                {
                    "name": c["column"],
                    "type": c.get("type"),
                    "nullable": c.get("nullable"),
                    "description": c.get("description"),
                }
                for c in found["columns"]
            ],
        }

    async def tree(self, name: str, load: bool = True, who: str = "user") -> dict[str, Any]:
        """A connection's tables as a tree: groups (a Power BI workspace's datasets, a database's schemas)
        and their tables, each with its name for SQL. `load`: what is known of its catalog put there first
        (the library's names, else its schemas listed; a kind that lists whole, read whole). A schema listed
        but not read yet comes with its count and no tables: tree_schema reads it."""
        saved, kind = self.kind(name)
        aliased = self.alias(saved) if kind in ALIASED else None
        if aliased is not None:  # the project's own tables (the Sandbox's): listed now, nothing to load
            names = await aliased[1].tables()
            tables = [Place("", "", t).to_json() | {"sql": f"[{saved}].{t}"} for t in names]
            return {
                "connection": saved,
                "kind": kind,
                "group_facts": usage_rules.group_facts(kind),
                "group": "schema",
                "state": {"state": "loaded"},
                "groups": [{"database": "", "schema": "", "tables": tables, "count": len(tables)}],
            }
        if load:
            try:
                await self._loading.ready(saved, who=who)  # known names, else its schemas listed
            except BladeError:
                pass
        found = await self._catalogs.places(saved)
        pieces = self._loading.pieces(saved)
        state = self._loading.state(saved) or (
            {"state": "loaded"} if found is not None else {"state": "none"}
        )
        word = connection_kinds.group_word(kind)  # what its tables are grouped by: dataset, list, folder
        return {
            "connection": saved,
            "kind": kind,
            "group_facts": usage_rules.group_facts(kind),  # its groups' icon and actions, as data
            "group": word,
            "state": state,
            "known": pieces["known"],  # "shared": the library's names, until the source is read
            "groups": await self._groups(saved, kind, found, pieces),
        }

    async def tree_schema(
        self, name: str, schema: str, who: str = "user", database: str = ""
    ) -> dict[str, Any]:
        """One schema of a connection's tree read from its source now (the tree opening it): its tables.
        `database`: the one of that name in this database (Databricks' catalogs: the same schema's name in
        two of them is two places; the source reads both at once)."""
        saved, kind = self.kind(name)
        await self._loading.load_schema(saved, schema, who)
        state = self._loading.state(saved) or {"state": "loaded"}
        if state.get("state") == "failed":
            raise sql_rules.ConnectionSqlError(
                f"{saved}'s schema {schema} could not be read: {state['error']}"
            )
        found = [
            p for p in await self._catalogs.places(saved) or [] if p[1] == schema and database in ("", p[0])
        ]
        groups = await self._groups(saved, kind, found, self._loading.pieces(saved))
        return groups[0] if groups else {"database": database, "schema": schema, "tables": [], "count": 0,
                                         "loaded": True}  # fmt: skip

    async def _groups(
        self, saved: str, kind: str, found: Sequence[tuple[str, str, str]] | None, pieces: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """The tree's groups: each schema with its tables as known, and a listed schema not read yet with its
        count and no tables (`loaded` false: its tables are read when it is opened)."""
        shared = await self._catalogs.shared_tables(saved) if found else set()
        # What the source says of each table (a Delta table's version, size and partitions; a sheet).
        titles = await self._catalogs.titles(saved) if found else {}

        def grouped() -> dict[tuple[str, str], list[dict[str, Any]]]:
            groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
            for database, schema, table in found or []:
                place = Place(database, schema, table)
                words = titles.get((database, schema, table))
                groups.setdefault((database, schema), []).append(
                    place.to_json()
                    | {"sql": rules.copy_name(saved, place, kind, shared)}
                    | ({"title": words} if words else {})
                )
            return groups

        groups = await asyncio.to_thread(grouped)  # every table's name for SQL: 8,000 of them hold the loop
        read = pieces.get("read") or {}
        # A schema at a time: a schema not read from its source this session comes with its count only (its
        # known names stay in the catalog for search and SQL): the page draws and parses only what is opened.
        lazy = bool(pieces.get("by_schema")) and len(groups) > 1
        out = [
            {"database": d, "schema": s, "tables": [], "count": len(tables), "loaded": False}
            if lazy and s not in read
            else {"database": d, "schema": s, "tables": tables, "count": len(tables), "loaded": True}
            | ({"fresh": read[s]} if s in read else {})
            for (d, s), tables in groups.items()
        ]
        if pieces.get("by_schema") and found is not None:
            for listed in await self._catalogs.schema_names(saved) or []:
                if listed.get("loaded") is False:
                    out.append({"database": listed["database"], "schema": listed["schema"], "tables": [],
                                "count": int(listed.get("tables") or 0), "loaded": False})  # fmt: skip
        return out

    async def open_dataset(self, name: str, dataset: str, who: str) -> dict[str, Any]:
        """Every table of one of a connection's datasets (or schemas) as its own grid."""
        saved, _ = self.kind(name)
        if not dataset.strip():
            raise ValueError("Name the dataset (or schema) whose tables to open.")
        tables = [p for p in await self.places(saved) if p.schema.casefold() == dataset.strip().casefold()]
        if not tables:
            raise sql_rules.ConnectionSqlError(f"{saved} has no dataset or schema {dataset!r} with tables.")
        if len(tables) > MAX_OPEN_ALL:
            raise sql_rules.ConnectionSqlError(
                f"{dataset} has {len(tables)} tables: Open all opens at most {MAX_OPEN_ALL} at once."
            )
        opened: list[dict[str, Any]] = []
        failed: list[dict[str, str]] = []
        for place in tables:
            body = place.to_json()
            try:
                got = await self._connections.open_table(saved, body, who)
                opened.append({"table": place.table, "dataset": got.get("dataset"), "grid": got.get("grid")})
            except Exception as error:  # one table's refusal is said beside the others
                failed.append({"table": place.table, "error": str(error)[:300]})
        return {"connection": saved, "dataset": tables[0].schema, "opened": opened, "failed": failed}
