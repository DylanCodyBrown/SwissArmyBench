"""Catalogs: a source database's names and types, browsed as a tree and searched (plan decision 17).

A catalog is loaded from any table that names, per row, one column of the source: its table and
column, and usually its schema and type. An `INFORMATION_SCHEMA.COLUMNS` result works as it is, as
do Oracle's ALL_TAB_COLUMNS and plain `schema, table, column, type` frames; the column names are
matched case-insensitively against ALIASES. The rows go into one DuckDB table per catalog, in the
locked database, under an engine name (`__sab_catalog_<n>`) that the SQL box and agent SQL refuse
like every `__sab_` name. Names and types only: nothing here is ever a value from the source.

The tree is Schema -> table or view -> column -> type. Search finds tables and columns: every word
must appear in `schema.table.column`; `a.b` means schema `a` and table `b`, or table `a` and
column `b`; exact names rank before names that start with the text, then names that contain it.
The text is only ever a parameter, never SQL.

This file is the rules: the dialects, a catalog's name, which source column is read as what (and the
SELECT that normalizes them), and a first SELECT in the source's own dialect. The loaded catalogs
themselves, in the locked DuckDB, are adapters/catalogs.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from swissarmybench.domain import connection_kinds
from swissarmybench.domain.datasets import quote

# The dialects SAB knows how to quote for, with the names people also use for them: each dialect's own
# record says them (domain/connection_kinds.py; a Power BI workspace's is dax, each dataset a schema; the
# lakes' and SharePoint's are their kinds' own words); these are its views.
DIALECTS: tuple[str, ...] = connection_kinds.dialects()
_DIALECT_ALIASES: dict[str, str] = connection_kinds.aliases()

# A dialect's name in sqlglot: THE one table (connection_tables' filters, query_text's formatting, the
# sandbox's mock, the endpoint patterns' SQL and the editors' syntax check all ask sqlglot_name). The lake
# kinds' SQL is DuckDB's (every table a view); tests/test_dialect_names.py refuses a dialect nobody decided.
_SQLGLOT_NAMES: dict[str, str] = connection_kinds.sqlglot_names()
# The dialects whose text sqlglot never reads: DAX, SharePoint (its lists and files are read by the
# connection's own code) and a dialect nobody named.
NO_SQLGLOT: tuple[str, ...] = connection_kinds.no_sqlglot()

# Normalized column -> the source column names it is read from, in order of preference.
ALIASES: dict[str, tuple[str, ...]] = {
    "database": ("table_catalog", "database", "database_name", "catalog", "table_cat", "db"),
    "schema": ("table_schema", "schema", "schema_name", "owner", "table_schem", "table_owner"),
    "table": ("table_name", "table", "object_name", "view_name", "tablename"),
    "kind": ("table_type", "kind", "object_type", "type_of_table"),
    "column": ("column_name", "column", "columnname", "field", "attname"),
    "type": ("data_type", "type", "column_type", "type_name", "datatype", "data_type_name"),
    "nullable": ("is_nullable", "nullable", "null", "notnull_flag"),
    "position": ("ordinal_position", "position", "column_id", "ordinal", "column_position", "colid"),
    "description": ("description", "comment", "column_comment", "remarks", "comments"),
}
_REQUIRED: tuple[str, ...] = ("table", "column")

# A catalog's display name: what the user called it, shown in the explorer and the agent's tools.
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9 _.\-]{0,63}")


class CatalogError(ValueError):
    """The table cannot be a catalog, or a limit was reached. The message says why in plain words."""


@dataclass(frozen=True)
class CatalogInfo:
    name: str
    dialect: str
    source: str  # "load" (sab.load) or "blade" (a blade's Refresh)
    loaded_at: float
    table: str  # the engine table holding its rows
    databases: int
    schemas: int
    tables: int
    views: int
    columns: int
    # What the source said of a schema it could not list (database, schema, the words): a row
    # with no table and a description. A Power BI workspace's dataset that could not be read.
    notes: tuple[tuple[str, str, str], ...] = ()
    # What the source calls a table for people (database, schema, table, the words): a row with a
    # table but no column, and a description. A Dataverse table's display name.
    titles: tuple[tuple[str, str, str, str], ...] = ()
    # A catalog read a schema at a time (the owner, 2026-12-01: "load one schema at a time"): every schema
    # the source has, as (database, schema, its tables as the source counted them); () when it was read
    # whole. A schema here with no rows yet is listed in the tree, its tables read when it is opened.
    listed_schemas: tuple[tuple[str, str, int], ...] = ()
    # Where its rows came from: "" the source itself; "shared" the library's shared catalog (what was last
    # listed, on this computer or a teammate's), the first answer until the source is read.
    known: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "dialect": self.dialect,
            "source": self.source,
            "loaded_at": self.loaded_at,
            "databases": self.databases,
            "schemas": self.schemas,
            "tables": self.tables,
            "views": self.views,
            "columns": self.columns,
            "by_schema": bool(self.listed_schemas),
            **({"known": self.known} if self.known else {}),
            # How a name is quoted in the source's dialect and whether a table is named by itself: the pages
            # quote by these, never by the dialect's name.
            **naming(self.dialect),
        }


def dialect_word(dialect: str | None) -> str:
    """A dialect as this module's word (lower case, another name for it made its own: tsql is sqlserver,
    pg is postgres); a word nobody knows comes back as typed, nothing as ""."""
    key = (dialect or "").strip().lower()
    return _DIALECT_ALIASES.get(key, key)


def sqlglot_name(dialect: str | None) -> str | None:
    """The dialect's name in sqlglot, by any of its names; None for one whose text sqlglot never reads
    (DAX, SharePoint, other, an unknown word, nothing)."""
    return _SQLGLOT_NAMES.get(dialect_word(dialect))


def normalize_dialect(dialect: str | None) -> str:
    if dialect is None or not dialect.strip():
        return "other"
    key = dialect.strip().lower()
    key = _DIALECT_ALIASES.get(key, key)
    if key not in DIALECTS:
        raise CatalogError(f"Unknown dialect {dialect!r}. Use one of: {', '.join(DIALECTS)}.")
    return key


def check_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME.fullmatch(name) or name != name.strip():
        raise CatalogError(
            f"Catalog name {name!r} is not allowed. Use 1 to 64 letters, digits, spaces, '_', '-' or '.', "
            "starting with a letter, digit or '_'."
        )
    return name


def pick_columns(names: list[str]) -> dict[str, str]:
    """Normalized column -> the source column it is read from."""
    by_key: dict[str, str] = {}
    for name in names:
        by_key.setdefault(name.strip().lower(), name)
    picked: dict[str, str] = {}
    for target, aliases in ALIASES.items():
        for alias in aliases:
            if alias in by_key and by_key[alias] not in picked.values():
                picked[target] = by_key[alias]
                break
    missing = [t for t in _REQUIRED if t not in picked]
    if missing:
        wanted = "; ".join(f"{t}: {', '.join(ALIASES[t])}" for t in missing)
        raise CatalogError(
            f"A catalog needs a table name and a column name on every row. Not found ({wanted}). "
            f"The table has: {', '.join(names) or 'no columns'}. "
            "An INFORMATION_SCHEMA.COLUMNS result works as it is."
        )
    return picked


def normalizing_select(source: str, picked: dict[str, str]) -> str:
    def text(target: str, default: str = "''") -> str:
        column = picked.get(target)
        return f"coalesce(trim(CAST({quote(column)} AS VARCHAR)), {default})" if column else default

    kind = picked.get("kind")
    kind_sql = (
        f"CASE WHEN lower(CAST({quote(kind)} AS VARCHAR)) LIKE '%view%' THEN 'view' ELSE 'table' END"
        if kind
        else "'table'"
    )
    nullable = picked.get("nullable")
    flag = f"upper(trim(CAST({quote(nullable)} AS VARCHAR)))" if nullable else ""
    nullable_sql = (
        f"CASE WHEN {flag} IN ('YES', 'Y', 'TRUE', 'T', '1') THEN true "
        f"WHEN {flag} IN ('NO', 'N', 'FALSE', 'F', '0') THEN false END"
        if nullable
        else "CAST(NULL AS BOOLEAN)"
    )
    position = picked.get("position")
    position_sql = f"TRY_CAST({quote(position)} AS INTEGER)" if position else "CAST(NULL AS INTEGER)"
    description = picked.get("description")
    description_sql = (
        f"nullif(trim(CAST({quote(description)} AS VARCHAR)), '')" if description else "CAST(NULL AS VARCHAR)"
    )
    return (
        f'SELECT {text("database")} AS database, {text("schema")} AS schema, {text("table")} AS "table", '  # noqa: S608 (quoted names)
        f'{kind_sql} AS kind, {text("column")} AS "column", {text("type")} AS type, '
        f"{nullable_sql} AS nullable, {position_sql} AS source_position, {description_sql} AS description "
        f"FROM {source}"
    )


# ===== writing SQL against the source =====


def quote_identifier(name: str, dialect: str) -> str:
    if dialect == "dax":
        return dax_table(name)
    if dialect in ("sqlserver", "dataverse"):
        return "[" + name.replace("]", "]]") + "]"
    if dialect == "mysql":
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


def dax_table(name: str) -> str:
    """A table's name in DAX: 'Order Lines' (a quote inside it doubled)."""
    return "'" + name.replace("'", "''") + "'"


# The dialects whose table is named by itself: DAX (the schema is the dataset the query is sent to) and
# Dataverse (every table is in its one schema).
TABLE_ALONE = frozenset({"dax", "dataverse"})


def naming(dialect: str | None) -> dict[str, Any]:
    """How the pages write a name for `dialect`, as data (quote_identifier's own marks): `quote` its opening
    and closing marks (a closing mark inside the name doubled), `table_alone` whether a table is named
    without its schema. A dialect nobody knows quotes as the default does."""
    try:
        word = normalize_dialect(dialect)
    except CatalogError:
        word = "other"
    empty = quote_identifier("", word)
    return {"quote": {"open": empty[0], "close": empty[-1]}, "table_alone": word in TABLE_ALONE}


def _source(dialect: str, database: str, schema: str, table: str) -> str:
    if dialect in TABLE_ALONE:  # DAX's dataset, Dataverse's one schema: a table is named by itself
        return quote_identifier(table, dialect)
    if (
        dialect == "mysql"
    ):  # MySQL and MariaDB name a table schema.table; their catalog's "def" is no database
        database = ""
    return ".".join(quote_identifier(p, dialect) for p in (database, schema, table) if p)


def select_sql(
    dialect: str, database: str, schema: str, table: str, columns: list[str], rows: int | None = 100
) -> str:
    """A first SELECT over one table, quoted for the source's dialect, limited to `rows` rows (None:
    every row). Name the database only when the catalog spans more than one (the connection already sits
    in it)."""
    dialect = normalize_dialect(dialect)
    source = _source(dialect, database, schema, table)
    if dialect == "dax":
        # The whole table: a catalog lists a table's measures beside its columns, and a measure is not
        # a column to pick. TOPN without an order gives any `rows` rows, as a SELECT's LIMIT does.
        return f"EVALUATE {source}" if rows is None else f"EVALUATE TOPN({rows}, {source})"
    picked = ", ".join(quote_identifier(c, dialect) for c in columns) or "*"
    if rows is None:
        return f"SELECT {picked}\nFROM {source}"
    if dialect in ("sqlserver", "dataverse"):
        return f"SELECT TOP {rows} {picked}\nFROM {source}"
    if dialect == "oracle":
        return f"SELECT {picked}\nFROM {source}\nFETCH FIRST {rows} ROWS ONLY"
    return f"SELECT {picked}\nFROM {source}\nLIMIT {rows}"


def count_sql(dialect: str, database: str, schema: str, table: str) -> str:
    """How many rows the table holds (the grid says how many it was not shown)."""
    if normalize_dialect(dialect) == "dax":
        return f'EVALUATE ROW("n", COUNTROWS({dax_table(table)}))'
    return f"SELECT COUNT(*) FROM {_source(normalize_dialect(dialect), database, schema, table)}"  # noqa: S608
