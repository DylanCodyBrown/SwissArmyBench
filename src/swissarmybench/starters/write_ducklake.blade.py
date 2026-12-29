# /// swissarmybench-blade
# format = 1
# name = "DuckLake write"
# kind = "snippet"
# description = "Write rows to a DuckLake table by mode (dry run first; writes on the user's word)"
# tags = ["write", "ducklake"]
# family = "Write"
# language = "python"
# ///
snippet = r"""
# DuckLake write: the rows written as `mode` says (one of these):
#   append    the rows added to a DuckLake table.
#   replace   a table's rows replaced by these, in one transaction.
#   upsert    the rows inserted into a DuckLake table, or updated where a key matches.
#   update    a DuckLake table's rows changed where their keys are the rows' keys.
#   delete    a DuckLake table's rows deleted where their keys are the rows' keys.
#
# Dry run first: as it stands it only says what it would do (the target, the rows and their types, the
# counts) and changes nothing. Read it, then set dry_run=False and run the cell again.
# An agent sets dry_run=False only after you said to write, in your own words, in this conversation.
# Each write is one snapshot of the lake: the table as it was stays readable (AT (VERSION => n)).
# Or one line for any connection: sab.write(connection, table, rows, mode, key) (the adapter's same write).
write_ducklake = sab.blade("Write to DuckLake")  # until the project's functions.py holds write_ducklake

write_ducklake(
    "<<connection>>",  # its name in the Connections page
    "<<target: sales.orders>>",  # the table written to: schema.table, or the table alone in main
    <<table>>,  # a DataFrame (pandas, polars, Arrow) or a DuckDB relation
    mode="<<mode: append>>",  # append, replace, upsert, update or delete
    keys=["<<key column>>"],  # upsert, update and delete: the columns that find a row
    dry_run=True,  # False writes: only once the dry run reads right
)
"""
