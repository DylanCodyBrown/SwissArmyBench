"""The adapter's Databricks section (1.12.0; the owner, 2026-12-09): Unity Catalog's catalogs listed a schema
at a time from system.information_schema (comments and tags as descriptions, informational primary keys),
and writes into Delta tables a statement at a time without a transaction, against tests/databricks_standin.py
(databricks-sql-connector's seam over DuckDB, the rows kept). Made-up catalogs and rows only."""

from __future__ import annotations

from typing import Any

import pyarrow as pa
import pytest

from swissarmybench.adapters import adapter
from swissarmybench.adapters.adapter import Counts, Plan
from tests.databricks_standin import HOST, HTTP_PATH, PERSONAL_TOKEN, Workspace


@pytest.fixture
def workspace() -> Workspace:
    return Workspace().made_up()


@pytest.fixture
def lake(workspace: Workspace) -> adapter.Sql:
    connection = workspace.module().sql.connect(
        server_hostname=HOST, http_path=HTTP_PATH, access_token=PERSONAL_TOKEN
    )
    return adapter.Sql(connection, "databricks", "Lakehouse")


def _orders(*rows: tuple[int, int, float, str]) -> pa.Table:
    return pa.table(
        {
            "order_id": [r[0] for r in rows],
            "customer_id": [r[1] for r in rows],
            "amount": [r[2] for r in rows],
            "placed": [r[3] for r in rows],
        }
    )


# ----- the catalog -----


def test_its_schemas_are_every_catalogs_with_their_tables_counted(lake: adapter.Sql) -> None:
    found = {(s.database, s.name, s.tables) for s in adapter.schemas(lake)}
    assert found == {
        ("sales", "retail", 2),
        ("sales", "shared", 1),
        ("finance", "ledger", 1),
        ("finance", "shared", 1),
    }


def test_one_schema_lists_its_tables_in_each_catalog_with_comments_tags_and_keys(lake: adapter.Sql) -> None:
    retail = {t.name: t for t in adapter.listed(lake, "retail")}
    assert set(retail) == {"customers", "orders"}
    orders = retail["orders"]
    assert (orders.database, orders.schema, orders.kind) == ("sales", "retail", "MANAGED")
    assert orders.description == "One row an order (made up) · certified, domain=sales"
    columns = {c.name: c for c in orders.columns}
    assert [c.name for c in orders.columns] == ["order_id", "customer_id", "amount", "placed"]
    assert columns["amount"].type == "decimal(10,2)"
    assert columns["amount"].description == "The order's total in euros"
    assert columns["order_id"].key and not columns["customer_id"].key
    name = next(c for c in retail["customers"].columns if c.name == "name")
    assert name.description == "pii=name"
    shared = {(t.database, t.name) for t in adapter.listed(lake, "shared")}
    assert shared == {("sales", "notes"), ("finance", "rates")}  # the schema's name in both catalogs


def test_the_whole_listing_names_every_catalog(lake: adapter.Sql) -> None:
    found = {(t.database, t.schema, t.name) for t in adapter.listed(lake)}
    assert ("finance", "ledger", "entries") in found and ("sales", "retail", "orders") in found
    assert len(found) == 5


def test_a_table_is_read_by_its_three_part_name(lake: adapter.Sql) -> None:
    got = adapter.read(lake, "sales.retail.orders", Plan(columns=("order_id",), limit=2))[0].read_all()
    assert got.num_rows == 2


# ----- the writes -----


def test_an_insert_is_one_statement_a_part_of_at_most_255_values(
    lake: adapter.Sql, workspace: Workspace
) -> None:
    rows = _orders(*[(1000 + i, 1, 1.5, "2026-11-01") for i in range(200)])
    counts = adapter.write(lake, "sales.retail.orders", rows, mode="insert")
    assert counts == Counts(inserted=200, notes=(adapter.DATABRICKS_NO_TRANSACTION,))
    inserts = [s for s in workspace.statements if s.startswith("INSERT INTO")]
    assert len(inserts) == 4  # 63 rows of 4 columns a statement (252 values)
    assert all(s.count("?") <= adapter.DATABRICKS_MARKS for s in inserts)
    assert inserts[0].startswith("INSERT INTO `sales`.`retail`.`orders` (`order_id`, ")
    assert workspace.db.execute("SELECT COUNT(*) FROM sales.retail.orders").fetchone() == (203,)


def test_a_merge_updates_the_rows_there_and_inserts_the_rest(lake: adapter.Sql, workspace: Workspace) -> None:
    rows = _orders((10, 1, 99.0, "2026-10-01"), (13, 3, 5.0, "2026-10-04"))
    counts = adapter.write(lake, "sales.retail.orders", rows, key=("order_id",), mode="merge")
    assert counts == Counts(inserted=1, updated=1, notes=(adapter.DATABRICKS_NO_TRANSACTION,))
    merge = next(s for s in workspace.statements if s.startswith("MERGE INTO"))
    assert "USING (SELECT * FROM VALUES (?, ?, ?, ?), (?, ?, ?, ?) AS s (" in merge
    assert "WHEN NOT MATCHED THEN INSERT" in merge
    amounts = dict(workspace.db.execute("SELECT order_id, amount FROM sales.retail.orders").fetchall())
    assert float(amounts[10]) == 99.0 and 13 in amounts


def test_an_update_changes_only_the_rows_there(lake: adapter.Sql, workspace: Workspace) -> None:
    rows = pa.table({"order_id": [11, 77], "amount": [1.25, 2.0]})
    counts = adapter.write(lake, "sales.retail.orders", rows, key=("order_id",), mode="update")
    assert counts == Counts(updated=1, notes=(adapter.DATABRICKS_NO_TRANSACTION,))
    assert workspace.db.execute("SELECT COUNT(*) FROM sales.retail.orders").fetchone() == (3,)
    merge = next(s for s in workspace.statements if s.startswith("MERGE INTO"))
    assert "WHEN NOT MATCHED" not in merge


def test_a_delete_names_its_keys(lake: adapter.Sql, workspace: Workspace) -> None:
    gone = pa.table({"order_id": [10, 12, 99]})
    counts = adapter.write(lake, "sales.retail.orders", gone, key=("order_id",), mode="delete")
    assert counts == Counts(deleted=2, notes=(adapter.DATABRICKS_NO_TRANSACTION,))
    assert any(s.startswith("DELETE FROM `sales`.`retail`.`orders` WHERE (`order_id` = ?) OR") for s in
               workspace.statements)  # fmt: skip


def test_a_truncate_is_truncate_table_and_with_rows_one_insert_overwrite(
    lake: adapter.Sql, workspace: Workspace
) -> None:
    rows = _orders((1, 1, 2.0, "2026-11-05"), (2, 2, 3.0, "2026-11-06"))
    counts = adapter.write(lake, "sales.retail.orders", rows, mode="truncate")
    assert counts == Counts(inserted=2, deleted=3, notes=(adapter.DATABRICKS_REPLACE,))
    assert any(s.startswith("INSERT OVERWRITE `sales`.`retail`.`orders`") for s in workspace.statements)
    assert workspace.db.execute("SELECT COUNT(*) FROM sales.retail.orders").fetchone() == (2,)
    cleared = adapter.write(lake, "sales.retail.orders", rows.slice(0, 0), mode="truncate")
    assert cleared == Counts(deleted=2, notes=(adapter.DATABRICKS_NO_TRANSACTION,))
    assert "TRUNCATE TABLE `sales`.`retail`.`orders`" in workspace.statements


def test_a_replace_too_big_for_one_statement_is_refused_and_nothing_changes(
    lake: adapter.Sql, workspace: Workspace
) -> None:
    rows = _orders(*[(i, 1, 1.0, "2026-11-01") for i in range(70)])  # 280 values
    with pytest.raises(adapter.AdapterError, match="too big for one Databricks statement"):
        adapter.write(lake, "sales.retail.orders", rows, mode="truncate")
    assert workspace.db.execute("SELECT COUNT(*) FROM sales.retail.orders").fetchone() == (3,)


def test_a_failure_part_way_says_the_rows_already_written(
    lake: adapter.Sql, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = _orders(*[(2000 + i, 1, 1.0, "2026-11-01") for i in range(100)])
    sent = 0
    first = workspace.execute

    def second_fails(sql: str, params: Any) -> Any:
        nonlocal sent
        if sql.startswith("INSERT INTO"):
            sent += 1
            if sent == 2:
                raise RuntimeError("[DELTA_CONCURRENT_APPEND] made-up conflict")
        return first(sql, params)

    monkeypatch.setattr(workspace, "execute", second_fails)
    with pytest.raises(RuntimeError) as failed:
        adapter.write(lake, "sales.retail.orders", rows, mode="insert")
    assert any("the 63 rows before it were written" in n for n in failed.value.__notes__)
    assert workspace.db.execute("SELECT COUNT(*) FROM sales.retail.orders").fetchone() == (66,)


def test_two_writes_all_or_none_are_refused_before_anything_is_sent(
    lake: adapter.Sql, workspace: Workspace
) -> None:
    sent = len(workspace.statements)
    two = [
        ("sales.retail.orders", _orders((50, 1, 1.0, "2026-11-01")), (), "insert"),
        (
            "finance.ledger.entries",
            pa.table({"entry_id": [5], "account": ["x"], "amount": [1.0]}),
            (),
            "insert",
        ),
    ]
    with pytest.raises(adapter.AdapterError, match="a statement at a time without a transaction"):
        adapter.write_all(lake, two)
    assert len(workspace.statements) == sent


def test_the_dry_run_counts_by_reads_and_says_its_statements(lake: adapter.Sql) -> None:
    rows = _orders((10, 1, 9.0, "2026-10-01"), (14, 2, 1.0, "2026-10-05"))
    planned = adapter.planned(lake, "sales.retail.orders", rows, key=("order_id",), mode="merge")
    assert planned == Counts(inserted=1, updated=1, notes=(adapter.DATABRICKS_NO_TRANSACTION,))
    said = adapter.statements(lake, "sales.retail.orders", rows.schema.names, ("order_id",), "merge")
    assert said[0].startswith("MERGE INTO `sales`.`retail`.`orders` AS t USING (SELECT * FROM VALUES")
    assert said[0].endswith("-- 63 rows a statement")
    assert adapter.statements(lake, "sales.retail.orders", [], (), "truncate") == [
        "TRUNCATE TABLE `sales`.`retail`.`orders`"
    ]
