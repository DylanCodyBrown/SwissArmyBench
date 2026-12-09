"""The loaded catalogs (domain/catalogs.py has the rules): one DuckDB table per catalog, in the locked
database, under an engine name (`__sab_catalog_<n>`) that the SQL box and agent SQL refuse like every
`__sab_` name. Tree queries and search run here; the search text is only ever a parameter, never SQL.

Each method takes the cursor it runs on, so the server runs them on its worker pool.
"""

from __future__ import annotations

import contextlib
import threading
import time
import uuid
from dataclasses import replace
from typing import Any

import duckdb
import pyarrow as pa

from swissarmybench.domain.catalogs import (
    CatalogError,
    CatalogInfo,
    check_name,
    normalize_dialect,
    normalizing_select,
    pick_columns,
)


class CatalogStore:
    """Every loaded catalog, keyed by name without regard to case (loading `warehouse` replaces
    `Warehouse`: the same source refreshed, not a second catalog)."""

    def __init__(self, connection: duckdb.DuckDBPyConnection, max_catalogs: int, max_rows: int) -> None:
        self.connection = connection
        self.max_catalogs = max_catalogs
        self.max_rows = max_rows
        self._catalogs: dict[str, CatalogInfo] = {}
        self._lock = threading.Lock()

    def cursor(self) -> duckdb.DuckDBPyConnection:
        """A new session with the locked database, for one piece of work (close it after)."""
        return self.connection.cursor()

    @staticmethod
    def text_table(columns: list[str], rows: list[list[Any]]) -> pa.Table:
        """A catalog's rows as text columns: a driver may give a position as a number on one row and
        as text on another, and the catalog reads every value as text anyway."""
        names = [str(c) for c in columns]
        values: list[list[str | None]] = [[] for _ in names]
        for row in rows:
            for i in range(len(names)):
                value = row[i] if i < len(row) else None
                values[i].append(None if value is None else str(value))
        return pa.table(
            {name: pa.array(column, pa.string()) for name, column in zip(names, values, strict=True)}
        )

    # ===== load and remove =====

    def load(
        self,
        cur: duckdb.DuckDBPyConnection,
        name: str,
        table: pa.Table,
        dialect: str | None = None,
        source: str = "load",
        known: str = "",
        listed_schemas: tuple[tuple[str, str, int], ...] = (),
    ) -> CatalogInfo:
        """A whole catalog (replacing one of the name): every row the table holds. `listed_schemas`: the
        source's schemas, for a catalog read a schema at a time (the rows may be none yet)."""
        check_name(name)
        dialect = normalize_dialect(dialect)
        picked = pick_columns(list(table.column_names))
        self._check_rows(table.num_rows)
        key = name.casefold()
        with self._lock:
            if key not in self._catalogs and len(self._catalogs) >= self.max_catalogs:
                raise CatalogError(
                    f"{self.max_catalogs} catalogs are loaded, the most at once. Remove one first: "
                    f"{', '.join(i.name for i in self._catalogs.values())}."
                )
        staging = "__sab_incoming_" + uuid.uuid4().hex
        target = "__sab_catalog_" + uuid.uuid4().hex
        cur.register(staging, table)
        try:
            cur.execute(f"CREATE TABLE {target} AS {_rows_sql(staging, picked)}")
            notes, titles = _notes(cur, staging, picked), _titles(cur, staging, picked)
        except duckdb.Error as error:
            cur.execute(f"DROP TABLE IF EXISTS {target}")
            raise CatalogError(f"DuckDB could not read this catalog: {error}") from error
        finally:
            cur.unregister(staging)
        info = _counted(
            cur,
            CatalogInfo(
                name=name, dialect=dialect, source=source, loaded_at=time.time(), table=target,
                databases=0, schemas=0, tables=0, views=0, columns=0, notes=notes, titles=titles,
                listed_schemas=listed_schemas, known=known,
            ),
        )  # fmt: skip
        with self._lock:
            old = self._catalogs.get(key)
            if old is None and len(self._catalogs) >= self.max_catalogs:
                cur.execute(f"DROP TABLE IF EXISTS {target}")
                raise CatalogError(
                    f"{self.max_catalogs} catalogs are loaded, the most at once. Remove one first."
                )
            # Keep the name's order in the list when a catalog is replaced.
            self._catalogs[key] = info
        if old is not None:
            cur.execute(f"DROP TABLE IF EXISTS {old.table}")
        return info

    def put_schema(
        self, cur: duckdb.DuckDBPyConnection, name: str, schema: str, table: pa.Table, known: str = ""
    ) -> CatalogInfo:
        """One schema's rows, read from the source, in place of the ones the catalog had for it: one Arrow
        append (the other schemas untouched). The catalog must be there (load or declare it first)."""
        info = self.get(name)
        picked = pick_columns(list(table.column_names))
        had = cur.execute(
            f"SELECT count(*) FROM {info.table} WHERE schema = ?",  # noqa: S608 (a generated name)
            [schema],
        ).fetchall()[0][0]
        self._check_rows(info.columns - int(had) + table.num_rows)
        staging = "__sab_incoming_" + uuid.uuid4().hex
        cur.register(staging, table)
        try:
            cur.execute("BEGIN TRANSACTION")
            cur.execute(f"DELETE FROM {info.table} WHERE schema = ?", [schema])  # noqa: S608
            cur.execute(f"INSERT INTO {info.table} {_rows_sql(staging, picked)}")
            cur.execute("COMMIT")
            titles = _titles(cur, staging, picked)
        except duckdb.Error as error:
            with contextlib.suppress(duckdb.Error):
                cur.execute("ROLLBACK")
            raise CatalogError(f"DuckDB could not read this schema's catalog: {error}") from error
        finally:
            cur.unregister(staging)
        kept = tuple(t for t in info.titles if t[1] != schema)
        made = _counted(cur, replace(info, titles=kept + titles, loaded_at=time.time(), known=known))
        with self._lock:
            if name.casefold() in self._catalogs:
                self._catalogs[name.casefold()] = made
        return made

    def declare(
        self,
        cur: duckdb.DuckDBPyConnection,
        name: str,
        dialect: str | None,
        listed_schemas: tuple[tuple[str, str, int], ...],
    ) -> CatalogInfo:
        """A catalog's schemas as its source lists them (its rows kept as they are; none yet: an empty
        catalog made): each schema not read yet is in the tree with its count."""
        try:
            info = self.get(name)
        except KeyError:
            empty = self.text_table(["table_schema", "table_name", "column_name"], [])
            return self.load(cur, name, empty, dialect, "blade", listed_schemas=listed_schemas)
        made = _counted(cur, replace(info, listed_schemas=listed_schemas))
        with self._lock:
            if name.casefold() in self._catalogs:
                self._catalogs[name.casefold()] = made
        return made

    def _check_rows(self, rows: int) -> None:
        if rows > self.max_rows:
            raise CatalogError(
                f"A catalog holds at most {self.max_rows:,} rows (one per column of the source); "
                f"this one has {rows:,}. Narrow the catalog query, for example to the schemas "
                "you use."
            )

    def remove(self, cur: duckdb.DuckDBPyConnection, name: str) -> None:
        with self._lock:
            info = self._catalogs.pop(name.casefold(), None)
        if info is None:
            raise KeyError(name)
        cur.execute(f"DROP TABLE IF EXISTS {info.table}")

    # ===== read =====

    def all(self) -> list[CatalogInfo]:
        with self._lock:
            return sorted(self._catalogs.values(), key=lambda i: i.name.casefold())

    def get(self, name: str) -> CatalogInfo:
        with self._lock:
            info = self._catalogs.get(name.casefold())
        if info is None:
            raise KeyError(name)
        return info

    def schemas(self, cur: duckdb.DuckDBPyConnection, name: str) -> list[dict[str, Any]]:
        info = self.get(name)
        rows = cur.execute(
            f"""SELECT database, schema,
                count(DISTINCT "table") FILTER (WHERE kind = 'table'),
                count(DISTINCT "table") FILTER (WHERE kind = 'view')
            FROM {info.table} GROUP BY database, schema
            ORDER BY lower(database), lower(schema), database, schema"""  # noqa: S608
        ).fetchall()
        found = [{"database": r[0], "schema": r[1], "tables": r[2], "views": r[3]} for r in rows]
        # A schema the source could not list is in the tree all the same, with what the source said.
        for database, schema, note in info.notes:
            listed = next((s for s in found if (s["database"], s["schema"]) == (database, schema)), None)
            if listed is None:
                listed = {"database": database, "schema": schema, "tables": 0, "views": 0}
                found.append(listed)
            listed["note"] = note
        # A catalog read a schema at a time: each schema the source has, its rows read or not yet.
        if info.listed_schemas:
            for s in found:
                s["loaded"] = True
            for database, schema, count in info.listed_schemas:
                if not any(_same_schema(s, database, schema) for s in found):
                    found.append({"database": database, "schema": schema, "tables": count, "views": 0,
                                  "loaded": False})  # fmt: skip
        return sorted(found, key=lambda s: (s["database"].lower(), s["schema"].lower()))

    def shared_tables(self, cur: duckdb.DuckDBPyConnection, name: str) -> set[str]:
        """The table names more than one of the catalog's schemas hold (casefolded): a Power BI
        workspace's two datasets with a Date table each."""
        info = self.get(name)
        rows = cur.execute(
            f"""SELECT table_l FROM {info.table}
            GROUP BY table_l HAVING count(DISTINCT (database, schema)) > 1"""  # noqa: S608
        ).fetchall()
        return {str(r[0]) for r in rows}

    def listing_rows(
        self, cur: duckdb.DuckDBPyConnection, name: str, schema: str | None = None
    ) -> list[tuple[str, str, str, str, str, str, bool | None]]:
        """Every column of the catalog as (database, schema, table, kind, column, type, nullable), in each
        table's own order: names and types only (the shared catalog, domain/shared_catalog.py). `schema`:
        that one schema's."""
        info = self.get(name)
        where, params = ("WHERE schema = ?", [schema]) if schema is not None else ("", [])
        rows = cur.execute(
            f"""SELECT database, schema, "table", kind, "column", type, nullable FROM {info.table} {where}
            ORDER BY lower(database), lower(schema), lower("table"), "table", position""",  # noqa: S608
            params,
        ).fetchall()
        return [
            (
                str(r[0] or ""),
                str(r[1] or ""),
                str(r[2] or ""),
                str(r[3] or "table"),
                str(r[4] or ""),
                str(r[5] or ""),
                r[6] if isinstance(r[6], bool) else None,
            )
            for r in rows
        ]

    def places(
        self, cur: duckdb.DuckDBPyConnection, name: str, limit: int = 50_000
    ) -> list[tuple[str, str, str]]:
        """Every table of the catalog as (database, schema, table), at most `limit` (what a connection's
        tables are named by in DuckDB SQL, domain/connection_tables.py)."""
        info = self.get(name)
        limit = min(200_000, max(1, int(limit)))
        rows = cur.execute(
            f"""SELECT DISTINCT database, schema, "table" FROM {info.table}
            ORDER BY lower(schema), lower("table"), database LIMIT {limit}"""  # noqa: S608 (a checked number)
        ).fetchall()
        return [(str(r[0] or ""), str(r[1] or ""), str(r[2] or "")) for r in rows]

    def tables(
        self,
        cur: duckdb.DuckDBPyConnection,
        name: str,
        schema: str,
        database: str | None = None,
        offset: int = 0,
        limit: int = 1000,
    ) -> dict[str, Any]:
        info = self.get(name)
        offset, limit = max(0, int(offset)), min(5000, max(1, int(limit)))
        where, params = self._place(schema, database)
        rows = cur.execute(
            f"""SELECT database, "table", any_value(kind), count(*), count(*) OVER ()
            FROM {info.table} WHERE {where}
            GROUP BY database, "table" ORDER BY lower("table"), "table", database
            LIMIT {limit} OFFSET {offset}""",  # noqa: S608 (numbers checked above)
            params,
        ).fetchall()
        total = rows[0][4] if rows else self._count_tables(cur, info, where, params)
        titles = {(d, t): words for d, s, t, words in info.titles if s == schema}
        return {
            "total": total,
            "tables": [
                {"database": r[0], "schema": schema, "table": r[1], "kind": r[2], "columns": r[3]}
                | ({"title": titles[(r[0], r[1])]} if (r[0], r[1]) in titles else {})
                for r in rows
            ],
        }

    def _count_tables(
        self, cur: duckdb.DuckDBPyConnection, info: CatalogInfo, where: str, params: list[Any]
    ) -> int:
        rows = cur.execute(
            f'SELECT count(DISTINCT (database, "table")) FROM {info.table} WHERE {where}',  # noqa: S608
            params,
        ).fetchall()
        return int(rows[0][0])

    def columns(
        self,
        cur: duckdb.DuckDBPyConnection,
        name: str,
        schema: str,
        table: str,
        database: str | None = None,
    ) -> list[dict[str, Any]]:
        info = self.get(name)
        where, params = self._place(schema, database)
        rows = cur.execute(
            f"""SELECT "column", type, nullable, position, description FROM {info.table}
            WHERE {where} AND "table" = ? ORDER BY position, "column" """,  # noqa: S608
            [*params, table],
        ).fetchall()
        return [
            {"column": r[0], "type": r[1], "nullable": r[2], "position": r[3], "description": r[4]}
            for r in rows
        ]

    @staticmethod
    def _place(schema: str, database: str | None) -> tuple[str, list[Any]]:
        if database is None:
            return "schema = ?", [schema]
        return "schema = ? AND database = ?", [schema, database]

    # ===== search =====

    def search(self, cur: duckdb.DuckDBPyConnection, name: str, text: str, limit: int = 50) -> dict[str, Any]:
        info = self.get(name)
        limit = min(500, max(1, int(limit)))
        words = [w for w in str(text).lower().split() if w]
        if not words:
            return {"tables": [], "columns": [], "total_tables": 0, "total_columns": 0}
        if len(words) == 1 and "." in words[0].strip("."):
            column_filter, table_filter, params_c, params_t, focus = self._dotted(words[0].strip("."))
        else:
            column_filter = " AND ".join("contains(path_l, ?)" for _ in words)
            table_filter = " AND ".join("contains(schema_l || '.' || table_l, ?)" for _ in words)
            params_c, params_t = list(words), list(words)
            focus = words[-1]
        columns = cur.execute(
            f"""SELECT database, schema, "table", kind, "column", type, count(*) OVER () FROM {info.table}
            WHERE {column_filter}
            ORDER BY CASE WHEN column_l = ? THEN 0 WHEN starts_with(column_l, ?) THEN 1
                WHEN contains(column_l, ?) THEN 2 ELSE 3 END,
                length("column"), lower(schema), lower("table"), position
            LIMIT {limit}""",  # noqa: S608 (the limit is a checked number)
            [*params_c, focus, focus, focus],
        ).fetchall()
        tables = cur.execute(
            f"""SELECT database, schema, "table", any_value(kind), count(*), count(*) OVER ()
            FROM {info.table} WHERE {table_filter}
            GROUP BY database, schema, "table", table_l
            ORDER BY CASE WHEN table_l = ? THEN 0 WHEN starts_with(table_l, ?) THEN 1
                WHEN contains(table_l, ?) THEN 2 ELSE 3 END,
                length("table"), lower(schema), lower("table")
            LIMIT {limit}""",  # noqa: S608
            [*params_t, focus, focus, focus],
        ).fetchall()
        return {
            "tables": [
                {"database": r[0], "schema": r[1], "table": r[2], "kind": r[3], "columns": r[4]}
                for r in tables
            ],
            "columns": [
                {"database": r[0], "schema": r[1], "table": r[2], "kind": r[3], "column": r[4], "type": r[5]}
                for r in columns
            ],
            "total_tables": tables[0][5] if tables else 0,
            "total_columns": columns[0][6] if columns else 0,
        }

    @staticmethod
    def _dotted(text: str) -> tuple[str, str, list[Any], list[Any], str]:
        """`a.b` is schema a + table b, or table a + column b; `a.b.c` is schema.table.column."""
        parts = [p for p in text.split(".") if p]
        if len(parts) >= 3:
            s, t, c = parts[0], parts[1], ".".join(parts[2:])
            column_filter = "contains(schema_l, ?) AND contains(table_l, ?) AND contains(column_l, ?)"
            return column_filter, "false", [s, t, c], [], c
        a, b = parts[0], parts[1]
        column_filter = "contains(table_l, ?) AND contains(column_l, ?)"
        table_filter = "contains(schema_l, ?) AND contains(table_l, ?)"
        return column_filter, table_filter, [a, b], [a, b], b


# ===== the rows' shape: one row per (database, schema, table, column) =====


def _rows_sql(staging: str, picked: dict[str, str]) -> str:
    """The incoming rows normalized, in the source's own order, numbered within each table (position) so a
    catalog without ordinal positions still lists the columns as they came. The lower-case path is what
    search reads."""
    return f"""WITH rows AS ({normalizing_select(staging, picked)}),
    numbered AS (
        SELECT *, row_number() OVER () AS arrival FROM rows WHERE "table" <> '' AND "column" <> ''
    )
    SELECT database, schema, "table", kind, "column", type, nullable, description,
        coalesce(
            source_position,
            row_number() OVER (PARTITION BY database, schema, "table" ORDER BY arrival)
        )::INTEGER AS position,
        lower(schema) AS schema_l, lower("table") AS table_l, lower("column") AS column_l,
        lower(schema || '.' || "table" || '.' || "column") AS path_l
    FROM numbered
    ORDER BY database, schema, "table", position, "column"
    """  # noqa: S608 (generated names)


def _notes(
    cur: duckdb.DuckDBPyConnection, staging: str, picked: dict[str, str]
) -> tuple[tuple[str, str, str], ...]:
    """A row with no table but a description is what the source said of that schema."""
    rows = cur.execute(
        f"""WITH rows AS ({normalizing_select(staging, picked)})
        SELECT database, schema, any_value(description) FROM rows
        WHERE "table" = '' AND description IS NOT NULL
        GROUP BY database, schema ORDER BY lower(schema)"""  # noqa: S608
    ).fetchall()
    return tuple((str(r[0]), str(r[1]), str(r[2])) for r in rows)


def _titles(
    cur: duckdb.DuckDBPyConnection, staging: str, picked: dict[str, str]
) -> tuple[tuple[str, str, str, str], ...]:
    """A row with a table but no column, and a description, is the table's name for people."""
    rows = cur.execute(
        f"""WITH rows AS ({normalizing_select(staging, picked)})
        SELECT database, schema, "table", any_value(description) FROM rows
        WHERE "table" <> '' AND "column" = '' AND description IS NOT NULL
        GROUP BY database, schema, "table"
        """  # noqa: S608
    ).fetchall()
    return tuple((str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows)


def _counted(cur: duckdb.DuckDBPyConnection, info: CatalogInfo) -> CatalogInfo:
    """The catalog's counts as its rows are now (its schemas: the listed ones too)."""
    counts = cur.execute(
        f"""SELECT count(DISTINCT database), count(DISTINCT (database, schema)),
            count(DISTINCT (database, schema, "table")) FILTER (WHERE kind = 'table'),
            count(DISTINCT (database, schema, "table")) FILTER (WHERE kind = 'view'),
            count(*) FROM {info.table}"""  # noqa: S608
    ).fetchall()[0]
    schemas = max(int(counts[1]), len(info.listed_schemas))
    return replace(
        info, databases=int(counts[0]), schemas=schemas, tables=int(counts[2]), views=int(counts[3]),
        columns=int(counts[4]),
    )  # fmt: skip


def _same_schema(found: dict[str, Any], database: str, schema: str) -> bool:
    """A listed schema already in the tree: its name, in the same database where both name one (Unity
    Catalog's `shared` in two catalogs is two schemas; a listing that names no database matches by name)."""
    if found["schema"] != schema:
        return False
    return not (found["database"] and database) or found["database"] == database
