# The project's history (`history`)

Release -> session -> change -> comment, for the OPEN project only (the project is the top: nothing here
ever crosses into another project). Everything is kept with the project in `.sab/history/`, one small file a
record, so a team on a file share never writes one file twice. Never a row, a value or a secret: a data file
and a file over 5 MB keep a fingerprint and a size; a difference's lines that look like secrets are masked.

## What is kept
- A **session**: a person's sitting (from opening the project to closing it, or 2 hours with no change), your
  own (from your first change; your model's name as its author), or "Outside Swiss Army Bench" (a file changed
  by something else, found by the guard). Its title and summary are written by the app itself, from what it
  touched; a person may rename theirs. Give yours a purpose first:
  `history(action="purpose", purpose="Clean the orders loader", as="<your model name>")`. It shows beside the
  app's title, never in its place.
- A **change**: a file edited, made, renamed, deleted or restored (its unified difference; edits of one file
  within a minute are one change), a table's steps, a connection saved, a pin, a project setting, a query that
  made a table (its query history entry linked), and everything the change log records (`changes` is its view).
  Each change's line is the app's: "Edited load.py: 3 lines added, 1 removed, in load_orders()".
- A **release**: Release a new version (History's, the one place; `releases_release` is the same action) works on
  any project: with no GitHub connection it
  records the version here and in `.sab/project.json`; connected, it also makes GitHub's commit, tag and
  Release, as one action. The changes since the release before are its own; later ones are Unreleased.
- **Comments** on a release, a session or a change, from people and from you (signed with your model's name).

## Reading
- `history()` (action list): the tree, Unreleased first, each release with its sessions and counts.
- `history(action="session", id=...)`, `history(action="change", id=...)` (its difference, its two sides,
  its comments), `history(action="release", release="1.2.0")`.
- `history(action="search", q="tax rule")`: one box over descriptions, differences, comments, files, people and
  model names. `mode`: hybrid (default: words by BM25 and meaning by a small local model, fused by reciprocal
  rank), words, or meaning. Filters: `release`, `who` (a name, or agent), `kind`, `file`. The answer is grouped
  release -> session -> change; each result says `matched`: words, meaning or both. When the meaning model is
  not downloaded yet the answer's `note` says "Searching by keywords only".
- `history(action="lines", path="scripts/load.py", from=10, to=40)`: who last changed each line, in which change
  and session, and when (made once a change, from the history's own differences; never git).
- In SQL: `[History].changes`, `[History].sessions`, `[History].comments`, `[History].releases` (read-only;
  `steps_run_sql`, a .sql file, a `%%sql` cell).

## Writing
- `history(action="comment", change=..., words=..., as=...)` (or `session=`, `release=`); `comment_edit` and
  `comment_delete` of your own only. Resolving a comment and naming a session are a person's.
- `history(action="restore", change=...)`: the file put back as it was before that change (the guard's kept
  version), itself a change. It waits for the user's Allow.
