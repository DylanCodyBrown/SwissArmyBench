# /// swissarmybench-blade
# format = 1
# name = "Write to Databricks"
# kind = "other"
# description = "Write rows to a Databricks Delta table (dry run first; writes on the user's word)"
# tags = ["write", "databricks"]
# family = "Write"
# variable = "write_databricks"
# ///
"""Databricks: the rows written to a Delta table, by `mode`: append, create, replace, upsert, delete.

    write_databricks = sab.blade("Write to Databricks")  # the project's functions.py will hold it
    write_databricks("Lakehouse", "sales.retail.orders", orders, mode="upsert", keys=["order_id"])  # a dry run

Dry run first: dry_run=True (the default) only says what it would do (the target, the rows and their
types, the statements, the counts, 5 rows) and changes nothing; dry_run=False writes. An agent sets
dry_run=False only after the user said to write, in their own words, in this conversation. It signs in
through the connection's own sign-in (sab.connection): no password here. Returns the write's report.

Databricks writes a statement at a time without a transaction: a failure part-way leaves the rows already
written, and says which statement failed and how many rows were written before it. A statement takes at
most 255 values, so the rows go in statements of 255 // columns rows. So replace is one statement, INSERT
OVERWRITE (Delta's own: all of its rows or none), for as many rows as one statement holds; a larger one is
refused and nothing changes: clear the table first (sab.write(connection, table, None, "truncate")), then
append. An upsert is MERGE INTO.

Written by the adapter (adapter.write on its Sql source: Databricks' own section of adapter.py; Plans/
adapter.plan.md), the dry run its planned() (counted by reads). Laid out top to bottom: the modes, then
`write_databricks`, the one you call: the rows checked against the table, what it would run said, then
written.
"""

from collections.abc import Sequence
from typing import Any

import duckdb  # noqa: F401 (the package this needs: the rows are staged in DuckDB)
from databricks import sql  # noqa: F401 (the package this needs: the connection's driver)

from swissarmybench.client.write_sql import SqlWrite
from swissarmybench.client.writes import WriteError

MODES = ("append", "create", "replace", "upsert", "delete")


def write_databricks(
    connection: str,
    table: str,
    rows: Any,
    mode: str = "append",
    keys: Sequence[str] = (),
    batch_size: int = 200,
    dry_run: bool = True,
) -> SqlWrite:
    """The rows written to `table` (catalog.schema.table) on the connection named `connection`.

    mode: append, create, replace (one INSERT OVERWRITE), upsert, delete. keys: the columns that find a row.
    rows: a DataFrame (pandas, polars, Arrow) or a DuckDB relation.
    """
    if mode not in MODES:
        raise WriteError(f"mode is one of append, create, replace, upsert, delete, not {mode!r}.")
    w = SqlWrite(connection, table, mode, rows, dry_run=dry_run, batch_size=batch_size, engine="databricks")
    return w.by_adapter(keys)
