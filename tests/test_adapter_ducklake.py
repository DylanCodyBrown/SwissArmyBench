"""adapter 1.13.0: a client that says it is DuckDB (its sab_source "duckdb"), read and written as DuckDB
through its own cursor(): a real DuckLake on this computer (a DuckDB catalog file and a folder of Parquet
files in tmp_path), attached and USE'd as a DuckLake connection's code does it. Made-up rows only."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pytest

from swissarmybench.adapters import adapter as sab


class Lake:
    """A DuckLake reached through its own cursors, each in the lake (USE lake), as the starter's is."""

    sab_source = "duckdb"

    def __init__(self, folder: Path) -> None:
        self.con = duckdb.connect()
        self.con.execute("INSTALL ducklake")
        self.con.execute("LOAD ducklake")
        catalog, files = folder / "catalog.ducklake", folder / "files"
        self.con.execute(f"ATTACH 'ducklake:{catalog.as_posix()}' AS lake (DATA_PATH '{files.as_posix()}/')")
        self.con.execute("USE lake")
        self.cursors = 0

    def cursor(self) -> Any:
        self.cursors += 1
        made = self.con.cursor()
        made.execute("USE lake")
        return made


@pytest.fixture
def lake(tmp_path: Path) -> Iterator[Lake]:
    made = Lake(tmp_path)
    made.con.execute("CREATE TABLE orders (id INTEGER, region VARCHAR, amount DOUBLE)")
    made.con.execute(
        "INSERT INTO orders VALUES (1, 'North', 120.5), (2, 'South', 89.0), (3, 'North', 342.25), "
        "(4, 'West', 57.75)"
    )
    made.con.execute("CREATE SCHEMA sales")
    made.con.execute("CREATE TABLE sales.customers (id INTEGER, name VARCHAR)")
    made.con.execute("INSERT INTO sales.customers VALUES (1, 'Made-up Co'), (2, 'Example Ltd')")
    yield made
    made.con.close()


def _rows(reader: pa.RecordBatchReader) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = reader.read_all().to_pylist()
    return rows


def test_a_client_that_says_duckdb_is_read_as_duckdb_in_its_own_database(lake: Lake) -> None:
    assert "duckdb" in sab.SAB_SOURCES and sab.said_source(lake) == "duckdb"
    source = sab.source_from(lake, name="Lake")
    assert isinstance(source, sab.DuckDB)
    listed = {t.name: t for t in sab.tables(source)}
    assert set(listed) == {"orders", "sales.customers"}  # the lake's, not the in-memory database's
    assert listed["orders"].database == "lake" and [c.name for c in listed["orders"].columns] == [
        "id",
        "region",
        "amount",
    ]
    assert lake.cursors >= 1  # every call through the client's own cursor


def test_a_plan_is_folded_into_duckdbs_sql_over_the_lake(lake: Lake) -> None:
    plan = sab.Plan(
        columns=("region", "amount"),
        filters=(sab.Filter("amount", ">", 80),),
        sort=(("amount", True),),
        limit=2,
    )
    reader, folded = sab.read(sab.source_from(lake), "orders", plan)
    assert _rows(reader) == [{"region": "North", "amount": 342.25}, {"region": "North", "amount": 120.5}]
    assert folded.parts == plan.parts()
    totals = sab.Plan(
        group=("region",), totals=(sab.Total("sum", "amount", "total"),), sort=(("region", False),)
    )
    assert _rows(sab.read(sab.source_from(lake), "orders", totals)[0]) == [
        {"region": "North", "total": 462.75},
        {"region": "South", "total": 89.0},
        {"region": "West", "total": 57.75},
    ]
    assert _rows(sab.query(sab.source_from(lake), "SELECT count(*) AS n FROM sales.customers")) == [{"n": 2}]


def test_every_write_mode_lands_in_the_lake_each_a_snapshot(lake: Lake) -> None:
    source = sab.source_from(lake)
    before = lake.con.sql("SELECT count(*) FROM lake.snapshots()").fetchall()[0]
    incoming = pa.table({"id": [2, 5], "region": ["South", "East"], "amount": [99.0, 10.0]})
    assert sab.write(source, "orders", incoming.to_reader(), ["id"], "merge") == sab.Counts(
        inserted=1, updated=1
    )
    one = pa.table({"id": [6], "region": ["North"], "amount": [1.0]})
    assert sab.write(source, "orders", one.to_reader(), [], "insert").inserted == 1
    assert (
        sab.write(
            source, "orders", pa.table({"id": [1], "amount": [0.5]}).to_reader(), ["id"], "update"
        ).updated
        == 1
    )
    assert sab.write(source, "orders", pa.table({"id": [4]}).to_reader(), ["id"], "delete").deleted == 1
    found = lake.con.sql("SELECT id, region, amount FROM orders ORDER BY id").fetchall()
    assert found == [
        (1, "North", 0.5),
        (2, "South", 99.0),
        (3, "North", 342.25),
        (5, "East", 10.0),
        (6, "North", 1.0),
    ]
    whole = pa.table({"id": [9], "region": ["South"], "amount": [9.0]})
    assert sab.write(source, "orders", whole.to_reader(), [], "truncate") == sab.Counts(inserted=1, deleted=5)
    after = lake.con.sql("SELECT count(*) FROM lake.snapshots()").fetchall()[0]
    assert before is not None and after is not None and after[0] > before[0]  # each write a snapshot
    assert lake.con.sql("SELECT count(*) FROM orders AT (VERSION => 2)").fetchall() == [(4,)]  # time travel


def test_two_writes_are_one_transaction_all_or_none(lake: Lake) -> None:
    source = sab.source_from(lake)
    good = pa.table({"id": [7], "region": ["East"], "amount": [7.0]})
    bad = pa.table({"no_such_column": [1]})
    with pytest.raises(duckdb.Error):
        sab.write_all(
            source, [("orders", good.to_reader(), (), "insert"), ("orders", bad.to_reader(), (), "insert")]
        )
    assert lake.con.sql("SELECT count(*) FROM orders WHERE id = 7").fetchall() == [(0,)]
    customer = pa.table({"id": [3], "name": ["Sample"]})
    done = sab.write_all(
        source,
        [("orders", good.to_reader(), (), "insert"), ("sales.customers", customer.to_reader(), (), "insert")],
    )
    assert [d.inserted for d in done] == [1, 1]
