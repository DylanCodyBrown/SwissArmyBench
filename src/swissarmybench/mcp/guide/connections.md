# Connections and catalogs

A connection is a saved way to reach data: a database, a file, a Power BI workspace, Dataverse, the user's own
Python, or a key vault (the rail's Connections page: a card each). Every Workbench kernel has each one as
a variable by its name.

## The Connections page
- `connections_overview`: each card: its type, its status (`works`: its last call worked; `ready`: not
  used yet; `needs`: a password is in none of its places, `missing` names it; `failing`: its last call or
  its catalog failed), its calls this session. A cheap check: nothing runs.
- `connections_usage(name)`: a card's detail. `references`: every notebook or script cell (`%%sql`,
  `%%dax`, `sab.sql`, `sab.dax`, `sab.read`, `sab.blade`, `sab.connection`; marked as a table's
  read-only cell), every open table read from it; `configuration`:
  type, settings, sign-in, each password's source (keyring, vault, environment, missing) by name, never
  a value; `calls`: by kind (catalog, query, read, test, connect), the last one. Calls count what runs
  through the app and Workbench kernels, not the user's own Jupyter.
- `connections_colours`: each connection's colour (this computer's: the same in every project) and the
  palette; `connections_colours(name, colour)` sets one (`#rrggbb`; null: the next free one). The rail's
  colours (the kind colours, the red accent) and amber are refused. Its tabs, cells
  and Session entries wear it as a stripe; the home page's tabs are grouped by connection.
- `app_navigate(to="connection:<name>")` shows that detail to the user; `workbench_window
  file.openCell` opens a reference's cell.

## Variables (the Environment's Settings and secrets tab)
- This computer's, whether or not a project is open; never in a project. Connections, notebooks, scripts
  and Workbench kernels read them as environment variables (a running kernel: at its next start).
- `variables_list(search, source)`: each variable's source (`vault`: the vault and secret name; `value`:
  a plain value, shown; `keyring`; `env`: this computer's environment, its value shown unless it reads
  as a secret; `missing`), and its `uses` (connections by setting, notebook and script cells, Run
  settings). Never a keyring's, a secret's or a vault's value: Show is the user's only.
- `variables_set(name, value)`: a plain value; `local=true` keeps it on this computer only (a path).
  `kept="keyring"` saves a secret in the keyring: you may set one, never read it back.
- `variables_rename(name, to)`: connections' code and Run settings follow; `still_reading` lists the
  notebook and script cells to change. `variables_remove(name)` answers what still uses it.

## `${NAME}`: a variable anywhere a value is typed
- Every connection field, a password, an API's address and Try it's inputs, a file path, Run settings'
  arguments and SQL take `${NAME}`, mixed with text (`https://${TENANT}.example.com`), with a default
  (`${PORT:-5432}`). `$${NAME}` is the literal text `${NAME}`; `pa$$word`, `Sheet1$` and `${not a name}`
  stay as typed. A value that came from a variable is never read again.
- A connection field holding one is written into its code as `os.environ["NAME"]` (a default:
  `os.environ.get("NAME", "5432")`), so the library and an export hold the name, never the value; the
  form's settings answer `text` (the box's text) beside `value`. Write a setting with
  `{"<id>": {"text": "${WAREHOUSE_HOST}"}}`. A connection string's part cannot hold one (said).
- A password field is a variable: `secret("WAREHOUSE_PASSWORD")` reads it from its source here. At the
  first start each connection's own saved password became a keyring variable (`SALES_DB_PASSWORD`).
- SQL (an open table's SQL, the "+" tab's query, `%%sql`, `sab.sql`): a `${NAME}` outside strings and comments is
  sent as a bound parameter; where a table's or a column's name goes it is refused (a name is never
  pasted in).
- `variables_resolve(text)`: what a box reads here (a secret masked, never its value), `missing`, and the
  error. `variables_uses(name)`: what reads it (connections' fields by setting).
- Not set here: one error, 422 `{"error": "NAME is not set on this computer", "missing_variables",
  "fixes": [{"label": "Set it", "command": "variables_set", "name"}]}`.

## Making one
- `connections_list`: every connection, its type, its name in code, its catalog's state.
- `connections_types`: each kind's form (fields, passwords, the code they fill). Start from one.
- `connections_test` (saved or not, in a child process), then `connections_create` or
  `connections_update`. `connections_get` shows a saved one as its form.
- Passwords: write `secret("WAREHOUSE_PASSWORD")` in the code and never a value.
  `connections_password_source` points one at the keyring, an environment variable or a vault's entry.
  `blades_secrets` saves values the user gives you; nothing reads one back.
- A missing package: any answer may carry `missing` {feature, packages, python, command} (a form,
  `blades_inspect`, a failed test or refresh, a YAML API document). `python` "app": `blades_install`
  them into the app's own Python, then do it again. The user sees the same as a prompt.
- Ways to sign in: a type's `sign_ins` each carry their own code. Trino: a password; a client
  certificate from a key vault (`keystore` set to `${NAME}`, a vault's variable holding the base64
  PKCS#12 or PEM text; `keystore_password` a `${NAME}` or empty, never a typed value; runs on a Function
  App); or from a keystore file (PKCS#12, JKS, JCEKS; `keystore`, `keystore_alias`,
  `secret("TRINO_KEYSTORE_PASSWORD")`; JKS needs the pyjks package).
- Any certificate file setting (`verify`, `sslrootcert`, `sslcert`, `sslkey`, `ssl_ca`) set to one
  `${NAME}` with no default may hold the certificate's PEM text from a vault: the code reads it with
  `certificate_file(...)`. No answer ever holds the certificate, only the variable's name.
- A certificate or keystore file setting (a setting whose `env` key is present) may come from an
  environment variable, this computer's path its default: `blades_fill` with
  `{"<id>": {"value": path, "env": "TRINO_KEYSTORE_PATH"}}`; `env: null` makes it a plain path again.
  An export and a script's run settings then list the variable.

## Found on this computer
- `connections_find`: the connections the user's tools keep (ODBC data sources, SSMS, DBeaver, Azure Data
  Studio, VS Code's mssql and SQLTools, JetBrains, pgAdmin 4, MySQL Workbench, HeidiSQL, Office .odc and
  .udl), then a few seconds' search of the app settings folders (`searched: true`; `hints=false` skips it).
  It reads through the user's folders, so it waits for the user's Allow. Read-only; never a password.
- Each row: `id`, `name`, `kind`, `server`, `database`, `user`, `from` (each tool, and its folder),
  `already` (the library's connection it is), `supported` (false: `why`, no connection of its kind yet),
  `local` (Only works on your machine). The same connection from several tools is one row.
- `connections_import_found(ids)` (on Allow): each a library connection from its starter's code, its
  password a variable named and not set here (`variables`): the user sets it once (Set up this computer).

## Lakes and SharePoint
- Five kinds (`connections_types`, group "Lakes and SharePoint"): `onelake`, `datalake`, `delta`,
  `sharepoint` (lists), `sharepoint_docs` (libraries). Their own code lists and reads their tables; the
  same connection commands make, test and read them.
- Names in DuckDB SQL: the table's folders, then its name (`[Lake].sales.orders`, `[Fabric].Files.raw.
  regions`, `[Team Docs].Documents.Finance."Budget 2026.xlsx".Summary`); the last parts are enough when
  they name one table. A Delta table's version or time: `"orders@v12"`, `"orders@2026-11-01"`.
- Every setting may come from an environment variable (`blades_fill` with `{"<id>": {"value": v, "env":
  "SHAREPOINT_TENANT_ID"}}`; a setting's `suggested_env` is the form's name). SharePoint signs in by
  username and password (ROPC) first; ROPC (and SQL Server's Entra password) cannot do MFA: the form's
  `sign_ins[].note` and the AADSTS50076/50079 error name the way that can, "Username, with multi-factor
  sign-in" (the lakes, SharePoint, Dataverse, SQL Server, Azure SQL; the user approves it in a browser or
  with a device code, so it only works on their machine).
- Writes are Write starters (dry run first); SharePoint documents' files are the SharePoint starters.
- Amazon S3 (a `delta` connection's root `s3://bucket/path`) signs in by the role the code runs with (a
  Lambda's, a container's, an EC2 instance's, a web identity's: AWS_ROLE_ARN and AWS_WEB_IDENTITY_TOKEN_FILE), a
  role assumed from it, or an access key or temporary keys from a key vault; `endpoint` names a store that
  speaks S3's API elsewhere. An AWS profile from ~/.aws is a Local connection.
- Delta tables modeled (`connections_delta`, a lake connection and a `path` below its place): `state` gives the
  table as a design; `plan` is the dry run (every change and refusal in words; a new NOT NULL or CHECK counts
  the rows breaking it first; nothing is written); `apply` writes it as the log's next version only if no other
  writer wrote it first (on the user's Allow). A design: `{"columns": [{"name", "type" (DuckDB's words or
  Delta's), "nullable"?, "comment"?, "was"? (a rename)}], "partitions"?, "constraints"?: [{"name", "check"}]}`,
  and true or false for column mapping and type widening (the design's two switches, as in the command).
  Only metadata changes: add a column (it may be empty), widen a type (with type widening), rename or drop
  (with column mapping), NOT NULL, CHECK; never a narrowing type or a change of partition columns.
- Browse lakes (`connections_lake`): `list` a folder's folders, `find` every Delta table under a path (version,
  last commit, columns, size), `add` the chosen `paths` to the connection (written into its code), `cancel`.

## Reading one
- `connections_open_table(name, table)`: a table on the Tables page (a database's first rows, 10,000 unless
  the connection says otherwise; `all=true` for every row). `connections_preview_table`: 50 rows, kept
  nowhere.
- In code: `workbench_run(kind="sql", connection=name)` runs a SQL cell in the source's own SQL; files
  and DataFrames are read with DuckDB.

## A connection's tables in DuckDB SQL
A connection is something that exposes tables (a key vault is not one). Name one in any DuckDB SQL as
`[Finance Captive].Sales` (or `"Finance Captive".Sales`): `tabs_new_query`, `steps_run_sql`, a `%%sql`
cell with no connection, `sab.sql(query)`. Joins across connections work.
- Database: `[C].table`, `[C].schema.table`, `[C].database.schema.table`, any case. Power BI:
  `[C].table` when one dataset has it, else `[C]."Sales model".table` (the error names the datasets).
  Files and folders: `[C].<sheet or file>`. Python and API connections: their List the tables names.
- Every row the query needs is read (never Rows to open): its columns and plain filters go to a SQL
  source, a LIMIT only when safe; the count is asked first, and past SWISSARMYBENCH_MAX_QUERY_ROWS
  (5,000,000) it is refused: add a WHERE. Each answer's `connection_reads`: rows, `read_at`, `sent`.
- Reads are kept for the session: `connections_sql_reads`; `connections_sql_refresh` reads again.
- `connections_tables(name)`: the tree (datasets or schemas, each table's `sql` name).
  `connections_open_dataset(name, dataset)`: every table of one in its own tab.
- Dataverse lists and reads its tables on its SQL endpoint; one saved for the Web API:
  `connections_dataverse_sql_endpoint`.

## Swapping a table's connection (the Table row's Connection…)
- `table_connection(table)`: its connection (`exists` false: deleted, or not on this computer), how it
  is read (`table`: a catalog table, its `place`; `query`: its `sql`), the `others`, `undo`.
- `table_swap_connection(table, to)`: read again from `to`, the table's steps kept (the tab stays). A
  catalog table is matched by name in any case (schema, then database, breaks a tie; an ODBC database
  may be Trino's catalog). Answers `swapped` (its steps problems: a step that no longer works), or `pick`
  (`candidates`, `schemas`, a suggested `sql`: send `place` or `sql`), or `review` (a query: look it
  over, names may differ between ODBC and native Trino, then send `sql`). `table_swap_undo` puts back
  its rows and origin.
- `connections_move_tables(name, to)`: every table read from `name` (a deleted connection's waiting
  tables too) moved at once; queries come back in `review` unless `run_as_is`.
- `connections_repoint(name)` lists the cells that name it (`pickable`: a table's read-only cell
  follows on its own); with `to` (and `picks` [{document, cell}]) the name changes in
  those cells only: inside the client's call or a `%%sql`/`%%dax` line, never another string. An open
  document changes in the Workbench window, unsaved until Save; another's file is written.

## Power BI workspace
- One connection (the `powerbi` type, dialect dax) reaches every dataset in the workspace, read with DAX.
  Its sign-in: an app registration whose ids come from a key vault, ids typed in, or a browser sign-in.
- `connections_datasets`: its datasets, each named `Finance/Sales model` (connection/dataset).
- DAX: `workbench_dax_add`, or `workbench_run(kind="dax", connection="Finance/Sales model")`.
  At most 100,000 rows or 1,000,000 values a query: summarize in DAX.
- `connections_import_relationships(name, dataset)`: the dataset's joins into the relationship model.

## Only works on your machine
- What the app makes must run on an Azure Function App or a hosted Streamlit app too (Linux, no desktop,
  no installed driver, no signed-in user). A connection that leans on this computer says so: `local` on
  its card (`connections_usage`), on each form way (`connections_types`: `sign_ins[].local`, the kind's
  `local`), on a starter (`blades_starters`) and in an export's answer (`local`, `local_words`). Each:
  `reason` and `instead`. Choose a portable way: managed identity, an app registration, a vault, an
  environment variable; never Windows sign-in, Entra as you, the keyring, a path on this disk or ODBC.

## SQL Server and Azure SQL
- Types `sqlserver` and `azuresql` (dialect sqlserver), on Microsoft's mssql-python (pip only: no ODBC
  driver). The code makes a `SqlServer` object: eight sign-ins (`sign_ins`; first a portable one: SQL
  login, managed identity, an app registration with a vault's secret, the driver's Entra default, Entra
  password; this machine's only: Windows, Entra as you, a certificate file); Options: encryption
  (mandatory, optional, strict), Trust server certificate, host name in certificate, port or instance,
  read-only intent (on for reads; the Write starters take the primary), multi-subnet failover, timeouts.
- A connection saved on the earlier pyodbc code: its card says `update_driver`;
  `connections_update_driver(name)` makes it again on mssql-python with the same settings (the user's own
  code is never rewritten).
- Server, database, user, client id and tenant may come from an environment variable: send
  `{"value": "...", "env": "NAME"}` for that setting (`/blades/fill`).
- Errors come in plain words with the fix (login failed 18456, the Azure firewall 40615 with the address,
  a paused serverless database 40613: waited for up to 60 s, the card says Resuming). Passing errors are
  tried again on connect and on reads. Test says the driver, sign-in, version and collation (the card).
- `connections_import_relationships(name)`: the database's foreign keys into the relationship model.

## Databricks
- Type `databricks` (dialect databricks, databricks-sql-connector). Four sign-ins (`sign_ins`), the
  portable ones first: a Databricks service principal (OAuth machine-to-machine: its client id, its OAuth
  secret a vault's or a variable's, never typed), an app registration through Microsoft Entra, a managed
  identity (Azure Databricks); then a personal access token (this machine's only: Local connection). The
  token is asked again before it runs out and the connection made again with it.
- Unity Catalog: `[Conn].catalog.schema.table`; the tree and the Data Explorer go catalog, schema, table,
  a schema read when opened (one schema name read in every catalog that has it). Comments and tags are each
  table's and column's description. `connections_import_relationships(name)`: its primary and foreign keys
  (informational in Unity Catalog) into the relationship model.
- A query's table says whether its source changed since by `information_schema.tables.last_altered`.

## DuckLake
- Type `ducklake` (dialect duckdb). A DuckLake keeps its catalog (tables, columns, every snapshot) in a
  database and its data as Parquet files in a folder; the connection knows both. The first case: the catalog
  in Azure SQL Database (DuckDB's community `mssql` extension, no ODBC driver) and the files in Azure Data Lake
  Storage Gen2 (`abfss://<container>@<account>.dfs.core.windows.net/<folder>/`). Settings: `server`,
  `database` (the catalog's), `storage_account`, `container`, `folder` (the lake's data path, as the lake was
  made with it). Five sign-ins (`sign_ins`), the portable ones first: an app registration for both (its client
  secret a vault's or a variable's, never typed), a managed identity (the catalog's token asked again before it
  runs out and the lake attached again with it), a SQL login for the catalog with an app registration for the
  files; then as you by the Azure command line, and a lake on this computer (a catalog file and a folder):
  both Local connection.
- Read and written in DuckDB's own SQL: a table is `[Conn].table` (main) or `[Conn].schema.table`; listed
  whole. A `%%sql` cell on it is DuckDB SQL inside the lake: time travel is
  `SELECT * FROM orders AT (VERSION => 3)` or `AT (TIMESTAMP => ...)`, the snapshots `FROM lake.snapshots()`.
- No primary or foreign keys (DuckLake keeps only NOT NULL): nothing for the ERD to import; a write's key is
  the one you name.
- A query's table says whether its source changed since by the lake's own snapshots: the latest that names
  that table.

## Dataverse
- One connection (the `dataverse` type, dialect dataverse) reaches an environment's tables: its
  `url` (https://<name>.crm.dynamics.com) and a sign-in (`sign_ins`: an app registration whose client
  secret is a vault's entry, managed identity, as you (this machine's only); a typed secret is refused).
- Its catalog: one schema, dbo; each table's display name is `title` in `catalog_tables`.
- Its tables are listed and read on its read-only SQL endpoint (TDS, through python-tds: pure Python, no
  ODBC driver; the owner's choice). One saved
  for the Web API still reads through it; `connections_dataverse_sql_endpoint` moves it. When the
  endpoint is off, its administrator turns it on in the Power Platform admin center. In code: `sab.read(name, table)`,
  `conn.read(table, columns=, filter=, order_by=, limit=)` (OData), `conn.fetch(fetch_xml)`.
- SQL (`workbench_run(kind="sql", connection=name)`) is T-SQL on its read-only SQL endpoint: when that
  is off, the error says so and gives the sab.read line instead.

## Your own Python
- Three boxes: Connect (makes `conn`), List the tables (its catalog), Read a table (rows, or
  `(rows, total)`). `connections_python_variables` finds the environment variables they read;
  `connections_python_save` saves (`test=true` only runs it); `connections_python_tables` lists tables.

## Add API
- An OpenAPI document (`spec_url`, `spec_path` or `spec`) or `form` (base URL, endpoints) becomes
  API_<name>.py (beside data.py: pass the project's `folder`) and a Python connection whose tables are
  the GET operations that answer rows. `connections_api_choices`: auth types, settings, presets (Azure,
  AWS, Google). `connections_api_add(preview=true)` first: operations, the variables it reads, what a
  re-import changes; `try_it=<operation>` reads its first rows before Add (`values`: a key for that
  try only). Then point each variable at a source (`variables`, as connections_python_save).
  A file Add API did not make, or a connection of that name that is not its own, is never replaced.

## Key vaults
- A vault connection sets its secrets as environment variables in every kernel.
  `connections_vault_secrets` lists a vault's secret names (never values), each with a suggested
  variable; `connections_create(kind="vault", vault_all=true)` takes them all, `vault_mapping`
  renames some. `connections_vaults` lists the vaults a password can come from.

## Catalogs (names and types, never values)
- A catalog loads by itself when its connection is saved, at start (not one that signs in with a
  browser window) and on first use; `connections_load_catalog` loads one now.
- `catalog_search` first (`sales.orders` is schema.table or table.column), then `catalog_list`,
  `catalog_schemas`, `catalog_tables`, `catalog_columns` (a first SELECT quoted for the source's dialect).
  `catalog_load` and `catalog_remove` for one you make yourself.
- A source's tables are not in the app's DuckDB: `steps_run_sql` cannot read them. Open one on the Tables page,
  or run SQL on the source in a kernel.

## Finding data (the Data Explorer)
- `explorer_search(text)` searches everything that holds data at once: connections, their loaded catalogs'
  tables and columns (each table with its DuckDB SQL name), the open tables and their columns, variables
  (names and sources) and blades. Any case, by parts: `cust` finds `customer_id` and `CustomerKey`.
- `kinds=["columns"]`, `connection="Shop"` narrow it; `column="customer_id"` lists every table with that
  column in every connection (a join's hint). `offers` are connections whose catalog is not loaded:
  `connections_load_catalog`, then search again.
- The Data Catalog page (the rail's Catalog, after the Environment: `app_navigate(to="data")`) is the one place to browse
  tables. `explorer_browse` is its tree with nothing typed: every connection with its status (`loaded`,
  `state`: loading, none, failed) and its tables by database and schema (a Power BI workspace's datasets),
  each with its DuckDB SQL name; then the open tables and their columns, Structures' documents and paths,
  APIs' table-returning calls and the blades whose result is a table. `explorer_table(connection, schema,
  table)` is a table's detail: columns (type, nulls), its SQL name, the code that reads it, and whether
  `connections_import_relationships` works for it (Power BI, SQL Server).
- The page's actions are tools you have: Open as table `connections_open_table`, Preview
  `connections_preview_table`, Load `connections_load_catalog`, Import its relationships
  `connections_import_relationships`, Query in a notebook `workbench_window("cell.insertBelow",
  {kind: "sql", source})`, Insert `workbench_window("explorer.insert")`. The same search is the Workbench's
  pane (Ctrl+Shift+E; "explorer.popOut" opens the Catalog page in a window of its own) and Ctrl+K on the
  Tables page.

## How many queries at once (each connection's slots)
- Every connection runs at most 8 queries at once by default, and at most 4 of them are yours (the agent's
  share), whoever asks: the user's open tables and "+" queries, notebooks and scripts in Workbench kernels, the
  background catalog loads and you. Past that a query waits in line, first come first served (the user's
  work goes ahead of background loads), and gives up after its wait limit (2 minutes by default) with a
  refusal whose fix is Try again. Your code in a Workbench kernel counts as your share too.
- So batch: one query that reads what you need (a join, a GROUP BY, columns named) beats many small ones in
  parallel, and a burst of reads past your share only waits. `connections_slots` shows each connection's
  running and waiting counts and limits; `connections_queries` the queries themselves (who, what, tables,
  place in line, elapsed; never the SQL text, which is the user's) and the finished ones; the query history's
  SQL is yours to read (below).
- `connections_cancel_query(id)` stops one: yours at once, the user's only on their Allow.
  `connections_set_limits(name, total, agent, wait)` changes a connection's (total 1 to 64, your share at
  most the total), written into its library file's `[queries]` table and shared with the team library.

## The query history: every query run, tied to its table
- The owner, 2026-11-29: "a query history and tie it to a table so when a project and its tables are reopened we
  can read the SQL that created that table and how out of date it is". Every query that runs through the app is
  kept: a .sql or .pq file's Run (and the statement at the cursor), a `%%sql` or `%%dax` cell and `sab.sql` or
  `sab.dax` in a Workbench kernel, your queries (`steps_run_sql`), a connection's table opened, the "+" tab's query,
  a project's table read again as it opens. Each run: its SQL (or M, or DAX) as written (a `${NAME}` never
  resolved), its language and connection, where it came from (a file and its line, a notebook and its cell, you),
  when (UTC), how long, who, its rows or its error's one sentence, the table it made. Never a row or a value.
- In the open project it is `.sab/queries/` (one small file a run, the last 1,000; each table's last making run
  kept); with no project open, memory only. Shared on a team folder, left out of a release.
- `connections_queries(history=true, search=, filter="made,failed,agent", connection=, table=)`: the runs,
  newest first. `connections_queries(table="north")`: a table's query, who made it ("Made by north.sql, line 2")
  and how out of date it is, three lines in this order: "Ran 3 days ago", "north.sql changed since this ran" (or
  "is gone"), "The source has newer data (orders.csv changed 2 hours after this ran)" or "Not known for this
  source: <why>" (never a guess). `stale` is true when the script or the source says so.
- Actions, by `id` (a run) or `table` (its last making run): `action="check"` asks its sources again (a file's or
  folder's time, a Delta log, a database's own table time where its kind can say: SQL Server, Azure SQL, MySQL,
  MariaDB, Snowflake; another open table made again since); `"copy"` its text as written; `"diff"` the run beside
  its script now (the statement at its line), or beside another run of the same table with `against`; `"script"`
  opens its own file at its line, else makes `scripts/<table>.sql` from it (never over a file); `"run"` runs it
  again as its table, the steps kept.

## Statistics: how each call went (`stats`)
- `stats(action="summary")`: this session's calls (connections' reads, queries and writes; APIs' actions), the
  busiest tables, connections and endpoints with their running figures (count, p50 and p95 in ms, error rate,
  typical rows, bytes and pages, the wait for a slot, last called; kept with the project in .sab/stats.json).
- `stats(action="slowest")`, `"errors"`, `"table"` / `"connection"` / `"endpoint"` with `name` (`Shop.orders`,
  `Shop`, `Orders list_orders`): each call's time in parts (wait, connect, first row or byte, total), size, what the
  source folded and what DuckDB did after, outcome, who and where, the result's fingerprint. Never a value.
- `stats(action="hints")`: what to change, in words: filter at the source (a read of millions of rows naming no
  columns, or filtered after), ask for larger pages, keep it as a table (the same read again and again), a
  connection's line, a failing object. Use it before tuning a table or a query.
