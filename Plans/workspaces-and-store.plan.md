# Workspaces and the shared store

The owner, 2027-01-01. It replaces projects with repository workspaces and moves the app's own shared
records out of the repository into a DuckLake or Delta Lake store, as the owner's Graphy-Code does.

## The owner's words

- "I want to make swiss army bench about data modeling only" and "this app will no longer build applications".
- "I should be able to open a repo as a workspace in sab and then it detect and let me explore asset packages
  and .sql files. I should be able to open files it can autodetect connections for me to run that query."
- "we should store everything in the repo related to the data model json as we already do and autodetect them"
- "projects go away in favor of repos and workspaces"
- "I actually wanna use the Graphide model of storing it in a ducklake. go find that repo here its mine and read
  how it lets me configure delta lakes and use that model" (the repository DylanCodyBrown/Graphy-Code,
  `crates/store`, `docs/manual.md` "Keep a copy in a graph store", `docs/graph-format.md` "The graph store")
- "app tables will live in the ducklake deltalake but the queries themselves can exists as sql files or as
  asset bundles if bundled in the repo only not replicated to the lake. the lake is for share app features so we
  can edit and do things in realtime."
- "collaboration panel stays for queries and is backed by the ducklake"

Chosen in answers: a workspace is one repository folder; Git is shown, never run (Releases go); team folders
keep the shared library only; one store per team, each workspace's rows tagged by its repository; the
Collaboration panel, the history and its comments, annotations and the query history move into the store;
with no store set up, the same tables go into a DuckLake on this computer, which Settings can move later.

## 1. Workspaces

- **A workspace is one folder, usually a cloned repository.** Open folder… opens it; the recent list is the
  recent workspaces. The word "project" leaves every screen, command description and guide. Project types
  go (with Accounting and Power BI removed there is only one kind). Old project folders open as workspaces.
- **What stays in the repository** (shared through Git, the user's own commits): the queries (`.sql`,
  `.pq`), Databricks bundles (`databricks.yml` and what it includes), the data model's JSON (the model, its
  relationship sets, the data dictionary), documents and scripts. Written only on the user's save, byte-stable,
  only when the bytes change. Nothing else is written into a repository: no README, .gitignore or scaffold
  files unasked.
- **What the app finds by itself on open** (a bounded walk off the loop, skipping what .gitignore ignores):
  every bundle with its targets, jobs and pipelines; every `.sql` and `.pq` file; every data model file. A
  repository may hold several models: the user picks (the agent too).
- **A query file knows its connection.** Its `-- connection:` line, else a proposal with its reason: the bundle
  target's workspace and warehouse, then the tables it names matched against the saved connections' catalogs,
  else the list. Never saved silently.
- **Git, shown:** the branch and which files changed, read from `.git` as text. Commits, pulls and pushes stay in
  the user's own Git tools. Releases and History's Release a new version go; each removed command answers in
  one sentence.
- **This computer's own state** (open tabs, layout, a table's steps, window places) moves from `.sab/` to the
  state folder, keyed by the workspace's folder, so a repository never fills with app files.

## 2. The shared store, as Graphy-Code does it

**Kinds**, set up once in Settings (Shared store), for the whole team:

| Store | Files | Catalog |
| --- | --- | --- |
| DuckLake (recommended) | Azure Data Lake Storage Gen2, Amazon S3 or a folder | Azure SQL (community `mssql` and `mssql_ducklake`), PostgreSQL, a file, or a catalog file beside the files on Azure |
| Delta Lake | Azure Data Lake Storage Gen2, Amazon S3 or a folder | none: every earlier state stays |

**What Graphy-Code does that the store copies** (`crates/store/src/connection.rs`, `sync.rs`, `store.rs`):

- Tables in a schema of the app's own (`sab`), apart from anything else in the database or lake; in Azure SQL
  an existing lake may be used, the app adding only its schema. One database holds one lake.
- Opening: the extensions installed and loaded (`SET autoload_known_extensions = false` for Azure SQL, whose
  catalog needs `mssql_ducklake` in place of DuckDB's own `ducklake`); the sign-ins as DuckDB secrets; the
  lake attached with `DATA_INLINING_ROW_LIMIT 0` (rows always in the files) and `CREATE_IF_NOT_EXISTS false`;
  founding a new lake is a step of its own, into a folder only the app's files use.
- A writing trial at set-up (BEGIN, CREATE TABLE, INSERT, ROLLBACK) so a missing right shows at once.
- Every row says who changed it last and when (`modified_by`, `modified_at`, Coordinated Universal Time). A
  record made of several rows writes its head row last, so nobody sees half of it.
- Changes go out two seconds after typing pauses and when the workspace closes; others' work is fetched every
  30 seconds or as often as chosen; the status bar says how syncing goes.
- Upkeep once a day, only in a lake the app made and no other tables share: expire snapshots older than a day,
  merge adjacent files, clean up old files; orphaned files after seven days.
- Secret values never go to the store; a key is masked in every message.
- The first connection fetches the DuckDB extensions; without internet access, say so in one sentence.
- A catalog file beside the files on Azure (no database at all): a save replaces the catalog only when nobody
  saved since it was fetched, otherwise it is made again on top of theirs.

**The tables**, each row tagged by `workspace` (the repository's remote address when it has one, else its
folder name; compared in any case):

| Table | One row for each |
| --- | --- |
| `threads`, `messages`, `reactions` | Collaboration panel thread, message, reaction, resolve or pin |
| `sessions`, `changes`, `comments` | History session, change (with its difference, secrets masked), comment and its events |
| `annotations` | annotation and its events |
| `queries` | query run: its text as written, connection, where from, who, when, rows or error sentence, table made |
| `presence` | person in a workspace now (name, computer, page, file path) |

Never a row of the user's data, a value or a secret, as today's `.sab/` records.

**With no store set up:** the same tables in a DuckLake on this computer (a catalog file and a folder in the
state folder). Settings' Move to a shared store copies them once, then the shared store is used.

**Queries are not in the store.** A query file lives only in the repository; its runs' history lives in the
store. A bundle is never copied into the store.

## 3. What goes (the owner's cuts, 2027-01-01)

The Analyze page, Accounting, the Power BI feature, the data sandbox, API building (API connections stay),
exported automations, the app-page starters and HTML design cells, the My extensions page (Copilot's sign-in
and folder extensions move to Settings). Releases (Git shown, not run). Project types. Team folders' shared
projects (the library stays).

## 4. Order

1. Merge the three running branches: `bundles` (Asset Bundles, a repository opened as a workspace, a query
   file's connection proposed), `lakes` (Delta tables from the ERD, S3 sign-ins, browsing lakes), `slim` (the
   cuts).
2. The store: its settings and set-up (kinds, sign-ins, the writing trial), opening, founding, sync and upkeep,
   the local DuckLake; then each feature moved onto it, one at a time, older `.sab/` records read once.
3. Workspaces: projects renamed away, this computer's state out of `.sab/`, Git shown, Releases removed.
4. Both suites, the browser tests on a desktop, screenshots, release on the owner's word.

## Open

- A workspace's tag: the remote address changes when a repository moves. Say so, and offer to move its rows.
- The Databricks bundle runs' history: the store's `changes` or a table of its own.
