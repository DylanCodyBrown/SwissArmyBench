# /// swissarmybench-blade
# format = 1
# name = "Write to DuckLake"
# kind = "other"
# description = "Write rows to a DuckLake table (dry run first; writes on the user's word)"
# tags = ["write", "ducklake"]
# family = "Write"
# variable = "write_ducklake"
# ///
"""DuckLake: the rows written to one of its tables, by `mode`: append, replace, upsert, update, delete.

    write_ducklake = sab.blade("Write to DuckLake")  # the project's functions.py will hold it
    write_ducklake("Sales lake", "sales.orders", orders, mode="upsert", keys=["order_id"])  # a dry run

Dry run first: dry_run=True (the default) only says what it would do (the target, the rows and their
types, the counts, 5 rows) and changes nothing; dry_run=False writes. An agent sets dry_run=False only after
the user said to write, in their own words, in this conversation. It signs in through the connection's own
sign-in (sab.connection: the lake's catalog and its files): no password here. Returns the write's report.

One transaction: a failure rolls every row back. Each write is one snapshot of the lake, so the table as it
was stays readable (SELECT * FROM orders AT (VERSION => 3)). The table must be there already: make one with
CREATE TABLE in a %%sql cell on the connection. DuckLake keeps no primary keys: an upsert, update or delete
finds its rows by `keys`.

Written by the adapter (adapter.write on its DuckDB source: DuckDB's own INSERT, UPDATE and DELETE in one
transaction; an upsert updates the rows whose keys are there and inserts the others; Plans/adapter.plan.md),
the dry run its planned() (counted by reads), as sab.write is.
"""

from collections.abc import Sequence
from typing import Any

import duckdb  # noqa: F401 (the package this needs: the lake is DuckDB's)

from swissarmybench.adapters import adapter
from swissarmybench.client.writes import Write, WriteError, by_adapter, live

# Each word -> the adapter's mode that does it.
MODES = {"append": "insert", "replace": "truncate", "upsert": "merge", "update": "update", "delete": "delete"}


def write_ducklake(
    connection: str,
    table: str,
    rows: Any,
    mode: str = "append",
    keys: Sequence[str] = (),
    dry_run: bool = True,
) -> Write:
    """The rows written to `table` (schema.table, or the table alone in main) on the DuckLake connection named
    `connection`.

    mode: append, replace (the table's rows replaced), upsert, update, delete. keys: the columns that find a
    row (upsert, update, delete). rows: a DataFrame (pandas, polars, Arrow), a list of dicts or a DuckDB
    relation.
    """
    if mode not in MODES:
        raise WriteError(f"mode is one of append, replace, upsert, update, delete, not {mode!r}.")
    name, conn = live(connection)  # the connection's own sign-in: the lake's catalog and its files
    data = None if rows is None and mode == "replace" else adapter.arrow_of(rows)
    w = Write(name, table, MODES[mode], data, dry_run=dry_run)
    return by_adapter(w, adapter.source_from(conn, name=name), table, MODES[mode], list(keys))
