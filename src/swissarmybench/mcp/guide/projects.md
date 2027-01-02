# Projects: a folder

A project is a folder (the owner, 2026-11-17): its notebooks, scripts, apps and structures are ordinary
files at its top, so it can be a Git repository and shared like one. The app's own state is a hidden
`.sab/` folder beside them, plain JSON that reads well in a diff: `.sab/project.json` (each table's source
and steps, the tabs and windows, autosave), `.sab/visualizations.json` and `.sab/visualizations/`
(the Analyze board and its saved dashboards), `.sab/model.json` (the relationships). Rows are written only
on a tick, into `.sab/data/`, which Git ignores (`.gitignore`, `.sab/.gitignore`).

## The home page: the Project Explorer
- `projects_list(by?, descending?, type?, q?, where?)`: every project as a card: the local projects folder's
  and the shared projects folder's (Settings' Local and Shared projects folders: `projects_folders`, setting
  one waits for Allow) and every one opened from elsewhere. Each card is `where`: "shared" (under the shared
  projects folder, a folder the user pushes and pulls with Git; the app never runs git) or "local", and
  `copied_from` when it is a local copy of a shared one. Each card: name, type (`needs` when its extension is off), last opened, last changed, created, its folder,
  counts (notebooks, scripts, apps, tables), Git (`repository`, `branch` from .git/HEAD), `missing`.
- `projects_sort(by)` (remembered): opened, name, type, changed, created, custom; `projects_sort(order=[...])`
  or `projects_sort(move=<folder>, step=-1|1)` for the custom order.
- `project_types()`: each type New project makes, explained for beginners (title, for whom, what you get,
  an example; `make` is what to send to `project_new`).
- `project_rename(path, name)` (not the open one), `project_remove_from_list(path)` (no file is touched;
  `to=<folder>` locates a moved one). Show in folder and Delete (to the system's trash) are the user's
  only: never yours.

## Local and shared
- `project_new(name, where="shared")` makes it in the shared projects folder (refused until it is set).
- `project_share(path)`: a local project copied into the shared folder (never `.sab/data/`, nor its `.git`;
  the original kept), then opened. Waits for the user's Allow.
- `project_copy_local(path, name?)`: Make a local copy of a shared project (no rows; its project.json says
  `copied_from`), then opened; a name taken there answers 409 with a free one. No Allow needed.
- Opening or making a shared project whose connections only work on this machine says so once (the
  portability rule): teammates and a Function App can't use them.

## Guarded by the app (`projects_guard`)
Every project keeps each file's fingerprint in `.sab/guard/` (one small file each, so two computers saving at
the same instant lose nothing) and its last versions in `.sab/versions/` (10 a file, 50 MB a project; a
rebase's pinned in `.sab/pinned.json` until the next release; a data file never kept). A file changed, deleted
or added outside Swiss Army Bench is said in one line. A release opened as a copy refuses every write.
- `projects_guard()`: `files` (each `path`, `state` changed|deleted|added, `restore`, `by`), `words`, and
  `presence` (who else is in the project now: `here`, `words`; read only).
- `projects_guard(action="keep"|"restore"|"diff", paths=[...], project?)`: Keep their change, Put mine back
  (another project's: Allow), Show the difference (`mine`, `theirs`).
- A save over a file someone changed is refused: Reload, or Keep mine (`force`).

## Open, new, save, close
- `project_new(name, type?, folder?)`: the folder made in the projects folder (or `folder`, or `path`: a
  new or empty folder), scaffolded (data.ipynb with the open tables, data.py, .gitignore, README.md, the
  type's own files) and opened; `.sab/` is written at once. Autosave is on unless `autosave=false`.
- `project_private(on)` (waits for Allow): kept in .sab/project.json; a private project's documents are never
  sent out by an extension (GitHub Copilot's completions). `project_recent` says `private`.
- `project_open(path)`: a project's folder. A plain folder answers `not_a_project`: `make=true` makes it
  one around its files, never writing over one. With unsaved changes open it is refused: save first, or
  `discard=true` when the user said to let them go.
- `project_save(keep_rows?)`: `.sab/` written, each file only when it changes (a save that changes nothing
  changes no byte). Documents are saved by their own Save (`workbench_save`). With no project open,
  `path` makes the open work a project there.
- `project_copy(path, data?)`: Copy project to a new or empty folder; `data=true` copies `.sab/data/`
  too, and then waits for the user's Allow.
- `project_close(discard?)`: its tables, the Analyze board and relationships close; the folder stays.
- Nothing runs code on open: a table made by a notebook comes back when that notebook runs.
- Pinned documents (the owner, 2026-12-02): `project_pins` lists the project's pinned Markdown files as Home's
  cards (title, a few lines, "4 of 9 done" for a to-do list, open annotations, when it changed and by whom);
  `action` pin, unpin or move (`to` "left", "right" or a place) with `path` relative to the project. The pins
  are `.sab/project.json`'s `pins`, shared with everyone and carried by a release; a rename takes its pin along.
  The user clicks a card to read and edit it full screen; edit a pinned file like any Markdown file
  (`workbench_file` blocks and edit_block, `workbench_save`): an open reader shows your edit at once, and the
  card names you by your MCP client's name.
- A project of a newer format opens read-only: say so; it cannot be saved here.

## Everything is the project's own
- Its notebooks, scripts and apps: `project_documents(kind?)`. A document from elsewhere is copied in
  with `project_import(source=<file>)`; `project_import(source, list=true)` shows what another project
  folder offers.
- Connections, APIs, blades and variables are the library's (every project has them); its saved
  the Analyze board's dashboards are the project's.
- Never a password in a project: a connection's password comes from each computer's keyring,
  environment or vault, by name. Where none is set, `connections_list` gives the connection a
  `needs_password` with its fix, and its tables wait in `problems` with "Set the password".

## Tables come back from where they came from
- Each table keeps its source and its steps: a connection (by name) with its table, a file
  (relative to the project when it is inside it), the project notebook that makes it, or a "+" tab's query.
- A pasted or pushed table has no source: its rows are kept only when ticked
  (`project_save(keep_rows={"pasted_1": true})`). Your save then waits for the user's Allow.
- A table that cannot come back is listed in `project_recent`'s `problems` with its fix: "Add
  connection Warehouse" (`connections_create`, then `project_table_fix(table)`), "Find orders.csv"
  (`project_table_fix(table, path=...)`), "Open data.ipynb" (run it), or "Remove"
  (`project_table_fix(table, remove=true)`).

## The outline: ARCHITECTURE.md
- `project_outline()`: the open project as one markdown document for someone joining it, the same eight
  sections every time: Overview (name, type, purpose from README.md's first paragraph, the folder),
  Data sources (each connection and API it uses: kind, sign-in, portability, the variables it needs by
  name and source), Data model (each table it uses: where it comes from, columns by name and type, the
  relationships as a Mermaid erDiagram), Transformations (each table's steps in words and as one DuckDB
  query; data.ipynb's named cells: what each makes and reads), Lineage (a Mermaid flowchart: sources,
  tables, cells, deliverables), Deliverables, Running it (packages, scripts' run settings, a checklist
  for a Function App or a hosted Streamlit app), Open issues. An empty section says "None.".
- `project_outline(write=true)`: writes it as ARCHITECTURE.md at the project folder's top, as the user's
  Export outline does (only when its bytes change: `written` says). Not destructive; no Allow.
- Metadata only: never a row, a value or a count from the data, a secret, or a path outside the folder.
  The same project gives the same bytes (no timestamp, no version). Names in `code` are data.
- Use it to brief yourself on a project, or when the user asks for its architecture or documentation.

## The change log (`changes`)
- Every change to the open project's objects is one change of the project's history (`.sab/history/`, never a
  value; `guide(topic="history")`): the change log is its view, kept for the agent's quick look:
  a table's steps, columns or source; a connection's settings or sign-in; an API's specification or an endpoint's
  learned shape (the app saw it); a notebook's
  cells, a script's definitions; a variable by name; a setting; a library added.
- `changes(action="last", object="table:orders")` (or a name alone): the last change, with its words, the
  difference by name (a column's type said) and the fingerprints before and after. `"history"` with `n`,
  `"since"` with `since` (an ISO time: when you last looked), `"search"` by `kind`, `who` (user, agent, app) or
  `word`. History's live log shows the same events (`app_session(changes=true)`).

## A repository as a workspace (`repository_`)
- A workspace is one repository folder. `project_open(path=<a cloned repository>)` opens it at once (a `.git` at
  its top) and writes NOTHING into it: no .sab/, data.ipynb, README.md, .gitignore, scaffold file, `.venv` or
  requirements.txt line; Autosave starts off, and no guard, presence, history or query history file is written
  until the user saves (`project_save`). Refresh, Make it now and Install stay the user's or yours to ask for.
- `repository_scan()`: its branch (read from .git/HEAD as text; git is never run), every Databricks bundle (its
  targets, jobs, pipelines, the files they use), every .sql file, every Swiss Army Bench project inside it and
  every data model file (`.sab/model.json`, `*.relationships.json`) at any depth; `cut` when a cap (8 folders
  deep, 20,000 entries, 2,000 files kept, 5 seconds) was reached. What .gitignore ignores is skipped.
- The data model stays in the repository as JSON: each project's `.sab/model.json` (a relationship set) and any
  `*.relationships.json`. Exactly one found and nothing in the ERD yet: it opens in the ERD by itself; several:
  `repository_model(action="open", path=...)` merges one in, `action="project"` opens a nested folder as the workspace,
  `action="save", path="model/sales.relationships.json"` writes the ERD's model there (only when its bytes change).
- `repository_sql(path="sql/orders.sql")`: the connection proposed for a .sql file with no `-- connection:` line,
  ranked, each with why: the bundle whose job runs the file (its target's workspace host and SQL warehouse matched
  to a saved Databricks connection), then the tables it names in a connection's known catalog. Several equal:
  none is chosen; none: `ask`. Nothing is saved until `repository_sql(path, connection=...)` writes the line;
  then `workbench_sql` runs it there.

## Databricks Asset Bundles (`bundles_`)
- `bundles()`: every databricks.yml of the open project: targets (mode, workspace host, the saved Databricks
  connection each signs in with and why), jobs and pipelines (their resource keys), the app's own problems.
- `bundles_check(path)`: the app's check of the file's shape (bundle.name, a target's mode, one default, a job
  task's task_key). The whole check is the Databricks CLI's: `bundles_do(path, action="validate", target="dev")`.
- `bundles_targets(path, target, connection)`: which saved Databricks connection a target signs in with (by name,
  on this computer, never in the repository). None chosen: the one saved connection on the target's host, else the action asks.
- `bundles_do(path, action, target, resource?)`: validate, deploy, run (a job's or pipeline's key; it starts it
  and does not wait), summary, destroy. EVERY one waits for the user's Allow (yours always; the user's own Deploy
  to a production target and every Destroy are asked too). The CLI signs in as the chosen connection (a service
  principal by OAuth machine-to-machine, an app registration, a managed identity; a personal access token is a
  Local connection); no secret's value ever comes back. Deploy, run and destroy are each a change in the
  project's history. `action="runs"`: the last outcomes; `action="stop", run=...`: stop one.
- `bundles_cli()`: is the Databricks CLI here (PATH or the app's state folder), its version. Missing:
  `bundles_cli(install=true)` downloads the pinned release from Databricks' GitHub releases, checked against its
  published checksum, on the user's Allow. New file's "Databricks bundle" type writes `<name>/databricks.yml`.
