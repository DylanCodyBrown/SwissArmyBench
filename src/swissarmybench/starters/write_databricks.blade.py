# /// swissarmybench-blade
# format = 1
# name = "Databricks write"
# kind = "snippet"
# description = "Write rows to a Databricks Delta table by mode (dry run first; writes on the user's word)"
# tags = ["write", "databricks"]
# family = "Write"
# language = "python"
# ///
snippet = r"""
# Databricks write: the rows written as `mode` says (one of these):
#   append    the rows added to a Delta table in Databricks.
#   create    a new Delta table in Databricks made from the rows, its types from DuckDB's.
#   replace   a table's rows replaced in one statement (INSERT OVERWRITE).
#   upsert    the rows inserted into a Delta table in Databricks, or updated where a key matches (MERGE).
#   delete    a Delta table's rows in Databricks deleted where their keys are the rows' keys.
#
# Dry run first: as it stands it only says what it would do (the target, the rows and their types, the
# statements, the counts) and changes nothing. Read it, then set dry_run=False and run the cell again.
# An agent sets dry_run=False only after you said to write, in your own words, in this conversation.
# The function holds the statements: Copy it as your own from the Write starters to change it.
# Or one line for any connection: sab.write(connection, table, rows, mode, key) (the adapter's same write).
write_databricks = sab.blade("Write to Databricks")  # until the project's functions.py holds write_databricks

write_databricks(
    "<<connection>>",  # its name in the Connections page
    "<<target: sales.retail.orders>>",  # the table written to: catalog.schema.table
    <<table>>,  # a DataFrame (pandas, polars, Arrow) or a DuckDB relation
    mode="<<mode: append>>",  # append, create, replace (one INSERT OVERWRITE), upsert or delete
    keys=["<<key column>>"],  # upsert and delete: the columns that find a row: ["region", "order_id"] for two
    batch_size=200,
    dry_run=True,  # False writes: only once the dry run reads right
)
"""
