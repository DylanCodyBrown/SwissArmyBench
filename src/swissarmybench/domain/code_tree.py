"""The Files pane of the Notebooks and Scripts pages, on the right of the code since 2026-11-22 (the owner,
2026-11-21: "What it should have is a project file explorer to browse and open all project scripts" / "a by
module navigation tree on the left to navigate all of the scripts (except the notebooks)").

The Scripts page's tree: every .py of the project by module (`scripts/etl/load.py` is `etl.load`), in groups
(Your scripts, Project code: what the app makes and the pages), each module's outline by ast (classes, their
methods, functions, module constants); never a notebook. The Notebooks page's: the project's notebooks, one
list, data.ipynb first (every notebook a notebook: the owner, 2026-11-22, "we just have notebooks"). Pure
rules, no I/O: the files come in as (path inside the project, made, edited by hand).
"""

from __future__ import annotations

import ast
import posixpath
import re
from collections.abc import Iterable, Mapping
from typing import Any

from swissarmybench.domain import project_paths, text_documents, workbench_pages

# The groups in their order, each a folder of the tree.
SCRIPTS = "scripts"  # Your scripts: scripts/ and its packages
PROJECT = "project"  # Project code: data.py, the scaffold's modules, pages/*.py, the canvas's export
API = "api"  # Local sandbox API: API.py and its exports (exports/api/<target>/)
GROUP_WORDS: dict[str, str] = {SCRIPTS: "Your scripts", PROJECT: "Project code", API: "Local sandbox API"}
# What the app makes in a project, and from where (said in the tab's bar: "Made from data.ipynb").
_MADE_FROM: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^data\.py$"), "data.ipynb"),
    (re.compile(r"^pages/[^/]+\.py$"), "the app's canvas"),
    (re.compile(r"^exports/api/[^/]+/"), "API.py"),  # a local sandbox API's export (domain/api_targets.py)
    # The project scaffold's core files and the sandbox mirror (domain/scaffold.py MADE).
    (re.compile(r"^adapter\.py$"), "Swiss Army Bench's adapter"),
    (re.compile(r"^connections\.py$"), "the library's connections"),
    (re.compile(r"^sandbox_(data|connections)\.py$"), "the sandbox"),
)
_SKIP = re.compile(r"(^|/)(\.[^/]*|__pycache__|\.venv|venv|node_modules|builds)(/|$)")
_CONSTANT = re.compile(r"^[A-Z][A-Z0-9_]*$")
MAX_SYMBOLS = 400


def made_from(relative: str) -> str | None:
    """What a made file is made from ("data.ipynb"), or None for a file of the user's."""
    for pattern, source in _MADE_FROM:
        if pattern.match(relative):
            return source
    return None


def module_name(relative: str) -> str:
    """A .py's module as Python imports it: scripts/ is the scripts' root (`scripts/etl/load.py` is
    `etl.load`), a package's `__init__.py` is the package, anything else from the project's top."""
    path = relative.replace("\\", "/")
    if path.startswith("scripts/"):
        path = path[len("scripts/") :]
    stem = path[: -len(".py")] if path.endswith(".py") else path
    parts = [p for p in stem.split("/") if p]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) or "scripts"


def listed(relative: str) -> bool:
    """A file the tree shows: not hidden, not a cache, an environment or a launch's build."""
    return not _SKIP.search(relative.replace("\\", "/"))


# The files of the user's own the Scripts page sends to the trash (its Files pane's Delete): a module, a SQL
# file, a Power Query file.
OWN_ENDINGS: tuple[str, ...] = (".py", ".sql", ".pq", ".m")


def own_file(relative: str | None) -> bool:
    """A project file of the user's own (a path inside the project, or None for one outside it): shown in the
    tree, of a kind the Files pane deletes, and never a made file."""
    if relative is None or not relative:
        return False
    return relative.lower().endswith(OWN_ENDINGS) and listed(relative) and made_from(relative) is None


def outline(text: str) -> dict[str, Any]:
    """A module's symbols by ast, in their order: {"symbols": [{name, kind (class, function, method,
    constant), line, end, children}], "error": null or {line, message}} (a syntax error: no symbols; the page
    keeps the last outline it had)."""
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        return {"symbols": [], "error": {"line": error.lineno or 1, "message": error.msg}}
    symbols: list[dict[str, Any]] = []

    def symbol(
        node: ast.AST, name: str, kind: str, children: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        return {
            "name": name,
            "kind": kind,
            "line": getattr(node, "lineno", 1),
            "end": getattr(node, "end_lineno", None) or getattr(node, "lineno", 1),
            "children": children or [],
        }

    for node in tree.body:
        if len(symbols) >= MAX_SYMBOLS:
            break
        if isinstance(node, ast.ClassDef):
            methods = [
                symbol(m, m.name, "method")
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            symbols.append(symbol(node, node.name, "class", methods))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(symbol(node, node.name, "function"))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and _CONSTANT.match(target.id):
                    symbols.append(symbol(node, target.id, "constant"))
    return {"symbols": symbols, "error": None}


def script_tree(files: Iterable[tuple[str, str | None]], edited: Iterable[str] = ()) -> list[dict[str, Any]]:
    """The Scripts page's groups from the project's .py files ((path inside it, its text or None when not
    read)): Your scripts (scripts/ and its packages, folders kept), then Project code. Each file: path,
    name, module, made_from (a made file), edited (made but edited by hand), outline."""
    hand = set(edited)
    groups: dict[str, list[dict[str, Any]]] = {SCRIPTS: [], PROJECT: [], API: []}
    for relative, text in files:
        relative = relative.replace("\\", "/")
        if not relative.endswith(".py") or not listed(relative):
            continue
        group = (
            SCRIPTS
            if relative.startswith("scripts/")
            else API
            if relative == "API.py" or relative.startswith("exports/api/")
            else PROJECT
        )
        source = made_from(relative)
        groups[group].append(
            {
                "path": relative,
                "name": posixpath.basename(relative),
                "folder": posixpath.dirname(relative),
                "module": module_name(relative),
                "made_from": source,
                "edited": bool(source) and relative in hand,
                "read_only": bool(source) and relative not in hand,
                "outline": outline(text)["symbols"] if text is not None else [],
            }
        )
    out = []
    for key in (SCRIPTS, PROJECT, API):
        if key == API and not groups[API]:
            continue
        items = sorted(groups[key], key=lambda f: (f["folder"].casefold(), f["name"].casefold()))
        out.append({"id": key, "name": GROUP_WORDS[key], "files": items})
    return out


def notebook_tree(paths: Iterable[str]) -> list[dict[str, Any]]:
    """The Notebooks page's one group: every notebook, data.ipynb at the top first (the file data.py is made
    from; no kind of its own: the owner, 2026-11-22, "that concept is gone we just have notebooks")."""
    data: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    for relative in paths:
        relative = relative.replace("\\", "/")
        if not relative.lower().endswith(".ipynb") or not listed(relative):
            continue
        item = {"path": relative, "name": posixpath.basename(relative), "folder": posixpath.dirname(relative)}
        (data if relative.lower() == "data.ipynb" else rest).append(item)
    rest.sort(key=lambda f: (f["folder"].casefold(), f["name"].casefold()))
    return [{"id": "notebooks", "name": "Notebooks", "files": data + rest}]


STRUCTURES = "structures"
SQL = "sql"


def sql_group(paths: Iterable[str]) -> dict[str, Any] | None:
    """The Scripts page's SQL files group (the owner, 2026-11-24: "also we should allow .sql files"): every
    .sql of the project, by folder then name, each opening as a SQL tab (domain/sql_files.py). None when there
    are none."""
    files = []
    for relative in paths:
        relative = relative.replace("\\", "/")
        if not relative.lower().endswith(".sql") or not listed(relative):
            continue
        files.append(
            {"path": relative, "name": posixpath.basename(relative), "folder": posixpath.dirname(relative)}
        )
    if not files:
        return None
    files.sort(key=lambda f: (f["folder"].casefold(), f["name"].casefold()))
    return {"id": SQL, "name": "SQL files", "files": files, "kind": SQL}


POWER_QUERY = "powerquery"


def power_query_group(paths: Iterable[str]) -> dict[str, Any] | None:
    """The Scripts page's Power Query group (the owner, 2026-11-27: "Wish I had it as a supported language"):
    every .pq and .m file of the project, by folder then name, each opening as a Power Query tab
    (domain/m_files.py). None when there are none."""
    found = power_query_groups(paths, {})
    return found[0] if found else None


def power_query_groups(paths: Iterable[str], workbooks: Mapping[str, str]) -> list[dict[str, Any]]:
    """The Power Query group, then one group per Excel workbook that files are linked to (the owner,
    2026-11-28: "Excel's own Power Query"), named after the workbook: `workbooks` maps a linked file's path
    to its workbook's name (domain/workbook_queries.py). A linked file is listed under its workbook only."""
    plain: list[dict[str, Any]] = []
    linked: dict[str, list[dict[str, Any]]] = {}
    for relative in paths:
        relative = relative.replace("\\", "/")
        if not relative.lower().endswith((".pq", ".m")) or not listed(relative):
            continue
        file = {"path": relative, "name": posixpath.basename(relative), "folder": posixpath.dirname(relative)}
        workbook = workbooks.get(relative)
        (linked.setdefault(workbook, []) if workbook else plain).append(file)
    order = lambda f: (f["folder"].casefold(), f["name"].casefold())  # noqa: E731
    groups: list[dict[str, Any]] = []
    if plain:
        plain.sort(key=order)
        groups.append({"id": POWER_QUERY, "name": "Power Query", "files": plain, "kind": POWER_QUERY})
    for workbook in sorted(linked, key=str.casefold):
        files = sorted(linked[workbook], key=order)
        groups.append(
            {"id": f"workbook:{workbook}", "name": workbook, "files": files, "kind": POWER_QUERY,
             "workbook": workbook}
        )  # fmt: skip
    return groups


TEXT = "text"
_TEXT_ENDINGS: tuple[str, ...] = text_documents.ENDINGS


# The docs listed first, in this order (the project's own page, then the app's outline of it).
DOCS_FIRST: tuple[str, ...] = ("readme.md", "architecture.md")


def docs(paths: Iterable[str]) -> list[str]:
    """The project's documentation files (the owner, 2026-11-27: "The idea is the context documentation for a
    project can be created and edited"): every Markdown, HTML, SVG, Mermaid, chart spec and plain text file
    wherever it sits, README.md and ARCHITECTURE.md first, then by folder and name."""
    found = []
    for relative in paths:
        relative = relative.replace("\\", "/")
        if relative.lower().endswith(_TEXT_ENDINGS) and listed(relative):
            found.append(relative)

    def order(relative: str) -> tuple[int, str, str]:
        lowered = relative.lower()
        first = DOCS_FIRST.index(lowered) if lowered in DOCS_FIRST else len(DOCS_FIRST)
        return first, posixpath.dirname(relative).casefold(), posixpath.basename(relative).casefold()

    return sorted(found, key=order)


def text_group(paths: Iterable[str]) -> dict[str, Any] | None:
    """The Scripts page's Docs group (2026-11-27; its id stays `text`): the project's documentation files
    (docs), each a tab with its Preview. None when there are none."""
    files = [
        {"path": relative, "name": posixpath.basename(relative), "folder": posixpath.dirname(relative)}
        for relative in docs(paths)
    ]
    if not files:
        return None
    return {"id": TEXT, "name": "Docs", "files": files, "kind": TEXT}


def structure_group(paths: Iterable[str]) -> dict[str, Any] | None:
    """Both pages' Structures group (2026-11-22, the owner: "I want it beside the ide so you can search and
    explore"): the project's JSON, YAML, XML and TOML files at its top and in its structures/ folder, each
    opening as a tab beside the code; never an app's canvas, a workbook design or the app's .sab/ state.
    None when there are none."""
    files = []
    for relative in paths:
        relative = relative.replace("\\", "/")
        if not workbench_pages.is_structure_path(relative) or not listed(relative):
            continue
        if "/" in relative and not relative.startswith("structures/"):
            continue
        name, folder = posixpath.basename(relative), posixpath.dirname(relative)
        files.append({"path": relative, "name": name, "folder": folder})
    if not files:
        return None
    files.sort(key=lambda f: (f["folder"].casefold(), f["name"].casefold()))
    return {"id": STRUCTURES, "name": "Structures", "files": files, "kind": "structure"}


# The library's code (the owner, 2026-11-21: "this is meant to expose the high level code of everything in the
# app for fine tuning"): its folders as groups of the Scripts page's tree; blades are the Blades pane's.
LIBRARY_GROUPS: tuple[tuple[str, str], ...] = (
    ("connections", "Connections"),
    ("apis", "APIs"),
    ("vaults", "Key vaults"),
    ("widgets", "Widgets"),
)


def library_tree(root: str | None, paths: Iterable[str]) -> list[dict[str, Any]]:
    """The library's .py files (whole paths under `root`) as groups: Connections, APIs, Key vaults, Widgets
    (the last once the library has the folder). Each file editable in place; the app reads it on its next
    use."""
    if not root:
        return []
    found: dict[str, list[dict[str, Any]]] = {key: [] for key, _ in LIBRARY_GROUPS}
    for full in paths:
        relative = project_paths.relative_in(full, root)
        if relative is None or not relative.endswith(".py") or not listed(relative):
            continue
        top = relative.split("/", 1)[0]
        if top not in found:
            continue
        name = posixpath.basename(relative)
        found[top].append(
            {
                "path": relative,
                "full": full,
                "name": name,
                "folder": posixpath.dirname(relative),
                "module": name[: -len(".blade.py")] if name.endswith(".blade.py") else name[: -len(".py")],
                "made_from": None,
                "edited": False,
                "read_only": False,
                "library": True,
                "outline": [],
            }
        )
    return [
        {
            "id": f"library-{key}",
            "name": words,
            "files": sorted(found[key], key=lambda f: f["path"].casefold()),
        }
        for key, words in LIBRARY_GROUPS
        if found[key] or key != "widgets"
    ]


def generated_group(tables: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """What the app generates, read-only, shown so it can be seen: each open table's transformations as one
    DuckDB query (its read-only cell's text), with Fine-tune as a script."""
    files = [
        {
            "path": f"{t['name']} (transformations)",
            "full": f"table:{t['name']}",
            "name": str(t["name"]),
            "folder": "",
            "module": str(t["name"]),
            "made_from": "its steps on the Tables page",
            "edited": False,
            "read_only": True,
            "item": f"table:{t['name']}",
            "text": t.get("code") or "",
            "actions": [{"id": "fine-tune", "label": "Fine-tune as a script"}],
            "outline": [],
        }
        for t in tables
    ]
    return {"id": "generated", "name": "Generated (read-only)", "files": files}


def fine_tune_name(table: str, taken: Iterable[str]) -> str:
    """scripts/<table>_tuned.py, the first free name (a number after it when taken)."""
    stem = "".join(c if c.isalnum() or c == "_" else "_" for c in table.lower()).strip("_") or "table"
    used = {t.casefold() for t in taken}
    name, n = f"scripts/{stem}_tuned.py", 2
    while name.casefold() in used:
        name, n = f"scripts/{stem}_tuned_{n}.py", n + 1
    return name
