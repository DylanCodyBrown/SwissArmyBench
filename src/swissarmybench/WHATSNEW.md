# What's new in Swiss Army Bench

## 0.0.54 · 2026-12-29 23:55 UTC

### New features
- DuckLake connections
- DuckLake: its catalog in Azure SQL, files in Azure storage
- DuckLake: app registration, managed identity or SQL login
- DuckLake: reads, writes and time travel as DuckDB SQL
- DuckLake: a table says when its source has newer data

### Bug fixes
- Fixed: the install test checks the Workbench address
- Fixed: Blazor updated past a security advisory

## 0.0.53 · 2026-12-10 05:30 UTC

### New features
- The Workbench: Tables and Scripts on one page
- A Script and Output slider on every tab
- Every table gets a SQL script
- A file opened as a table: Live or Import
- Databricks: service principal and managed identity
- Databricks: Unity Catalog tree with keys in the ERD
- Databricks: newer data check and Delta writes

### Bug fixes
- Fixed: Install now names the Databricks package
- Fixed: DuckDB's tables are called Local tables

## 0.0.52 · 2026-12-03 07:49 UTC

### New features
- For data analysis and modeling only
- Removed: the Canvas, Widgets and Streamlit apps
- Removed: Power Apps code apps
- Removed: the local sandbox API, API.py
- Removed: sharing a running app

### Bug fixes
- Fixed: old app projects say why they no longer open

## 0.0.51 · 2026-12-03 02:35 UTC

### New features
- An update names the program holding the app's files

### Bug fixes
- Fixed: an update stops what holds the app's files

## 0.0.50 · 2026-12-03 00:56 UTC

### New features
- History's live log shows only its filters when empty

### Bug fixes
- Fixed: no extra Launch Claude button on History

## 0.0.49 · 2026-12-02 18:33 UTC

### New features
- Session is now History: every release's changes
- One tree: release, session, change, comment
- Every change kept with its difference
- The app writes each change's line itself
- Session titles and release notes summarized for you
- Search the history by words and by meaning
- A search opens the groups holding a match
- Open a change: side by side, old and new
- Comment on a release, a session or a change
- Restore a file as it was before a change
- Release a new version with no GitHub too
- Release from History only; it sends to GitHub too
- SQL reads [History].changes and its tables
- The agent's history command; it states a purpose
- Hover a line to see who last changed it, and why
- Show who changed each line, tinted by session

### Bug fixes
- Fixed: the change log is written in one place

## 0.0.48 · 2026-12-02 05:07 UTC

### New features
- Pin Markdown files to the project's Home as cards
- A pinned card opens full screen to read and edit
- Cards show tasks done, annotations and who changed it
- Annotations are saved with the project and shared
- Hover an annotation to see who wrote it and when
- Annotate selected text in rendered Markdown
- Resolve an annotation; Show resolved lists it again
- The agent signs its notes with its model name
- The agent pins with project_pins

### Bug fixes
- Fixed: Send to agent no longer throws annotations away
- Fixed: closing a tab no longer asks about annotations

## 0.0.47 · 2026-12-02 03:09 UTC

### New features
- New and Open… sit in every page's top bar
- Empty pages say what to do; buttons stay on top
- One Save per document: the top bar's
- Home's summary holds every project action
- Private now sits beside Autosave on Home
- Tables: New SQL file, Open a file, Paste data on top
- Paste data now on the Tables page, not Projects
- Every Save asks about keeping pasted rows
- Delete… for what goes for good; Remove takes off a list
- Notebook cards have a Delete button
- API.py runs from Run API; the APIs page shows its state
- Every Data Explorer result has Open
- Structures: files open in their Scripts tab
- APIs page links to the sandbox on Connections
- Copy SQL name has one name on every page
- One word each: Refresh, Try again, Show in Tables

### Bug fixes
- Fixed: Notebooks and Scripts menus repeated
- Fixed: the Blades pane had three names, two places
- Fixed: duplicate buttons on the Tables ribbon
- Fixed: Paste data on Tables could never open
- Fixed: Session's Launch Claude needed the status bar
- Fixed: a catalog without a connection seemed a table

## 0.0.46 · 2026-12-01 19:40 UTC

### New features
- Scripts' cards have Delete, with a question first
- A library connection's card removes it from the library
- Other cards have Remove from Recent
- New file is the one way to make a script

### Bug fixes
- Fixed: the recent files list held up other windows

## 0.0.45 · 2026-12-01 16:23 UTC

### New features
- A missing key reads as a sentence, never the bare key

### Bug fixes
- Fixed: "Error 'azure'" on a connection with a key vault

## 0.0.44 · 2026-12-01 07:13 UTC

### New features
- One palette on every page, with every page's commands
- Tables: Filter, Sort, Steps, Export, Copy labelled
- A header click edits the table's one sort step
- Home lists every kind of document, counted
- Session shows everyone's work by default
- One page header; one main action on each page
- On and selected states wear blue, never red
- Main actions and the rail's current bar wear steel blue
- Below 1280 px: icon rail, overlaid side panes
- Escape closes the Collaboration panel
- Query history: every query run is kept in the project
- A query table says who made it and when it ran
- It says when its script changed since it ran
- It says when its source has newer data
- Out of date tables carry a mark on their tab
- Open as script, Diff, Copy query, Run again
- Diff side by side, Git style, with highlights
- The Queries window has a History tab to search
- Run all says where it stopped; Run the rest
- Cells a stopped run skipped are marked Not run
- New file offers a free name in one click
- Run file shows Running… with Cancel
- One Python session chip with its menu
- Analyze starts on the table that fits
- Test connection marks the empty boxes first
- The beta log catches crashes and page reloads
- It logs a held server, with what was running
- The MCP server and desktop app keep their own log
- Every request, socket and window is in the log
- Pages log their errors and how long clicks take
- A project opens first, its tables follow
- A clicked button shows it is waiting
- One lock dims the app while it works, with Cancel
- A thin bar at the top shows work in progress
- The log records the page freezing, with the click
- The pages are compiled ahead of time: faster clicks
- A slow table read says Loading… with Cancel
- Quick row reads never wait behind long queries
- HTML previews run in a process of their own
- Catalogs load one schema at a time, when you open it
- A project opens without reading any catalog
- Known names come first from the library's catalog
- One warm worker per connection, signed in once
- A failed catalog says why and offers Retry

### Bug fixes
- Fixed: View steps no longer crashes the Tables page
- Fixed: no guard error logged with no project open
- Fixed: Session names a file in a long folder whole
- Fixed: Close project moved off the Tables page
- Fixed: Collaboration panel sits under dialogs
- Fixed: an error names the cell's number, not its run
- Fixed: a script's error offered a notebook's fix
- Fixed: style lint looked like errors; now faint
- Fixed: Launch Claude answers at once
- Fixed: Power Apps' tool check no longer takes 11 s
- Fixed: Copilot no longer holds the editors' status
- Fixed: Home, Projects and Catalog answer at once
- Fixed: an update compiles the app; first start fast
- Fixed: the Problems list ran off the window
- Fixed: Run file jumped to Tables after you moved on
- Fixed: the ERD joined on dates and names by itself
- Fixed: the ERD showed only key columns
- Fixed: the Canvas opened clipped at 100%
- Fixed: Analyze cards were cramped when narrow
- Fixed: Add connection repeated a long warning
- Fixed: a failed table open was not in the history
- Fixed: Power Apps tools would not install on Windows
- Fixed: a save during an install could stop the install
- Fixed: the query history was not ignored by Git
- Fixed: dark editor strings were hard to read in a diff
- Fixed: catalog loads no longer slow a project's open
- Fixed: a failed catalog is not retried on every open

## 0.0.43 · 2026-11-29 04:28 UTC

### New features
- Every extension is built in: nothing to install
- Streamlit, Accounting, Power Apps: always there
- Power BI, Git and GitHub Copilot: always there
- Releases and Power BI show on the rail when relevant
- Connect to releases from Home and the palette
- My extensions lists your own folder extensions
- One download: updates need only the app itself
- Power Query .pq files: Run and each query is a table
- Import a Power BI dataset's queries as one file
- A Power Query table shows its M and the SQL composed
- Export a .pq file to run anywhere, with no app
- Power Query: try ... otherwise works on every row
- Edit an Excel workbook's Power Query as one .pq file
- Save writes the queries back into the workbook
- Preview save lists each query changed, added or kept
- Excel.CurrentWorkbook reads the linked workbook
- One backup before the first save into a workbook
- Add Power Query to a workbook that has none, on a click
- The Git page is Releases: bump versions only
- Release a new version: a snapshot, a tag, notes
- Each release lists its changed files and lines
- Unreleased changes are counted with no network
- New releases are noticed by themselves, said once
- Behind a newer release: Rebase onto it, one button
- Open any release as a read-only copy
- Copy a release into a new project
- A team folder on a file share: no Git, no sign-in
- Join or start a team folder from Settings' Team box
- Teams are team folders only: GitHub teams went
- An old GitHub team is put away; nothing is deleted
- Find team folders on this computer's drives and shares
- Off the network: the team library as last read
- Files changed outside the app are said, with Put back
- The last 10 versions of every project file are kept
- A rebase's versions are kept until the next release
- Two saves at the same instant never lose a fingerprint
- A release opened as a copy refuses every write
- See who else is in the project right now
- "Sam saved orders.sql" with Reload

### Bug fixes
- Fixed: agent tools did not start with Power Apps
- Fixed: try hid a function Power Query cannot run
- Fixed: a path too long gave an error, not a refusal
- Fixed: the agent's tool list was too long; a fifth shorter
- Fixed: a save over another's change now says Keep mine
- Fixed: two quick saves of one file could freeze the app

## 0.0.42 · 2026-11-27 21:40 UTC

### New features
- Pop out any page or table; Reattach brings it back

### Bug fixes

## 0.0.41 · 2026-11-27 19:44 UTC

### New features
- Every new file is named first; no untitled tabs
- New file with no project open: pick a folder
- New file types follow the project's type
- Markdown reader: click a block to edit it
- Preview toggle: Read or Preview, Split, Source
- HTML page preview in a walled-off frame
- Mermaid diagrams: UML starters, SVG and PNG
- Docs group, README and decision record starters
- New file menu: pick a type, get a starter
- Annotate code, then send it all to the agent
- The agent can read what is on screen when asked
- Home shows figure tiles for the open project
- Settings in one column with a section list
- Canvas landing page with a card per canvas
- Project cards with counts and a relative time
- ERD has the shared header and empty state
- Short "Only works on your machine" badge on cards

### Bug fixes
- Fixed: a hand-edited ARCHITECTURE.md was replaced
- Fixed: the agent's palette commands did nothing
- Fixed: the agent could not reach Notebooks or Scripts
- Fixed: the rail stayed clickable under a dialog
- Fixed: sample tables said "from Pasted"
- Fixed: the deliverable card showed {slug}
- Fixed: the editor's right-click menu in dark theme
- Fixed: pages missed some changes made elsewhere
- Fixed: Canvas bottom bar wrapped to two lines

## 0.0.40 · 2026-11-26 20:37 UTC

### New features
- Full screen Canvas

### Bug fixes

## 0.0.39 · 2026-11-26 01:47 UTC

### New features
- Collaboration panel
- Buddy icon with unread count
- Emoji picker
- @ suggests this page's objects
- Unread notes on project open
- What's New window

### Bug fixes

## 0.0.38 · 2026-11-25 00:26 UTC

### New features

### Bug fixes
- Fixed: sab_api install error

## 0.0.37 · 2026-11-24 22:28 UTC

### New features
- Missing libraries install themselves
- Project needs follow its code

### Bug fixes
- Fixed: key vault missing azure module

## 0.0.36 · 2026-11-24 19:12 UTC

### New features
- Blazor only front end
- Grids renamed Tables
- Home shows the open project
- SQL files on the Scripts page
- Rename a tab with F2
- Project installs on open
- swissarmybench update command
- Every Power BI dataset read

### Bug fixes
- Fixed: key vaults on Connections page
- Fixed: widget drag onto Canvas
- Fixed: stray Untitled scripts
- Fixed: file names on Windows
- Fixed: file drop opens in its window
- Fixed: Update available over Tour
- Fixed: prompt hook on Windows
- Fixed: update breaking the app
