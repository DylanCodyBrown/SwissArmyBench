# The sandbox

The project's sandbox is its own DuckDB file (`sandbox/` at the project's top, Git-ignored; its mirror beside it, the two `sandbox_*.py` files: its tables by name, and each connection's stand-in; `sandbox` action drop removes the folder and both files, nothing else): local test data, never live, that you
can reset. (The local sandbox API, API.py, went 2026-12-03: `api` answers in one sentence.)

## The sandbox: `sandbox(action, args)`
- `list`: its tables (rows, columns, where each came from, `client`: the connection its rows are mocked as), the
  baseline, the checkpoints, the change log (inserted, updated, deleted per table since the baseline).
- `add`: `{"from": "grid", "table": "orders"}` (an open table's view, after its steps), `{"from": "connection",
  "connection": "Warehouse", "table": "orders", "schema": "dbo"}` (read once, its row limit applying),
  `{"from": "file", "path": ...}`, `{"from": "columns", "name": "notes", "columns": [{"name": "id", "type":
  "integer", "key": true}]}`; `"name"` names it, `"replace": true` replaces one, `"key": "id"` (or a list) its
  primary key (a connection's table takes its key from the shared catalog by itself).
- `key` `{"table": "stock", "key": "sku"}`: a table's primary key, as the real database has it: a write that
  repeats or blanks it is refused in one sentence ("Duplicate key: a row with sku: A-1 is there already").
  Reset and Restore keep it.
- `remove` `{"table"}`, `open` `{"table"}` (on the Tables page as `sandbox_<table>`, following every write).
- `reset`: every table back to the baseline (waits for the user's Allow). `baseline`: the sandbox now is the
  baseline. `checkpoint` `{"name", "action": "save"|"delete"}`, `restore` `{"name"}`.
- DuckDB SQL names a sandbox table `[Sandbox].orders` (`steps_run_sql`); the Catalog has a Sandbox section,
  and `explorer_browse` / `explorer_search` take its Sort: `sort` (name, rows, source, created, changed), `order`.
- `reset` with `{"table": "orders"}` puts that one table back alone.
- `list` `{"sort": "name"|"rows"|"source"|"created"|"changed", "order": "asc"|"desc"}`: every list of sandbox
  tables sorts the same way. Each table says `type: "sandbox"`, `title` (its designation), `variant` and
  `origin_words`, `added_at`, `changed_at`, `mockable`, `mocked`.
- `variant` `{"from": "grid"|"structure", "table": "orders"}` or `{"from": "structure", "structure": "shop",
  "path": "$.orders"}`, `"name"?`: a sandbox variant: a copy with its own designation ("orders · sandbox" as
  `orders_sandbox`, then "orders · sandbox 2"; or the name given), its origin kept (which table, connection or
  structure, when copied). It never writes back to its origin.
- `mock` `{"table": "notes", "connection": "Warehouse"}`: a table from a file, its columns or an open table of no
  connection's answers as Warehouse (its kind and dialect); `"connection": null` back to plain DuckDB.
- `edit`: its edits on the Tables page, sandbox writes counted in the change log (Reset undoes them), each value checked
  against its column's type first: `{"table", "op": "update", "row": 0, "column": "amount", "value": "9.5"}` (the
  row's place in its open table's view, its steps applied), `{"op": "update", "where": {...}, "values": {...}}`,
  `{"op": "insert", "values": {...}}`, `{"op": "delete", "rows": [0, 3]}` or `{"where": {...}}`. A LIST, STRUCT
  or MAP column takes JSON (`["a", "b"]`, `{"x": 1}`, as text or as the value), checked against its type.
- A saved connection may not be called `Sandbox` (any case): it is the project's sandbox's name.

## The Sandbox is a connection
The open project's **Sandbox** is a connection kind of its own (`sandbox`): its card on the Connections page
(`connections_usage`: local test data, never live), its tables through the one tables contract (`[Sandbox].x`,
its tree), its own indigo colour (never the palette's; it cannot be changed). It is never exported as a
connection: an export names the real connection a table is mocked as, or none.
