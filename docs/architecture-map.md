# The architecture map

Made by `python tools/architecture_map.py` from the real imports of `src/swissarmybench` and every
extension (read with `ast`; nothing is run). Do not edit it by hand: run the tool again after a
change to what imports what. `tests/test_architecture_map.py` refuses a stale file and an import
cycle.

## The components and what depends on what

Each box is a component: a folder of the base (its layers after REFACTOR.md; `root` is the package's
own modules, `bootstrap` the composition root, `settings` the limits) or a whole extension. An arrow
goes from the component
that imports to the one it imports, with the number of module-to-module imports that make it. A solid
arrow points inward or sideways, as the dependency rule asks; a dotted one points outward (listed
below the picture).

```mermaid
flowchart TB
    subgraph base["swissarmybench (the base)"]
        domain["domain<br/>130 modules"]
        settings["settings<br/>1 module"]
        services["services<br/>90 modules"]
        adapters["adapters<br/>50 modules"]
        cli["cli<br/>40 modules"]
        client["client<br/>20 modules"]
        root["root<br/>3 modules"]
        server["server<br/>85 modules"]
        bootstrap["bootstrap<br/>1 module"]
        mcp["mcp<br/>3 modules"]
    end
    subgraph extensions["extensions"]
        ext_copilot["copilot<br/>9 modules"]
        ext_git["git<br/>10 modules"]
    end
    adapters -->|62| domain
    adapters -->|1| root
    adapters -->|3| services
    bootstrap -->|46| adapters
    bootstrap -->|1| client
    bootstrap -->|8| domain
    bootstrap -->|2| root
    bootstrap -->|11| server
    bootstrap -->|81| services
    bootstrap -->|1| settings
    cli -->|1| client
    cli -->|1| root
    client -->|6| adapters
    client -->|15| domain
    client -->|1| root
    ext_copilot -->|1| adapters
    ext_copilot -->|2| cli
    ext_copilot -->|1| domain
    ext_copilot -->|1| root
    ext_copilot -->|1| server
    ext_copilot -->|4| services
    ext_git -->|3| adapters
    ext_git -->|2| cli
    ext_git -->|1| server
    ext_git -->|6| services
    mcp -->|1| adapters
    mcp -->|2| cli
    mcp -->|1| domain
    mcp -->|1| root
    mcp -->|1| server
    mcp -->|1| settings
    root -->|7| client
    root -->|3| domain
    server -->|8| adapters
    server -.->|1| bootstrap
    server -->|6| client
    server -->|49| domain
    server -->|9| root
    server -->|83| services
    server -->|3| settings
    services -->|356| domain
    services -->|3| settings
    settings -->|1| domain
```

### Arrows that point outward

From a component further in to one further out (settings, domain 0; services 1; adapters, server,
client, cli, root 2; mcp, bootstrap 3; an extension 4). `tests/test_architecture.py` is what enforces the layers;
this list is everything the picture draws dotted, including what that test allows on purpose (the
plain client borrowing a rule, the server starting the composition root).

- **server → bootstrap** (1):
  - `swissarmybench.server.app` imports `swissarmybench.bootstrap`

## The couplings (Robert Martin's component measures)

- **Ca** (afferent): modules outside the component that depend on it. **Ce** (efferent): modules
  outside that it depends on. Only this repository's code is counted, never a library.
- **I** = Ce / (Ca + Ce): 0 is stable (much depends on it, it depends on little), 1 is free to change.
- **A**: the share of its classes that are a `Protocol`, an abstract base class or have an abstract
  method. **D** = |A + I - 1|: the distance from the line where stable things are abstract and
  changeable things are concrete; 0 is on it.

Read with care: the domain here is functions and frozen records far more than classes, so its A is
low by design and its D says little; the measure bites for the components that hold ports.

| Component | What it is | Modules | Ca | Ce | I | Classes | Abstract | A | D |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| domain | the model and its rules | 130 | 149 | 0 | 0.00 | 354 | 1 | 0.00 | 1.00 |
| settings | every limit, one frozen record | 1 | 8 | 1 | 0.11 | 2 | 0 | 0.00 | 0.89 |
| services | the use cases | 90 | 75 | 116 | 0.61 | 338 | 180 | 0.53 | 0.14 |
| adapters | the driven edge: DuckDB, files, the keyring | 50 | 14 | 46 | 0.77 | 116 | 3 | 0.03 | 0.21 |
| cli | the agent's commands | 40 | 3 | 2 | 0.40 | 5 | 0 | 0.00 | 0.60 |
| client | the plain client and the kernel's helpers | 20 | 5 | 15 | 0.75 | 24 | 0 | 0.00 | 0.25 |
| root | the package's own modules: its public face, stats, sab_excel, extensions | 3 | 13 | 10 | 0.43 | 4 | 0 | 0.00 | 0.57 |
| server | the HTTP door and what starts a process | 85 | 4 | 129 | 0.97 | 42 | 1 | 0.02 | 0.01 |
| bootstrap | the composition root | 1 | 1 | 150 | 0.99 | 2 | 0 | 0.00 | 0.01 |
| mcp | the MCP server | 3 | 0 | 7 | 1.00 | 2 | 0 | 0.00 | 0.00 |
| copilot | an extension | 9 | 0 | 10 | 1.00 | 16 | 5 | 0.31 | 0.31 |
| git | an extension | 10 | 0 | 9 | 1.00 | 23 | 8 | 0.35 | 0.35 |

### The modules most depended on

| Module | Modules that import it |
|---|---:|
| `swissarmybench.services.workspace` | 78 |
| `swissarmybench.server.http` | 66 |
| `swissarmybench.cli.api` | 40 |
| `swissarmybench.domain.blades` | 40 |
| `swissarmybench.services.ports` | 40 |
| `swissarmybench.cli.command_kit` | 35 |
| `swissarmybench.domain.datasets` | 34 |
| `swissarmybench.adapters.atomic_files` | 33 |
| `swissarmybench.domain.connections` | 26 |
| `swissarmybench.domain.table_cells` | 24 |
| `swissarmybench.domain.steps` | 22 |
| `swissarmybench.domain.notebooks` | 20 |
| `swissarmybench.domain.project_paths` | 20 |
| `swissarmybench.domain.grids` | 17 |
| `swissarmybench.services.background` | 16 |

## Import cycles between modules

### While loading

Modules that import each other at their top, so one meets the other half made. None is allowed.

None.

### Only through an import inside a function

Rings that close through an import made when a function runs (or for type checking only): nothing
breaks while loading, but the modules know each other. Each group is listed whole.

- Group 1 (11 modules):
  - `swissarmybench`
  - `swissarmybench.client.blades_client`
  - `swissarmybench.client.completion`
  - `swissarmybench.client.kernel_connections`
  - `swissarmybench.client.kernel_variables`
  - `swissarmybench.client.sql_cell`
  - `swissarmybench.client.standalone`
  - `swissarmybench.client.table_cells`
  - `swissarmybench.client.watcher`
  - `swissarmybench.client.write_sql`
  - `swissarmybench.client.writes`
- Group 2 (2 modules):
  - `swissarmybench.domain.blade_suggestions`
  - `swissarmybench.domain.blades`
- Group 3 (2 modules):
  - `swissarmybench.server.desktop`
  - `swissarmybench.server.desktop_shell`
