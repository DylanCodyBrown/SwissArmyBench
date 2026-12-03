# CLAUDE.md — Swiss Army Bench

A desktop app (PySide6: each page a window, drawn by Qt WebEngine) over a local Python server (Starlette +
uvicorn + in-memory DuckDB) that lives while the app is open: tabular data in live AG Grid pages, with steps,
profiling, SQL, export, verified code generation, charts and an MCP door for agents. The owner, 2026-11-18:
"Change that to the primary install. It's not an extension it is the app framework now and it should have been
since the start." The browser stays possible (`swissarmybench open --browser`), secondary. It runs only on the
user's machine. This repository is the whole product: the Python package at the root and its front end in `blazor/` (the VS
Code extension went 2026-11-21, the simplicity pass; the classic pages in `web/` went 2026-11-23).

One package, two installs (`python build.py` builds the wheel, page inside): the plain wheel is a
standard-library-only push client for any Python environment; the `[server]` extra is the app (the server and
the desktop app, PySide6 6.12 pinned), installed once per machine as a uv tool (`uv tool install
"<wheel>[server]"`, the installers add a Start menu / Applications / applications-menu launcher), opened by
`swissarmybench`.

- **The front end is `blazor/` (the owner, 2026-11-23: "blazor has my approval, do the swap", then "we can swap
  over to full Blazer do not keep both in sync in parallel"):** C#, Blazor WebAssembly, Fluent UI (blazor/README.md),
  the only front end; the classic pages (`web/`) are deleted, with no switch left (no Front end setting, no
  `open --classic`, no `SWISSARMYBENCH_FRONTEND`, no `app_frontend`). Every old page's address (/workspace, /g/<grid>,
  /notebooks, /scripts, the Canvas, the Widgets window, the analyzer) answers with its Blazor page
  (server/frontend_pages.py), so bookmarks, pushed grids and the desktop app still land. Its interop bundles AG Grid,
  Monaco, Plotly, Vega and Mermaid from the npm packages `blazor/package.json` pins. C# follows
  .claude/skills/csharp-clean-code/SKILL.md. **A Release build is compiled ahead of time to WebAssembly** (the
  owner, 2026-12-01: "rebuild compiled in browser"; `RunAOTCompilation`, Release only: Debug and bUnit stay
  interpreted): it needs `dotnet workload install wasm-tools` (the release workflow installs it), takes several
  minutes and publishes about 47 MB, served plain (Brotli copies started slower) and kept by the window.
- **The server's life follows the app (the owner, 2026-11-18: "I wanted the server to simply run while the app
  is active and shutdown when it's not"; the tray and start at sign-in removed "entirely"):** it stops 30 s after
  the last window closes (at once when the desktop app closes), or 10 minutes after the last request of the
  agent, VS Code or a Python session with no window open (services/lifecycle.py; `app_lifecycle`); an open
  project is saved first (Autosave on) or the stop waits. No tray, no start at sign-in, no watchdog.
- **Nothing holds the event loop; the start defers (the owner, 2026-12-01: "Slow to open, slow to click anything
  even the Claude code button took 10 seconds").** A route's slow reading (files, a folder walked, a package
  imported, a process, the keyring) runs off the loop (server/http.py `off_loop`, `asyncio.to_thread`); what a page
  asks again and again is kept and looked at again in the background (Claude's installs, five minutes; Power Apps'
  tools; Copilot's sign-in; a project card's facts while it is unchanged). tests/test_loop_lag.py fails a main GET
  route that holds the loop past 100 ms. The start draws the first window first: catalog loads, vault names, the
  update check and the look for Claude wait 15 to 20 s. A project opens before its connections' and queries' tables
  are read again (each tab says "Reading again…" until it arrives; the agent's open and `wait: true` wait). The
  installers and Update to X compile the app's Python files (`--compile-bytecode`). The published .NET files,
  named by their content, are kept by the window for good (`immutable`); the rest are checked each time.
- **Heavy work never runs on the page's thread (the owner, 2026-12-01: "we should thread things like the catalog
  updates, larger queries so the grid can just say loading, and app canvases get their own threads").** The rule:
  what is heavy runs on the server (its worker threads, a child process) or in a process of its own, never on the
  page's thread; anything long says so where it is (a table's Loading… with Cancel past 300 ms, interop/agGrid.js;
  the thin bar; Reading again…) or holds the one lock when the user must wait; embedded pages run in a process of
  their own where the browser allows (a sandboxed frame: an HTML cell's design, a document's preview, a code app
  live; the desktop app starts Qt WebEngine with `--site-per-process`, domain/desktop.py ENGINE_FLAGS). The DuckDB
  pool keeps a lane for the quick reads (a grid's window of rows, its count; adapters/database.py PriorityWorkers),
  so long queries never hold them. A canvas playing and a widget running still share the page's process (framed
  from the app's own site for Streamlit's upload; docs/ideas.md: the owner's call). tests/e2e/blazor/
  test_grid_loading.py and test_live_frames.py, tests/test_desktop_shell.py hold it.
- **Catalogs never slow a project's open (the owner, 2026-12-01: "I have a hunch our catalog builder is what's
  killing the projects when I open. It could probably use a bit of dynamic SQL magic to speed it up and load one
  schema at a time").** The app's start and a project's open read NO catalog from its source. The library's shared
  catalog (catalog/<connection>.json) is the first answer, said as known from the library, for the completion, the
  tree, the Data Explorer, the ERD and the agent. A kind whose record says `by_schema` (SQL Server, PostgreSQL, MySQL,
  Oracle, Snowflake, Trino, Databricks: adapter.py 1.11.0's `schemas` and `listed(source, schema)`, the schema a bound
  parameter) lists its schemas, then one schema when the tree opens it, a query or the agent names it, or the open
  project's own tables live in it (after the open, behind everything); a kind that lists whole says why
  (`whole_listing`) and is read lazily. Each piece comes from the connection's one warm worker (signed in once,
  closed after three idle minutes or when the app stops) through its slots; catalog writes have their own lane;
  the shared catalog is parsed only when it changed and written per few seconds of schemas. A failure is kept for
  the session with its kind and Retry, never tried again by itself; a window's sign-in never starts by itself.
  Measured in docs/verified.md (2026-12-01).
- **One button for one thing (the owner, 2026-12-02: "I found two duplicate buttons today that were meant to do the
  same thing", then, of the survey's 29 findings, "I agree with fixing all of this"; the survey and its screenshots
  were in the session's scratchpad, docs/ideas.md has its open questions).** The rules it left:
  - **Words.** "Delete…", asked first, when a file or a library item goes away for good (a connection, a key vault,
    a folder extension, a blade; the owner: "yes delete is good"); "Remove" only for taking something off a list or a
    view. "Refresh" to read again, "Try again" after a failure, "Show in Tables" for a table already open, "Copy SQL
    name" everywhere a table's SQL name is copied ("Copy name" only for what is not one), "New SQL file" for a .sql
    file (never New query), "Open a file as a table…".
  - **The project's actions are Home's summary's**, the one place: Save, Autosave, Private, Copy project to…, Export
    outline, Import…, Close project; the status bar keeps Save; the Tables page and the Workbench have none (the
    Workbench's project name is a link to Home). Every Save goes through `State/ProjectSave` (Keep its rows asked once);
    `Layout/ProjectSaveHost` draws it and answers another program's Open in the main window only.
  - **Notebooks and Scripts:** the top bar holds the project's name, New, Open…, Save and Save as… (a document's ONE
    Save: a blade's and a structure's too; none on a row, a menu or an inner bar) and "…" (splits, layouts, Data
    Explorer, Commands…, Settings…); a group's "+" the New file types and Open…; a document's "…" only what acts on it.
    API.py's Run API is the one Run of the local sandbox API: the Endpoints panel beside it has Try it and Stop, and
    the APIs page shows its state with Open API.py. The Blades pane is the status bar's Blades, named Blades.
  - **Data:** the Data Explorer (the Catalog page, the Scripts page's pane, Find data) is the one search and tree over
    what holds data, every result with Open where it has a place (`Pages/Catalog/ExplorerOpen`, both views); a
    connection's detail keeps its own tables; the Blades pane lists blades only (a catalog loaded with no connection is
    a line of its own in a typed search). A JSON, YAML, XML or TOML file is edited in ONE place, its Scripts tab: the
    Structures page is where an API's answer, a kernel's value and a paste land, its New structure and Open… go to
    Scripts, and a file shown there another way says Open in Scripts. The project's sandbox panel is the Connections
    page's (the APIs page has one line to it).
  - **Tables:** its header has New SQL file, Open a file as a table… and Paste data…; the Table row has Steps (the
    steps window) and no Filter, Rename, Group by, Relationships or View steps (the Column row keeps the first three).
    The Key Finder (two tables) and the ERD's Find and Manage relationships (every table) are one family.
  - **One way in each:** What's new is the status bar's version button (the update dialog links "Release notes on
    GitHub"); Follow the agent is History's switch (the Session page was, 2026-12-02); the beta switch and its export
    are the status bar's Beta menu and Settings'; a connection's detail has crumbs and no Back; History's empty live
    log shows only its filters (Launch Claude is the status bar's; the owner, 2026-12-03: "not needed"). Every control taken off a page kept its agent command.
- **One lock of the whole app (the owner, 2026-12-01: "work on one uniform way to lock the whole app when something
  is processing in the background").** The rule: **one lock, drawn by the shell; the server announces it; a page
  never draws its own blocking overlay; background work never locks.** A use case the user must wait for holds
  `ws.locks.held(words, who, cancel)` (services/app_lock.py) while it runs: opening, making, closing and copying a
  project, the project's Python install, a library's install or update, Update to X, a rebase, a team folder's join
  or start. Every window (a popped-out one too) hears the `app_lock` notice (start, progress, end: id, words, step,
  percent, cancellable, who) and State/AppLock with Layout/AppLockOverlay draws it once, 300 ms after it begins:
  dimmed, the rail and the page inert, focus held, its words, step or share, the seconds, Cancel where it can stop.
  Locks nest; a failure ends its lock with its one sentence; the socket coming back asks GET /app/locks again. The
  agent's own long calls lock the user's windows ("The agent: …"); `app_screen` and `app_lifecycle` say the locks,
  `app_lifecycle cancel` stops one. Background work (catalog loads, checks, previews) shows only the thin progress
  bar at the top of the page (pageLog.js: any call past 300 ms). tests/test_app_lock_rule.py holds the rule; the
  page's own thread held past 100 ms is a `longtask` line in the beta log.

- **Renamed (the owner, 2026-11-15):** SwissArmyGrid is now Swiss Army Bench: `swissarmybench`, alias `sab`.
  Write only the new names; the old ones are no longer read (removed 2026-11-21, the simplicity pass; README
  "Renamed from SwissArmyGrid"). The GitHub repository is DylanCodyBrown/SwissArmyBench (renamed; the old address redirects).
- **Renamed (the owner, 2026-11-16):** the Sandbox is **Visualizations** and the Diagram the **ERD**
  (`?view=erd`); both old names were removed 2026-11-21 (the simplicity pass). Internal names (the `agent` view, CSS classes) kept the old word.
- **Renamed (the owner, 2026-11-19): Visualizations is Analyze, and the analyses live there** ("Let's move the
  analyze from the table bar to the visualizations pane and then rename the visualizations pane Analyze" /
  "Every analysis should automatically push to the analysis visualization area" / "make it stupid simple";
  design principles 8.7 and 8.13). The Analyze page has a toolbar of every analysis and one guided form beside
  the board; every result lands on the board by itself; the grid page has no analysis on it (no Analyze menu,
  no Fit test or Outliers on a header, no Tie-out on the Compare row; Compare, the quick Profile and the Key
  Finder's window stay). **Each analysis has one data contract** (domain/analysis_contracts.py) that the form,
  the column picking, the made-up sample, the fixes ("Make it fit": grid steps, never applied by itself), the
  ranking (Check this table), the agent (`analyze_contracts`, `analyze_check`, `analyze_plan`, `analyze_run`)
  and Python (`sab.analyze.<analysis>(df)`) all read through one checker (domain/analyze.py). Write `analyze_*`,
  `sab.analyze`, `?view=analyze` (the chart's code is `analyze_chart_code`). The old names (`visualizations_*`,
  `sandbox_*`, `sab.visualizations`, `sab.sandbox`, their addresses and project.json keys) were removed
  2026-11-21 (the simplicity pass). Files on disk and internal names kept the old word
  (`.sab/visualizations.json`, client/visualizations_client.py).
- **Renamed (the owner, 2026-11-23): Grids is Tables** ("I have held out but I think grids can just be renamed to
  tables across the app now"). Every word a person or the agent reads says table: the rail's Tables and its page,
  Open as table, Open in Tables, the server's refusals, notices, Session entries, context.md, the MCP guide and
  index, the commands' descriptions ("The open table's id."), README.md and the user guide; a grid as one view of a
  table is a tab where the words need it ("In 2 tabs"). The page's address is `/blazor/tables` (`?grid=` kept);
  `/blazor/grids` still lands there and is marked Tables, `/g/<id>` and `?view=grids` answer with it, app_navigate's
  place is `tables` (`grids` read as it), and the desktop app's pages use the new one. Internal names kept the old
  word: route paths (`/grids/...`), JSON keys (`grid`, `grids`), command and argument names (`tabs_close_grid`,
  `grid`), the guide topic `grids`, the rail area's id `grids`, SQL's `grid` view, Python and C# names
  (`Pages/Grids`, `GridsPage`, `Api/Grids`), CSS classes, data.py's `structures read as grids` marker. AG Grid the
  library, the Canvas's layout grid and the Analyze board's 12-column grid keep the word.
- **Every new file is named first and written by the server (the owner, 2026-11-27: "Everything should get a name
  or the file is not created and yes every file should go scaffolding file on the back. The list of follow-ups
  available should change with projects").** There is no untitled document anywhere. Every way to make a file (the
  Scripts page's New file dropdown and its tab strip's "+", the Files pane's "+", the
  palette, the Notebooks page's New notebook, New Excel workbook, the Tables page's "+", Ctrl+T, Ctrl+N and New
  query, the Structures page's New, an address `?new=<type>`) opens the ONE New file dialog with the type preset:
  its name, its folder, a SQL file's connection, a diagram's kind. Create has the server write the type's starter
  (domain/new_files.py), then the tab opens; Cancel makes nothing. With no project open the dialog asks a folder
  of this computer (Browse…: the file picker) and the file is written there, a loose file as before. **The list
  follows the project:** GET /scripts/files/new is the base's types plus the open project's type's own, declared
  in its extension's MODE (`new_files`) and made by that extension's own "new" path (services/hooks.py
  new_file_makers): Streamlit a widget and a canvas, Accounting a workbook design, a Power Apps code app a page.
  The front end draws whatever the list says and names no type. The agent: `workbench_file` new always names its
  file (`to`); a call with no name is refused in one sentence; `types` follows the project.
  **New and Open… are every page's top bar's (the owner, 2026-12-02: "the new buttons should be consistent and in the top bar"):** always there, first, the same look (New
  the accent button); an empty state never repeats them, it names them in words ("No connection yet: add one with Add
  connection above."). The Notebooks and Scripts pages' cards each have a button (the owner, 2026-12-01: "each of
  those cards should have a delete button with a pop up that asks if we are sure"): what it does is the server's word
  on GET /workbench/home's recent files (`delete`): `trash` (Delete, asked first), `library` (Delete from the library:
  the Connections page's, asked first, "This cannot be undone"), else only Remove from Recent (POST
  /workbench/recent/remove; the agent's `workbench_home remove`).
- **Project documentation (the owner, 2026-11-27: "The idea is the context documentation for a project can be
  created and edited").** A project's docs (Markdown, HTML, SVG, Mermaid diagrams, wherever they sit) are written
  and kept up to date inside the app, by the user and by the agent with the same commands. The Scripts page's
  Files pane lists them in **Docs** (README.md and ARCHITECTURE.md first); New file has the documentation starters
  (a README, a decision record in docs/decisions/, a data dictionary of the open tables by name and type only, an
  HTML page, a Mermaid diagram of six UML kinds in docs/diagrams/); context.md's Documents lists the docs by path
  and title only, NEVER their text (nor in the prompt hook: the screen state's reasoning). **A text document's
  tab has one Preview toggle** ("html, markdown, and renderable code should get a preview toggle"): Read or
  Preview, Split (source beside preview, scrolling together, following typing) and Source, remembered by the
  tab. Markdown opens read, block by block ("Our markdown reader and inline editor would be a great addition"):
  a click turns one block into its source, Escape or a click away writes it back into only that block's
  characters (domain/markdown_blocks.py) and saves; a task box ticks in the file; ```mermaid draws. An HTML page
  and an SVG picture are drawn ONLY in the HTML cells' walled-off frame (wwwroot/design.html), never in the app's
  page: its policy loads nothing from the disk or the network, so files beside an HTML page are not loaded, and
  the preview says so. Mermaid (.mmd, .mermaid; a mistake shows Mermaid's message and its line, never a blank;
  the drawing saved beside the file as SVG or PNG on the user's click) and Vega or Vega-Lite specs (.vl.json,
  .vg.json) use the bundled renderers. No new package. PlantUML is out (it needs Java or an outside server).
  **Pinned documents (the owner, 2026-12-02: "I want a way to pin markdown files in the project. This pins them to
  the project home page ... This is how we can pin a project plan or a data model context file or a to do list to a
  project and keep up with work"; asked, "Anyone, shared"; then "They don't have to be tabs either ... it could be a
  card that pops out").** Any Markdown file of the open project is pinned from its right click in the Scripts
  page's Files pane, its tab's "…" or the palette (Pin to project home, Unpin from project home); the pins are
  `.sab/project.json`'s `pins` (paths relative to the project, in order; written at once, only when they change,
  read from the file each time so a teammate's pin shows; shared, carried by a release; a rename takes its pin
  along). Home's summary has a card each (domain/pins.py, services/pins.py, Pages/Home/PinnedDocuments): its title
  (its first heading, else its name), a few lines of plain text, a to-do list's "4 of 9 done", its open
  annotations, when it changed and by whom where known (a teammate's save, this app's by the user or the agent
  under its own name); its "…" has Open, Open in Scripts, Move left, Move right and Unpin; a gone file's card says
  so with Unpin; with none pinned, words say how. A click reads and edits it FULL SCREEN (Pages/Home/PinnedReader,
  the app's window filling the screen through shell.js sab.fullScreen): a thin strip (title, Read / Split / Source,
  its open annotations, Pop out by the one pop-out's `doc:<path>`, which opens the Scripts page's tab of the file in
  its own window, and Close; Escape closes), the document at a reading width in Read and full width in Split and
  Source, the Scripts page's own reader and editor (TextFileView: a block in place, a task ticked, the source;
  saved the same way, Reload or Keep mine over another's change), its annotations as everywhere, an edit made
  anywhere (the agent's `workbench_file` blocks or edit_block) shown at once. The agent: `project_pins` (list, pin,
  unpin, move); `app_screen` names the cards and the one open full screen; context.md's Documents marks a pinned
  doc ", pinned" (path and title only).
  **ARCHITECTURE.md stays the app's generated outline:** one edited by hand since the app wrote it is kept and
  said, replaced only on the user's word (`.sab/outline.json`: the hash of what the app last wrote).
- **SQL is written only on the Scripts page (the owner, 2026-11-24: "sql authorship will have one place in scripts
  and not on the grid menu"; "also we should allow .sql files" / "clicking the + in grids menu jumps to the scripts
  page with an open script" / "then when you run the file, it adds the table and opens the grid back on the grid
  menu").** A `.sql` file is a script of the Scripts page (Monaco in SQL, the SQL cell's completion and lint; its
  `-- connection: <name>` line, written by the dropdown beside Run file, else DuckDB over the open tables); Run
  file (F5) or the statement under the cursor (Ctrl+Enter) becomes the open table named after the file, run again
  replaced, and the Tables page comes forward on its tab (domain/sql_files.py, services/sql_files.py over the
  "+" tab's server paths; `workbench_sql`). The Tables page's "+", Ctrl+T, Ctrl+N and its empty state's New query
  ask a new .sql file's name there (the New file dialog), then open it; its New query page and query tray went; a query's table shows its query read-only
  with Edit in Scripts. A tab's right click has Rename… (F2: a module with its imports, a notebook, a SQL file or
  an untitled one's Save as; `workbench_file` rename).
- **Power Query (M) is a language of the Scripts page, run by our own compiler (the owner, 2026-11-27:
  "something we should have added a support for m code power query logic. Wish I had it as a supported language
  and those data sets can all be imported into one power query file that can be ran against the data set" /
  "Let's make our own engine that supports creating tables from m code" / "I think the engine should stay
  python" / "Actually I don't care about the conversion. I just want a run button and the power query runs" /
  "Our own power query compiler basically").** A `.pq` or `.m` file is a script of the Scripts page (Monaco in
  M, its problems underlined before a run; its group in the Files pane; New file's Power Query type). **Run file
  (F5) runs every query that is a table, Ctrl+Enter the one under the cursor, and each becomes the open table
  of its name, read "against the original source"**: an open table by name, a file, or the saved connection
  whose settings name the same server and database, through the connection tables contract
  (`[Conn].[schema].[table]`); never the published dataset. A source no connection matches is refused in one
  sentence with Add connection; what the compiler cannot run (a function it does not know, a step that needs
  rows where only SQL is) is refused with its line, its column and its name, never guessed. That holds
  inside a `try` too (duckpq 1.1.1): only M's own errors and what DuckDB raises per row take the otherwise value. One file holds many
  queries (`section S; shared Orders = ...;`): they name each other and run in dependency order; a plain
  `let ... in` file is one query named after the file. A run's table shows its M read-only with Edit in Scripts
  and Show as SQL. **Import Power BI queries…** (New file) writes a .pbix's, .pbit's or .pbip's queries and
  parameters as one file. The agent: `workbench_sql` with a .pq path (run, problems, sql, export).
  **The compiler is duckpq, its own library (the owner, 2026-11-27: "I want to approach this like we could use
  this power query library outside of this application it has applications everywhere"; named `duckpq`):**
  `src/duckpq.py`, ONE file like adapter.py, the standard library and duckdb only, importing nothing of
  swissarmybench (it moves to a repository and a package of its own; docs/duckpq.md is its README; it is not a
  Microsoft product). A table is lazy: every `Table.*` step composes ONE DuckDB statement. It does no I/O when
  it compiles: what it needs it asks by key and the caller resolves. Its contract changes only by adding, with
  its own version and change list, no function over 80 lines and a ceiling that is the owner's to raise; its
  tests (tests/test_duckpq_*.py) import only duckpq, duckdb and the standard library. **The app is one caller:**
  the domain and the services call its compile half only (tests/test_architecture.py), and resolve its sources
  through the app's own engine. An export of a .pq file carries duckpq.py beside it, so the M runs with no app.
  **Workbook queries: .pq and .m are for Excel workbook development (the owner, 2026-11-28: ".m and .pq is more
  for editing powerbi files in place", then "I've changed my mind. I don't want to edit power query in powerbi
  at all. I was the m and .pq features to be aimed at workbook development"; asked which: "Excel's own Power
  Query").** NOTHING writes a Power BI file (Import Power BI queries… stays a read-only copy). **Edit workbook
  queries…** (New file, the palette, a workbook's table's tab menu) opens an .xlsx's or .xlsm's queries (Data,
  Get & Transform) as ONE linked .pq file: Section1.m as Excel wrote it under a first line `// workbook: <file>`
  (relative to the .pq, which lives where New file puts any file: the project's scripts/). The tab says "Saves
  into <workbook>"; the Files pane lists linked files under their workbook's name. Run stays a preview
  (`Excel.CurrentWorkbook(){[Name = "T"]}[Content]` reads the linked workbook's named table). **Save writes the
  .pq, then ONLY the workbook's Data Mashup** ([MS-QDEFF]; domain/workbook_queries.py): Section1.m replaced,
  every other zip entry of the package and of the workbook copied raw, every length written again, permissions,
  metadata and the permission bindings kept; atomically, nothing when the text is the same. A changed query runs
  on Excel's next Refresh; an added one is connection only (its metadata item; never a sheet, a table or a
  connections.xml entry); one taken out of the file is kept in the workbook and said. Never written: over
  queries changed on disk since the file was opened (one sentence, Reload or Keep mine), while Excel has it
  open (`~$<name>` beside it: "Close it in Excel first."), an .xls, .xlsb, encrypted, protected or signed
  workbook, a Data Mashup not as specified. One backup copy before the first write. **A workbook with no
  Power Query yet (the owner, 2026-11-28, asked whether the app should add it: "Yea optional"):** it opens a
  starter, and its save STOPS and offers **Add Power Query to this workbook**: never automatic, never silent.
  On that click (the agent: `workbench_sql` save with `add: true`, and outside the open project the user's
  Allow too) a new Data Mashup is written exactly as [MS-QDEFF] says, with its own example's bytes where it
  gives them (Version 0; Package Parts: Config/Package.xml, [Content_Types].xml, Formulas/Section1.m; the
  default Permissions; the Metadata with one connection-only Item a query; Permission Bindings as the one
  0x00 byte section 2.6 allows), and ONLY the parts the workbook needs to hold it ([ECMA-376] Part 1, 15.2.5,
  15.2.6, 22.5): a new `customXml/item<N>.xml`, its `itemProps<N>.xml` with the item's own relationships part,
  one Relationship in the workbook part's and one Override in [Content_Types].xml; every part that was there
  copied raw. The same lock, conflict and backup rules; the tab's line, the Output and the notice say what was
  added; a Strict Open XML workbook is refused. Never opened in real Excel here (docs/verified.md's list). The agent: `workbench_file` new
  `powerquery_workbook` with `source`; `workbench_sql` workbook, preview (the dry run), save (outside the open
  project: on the user's Allow; `add` for a workbook with no Power Query), reload; `app_screen` names the
  tab's workbook.
- **A query history, tied to the tables it made (the owner, 2026-11-29: "I wish we could have a query history and
  tie it to a table so when a project and its tables are reopened we can read the SQL that created that table and
  how out of date it is along with an option to open as a script, diff against a current script, or copy the
  query"; asked, all three of "Time since it ran", "Script changed since" and "Source data changed", and "Every
  query run"; then "I want a side by side diff" and "Git style with highlights").** Every query that runs through
  the app is one entry (domain/query_history.py, services/query_history.py): a .sql or .pq file's Run and the
  statement at the cursor, a `%%sql` or `%%dax` cell and `sab.sql`/`sab.dax` in a Workbench kernel (its report,
  client/connection_use.py `ran`), the agent's and the SQL box's queries, a connection's table opened, the "+"
  tab's query, a project's table read again as it opens (said "read again as the project opened", the run it
  repeats named). Its SQL (or M, or DAX) as written (`${NAME}` never resolved), language, connection, where from
  (a file and its line, a notebook and its cell, the agent), when (UTC), how long, who, its rows or its error's one
  sentence (quoted values taken out), the table it made, its script's fingerprint; NEVER a row, a value, a
  parameter's value, a secret. In the open project `.sab/queries/<UTC time>-<id>.json`, one file a run,
  byte-stable (two computers on a team folder never write one file), the last 1,000 kept and each open table's last
  making run never dropped; with no project open, memory only. Left out of a release (the team's working record,
  not part of a version: releases.py LEFT_OUT) and ignored by Git (`.sab/.gitignore`'s `queries/`; the owner,
  2026-11-29: "Ignore it in Git"); the guard never watches `.sab/`. **How out of date**, in this
  order: "Ran 3 days ago" (always), "<script> changed since this ran" or "is gone", and "The source has newer data
  (orders.csv changed 2 hours after this ran)" or "Not known for this source: <why>", never a guess; the source is
  asked off the loop as the project opens and on Check now: a file's or folder's time, a Delta log, another open
  table made again since, and a database's own table time where its kind's record says how
  (connection_kinds.py `changed`/`changed_sql`, or `unchanged`: why it cannot; tests/test_kind_records.py holds
  every kind to one of the two). A query's table shows its maker and the three lines on its query panel (Check
  now), its tab a ring while its script or source makes it out of date (the reason on hover). **The actions,
  the same everywhere** (the panel, each History entry, the palette): Open as script (its own file at its line,
  else `scripts/<table>.sql` made from it, never over a file), Diff, Copy query (as written), Run again (its
  table, the steps kept), History. **The Diff is side by side, Git style** (Components/QueryHistory/QueryDiff,
  Monaco's diff editor with `git`): removed lines red on the left, added green on the right, the changed
  characters stronger, a minus or plus beside each changed line, line numbers both sides, unchanged stretches
  folded ("12 unchanged lines"), each side labelled with when, "1 line added, 1 removed" at the top, Previous and
  Next change, an Inline switch (side by side by default; below Monaco's own 900 px it shows inline and says so);
  the colours are tokens.css's `--diff-*` in every theme. The Queries window has a **History** tab (search, Made a
  table, Failed, By the agent, a connection). The agent: `connections_queries` `history`, `search`, `filter`,
  `table`, `id`, `action` (script, diff, copy, run, check), `against`; its SQL is the agent's to read (the running
  queries' SQL stays the user's); `app_screen` names a table's maker and staleness in words and the History tab;
  context.md a query table's maker and staleness by name only.
- **What a connection is (the owner, 2026-11-17): "any connection ... exposes tables that we can write
  duckdb against" / "that is the definition of a connection here".** Every connection kind lists its tables
  and reads one through one contract, and DuckDB SQL names them by the connection
  (`SELECT * FROM [Finance Captive].model_Report`). A thing with no tables (a key vault) is not a connection.
  Connections, APIs, vaults, blades and variables are this computer's library, shared by every project and
  made to be a Git repository (Plans/library.plan.md; the owner, 2026-11-17): the **library** folder, below. An
  API lives in its `apis/<name>/` (API_<name>.py, the API blade, its web call blades, openapi.json, source.json);
  an API's tables are its web calls with Return as table on, and it is not on the Connections page. Key vaults
  are on the Connections page (the owner, 2026-11-23: "Vault connections should be on the connections page"): their
  cards under the connections', added from Add connection's Key vaults group; the Environment's Settings and secrets
  tab lists the variables they give and points there.
- **Connections scale beyond this computer (the owner, 2026-11-17: "we want to advise against any connectors that
  only work locally for the user, this is meant to scale to a function app or up to a hosted streamlit application" /
  "any connector that does not scale to a function app needs to carry a warning that it will only work on your
  machine").** What the app makes (a connection's code, an exported automation, a Streamlit app) must run unchanged on
  an Azure Function App or a hosted Streamlit app: Linux, no desktop, no installed drivers, no signed-in user. So the
  defaults are portable: SQL Server and Azure SQL on `mssql-python`, Dataverse's SQL endpoint on `python-tds`
  ("odbc does not work on function apps"); sign-ins by managed identity, an app registration or a vault. Anything
  that works only here (an installed ODBC driver, Windows integrated sign-in, Entra "as you", the keyring, a path on
  this disk, a desktop app) is advised against, never the default, and carries the amber "Only works on your
  machine: <reason>. On a Function App or hosted Streamlit app use <alternative>." wherever it is chosen or shown
  (the form, the starters, an export), and the agent sees the same. On a connection's card and on Add connection's
  type tiles (the owner, 2026-11-27, then 2026-11-29: "Just use the words local connection") it is a short amber
  badge, "Local connection", with the whole sentence on hover and for screen readers.
- **The front end and the back end (the owner, 2026-11-17): "set a boundary on what is front end and what is back
  end ... a rule that we can never modify the front end of this app" / "including the edition right in this repo and
  a separated install command".** **Editions never modify the front end.** The front end (`blazor/`) is one, shared
  by every edition: it draws what the backend's manifest (`GET /app/manifest`: rail areas, pages, commands,
  connection kinds and their forms as data, cell kinds, languages, Settings, starters, context.md's sections) and
  its OpenAPI routes say exists, and it never names an edition or asks which one it is. An edition is backend only:
  the shared core in `src/swissarmybench/` plus `src/swissarmybench/editions/<edition>/` (Python and its manifest,
  never a `.ts`, `.tsx`, `.css` or `.html`). A front-end change is its own change, made for every edition, only on
  the owner's word, never as part of edition work. Tests enforce it (no folder extension named in `blazor/`; no front-end files
  under `editions/`; each edition's manifest and routes against the shared schema).
- **Every extension is built in (the owner, 2026-11-27: "Also I think all extensions should be built in now";
  asked how: "Merge into one package" and "No Remove").** It reverses 2026-11-17's optional extensions
  (Plans/editions.plan.md) and "It's not an edition now it's the streamlit extension. Preinstalled". **Streamlit**
  (the Canvas and widgets), **Accounting** (an Excel workbook from a Python automation; cession statements and
  invoices), **Power Apps** (code apps), **Power BI** (the model as a Power BI Desktop file, a .pbix as a project,
  Edit in Power BI Desktop), **Git** (Releases) and **GitHub Copilot** (ghost text in
  the editors, off until the user signs in) are on every install, always on: no Install, no Remove, no switch
  (`SWISSARMYBENCH_EXTENSIONS` is not read any more). ONE wheel holds them: each keeps a package of its own beside
  the app's (`src/swissarmybench_<id>/`, the same three layers, tests/test_extension_layers.py) and still declares
  what it adds in its `extension.py` (ID, NAME, MODE, RAIL, PANEL, routes, commands...), read through
  `swissarmybench/extensions.py`'s BUILT_IN, the only place the shared code names them; the front end names none
  and draws what the backend says (modes, areas, panels). Their project types (Streamlit, Accounting, a Power Apps
  code app, Power BI) are project types like the base's BI; the rail's Releases and Power BI areas show
  when relevant (the owner, 2026-11-29: "Show when relevant"): GET /app/areas carries each one's `when` in words
  and `shown`, the backend's decision through its feature's `hooks.area_state` (Releases while the open project
  is connected to a repository, Power BI while a Power BI project is open or a Power BI workspace or .pbix
  connection is saved; an open project not connected gets `action` Connect to releases on Home's project card and
  in the palette); the rail draws the shown ones and follows the notices that change them, the palette's Go to
  and `app_navigate` reach either always, and the front end names neither. Power BI's `pbixray` and `pythonnet` (Windows) are in the `[server]` extra. The app's name in the status
  bar stays Swiss Army Bench. Write "built in", never "preinstalled". **Folder extensions stay** (the user's own, the
  library's `extensions/<id>/`, Plans/folder-extensions.plan.md): the rail's **My extensions** page (the owner, 2026-11-29: "Rename it 'My extensions'"; its
  address and area id stay `extensions`) lists those, with New
  extension…, their Install (missing packages, then Load again), Remove (to the trash) and Show its folder, and a
  built-in feature's own panel where it has one (GitHub Copilot's sign-in). `extensions_install` or
  `extensions_remove` of a built-in feature answers in one sentence that it is built in. An install of 0.0.42 or
  older updates with its own updater, which asks this release for each old extension's wheel: build.py still makes
  an EMPTY wheel of each old name for the GitHub release (no code; the app never asks for them). Read "edition"
  in the rule above as a built-in feature or a folder extension: backend and manifest only.
- **A blade's screen is an IDE (the owner, 2026-11-21: "this entire panel should be an ide, with small save,
  saves, cancel buttons at the top and a play button to execute with a realtime linter and output at the bottom
  to see the results. This is an IDE not a save form"; it reverses 2026-11-17's read-only code).** One slim bar
  (Back, the name, the dirty dot, Cancel, ▶ Run F5, Properties, "…": Show its file, Export, Delete…, Copy as your
  own; its Save Ctrl+S and Save as… are the page's top bar's, 2026-12-02), Monaco with the Workbench's intelligence, Properties (name, description,
  tags, `table` checked live: GET /blades/table-name) closed until asked for, Output | Result | Problems folded
  until something runs (design principle 8.14; the Blazor CodeIde). **The code's bytes are the file's:** Save
  writes the code after the file's header (PUT /blades/{name} {code, stamp}; only when the bytes change; the
  header's variable follows a renamed function); an edit made outside is noticed (the stamp, looked at every
  2 s: taken at once with nothing unsaved, else Reload / Keep mine; a Save over it is 409), never silently
  overwritten. A starter's Save is refused: Copy as your own. Run is Test's child process with the
  output streamed (POST /blades/{name}/run), the result a table (Open as grid) or a value, a failure the error
  panel with the line marked. The agent: `blades_update(code, stamp)`, `blades_run`, `blades_problems`,
  `blades_copy(code)`; Show its file stays the user's click (403 for the agent). The catalog checkbox and the
  blades page's catalog panel went ("what the heck does add to catalog do" / "we dont even need catalog if its
  just tables"): a connection's tables are always listed (a missing listing query is its starter's, on read).
- **Two things: the app and the project scaffold (the owner, 2026-11-22; design principle 12a).** The app is Swiss
  Army Bench itself (`src/swissarmybench/`, the built-in features' `src/swissarmybench_<id>/`, `blazor/`, the library); the project scaffold is what it writes
  into a project folder and an export carries (`adapter.py`, `connections.py`, `API.py`, `data.py`, `data.ipynb`,
  `requirements.txt`, the type's deliverable, the sandbox mirror) and must run without the app. Say which one a change
  is about. **adapter.py and api_adapter.py are the most valuable files** (the owner: "the single most valuable piece of
  code here" / "the api_adapter is equally important ... a way to adapt duckdb and any API to a simple ready to go set
  of front end functions"; design principle 12b): everything above them calls only their plain functions; each one readable file, standard library + duckdb + pyarrow only, its contract changed only by
  adding (a break is the owner's call), its own version and change list, every change tested against every backend
  with the memory and speed numbers recorded, and committed on its own.
- **What SAB is for:** Python-to-DuckDB work on one screen instead of three. SAB brings Python's
  power (analysis, fast data); **DuckDB SQL does the transforming**. Generated transformations are
  DuckDB SQL over the user's own table, never a pandas translation.
- **Where it is going:** [Plans/standalone-workspaces.plan.md](Plans/standalone-workspaces.plan.md):
  a one-command installer that sets up everything; one local server with separate workspaces
  (`sab.create_workspace()`); code goes in the **Workbench** (our own notebooks and scripts on an
  IPython kernel, [Plans/workbench-and-connections.plan.md](Plans/workbench-and-connections.plan.md)),
  Jupyter or Python in the terminal (marimo was built in, then stripped on the owner's call, 2026-11).
  **Rule: code always opens in its own browser window, never in the grid page**, so it can sit on another
  screen. **Notebooks and Scripts are two pages** (the owner, 2026-11-21: "notebooks and scripts should not reuse
  the same page they are seperate things"): /notebooks (the window sab-notebooks: notebooks, and an app's canvas
  beside them) and /scripts (sab-scripts: every .py, never a notebook), each its own Files pane on the right
  (2026-11-22), tabs, session and layout; a file opens on its kind's page from anywhere, a wrong-kind take is refused in one line
  (domain/workbench_pages.py); /workbench redirects. **The Scripts page is a Python
  IDE** ("this is meant to expose the high level code of everything in the app for fine tuning"): Files (the
  project's scripts by module with outlines, Project code, the library's Connections, APIs, Key vaults, Widgets;
  Generated, read-only, with Fine-tune as a script) beside Blades (a blade opens as a tab: bladeDoc, the blade
  IDE's seam): two columns on the right of the code, each shown or hidden by its status bar button and resized by
  its edge, as the Canvas's Properties and Widgets (the owner, 2026-11-22); F12, Shift+F12, F2, Shift+Alt+F, Ctrl+Shift+F, F11 full screen, Ctrl+B; every code file
  follows a change anywhere (the file_changed notice); a made file saved by hand is kept from a regenerate; saved workspaces; the desktop app (PySide6 windows,
  its pages in Qt WebEngine; built 2026-11-18, the browser secondary); and a Power BI style relationships view
  with autodetection. VS Code is optional.
- **The golden rule (the owner, 2026-11-14): every single thing the user can do, the agent can do
  too, through the MCP, with no prompts.** A new user action gets its command in `cli/commands.py`
  (so an MCP tool) in the same change. The only exceptions: the agent cannot answer its own approval
  requests, and no answer the app gives it holds a password's value (`/blades/{name}/python` stays
  refused), and a project's Delete (to the trash) and Show in folder are the user's own (the owner,
  2026-11-17: "the agent cannot delete"), and so is a system file dialog (it opens on the user's screen; the
  agent passes paths to every command directly). Code the agent runs in a Workbench kernel can read what that Python can, which the owner
  accepted; `tests/test_cli.py` NOT_COMMANDS lists the routes without a command and why.
  **The agent reads the screen on demand (the owner, 2026-11-27: "literally just feeding the state back to the
  agent" / "It shouldn't send the screen every turn that will kill context. it should just be accessible when
  needed"):** every window keeps the server told of what it shows, as text (its page, open tab and document, the
  cursor's line, the selection, panes, dialogs, errors, the page's own part: the table in front, a notebook's
  cells, the Canvas, Analyze, Connections, Settings); the server keeps the latest per window in memory only, and
  `app_screen` (the resource swissarmybench://screen) answers from it at once, asking no page. Names only, never a
  value; 8 KB a window at most. NEVER in the prompt hook nor context.md (tests/test_screen_state.py holds it);
  `app_snapshot` stays for a picture.
- **Pop out any page or any table (the owner, 2026-11-27: "I should be able to pop out any page or any grid into a
  new tab of its own and that grid or page should go blank on the original app with a reattach button in the pane to
  bring it back"; then: "Grids should have a reattach button to bring them back.").** ONE mechanism
  (domain/pop_outs.py, services/pop_outs.py, the Blazor State/PopOuts): every page has **Pop out** in its top right
  corner beside the Collaboration buddy, every table on the Tables page's tab row and tab menu, a Notebooks or
  Scripts document in its "…" menu (Open in its own window). It opens at the same address (the same table and
  steps, the same Connections card, the Settings section in view) in a window named `sab-pop:<key>` (`page:<word>`,
  `table:<grid>`, `doc:<path>`): the desktop app's own window, a browser's own tab, the page drawn alone with no
  rail. **One owner at a time:** its old place is blank but for the shared empty state, "<name> is open in its own
  window", with **Reattach** (its window closes, it shows here again where it is now) and **Show window**. The
  popped-out window has **Reattach** in the same corner: back in the main window and closed; with no main window
  open it opens the page in a new main window. Closing the popped-out window reattaches by itself; popping out
  twice brings the window there is to the front; a reload of either window keeps it right (the window says its key
  again; 8 s for a reload, 30 s for a window that never connects). The server keeps which window holds what in
  memory only, never on disk, and tells every window over the live socket (`pop_outs`). A link that leaves what a
  popped-out window holds goes to the main window. The agent: `app_navigate`'s `pop` (out, reattach, show, list; `to` a
  page or `grid:<id>`); `app_screen` says each window's `pop_out`, `popped_out` and `placeholder`. The steps, Key Finder, SQL,
  Queries and Widgets windows are tool windows of their own and stay as they were.
- **A team on a file share; projects guarded by the app (the owner, 2026-11-28: "I like the repo for project work,
  but I need something else for real time collaborations" / "Feel like none of this is lightweight enough to work."
  / "I think we should just let the share live in a file share. I also think it should all be packaged somehow. So
  users cant destroy a project from within a folder without the application. I also want a detection mechanism to
  scan the computer for the shared library"; asked, "Folder, guarded by the app" and "File share; Git optional";
  a database or any new server or service turned down as too heavy).** No new package, no server, no account, no
  sign-in. **A team folder** (domain/team_folder.py, services/team.py): any folder everyone reaches (a share, a
  mapped drive, a synced OneDrive or SharePoint folder), the team library at its top, the shared projects in
  `projects/`, and `swissarmybench-team.toml` (format, name, made, made_by, used_at: names and paths only, never a
  secret; byte-stable). The Team box offers Join a team folder…, Start a team folder… (this library copied in once,
  asked first, never `local/`) and Find team folders (a team held in GitHub went, the owner 2026-11-29: "Remove it"); joined, "Team folder: <name>
  (<path>)", no Pull or Push. Off the network (each look waits 2 s at most, every 10 s) it says so in one line,
  the library moves to its last read copy (the state folder's `team-folders/`) and both are frozen (every atomic
  write refused in one sentence: adapters/atomic_files.py FROZEN), back by itself when the share answers.
  **The guard** (domain/project_guard.py, services/project_guard.py), every project: `.sab/guard/` holds each
  file's fingerprint (path, sha256, size, time; never contents) in a small file of its own named by the sha256 of
  its path, as any Swiss Army Bench last wrote or saw it, shared with the project so a teammate's app save is not
  "outside"; two saves on two computers at the same instant never write the same file (the owner, 2026-11-29:
  "Make it airtight"; an older `.sab/guard.json` is converted once and removed); every atomic write (adapters/atomic_files.py
  WATCHERS) keeps the bytes before and after in `.sab/versions/<path>/<UTC time>` (10 a file, 50 MB a project,
  oldest dropped first; a file over 5 MB or a data file never kept, the owner 2026-11-29: "Leave as is"; a
  rebase's versions and backup pinned in `.sab/pinned.json` until the next release: "Pin until next release"); on opening and every 5 s (with no project open its status is a plain empty answer, and the pages ask only once
  one is open: the owner, 2026-11-29) a change made outside the app is
  said in ONE line ("3 files were changed outside Swiss Army Bench: orders.sql, data.ipynb, …", the bar under
  every page's top) with Keep their change, Put mine back and Show the difference; a card says "Changed outside
  the app". A read-only project (a released version opened as a copy) is never guarded and gets no presence
  file (sab_projects' `writable_folder`), and while it is open its folder is frozen: every atomic write into it
  is refused with "This is a copy of 1.2.0; Copy into a new project to change it." (409; the owner, 2026-11-29:
  "Block every write"), thawed when it closes. Another feature reaches both through Seams (`project_guard`:
  keeps, held, pinned, unpin; `presence`: others_in). Not guarded: what .gitignore ignores, `.sab/`, `sandbox/`, `.venv/`, `.git/`, `builds/`, caches. A
  save over another's change: "Reload, or Keep mine". **Presence** (domain/presence.py, services/presence.py):
  `.sab/presence/<user>-<computer>.json` every 30 s (the name, the page and a file's path inside the project),
  removed on close, fresh for 90 s ("Sam is in this project: orders.sql": the Collaboration panel's header and
  Home; Releases asks before a rebase through `others_in`, never counting this app), and "Sam saved orders.sql" with Reload. **Find team folders** (domain/team_scan.py, adapters/team_scan.py):
  on the user's click or the agent's on Allow only; mapped network drives, Network Shortcuts, OneDrive and the
  sync engine's folders (Windows), /Volumes and ~/Library/CloudStorage (macOS), cifs/nfs/smbfs mounts, /mnt and
  /media (Linux), and folders the app knows; 3 deep, 10 s, no link followed, nothing read but a marker. The agent:
  `team_join(folder)`, `team_start(folder, name, copy)`, `team_find`, `projects_guard` (status with presence,
  keep, restore: another project's on Allow, diff).
- **The project's history: release -> session -> change -> comment (the owner, 2026-12-02: "Every company has been
  moving away from git in substantial ways and pretty much treating it as release mechanism instead of change
  tracking. This app should follow." / "The power move is to make each set of changes part of a searchable history
  so agents and humans can search a release, search its changes, see comments from human and agent about individual
  changes. The grouping is release -> agent or human session -> changes -> comments"; asked: "Yes, local releases
  too", "Everything", "Close or 2 hours idle", "Keep everything"; then "Change session page to history", "It should
  be collapsible based on the groupings I gave you", "A semantic search keyword hybrid would be the power move. For
  each project as the top level of course" ("Small local model", "This project only"), "We should not rely on
  agents to add those history descriptions", "That should be some summary algorithm" and "Opening opens a split
  side by side diff old and new with highlighting").** The project is the top: nothing crosses projects.
  **Kept** in the open project's `.sab/history/` (domain/history.py, services/history.py), laid out like
  `.sab/collaboration/`, one small byte-stable JSON file a record named by its time, its author and its id, so two
  computers never write one file (only the computer whose session made a record writes it again: a session's end or
  title, a change's next edit within its minute): `sessions/` (a person's sitting, from the project's open to its
  close or 2 hours with no change; the agent's, from its first change, signed with its model's name, its optional
  one-line purpose beside the app's title, never in its place; "Outside Swiss Army Bench", what the guard found
  changed outside the app; "Before the history", an older project's `.sab/changes.jsonl` read once), `changes/`
  (a file edited, made, renamed, deleted or restored with its unified difference, edits of one file within a minute
  one change; a table's steps, a connection, a pin, a project setting and everything the change log knows; a query
  that made a table, its query history entry linked), `comments/` (and `comments/_events/`: edit, resolve, reopen,
  delete; who may do what as the annotations: resolve a person's, edit and delete the author's) and `releases/`.
  Every change of a session belongs to the first release made after it; the rest are Unreleased. Never a row, a
  value or a secret: a data file or one over 5 MB keeps a fingerprint and a size only, and a difference's lines that
  look like secrets are masked (a known secret's value, `password = ...`, a bearer token, a long key). Filled from
  what already happens: the guard's watcher (adapters/project_guard.py `listeners`: every app write's bytes before
  and after, the agent's by its request's X-Actor and X-Agent-Name), the guard's look (`outside_heard`), the change
  log (its ONE writer now: services/changes.py hands every event here and `changes` reads the history back), the
  query history (`listeners`), a rename's notice. **Every line is the app's own** (no model, no agent needed): a
  change's ("Edited load.py: 3 lines added, 1 removed, in load_orders()", the Session words for a table's steps or a
  connection, "Ran orders.sql, which made the table orders (1,204 rows)"), and a session's title and summary and a
  release's starting notes from ONE summary algorithm (domain/history_summary.py, deterministic, the same changes
  in any order give the same words): 1. group the changes by what they touched (a file and its function, class or
  heading; a table with the query that made it; a connection; a setting; a pin); 2. weigh each group (lines,
  capped at 200 a change at 0.01 each; 1 a change; 3 for something new; 1.5 for something gone; 0.25 for a query
  run again; a person's and the agent's alike); 3. pick the terms that stand out by TF-IDF against the project's
  whole history (keywords and short words left out); 4. choose the heaviest groups by maximal marginal relevance
  (3 for a title, 4 for a summary, 7 for a release), the rest rolled up ("and 4 more files"); 5. write with fixed
  sentences, one phrase a kind. A session's title and summary are stored in its record (search finds them) and made
  again off the loop when its changes change; a person may rename their own session. **One search** (domain/
  history_search.py): BM25 over each change's words, difference, file, comments, session names and people,
  written here (DuckDB's fts extension is a download), fused by reciprocal rank (k = 60) with meaning: model2vec
  (the owner's approval of the one package; it brings tokenizers, safetensors, huggingface-hub, model2vec-rs,
  jinja2 and tqdm with it, the owner, 2026-12-02: "Keep model2vec as is") and minishlab/potion-base-8M pinned by revision, fetched ONCE into the
  state folder's `models/` on the first search that wants it, its vectors in `models/vectors/<project>.npz` (never in
  the project; made again when missing or the model changes; a new record's made as it is first searched; numpy's
  cosine); with no model it says "Searching by keywords only" and never waits. Each result says words, meaning or
  both; the answer stays grouped. **In SQL** `[History].changes`, `sessions`, `comments`, `releases`: read-only, a
  dataset alias like `[Sandbox]` (services/history.py HistoryAlias), rebuilt from the files when they change, off the
  loop. **The page** is History, the rail's Session become it (its address `history`; `session`, Go to Session and
  `app_navigate session` land there; its area id, files and classes keep the old word: Pages/Session): ONE
  collapsible tree (a release folds to its version, date, notes' first line and counts; a session to who, when, how
  long, its title and the agent's purpose; a change to its one line; comments under each, counted while folded);
  Unreleased and the session open now unfolded by default, what is open remembered per project in this browser;
  Expand all and Collapse all; a search unfolds exactly the branches holding a match, marks it, and clearing it puts
  the tree back (Show all draws the rest folded); arrows, Left and Right, Enter, Escape. This sitting's live log
  (the Session page's: Everyone / Me / The agent, Changes, Follow the agent; empty, only its filters)
  sits at the top of Unreleased. A change opens beside the tree in the query history's ONE Git-style diff
  (Components/QueryHistory/QueryDiff: each side labelled "Before, 14:02" and "After, 14:03, Claude Opus 5.5 ·
  agent", a search's words marked on top and the first in view; a data file's fingerprints and sizes instead; a
  thing that is not a file its description by name before and after), full screen, Escape closes; **Restore**
  puts the file back as it was before a change (the guard's kept version, asked first, itself a change; the
  agent's on Allow). **Release a new version** works on every project (History's header, the ONE place to release:
  the Releases page has none, `releases_release` is the same action): with no GitHub
  connection it records the version in `.sab/project.json` and the history; connected, the same click also makes
  GitHub's commit, tag and Release as one action; its notes start from the summary and the person edits them.
  `.sab/history/` is left out of a GitHub release (releases.py LEFT_OUT), the team's working record on its folder.
  **The agent:** `history` (list, search with `mode` hybrid, words or meaning, release, session, change, comment,
  comment_edit and comment_delete of its own, purpose, restore on Allow); `app_session` keeps its name for the live
  log; `app_screen` says History's open groups and its match count; context.md the current release, the Unreleased
  count and the agent's open session's purpose (names only); `guide(topic="history")`. **Each line's last change**
  (the owner, 2026-12-02, of Scion's blame as derived data: "Yes add it"; domain/history_lines.py): every text
  file's line map (each line's last change id) is made from the history's own differences, never by git: once a
  change, from the map before it (or the one before its last when an edit merged since), in the look off the loop;
  a rename carries it, a delete clears it, a line older than the history is "Before the history" and an outside
  edit the "Outside Swiss Army Bench" session's. Derived data: the state folder's `models/lines/<project>.json`,
  never in the project, made again from `.sab/history/` when missing. Every Notebooks and Scripts editor of a
  project's file (a script, a .sql or .pq file, a Markdown file's source; a notebook's cells are left out: its
  file's lines are its JSON) shows it in the gutter's hover (who, the agent's model name marked, when, the change's
  line, its session's title, its comments; Components/CodeEditor.Lines), a click or its link opening the change
  in History with the tree unfolded to it (`history?change=<id>`); a document's "…" has **Show who changed each
  line** (State/LineHistory, off by default) that tints each line by its session; the rendered Markdown's blocks
  and the pinned reader say a block's last change on hover. The agent: `history` action=lines {path, from, to};
  `app_screen`'s `line_history`. Measured in docs/verified.md (2026-12-02).
- **Annotations, saved and shared (the owner, 2026-11-27: "any script to have an option to highlight a part by
  draging mouse over that section right click then make a comment, then a send to agent button"; "let's call it
  annotate instead"; then 2026-12-02: "Collaborators can annotate markdown file by highlighting and right clicking
  and when I hover over the annotation you can see the comments left", asked, "One kind, saved"; and "of course the
  agent can pin them, edit them or annotate them as well using its model name").** It replaces 2026-11-27's
  memory-only, send-then-clear annotations everywhere. Every word a person or the agent reads says annotation
  (Annotate…, the Annotations bar, "3 annotations", "Annotations on <path>" and "Annotation:"). Internal names
  kept the old word: the C# types and files (ReviewComments, ReviewPanel, domain/review_comments.py for the send's
  message), CSS classes, the route `POST /agent/inbox/review`, the inbox kind `review`, workbench_window's
  "comments", "comments.add" and "comments.remove" with their JSON keys, the screen state's `comments`. **Where:**
  every editor of a Notebooks or Scripts tab (a script, a .sql file, a structure's text, Markdown and text, a
  blade's IDE, a code app's file, a notebook's cells): select, right-click, **Annotate…** at the very top of the menu
  (Ctrl+Alt+M; nothing selected: the cursor's line); and the rendered Markdown (the Scripts page's Read view, a
  pinned document full screen): select, right-click, Annotate…, anchored on the source text the selection came
  from. **Kept** in the open project's `.sab/annotations/` (domain/annotations.py, services/annotations.py), laid
  out like `.sab/collaboration/`: one small byte-stable TOML file a note (`<UTC time>-<author>-<id>.toml`: its
  document relative to the project, a notebook's cell by its number, its anchor, its words, its author, when) and
  one an event (`_events/`: edit, resolve, reopen, delete, sent, move), so two computers never write one file and a
  Git merge never conflicts; shared in Git, never ignored, and carried by a release as `.sab/collaboration/` is.
  NEVER text of the file: Save cannot write one. **The anchor follows edits:** the selected text, 40 characters
  before and after it, and its lines; whenever the file is read the note is placed again by finding that text, each
  place scored by how much of the text around it still matches, the lines only breaking a tie; a note whose text
  went says "its text is gone" (still listed, resolvable and deletable, never dropped); while a document is open
  its editor's decoration follows the typing; a rename takes the notes along. **Shown:** the range highlighted with
  a gutter mark (in the rendered Markdown the words, else their block), hovering shows the notes on it (author,
  "Claude Opus 5.5 · agent" for the agent's, when, words, Resolve, Delete…), the tab counts the open ones, and the
  document's Annotations bar lists them in order (go to, Edit: the author's, Resolve or Reopen: anyone's, Delete…:
  the author's, asked first; Show resolved). A teammate's note arrives by itself (the folder looked at every 3 s,
  off the loop: `annotations_changed`). **Send to agent** sends the open ones as ONE inbox item (the path, each
  one's lines, selected text and words; a known secret's value masked; 50 annotations and 20,000 characters a send)
  and marks them sent: they stay until someone resolves them. A file outside the open project keeps its
  annotations on the page only, as before (Clear, cleared by a send). A tab no longer asks before it closes.
  **The agent** reads and adds through `workbench_window` "comments" {path} and "comments.add" {path, line, end?,
  cell?, comment, as}, answered by the server with no page open; its note is signed with its MODEL NAME: its own
  `as` (one line of plain text, 60 characters at most, no markup), else its MCP client's name and version from MCP's
  initialize (mcp/server.py sends it as `X-Agent-Name`), else "The agent", and marked as the agent's. It deletes
  only its own ("comments.remove"); resolve, reopen, edit and the send are the user's (403; tests/test_cli.py
  NOT_COMMANDS). Delete is the author's: a person's note its person's, an agent's that agent's or any person's.
  `app_screen` gives each tab's count of open notes, never the words.
- **The original plan:** [Plans/swissarmybench-build-plan.md](Plans/swissarmybench-build-plan.md).
  Follow its section 0 working agreements: typed Python, tests first for semantics, ask before
  adding a dependency the plan doesn't list. Milestone 9 (the agent running code) was the owner's
  call: made on 2026-11-14 by the golden rule (the agent runs code in Workbench kernels).
- **What exists:** milestones M0-M8, blades and the catalog, connections (database and file blades,
  added with a form; a Power BI workspace, its datasets read with DAX, a dataset's relationships
  imported; a Dataverse environment, its tables read through the Web API, SQL on its SQL endpoint; a
  connection made of the user's own Python, its environment variables mapped; Add API: an
  OpenAPI document or a form made into API_<name>.py and its connection, every auth type), the SQL
  cell (`%%sql <connection>`), the DAX cell (`%%dax <connection>/<dataset>`, `sab.dax`), the
  Workbench (notebooks, scripts,
  completion, one Python session and one `.venv` a project, a loose file's own environment), every table's read-only cell there (its transformations as
  one DuckDB query, the Tables group, cell numbers, `@cell` links, the uses line; the copy buttons
  left the grid's steps strip), HTML cells (a design drawn from a cell's HTML in a walled-off frame,
  `{{ name }}` filled from the kernel), widgets and the Canvas (2026-11-21: a widget is the library's `widgets/<name>.widget.py`, its top-level
  values its properties with masks; the Widgets window writes and runs one; the Canvas lays pages out from
  containers and widget instances in pixels, rule-checked and undoable; Play, Launch, Export from one builder;
  Launch with the Performance Analyzer, Builds' Compare and Restore; a table property takes `[Conn].table`;
  Full screen (the owner, 2026-11-26: F11 or the top bar's button, the Scripts page's one full screen through
  shell.js sab.fullScreen: the desktop app's window itself, else the browser's Fullscreen API; the board alone with
  a small strip in its bottom left corner, the Widgets and Properties panes as overlays; Escape always leaves it;
  kept in this browser, `canvas.full`; the agent's `canvas_full_screen`);
  Play and Launch follow live data (2026-11-22: a table changed is read again, the pages run again by themselves);
  app notebooks, `.stapp.json` canvases, live cells and controllers went),
  projects (a folder: data.ipynb and its export data.py, the canvas), named
  cells, the Data Explorer (one search over everything that holds data, in the Workbench's pane, its own
  window or the grid page's Ctrl+K), tabs that pop out into windows of their own (and move
  back) with their unsaved text and kernel, fixed kind colours (app violet, notebook blue, script green), the Workbench's modes (Notebook, Script, Data: each document's own panels; App mode went with app notebooks), the
  Analyze page (every analysis by its contract, results landing on its board), compare's diff, tie-out,
  Copy code on analysis results (the analysis as Python, on the clipboard), and the built-in starter pack
  (Power BI actions, Excel and file functions, DAX, HTML and Streamlit snippets dropped into cells; Components:
  your own HTML and JavaScript as Streamlit pieces, four of them two-way; Controllers; Text and layout,
  its footer pinned to the window's bottom). Not built: M9 (sandbox)
  and the Jupyter display hook (the plan's "parallel extras").
- **Record verification results** in [docs/verified.md](docs/verified.md); decisions and open
  notes go in [docs/ideas.md](docs/ideas.md).
- **Data is sensitive.** Use only made-up data in tests, examples and screenshots. Keep the
  posture: 127.0.0.1 only, token on every data route (or, for the pages, the `sab_<port>` cookie the
  token buys once: HttpOnly, SameSite=Strict, a per-start secret, our own Origin on unsafe methods;
  `server/security.py`), DuckDB locked (`adapters/database.py`),
  nothing written to disk except explicit exports, saved dashboards, the library folder (on the user's saves
  and the one-time move into it), the open project's folder (its `.sab/` on Save and Autosave, New
  project's scaffold, its own `.venv` (made by the app as a project is made or opened, Git-ignored: one Python per
  project, the owner 2026-11-21; uv or pip fetch its libraries from the package index then; and as a project opens,
  everything it needs, found without running anything, is installed into it in one install with a progress bar and
  added to its requirements.txt: the owner 2026-11-23, services/project_python.py ProjectInstalls), `.sab/data/` only on
  the user's tick, the project scaffold's made files as the user works
  (`adapter.py`, `connections.py`: names only, never a value; README.md's Variables block; data.py's structures;
  `.sab/scaffold.json`, their hashes; services/scaffold.py), `sandbox/` at its top (moved once from an older
  project's `.sab/sandbox/`, Git-ignored) only on the user's Add to sandbox or Make a sandbox variant (and its
  grid's edits), and the sandbox mirror beside it (`sandbox_data.py`, `sandbox_connections.py`: names only; Remove
  the sandbox deletes the three, nothing else),
  `.sab/outline.json` (the hash of the ARCHITECTURE.md the app last wrote, so one edited by hand is kept), a
  diagram's picture beside its file (`<name>.svg`, `<name>.png`) on the user's Save SVG or PNG (the agent's
  `workbench_file` export), a new file's starter where New file names it,
  an Excel workbook's Data Mashup on the Save of a Power Query file linked to it (the owner, 2026-11-28; only
  that one part of the workbook, or, on the user's Add Power Query to this workbook, that part made new with
  its properties part and the two elements that name them; the agent's into a workbook outside the open project on the user's Allow) and
  one backup copy of that workbook before the first such write (`.sab/backup/<date>/` in the open project, its
  own .gitignore ignoring all of it, else `<name>.backup.xlsx` beside the workbook),
  `.sab/stats.json` (the calls' running figures: names, times, sizes; Git-ignored, never a value; Plans/stats.plan.md,
  2026-11-22), an older project's `.sab/changes.jsonl` read once into its history and never written again,
  `.sab/history/` (the project's history, the owner 2026-12-02: one small JSON file a session, change, comment,
  comment event or release: names, times, counts, a text file's unified difference with secret-looking lines masked,
  a data file's or a large file's fingerprint and size only, never a row or a value; shared on a team folder, left
  out of a GitHub release) as things happen, the state folder's `models/` (the meaning model, fetched once) and
  `models/vectors/` (each project's records' vectors, derived from `.sab/history/`, rebuilt when missing),
  `.sab/queries/` (the query history, the owner 2026-11-29: one small file a query run, its SQL as written, names,
  times and counts, never a row or a value; the last 1,000; shared on a team folder, left out of a release and
  ignored by Git),
  `.sab/collaboration/` (the Collaboration panel, the owner 2026-11-25: the team's notes, one small file per message,
  reaction or resolve, pasted pictures beside them (5 MB at most); only what people write, names, words and
  references, never a row or a value; shared in Git, never ignored) on the user's post, reply, edit, delete, react,
  resolve, pin and channel, and the agent's collaboration_post (its only write there),
  `.sab/annotations/` (annotations, the owner 2026-12-02: one small file per note and per event: a document's path,
  the text selected, the words, a name, times; never a row or a value; shared in Git, never ignored) on anyone's
  Annotate…, edit, resolve, delete and Send to agent, and the agent's own notes and their delete; `.sab/project.json`'s
  `pins` at once on a pin, an unpin, a move or a rename,
  `.sab/guard/` (each guarded file's path, sha256, size and time, a file each; never contents), `.sab/versions/`
  (the last versions of each file the app wrote or first saw: 10 a file, 50 MB a project; a rebase's pinned in
  `.sab/pinned.json` until the next release) and `.sab/presence/` (who has the project open: a name, a computer,
  a page and a file's path), all Git-ignored (`.sab/.gitignore`, which
  ignores itself), a team folder's `swissarmybench-team.toml` on the user's Start (and this computer's path
  added to it on Join), and the state folder's `team-folders/` (a joined team folder's library as last read),
  `.sab/api-shapes/` as its local sandbox API's endpoints are called (each one's learned shape: paths and
  types, never a value; Try it's Keep as its example and its `.sab/api_examples.json` went, the owner,
  2026-11-22: "No need to ever keep values"), `.sab/api-discover.json` on the user's Allow for its discovery
  (a library API's Allow beside it: `apis/<name>/discover.json`; each until taken back), `data.ipynb` and a
  script the user picks on Build's Notebook cell and Script function:
  the project's sandbox, a DuckDB file of the tables a local sandbox API reads and writes, Git-ignored: a local
  sandbox API never touches live data, its process gets only the sandbox, through the adapter's door, and no
  connection's code, variable or secret), the audit log and, in beta mode,
  the beta log (`~/.swissarmybench/logs`: redacted errors, slow requests, processes, page errors and
  the user's notes; no data, SQL, code, secrets or paths; the owner's call for the beta, 2026-11-15). **Since
  2026-12-01 it catches every crash and reload** (the owner: "several crashes and reloads that were not captured" /
  "The log need more comprehensive logging and even from the MCP server"): the run before that ended badly
  (`logs/running/<process>-<pid>.json` while a process runs, removed at its clean stop; Python's own fatal error
  by faulthandler into `<process>-<pid>.fault`, its frames read at the next start: `crash`), the event loop held
  past 250 ms with what ran and the requests waiting (`lag`, server/loop_watch.py), every request in a five-minute
  line (`requests`), each window's socket, focus and pop-outs, an Allow the agent waited on, a notice of a failure,
  a background job's error (`where: task`), a kernel's interrupt; the page's own events (pageLog.js, POST
  /beta/page-events: errors, .NET's, the error bar, a reload asked or not, navigation, a click's first change and
  settling, the socket's drops, its start), queued in the browser's storage and sent after a reload too. The MCP
  server (`logs/mcp-*`: each tool call's name, ms, outcome and argument NAMES; the app not reached and back) and
  the desktop app (`logs/desktop-*`: a window's load, its page process ended, its memory, its errors) write their
  own files, the same switch, redaction and caps (7 days, 20 MB for every file together), all in the export.
  **GitHub (the Git feature) is Releases only (a team held in GitHub went, the owner 2026-11-29: "Remove it"):
  `sync.json` in the state folder keeps a connected project's link, never a file's content or the token.
  Releases (2026-11-28) send a project's files on the user's Release
  only, and look for new releases by themselves (one conditional read, signed in, switch on); a version opened as a
  copy is written into the state folder's `releases/` (never guarded, no presence written there), and a rebase
  writes the open project (each file's last bytes in the guard's `.sab/versions/`) and, only for what the guard
  does not keep, its `.sab/backup/<date>/`.** **Sharing a running app (the owner, 2026-11-21: "I just wanted a place
  for a user to host a POC so others can connect to it like an app"; Plans none, docs/ideas.md "Share a running app")
  sends that app's own traffic through Microsoft Dev Tunnels on the user's Share… only** (the agent's `sharing_start`
  on Allow): organization only ("People open the link after signing in with their Microsoft work account... There are
  no public links at all": the tunnel's access is the signed-in user's Entra tenant, never anonymous, the access read
  back before hosting; a policy that blocks it is said with what to ask IT, never worked round), until you stop it
  ("A link always ends with its app": Stop sharing, the app's stop, Swiss Army Bench closing), and only the app's own
  127.0.0.1 port (a Streamlit launch's shared run), never this server's port, token, routes or pages. Microsoft's
  devtunnel command line is downloaded on the first share only, into the state folder's `devtunnel/`, from Microsoft's
  download store, checked against the Content-MD5 it publishes and, on Windows and macOS, its Microsoft signature;
  sign-in (`devtunnel user login --entra`, its token in the system's key chain by devtunnel) is the user's own. The
  Session log says which app was shared and stopped, never the link or a token.
  **The Environment's Libraries tab (the owner, 2026-11-22: "checked when the tab opens, never in the background")
  asks the package index (PyPI's JSON, a GET a library carrying only its name) for newer versions when the tab opens
  or the user asks, and installs with uv or pip on the user's Install or Update (the agent's on Allow); it writes
  the open project's requirements.txt (Pin, Unpin, Install, Remove), only when its bytes change.**
  **Otherwise one request leaves the computer, by the owner's call (2026-11-16):** the update check, PyPI's JSON for
  `swissarmybench` (then GitHub's latest release), 15 s after start and every 30 minutes, carrying nothing but
  itself; its on/off is a hidden setting (`update.json`, the agent's `app_update_check on`), and Settings shows only
  **Click here to update**, only while an update is available (the owner, 2026-11-19). **And the history's meaning
  model, once (the owner, 2026-12-02: "Small local model"):** on the first search that wants it, three GETs of
  Hugging Face's public files of minishlab/potion-base-8M at its pinned revision (config.json, model.safetensors,
  tokenizer.json, about 31 MB) into the state folder's `models/`, carrying nothing of the user's; never again
  (SWISSARMYBENCH_MEANING_MODEL=off: never; with no network the search is by words, said in one line). The desktop app's and updates' small state
  files: `desktop.json` (the app's process id and its 127.0.0.1 channel's port and key, owner-only), `desktop/`
  (its Qt WebEngine profile: cookies, local storage, cache; `windows.json`, each kind of window's place),
  `update_failed.json` (read once, then gone); `follow.json` (Follow the agent on or off); `rail.json` (the rail's names on or off); `library.json` (the library folder's path, when Settings moved it); `dialogs.json` (the file picker's recent folders per kind of pick: paths only); `profile.json` (the Collaboration panel's name set in Settings: a name only); `collaboration_read.json` (each project's threads read up to when, this computer's unread marks); `whats_new.json` (What's New's version last seen here: the version only).
  **Variables (the owner, 2026-11-16/17):** the library's, never in a project: `variables.toml` (names, sources,
  plain values that may be shared), `local/variables.toml` (values marked this computer only), a secret's
  value in the keyring only; the values are set in the server's environment while it runs. **`${NAME}` anywhere
  a value is typed (design principle 12.7, the owner 2026-11-18; domain/variable_refs.py):** resolved at use on
  each computer, never stored resolved; a connection field is written into its code as `os.environ["NAME"]`, SQL
  binds it as a parameter, `$${NAME}` is the text; each connection's own saved password became a keyring
  variable once at start (`backup/before-variables-<date>/`), and `variable_refs.json` marks the one-time list
  of saved text that now names a variable. Every form's box is one box (the Blazor VariableBox: `${` lists the
  variables, `{x}`, the line under it; no source, vault or entry pickers beside a field).
  **Launch Claude (the owner, 2026-11-16):** on the user's click only (403 for the agent), the state
  folder's `claude/<project>/` is written (CLAUDE.md, .mcp.json, .claude/settings.json: metadata only, no
  row, value or secret); once a launch made it, its **context.md** (the app's live picture: connections,
  tables, the ERD, variables by name and source, documents, windows, the tool guide; metadata only, names
  as data) is rewritten while the app runs, atomically and only when its text changes (2026-11-17); `claude.json` keeps the chosen installs and the bypass switch, and a Claude
  Desktop install's claude_desktop_config.json gets the `swissarmybench` server (asked once, a dated
  backup first, nothing else changed, no token).
  **A project is a folder (the owner, 2026-11-17: "consider entire folders projects and take out the
  .sab" / "share entire projects in git repos nativly"; it reverses 2026-11-16's one .sab file):** its
  documents are ordinary files at its top, written by their own Save (API.py among them: the project's local
  sandbox API, its settings in its header, made by New project, the user's own file); the app's state is the project
  folder's `.sab/` (project.json: sorted, no timestamp; visualizations.json and visualizations/ (saved
  dashboards); model.json), written on Save, on New project (scaffolded where the user named, .gitignore
  and README.md only when absent), by Autosave (on by default) and by the Autosave switch, each file only
  when its bytes change. Rows only on the user's "Keep its rows" tick, into `.sab/data/` (Git-ignored);
  the agent's save or Copy project to with rows waits for the user's Allow. Copy project to copies the
  folder (`.sab/data/` and `sandbox/` on a tick). **Launch's builds (the owner, 2026-11-19: "think Visual Studio"; "we just have
  apps in folders"):** each launch of a Streamlit app writes `builds/<app>/<n>/` at the project's top (code,
  canvas.json, build.json; never rows or a secret; shared in Git), and a saved analyzer session goes beside it
  (perf-<time>.json: names, times, sizes, counts only). `recent_projects.json` holds the projects' folder paths and times only;
  `projects.json` the Project Explorer's projects folder, sort, custom order and hidden ones. The old
  single .sab file is not read any more (its conversion removed, the owner, 2026-11-17: `swissarmybench open
  x.sab` says so in one line); the installers take an earlier .sab registration away.
  **The library (the owner, 2026-11-17; Plans/library.plan.md):** connections, APIs, vaults, blades, relationship
  sets, variables and connection colours live outside every project, in one folder of text files made to be a Git
  repository: `~/.swissarmybench/library` (Settings' Library folder points it at another, a clone of a team's;
  `library.json` keeps the path): `connections/`, `vaults/`, `blades/<name>.blade.py`, `apis/<name>/`,
  `extensions/<id>/` (folder extensions: found at start, trusted like the blades, no signing; Plans/folder-extensions.plan.md),
  `relationship-sets/`, `variables.toml`, `colours.toml`, `catalog/` (the shared catalog, below), `local/` (this
  computer only, git-ignored: `local/variables.toml`, and `local/vault-names/<vault>.json`, a key vault's secret
  names and their variables as last read here, never a value, so a vault that loads every secret gives its
  variables from the first second after a start; one name, one variable: a vault's name already taken is given
  as `<VAULT>_<NAME>`; the owner, 2026-11-20), README.md and .gitignore made on first use. One file per item, the same text for the same thing: a save that changes
  nothing changes no byte. Never a secret, token, password or row in it (nor in a project): a connection names
  where its password comes from (keyring, environment, vault), resolved on each computer by its name; a
  clone asks for each missing one. This computer's older stores (blades/*.json, variables.json, colours.toml,
  tangs/) moved in once at start (the old files in `backup/before-library-<date>/`, said once on the page;
  the library's tangs/, a relationship set's old name, became relationship-sets/ once, 2026-11-17);
  an older project's own `.sab/blades` are copied in as it opens (the same skipped, a different one kept as
  `<name> from <project>`, said) and its next save leaves them out. The app never runs git: **GitHub is
  built in instead, as the Git extension (the owner, 2026-11-18: "connect a local GitHub repo and push and pull and fork
  projects so you could work a shared project and clone it into a local project"; chose "Built-in, signed in to
  GitHub"; then "literally steal VS Code's panel for git with the graph and commit and show it with a diff navigator on
  a new rail icon that shows up when you install the git extension" / "literally clone to exactly no deviation")**:
  `src/swissarmybench_git` (built in since 2026-11-27, on every install; nothing of it asks GitHub until the user signs in).
  **Git is release a version, not progress tracking (the owner, 2026-11-28: "I think we should approach git as a
  version release control. Where you point the app at git and the git page becomes a way to bump versions only not
  track progress"; chosen: "Releases only", "Snapshot, tag, notes", "Open as a copy"; then "Essentially we can treat
  the file share as a checked out branch. And we need to know when rebase is needed", and "Web should auto pull to
  detect changes and releases", read as "We").** The rail's Git area is **Releases** (its id `scm`, its routes
  `/git/releases/*`, the page `Pages/Scm/ReleasesPage`): a project is pointed at one of the user's repositories (or
  a new private one) on the user's Connect (the agent's on Allow; no file moves; the link in `sync.json`). The page
  lists the released versions newest first (version, date, who, notes, the files added, changed and removed since
  the one before with line counts, a file's difference in Monaco's diff editor), the changes since the base ("4
  files changed since 1.2.0"), and NO release button of its own (the owner, 2026-12-02: "History's only"): History's
  **Release a new version** is the one place, and the Releases page says so in words with a link there (Release
  from History); `releases_release` runs the same one action. It offers patch, minor or major with each next
  number (the first 1.0.0, or 0.1.0), a line of notes (required); one click writes `version` and `base` into
  `.sab/project.json`, then commits the whole project as ONE commit "Release 1.3.0: <notes>" through the Git Data
  API (a whole tree, no base), tags it `v1.3.0`, makes a GitHub Release with the notes and moves the branch
  fast-forward only (the agent's on Allow). **A release with no GitHub (the owner, 2026-12-02: "Yes, local releases
  too"):** History's Release a new version on a project not connected records the version in `.sab/project.json`
  and the project's history only (`releases_release` answers `local`); connected, the history's record is part of
  the same one action. What never goes: `.sab/history/`, .gitignore's files, `local/`, `.sab/data/`,
  `.sab/guard/` (and an older `.sab/guard.json`), `.sab/pinned.json`, `.sab/.gitignore`, `.sab/versions/`,
  `.sab/presence/`, `.sab/backup/`, `sandbox/`, `.venv/`, `<name>.theirs`, files over 50 MB; a
  file that looks like it holds a secret stops it, named. **The model:** the project folder (on the team file share)
  is a checked-out branch and GitHub's releases the main line; the project's **base** is the release it was last
  released from or rebased onto (`.sab/project.json` `base`; each file's blob SHA at the base in `sync.json`), so the
  unreleased changes are found locally, with no network. A release newer than the base makes the project **behind**:
  "Behind 1.4.0: rebase needed (your 3 unreleased changes stay on top)" on the page's top line, the notice, the
  footer's dot and the agent's status, with what the newer release changed and which of those you changed too;
  releasing then is refused ("Rebase onto 1.4.0 first"). **Rebase onto 1.4.0** ("Bring in the newer release's
  changes; yours stay on top."): a dry run lists each file (taken, kept, merged, deleted, conflict) and writes
  nothing; every file the rebase touches keeps its bytes before in the project guard's `.sab/versions/` (each
  write and removal through the atomic writer, the guard's looks held meanwhile, so none is said as changed outside
  the app), and only what the guard does not keep (`.sab/`, `builds/`, a data file, a file over 5 MB) is copied
  into `.sab/backup/<date>/`; the result's line says where; both are pinned in `.sab/pinned.json` (never pruned)
  until the project's next release succeeds (the owner, 2026-11-29: "Pin until next release"). It takes what only they changed, keeps what only you changed, merges both by lines
  (domain/sync.py's diff3), and a true conflict keeps yours with theirs beside it as `<name>.theirs` (Show the
  difference, Take theirs, Keep mine); someone else with the project open (fresh `.sab/presence/` files, through the base's
  presence: this app's own file never counts) is asked about first; the base becomes 1.4.0. In the open project the agent's rebase needs no Allow. **The look by itself
  (it replaces "never a background poll" for releases only):** while a connected project is open and the user is
  signed in, as it opens, as a window comes to the front and every 10 minutes, never more than once a minute, one
  conditional GET of the Releases (ETag / If-None-Match: an unchanged answer is a 304); a new release is said once
  ("Sam released 1.3.0: <notes>", See what changed, Open as a copy: the `action_notice` notice) with
  `releases_changed` to the pages. It never writes the project: the recorded version stays until the user acts.
  Its switch, **Check for new releases** (on by default), is `sync.json`'s `check_releases` (the agent's on Allow,
  `releases_status check`), on the Releases page (the owner, 2026-11-29: "On the Releases page"). **Open as a copy**: a version's files into the state folder's
  `releases/<project>/<version>/<project>/`, opened read-only (its `.sab/project.json` `read_only` sentence, which
  the base's project opening honours; Save and Autosave refused, and every other write into its folder too:
  "This is a copy of 1.2.0; Copy into a new project to change it."), the page saying plainly it is a copy; **Copy into
  a new project** writes a new project folder in the projects folder (`copied_from`); the working project is never
  written over. The agent: `releases_status`, `releases_connect`, `releases_release`, `releases_rebase` (and a
  conflict's resolve), `releases_diff`, `releases_open`, `releases_copy`. Stage, discard, commit, sync, the graph,
  branches, checkout and the folders' clone, connect and disconnect left with the Source Control page (VS Code's code
  with it: THIRD_PARTY_NOTICES.md lost that entry); their commands answer in one sentence with the Releases way, one
  release. **A team held in GitHub went (the owner, 2026-11-29: "Remove it"):** the GitHub sign-in,
  `github_status` and `github_repositories` stay for Releases; `github_pull`, `github_push`, `/git/pull`, `/git/push`,
  TeamPort and GitHubSync's folder clone, pull and push went, and the old commands answer in one sentence with the
  team folder's or Releases' way for one release. "Fork" means a local copy of a shared project (Make a local copy), not a GitHub fork.
  **A team (the owner, 2026-11-19: "you have made linking a meta store and shared project folder way too
  difficult; the settings menu makes no sense"; it replaces 2026-11-17/18's Meta store folder):** a team is ONE
  **team folder** on a file share (the owner, 2026-11-28: "I like the repo for project work, but I need something
  else for real time collaborations"; a team held in a GitHub repository went, 2026-11-29: "Remove it"): the team's
  library at its top and the team's shared projects in its `projects/`, `swissarmybench-team.toml` beside them,
  joined in place (no local copy, no Pull or Push; team.json's `kind: folder` and `known`, the folders joined
  before), its library's last read copy in the state folder's `team-folders/`. Git is for Releases (the bullet
  above), not the day-to-day. Settings has one **Team** box (first after Theme; no rail page, no Projects-page
  entry): no team: Join a team folder…, Start a team folder… and Find team folders; joined: "Team folder: <name>
  (<path>)" and "…" (Set up this computer, Show its folder, Leave the team); the local projects folder's row;
  Advanced (folded): the two folders as their own paths. Leave asks whether to keep a copy of the team's items and
  puts both folders back as they were (`team_status`, `team_join`, `team_start`, `team_leave`, `team_find`; the
  agent's on Allow). **An older GitHub team** (team.json without `kind: folder`) is put away at the next start:
  the library and the shared projects folder back as Leave would, nothing deleted, said once ("Teams now live in
  a team folder on a file share; your GitHub team's copy is left at <path>"). The screen says **Team library**
  (never meta store, working copy, clone or Git in its main words); the code keeps `library`, `shared_folder`.
  Its `catalog/<connection>.json` is the **shared catalog** (names,
  types, keys, relationships, `used_by` project folder names, present or gone; never a value, count or secret),
  written on the events (a connection saved, its tables listed, relationships changed, a project opened or saved),
  pruned (a deleted connection's file, a table gone 30 days), byte-stable, and read again when its files change
  (looked at every few seconds, said once); a file with merge markers is reported and left alone.
  **Set up this computer** (the Team box) is a new computer's checklist: vault sign-ins, values to type once,
  each connection's status, Move to a vault. **Local and shared projects (2026-11-18):** projects.json's
  `local_folder` (the older `folder` key read as it) and `shared_folder` (none by default; a team folder's `projects/`); each card Local or Shared; Share and Make a local copy (`copied_from` in its project.json),
  never .sab/data/ nor .git.

## Layout

The Python is arranged after "Architecture Patterns with Python" (Cosmic Python); [REFACTOR.md](REFACTOR.md)
has the rules and why. Three layers, imports pointing inwards, nothing deeper than
`src/swissarmybench/<folder>/<file>.py`, one file per feature in each layer.
`tests/test_architecture.py` checks all of it.

```
src/swissarmybench/
  settings.py            every limit (plan 6a) in one frozen dataclass
  WHATSNEW.md            What's New (the owner, 2026-11-25), shipped in the wheel: `## <version> · YYYY-MM-DD HH:MM UTC`,
                         newest first, `### New features` then `### Bug fixes`, short bullets (60 characters at most;
                         "Short descriptions as possible"); the running version has its heading (tests/test_whats_new.py)
  stats.py               public: the analyses on your own table (what notebook code and sab.analyze call)
  (src/duckpq.py)        beside the package, not in it: duckpq, the Power Query (M) compiler (the owner,
                         2026-11-27), one file of its own that imports nothing of swissarmybench: parse (M's
                         expression language and section documents, each node its line and column), compile
                         (each query ONE DuckDB statement; dependencies, order, cycles, each query's sources; no
                         I/O: Context's keys and `missing`), check, run, run_query, to_sql (the same loop over
                         a DuckDB connection, sources by the caller's resolver), functions(); M's meaning where
                         SQL differs; a `try` catches only M's own errors (EvaluationError), never
                         a refusal. Version 1.1.1; it only grows; the wheel carries it as `duckpq`
  sab_excel.py           public: THE workbook builder (Plans/excel.plan.md, the owner 2026-11-21), one file the
                         app, a kernel, a Streamlit app and an export share; standard library, openpyxl and
                         duckdb only: build(grids, design, template, out): no design a plain workbook
                         streamed a batch at a time (the grid's Excel export; notes: its Provenance; its data
                         rows' XML written here by the one rule, openpyxl the rest: 1.1.0), a design
                         the Accounting design (title, text, table: formats, widths, total row, conditional
                         colours, filter, a form's checks; pivot by DuckDB GROUPING SETS; Excel's own charts;
                         freeze panes, print setup; no sheets named: each grid one styled table), a template
                         filled (its tables grow) or, with group_by, one workbook per group numbered with a
                         register; cell_value: text never a formula, long numbers and early dates exact;
                         it never reads a connection or a sheet's rows (the adapter's); laid out in parts
                         (`# ===== name:`) so workbook.py carries only what its design uses
  bootstrap.py           the composition root: builds the adapters, hands them to the services; bootstrap() runs
                         its parts by area in order (_adapters, _connection_runs, _workspace_and_beta, _data, ...,
                         _exports, _doors), each reading what it needs from Built (the one typed record of what is
                         made so far; a closure reads a later one when it runs; persist and state_file(name): no
                         state file when off), then _check_wired (every part built, every LATE_BOUND attribute
                         set: a wrong order fails at start), then Services, a typed view of Built by field name;
                         _seams: what the base offers an extension (services/hooks.py Seams). Wiring only: each
                         use case is its service's (review B2, 2026-11-22). A ceiling that only shrinks
  extensions.py          the built-in features (BUILT_IN: {id: its module}, in the order their project types and
                         rail areas are offered; always on: extension_on(id), built_in(), enabled()), their
                         modules, every project type's mode as data (the base's BASE_MODE, each feature's MODE);
                         the library's folder extensions (folders(): library/extensions/<id>/ loaded as the
                         package sab_ext_<id>, or kept with its error, its missing REQUIRES, a built-in feature of
                         its id winning; use_library: the server's library; SWISSARMYBENCH_EXTENSION_FOLDERS for
                         tests), a folder's MODE and New project files from its contract.json; contract(module):
                         its contract.json; manifest(module): every module attribute a feature may declare, read
                         once into one typed Manifest, an unknown upper-case name reported (its commands'
                         OLD_NAMES and OLD_ARGS read with its commands)

  domain/                the model and its rules. Standard library and sqlglot only; no I/O, no clock
    datasets.py          Column, DatasetInfo, names, the dataset errors
    steps.py             steps -> SQL, each step in plain words, view settings
    grids.py             Grid, the registry, request generations, selections, windows, view keys
    sql_guard.py         what a SQL box, "+" tab or agent query may say
    codegen.py           generated code: the steps as one DuckDB query, and how it is pasted and run
    charts.py            chart spec validation, the aggregate query's text, Vega-Lite, Altair
    export.py            export options, provenance
    relationships.py     keys, the Key Finder's scoring, compare, relationship models, the ERD; relationship
                         sets (the .relationships.json file: a saved, shared set; the old .tang read); the
                         joins in use managed (delete, kind, Run, a deleted connection's taken out) and the
                         relationship finder's rules (judge, suggest, implied joins, paths between tables)
    connection_kinds.py  ONE record per connection kind (review fix D, 2026-11-22): a frozen Kind for every tables
                         kind, dialect and connection starter (its label and group; how it lists and reads, how
                         the service reads it, how SQL names its tables, versions; its dialect, other names,
                         sqlglot name, filters sent, the adapter's, its count, the mock's marks; what it writes
                         or why not; what only this computer has; its Entra scope, area, place and refusals; its
                         variables' prefix; what the pages say; whether its source changed since a query ran: `changed` file,
                         delta or sql with `changed_sql`, else `unchanged` and why). It imports no module of the app. Every other
                         per-kind table is its view under the old name (TABLE_KINDS, PATH_KINDS, VERSIONED,
                         DIALECTS, WRITABLE, READ_ONLY, portability.KINDS, CHECKED_KINDS, AREAS, lakes.KINDS,
                         LABELS, ENV_PREFIX, PARAMSTYLE...); problems() refuses a part half filled; a new
                         kind is one entry, its code module and its starter (tests/test_kind_records.py)
    catalog_loading.py   catalogs a piece at a time (the owner, 2026-12-01): a failure's kind (sign-in, missing value,
                         driver, timeout), the schemas a reference names, how fresh in words, the shared catalog's
                         tables as listing rows
    catalogs.py          catalog rules: dialects (DAX among them: 'Table'[Column], EVALUATE TOPN, COUNTROWS),
                         names, which source column is read as what; THE one table of a dialect's name in
                         sqlglot and its other names (sqlglot_name, dialect_word: connection_tables, query_text,
                         sandbox_dialects, api_pattern_code and intellisense ask it; tests/test_dialect_names.py);
                         the dialects, their names and sqlglot names are the kind records' views; naming: how a
                         dialect quotes a name and whether a table is named alone (on every catalog's listing:
                         the pages quote by it)
    dataverse.py         a Dataverse environment: the connection's code as text (standard library: the Web
                         API's OData reads, paging, choice labels, the metadata as the catalog, FetchXML; SQL
                         on the read-only SQL endpoint, TDS port 5558, python-tds with the Entra token), its three
                         sign-ins (an app registration whose secret is a vault's, managed identity, as you),
                         its Read a table, the SQL endpoint being off said plainly with the sab.read instead
    lakes.py             Lakes and SharePoint as connections (onelake, datalake, delta, sharepoint, sharepoint_docs):
                         each kind's code assembled, its sign-ins, READ (the connection's own read: columns and
                         filters sent), path names and @version/@time, the env variable names suggested
    lake_code.py         the lake kinds' shared code as text: stores (a folder, ADLS Gen2/OneLake by the DFS API
                         with a token, a SAS or a key-signed SAS; S3 by httpfs), a Delta log read here, the one
                         reader (delta_scan, else deltalake, else the log and read_parquet over HTTPS), the writes
    entra.py             Microsoft Entra sign-in as text for the five: as you, managed identity, an app
                         registration (a vault's secret), ROPC (MSAL or stdlib; AADSTS codes in plain words), and
                         MultiFactorSignIn (a username with MFA: a browser, else a device code; the encrypted token
                         cache and the account remembered; Dataverse and SQL Server use it too)
    sharepoint.py        SharePoint through Graph as text: lists (typed columns, lookups, people, $filter,
                         $batch writes retried on 429) and documents (each library's file index, CSV/Parquet/
                         JSON-lines files and workbook sheets and named tables as tables, kept by eTag)
    powerbi.py           a Power BI workspace: a dataset's name with its connection (Finance/Sales model),
                         a table's name as a grid (the dataset's too when two share it), a dataset's own
                         relationships as the app's model (the INFO functions' rows, named or numbered)
    blade_templates.py   Template: a starter connection's or blade's code and listing query (re-exported by blades.py)
    blade_tables.py      the blade IDE's file rules (with_code: the code after the header, the file's line ends;
                         follow_variable; stamp; SECRET_STUB for the lint); a table blade's own table name (names_table; the live check's answers: available, a table,
                         a connection, another blade's table, not a valid name), a connection's listing query from
                         its starter (listing_for), whether the adapter lists its tables (listed_by_adapter: its
                         listing not the user's own, a dialect in ADAPTER_LISTED), New blade's choices, a file's header rewritten (with_header:
                         the code's bytes untouched); what a save may change, one sentence each (may_change: a
                         starter read-only, a secret blade no code; may_take: a name taken; secrets_after_rename:
                         a secret still named follows, one another blade still reads under the old name stays)
    blade_header.py      the blade tab's Properties: every header field (FIELDS) for the kinds it applies to, a
                         save's changes, the kind's required part before a save (its line), New blade's scaffold
                         per kind (table, code, analysis, connection, snippet, secret: made-up rows, Run at once)
    debugger.py          the Scripts page's debugger's rules: breakpoints (plain, condition, log), steps, a stop's
                         frames (the script's own lines, a library's), variables, the Session
    blades.py            a blade as text and as a record: what its code makes, asks for and imports
                         (read with ast), its pip packages, the portable .blade.py file (a
                         `# /// swissarmybench-blade` TOML header, zips), its settings (found with ast,
                         placeholders, suggestions, written back: blade_settings.py's, re-exported), Blade,
                         parse_blade, Template
    blade_settings.py    a blade's settings (moved out of blades.py, 2026-11-22): detect_settings (found with
                         ast, never run), apply_settings (a value written into only its own characters),
                         env_settings, is_placeholder; parse_code and BladeCodeError
    project_paths.py     THE one rule for "is this path inside that folder?" (relative_in, inside): either
                         separator, letters without case, never the folder itself nor a path that climbs out;
                         a caller's port (real) resolves links, asked only when the text says no
    sql_server.py        SQL Server and Azure SQL made robust: the connection's code as text (a SqlServer object on
                         mssql-python, no ODBC driver: eight sign-ins, the Entra token beside the string and
                         refreshed, errors in plain words by number or words, passing errors tried again, a paused
                         serverless database waited for, mssql-python's Arrow batches typed, SQLCancel on an
                         interrupt, for_writes); the form's options, choices and variables; the catalog from the
                         system views; foreign keys into the ERD; the card; an older pyodbc code told apart and
                         made again with its settings (is_old, upgraded: Update to the new driver)
    portability.py       what runs only on this computer (an ODBC driver, Windows sign-in, Entra as you, a
                         certificate or file on this disk, an AWS profile, the keyring): each with why and what
                         runs on a Function App or a hosted Streamlit app instead; by kind, code and password
                         source; the form's ways, a starter's tags, an export's warning
    certificate_files.py a certificate or keystore file setting (verify, sslrootcert, sslcert, sslkey, keystore)
                         as a path or `os.environ.get("NAME", r"<this computer's path>")`: read back, written,
                         `import os` added; blades.env_settings lists the mappings (export, Run settings);
                         a key vault's certificate (2026-11-20): a box of one `${NAME}` written as
                         `certificate_file(os.environ["NAME"])` (CERTIFICATE_FILE in the code while used: a path
                         as itself, PEM text or base64 of it as a 0600 file removed at exit); VARIABLE_ONLY (the
                         vault keystore's password: a variable or none, never typed)
    keystores.py         Trino's client certificate: the keystore read inside the connection's own code
                         (PKCS#12 by cryptography, JKS/JCEKS by pyjks, PEM, by its first bytes; a file, or a
                         key vault's value: base64 PKCS#12/JKS or PEM text), its key and chain as 0600 PEM files
                         removed at exit; the three sign-ins' code (password, from a key vault, a file here)
    snippets.py          snippets (a blade kind): text for a cell with <<name>> placeholders, what each asks
                         for (read from its name), a value written safely for where it stands (DAX, Python, HTML)
    packages.py          the pip packages a blade's imports need (re-exported by blades.py); a missing package
                         said one way everywhere: {"missing": {feature, packages, python ("app" or a path),
                         command}}, the feature in plain words, MissingPackagesError (422 with it); the
                         imports a script lacks (missing_imports)
    stats.py             the shared statistics: chi-square, t, F and normal distributions, effect sizes
    analysis.py          the analyses' math and query text: the fit test (Benford, Nigrini), outliers
                         (amount fences, frequency on two scales), odds (ratios, Woolf's range), buckets,
                         find predictors' rules, identifiers, a wide table, and the notebook code (one
                         swissarmybench.stats call)
    analysis_contracts.py each analysis's data contract (FORMAT 1; the owner, 2026-11-19): the question, the
                         technical name, the group, the table's shape, the slots (words, kinds, how many,
                         checks, name hints), the options, the output, its own fixes, a deterministic made-up
                         sample; an analysis blade's read from its code (its CONTRACT, or `columns`), never run
    analysis_facts.py    a table's column facts (one DuckDB pass: types, counts, ranges, text that reads as
                         numbers or dates) and the one checker: check_column (fits a slot or not, and why)
    analysis_fixes.py    Make it fit: each fix as grid steps with one sentence and its count (text to number,
                         text to date in one style, a month column, the ten most common and Other, drop
                         blanks, keep positive, yes/no, totals per month or key)
    analyze.py           the Analyze page's rules on those: a form planned (the picks and why, what is
                         missing in one sentence, the options), the sentence of what will run, each analysis's
                         request, what a column fits, the ranking (fits now, after its fixes, or not), the
                         table's notes (the Data shape check)
    analysis_cards.py    a result as the board's cards (a report-style note and its Plotly chart), its rows
                         for Open as grid, its hand-offs to the next tool
    regression.py        linear and logistic regression: the terms as SQL, the sums, Cholesky, ranges,
                         what-if predictions, the model as SQL (predicted and miss columns)
    timeseries.py        periods, the seasonal index, anomalies against neighbours, steps in the level,
                         memory, growth; the forecast (trend, steps, season, predictors, held-back check)
    tieout.py            the tie-out report: shared columns, the two GROUP BYs joined, ties or off
    proofs.py            Show the math: each analysis result as a step-by-step proof (markdown)
    themes.py            the Analyze board's 20 themes and imported ones, every colour made readable (WCAG)
    diff.py              compare's diff mode: which cells differ (tolerance, trim, case), as SQL and Python
    python_connections.py a connection from the user's own Python (three boxes: Connect, List the tables,
                         Read a table): the environment variables its code reads (found with ast), where
                         each comes from (environment, keyring, a vault's entry, a plain value), the
                         catalog's shape, what Read returned ((rows, total), the limit)
    apis.py              Add API: an OpenAPI document (2.0, 3.x) or a form read into operations and tables, the
                         auth types (their settings and variables), the Azure, AWS and Google presets, the
                         connection's three boxes, what a re-import changes
    api_clients.py       Add API's made file, API_<name>.py: one stdlib class (a method per operation, retries,
                         paging, DataFrames, each auth type's signing), its mark, its methods read back, and
                         the file pasted inline (the exporter)
    api_explorer.py      the APIs page: an OpenAPI document read for people (each operation's inputs, body and
                         outputs as schema trees with made-up examples, the named schemas and where each is
                         used), search across APIs, Refresh's diff, Try it's request and answer (sign-in headers
                         hidden), a form-made API written as an OpenAPI document
    web_calls.py         web call blades (an API's one endpoint, through its API blade): their [web_call] header,
                         Return as table (the one gate to DuckDB SQL), the common shapes found (records,
                         envelopes, header and rows; the header's types as DuckDB's), DuckDB's conversion,
                         the code, and the tables contract (table_calls: exactly the switched-on calls)
    structures.py        Structures: JSON, YAML (the adapter's), XML (no DOCTYPE or entity) and TOML (written
                         here); paths ($.orders[3], [*]); steps replayed on the original (pick, filter, rename,
                         remove, set, add, sort, flatten); records for a grid; shapes; a structure's lineage; a
                         tab's tree edits on the file itself (edit: set, rename, remove, add, duplicate, move), the
                         search in the document's order, a node as Python (code_of: data["orders"][3]["lines"])
    shared_catalog.py    the shared catalog (the library's catalog/<connection>.json): tables, columns, keys, relationships,
                         used_by, present/gone; the file's text (sorted, one table per block, byte-stable), read back
                         (merge markers and broken JSON said), a listing applied (gone since a date, pruned after N
                         days), the model's keys and relationships added, a deletion taken out, a project's usage
    vault_names.py       a key vault's secret names remembered (local/vault-names/<vault>.json: the names, each one's
                         variable as given out, the time read; sorted, byte-stable, never a value); one name, one
                         variable (assign: your variables and a vault's own entries keep theirs, a vault that
                         loads every secret gives a taken one as <VAULT>_<NAME>, then _2; a name given before
                         kept while free, so none jumps between starts); the refusal's one sentence
    library_setup.py     Set up this computer: each vault (readable, its sign-in, the variables it gives), the
                         values to type once, each connection's status (works, needs, only works here), shared
                         projects not set up here, the count's words, the notice
    sharing.py           Share a running app with your organization (Microsoft Dev Tunnels, 2026-11-21): devtunnel's
                         download (Microsoft's store, Content-MD5, Windows' and macOS' signatures), each command line
                         (values checked; never anonymous; never the server's port), its output read (--json, host's
                         address, the device code), a policy's words (what to ask IT), the states and the words
    team.py              a team's library (a team folder's: the library at its top, projects/): what an item is,
                         what a new team takes from this computer, Leave's choices (a team held in GitHub went,
                         2026-11-29: its layout, local copy, steps and sync words with it)
    team_folder.py       a team folder on a share (2026-11-28): swissarmybench-team.toml (byte-stable, read back,
                         used_at), its layout, an older team library told by its names, the last read copy's place
                         and what it keeps, the words (joined, unreachable, Start's question, Leave); REPOSITORY_GONE
                         and moved_words (an older GitHub team put away, said once)
    team_scan.py         Find team folders: each system's places (remote drives, Network Shortcuts' names, OneDrive,
                         /Volumes, CloudStorage, network mounts, /mnt, /media, recent and known folders), the depth
                         and time caps, the results (each once; known ones that do not answer), the words
    project_guard.py     the guard (2026-11-28): what is guarded (.gitignore's rules, .sab/, sandbox/...), one
                         fingerprint file's name and text (.sab/guard/<sha256 of the path>.json; the older
                         guard.json read once), the plan (changed, deleted, added), each file's choices, the one
                         line, the versions pruned (10 a file, 50 MB; a rebase's pinned in .sab/pinned.json never),
                         the .gitignore lines, a save's conflict words
    presence.py          who is here: the file's name and text, fresh (90 s), stale (10 minutes), who saved a file,
                         the words
    library.py           the library's rules: its layout, which folder a blade's file goes in (vaults/,
                         connections/, blades/), README.md and .gitignore, variables.toml and local/variables.toml
                         (sorted, stable), the JSON blades from before it, "<name> from <project>", the notices
    variable_refs.py     `${NAME}` (12.7): references found (positions, the `$${` escape, `:-default`), resolved in
                         one pass (MissingVariables: "NAME is not set on this computer", Set it), the preview
                         (a secret masked), SQL as bound parameters in each driver's style (strings, quoted names
                         and comments left; a name's place refused), the export form (`os.environ[...]` joined by
                         `+`) and read back; a vault's secret names as variables. Standard library only
    blade_suggestions.py a blade's settings' suggestions (other blades' values, the common environment variables)
    refusals.py          the server's one refusal shape (9.5): {error: one sentence, where, fixes: [{label, action:
                         install | set_variable | sign_in | open_settings | try_again, ...}], details: the source's
                         words}; Explained (Refused, NotFound, Conflict, TimedOut may name where and the fixes); a
                         failed run's sentence and details
    connections.py       which blades are connections (database, file, key vault), the Add connection form, a
                         password's source (renamed in the code: secret("WAREHOUSE_PASSWORD")), a vault's
                         secret names as variables (warehouse-password -> WAREHOUSE_PASSWORD)
    found_connections.py Find connections on this computer (the owner, 2026-11-20): Found and Source (no field
                         for a password), kinds from a tool's words, connection strings, JDBC and database URLs,
                         objects with a host, port and database; every password cut out (clean); the list (merged,
                         Already added by its settings, kinds with no connection said); a row's import body from
                         its starter's code (its sign-in's way; its password secret("<NAME>_PASSWORD"))
    found_readers.py     the known tools read exactly (ODBC registry values, odbc.ini, .dsn; SSMS RegSrvr.xml and
                         UserSettings.xml; DBeaver data-sources.json, never credentials-config.json; Azure Data
                         Studio and VS Code settings.json; JetBrains dataSources.xml and its projects; pgAdmin 4's
                         rows; MySQL Workbench; HeidiSQL; .odc, .udl), PLACES (each tool's file per system), the
                         hint scan (connection-shaped strings; SKIP_NAMES: browsers, password managers, key stores,
                         sync caches, this app's own; size, count and time caps)
    notebooks.py         the Workbench's notebooks (.ipynb; a SQL cell is a %%sql code cell, a DAX cell a
                         %%dax one, an HTML cell a %%html one with its pane's height in its metadata) and scripts;
                         each cell's number (never changes, never reused), its name (a label, in its
                         metadata) and its part in the Tables group
    table_cells.py       every table's read-only cell: the names code makes, needs and uses; the uses
                         line (`# uses orders @cell3`); the Tables group's order and why a maker stays
                         put; a script's `# region Tables` and `# %% [7] [table] orders` markers; a
                         table's cell as text (its load, a small paste written out, its transformations)
    html_cells.py        HTML cells: the `{{ name }}` names; a value as what goes into a design (escaped
                         text, a table up to 50 rows, a picture); the filling, by where a name stands
                         (among the words, in a <script>, in a tag), so data never becomes markup or
                         script; a script's `# %% [7] [html] height=320` cell (the HTML as one string
                         that does nothing); the design frame's Content-Security-Policy
    cell_facts.py        a Python cell's facts (ast): its body, title, what it makes and reads, the modules it
                         imports, Streamlit's widget calls, code indented under a `with` (the Streamlit
                         extension's canvas reads the same)
    streamlit_use.py     which Python cells call Streamlit (ast): they are shown live. Standard library
                         only (a kernel's Run file reads a script by the same rule)
    projects.py          a project: data.py as the export of data.ipynb's code cells (imports in a plain
                         kernel, kept under Streamlit, a stub for a table with no load: no rows), a
                         notebook for a zip, requirements, README, which files open (never a made file:
                         data.py, adapter.py, connections.py, the sandbox mirror)
    project_scope.py     what is the open project's own: its documents (by kind; data.py and pages/*.py
                         marked made; every notebook a notebook, no role: 2026-11-22), its .sab/visualizations (and an older one's .sab/blades), an import's free names and
                         picks, a connection's passwords with no source on this computer and the fix
    sab_files.py         a project is a folder: .sab/project.json (each table's source and grids' steps, the
                         tabs, the windows' layout, autosave; sorted, no timestamp; unknown fields kept, a
                         newer format read-only, a type-only file a project with no tables), .sab/'s paths,
                         sources from origins (a file relative to the project), the scaffold's .gitignore and
                         README, which files are the project's own; a path inside the project checked (no
                         `..`, no absolute path, no drive); a table's fix
    project_explorer.py  the Project Explorer: projects.json read, each project's card (type, counts, Git
                         branch from .git/HEAD, times, missing, an off extension's "needs"), the sorts and the
                         custom order (moved left and right), the filters, the types explained for beginners
    environment.py       the Environment (the owner, 2026-11-21/22; Plans/environment.plan.md): one row's shape for
                         every kind (table, variable, structure, setting, library), Used in (grids, cells by number,
                         canvas widgets, API.py endpoints, analyses, the ERD, tables made from it; a name in a
                         comment uses nothing: code_only), the one search
                         over every tab by the Data Explorer's matching (explorer.hit), requirements.txt read and
                         written (Pin name==version, Unpin, a library added or taken out), a newer version, what a
                         library is for and where it is imported, a secret masked, Clear's ticks, Insert's code
    environments.py      a loose notebook's own environment: the libraries offered (groups, presets, imports)
    project_python.py    one Python per project (the owner, 2026-11-21): which document is the project's (a path
                         inside its folder), what its `.venv` is made with (the kernel, the Excel readers,
                         requirements.txt's plain lines), the libraries someone chose in an older environment (the
                         ones no other needs) and what they offer the project, the states (none, making, ready,
                         missing, failed) and every word said (the session's Interrupt and Restart, ready, failed)
    project_needs.py     what a project needs installed (the owner, 2026-11-23): code_of (a notebook's code cells,
                         IPython's lines made Python), local_modules (the project's own), needs (requirements.txt, the
                         type, the app's machinery, every import mapped by packages.py's table, its connections' and
                         canvases' packages; each once with why), missing (what its Python lacks, a pin not met),
                         read_progress (uv's and pip's own lines as each package's status; a dependency not counted),
                         State (the `project_installs` notice: checking, installing, done, failed, none; its words),
                         failure (the one refusal shape, Try again), to_write (what requirements.txt gains)
    errors.py            the error panel's words: an ordered table of rules (RULES: one entry an error, the
                         first match says it): what an error means and the fixes (replace, import, install,
                         run the cell that makes a name, a table open in Grids' cell); where a SQL error points,
                         the missing table (DuckDB's own-table "Did you mean" dropped)
    script_export.py     a notebook or script as one self-contained automation: one ordered plan of steps, rendered
                         as a .py (plain python) or a linear .ipynb; script_runtime.py the helper text it inlines
                         (the package check, settings, the vault by managed identity, connections) and a
                         scaffold file a blade imports by its own name (sab_excel, adapter: carried_module,
                         its text and a finder that runs it on first import)
    script_records.py    an export's records (split from script_export.py, 2026-11-23): Piece, ExportCell, Problem,
                         Block, Plan (the one ordered list both renderings are made from), Exported
    lineage.py           a cell's or a block's lineage back to the data: makes and reads, @cell links, a
                         table's grid steps and origin, data.ipynb, controllers; nodes, edges, Mermaid
    kind_colours.py      kind colours (app violet, notebook blue, script green): each theme's fixed one,
                         never amber; the readability rule the connection colours use (fitted)
    notebook_flow.py     Notebook mode: each cell's state from the run order (notRun, edited, outOfDate
                         with the names made again) and the Outline (headings, named cells)
    intellisense.py      the editors' intelligence around Jedi: docstrings (Google, NumPy, reST) for each
                         parameter's words, IPython's lines made Python of the same lines, the app's names
                         inside strings (sab.connection("|"), os.environ["|"], secret("|"), sab.blade("|")),
                         the small lint (compile, undefined names, unused imports, f-strings, == None, bare
                         except) and its fixes, where an import goes, SQL's syntax by sqlglot, the ranking
    workbench_pages.py   Notebooks and Scripts, two pages (2026-11-21): which page a file or a kind opens on, the
                         one line a wrong-kind take is refused with, the old /workbench addresses, a command's page;
                         rules(): the same tables as data for the pages (GET /app/rules: the pages
                         applies them and keeps no copy: 2026-11-22);
                         a structure's file (.json, .yaml, .yml, .xml, .toml; never a canvas, a .design.json nor
                         .sab/: is_structure_path) a tab on the page it was opened from, from outside the Scripts
                         page (home_of_path; 2026-11-22)
                         ; a Markdown or plain text file (.md, .txt: kind "text", 2026-11-27) a plain
                         editor's tab on the Scripts page, nothing runs
    code_tree.py         the pages' explorers: a .py's module (scripts/etl/load.py is etl.load), its outline by ast,
                         the groups (Your scripts, Project code, made files and what they are made from, the
                         library's Connections, APIs, Key vaults, Widgets, Generated), the notebooks' (one list,
                         data.ipynb first); both pages' Structures (structure_group: the project's top and its
                         structures/ folder)
                         ; the Scripts page's SQL files (sql_group) and Docs (text_group; docs: every text
                         document wherever it sits, README.md and ARCHITECTURE.md first)
    script_ide.py        the Scripts IDE's rules: search and replace across the scripts (regex, case, word), a
                         rename's plan and preview that never writes a made file, a Python name checked; a
                         module's imports rewritten when it is renamed (import_rewrite, move_plan), a copy's
                         name, a library's source that may be shown read-only (library_file)
    script_runs.py       Script mode: run settings (arguments; each variable's source: this computer, a
                         plain value, a key vault, never a secret's value), the variables a script needs
    sql_files.py         a .sql file (2026-11-24): its `-- connection:` header read and written, its statements
                         (split outside strings and comments), the one at the cursor, Run file's one query, the
                         table named after the file, the line an error points at (DuckDB's LINE n, a quoted name)
    m_files.py           a Power Query file (.pq, .m; 2026-11-27), the app's half of duckpq: the query named
                         after a plain file, the table a query makes, the query at the cursor, the starter;
                         SOURCES (one entry an M source function: its connection starters, where its server and
                         database are), connection_for (the saved connection by server and database; NoConnection:
                         Add connection), reference ([Conn].[schema].[table]); a dataset's queries (from_schema: a
                         .pbit's DataModelSchema, a model.bim; from_tmdl; from_frames: pbixray's) as one section
                         document; export_files (the file, duckpq.py, run.py, requirements.txt, README.md)
    workbook_queries.py  an Excel workbook's own Power Query (the owner, 2026-11-28), bytes in, bytes out: the Data
                         Mashup as [MS-QDEFF] says (the customXml part's base64; Version 0, then Package Parts,
                         Permissions, Metadata and Permission Bindings each after its 4-byte length; the metadata's
                         XML and Content), a zip read and rewritten raw (one entry replaced, the rest copied byte
                         for byte), the section's queries split with no parser (a `;` ends each), the linked file's
                         header (`// workbook:`), a save's plan (changed, added, kept, same) and the workbook's new
                         bytes, an added query's metadata Item, every refusal's one sentence, the lock's and the
                         backup's names; Power Query added to a workbook that has none, on the user's word
                         (plan's `add`; NoPowerQuery without it): new_mashup ([MS-QDEFF]'s parts, its example's
                         bytes), with_power_query (the custom XML part, its properties, the two elements that
                         name them; zip_add)
    new_files.py         New file (the owner, 2026-11-27: "a drop down combo that asks what file type you wanna
                         create ... then scaffolds it for you"; "Everything should get a name or the file is not
                         created"): the file types as data (TYPES: Python, SQL, JSON, YAML, TOML, XML, Markdown,
                         plain text, an HTML page, a diagram with its kinds, a README, a decision record, a data
                         dictionary, a notebook; each one's ending, folder, page, tab, what its dialog asks,
                         whether it is made loose), a project type's own (from_extension: its mode's `new_files`;
                         offered: with no project only the loose ones), a name's ending filled in and checked
                         (named; NO_NAME), the folder inside the project (folder_of) or a whole folder with no
                         project (loose_place), a taken name refused in one sentence (place), and one starter
                         function a type (a typed main(); a `-- connection:` line and an open table's first rows;
                         valid empty structures; a valid HTML5 page; DIAGRAMS: flowchart, class, sequence, state,
                         entity-relationship, Gantt; the open tables' columns by name and type, never a value)
    text_documents.py    text documents of the Scripts page (2026-11-27): ONE table (KINDS) of the endings that
                         open as a text tab, each with its editor's language, the preview its toggle draws
                         (markdown, html, svg, mermaid, vega; none for .txt) and the view it opens in; the three
                         views (preview, split, source); .vl.json and .vg.json never a structure's tab
    markdown_blocks.py   a Markdown file as blocks (front matter, heading, paragraph, list with its nested items,
                         table, quote, fenced code with its blank lines, a ```mermaid diagram, rule): each one's
                         place and text; replace (only that block's characters, the file's line ends kept),
                         insert_after, tick (a task box: one character), title (the first heading)
    review_comments.py   annotations (the code's review comments) as the one message the agent reads (2026-11-27): a send read
                         and checked, the document's order (a notebook's cells as given, lines within), each
                         comment's lines, fenced code and words, a known secret's value masked (mask), the caps
                         (MAX_COMMENTS 50, MAX_MESSAGE 20,000; code past its share cut and said), the agent's own
                         notes marked
    annotations.py       annotations saved and shared (the owner, 2026-12-02): .sab/annotations/'s files (a note's
                         <UTC time>-<author>-<id>.toml; _events/ an edit, resolve, reopen, delete, sent or move each),
                         byte-stable; the anchor (the text, 40 characters each side, its lines: anchor_at, anchor_in,
                         from_rendered: a rendered Markdown selection found past the marks, else its block), place
                         (the text found again, scored by the text around it, the lines a tie's break; None: "its text
                         is gone"), fold, listed, the agent's name (agent_name: one plain line, 60 characters) and
                         person, who may resolve (anyone but the agent), delete (the author's; an agent's: it or a
                         person) and edit (the author's)
    pins.py              pinned documents (2026-12-02): project.json's `pins` read, pin, unpin, move, renamed (a pin
                         follows its file or folder); a card's facts (title, plain excerpt, tasks done of all, gone)
    dictionary.py        Data mode: data.ipynb's data dictionary (plain-word types, descriptions kept in
                         data.ipynb's metadata and written into data.py, where each column comes from)
    updates.py           versions (PEP 440), PyPI's and GitHub's release lists, which is offered, the
                         update's plan (uv tool install --force, the user's own packages `--with`)
    whats_new.py         What's New: WHATSNEW.md read (parse, problems: its shape and its line), the releases newer
                         than the version last seen, whether it opens by itself (the first start after an update)
    extensions.py        the My extensions page's rules: BuiltIn (a built-in feature's id, name and panel), Found (a
                         folder extension), the cards (listed: a built-in feature with a panel of its own as
                         "builtin"; a folder extension's source, path, on, error, missing: the one missing
                         answer; a contract's project type and deliverable), built_in_words (Install or Remove
                         asked of a built-in feature, in one sentence)
    extension_folders.py folder extensions' rules (Plans/folder-extensions.plan.md): the id (a Python name, never a
                         base word), the manifest's literals and REQUIRES read with ast before it loads, a load
                         error's one sentence with its file and line, the words; New extension's folder
                         (extension.py with one route, commands.py with one command, README.md, contract.json)
    scaffold.py          the project scaffold as text (Plans/adapter.plan.md "The exported project"; 12a): connections.py
                         (a marked section per connection the project uses, `# ===== connection: <name> =====` to its
                         end mark; its variables named, SETTINGS without values), README.md's Variables block (name,
                         source, uses; never a value; the rest of README.md byte for byte), data.py's structures read
                         as grids (a _records line each: JSON, XML and TOML by the standard library, YAML by
                         PyYAML; keeping_structures: data.ipynb's own write of data.py carries the part over),
                         the sandbox mirror (sandbox_data.py: tables, where
                         from, keys, baseline, checkpoints by name; sandbox_connections.py: each connection's stand-in
                         over sandbox/sandbox.duckdb, never its code), what to write (plan: write, remove, same, edited
                         by hand: kept, Take the new one; .sab/scaffold.json the hashes the app last wrote)
    project_contract.py  contract.json (FORMAT 1; Plans/adapter.plan.md): a project type as JSON (type, name,
                         deliverable, languages by pattern, cells, files: path, owner user or app, starter, made_from,
                         grows_on; requirements, canvas, export, areas, words); the one checker (one sentence naming
                         the key: unknown keys, a newer format, paths out of the project, the core files refused);
                         byte-stable text; New project's files from it, its MODE, a path matched to its entry;
                         a workbook (.xlsx, .xlsm) a file any type may declare beside its deliverable (made:
                         no starter; workbooks())
    beta_log.py          beta mode's default (one constant), the beta log's redaction (quoted text, numbers,
                         secrets, paths; table and column aliases), stacks as file:line, notes, the rate cap
    pop_outs.py          pop out any page or table (the owner, 2026-11-27): one entry a popped-out page, table or
                         document (its key page:<word>, table:<grid>, doc:<path>; its name; the address it is at),
                         the window's name (sab-pop:<key>), keys and addresses checked (only this app's own), a
                         page by the agent's word, the placeholder's sentence, what a popped-out window says on its
                         socket, the two waits (CONNECT_SECONDS, RELOAD_SECONDS)
    screen.py            the screen state (the owner, 2026-11-27): the ONE shape a window's report is read into
                         (WINDOW and PARTS: a known key of a known type kept, the rest dropped: names, numbers and
                         states only, no place for a cell's value, an output, code or a secret), the kind from the
                         page, a step in words by its kind and columns (never its value), the table's sort and
                         filter from its steps, the parts a page keeps in its address (Connections, Home), the cap
                         (MAX_BYTES 8 KB; TRIMS in their stated order, `trimmed` says which ran), a window in
                         brief (shows: one line)
    navigation.py        app_navigate's places: each window's (home, catalog, workbench) and the notice; the rail's
                         names (on until turned off: rail.json)
    sample_data.py       the made-up sample store (customers, products, orders that join them): Try it with
                         sample data on every empty page (POST /samples/store, datasets_sample)
    desktop.py           the desktop app's rules: what loads inside (the app's origin) and what goes to the system's
                         browser or is refused, named-window reuse (sab-home), each kind of window's place, pages
                         named without the token, the app's command line, its channel's messages (open, file,
                         status, quit), the clipboard the one permission, window titles, the launcher's icon (PNG,
                         .ico) made with the stdlib; a file opened with the app (its kind: a table, a notebook, a
                         blade, a structure (a .json, .yaml, .xml or .toml: its tab on the Scripts page; JSON lines
                         a table), a project; the table's free name)
    lifecycle.py         the server's life: windows, the grace, the start grace, the app closed, the last client's
                         ten minutes, busy, held; when it stops and why (app_lifecycle)
    claude.py            Launch Claude: Claude Code and Claude Desktop found loosely (registry, Store, Start menu,
                         bundles, .desktop files, PATH answers read), the official first; CLAUDE.md (a stable
                         header and `@context.md`), .mcp.json, the prompt hook (--folder); the user's terminal
                         as an argument list; Desktop's config merged; install help
    context_md.py        context.md, the app's live picture: its sections (Project, Connections with their
                         DuckDB SQL names and a loaded catalog's first 40 tables, APIs, Open tables, Structures,
                         Relationships, Variables, Documents, Windows, Tool guide), every name as code (data),
                         the budget's trims in order (columns, catalog lists, guide topics, long lists), each
                         section's digest and the prompt hook's "context.md changed: ..." line
    project_outline.py   the project's outline, ARCHITECTURE.md (the owner, 2026-11-17): the same eight sections
                         every time (Overview, Data sources, Data model with a Mermaid erDiagram, Transformations
                         as DuckDB SQL, Lineage as a flowchart LR, Deliverables, Running it with the Function App
                         checklist, Open issues), "None." when empty; names and types only; the same bytes
    project_summary.py   Home's summary of the open project (the owner, 2026-11-24): its tables with rows (the
                         store's), its documents with the page each opens on (data.ipynb and API.py first, made
                         files left out), the connections it uses with their status and colour, the counts
    history.py           the project's history (the owner, 2026-12-02): the records (Session, Change, Release,
                         Comment and its events) as byte-stable JSON in .sab/history/'s folders, a file's unified
                         difference (secrets masked; the common start and end set aside first), its two sides at
                         their line numbers, the function, class or heading it is in (sections), every change's
                         line, a minute's edits merged, the 2-hour idle end, release_of and the tree, comments folded
                         and who may change them, search's texts, filters and groups, the four tables' rows
    history_search.py    the history's one search: tokens (snake_case and camelCase split), BM25, reciprocal rank
                         fusion (K = 60), the meaning half's best_of (near the best match), how a result matched
    history_summary.py   the ONE summary algorithm: group, weigh, TF-IDF terms, maximal marginal relevance, fixed
                         sentences; a session's title and summary, a release's starting notes
    history_lines.py     each line's last change: a change's unified difference applied to a file's line map
                         (apply_diff), a file's map from its changes (a rename carries it), signature, ranges
    session_log.py       History's live log of this sitting (the Session page's): each audit entry's words, area and object (a grid, a card, a
                         relationship, a connection, a cell), names and counts only; the filter; Follow; a change's
                         words beside its entry (`change`), the `changed` entry of its own
    call_stats.py        every call's statistics (Plans/stats.plan.md): one record from the adapter's facts, a
                         finished slot ticket with its child's facts, api_adapter's (time in parts, size, folded vs
                         DuckDB, outcome, who and where, fingerprint; never a value); running figures (p50, p95,
                         errors, typical sizes); .sab/stats.json's text; hints in words; the stats tool's views
    changes.py           the change log (Plans/changes.plan.md): one change (the object, a difference by name, types
                         the only thing shown, words, fingerprints before and after; never a value), a notebook's or
                         a script's parts (document_shape), an older project's .sab/changes.jsonl read, last,
                         history, since, search (its events are the project's history's since 2026-12-02)
    collaboration.py     the Collaboration panel's rules (the owner, 2026-11-25): .sab/collaboration/'s files (a thread's
                         thread.toml; a message's <UTC time>-<author>-<id>.md, TOML front matter between +++ lines then
                         its Markdown; _events/ a reaction, resolve or pin each; _channels/; an older _activity/ never
                         read), byte-stable, so a Git merge never conflicts; a thread folded (events over messages);
                         object references ([@text](sab:kind/path#id): cells by number, tables, columns, connections,
                         scripts and functions, .sql files, endpoints, widgets, analyses), written relative to the
                         project, and where each opens (href); the page's objects (page_paths); people (@login),
                         pictures, news (what others wrote since you last read here: its words, said once), filters,
                         unread, search; who may change what (agent_may_not: the agent only posts)
    write_capability.py  what each connection kind writes (its operations: its Write starters' own words; its
                         modes: the adapter's, what sab.write takes; how) or why it is read-only; OPERATION_MODES
                         (which mode does each operation) and STARTER_ONLY (optimize, vacuum); the Write
                         starters each kind has (by their tags); a kind is connection_tables' (TABLE_KINDS), a
                         database's or file's its template: the Connections page's Writes / Read-only
                         (tests/test_write_vocabulary.py holds the three vocabularies together)
    connection_usage.py  the Connections page's rules: a connection's references in notebooks, scripts and
                         canvases (%%sql, %%dax, sab.sql/dax/read/blade/connection, read with ast), the calls
                         this session by kind, a card's status word, the settings it may show (no password);
                         what the pages draw for a connection's kind, as data (kind_facts on every listing:
                         its group, how code names it, its detail actions, whether a query tab runs on it;
                         group_facts: its tree; secrets_legend: the form's): the pages name no kind
    connection_colours.py each connection's colour: the palette and its turns, the rail's colours refused or
                         turned away from, each theme's readable colour, colours.toml's text (sorted, stable)
    connection_swap.py   a table's connection swapped: a table matched in another catalog (name in any case,
                         schema then database; an ODBC database as Trino's catalog), a read query checked, the
                         code pointed at the new connection (the name only: ast, a %%sql/%%dax line; ticked cells)
    variables.py         the settings and secrets (the Environment's tab; the Variables page went 2026-11-22): this computer's variables (plain, this computer only, keyring), the
                         shareable and local halves, each variable's source (vault, value, keyring, env,
                         missing) and uses (connections, cells by ast, Run settings), which values show, rename
    connection_tables.py what a connection is: the tables contract (each kind's way to list and read, from its record;
                         NO_TABLES and why), a table named by its connection ([Finance Captive].Sales: a path's
                         parts and @version, resolved in any case, a shared Power BI name asking for its dataset)
    connection_sql.py    DuckDB SQL naming a connection's tables (split from connection_tables.py, 2026-11-23):
                         brackets, references in sqlglot's tree and rewritten, the work sent to the source
                         (columns, plain filters, a safe LIMIT), a source's SELECT with its WHERE, the limit's words
    connection_slots.py  how many queries run at once on a connection (the owner, 2026-11-21): limits (8 at once,
                         4 the agent's, a 2-minute wait; the file's [queries] table), a Board of lines (FIFO within
                         a priority: the user's before background loads; the agent's share), places, leases, words
    query_history.py     the query history (the owner, 2026-11-29): one run (Entry: its text as written, language,
                         connection, source, who, ms, rows or its error's sentence, table, the script's fingerprint;
                         never a value), its byte-stable file (.sab/queries/<UTC time>-<id>.json), prune (1,000; each
                         table's last making run kept), search and filters, where from and Made by in words, how out
                         of date (staleness: ran, script, source, in that order; Probe, Script), the names a query
                         reads (names_in), a diff's count in Git's words (diff_counts)
    query_text.py        a query's SQL formatted for reading (sqlglot's pretty printer in its dialect; DAX and what
                         does not parse as written; `${NAME}` as written): the Queries window's, the user's only
    file_dialogs.py      the system's own file dialog (the owner, 2026-11-17): a request checked, the tool per system
                         (Windows: Tk's IFileDialog, else PowerShell's Forms dialogs and IFileOpenDialog for a folder;
                         macOS: osascript, else Tk; Linux: kdialog on KDE, zenity, kdialog, else Tk; none without
                         a display or with SWISSARMYBENCH_SYSTEM_DIALOGS=off), each tool's command line (values as
                         arguments or an environment variable, never in a script's text), its answer read; the
                         recent folders per kind of pick (dialogs.json); New folder's name
    app_registrations.py an app registration (a library item: three variable names in app-registrations/<name>.toml)
                         and its access report (names, marks, reasons; never a token or a row), Microsoft's refusals
                         in plain words, a connection's access in one line; the Microsoft kinds it checks (Azure SQL,
                         Dataverse, SharePoint, OneLake, Data Lake: each one's scope, place, refusals in words) and a
                         connection's code made to sign in with a registration (signed_in_with: its place kept; whose
                         code by the record's app_sign_in, each kind module's app_code; a storage path by entra_path)
    sandbox.py           the project's sandbox (2026-11-21): sandbox/ at the project's top (sandbox.duckdb, baseline.duckdb,
                         checkpoints/, sandbox.json: each table's source and the client its rows are mocked as, the
                         baseline, checkpoints, the change log), names, the writes' SQL (checked names, bound values);
                         the Sandbox as a connection kind (CONNECTION_TYPE, its card's words, its indigo COLOUR), the
                         sorts (name, rows, source, created, changed), variants (a designation "orders · sandbox", the
                         origin kept and said), a grid edit's SQL (a row by every value it shows, CAST to its type;
                         a LIST, STRUCT or MAP cell as JSON: CAST(?::JSON AS its type)); keys (check_key, db_words: a
                         duplicate or blank key in one sentence); what an API made (made_record, unmade after Reset);
                         NAME_TAKEN (no connection called Sandbox); MAX_ROWS_ANSWERED one answer's size (the rest paged)
    sandbox_dialects.py  the sandbox's half of the adapter's query: the source's SQL and its driver's marks made
                         DuckDB SQL by sqlglot (each mark numbered in its own order; SELECT, INSERT, UPDATE, DELETE
                         on the sandbox's tables only); a view, a query's table (SELECT INTO too) or a sequence made
                         or dropped (DEFINES; NEXT VALUE FOR as nextval); what cannot be emulated refused with its
                         line; what a query names (names_in: Will this work for real?)
    local_api.py         API.py (2026-11-21): its `# /// swissarmybench-api` header (name, description, target,
                         base_path), its endpoints read with ast (method, path, parameters: path, query, body; the
                         answer; the connections and SQL it uses; problems with lines), models, OpenAPI 3.0, the
                         scaffold, the hosting process's environment made from nothing (runner_env); an endpoint's
                         one definition for every reader (body_fields, made_up: Try it, the Canvas's Event mapping,
                         Payload shapes, the agent), shapes (the API widgets and each Event wired to call one);
                         editor_problems (API.py's squiggles: its rules, a connection with no sandbox table, SQL the
                         mock would refuse, never run); agent_writes_words
    api_targets.py       a local sandbox API's framework targets as data (FastAPI, Azure Functions v2 on Linux, AWS
                         Lambda on Linux; an extension's API_TARGETS): each one's files from a Bundle, the fewest
                         (API.py as it is, adapter.py, connections.py: the real connections' own code, a section
                         each; requirements.txt; README with the deploy steps, the checklist and the variables; the
                         framework file with sab_api folded in as a module of its own, its OpenAPI document inside
                         for FastAPI; host.json and .funcignore, SAM's template.yaml; api_adapter.py only when
                         API.py calls another API; no secret), exports/api/<target>/ a made folder
    api_scaffold.py      the Table pattern: the CRUD set (list with limit and offset, get, create, update,
                         delete by a key; a TypedDict of the columns), one style for every source: the adapter's
                         connection(name).read and .write (2026-11-22); the imports a block needs (a date's too)
                         merged into API.py's own lines (imports_missing, with_imports); fitted (a file that
                         imports the datetime module: datetime.date); py (a value written as a formatter leaves it)
    api_patterns.py      the endpoint wizard's patterns as data (the owner, 2026-11-21): Step, Pairing, Pattern, the
                         nine (table, choices, search, summary, bulk, action, versions, reconcile, export: each its
                         own steps and the widgets that pair with its endpoints; a Pairing's `sets`: a widget
                         property set to a field of the endpoint's answer, a select's column of options the
                         label), Registry (ranked: a table's shape
                         against every pattern with one sentence why; planned: a pattern's steps with their columns
                         and defaults; make; role, pairings), from_extension (an extension's API_PATTERNS), the one
                         marker comment (`# pattern: summary of orders`: marked, pattern_at)
    api_pattern_code.py  each pattern's ONE template, filled from its fields and the table's catalog, its fit and
                         its defaults: connection(name).read / .query / .write only; filters, columns, sort, page
                         and keys in the read's plan; a summary by period and a reconcile one statement in the
                         source's own SQL (sqlglot, its dialect), else only the needed columns read and DuckDB over
                         the stream (Made.streams); Target, Taken, Made
    api_actions.py       an API's actions in the app (Plans/api-adapter.plan.md): `local` (the project's local sandbox
                         API), the shapes' folders (apis/<name>/shapes/, .sab/api-shapes/), Build's text (a notebook
                         cell, a script function: sab.run, sab.records) and widget plan (data_table on [API].action,
                         the local API's endpoint wired; api_form, api_metric: any API's action), why one
                         cannot be built; ref() (an action as the canvas names it: "GET /orders", "[Orders] GET
                         /orders"); tried() (Try it's form from the learned shape: made-up values by type);
                         with_cell, script_path, with_function (Build's cell into data.ipynb, its function into
                         a script); allow_text, allowed_since (Discover's Allow: apis/<name>/discover.json, the
                         local API's .sab/api-discover.json)
    explorer.py          the Data Explorer's search: words matched in any case and by parts (cust: customer_id,
                         CustomerKey; customerid: customer_id), spread over a result's path; results by kind
                         (connections, tables, columns, structures, apis, variables, blades), grouped, counted,
                         cut; the code a result is inserted as (a SQL cell's, a Python cell's); a structure's
                         keys by their paths ($.orders[].customer.id, the parts of one place). Names only

  services/              the use cases, one service class per feature, given their ports
    ports.py             the shared ports: SqlSession, Views, Datasets, Jobs, Audit, Notifier; Approvals, the one
                         way the agent asks for the user's Allow (allowed(who, subject=, action=, detail=,
                         otherwise=): the user's at once; the agent's waits, a no raises Refused "The user
                         declined (or did not answer): <otherwise>."; tests/test_approvals.py: no raw ask)
    background.py        keep(work, name): the one way a task is started and not waited for (held until it ends,
                         its exception logged by the job's name; tests/test_background.py: no bare create_task)
    workspace.py         Workspace (the ports every use case shares, grid lookups and queries) and the
                         outcomes Refused, NotFound, TimedOut, Conflict
    datasets.py          every way data arrives (push, file, paste, the "+" tab's query), list, close
    grids.py             rows, counts, steps and step changes, highlights, the selection
    profile.py           column and table profiles, kept by view key
    analysis.py          the analyses on a grid's view: run_* functions over any cursor (the same code
                         swissarmybench.stats runs on a DataFrame), the notebook code
    analyze.py           the Analyze page: the toolbar and contracts (your analysis blades' too), a form
                         planned on a table's facts (kept by view), Check this table, a column's analyses,
                         fixes applied as steps on the caller's word, the sample opened as a table, run (a
                         time limit in plain words, cancel by token; the cards land at the top of the board),
                         a result Python computed landed, a run's math, rows as a grid, code and inputs;
                         the last columns and options per table and analysis (memory)
    regression.py        regression on a grid's view (run_regression, over any cursor) and what-if
    timeseries.py        time series and forecast on a grid's view (run_time_series, run_forecast)
    sql.py               the SQL box
    export.py            CSV, Excel, Parquet: a download, or saved (an agent's only with a ticket)
    codegen.py           copy as code: generate, then verify what the user will paste
    charts.py            the side panel's cards: charts, notes, tables, diagrams, cross-filtering
    agent.py             the agent door: approvals (Approvals.allowed, the port's real one; NoOneToAsk where no
                         page is wired), export tickets, its reads, the current table,
                         listing and proposing blades (saved on the user's Allow)
    catalogs.py          load, remove, the tree, search
    catalog_loading.py   catalogs a piece at a time (2026-12-01): never at a start or an open from a source; the
                         library's known names first (known_later, first ask); a schema at a time through the
                         connection's warm worker (schemas, one schema, the whole for a kind listed whole), on the
                         tree's opening, a query's or the agent's naming, the open project's schemas after its
                         open; a failure kept with its kind and Retry; a window's sign-in never by itself
    blades.py            save, inspect, fill, refresh, test, install, favourites, folders, export, import
    blade_runs.py        a blade's runs (BladeRuns: a child process, a connection's through its slots and counted;
                         the blade IDE's streamed Run; the vaults read for a kernel and a scheduled script);
                         catalog_piece: a connection's warm catalog worker (one child signed in once, closed idle)
    analysis_blades.py   analysis blades (BladeService.analysis_blades): listed, found, run on a grid's view
    connections.py       connections: the list, the forms, test before saving, password sources; the read, the
                         count and the origin's name ask the kind's record (_tables, _engine, _count_sql,
                         _origin), never a kind by name
    found_connections.py Find connections on this computer: the scan off the loop (Cancel), the last list in memory,
                         import (each a connection by ConnectionService.save, its password a variable declared not
                         set); the agent's scan and import on the user's Allow
    session_log.py       the Session page: the audit heard (Heard: the file, the Session page, then the change log),
                         this session's entries in memory (Changes: only those that changed something), the
                         `session_entry` notice; Follow the agent (follow.json; 403 for the agent)
    call_stats.py        the statistics' three ears: adapter.observe here (the app's own session left out), the
                         slots' on_finished (a connection's call with its child's facts), api_adapter's envelopes
                         (Actions says its own; observe hears the rest); the last 3,000 calls in memory, the open
                         project's figures in .sab/stats.json (a few seconds after calls settle, only on change)
    changes.py           the change log: raised (a change on the audit entry a service writes: `change=`), the log
                         that hears it (stamped, handed to the project's history, its one writer, else memory), a
                         connection's settings and sign-in as it names them; settled (something new to the
                         session that the open project's log already has in the same shape says nothing: a
                         project opened again reads its tables again); the changes tool's views
    collaboration.py     the Collaboration panel: the timeline (threads, filtered; channels, the objects with threads,
                         unread, shared or not, the team link's words), a thread, post (a new thread, or a reply with
                         `thread`: the agent's one write, collaboration_post), and the user's own reply, edit, delete,
                         react, resolve, pin, channel, show and name (403 for the agent); search, the `@` picker (the
                         page's objects first, people, the rest), pictures, the profile; news (opened: a project's new
                         messages said once, `collaboration_news`); a look every few seconds off the loop (a Pull's
                         files, another window's), `collaboration_changed` and `collaboration_unread`
    history.py           the project's history (2026-12-02): wrote (the guard's watcher: a change of the request's
                         session, a minute's edits merged), logged (the change log's events), outside (the guard's
                         look), moved (a rename; a project closed ends its sessions), ran (a query that made a
                         table), opened and the look (sessions started, ended after 2 hours idle, titled again by the
                         summary off the loop; a teammate's records said as `history_changed`), listing, session,
                         change, release, search (words and meaning fused; the model fetched once in the
                         background), comments, name, purpose, restore (on Allow), released, draft, facts
                         (context.md), the tables (HistoryAlias: [History] in SQL), lines (each line's last
                         change, from the line maps kept in the state folder, brought up to date in the look)
    annotations.py       annotations saved and shared (2026-12-02): listing (a document's notes placed on its file as
                         it is now, off the loop), counts, add (an editor's selection, the rendered Markdown's, or the
                         agent's whole lines, signed with its model's name), edit, resolve and reopen, delete, sent
                         (Send to agent's mark), moved (a renamed document's notes follow), the look every 3 s
                         (`annotations_changed`); workbench_window's comments call it (services/workbench_window.py)
    pins.py              Home's pinned documents (2026-12-02): cards (read off the loop; a teammate's pins from the file
                         taken in), change (pin, unpin, move: project.json written at once), who changed a pinned file
                         (wrote: the user, the agent by its name; presence: a teammate), a rename followed
    connection_usage.py  the Connections page: the cards (status, calls), a connection's references (the
                         documents: recent, open, the project's: one seam), configuration (never a value),
                         and its calls this session (the app's runs, a Workbench kernel's report; memory only)
    connection_colours.py every connection's colour (this computer's: the same in every project), set by the
                         user or the agent, a new connection's next free one, the connections cells name
    connection_swap.py   a table read from another connection with its steps kept (matched, picked, or its query
                         reviewed), every table of a deleted connection moved, the undo (old rows in memory), the
                         cells repointed (an open document in the Workbench window, else its file)
    variables.py         the Environment's Settings and secrets tab (the Variables page went 2026-11-22): list, add, change, rename (connections and Run settings follow),
                         remove, Show (the user's: 403 for the agent); the values set in this server's environment
    connection_tables.py the contract's list and read for every kind, DuckDB SQL naming a connection's table (each
                         read: every row the query needs, counted first, refused past the limit; kept for the
                         session by what was sent, Refresh), the Connections page's tree, Open all of a dataset;
                         listed (a loaded catalog's tables as SQL names them) and read_named (one `[Conn].table`
                         read whole: a widget's table property)
    query_history.py     the query history: run (the async context every query-running use case wraps its work in,
                         ws.history; one inside another recorded once), from_source (a file's run says its path,
                         line and text), record, entries (the project's folder read again: a teammate's runs too),
                         kernel_ran, listing, entry, copy, table_query, stale, made_words (context.md), check (the
                         sources asked off the loop as a project opens and on Check now), open_script, diff,
                         run_again; the `query_history` notice
    connection_slots.py  the one gate every connection run passes (bootstrap's run_blade): wait in line, Cancel
                         (the child killed), the wait limit (Try again); who from the request (CURRENT: the agent,
                         a page's X-Sab-Client, a kernel's X-Kernel); kernels' leased slots; the Queries window's
                         list, finished (memory, last 50), SQL (the user's); the limits saved; `connection_slots`
    environment.py       the Environment: the one list (listing with search, show, a table's columns with ranges and
                         blanks), open (a table: a grid, a view of it; one in Python only: its session sends it),
                         rename, remove (a table: also delete it in Python), keep, clear, insert; libraries (the
                         project's Python, check the index only when asked, pin, install (one or several),
                         update, uninstall: the agent's on Allow; each a change log event); python and
                         set_python (the project's own
                         Python: Make it now, an offered notebook environment's libraries added or not);
                         `environment_changed` once things settle (heard: the live notices);
                         sources_from (the app's services as its Sources)
    explorer.py          the Data Explorer's search: a provider per source (connections and their loaded catalogs,
                         the open tables, variables, blades; a connection whose catalog is not loaded offered);
                         Structures' documents and paths and APIs' table-returning web calls registered from
                         theirs (register("structures"/"apis")); one failing source skipped
    sandbox.py           the project's sandbox: add (an open grid's view, a connection's table read once, a file,
                         columns), remove, Reset (the agent's on Allow), baseline, checkpoints, the adapter's door
                         (DataDoor, sandbox.door, over its SandboxCore port: source_tables, read_arrow,
                         query_arrow: the connection's SQL made DuckDB's, write_arrow: counted, an open grid
                         following), [Sandbox] in DuckDB SQL (SandboxAlias:
                         the `sandbox` tables kind), the Catalog's Sandbox section; listing sorted, variant (a grid's
                         view or a structure's records, named apart, never written back), mock (Mocked as a
                         connection), edit (its grid's cells, rows added and deleted: typed, counted, Reset undoes),
                         card (the Connections page's Sandbox); views, query tables and sequences an API makes
                         (_define); keys (set_key, a
                         connection's from the shared catalog, put back after Reset and Restore); mock_dialects
    sandbox_sources.py   where the sandbox gets a table in the app (AppSources: a grid's view, a connection's table
                         read once, a file, a structure's records; the grid it shows as, the client it is mocked as)
    local_api.py         the local sandbox API: state (each endpoint's data words), new, settings, run and stop
                         (started again when API.py changes), call (the agent's writes on Allow: one Allow covers
                         the session; api writes), log, address, the endpoint wizard handed over to
                         local_api_wizard.py (EndpointWizard over its ApiFile port: pattern_list; plan: the
                         tables, the patterns ranked, a pattern's steps and its code, nothing written; scaffold: a
                         pattern's endpoints appended to API.py, a dry run the code only; its key kept by the
                         sandbox; paired: each pattern-made endpoint with its widget, for the Canvas); its
                         endpoints noted for the change log whenever API.py is read or the wizard writes it; each
                         endpoint's pattern and "DuckDB does part of it over the stream"; state brief (full: the
                         OpenAPI document)
    scaffold.py          the project scaffold kept as the user works: status, refresh (adapter.py once something
                         reads through it, connections.py for the connections the project uses, README.md's
                         Variables, data.py's structures, the sandbox mirror; only changed bytes; a hand edit kept),
                         take (Take the new one), export_core (an export's adapter.py and connections.py), a refresh
                         once the live notices settle; the type's deliverable from its contract.json (never named);
                         `project_scaffold`
    api_export.py        Export for a target: the bundle, the made folder (only changed bytes, stale files gone,
                         a hand-edited file kept until Replace), the sandbox's copy on the tick (the agent's on Allow)
    apis.py              Add API: preview, add (into this computer's library, apis/<name>/: API_<name>.py, its API
                         blade, a web call blade per operation, openapi.json, source.json; a new API that is
                         refused part way leaves nothing behind), inline (the exporter)
    actions.py           every API's actions through api_adapter (the module handed in): list, describe, run (a
                         library API's in a child process through its API blade; the local API's through its
                         process; a write by the agent on Allow), the shape kept (types only, said once), offer,
                         discover (Allow asked once per API, kept with it until taken back: allow; reads
                         only), build (a cell into data.ipynb, a function into a script, each opened there;
                         hooks.canvas_put for a widget: another API's records Return as table on, its records
                         where the learned shape keeps them; insert false: the plan alone); refs (every action
                         as the canvas's one picker names it),
                         carried (what a built app carries: api_adapter.py, sab_actions.json, an API's client),
                         local_learned (Try it's form); what it reads of others as small typed ports (Explorer:
                         apis, document, read, run_in_api_blade, table_call; LocalApi; Stats)
    api_explorer.py      the APIs page: the library's APIs (cards), explore, search, send (the answer in
                         Structures, its origin the call; Run again), save a web call (Return as table), the
                         API blade's tables made again, Refresh then apply, rename, delete (the agent's on Allow);
                         apis(), document(api), read(path), run_in_api_blade(name, command): Actions' port
    structures.py        Structures: open (a file, a paste, New, an API's answer, a kernel's value), the text
                         view, steps, Open as grid, Save and Save as (the project's structures/), the project's
                         files and the ones open (project.json), sab.structure's read, references, lineage; the
                         file's own text kept as typed (its parse error, text_error, never refused), a tab's tree
                         edits, Format, search, Reload and Keep mine, a tab's Save (the text, only changed bytes,
                         never over a file changed on disk: its hash; a text that does not parse saved with a
                         warning) apart from the page's (the steps' result) (2026-11-22)
    folders.py           the page's own file picker (a folder's names: real paths; its quick places; New folder)
    file_dialogs.py      the system's own file dialog on the user's click (403 for the agent), the picker's places
                         and recent folders per kind of pick
    workbench.py         the Workbench: open, save, recent; kernels; completion; environments, remembered;
                         a document moving to another window (handoffs: its state and its kernel); ONE Python
                         session per project (2026-11-22): start answers the same kernel for every document of
                         the open project (_join), a run says which document it is for, Interrupt and Restart
                         are the session's (session_restarted; Restart moves to a `.venv` made since), leave (a
                         closed document leaves it running), end_session (the project closed: session_ended); a
                         loose file keeps a kernel of its own
    project_python.py    the project's own `.venv`: made in the background on New project and on opening a
                         project without one (never waited for; the app's own Python meanwhile), Make it now and
                         Try again, the `project_python` notice (making, ready, failed), the session's folder and
                         Python for the Workbench, a notebook's older environment read once and offered (moved,
                         settle_offer); SWISSARMYBENCH_PROJECT_VENV=off: never by itself. ProjectInstalls: as a
                         project opens (after its `.venv` is made), its needs worked out off the loop (its code by
                         adapters/environment.py project_code, NeedSources: the connections it uses, hooks.project_code
                         for the canvases' widgets) and what is missing installed in ONE install (server/environments.py
                         install, each output line heard), the `project_installs` notice whole each time, what was
                         installed added to requirements.txt, a failure kept with Try again, `restart` when a session
                         runs (the bar's Restart, asked); check, run (the agent's on Allow): `project_installs`;
                         and again as its code is saved (heard: a file_changed of its .py, .ipynb or requirements.txt,
                         settled 2 s; the owner, 2026-11-24)
    workbench_window.py  the agent's workbench_window: a palette command run in the Workbench window
    intellisense.py      the editors' intelligence: complete, signature, hover, lint (Jedi in the kernel or
                         a Script over the project; the app's names; Ruff or pyflakes where there; a worker
                         thread, a one-second budget, superseded requests skipped); what each editor shows,
                         for the agent (workbench_complete, workbench_signature, workbench_problems)
    modes.py             project modes: the open project's type (.sab/project.json) to its mode (canvases,
                         families, languages, cell kinds, tool group, export); GET /app/mode, app_mode; the rail's
                         areas the on extensions add (GET /app/areas: their RAIL, the footer's mark route, `when`
                         and `shown` by hooks.area_state, an `action` such as Connect to releases)
    navigation.py        app_navigate: a window sent Home, Back, Forward or to a view (the page moves itself; a
                         built-in feature's area by its id or name, x-<area>, always);
                         the rail's names switch (GET/PUT /rail, rail.json, rail_changed; app_rail)
    lineage.py           a lineage with each step's value: from the kernel, a playing page, the grid
    script_ide.py        the Scripts IDE: its tree (the project's code, the library's, Generated), go to definition,
                         references and rename over the project's modules (the editors' one Jedi world), search
                         and replace, Format (Ruff in the script's Python), Fine-tune as a script; each write said
                         (rename, replace, duplicate and delete in the change log too)
                         ; New file (new_file_options: the types, the base's and the open project's type's own,
                         and the project's folders; new_file: a named file with its type's starter, in the open
                         project or, with none open, the folder named; a project type's own by its extension's
                         maker; never over a file that is there; check: only where it would go; GET and POST
                         /scripts/files/new; `workbench_file` new, types)
    text_documents.py    text documents (Workbench.text): markdown (a text's or a file's blocks; one replaced,
                         added or its task ticked; a path alone saves the file: `workbench_file` blocks,
                         edit_block), picture (a picture beside a document, pictures only), export_picture (a
                         diagram's drawing saved beside its file as .svg or .png)
    sql_files.py         a .sql file's run (the statement as the open table named after the file, through
                         datasets.build_from_query or connection_swap.new_query: no SQL runner of its own; a
                         failure's line) and Edit in Scripts (a query's table as scripts/<table>.sql, made once)
    m_files.py           a Power Query file's run (PowerQueryFiles, held by SqlFiles as `power_query`): the file
                         compiled with duckpq.compile and each key it asks for resolved the app's way (a
                         database source: its saved connection and columns; a native query run on it; a file
                         through the app's readers; a ${NAME}; a probe), then each query's SQL built through
                         datasets.build_from_query; problems (nothing read), sql, for_table, export, import_new
                         (New file's maker: Import Power BI queries…), reopen (a project's table run again)
    workbook_queries.py  workbook queries (WorkbookQueries, held by the Power Query service as `workbooks`): open_new
                         (New file's maker: a workbook's queries as one linked .pq), link (what the tab shows; the
                         first look remembers the queries' hash), preview (a save's dry run), save (the .pq, then
                         only the Data Mashup; the lock, the conflict, the one backup, what was made read back
                         before it is written; the agent's outside the open project on Allow; a workbook with no
                         Power Query: WorkbookNeedsPowerQuery, 409 `needs_add`, until `add` is true), reload; table_path
                         (the linked workbook, for a run's Excel.CurrentWorkbook())
    debugger.py          the Scripts page's debugger: a session per kernel over the kernel's own debugpy (the
                         Jupyter debug protocol), the run and the events' watcher, steps, variables, evaluate,
                         stop; `debug_state` notices
    code_files.py        code files that update themselves everywhere: `file_changed` {path, hash, by} on the app's
                         writes (touched) and on a look every few seconds at the project's and library's .py and
                         .ipynb (off the loop); its listeners (a made file saved by hand: project_scope.saw)
    script_runs.py       a script's run settings (run_settings.json): Run file's arguments, the Environment's variables
                         (memory only)
    beta_log.py          beta mode (beta.json, SWISSARMYBENCH_BETA wins), the log's events, notes, export, clear
    updates.py           the update check (start, every 30 minutes; the switch), Update to X (asks only when
                         work would be lost; the agent's waits for Allow); its whats_new
    whats_new.py         What's New: the releases to show (a brand new install records its version, opens nothing),
                         seen (the window closed: the user's own, 403 for the agent), show (`whats_new_open`)
    lifecycle.py         the server's life: the windows counted, the clients' requests (from the guard), the stop
                         (an open project saved first, or held), the desktop app's closed
    desktop.py           desktop_status and desktop_open: the app's windows, a page opened in one
    file_watch.py        a table read from a file, watched (a stat every few seconds, off the loop): Changed on
                         disk said once (`file_changed`), Not now; Reload is datasets.py's (steps kept)
    extensions.py        the My extensions page: the cards; a built-in feature's Install or Remove refused in one
                         sentence; a folder extension with no restart: Install (its missing packages, then Load
                         again: its routes mounted), Remove (to the trash, asked first), Show its folder (the
                         user's only), New extension (the agent's on Allow; written, loaded, mounted)
    claude.py            Launch Claude: what was found, the user's choices, the folder written, the terminal or
                         Desktop started (Desktop's config asked once); the agent reads only
    context_md.py        context.md kept current: gathered from the services, looked at after a notice (every
                         2 s), written once a change settled; what the agent last read (launch, prompt,
                         app_context) and the sections changed since; SEAM for APIs and Structures
    project_outline.py   the outline gathered (build) and written as ARCHITECTURE.md at the project's top, only
                         when its bytes change (write; one edited by hand since the app wrote it is kept and
                         said, `replace` takes the new one; .sab/outline.json its hash); seams: UsedTables.used(project) (the tables the project
                         uses) and Portability.verdict(connection) (default: "Not checked yet")
    project_summary.py   Home's summary gathered (GET /project/summary, `project_summary`): the project (type,
                         Local or Shared, unsaved, Autosave), its Python, tables, documents, the connections it
                         uses (ProjectUse), the Session's last entries, its deliverable; one answer, one call
    table_cells.py       every open table as its read-only cell's text (the grid's steps as one DuckDB
                         query); a document's Tables group arranged; where each table came from; a table as
                         Arrow for a kernel's DuckDB SQL naming it (view); the Environment's tables as a source
                         of the adapter (adapter_tables, adapter_read: a plan over a grid's view, or over the
                         table as it is when no grid shows it: a table is shared at once, never opened first)
    hooks.py             what an extension hands the base's services once built (late binding): the documents
                         the Workbench windows hold, a canvas, what stops with a kernel or a window, an app's
                         own file, the cells shown live, a new project's app; a project's dataset connection
                         names resolving through its own setting (dataset_aliases: connection tables' DuckDB SQL and
                         a kernel's %%dax cell, GET /connections/sql/alias), api_uses (the canvases' endpoint
                         uses), query_hints (an app registration's COUNTROWS tables), area_state (each built-in rail
                         area's shown and action), github_login (the Collaboration name); each a plain default with
                         none on. Seams, the other way: what the base offers an extension, typed (the project's
                         folder, opened and saved listeners, live listeners, variable names, connection tables,
                         the local API, the actions, the shared ports, one small Protocol per base service an
                         extension calls); an extension's routes and stop get Seams, never Services
                         (tests/test_extension_layers.py); its own services go in seams.extension[id]
    data_export.py       data.ipynb -> data.py (New project, Export data.py, the Streamlit extension's Save as)
    projects.py          projects: a new one, the files the Workbench opens, Export data.py
    sab_projects.py      a project is a folder: new (scaffolded in the projects folder or where named, opened,
                         .sab/ written), open (a folder; a plain one made a project on request; each table
                         read again with its steps; Analyze's board, model, layout), save (.sab/, only changed
                         bytes; rows only on a tick, the agent's on the user's Allow), autosave (on by default,
                         once a change settles), Copy project to, close,
                         the recent list, a table's fix; unsaved changes worked out, not tracked; each open,
                         new and close points the dashboards at the project (scope); an older project's own
                         blades into the library as it opens (adopt)
    project_explorer.py  the Project Explorer: the cards (the local and shared projects folders' and every one
                         opened; each Local or Shared), sort and custom order (projects.json), both projects
                         folders (the agent's on Allow), Share (on Allow) and Make a local copy, rename,
                         remove from the list, locate; Show in folder and Delete (to the trash, on its typed
                         name) the user's only
    sharing.py           Share…: status, install, sign in (the user's only), start (the target's port, a tunnel with the
                         tenant's access read back, the port, host, the link), stop; ends with the app (app_stopped)
                         and the server (stop_all); share_start and share_stop audited (the app, never the link)
    team.py              Settings' Team box, a team folder only (2026-11-29): status, join, start, leave (the
                         folders pointed and put back, team.json), show, the look every 10 s (offline: the last read
                         copy, frozen), find and cancel (the agent's on Allow); a repository refused in one sentence;
                         put_away (an older GitHub team at the next start: the folders back, nothing deleted, said
                         once)
    project_guard.py     the guard: the look (the first one takes every file; every 5 s; `project_guard` when what is
                         outside changed), status, keep, restore (another project's on Allow), diff; keeps and held
                         (another feature's many writes: a rebase), pinned and unpin (a rebase's versions until
                         the next release)
    presence.py          who is here: the tick (this app's file every 30 s, the others read, stale ones cleaned,
                         `presence`), wrote (the app's saves), saved_by, others_in (Releases' rebase), status, stop
    library.py           the library: info, Settings' Library folder (the agent's on Allow), the notices said
                         once, an older project's blades taken in (the same skipped, `<name> from <project>`)
    shared_catalog.py    the shared catalog kept on the events (saved, listed, relationships, a project's usage),
                         pruned, the folder looked at for a pull's change (catalog_changed), a bad file left alone;
                         the listing, one table, the ERD's model, the Explorer's tables
    library_setup.py     Set up this computer: the vaults checked in child processes, the checklist, Move to
                         a vault; SharedProjects: each shared project's connections not working here, and one
                         opened that only works here said once
    vault_names.py       a key vault's names kept as they are read (the form, Set up this computer, a kernel's
                         load), written only when they change; given as its variables (the Settings and secrets tab, the ${ list,
                         context.md, the checklist, a kernel's names); read again once the first window is open
                         (child processes, a few at once, never one that signs in with a window; a failure keeps
                         them: "Names from <time>: Read again"); a deleted or renamed vault's file follows
    project_scope.py     the open project's documents, and import: documents from another project folder or a
                         loose file into the project; an older project's connections and blades
                         into the library (services/library.py's take); ProjectUse: what the project uses, one
                         answer (its tables and documents, the connections it uses and where, a folder's named
                         connections), given its ports (UseSources)
    app_registrations.py the library's app registrations: list, add, remove, the access report (Test, Check again;
                         never on a timer; audited: Power BI, and each Microsoft connection signing in with it), a
                         connection's Access section
    inbox.py             what the user sends their agent (Send to the agent): memory only, read by the
                         prompt hook (client/context_hook.py) and the agent_inbox tool; review: a document's review
                         comments as one item (the user's only: 403 for the agent), the secrets this computer
                         knows (Variables.secret_values) masked first
    relationships.py     the Key Finder, compares, the current model and its library
    relationship_scope.py the tables the open project uses (open, its own, named in its documents' code):
                         what the ERD and the Relationships window draw by default (scope project or all)
    tieout.py            the tie-out report on a compare's two grids
    processes.py         Python sessions offering tables: the registry and the Open list
    snapshots.py         a PNG of the page, drawn by the page (app_snapshot); nothing is kept
    pop_outs.py          which window holds each popped-out page or table (PopOuts, made by Navigation: memory
                         only): the windows as their sockets open and close, pop (the asking page opens the window;
                         the agent's by the main window last in front; twice: the window there is to the front),
                         heard (a popped-out window's key and where it is now), reattach (front: the main window
                         goes there), show, front (a link out), the waits (a reload, a window that never
                         connects); every change told to every window (`pop_outs`)
    screen.py            what each window shows, kept (Screens): opened (a window's socket connected: known, not
                         reported yet), heard and report (its report read into the shape; the stamp moves only
                         when it changed), closed (dropped), read (every window in brief, the focused one first,
                         or one in full by id, `focused` or kind); memory only, no page asked, never written

  adapters/              the driven edge: DuckDB, Arrow, files, the vault, websockets
    adapter.py       THE adapter (Plans/adapter.plan.md), one file the app, the API's process (as `adapter`)
                         and an export share, standard library + duckdb + pyarrow only: tables(source),
                         read(source, table, plan) -> (Arrow batches, Folded), query(source, sql, params) (its own
                         SQL: joins, CTEs; a write's count), write(source, table, batches, key, mode: insert,
                         update, merge, delete, truncate) -> Counts, write_all(source, writes) (several writes
                         in one transaction, all or none, each one's counts; Trino, OData, Rows, Files and Excel
                         refuse two in one sentence), planned() (a write's dry run by reads),
                         table(name) and refresh(name) (a table is the data, a grid its view); Connection (what
                         API.py's connection(name) gives, here and exported: tables, columns, read, query, write,
                         write_all, planned);
                         source_from(client) (a connection's own client or a file's path in its backend; what
                         the client says it is first, its sab_source: SAB_SOURCES, else its methods);
                         catalog_rows (tables as a listing's rows, descriptions too), listed(source) (a database's
                         whole catalog as its starter lists it: Dialect.listing and listing_shape); the Plan
                         (columns, filters (contains: in any case, literal), sort, limit, offset, group, periods
                         (a date's year, quarter, month, week or day in each dialect's own SQL: period_sql), totals;
                         its values' types kept through JSON: to_json(typed=True), plan_from; what a source cannot
                         fold done by DuckDB over the stream, only the columns it needs read);
                         from_json (pages to Arrow with given types); sources DuckDB (a file, a connection, the
                         sandbox's gated cursor, the app's session as it is), Remote (the sandbox through
                         /sandbox/data/<key>/tables|read|query|write|write_all, a kernel's open tables), Sql
                         (any DB-API connection; DIALECTS as data: quote, marks, LIMIT/OFFSET/FETCH, catalog; the
                         plan folded, writes in one transaction; SQL Server's and Azure SQL's writes their own
                         section: staged in the target's types from sys.columns, MERGE WITH (HOLDLOCK), TRUNCATE,
                         identity_insert, passing errors run again whole on a fresh connection (reopen); Trino's
                         row batches without a transaction, NO_TRANSACTION said, a truncate with rows refused),
                         statements() (what a write runs, for a dry run's report), OData (Dataverse's Web API; writes in $batch
                         change sets, choice labels, keys, 429), Rows (the lakes and SharePoint by their own read
                         and writes: Delta, a file, a list's Graph calls), Files (a file connection's CSV, Parquet,
                         JSON: COPY's options, a format, a partitioned folder); arrow_of (rows of any shape), a SQL
                         write's Batch beside the driver's error (batch_of); to_json and to_ipc (an endpoint's
                         Arrow answer); observe(hook) (each read's, query's and write's facts as it ends, for the
                         statistics; no hook, nothing wrapped); Trino's replace one CREATE OR REPLACE TABLE ... AS
                         (Iceberg); Excel (a workbook, a path or its bytes: its sheets and named tables
                         listed, read as Arrow by one set of type rules with columns and a limit folded,
                         rows written into a sheet by insert or truncate, the other sheets kept, the file
                         replaced safely; openpyxl imported only when a workbook is used, missing said in
                         one sentence; header_names, typed, sheet_value: the same answers as
                         sab_excel.cell_value, tests/test_cell_value_copies.py); schemas(source) and listed(source, schema): a
                         catalog a schema at a time, each dialect's queries as data (by_schema). Version 1.11.0. One file; it
                         only grows (design principle 12b); no function over 80 lines, and one generous
                         ceiling (6,000 lines) that is the owner's to raise (tests/test_architecture.py)
    api_adapter.py       THE API adapter (Plans/api-adapter.plan.md; 12b), one file the app, the API's process and an
                         export share (`api_adapter`), standard library only: actions(spec) (OpenAPI 3.x, Swagger
                         2.0), run(action, inputs) -> one envelope (inputs checked first; http() or from_client()
                         sign-in; 429 and passing retries; format, envelope, paging and types detected; drift against
                         the known shape: added, missing, retyped, moved, a rename offered once; facts and observe()
                         for the statistics), keep() and text() (an endpoint's shape, types only, byte-stable),
                         learn() (the widgets' contract), discover() (read-only probe, the mapping, master and detail
                         pairs), table(answer) (records through adapter). Version 1.0.2. One file; it only
                         grows; no function over 80 lines; its ceiling 3,000 lines, the owner's to raise
    call_stats.py        the open project's .sab/stats.json read, and written atomically only when it changes
    history.py           the history's edge: its records as Arrow tables (table), and Meaning: the small model
                         fetched once (minishlab/potion-base-8M at its pinned revision, into the state folder's
                         models/; SWISSARMYBENCH_MEANING_MODEL off or standin in the tests), each record's vector
                         kept in models/vectors/<project>.npz (by its text's hash; another model: made again),
                         numpy's cosine; LineCache (each project's line maps, models/lines/<project>.json)
    collaboration.py     .sab/collaboration/'s files (read, written atomically only when the bytes change, stamped for
                         the look) and the project's objects as `@` finds them and a reference checks them (there or
                         gone, at which line)
    pins.py              a pinned file's text and time, project.json's `pins` as on disk now
    query_history.py     the open project's .sab/queries/ (a file a run, written whole), a script's fingerprint, when
                         a file, a folder or a Delta table last changed
    m_files.py           a Power BI dataset's queries read from its file: a .pbit's DataModelSchema, a .pbip's
                         TMDL or model.bim, a .pbix's own schema part else pbixray's frames (imported only here)
    workbook_queries.py  a workbook's file for its Power Query: its bytes read, Excel's owner file looked for, the one
                         backup copy, the new bytes written whole or not at all
    atomic_files.py      write_atomic (a unique temporary file beside it, fsync, one replace; the mode given or
                         the file's own; if_changed), replacing (the same for a writer that needs a path: a
                         zip), JsonFile (a small JSON state file; state_files.py, desktop.py, updates.py) and
                         TextFolder (one of the library's folders of small text files: shared_catalog.py's
                         and vault_names.py's read and write); WATCHERS (told of every write before and after:
                         the project guard; remove_file: a file the app takes away, its last bytes kept and let go) and FROZEN (folders every write is refused in, with their sentence: a
                         team folder that does not answer, and its last read copy)
    database.py          the locked DuckDB, the priority worker pool, DuckDB's own SQL grammar
    datasets.py          the dataset store and its limits; Arrow, CSV, Parquet, JSON loaders; a workbook's sheet
                         or named table through the adapter's Excel (its header and type rules the delimited
                         and JSON loaders' too); load_adapted (a file connection's file through the adapter's
                         Files: DuckDB's types)
    views.py             the view cache and windows; Adapted (the engine's cursor: every grid query's execute is
                         adapter.query over the app's session, its values as DuckDB's fetch gives them)
    catalogs.py          loaded catalogs: tree queries and search in the locked DuckDB
    found_connections.py Find connections on this computer: each tool's files found per system (a stand-in home and
                         system for tests: SWISSARMYBENCH_FIND_HOME, _FIND_SYSTEM), the registry read through a
                         seam (named values only; winreg on Windows), pgAdmin's database read-only, the hint walk
    blades.py            saved blades (the library's connections/, vaults/, blades/<name>.blade.py: one portable
                         file each, written only when its text changes), blade folders (.blade.py files found
                         by their header), an API's blades in apis/<name>/, favourites (the save rules asked of
                         domain/blade_tables.py); BladeSecrets, the keyring half (blade/<name>/<secret>: get,
                         has, set, delete, a rename's move, copy, status, values)
    shared_catalog.py    the catalog/ folder's files: stamps, read, written atomically only when the bytes change
    vault_names.py       local/vault-names/'s files: read, written atomically only when the bytes change, removed
    app_registrations.py app-registrations/ (a file each, its .access.json beside it) and the access report's
                         read-only calls (Microsoft's sign-in, Power BI's groups, datasets, one COUNTROWS; MicrosoftProbe:
                         Azure SQL by mssql-python with the token, Dataverse's WhoAmI and roles, Graph's site, lists
                         and libraries, a lake path's listing)
    team.py              a team folder and this library as files: hashes, copy, the layout written, show; a
                         team folder: answers (2 s at most, in a thread), its marker, names, projects, the last read
                         copy (only what moved), freeze and thaw
    team_scan.py         Find team folders on this computer (TeamFinder: GetDriveTypeW, the registry's MountPoint,
                         /proc/mounts; SWISSARMYBENCH_FIND_HOME and _SYSTEM: a stand-in computer for tests)
    project_guard.py     the guard's files (GuardFiles: the walk by os.scandir, a file hashed only when its size or
                         time moved; .sab/guard/'s files, each read again only when it moved, an older guard.json
                         converted once; the versions, pinning and unpin; the atomic writes' watcher, which also
                         tells `listeners` each write's bytes before and after: the project's history)
    presence.py          .sab/presence/'s files (listed, read, this app's written and removed)
    scaffold.py          the project scaffold's made files read, written atomically (only changed bytes), removed
    sandbox.py           a project's sandbox file (move_old: an older .sab/sandbox/ copied to sandbox/, checked file
                         by file, then removed; gitignore: the top's `sandbox/` line; drop_all: Remove the sandbox):
                         DuckDB with external access off, one lock, the baseline and the
                         checkpoints as whole-file copies (Reset is one copy; one table from the baseline read
                         alone), sandbox.json; a read's rest as Arrow (query_paged), keys (set_key: the file and
                         its baseline), definitions (define, kind_of); the adapter's source (source(), arrow, read, write_arrow)
    api_export.py        a local sandbox API's export folder (ExportFolder): written only when bytes change, read
                         back, a stale file removed, the sandbox's copy
    local_api.py         API.py's file (LocalApiFiles): read, written atomically, its stamp
    tunnels.py           devtunnel's file: the download (HTTPS from Microsoft's store only, 200 MB at most), its
                         Content-MD5 checked, the signature check handed in, kept by one replace; the stand-in
                         (SWISSARMYBENCH_DEVTUNNEL_STANDIN: tests/devtunnel_standin.py)
    library.py           the library folder: where (library.json), README.md and .gitignore on first write,
                         counts, the one-time move of this computer's older stores (a dated backup), an older
                         project's .sab/blades read and dropped from its working folder
    blade_run.py         run a blade, its catalog command, a vault, in this Python (standard library
                         only: sab.blade uses it too); which packages this Python has
    codegen.py           runs copied code and compares it with the grid
    export.py            CSV and Parquet writers; Excel through sab_excel.build with no design (openpyxl only;
                         xlsxwriter went 2026-11-22); the export folder
    state_files.py       the audit log, saved dashboards and themes, the connection file, the model library
    beta_log.py          the beta log's files: a writer thread, rotation (7 days, 20 MB), pictures, the zip
    connection_colours.py colours.toml (the library's), written only when it changes
    claude.py            Launch Claude's files: claude/<project>/ (its context.md atomically, only when changed),
                         claude.json, a Desktop config (backup first)
    updates.py           the release list's one GET, update.json, the helper's notes; WhatsNewFiles (WHATSNEW.md,
                         whats_new.json)
    desktop.py           the desktop app's channel (127.0.0.1, a key, one JSON line each way), desktop.json, its
                         windows.json
    extensions.py        built_in() (each built-in feature as its module declares it: id, name, what it adds, its
                         panel's route); FolderExtensions (the library's folders as cards, New extension's folder
                         written, Remove's system trash, Show its folder's file manager, Load again)
    projects.py          a project's folder: made, listed, its own files read and written, zipped
    sab_files.py         a project folder's .sab/ files (written atomically, only when their bytes change),
                         the scaffold's Git files, its documents listed, Copy project to;
                         recent_projects.json (folders)
    project_explorer.py  projects.json, the projects folder scanned, a project's facts (.git/HEAD read as text,
                         never git run), Show in folder (the file manager), the system's trash, a rename
    apis.py              Add API: the OpenAPI document read (a file, an address; YAML with PyYAML), API_<name>.py written
    structure_files.py   Structures' files (read, written whole), YAML by PyYAML (else the missing-package
                         answer), records as an Arrow table for Open as grid
    environment.py       the Environment's files: the project's Python (its .venv, else the app's own) and its
                         libraries read from site-packages' metadata (nothing runs), requirements.txt (atomic, only
                         when its bytes change), the package index's newest versions (one GET a library, only when
                         the Libraries tab opens or the user asks; SWISSARMYBENCH_PACKAGE_INDEX), a structure's file
                         removed; requires (each library with what it says it needs: a notebook's older environment)
    variables.py         the settings and secrets' files (the library's variables.toml, shareable; local/variables.toml,
                         this computer's), the keyring (`variable/<NAME>`), the server's own environment
    live_updates.py      the pages' and VS Code windows' sockets (the app's windows counted for the server's life)
    folders.py           a folder's contents for the page's own picker (hidden ones on request), its places (Home,
                         Desktop, Documents, Downloads), New folder
    code_files.py        a code file's stamp and hash, a folder's code files (hidden folders, caches, environments out;
                         the open project's structure files too: a structure's tab follows them)
    script_ide.py        Jedi's go to definition, references and rename (ScriptCode), a file read and written
                         atomically, Ruff's format on stdin
    workbench.py         the Workbench's files (saved on the user's click), recent files, each document's Python
    intellisense.py      Jedi's Project and Environment per folder and Python, the project's modules read,
                         pyflakes, Ruff in the document's Python (on stdin; never installed by itself), DuckDB's parser

  server/                the HTTP door, and everything that starts a process
    app.py               asks bootstrap for the services, mounts the routes behind the guard
    http.py              reading requests, shaping answers, each error as its status in the one refusal shape
                         (domain/refusals.py; refusal(), error_as(); UTF-8; the guard, an unknown address and a
                         method not taken answer it too; cli/api.py reads a words-only one as its words); the
                         handler wrappers: with_body, with_actor, answered, json_lines (a run streamed as JSON
                         lines); guarded (app.py): every route's handler under safely once, no route its own
    routes_*.py          one per feature: read the request, call the use case, shape the answer
                         (history, datasets, grids, analysis, analyze, regression, timeseries, tieout, agent, cards, catalog, blades, relationships,
                         processes, snapshots, connections, apis, folders, workbench, table_cells, lineage,
                         projects, project_scope, project_outline, project_summary, navigation, script_runs, session_log,
                         structures, api_explorer, intellisense, sab_projects, project_explorer,
                         connection_swap, variables, connection_colours, connection_tables, connection_slots, sandbox, scaffold, local_api,
                         explorer, library, project_python,
                         shared_catalog, team, found_connections, script_ide, sql_files, debugger, sharing, actions,
                         call_stats, changes, collaboration, screen, pop_outs, project_guard, presence,
                         query_history, annotations: the annotations and Home's pins). Every route serves
                         the agent too (the golden rule) but answering approvals, /blades/{name}/python and a
                         project's Show in folder and Delete. routes_pop_outs.py: /pop-outs (app_navigate's pop). routes_screen.py: GET /screen and /screen/{window}
                         (app_screen); the windows report over their live socket (/ws, app.py), never by a route
    security.py          the guard: 127.0.0.1, the token, Host and Origin; each request told to the server's life
    beta_requests.py     the beta log at the door: slow requests by route pattern, errors with their route
    lifecycle.py, launcher.py, __main__.py   ports, single instance, clean exit; `swissarmybench`
                         (the app; open [folder] [--browser], start [--background] [--no-window], stop,
                         status, icon <file>; tray and autostart said gone)
    desktop.py           the desktop app from outside (no Qt): can it run, open a page in it (started when none
                         runs; else the browser), its status, `swissarmybench app`'s process (one at a time); a
                         grid nothing shows (show: the running server's fallback), a file opened with the app
                         (hand_file over the channel; file_page: what the server is asked, the page shown), the
                         app's quit (`swissarmybench stop`)
    desktop_shell.py     the desktop app (PySide6): windows, the persistent profile, window.open, outside links to
                         the browser, downloads, Print to PDF (afterprint once the PDF is written), permissions,
                         keys (the page's first), Open in browser, a file handed over the channel or dropped on a
                         window (its real path), the channel's quit, the server it starts (off the window
                         thread; Starting… meanwhile) and tells when its last window closed
    updater.py           Update to X's helper: a copy run by the base Python once the app stopped, it
                         installs with uv (the user's own packages kept, `--with`), checks the version, starts
                         the app, or the old one and a note
    routes_updates.py    the update check, its switch, Update to X; /whats-new, /whats-new/seen, /whats-new/open
    routes_lifecycle.py  GET /lifecycle (app_lifecycle), POST /lifecycle/closed (the app's)
    routes_desktop.py    GET /desktop, POST /desktop/open (desktop_status, desktop_open)
    routes_claude.py     Launch Claude (GET for the agent too; PUT and the launch the user's only)
    tunnels.py           devtunnel run: Windows' Authenticode and macOS' codesign checks, a command's words, `host` and
                         `user login` as running processes (their lines as they come)
    dialog_runner.py     the system's file dialog in a short-lived child process: one at a time, ten minutes at
                         most, the start folder the nearest that is there; GET /dialogs says whether one opens
    claude_finder.py     finding Claude on each system (registry, PowerShell, mdfind, .desktop files) and
                         starting it detached; SWISSARMYBENCH_CLAUDE_STANDIN's stand-in for tests
    blade_runner.py      Refresh/Test in a child process; Warm (a connection's catalog worker, mode "serve": one JSON
                         line in, one out: its schemas, one schema, the whole); the blade IDE's Run (run_streaming: prints streamed,
                         the result a table or a value, a failure as the error panel's detail); installing packages;
                         install_missing: what a run's code (and its vaults') imports that the app's Python lacks,
                         installed before it runs (BladeRuns.ready: the user's runs; the agent's stays Install now on
                         Allow; SWISSARMYBENCH_AUTO_INSTALL=off in the tests; the owner, 2026-11-24)
    kernels.py           the Workbench's IPython kernels (jupyter_client): run, complete, inspect, interrupt
    environments.py      making a loose notebook's environment and a project's `.venv` (make_venv: uv, else venv
                         and pip; its own .gitignore inside it); the client lent to kernels
    api_runtime.py       sab_api, what API.py imports (standard library; copied into each export): endpoint,
                         connection (use_clients; else the adapter's Connection), records (Arrow or a cursor),
                         ApiError, handle (one request: every target calls it; the most literal path answers:
                         /orders/search before /orders/{key}); download (rows as a CSV file or an Excel workbook
                         to save, written with the standard library);
                         the body checked against its model first (checked: 422 naming the field)
    api_host.py          a local sandbox API hosted (`python -I`): the app's client functions taken over first,
                         Starlette on 127.0.0.1, its key, the request log (a refusal's words and API.py line; the
                         line as a header of this host only), any other path the API's own 404; api_runs.py starts
                         and stops it and reads what it prints to the end (the last lines: Output)
    streamlit_proxy.py   live pages passed through this server under their own secret (their websockets too),
                         so a page's frame policy stays `frame-src 'self'`: the Streamlit extension's apps and
                         the Power Apps extension's dev server mount it with their own prefix
    blade_templates.py   the 40 starter blades (3 analyses; a Power BI workspace: code that signs in, lists
                         its datasets and sends DAX to one, each dataset shaped like a database connection)

  starters/              the built-in starter pack (90 read-only .blade.py: Power BI, Dataverse, SharePoint, Excel (three:
                         Read a workbook by the adapter, Make a workbook and Fill a template by sab_excel; the
                         twelve cell-level ones went 2026-11-22, each old name answering with one line for one
                         release: domain/blade_templates.py GONE_STARTERS), Files,
                         DAX, HTML, Markdown, Write; the Streamlit extension brings its 52), listed apart, found by name, Copy as your own (tests/test_starters*.py);
                         Write: 16 functions (write_to_*: one public typed function a target, for functions.py) and
                         17 calls (a cell's text: the call only, dry_run=True; one a target, its mode a placeholder;
                         each points at sab.write); every function writes only through the adapter (the Excel
                         sheet through its Excel source)
  client/push_client.py  push(), ensure_server()
  client/writes.py       the Write starters' shared part: the rows staged in a DuckDB of their own, the dry run's
                         plan and the write's counts (Write), files (FileWrite: beside the target, then replaced);
                         write_sql.py each database's quoting, marks, values, types and checks (SqlWrite;
                         SqlServerWrite: the columns from the adapter's sys.columns read, computed and identity
                         columns, triggers, keys defaulting to the primary key; its write the adapter's; a copy of
                         an old starter that still runs its own statements (each_batch, transaction, SQL Server's
                         stage, merge...) refused in one line: GONE_METHODS); by_adapter (the Dataverse, SharePoint list, Delta and lake file
                         starters: the dry run the adapter's planned(), then its write; SqlWrite.by_adapter (the
                         adapter's statements and notes said; SQL Server and Trino count in a dry run only) and
                         FileWrite.by_adapter the SQL databases' and files'); write (sab.write: any connection, rows
                         of any shape or an open table's name, the adapter's five modes) and write_with (the
                         agent's connections_write runs it in a child process). Standard library only (the adapter
                         imported when a write runs)
  client/blades_client.py sab.load (a catalog), sab.blade (run a saved blade here), sab.blades, sab.read (a
                         table by a Python connection's own Read a table box), sab.table (an open table as its grid
                         shows it, through the adapter: Arrow, a plan folded by the app)
  client/api_client.py   sab.api(): the project's local sandbox API through the app (get, post, put, patch, delete);
                         sab.run(api, action, inputs): any API's action through api_adapter (POST /actions/run), its
                         envelope; sab.records(answer): its records as Arrow (api_adapter.table)
  client/connection_slot.py a Workbench kernel's query in one of its connection's slots (acquire, wait with its
                         place shown, renew, release); no gate outside a kernel or with no app
  client/connection_use.py a Workbench kernel's fire-and-forget count of a connection's call (a query, a read,
                         a connect) for the Connections page (nothing outside a Workbench kernel)
  client/structures_client.py sab.structure (a saved structure's value), sab.structure_table (its records as a
                         DataFrame), sab.show_structure (a dict or list as a Structures tab)
  client/completion.py   Tab completion of catalog names inside SQL in Jupyter and IPython (sab.complete)
  client/kernel_variables.py the kernel's variables read inside the kernel (snapshot(): each variable the user's
                         code made with its type, size and a short preview; the connections and blades by their
                         names in code; the environment variables vaults and secrets use, by name only; a value
                         never read whole, a secret's never leaves the kernel). Standard library only
  client/kernel_values.py what the kernel-side helpers share: a value's type name, is it a table, the user's
                         namespace (lineage_values.py keeps its own: a live page carries it as a file)
  client/kernel_errors.py the last error taken apart in the kernel (frames, columns, stack_data's values, facts)
  client/kernel_intel.py Jedi's answers (the member list, signatures, hovers): its Interpreter over a kernel's
                         namespace, asked in the kernel; its Script the server runs where no kernel has
  client/sql_cell.py     %%sql <connection> cells in Jupyter and IPython, sab.sql: a database in its own SQL,
                         files (CSV, a workbook's sheets through the adapter's Excel, folders), DataFrames and the tables open in Grids (their
                         views, read when named) in DuckDB; %%dax
                         <connection>/<dataset> cells and sab.dax: DAX on one dataset of a Power BI workspace
  client/visualizations_client.py a figure, picture, table or text as a card on the Analyze board
                         (duck-typed); sab.visualizations and sab.sandbox, the old names, one release
  client/analyze_client.py sab.analyze: callable for a card; .<analysis>(df or an open table's name), .check,
                         .contract, .contracts, .sample: the page's contracts and checker, stats' functions
  client/watcher.py      a Python session's tables for the Open list (and, for the Environment, each variable's
                         name, type and size, never a value; after each cell runs, IPython's post-run hook, it looks
                         at once); an open one follows its variable
                         (never a table cell's own result: the grid would apply its steps twice)
  client/lineage_values.py  a value summarised for a lineage card (a table's shape and first rows), in the
                         kernel, and as sab_lineage.py beside a playing page (it notes each block's values)
  client/standalone.py   connections and blades without the app; a notebook run headless
  client/table_cells.py  a table's read-only cell run in the kernel (%%sab_table, %sab_run): it starts
                         from the original its maker made (a reference, never a copy), so a second run
                         changes nothing
  client/html_cells.py   an HTML cell's names read in the kernel (%%sab_html): tables, figures and values
                         told by their shape; the marks that say a variable changed
  cli/                   the agent command layer: commands.py (the one registry of every page action,
                         named by app area: tabs_, table_, column_, cell_, steps_...; the help commands, AREAS,
                         the order and the dispatcher, a ceiling that only shrinks), commands_<area>.py (each
                         area's commands, 2026-11-22), command_kit.py (Arg, Command, the registrar, the shared
                         helpers; re-exported by commands.py), api.py (HTTP + event socket as the
                         agent), main.py (the `sab` terminal command; `sab pack new` runs here, no server)
  mcp/index.md, guide/   the agent's index (read first: the resource swissarmybench://index, and `guide` with no
                         arguments) and the guide's topics (swissarmybench://guide/<topic>, guide(topic=...))
  mcp/server.py          the stdio MCP server: one typed tool per command, generated from the registry (473, their list under 100,000 characters: the base's 379 and every built-in feature's).
                         It holds no logic; add a command in cli/commands.py and it appears
blazor/                  THE front end (Blazor WebAssembly, .NET 10, Fluent UI; blazor/README.md has its layout, checks
                         and what each page does): SwissArmyBench.Web/ (Program.cs the composition root; Api/<Area>/
                         one record per server answer and each area's client, Generated/ by tools/generate_api.py;
                         State/ the shared services, each one Changed event; Navigation/ the rail's areas; Layout/
                         the shell, rail and status bar, Layout/Collaboration/ the Collaboration panel floating over
                         every page and its buddy icon in each window's top right corner (State/PageObjects: what the
                         page in front shows, set by each page); Layout/ScreenReporter with State/ScreenState and
                         interop/screen.js (what the window shows, told to the server for the agent's app_screen: a
                         page's Show and Touch, sent over the live socket only when it changed, four a second at
                         most); Components/ReviewComments (a document's annotations: the project's, read and written
                         through Api/Annotations, else the page's own), CodeEditor.Review, ReviewCommentBox,
                         AnnotationHover (who, when, what; Resolve, Delete…) and ReviewPanel (the Annotations bar)
                         with interop/codeEditor.js's comments layer, documents.js's marks in the rendered Markdown
                         and css/review.css; State/PinnedDocs with Pages/Home/PinnedDocuments (Home's cards) and
                         PinnedReader (a pinned document full screen);
                         Components/ the shared parts: ErrorNote, Busy, AppDialog,
                         Icon and IconSet, AgGrid, CodeEditor, FilePicker...; Pages/Workbench/Ide/ the ONE New file
                         dialog and its list; Pages/Workbench/Docs/ a text document's parts (TextFiles, the
                         PreviewToggle, MarkdownReader, DiagramPreview, FramePreview) with interop/documents.js;
                         Pages/<Area>/ every page, the
                         extensions' too: Canvas, Widgets, Scm, CodeApp, PowerBi, Accounting; wwwroot/ index.html,
                         css/ (tokens.css: every theme token), design.html: an HTML cell's walled-off frame);
                         SwissArmyBench.Web.Tests/ (xUnit v3 and bUnit); interop/ (one JavaScript file per widget,
                         bundled by interop/build.mjs into wwwroot/js/ from package.json's npm packages: AG Grid,
                         Monaco, Plotly, Vega, Mermaid, html-to-image); publish.py (the interop bundles, then
                         `dotnet publish`: blazor/publish/wwwroot, what /blazor/ serves in a checkout)
tests/                   unit + HTTP tests, golden/ (shared cases), e2e/blazor/ (THE browser tests: the Blazor
                         pages in Chromium via Playwright, a real server per module; e2e/blazor/conftest.py the
                         server, the browser, the waits' 15 s, no project left open; the two test apps played on
                         the Canvas), e2e/test_real_world.py (the owner's use cases by the agent's commands against
                         the test bed), live_server.py (a real server in
                         a thread on a socket already bound, stopped within a second or two),
                         desktop_drive.py (the desktop app really run under Qt off screen: windows, downloads,
                         Print to PDF, outside links, the server stopping with it; test_desktop_shell.py runs it),
                         copilot_standin.py (GitHub's Copilot Language Server stood in for: stdio LSP, a made-up
                         device flow and made-up suggestions),
                         test_architecture.py (the layers, the depth, the plain client; adapter.py's and
                         api_adapter.py's function cap), test_extension_layers.py (every built-in feature's package held to
                         the same layers; Accounting's flat layout declared file by file),
                         test_architecture_map.py (no import cycle while loading; docs/architecture-map.md current),
                         driver_check.py (stdlib only: every starter's code against its installed client: calls,
                         keywords, SQL Server's connection strings; test_connection_drivers.py runs it, again in
                         SWISSARMYBENCH_DRIVERS_PYTHON),
                         lake_standins.py (Entra, the ADLS Gen2 DFS API over a made-up lake, OneLake, and Graph
                         for a made-up SharePoint site, all on 127.0.0.1),
                         trino_standin.py (a Trino over HTTPS asking for a client certificate; made-up
                         keystores), powerbi_standin.py (Power BI and its sign-in stood in for on this computer: a
                         workspace of three made-up datasets), dataverse_standin.py (a Dataverse environment's
                         Web API, its metadata and its sign-ins: a made-up company's accounts, contacts and
                         opportunities), dataverse_tds_standin.py (its SQL endpoint at python-tds's seam: a
                         made-up SQLite file), sqlserver_standin.py (SQL Server at mssql-python's seam over
                         DuckDB, the rows kept: the adapter's T-SQL run there), test_sql_server_real.py (a real SQL Server when
                         SWISSARMYBENCH_SQLSERVER_TEST names one), orders_service.py (a made-up web service
                         on 127.0.0.1, for a Python connection), api_standins.py (Add API's made-up
                         orders service, every sign-in it takes stood in for), libraries_standin.py (uv and pip stood
                         in for, a made-up .venv (a project's own made too) and a made-up package index on
                         127.0.0.1: the Environment's Libraries tab, one Python per project), devtunnel_standin.py (Microsoft's
                         devtunnel stood in for: sign-in with a device code, tunnels, access, host's lines), github_standin.py (GitHub's REST
                         and Git Data APIs and the device flow over in-memory repositories of made-up files),
                         folder_extension_example/stockroom/ (a made-up folder extension, never shipped: a project
                         type with one deliverable, one route, one command; test_folder_extensions.py proves it)
tools/                   emoji_data.py (the Collaboration panel's emoji list, wwwroot/data/emoji.json, rebuilt from
                         Unicode's own emoji-test.txt with its version: `python tools/emoji_data.py`, `--check --from`);
                         architecture_map.py (standard library only: the components, their couplings and the
                         import cycles from the real imports, written to docs/architecture-map.md, byte-stable;
                         `python tools/architecture_map.py`, `--check`); screenshots.py; testbed/: the real-world test bed (testbed.py up|down:
                         PostgreSQL and MariaDB on ports of their own, made-up files; company.py, the made-up
                         company; standins.py, Power BI's Company model and Azure Key Vault) for
                         tests/e2e/test_real_world.py (the use cases by the agent's commands: 1a, 4a and 11a; 2
                         and 3 run its saved notebook headless and as an Azure Function would);
                         large_company.py, Larkfield Goods: a made-up retail business of 14 tables at three scales
                         (small 10k order lines, medium 1M, large 10M in about 30 s), DuckDB SQL over range() with
                         hash-based randomness, deterministic by seed, its deliberate problems in
                         data_quality_issues; Parquet (and --duckdb) to a folder outside the repository
                         (`python -m tools.testbed.large_company --scale large --out <folder>`)
plugin/                  the swissarmybench plugin: skills/swissarmybench-use (SKILL.md, guide), .mcp.json,
                         hooks/hooks.json (the prompt hook: what was sent to the agent, the table in front)
.claude-plugin/          marketplace.json: this repository is a Claude Code marketplace (plugin/)
examples/sample_store.py made-up nine-table store with a relationship answer key (test bed for autodetection)
examples/forms_recon/    the owner's first app POC as a test app, made by the app through the agent's commands: API.py
                         (forms with versions, entries stored long, a PIVOT column store, monthly reconciliations),
                         three canvas pages, widgets/api_bridge.widget.py (the project's own widget); its
                         pattern-shaped endpoints made by the wizard (a form picker's choices, a reconciliation's
                         runs, a run's counts by status, its results as a CSV file);
                         tests/e2e/blazor/test_forms_recon_app.py plays it; tests/stress/test_local_api_stress.py
                         (SWISSARMYBENCH_STRESS=1) loads it with Larkfield Goods; tests/test_sandbox_speed.py the fixes;
                         workbook.py (a month's reconciliations as a workbook beside the app, from the sandbox
                         through adapter.py and sab_excel.py: tests/test_workbook_deliverable.py)
build.py                 build the page (release) and the one wheel (the app's package and each built-in feature's);
                         transition_wheels: an empty wheel of each old extension's name, for an older install's update
installer/               install.sh and install.ps1 (uv, then the one wheel as a uv tool); build.py stamps the version
.github/workflows/       release.yml: a v* tag builds, tests the installers on Linux and Windows, publishes
tools/smoke_install.py   start the installed server, push the sample store, check it all arrived and that every
                         built-in feature answers (used by releases)
src/swissarmybench_<id>/ the built-in features (the owner, 2026-11-27; each was a package of its own in extensions/<id>/
                         before): beside the app's package in the one wheel, each with the app's three layers and its
                         extension.py (what it adds, as data) and commands.py (its tools)
src/swissarmybench_accounting/   Accounting (project type accounting), a flat package (its builder
                         is the app's sab_excel: Play runs it, Export
                         writes the parts a design uses into workbook.py; its runtime.py moved there 2026-11-22),
                         design.py and templates.py (rules), exporter.py (workbook.py's text; parts_used),
                         files.py (files, the preview), service.py, routes.py (/accounting),
                         commands.py (workbook_, template_, statements_), extension.py (describe, MODE, routes,
                         scaffold); tests in tests/test_accounting_*.py with tests/accounting_data.py (a made-up
                         reinsurer's cessions)
src/swissarmybench_streamlit/    Streamlit (project type streamlit; its canvas offered in a BI project too): the
                         Canvas and Widgets.
                         Widgets and the Canvas (the owner, 2026-11-21) replaced app notebooks, .stapp.json
                         canvases, live Streamlit cells, controllers and the designer (2026-11-21; the Performance
                         Analyzer and Builds came back on the widget Canvas, branch canvas-rest2)
    extension.py         ID, NAME, ADDS, MODE (the Streamlit project: its canvas, widget_framework, its tools),
                         STARTERS, SECRET_PATHS (/streamlit/run/); routes(services) its composition root (widgets,
                         canvases, live runs, previews; the base's hooks: an old app file said, a new project's
                         canvas, the outline's canvas pages); scaffold (data.ipynb and an empty canvas)
    commands.py          the agent's widgets_* and canvas_* tools (canvas_builds and canvas_perf by an action), app_launch;
                         canvas_full_screen (the page holding a canvas full screen or back: the canvas_full_screen notice);
                         OLD_NAMES (canvas_list, canvas_show, canvas_stop answer one release);
                         GONE: the old app canvas's
                         commands, each said gone (cli/commands.py gone_commands)
    domain/widgets.py    a widget's file (library/widgets/<name>.widget.py: a swissarmybench-widget TOML header,
                         its Streamlit code), the header rewritten alone, names checked (available, taken, invalid)
    domain/widget_properties.py  a widget's properties: its top-level plain values (ast), each typed with a mask
                         (switch, number with a range, text, colour, date, datetime, time, dropdown, table, column,
                         variable, path, JSON); an annotation wins; a value checked before it is kept and written
                         into only its own characters; the assignments made `pass` for the page to give the values
    domain/widget_contract.py  a widget's I/O contract (2026-11-21): `x: In[T]`, `y: Out[T]`, `z: Event[dict]` at the top
                         level, read with ast (Table, str, int, float, bool, date, datetime, File, list[...], dict), each
                         one's problem in a sentence; a typed payload (Event[Order]) and Table[Row] from the widget's own
                         TypedDict or dataclass (records: schema, fields); fits, fits_value; declarations made pass
    domain/canvas_wiring.py  the canvas's wiring (an instance's `wires`): what an In's picker offers (sources: the
                         kinds its type takes and the Outs that fit, on each In of the canvas state; the page has
                         no fits of its own); an In's source (a table, an Out, a page value,
                         (an endpoint is any API's action through api_adapter: "GET /orders" the local sandbox
                         API's, "[Orders] GET /orders" a library API's: action_ref)
                         a GET endpoint, a variable, a value, tables), an Event's actions (call, set, rerun), each
                         checked with the reason; any page's Outs (every_out: an app-wide value, a wire from another
                         page `cross`) and the app's own app.viewer; automatic wires by name (this page), readers,
                         broken wires, each Out[Table]'s columns (declared, else as Play last saw them), the run order;
                         pair_for (a widget just inserted and the endpoint a wizard's pattern pairs with it: the one
                         match, else the one over the table its nearest neighbour uses, never a guess)
    domain/widget_upgrade.py  Upgrade to In/Out: a widget's session state keys rewritten as declarations (a preview)
    domain/canvas_model.py  the canvas file (<app>.canvas.json, byte-stable; pages of containers holding containers
                         and widget instances; the pixel engine at one layout's design width; sizing: columns, row
                         height, gap, snap, step) validated on read (its line; newer: read-only; a missing widget a placeholder), the
                         layout's rules (problems: no overlap, nothing leaves its box, minimum sizes), the commands
                         (add_container, insert_widget, move, set_container, set_values, replace_widget, delete,
                         sizing: columns re-flow, pages), prune, rename
    domain/canvas_layouts.py  the two layouts (Phone, Desktop; format 2): each item's place per layout as fractions of
                         its parent's width (x, w) and pixels (y, h), show (both, desktop, phone), a widget's or a
                         container's hidden (Hidden in the app: the hide command); a layout viewed in
                         pixels for the engine and written back; an item new to one placed in the other (phone:
                         stacked full width); format 1 read as desktop; problems in both
    domain/canvas_build.py  the ONE page builder (Play, Launch, a widget run alone, a preview, Export): app.py,
                         (every built app carries api_adapter.py, sab_actions.json and a library API's client:
                         `carried`; the runtime's action(endpoint, inputs) is api_adapter's run, its envelope;
                         said, data, takes; api_call the older form)
                         app_pages/<page>.py (each box an st.container placed absolutely by its key's CSS: fractions
                         of its parent's width, pixels down; the phone's places under a 767 px media query), sab_widgets.py (the widgets inlined), sab_canvas.py (server/sab_canvas.py's text, read once: render each widget in its
                         place, its failure there, its Ins, Outs and Events wired; table, sample(kind), var, key, choices,
                         marked, problem, api_call, File and as_file (table: its Parquet read again only when
                         Play wrote it again), viewer (name, email, id, roles): App Service's
                         sign-in headers on App Service (X-MS-CLIENT-PRINCIPAL's claims), st.user, SAB_LOCAL_VIEWER in
                         Play (the name only), else "unknown"; the app's Outs app.viewer, _email, _id, _roles; each
                         Out[Table]'s columns noted in Play and Launch, .sab_columns.json); a widget or a container
                         Hidden in the app (and a container of only such) taking no space; a container's title in the flow, its widgets in a box below it; the kernel's setup
                         Export folds Play's files into the fewest (folded: app.py holds the pages as functions,
                         the layout, the wiring and the runtime; widgets.py the widgets; sab_actions.json inside
                         app.py, folded_actions reads it back); a `[Conn].table` in an export read through adapter.py
                         and connections.py beside it (_connection_table, kept with cache_resource)
    domain/builds.py     Launch's builds (builds/<app>/<n>/ at the project's top: the files, canvas.json, build.json):
                         what changed between two canvases in words (canvas_changes), a build's widgets read back
                         with ast (widget_code), compare file by file
    domain/perf.py       the Performance Analyzer: a protobuf wire reader (a ForwardMsg's kind, element and path, a
                         BackMsg's rerun and widgets: never content), the socket per rerun, the page's records joined
                         (each block a widget instance), the caches, the hints in plain words
    adapters/widget_files.py  the open project's widgets/, the library's and the prebuilt ones (PLACES, in that order: a
                         project's name wins); a canvas file read with a stamp, written
                         atomically only when it changes, a broken one's copy; the previews' cache (by hash, theme);
                         excel_files (adapter.py and sab_excel.py carried beside a built app's pages where its
                         code imports them: the Excel widgets are thin callers)
    adapters/streamlit_files.py, build_files.py  a run's temporary folder and an export's; a build's folder
    services/widgets.py  Widgets: list (This project, Library, prebuilt; `where`, `hides`), get, new (where), save
                         (where it lives), header (a rename follows every canvas), properties live, set a default,
                         check a value, copy (Copy to project / to library), project_widgets (an export's widgets/),
                         delete (the agent's on Allow), Run in place, the
                         headless check, previews' state; its ports WidgetProject, WidgetTables, WidgetApis
    services/canvas.py   Canvases: full_screen (the page told, nothing written; 2026-11-26); open (validated), command (versioned: another window's change refused with the
                         canvas as it is now; a file changed on disk read first), undo, redo, state (missing, marks,
                         notes said once), play, check, export (the agent's on Allow), replace (one change: a
                         build's Restore), rename_widget; an inserted widget wired to its pattern's endpoint in
                         the same change (paired: the base's local_api.paired); its port CanvasProject;
                         api_uses (the base's hooks.api_uses: canvas_wiring.api_uses over CanvasFiles.in_folder)
                         and put (hooks.canvas_put: Build's widget)
    services/launch.py   Launches: Launch (a build, then its run with sab_perf.py beside; analyzer from the first
                         load), Relaunch, Stop, builds (list, files, compare two or with now, Restore), the analyzer
                         (attach, the proxy's tap, session, hints, save into the build, a saved one)
    services/open_tables.py  the open tables' names and columns (the pickers, a value's check) and Parquet
    services/live_tables.py  Play follows live data (the owner, 2026-11-22: "yea live changes"): the notices heard
                         (a sandbox write: an API's, an Event's, a grid edit, Reset; an open table's steps, reload,
                         close; data.py written), settled, and only what they name read again into every running
                         Play, Launch and widget run (another connection's [Conn].table stays the session's read)
    server/live_runs.py  LiveRuns: a widget run alone and a canvas's Play, each a Streamlit process passed through
                         at /streamlit/run/<key>-<secret>/; check: the pages headless with AppTest (CHECK_RUNNER);
                         `ended` (a run stopped or written again: a share of a launch ends), `launched` (its folder);
                         follow: a run's tables (data/<stem>.parquet) and data.py written again only when their bytes
                         changed, then its sab_live.py stamp (a module the runtime imports: Streamlit's own file
                         watcher runs the open pages again by itself); the runtime's table() reads a Parquet again
                         only when its file changed
    services/sharing_target.py  Share… for a launched canvas app (the base's ShareTarget): a shared run of the
                         launch's folder on its own port at the root (SHARED_FLAGS), closed when the launch ends
    server/previews.py   each widget rendered once off screen (Play's builder and run, Qt WebEngine photographing its
                         box), one at a time in the background, kept by its file's hash and the theme
    server/streamlit_apps.py  a Streamlit process: `streamlit run` in the project's Python, 127.0.0.1 only, ended
                         with the server (Streamlit is never the app's dependency); install
    server/sab_canvas.py the canvas runtime as a real module (linted, typed, formatted; 2026-11-22): the builder
                         carries its text into every played, launched and exported app; it runs there, beside
                         Streamlit, never in the app (tests import it with stand-ins: tests/canvas_runtime.py)
    server/sab_perf.py   copied beside a launch's pages only: each rerun's trigger, each widget's time (sab_canvas.render
                         calls it), calls, caches; one JSON line a rerun, only while sab_perf.on is there
    server/routes_widgets.py, routes_canvases.py, routes_launch.py  /streamlit/widget (the window),
                         /streamlit/widgets/*, /streamlit/canvas (the page), /streamlit/canvases/* (…/launch,
                         …/builds…, …/perf…), /streamlit/perf (the analyzer's window)
    domain/widget_packs.py  the widget starter packs (2026-11-21): their order and descriptions; a prebuilt widget
                         names its pack in its header (`pack = "..."`); listed first, each under its heading
    widgets/             the 113 prebuilt widgets (read-only; each run with AppTest by tests/test_widgets_apptest.py),
                         53 of them in eight starter packs (sales_, ops_, cs_, de_, admin_, input_, excel_, form_);
                         four, api_*, call the local sandbox API
    starters/            the Streamlit, Components, Controllers and Text and layout starters (52)
src/swissarmybench_git/  Git (no project type: a rail area, RAIL, shown while the open project is connected, and
                         the footer's mark): Releases (a project's versions on GitHub; 2026-11-28), through
                         GitHub's web API (a team held in GitHub went, 2026-11-29)
    extension.py         ID, NAME, ADDS, AREAS (github_, releases_), RAIL ({area: scm, name: Releases, mark:
                         /git/mark}), CLIENT_ID, SESSION_RULES; routes(seams) its composition root (the look by itself
                         on a project opened, a window focused, a file saved, every 10 minutes; hooks.area_state's
                         scm, hooks.github_login); stop; gone_commands
    commands.py          releases_status, _connect, _release, _rebase, _diff, _open, _copy; github_status,
                         _repositories; GONE: the Source Control page's 13, each with the Releases way, and
                         github_pull and github_push (2026-11-29), each with the team folder's way
    domain/releases.py   versions and bumps (the first 1.0.0 or 0.1.0), what a release leaves out, the commit's
                         message, what changed with line counts, behind and its words, the rebase's rows and words,
                         someone else with it open, a copy's names and its read-only sentence
    domain/sync.py       git's blob SHA, .gitignore's patterns and the app's own exclusions (and a release's), a
                         project's link (mode release: version, base, announced), a rebase's plan (pull_plan), the
                         line-based three-way merge (diff3 on difflib), a release's secrets, unified diff text
    adapters/github.py    GitHubClient (urllib: user, repositories, refs, trees, blobs, compare, tags, Releases with an
                         ETag, the Git Data API's writes, a tag, a Release, the device flow), GitHubToken (the keyring),
                         SyncLinks (sync.json), SyncFolder (a folder's files walked, written atomically), known_secrets
    adapters/releases.py ReleaseFolders: a version's files into a copy's folder or a new project, its project.json
                         marked (read_only, copied_from), a rebase's backup (only what the guard does not keep)
    services/sync.py     GitHubSync: sign-in (token, device flow; the user's only), status, repositories, the
                         links Releases keeps
    services/releases.py Releases: status, check (the look by itself: conditional, once a minute, said once), connect,
                         release, rebase (dry run, backup, conflicts) and resolve, diff, open (a read-only copy), copy
                         (a new project), the footer's dot, area_state (the rail's Releases, Connect to releases);
                         a release lifts the guard's pin of a rebase's versions
    server/routes.py     /git, /git/sign-in/*, /git/repositories, /git/mark, /git/releases/*
src/swissarmybench_powerapps/    Power Apps (project type codeapp): Power Apps code
                         apps built with Microsoft's own command lines (pa for the app, pac for environments and
                         custom connectors); docs/ideas.md "The Power Apps extension, phase 1" and "phase 2" (the data
                         notebook: TypeScript, SQL and TSX cells on Deno's kernel and one DuckDB, data.ts)
    extension.py         what the base reads: ID, NAME, ADDS, MODE (the code app mode as data), AREAS, routes,
                         commands, STARTERS, SECRET_PATHS, SESSION_RULES, stop; its composition root
    commands.py          the agent's powerapps_* tools (Push, a custom connector, an install wait for Allow)
    domain/cli_lines.py  each action's command line (every value checked: one line, no option, never a secret)
                         and each command's output read (JSON, pac's tables by their headings)
    domain/tools.py      Node.js, npm, pa, pac, .NET, Deno: versions, each system's install, the missing answer
    domain/project.py    a code app's folder: power.config.json's sources, the generated files, the tree, the
                         .sab/project.json type
    domain/connectors.py a connector in the APIs explorer's model (read-only), custom connector files from an
                         OpenAPI document (Swagger 2.0, the sign-in as connection parameters, no secret)
    domain/ts_notebook.py the data notebook's kernel (phase 2): the `sab` prelude (DuckDB's Node package: sab.sql,
                         sab.table), a SQL cell as `await sab.sql(...)`, the open tables' views, a result's id,
                         outputs cleaned, an error as the panel's detail, the editor's declarations
    domain/shown.py      the files a code app lists: src/App.tsx, src/pages.ts, src/pages/**, src/shared/** (.ts/.tsx);
                         the rest stays in the folder (Show all files)
    domain/pages.py      pages, each owning everything it needs (src/pages/<Page>/: page, components, hooks,
                         state, types, index), the list of pages (src/pages.ts), the starter files (src/shared,
                         the Accounts page, App.tsx's switcher), the rule: a page never imports another page
    domain/data_ts.py    data.ts from the TypeScript cells (exported declarations, kernel cells left, npm: imports
                         plain, row types from DuckDB's types)
    domain/tsx_preview.py a TSX cell drawn: its props line, the bundler's deno.json (the project's own React), the
                         one page for the HTML cells' frame (FRAME_POLICY)
    services/notebook.py the data notebook: a Deno kernel per notebook (its temporary folder), runs, the open
                         tables as Parquet views, a connection's tables (the kernel's key route), Open as grid,
                         data.ts and Use in app, TSX previews, Dataverse sources into grids
    services/powerapps.py the use cases: runs (streamed, kept for the session, audited), sign-in, environments,
                         new and open, sources, connectors, Run live, Push, versions, custom connectors
    adapters/runner.py   child processes (time limits, lines as they come, stdin closed), a free port
    adapters/files.py    the code app's folder, the connector files, powerapps.json (the last code app opened)
    adapters/deno_kernel.py Deno's Jupyter kernel through jupyter_client (127.0.0.1, signed; DENO_NO_PACKAGE_JSON)
    adapters/notebook_files.py the notebook's temporary folder, Parquet read and written
    adapters/environment_api.py  a connector's definition from the connectivity service (pac's token, in memory)
    server/routes.py     /powerapps/* and the dev server's live pages (/powerapps/live/<key>/, the live proxy)
    starters/            TypeScript and React snippet starters (families TypeScript, React, Connectors)
src/swissarmybench_powerbi/      Power BI (project type powerbi, keeping some features closed; a Power BI rail
                         area drawn from data; pbixray and, on Windows, pythonnet: the [server] extra's)
    extension.py         ID, NAME, ADDS, AREAS (powerbi_), PAGE_ACTIONS (the ERD's Export to Power BI…, as data),
                         SESSION_RULES; routes(services) its composition root; commands
    commands.py          powerbi_export (dry_run: what would go); Open in Power BI Desktop is the user's click;
                         powerbi_import_project, powerbi_file, powerbi_setup_status, powerbi_source,
                         powerbi_app_registration, powerbi_edit_files/_model/_plan/_apply
    domain/pbix_file.py  a .pbix as pbixray reads it (tables, M, relationships, measures, parameters, last refresh;
                         a thin report's dataset), the .pbix file connection's three boxes, its card's words
    domain/pbix_import.py a .pbix planned as a project (connections reused or made, variables, the dataset found or
                         asked, the paired grids' names, data.ipynb, .sab/powerbi.json, the round trip's M), To
                         finish setting up's rows
    domain/live_link.py  Edit in Power BI Desktop: port files and command lines read, Live / Not open, the allowed
                         changes (Microsoft Learn's external tools page), the dry run, our relationships and measures
    adapters/pbix_reader.py pbixray's frames as the domain's model (the reader seam tests fake)
    adapters/live_link.py the running Desktops found (Windows), the model client libraries fetched once (pinned,
                         hash checked), TomModel (pythonnet: metadata, DAX, edits)
    services/project.py  the Power BI project: the import, the .pbix connection, Read Power BI from (the project's
                         one dataset connection name resolved through it: DatasetAlias), To finish, the app
                         registration's re-pointing (every Microsoft kind), the Power BI page as data
                         (/powerbi/panel: Edit's dry run as `review`, another report's pages as `open`), the round
                         trip's inputs for the export (kept), a file opened with the app
    services/live_link.py discovery every 15 s while wanted (a notice, never a request), the model, plan, apply
    server/routes_project.py /powerbi/import, /powerbi/file-connection, /powerbi/setup, /powerbi/source,
                         /powerbi/registration, /powerbi/page, /powerbi/panel, /powerbi/opened, /powerbi/live/*
    domain/power_query.py Power Query (M) for a table's source, table driven (KINDS: SQL Server, PostgreSQL, MySQL,
                         Snowflake, Databricks, Oracle, Dataverse, SharePoint, CSV, Excel, Parquet, lakes); `${NAME}`
                         as parameters; a grid's steps as the source's SQL by sqlglot (or why not); M read back
    domain/report_swap.py another report's pages: a .pbix/.pbit's report part read safely (Report/Layout in UTF-16,
                         PBIR definition/, StaticResources; never DataModel), the fields its visuals, filters and
                         slicers name, the mapping by name (any case), every reference rewritten, the model's
                         measures (a .pbit's DataModelSchema, a .pbip's TMDL, a .pbix's through pbixray) brought
                         along with their DAX rewritten, an unmapped one said
    domain/export.py     the model as a Power BI Project (.pbip): types, the relationships and the one-active-path
                         rule, TMDL and the PBIR files byte-stable (CRLF, uuid5 lineage tags), stale files
    adapters/report_files.py a dropped report read (a zip's wanted parts only, a .pbip folder's files), a .pbix's
                         measures by pbixray (imported there only; never its rows)
    adapters/files.py    the export's folder: written only when bytes change, stale files removed, the zip, the
                         .pbip opened with its program (Windows) or its folder shown
    services/export.py   plan (the ERD's tables, why one cannot go, Include its rows), export (the project's
                         powerbi/, or a zip; rows on the agent's Allow), open (the user's click)
    server/routes.py     /powerbi/plan, /powerbi/export, /powerbi/report (a dropped file's bytes), /powerbi/open
src/swissarmybench_copilot/      GitHub Copilot (no project type): Copilot's ghost text in the Workbench's
                         editors through GitHub's Copilot Language Server (npm @github/copilot-language-server,
                         MIT, pinned; installed on the user's Install into the state folder's copilot/, run by
                         Node.js 20.8+); off until that server is installed and the user signed in; nothing sent
                         for a project marked private
    extension.py         ID, NAME, ADDS, INLINE_COMPLETION (the editors' routes, as data), PANEL (its card's panel on the
                         My extensions page), AREAS, SESSION_RULES, routes, stop, commands
    commands.py          copilot_status, copilot_toggle, copilot_install (Allow); sign-in is the user's only
    domain/lsp.py        the protocol: Content-Length framing, initialize, telemetry off, UTF-16 positions,
                         incremental changes, inline completion's parameters and items, signIn/checkStatus read
    domain/documents.py  the documents mirrored into the server: a script as a text document, a notebook as a
                         notebook of its code cells (made-up file:///swissarmybench/<key>/ addresses)
    domain/tools.py      Node.js and npm (the Power Apps extension's install commands and missing answer), the
                         pinned npm install
    adapters/language_server.py  the server as a child process (stdio; its logs dropped), the install, the
                         stand-in (SWISSARMYBENCH_COPILOT_STANDIN: tests/copilot_standin.py)
    services/copilot.py  one server per app: start, sign in (device flow), the On switch, private projects,
                         complete, cancel, shown/accepted/partial, the panel as data
    server/routes.py     /copilot/*
```

## Commands

See [README.md](README.md). Before a commit: `pytest -q --ignore=tests/e2e -n 4 --dist loadfile` and
`pytest -q tests/e2e -n 2 --dist loadfile` (after `python blazor/publish.py`; pytest-xdist: plain `pytest -q` runs
it all in one process),
`ruff check .`, `ruff format --check .`, `mypy`, and in `blazor/`: `dotnet build SwissArmyBench.Web
-warnaserror`, `dotnet format SwissArmyBench.Web/SwissArmyBench.Web.csproj --verify-no-changes` and the bUnit tests
(`dotnet test --project SwissArmyBench.Web.Tests`). Run
Python as `.venv\Scripts\python -m ...`: `uv run` re-syncs first and fails while a server
started from `swissarmybench.exe` is running.

**Commits:** no `Co-Authored-By` line and no model names in commit messages; the credit to Claude is in
the README (the owner, 2026-11-15).

## Gotchas

- A step change that adds or removes columns must purge the grid's row cache (not just
  refresh), or old rows draw blank in the new column. `gridView.refresh()` handles this.
- AG Grid renders only on-screen columns; tests that look for a new column's header rely on
  `ensureColumnVisible` (done when a step adds a column).
- Starlette's TestClient sends `Host: testserver` on WebSockets; pass `Host: 127.0.0.1:<port>`.
- The e2e fixture gives each test its own grid (`new_grid=True`) and closes it; a plain re-push
  would reuse the first grid with every earlier test's steps.
- In a notebook the app's own cells (a Tables heading's line, a table's read-only cell) are
  `.wb-tcell`; `.wb-cell` is a cell of the user's. A browser test that counts `.wb-cell` counts
  the user's cells only.
- `build.py` runs `npm ci` in `blazor/` and `blazor/publish.py` (a Release build, compiled ahead of time: the
  wasm-tools workload); the wheel carries
  blazor/publish/wwwroot as `swissarmybench/web_blazor` (an artifact: Git ignores it).
- DuckDB quirks the engine depends on are listed in docs/verified.md (LIKE escape, case
  mapping, date_trunc type, parameterized GROUP BY aliases).
