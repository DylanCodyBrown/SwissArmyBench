"""The DuckLake connection (domain/ducklake.py; the owner, 2026-12-29: "I have a ducklake in azure gen v2
storage" / "I have used the community add on to set up the catalog in azure sql"): each sign-in's code, the
form's settings, its packages, its Local connection notes, and a REAL DuckLake on this computer (a DuckDB
catalog file and a folder in tmp_path) through the starter's own local code: listed, read with a plan, time
travel, sab.write in every mode, the Write starter, and when a table last changed. No Azure here: the Azure
ways are checked as text (docs/verified.md says what was and was not run). Made-up rows only."""

from __future__ import annotations

import ast
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

from swissarmybench.adapters import adapter
from swissarmybench.adapters.blade_run import adapter_catalog, run_code
from swissarmybench.client.sql_cell import _run_database
from swissarmybench.client.writes import write_with
from swissarmybench.domain import blade_tables, connection_kinds, ducklake, entra, portability
from swissarmybench.domain import write_capability as capability
from swissarmybench.domain.blade_settings import detect_settings
from swissarmybench.domain.blades import needed
from swissarmybench.server.blade_templates import BY_ID, INFORMATION_SCHEMA, TEMPLATES

AZURE = {
    "app": ducklake.APP,
    "managed": ducklake.MANAGED,
    "sql login": ducklake.SQL_LOGIN,
    "azure cli": ducklake.AZURE_CLI,
}
PLACE = ["server", "database", "storage_account", "container", "folder"]


# ===== the code, as text =====


def test_the_starter_is_the_app_registrations_and_each_way_is_told_by_its_mark() -> None:
    starter = BY_ID["ducklake"]
    assert starter.code == ducklake.APP and starter.sign_ins == ducklake.SIGN_INS
    assert starter.dialect == "duckdb" and starter.group == "Databases"
    for label, mark, code in ducklake.SIGN_INS:
        ast.parse(code)
        holding = [other for other, _, text in ducklake.SIGN_INS if mark in text]
        assert holding == [label], (label, holding)
        rest = code.replace('secret("client secret")', "").replace('secret("password")', "")
        assert 'secret("' not in rest, label  # nothing else is a secret, and none is typed


def test_the_form_shows_only_the_lakes_place_and_its_sign_in() -> None:
    keys = {label: [s.key for s in detect_settings(code)] for label, _, code in ducklake.SIGN_INS}
    assert keys == {
        "App registration (service principal), its secret from a key vault": [
            *PLACE,
            "tenant_id",
            "client_id",
        ],
        "Managed identity (in Azure: a Function App, App Service or VM)": [*PLACE, "managed_client_id"],
        "SQL login for the catalog, an app registration for the files": [
            *PLACE,
            "user",
            "tenant_id",
            "client_id",
        ],
        "As you (the Azure command line, az login)": PLACE,
        "A lake on this computer (a catalog file and a folder)": ["catalog_file", "data_folder"],
    }


def test_it_needs_only_duckdb_its_extensions_are_not_packages() -> None:
    for label, _, code in ducklake.SIGN_INS:
        assert [p.pip for p in needed(code, lambda _: False)] == ["duckdb"], label
        assert "INSTALL ducklake" in code or "INSTALL mssql_ducklake FROM community" in code, label
    for code in AZURE.values():
        assert "INSTALL mssql FROM community" in code and "INSTALL azure" in code
        assert "INSTALL mssql_ducklake FROM community" in code


def test_the_azure_ways_attach_the_catalog_by_its_secret_and_scope_the_files_secret() -> None:
    for way, code in AZURE.items():
        # The catalog's server and sign-in are in the mssql secret: the attached path says only "mssql:".
        assert "ATTACH 'ducklake:mssql:' AS lake" in code and "MAP {'SECRET': 'sab_catalog'}" in code, way
        assert 'data_path = f"abfss://{container}@{storage_account}.dfs.core.windows.net/' in code
        assert "SCOPE {text(data_path)}" in code  # the files' secret reaches the lake's folder only
        assert 'sab_source = "duckdb"' in code and 'made.execute("USE lake")' in code
    assert "AZURE_SECRET 'sab_entra'" in ducklake.APP and "PROVIDER service_principal" in ducklake.APP
    assert "USER {text(user)}, PASSWORD {text(password)}" in ducklake.SQL_LOGIN
    # Managed identity: mssql 0.3.0 has none, so the catalog's token is asked here and attached again when
    # it is signed in again; the files by the azure extension's own managed identity.
    assert entra.MANAGED_MARK in ducklake.MANAGED and ducklake.SQL_SCOPE in ducklake.MANAGED
    assert (
        "ACCESS_TOKEN {text(token)}" in ducklake.MANAGED and "PROVIDER managed_identity" in ducklake.MANAGED
    )
    assert "conn = DuckLake(Token(sign_in, _SCOPE))" in ducklake.MANAGED


def test_only_as_you_and_the_lake_here_are_local_connections() -> None:
    found = {label: portability.check(code, "ducklake") for label, _, code in ducklake.SIGN_INS}
    assert found.pop("As you (the Azure command line, az login)") == [portability.AS_YOU]
    assert found.pop("A lake on this computer (a catalog file and a folder)") == [portability.LOCAL_FOLDER]
    assert all(not f for f in found.values()), found
    ways = [{"label": label, "mark": mark, "code": code} for label, mark, code in ducklake.SIGN_INS]
    assert portability.portable_first("ducklake", ways)


def test_its_kind_record_writes_lists_by_the_adapter_and_tells_a_tables_change() -> None:
    kind = connection_kinds.get("ducklake")
    assert kind is not None and kind.dialect == "duckdb" and kind.group == connection_kinds.DATABASES
    assert kind.changed == "sql" and kind.changed_sql == ducklake.CHANGED_SQL
    assert capability.WRITABLE["ducklake"].modes == connection_kinds.WRITE_MODES
    assert "ducklake" not in capability.READ_ONLY
    listed = blade_tables.listed_by_adapter("sql", "ducklake", "duckdb", "sql", INFORMATION_SCHEMA, TEMPLATES)
    assert listed == "duckdb"


# ===== a real DuckLake on this computer, through the starter's own local code =====


def local_code(folder: Path) -> str:
    return ducklake.LOCAL.replace(r"C:\data\my_lake.ducklake", str(folder / "catalog.ducklake")).replace(
        r"C:\data\my_lake_files", str(folder / "files")
    )


@pytest.fixture
def lake(tmp_path: Path) -> Iterator[Any]:
    conn, _ = run_code(local_code(tmp_path), "conn", {}, "Sales lake")
    conn.execute("CREATE TABLE orders (id INTEGER, region VARCHAR, amount DOUBLE)")
    conn.execute("INSERT INTO orders VALUES (1, 'North', 120.5), (2, 'South', 89.0), (3, 'North', 342.25)")
    conn.execute("CREATE SCHEMA sales")
    conn.execute("CREATE TABLE sales.customers (id INTEGER, name VARCHAR)")
    conn.execute("INSERT INTO sales.customers VALUES (1, 'Made-up Co')")
    yield conn
    conn.close()


def test_the_lake_is_listed_and_read_with_a_plan(lake: Any) -> None:
    source = adapter.source_from(lake, name="Sales lake")
    assert isinstance(source, adapter.DuckDB)
    columns, rows = adapter_catalog(lake, "duckdb", {}, "Sales lake")
    names = {(r[columns.index("table_schema")], r[columns.index("table_name")]) for r in rows}
    assert names == {("main", "orders"), ("sales", "customers")}  # the lake's, never its metadata's
    plan = adapter.Plan(
        columns=("id",), filters=(adapter.Filter("region", "=", "North"),), sort=(("id", True),)
    )
    assert adapter.read(source, "orders", plan)[0].read_all().to_pylist() == [{"id": 3}, {"id": 1}]
    # A %%sql cell on the connection: DuckDB SQL in the lake, its time travel too.
    assert list(_run_database(lake, "SELECT count(*) AS n FROM sales.customers")["n"]) == [1]


def test_every_write_mode_and_time_travel(lake: Any) -> None:
    before = lake.sql("SELECT max(snapshot_id) FROM lake.snapshots()").fetchall()[0][0]
    rows = pa.table({"id": [2, 4], "region": ["South", "West"], "amount": [99.0, 57.75]})
    dry = write_with("Sales lake", lake, "orders", rows, "merge", "id", True)
    assert dry.dry_run and dry.counts is None
    assert lake.sql("SELECT count(*) FROM orders").fetchall() == [(3,)]  # a dry run writes nothing
    assert write_with("Sales lake", lake, "orders", rows, "merge", "id", False).counts is not None
    write_with(
        "Sales lake",
        lake,
        "orders",
        pa.table({"id": [5], "region": ["East"], "amount": [1.0]}),
        "insert",
        None,
        False,
    )
    write_with("Sales lake", lake, "orders", pa.table({"id": [1], "amount": [0.5]}), "update", "id", False)
    write_with("Sales lake", lake, "orders", pa.table({"id": [3]}), "delete", "id", False)
    assert lake.sql("SELECT id, region, amount FROM orders ORDER BY id").fetchall() == [
        (1, "North", 0.5),
        (2, "South", 99.0),
        (4, "West", 57.75),
        (5, "East", 1.0),
    ]
    write_with(
        "Sales lake",
        lake,
        "orders",
        pa.table({"id": [9], "region": ["South"], "amount": [9.0]}),
        "truncate",
        None,
        False,
    )
    assert lake.sql("SELECT id FROM orders").fetchall() == [(9,)]
    earlier = f"SELECT count(*) FROM orders AT (VERSION => {int(before)})"  # noqa: S608 (a number)
    assert lake.sql(earlier).fetchall() == [(3,)]


def test_the_write_starter_maps_its_words_to_the_adapters_modes(lake: Any) -> None:
    starter = Path(__file__).parents[1] / "src/swissarmybench/starters/write_to_ducklake.blade.py"
    names: dict[str, Any] = {}
    exec(compile(starter.read_text(encoding="utf-8"), str(starter), "exec"), names)  # noqa: S102 (our own file)
    assert set(names["MODES"]) == set(capability.WRITABLE["ducklake"].operations)
    names["live"] = lambda connection: ("Sales lake", lake)  # sab.connection's, in a kernel
    done = names["write_ducklake"](
        "Sales lake",
        "sales.customers",
        pa.table({"id": [2], "name": ["Example Ltd"]}),
        "append",
        dry_run=False,
    )
    assert done.counts is not None and lake.sql("SELECT count(*) FROM sales.customers").fetchall() == [(2,)]


def test_a_tables_own_last_change_is_its_latest_snapshot(lake: Any) -> None:
    time.sleep(1.1)
    lake.execute("INSERT INTO sales.customers VALUES (2, 'Example Ltd')")

    def changed(table: str) -> Any:
        query = ducklake.CHANGED_SQL.format(table="'" + table.replace("'", "''") + "'")
        return adapter.query(adapter.source_from(lake), query).read_all().column(0)[0].as_py()

    orders, customers = changed("orders"), changed("SALES.customers")
    assert orders is not None and customers is not None and (customers - orders).total_seconds() >= 1
    assert changed("customers") is None  # a bare name is main's: there is no main.customers
    assert changed("no_such_table") is None


def test_a_new_token_attaches_the_lake_again(tmp_path: Path) -> None:
    """The managed identity's way: a token signed in again attaches the lake again on a new connection, the
    one before kept for a query still running. A SQLite catalog here ("sqlite:" and its path, as the local
    code says), which two connections may open at once."""
    code = local_code(tmp_path).replace(
        str(tmp_path / "catalog.ducklake"), "sqlite:" + str(tmp_path / "c.sqlite")
    )
    code = code.replace("conn = DuckLake()", "tokens = ['one']\nconn = DuckLake(lambda: tokens[0])")
    conn, names = run_code(code, "conn", {}, "Sales lake")
    first = conn.raw
    assert conn.raw is first  # the same token: the same connection
    conn.execute("CREATE TABLE orders (id INTEGER)")
    names["tokens"][0] = "two"
    again = conn.raw
    assert again is not first and conn.signed == "two" and conn.before is first
    assert conn.sql("SELECT current_database(), count(*) FROM orders").fetchall() == [("lake", 0)]
    conn.close()


def test_a_catalog_in_azure_sql_is_opened_by_mssql_ducklake_not_the_plain_ducklake() -> None:
    # DuckDB's own ducklake cannot save its catalog in SQL Server; the community mssql_ducklake (which embeds
    # DuckLake) does, and autoloading is off so the plain one never loads by itself.
    for label, _mark, code in ducklake.SIGN_INS:
        if "catalog_file" in code:  # a lake on this computer: the plain ducklake, a DuckDB or SQLite catalog
            assert "LOAD ducklake" in code, label
            continue
        assert "LOAD mssql_ducklake" in code and "LOAD ducklake\\n" not in code, label
        assert 'con.execute("INSTALL ducklake")' not in code, label
        assert code.index("autoload_known_extensions = false") < code.index("LOAD mssql_ducklake"), label
