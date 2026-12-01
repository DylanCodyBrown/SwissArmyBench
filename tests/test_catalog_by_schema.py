"""A catalog read a schema at a time (the owner, 2026-12-01: "load one schema at a time"): the adapter's
schemas() and listed(source, schema) (1.11.0), each SQL dialect's three small queries as data, the schema
always a bound parameter in the driver's own marks. Held against every dialect by a stand-in connection that
answers its own text, and against the test bed's PostgreSQL and MariaDB when they are up. Made-up data only.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import duckdb
import pytest

from swissarmybench.adapters import adapter as sab
from swissarmybench.domain import connection_kinds


class _Answers:
    """A DB-API connection stood in for: each statement's rows by its text (whitespace aside), and every
    statement and its parameters as they were sent."""

    def __init__(self, answers: dict[str, list[tuple[Any, ...]]]) -> None:
        self.answers = {" ".join(k.split()): v for k, v in answers.items()}
        self.sent: list[tuple[str, Any]] = []

    def cursor(self) -> Any:
        connection = self

        class Cursor:
            rows: tuple[tuple[Any, ...], ...] = ()

            def execute(self, sql: str, params: Any = None) -> None:
                connection.sent.append((sql, params))
                self.rows = tuple(connection.answers.get(" ".join(sql.split()), []))

            def fetchall(self) -> list[tuple[Any, ...]]:
                return list(self.rows)

            def close(self) -> None:
                pass

        return Cursor()


def test_every_by_schema_dialect_binds_the_schema_never_writes_it() -> None:
    for name, dialect in sab.DIALECTS.items():
        if not dialect.by_schema:
            continue
        for style, mark in (("qmark", "?"), ("format", "%s"), ("named", ":p")):
            stand_in = _Answers({})
            sab.Sql(stand_in, dialect, style=style).listed("o'brien; DROP")
            listing = [(sql, params) for sql, params in stand_in.sent if "o'brien" not in sql]
            assert len(listing) == len(stand_in.sent), name  # the name is never in the text
            sql, params = stand_in.sent[-1]
            assert mark in sql and "{schema}" not in sql, (name, style)
            values = list(params.values()) if isinstance(params, dict) else list(params)
            assert values and set(values) == {"o'brien; DROP"}, (name, style)


def test_sql_servers_one_schema_reads_both_halves_of_its_listing() -> None:
    dialect = sab.DIALECTS["sqlserver"]
    assert dialect.schema_listing.count("{schema}") == 2  # the columns and the tables' own rows
    rows = [
        ("Shop", "sales", "orders", "BASE TABLE", "", "", "YES", 0, "12 rows"),
        ("Shop", "sales", "orders", "BASE TABLE", "order_id", "int", "NO", 1, "Primary key."),
    ]
    text = dialect.schema_listing.replace("{schema}", "?")
    stand_in = _Answers({text: rows, dialect.schemas: [("Shop", "dbo", 3), ("Shop", "sales", 1)]})
    source = sab.Sql(stand_in, "sqlserver", style="qmark")
    assert sab.schemas(source) == [sab.Schema("dbo", "Shop", 3), sab.Schema("sales", "Shop", 1)]
    listed = sab.listed(source, "sales")
    assert [(t.name, t.description) for t in listed] == [("sales.orders", "12 rows")]
    assert listed[0].columns[0].key


def test_oracles_schemas_have_no_database() -> None:
    dialect = sab.DIALECTS["oracle"]
    source = sab.Sql(_Answers({dialect.schemas: [("HR", 4), ("SALES", 9)]}), "oracle", style="named")
    assert sab.schemas(source) == [sab.Schema("HR", "", 4), sab.Schema("SALES", "", 9)]


def test_a_dialect_without_schema_queries_lists_whole_and_groups(tmp_path: Path) -> None:
    path = tmp_path / "shop.sqlite"
    con = sqlite3.connect(str(path))
    con.execute("CREATE TABLE orders (order_id INTEGER PRIMARY KEY, amount REAL)")
    con.execute("CREATE TABLE customers (customer_id INTEGER, city TEXT)")
    con.commit()
    source = sab.Sql(con, "sqlite")
    assert not sab.DIALECTS["sqlite"].by_schema
    assert sab.schemas(source) == [sab.Schema("main", "", 2)]
    assert {t.name for t in sab.listed(source, "main")} == {"orders", "customers"}
    assert sab.listed(source, "nowhere") == []
    con.close()


def test_a_duckdb_source_groups_its_own_tables(tmp_path: Path) -> None:
    path = tmp_path / "plan.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE SCHEMA sales")
    con.execute("CREATE TABLE sales.targets (region VARCHAR, target DOUBLE)")
    con.execute("CREATE TABLE budget (year INTEGER)")
    con.close()
    source = sab.source_from(duckdb.connect(str(path), read_only=True), "", "Plan")
    names = {(s.name, s.tables) for s in sab.schemas(source)}
    assert ("sales", 1) in names and ("main", 1) in names
    assert [t.schema for t in sab.listed(source, "sales")] == ["sales"]


def test_the_kind_records_say_which_dialects_list_by_schema() -> None:
    """The kind records and the adapter agree: a dialect the adapter lists a schema at a time is by_schema on
    its record, and one that cannot says why (tests/test_kind_records.py holds the rest)."""
    for name, dialect in sab.DIALECTS.items():
        record = connection_kinds.engine(name)
        assert record is not None, name
        assert record.by_schema == dialect.by_schema, name
        assert record.by_schema or record.whole_listing, name


def _test_bed(database: str) -> dict[str, Any]:
    from tools.testbed import testbed

    state = (testbed.read_state() or {}).get(database) or {}
    if "port" not in state:
        pytest.skip("The test bed is not up (python tools/testbed/testbed.py up).")
    return state


def _same_as_whole(source: sab.Source) -> None:
    whole = sab.listed(source)
    schemas = sab.schemas(source)
    assert schemas and sum(s.tables for s in schemas) == len(whole)
    for schema in schemas:
        one = sab.listed(source, schema.name)
        expected = [t for t in whole if t.schema == schema.name]
        assert [(t.name, [c.name for c in t.columns]) for t in one] == [
            (t.name, [c.name for c in t.columns]) for t in expected
        ], schema.name


def test_postgres_one_schema_is_the_whole_listings_part() -> None:
    psycopg = pytest.importorskip("psycopg")
    state = _test_bed("postgres")
    conn = psycopg.connect(
        host=state["host"], port=state["port"], dbname=state["database"], user=state["user"],
        password=state["password"],
    )  # fmt: skip
    try:
        _same_as_whole(sab.source_from(conn, "postgres", "Shop"))
    finally:
        conn.close()


def test_mariadb_one_schema_is_the_whole_listings_part() -> None:
    pymysql = pytest.importorskip("pymysql")
    state = _test_bed("mariadb")
    conn = pymysql.connect(
        host=state["host"], port=state["port"], user=state["user"], password=state["password"],
        database=state["database"],
    )  # fmt: skip
    try:
        _same_as_whole(sab.source_from(conn, "mysql", "Warehouse"))
    finally:
        conn.close()
