# Making an extension

An extension adds to Swiss Army Bench without changing it: a project type, a page on the rail, commands, routes,
starter blades. It is backend and data only: Python and its manifest. The front end draws what
the manifest says; an extension never ships `.ts`, `.tsx`, `.css` or `.html`. Usually an extension adds
blades, language support (a cell kind, its completion, a runtime) or a deliverable; the data and the APIs
underneath stay the same (design principles 1.0 and 13a).

Read the built-in features before writing one, they have the same shape: `src/swissarmybench_copilot/` is the
smallest (a panel, three commands), `src/swissarmybench_git/` adds a rail page; a project type and its
deliverable are a folder extension's contract.json (tests/folder_extension_example/stockroom/).

## Built in, and your own
Git and GitHub Copilot are **built in** (the owner, 2026-11-27; Streamlit and Power Apps went 2026-12-03,
Accounting and Power BI 2027-01-01: "I want to make swiss army bench about data modeling only"): each
a package of its own in the app's one wheel, on every install, never installed and never removed
(`extensions_install` or `extensions_remove` with one's id answers in one sentence that it is built in). An
extension you make is **a folder in the library**: no package, no install, no restart. Both have the same module
values (`extension.py` below), the same `commands.py` and the same `contract.json`.

- **A folder:** the library's `extensions/<id>/` (the library is `~/.swissarmybench/library` unless Settings moved
  it: `library_info` says where). Found when the app starts, trusted like the library's blades (no signing, no
  question), shared with the library (a team's Git repository too). It loads as the package `sab_ext_<id>`: its own
  files import each other relatively (`from .commands import COMMANDS`), never as top-level modules. One that fails
  is listed in Settings' Advanced section with its error and the line (the app starts anyway); a folder with a built-in
  feature's id is not loaded (the built-in one wins), and says so.
- `extensions_list` shows them (`source: "folder"`, its `path`, `on`, its `error`, its `missing` packages), and a
  built-in feature that has a panel of its own (`status: "builtin"`). `extensions_install` and
  `extensions_remove` wait for the user's Allow: Install installs a folder's missing packages and loads it again
  (no restart), Remove sends its folder to the trash and stops its routes at once. Show its folder is the user's
  click only.

## Make a folder extension from scratch
1. `extensions_new(id="inventory", name="Inventory", project_type="inventory")` (waits for the user's Allow): it
   writes `extensions/inventory/` with `extension.py` (one route, `GET /inventory/status`), `commands.py` (one
   command, `inventory_status`), `README.md` and, with a project type, `contract.json`; then loads it and mounts its
   routes. `extensions_list` gives its `path`.
2. Grow it with your own file tools in that folder: routes in `routes(services)`, commands in `commands.py`, the
   project type's files in `contract.json`. The id is a Python name (lower case, digits, `_`): its routes are
   `/<id>/...` and its commands `<id>_<verb>`, in its `AREAS`.
3. Load it again: `extensions_install(id="inventory")` (its routes are mounted again at once). Its new commands
   reach your tool list when your MCP server next starts; until then call its routes through the app.
4. A package it needs: name it in `REQUIRES = ["openpyxl>=3.1"]` (a literal list: it is read before the folder
   loads). Until it is installed the extension is not on and its card offers Install now (the one missing-package
   prompt); `extensions_install` installs it on the user's Allow. Never install anything another way.

A folder by hand, the smallest that works:

```
library/extensions/inventory/
  extension.py     ID = "inventory"; NAME; ADDS; REQUIRES = []; AREAS = (("inventory", "what it covers"),);
                   routes(services) -> [Route("/inventory/...", ...)]; commands() -> {name: Command}
  commands.py      COMMANDS = {}; command = Registrar(COMMANDS); @command("inventory_<verb>", "...")
  contract.json    only when it adds a project type (below)
  README.md        what it adds
```

With no `MODE` and no `scaffold` of its own, a folder's project type comes from its `contract.json`: New project
offers it (`project_types`), and a new project of that type gets each file the contract lists with a `starter`.

## contract.json: the project type (FORMAT 1)
One JSON object at the extension's root (a package's: beside its `extension.py`), only for an extension that adds
a project type. The checker (`src/swissarmybench/domain/project_contract.py`) refuses, in one sentence naming the
key, an unknown key, a newer format, a path out of the project or a core file.

```json
{
  "format": 1,
  "type": "inventory",
  "name": "Inventory",
  "deliverable": "a stock report",
  "languages": {"*.py": "python", "*.ipynb": "python", "*.md": "markdown"},
  "cells": ["python", "sql"],
  "files": [{"path": "stock_report.md", "owner": "user", "about": "The report.", "starter": "# {name}\n"}],
  "requirements": [],
  "canvas": null,
  "export": ["report"],
  "areas": [],
  "words": {"title": "Stock report", "for_whom": "For ...", "explain": "...", "example": "..."}
}
```

- `files` is the deliverable: files and folders (a path ending in `/`) the type adds. `owner` is `user` (the user's,
  written once from `starter`; `{name}` is the project's name, `{slug}` in a path the name as a file name) or `app`
  (made by the app: `made_from`, `grows_on`, `section`).
- The core files (`adapter.py`, `connections.py`, `data.py`, `data.ipynb`, `requirements.txt`) are the
  base's in every type: a contract adds to them, never names one. The back end is always Python; data and APIs go
  through the base's adapters.
- `languages` maps file patterns to the IDE's languages; `cells` the notebook's cell kinds (beyond python, sql,
  dax, html and markdown they are the mode's extra cell kinds).
- No built-in feature has a project type now (Accounting's and Power BI's went, 2027-01-01): Copilot and Git
  add none and have none.

## The layout
Arranged like the base (Cosmic Python, REFACTOR.md): imports point inwards, one file per feature in each layer.

```
library/extensions/<id>/    (a built-in feature: src/swissarmybench_<id>/, with __init__.py's __version__)
    extension.py            the manifest and the composition root (below)
    commands.py             the agent's commands
    domain/                 rules: standard library (and sqlglot) only, no input or output, no clock
    services/               use cases, given their ports
    adapters/               files, processes, the network
    server/routes.py        Starlette routes under /<id>/...
    starters/               read-only .blade.py starters (optional)
```

## extension.py: the manifest
Plain module values the base reads; leave out what you do not use.

| Name | What it is |
|---|---|
| `ID`, `NAME`, `VERSION`, `DESCRIPTION`, `ADDS` | who it is; `ADDS` is its card's list of what it adds (Settings' Advanced section) |
| `describe()` | `{"id", "name", "description", "version", "adds"}` |
| `MODE` | its project type as data (copy the exact keys from `src/swissarmybench/extensions.py`'s BASE_MODE): `type`, `name`, `deliverable`, `canvases`, `families`, `languages`, its extra cell kinds, `tools` (its command prefix), `export`, `areas` (the features open in it), `title`, `for_whom`, `explain`, `example`, `first_open`, `tour` |
| `scaffold(name, data_names)` | a new project's own files: `{"app", "files", "requirements"}` |
| `AREAS` | `((area, words),)`: its command prefix and what it covers |
| `RAIL` | `[{"area", "name", "icon", "panel"}]`: a rail page drawn from the `panel` route's data |
| `PANEL` | a route whose data draws its panel in Settings (the Built in section for a built-in feature) |
| `PAGE_ACTIONS` | buttons it adds to a base page: `{"page", "id", "label", "icon", "title"}` |
| `INLINE_COMPLETION` | the editors' ghost-text routes |
| `OPENS` | `{".ext": "/<id>/opened"}`: files it opens when one is dropped on the app |
| `STARTERS` | its starter folder's path |
| `SECRET_PATHS` | route prefixes that carry their own secret (a live page's) |
| `SESSION_RULES` | `{audit action: (detail, extra) -> (words, area, place)}`: the Session page's words |
| `BASE_MODE_ADDS` | what it adds to the base's BI project type |
| `routes(services)` | the composition root: build its adapters and services from the base's `services`, return its routes |
| `stop(services)` | async: end its processes when the app stops |
| `commands()` | its `COMMANDS` dictionary (below) |

Rules for `routes(services)`:
- take what you need from `services` (`settings.state_dir`, `ws.audit`, `agent.approvals`, `live`,
  `sab_projects`, `connections`, `connection_tables`, `variables`); keep your service on it
  (`services.<id> = service`) only for `stop` and tests;
- reach data only through the base's tools (connections and their tables, the API adapter):
  never your own reader, writer or client for something a shared tool does. If one is
  missing, it is added to the shared tool for every extension.

## commands.py: the golden rule
Every action a user can take in it is a command the agent can run, in the same change.

```python
from swissarmybench.cli import api
from swissarmybench.cli.commands import Command, Registrar, req

COMMANDS: dict[str, Command] = {}
command = Registrar(COMMANDS)


@command("inventory_status", "The inventory page's state")
def inventory_status(a: dict[str, object]) -> object:
    return api.call("GET", "/inventory")


@command("inventory_sync", "Sync a store's counts (waits for the user's Allow)", req("store", "Its name."))
def inventory_sync(a: dict[str, object]) -> object:
    return api.call("POST", "/inventory/sync", {"store": a["store"]})
```

- Name every command `<prefix>_<verb>`, the prefix in `MODE["tools"]` and `AREAS`.
- A refusal is `CommandError` (from `swissarmybench.cli.commands`) with one plain sentence, never a bare exception.
- The agent's tools list has a size budget (`tests/test_cli.py`): group related actions behind one command with an
  `action` argument rather than many small ones.
- What changes something outside the app, writes a file the user did not ask for, or reads rows into the agent's
  answer waits for the user's Allow (`services.agent.approvals.ask`). The agent never answers its own approval.

## server/routes.py
Starlette routes under `/<id>/`. Shape answers with `swissarmybench.server.http`: `with_body` and `with_actor`
read the request and who is asking; every refusal is the one refusal shape (`error`, `where`, `fixes`, `details`).
Routes are behind the base's guard (127.0.0.1, the token): never open a port of your own to the outside.

## The rules that always hold
- **Data is sensitive:** made-up data only in tests, examples and screenshots; nothing on disk but what the user
  saves, the project's folder and the library; no secret, token or password in a file, a log or an answer
  (variables by name; values from the keyring or a vault).
- **Portable code:** what it generates runs unchanged on an Azure Function App or a hosted Streamlit app; anything
  that works only on this computer says so in amber ("Only works on your machine: ... use ... instead").
- **Simple:** the simplest thing for the task at hand; no layer, option or class with one user; code it writes
  reads top to bottom like a roadmap; nothing nested past two levels without a reason.
- **Typed:** type hints everywhere; `ruff check`, `ruff format --check` and `mypy` clean.

## Tests
- Rules first (its `domain/`), then its routes through the base's test client, then its commands.
- A stand-in for anything that cannot run here (see the stand-ins in `tests/`: GitHub Copilot's, `tests/devtunnel_standin.py`).
- A browser test that builds one thing end to end in Chromium, with made-up data.
- The base's own tests keep the boundary: no extension's name in `web/`, no front-end file in an extension, each
  manifest against the shared shapes.

## Planned, not yet built
- **A folder's own starters and the Scripts page:** a folder's `starters/` listed like a package's, and the
  library's extensions in the Scripts page's explorer; a change to its files offered as Load again by itself.
- **The project contract, further** (Plans/adapter.plan.md): today New project reads a folder's deliverable from
  `contract.json`; the packaged types keep their own `scaffold` and `MODE`, and the base does not yet grow, list
  or export a project from the contract.
- **Sources for the adapter:** `sources.py` with three calls (list tables, read a plan as Arrow, write Arrow),
  the only way an extension reaches data once the adapter exists.
