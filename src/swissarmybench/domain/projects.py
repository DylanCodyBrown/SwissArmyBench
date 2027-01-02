"""Projects: data first (docs/ideas.md, "Projects: a data-first IDE", 2026-11-15).

A project is a folder. It always starts with the data:

    sales/
      data.ipynb         the data's canvas: the tables' read-only cells, blade cells, and the user's
                         own code cells that shape variables. The user works here
      data.py            its EXPORT: data.ipynb's code cells in order. Never edited by hand
      *.ipynb, *.py      any number of other notebooks and scripts (analysis, mock-ups): optional
      requirements.txt

A table's read-only cell lives in data.ipynb; every other notebook and script starts with
`from data import ...`, so a table has one text. Pure rules, no I/O:

  export    data.py from data.ipynb's cells: the code cells in order (a table's cell as it stands:
            its load, then the grid's steps as one DuckDB query); Markdown, outputs, SQL, DAX and HTML
            cells and IPython's own lines (%magic, !command) left out. A table the app cannot read
            again (pasted, dropped, sent from Python) is a clearly marked stub: no rows are ever
            written. It runs once and is kept (functools.cache)
  names     what `from data import` can give: the names its cells make
  zip       a notebook for a zip: its outputs dropped and a pasted table's rows taken out
  rows      which tables' rows a notebook's cells hold (a small paste written out): what the agent
            may write to disk only on the user's Allow (docs/ideas.md, 2026-11-15)
  files     which of a folder's files the Workbench opens, data first; requirements
"""

from __future__ import annotations

import ast
import json
import keyword
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from swissarmybench.domain import cell_facts, dictionary, table_cells
from swissarmybench.domain.code_tree import made_from
from swissarmybench.domain.codegen import variable_name

DATA_NOTEBOOK: str = "data.ipynb"
DATA_FILE: str = "data.py"
REQUIREMENTS_FILE: str = "requirements.txt"
# The project's type (Plans/editions.plan.md: "a project folder's .sab/project.json records its type"):
# the base's "bi" or a folder extension's. It sets the project's mode.
TYPE_FILE: str = ".sab/project.json"
BASE_TYPE: str = "bi"
_TYPE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
MAX_NAME: int = 60
MAX_FILES: int = 200
_FOLDER = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]+$")
# A table's cell that cannot read the table again: the notes domain/table_cells.py writes for a table
# no code made and no file or connection gives, and a small paste's rows written out.
_NO_LOAD = re.compile(
    r"^# .+ was (?:made outside this file|dropped on the page|pasted into the (?:app|grid)|opened from) ",
    re.M,
)
_PASTED = re.compile(r"\bFROM \(VALUES\b[\s\S]*\) AS pasted\(")
_IPYTHON = re.compile(r"^\s*[%!?]")


class ProjectError(ValueError):
    """A project that cannot be made or exported as asked (the message says why)."""


def check_folder_name(name: str) -> str:
    """A new project's folder name (or a notebook's): one name, nothing a file system refuses."""
    said = name.strip() if isinstance(name, str) else ""
    if not said or len(said) > MAX_NAME or not _FOLDER.match(said) or said in (".", ".."):
        raise ProjectError("A name here is a file's or folder's own: one name, at most 60 characters.")
    return said


def check_type(value: object) -> str:
    """A project type's id (bi, or a folder extension's): lower-case letters, digits, _ and -."""
    if value is None or value == "":
        return BASE_TYPE
    if not isinstance(value, str) or not _TYPE.match(value.strip().lower()):
        raise ProjectError("A project's type is its id: bi, or a folder extension's.")
    return value.strip().lower()


# The project types that went, each with why (the owner, 2026-12-03: "Pull the streamlit and powerapps canvas
# out of the app. This is going to be for data analysis and modeling only."; then 2027-01-01: "I want to make
# swiss army bench about data modeling only", Accounting and Power BI chosen to go): such a project is refused
# when opened, its files never touched.
APPS_GONE = "Swiss Army Bench no longer builds apps (it is for data analysis and modeling only)"
MODELING_ONLY = "Swiss Army Bench is for data modeling only now"
GONE_TYPES: dict[str, tuple[str, str]] = {
    "streamlit": ("a Streamlit app project", APPS_GONE),
    "codeapp": ("a Power Apps code app project", APPS_GONE),
    "accounting": ("an Accounting workbook project", f"{MODELING_ONLY}, and its Accounting feature went"),
    "powerbi": ("a Power BI project", f"{MODELING_ONLY}, and its Power BI feature went"),
}


def gone_type(project_type: str | None) -> str | None:
    """The one sentence a project of a type that went is refused with; None: its type is still here."""
    found = GONE_TYPES.get(str(project_type or ""))
    if found is None:
        return None
    words, why = found
    return f"This is {words}; {why}."


def type_file(project_type: str) -> str:
    """.sab/project.json's text for a project of this type."""
    return json.dumps({"type": check_type(project_type)}, indent=2) + "\n"


def read_type(text: str | None) -> str:
    """The type .sab/project.json names; the base's when there is none, or it does not read."""
    if not text:
        return BASE_TYPE
    try:
        found = json.loads(text)
        return check_type(found.get("type") if isinstance(found, dict) else None)
    except (ValueError, ProjectError):
        return BASE_TYPE


@dataclass(frozen=True)
class DataCell:
    """A cell of data.ipynb, as the export reads it."""

    kind: str  # code, sql, dax, html, markdown
    source: str
    role: str = ""  # its part in the Tables group (domain/table_cells.py)
    table: str | None = None
    number: int | None = None
    connection: str | None = None  # a SQL cell's line after %%sql: `Warehouse -> orders`, `-> monthly`


@dataclass(frozen=True)
class DataModule:
    text: str
    names: tuple[str, ...]  # what `from data import` gives
    fill_in: tuple[str, ...]  # the tables left as stubs
    skipped: tuple[str, ...]  # what was left out, in words


HEAD: str = '''\
"""{title}: its data, exported from data.ipynb by Swiss Army Bench. Do not edit: change data.ipynb.

    from data import {example}

No rows and no passwords are kept here: each table is read again the way it was loaded.
"""
import functools

_once = functools.cache  # it runs once and is kept
'''


def _wraps(code: str) -> bool:
    """The code can sit inside a function: whole Python, no `import *`, no `global`."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Global | ast.Nonlocal):
            return False
        if isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names):
            return False
        if isinstance(node, ast.Return | ast.Yield | ast.YieldFrom | ast.Await) and not _inside_function(
            tree, node
        ):
            return False
    return True


def _inside_function(tree: ast.AST, target: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) and any(
            child is target for child in ast.walk(node)
        ):
            return True
    return False


_SQL_TARGET = re.compile(r"^(?P<name>.*?)(?:^|\s+)->\s*(?P<target>[A-Za-z_]\w*)(?:\s+--grid)?\s*$")


def _sql_kept(cell: DataCell) -> str | None:
    """A SQL cell that keeps its result as a variable, as Python: `orders = sab.sql("Warehouse", ...)` (no
    connection: DuckDB over this Python's tables and the connections' tables it names). None otherwise."""
    found = _SQL_TARGET.match((cell.connection or "").strip())
    if found is None or not cell.source.strip() or keyword.iskeyword(found["target"]):
        return None
    name = found["name"].strip()
    query = cell.source.strip("\n").replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    called = f'{json.dumps(name)}, """\n{query}\n"""' if name else f'"""\n{query}\n"""'
    return f"import swissarmybench as sab\n\n{found['target']} = sab.sql({called})"


def _stub(table: str, variable: str, why: str) -> str:
    return (
        f"# ===== FILL IN: {table} =====\n"
        f"# {why} No rows are kept here.\n"
        f"# In data.ipynb, add a cell above this table's cell that reads it ({variable} = ...).\n"
        f"{variable} = None"
    )


def data_module(
    title: str, cells: Sequence[DataCell], descriptions: Mapping[str, Any] | None = None
) -> DataModule:
    """data.py: data.ipynb's code cells in order, as one module. `descriptions`: its data dictionary,
    written as comments under the module's first lines."""
    parts: list[str] = []
    skipped: list[str] = []
    fill_in: list[str] = []
    code_cells = [c for c in cells if c.kind == "code" and c.role not in ("tables", "table")]
    for cell in cells:
        label = f"cell {cell.number}" if cell.number is not None else "a cell"
        if cell.kind == "markdown" or cell.role in ("tables", "table") or not cell.source.strip():
            continue
        if cell.kind == "sql" and (kept := _sql_kept(cell)) is not None:
            # A SQL cell that keeps its result (`%%sql Warehouse -> orders`): the same query by sab.sql, so
            # the cells after it that read `orders` find it (test app one, 2026-11-22: data.py named a
            # result no line of it made).
            parts.append(f"# cell {cell.number}" if cell.number is not None else "# a cell")
            parts[-1] += "\n" + kept
            continue
        if cell.kind != "code":
            skipped.append(
                f"{label}: a {cell.kind.upper()} cell is not Python (run it into a table instead)."
            )
            continue
        source = table_cells.split_uses(cell.source)[1].strip("\n")
        if cell.role == "transformations" and cell.table:
            variable = variable_name(cell.table)
            found = _NO_LOAD.search(source)
            pasted = _PASTED.search(source) is not None
            if found or pasted:
                why = "It was pasted into the app." if not found else found.group(0)[2:].strip() + "..."
                why = f"{cell.table} cannot be read again by the app. {why}".replace("...", ".")
                # Without a cell of the user's that makes it, there is nothing to transform yet.
                made_above = any(
                    variable in table_cells.facts(c.source).made
                    for c in code_cells
                    if c.role != "transformations"
                )
                if pasted and made_above:
                    # Its cell holds the pasted rows: left out (no rows leave), the user's cell stays.
                    skipped.append(f"{label}: {cell.table}'s cell holds the rows pasted into the app.")
                    continue
                if not made_above:
                    parts.append(_stub(cell.table, variable, why.split("\n")[0]))
                    fill_in.append(cell.table)
                    continue
        lines = source.split("\n")
        if any(_IPYTHON.match(line) for line in lines):
            try:
                ast.parse(source)
            except SyntaxError:
                lines = [f"# {line}" if _IPYTHON.match(line) else line for line in lines]
                skipped.append(f"{label}: IPython's own lines (%magic, !command) are left out.")
        said = f"# cell {cell.number}" if cell.number is not None else "# a cell"
        if cell.role == "transformations" and cell.table:
            said += f": {cell.table}"
        parts.append(said + "\n" + "\n".join(lines))
    body = "\n\n".join(parts)
    names = _names(body)
    example = ", ".join(names[:2]) or "orders"
    head = HEAD.format(title=title.replace('"""', "'''"), example=example)
    described = dictionary.comments(descriptions or {}, [c.table for c in cells if c.table])
    if described:
        head += "\n" + "\n".join(described) + "\n"
    if not parts:
        return DataModule(head, (), tuple(fill_in), tuple(skipped))
    if _wraps(body):
        text = (
            f"{head}\n\n@_once\ndef _load():\n{cell_facts.indented(body)}\n\n"
            '    return {name: value for name, value in locals().items() if not name.startswith("_")}\n\n\n'
            "globals().update(_load())\n"
        )
    else:
        # Code that cannot sit in a function runs as the module itself: Python keeps a module once
        # it is imported.
        text = f"{head}\n\n{body}\n"
    return DataModule(text, tuple(names), tuple(fill_in), tuple(skipped))


def _names(code: str) -> list[str]:
    """The names the code makes at its top level (what `from data import` can give): variables and
    functions, not the modules it imports."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return []
    modules = {
        (alias.asname or alias.name).split(".")[0]
        for node in tree.body
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    made = table_cells.facts(code).made
    return [name for name in made if not name.startswith("_") and name not in modules]


def _holds_rows(cell: DataCell) -> bool:
    """A table's read-only cell with a small paste's rows written out in it."""
    return cell.role == "transformations" and bool(cell.table) and _PASTED.search(cell.source) is not None


def tables_with_rows(cells: Sequence[DataCell]) -> list[str]:
    """The tables whose rows these cells hold, written out (a small paste's read-only cell), in order.
    A notebook made of these cells writes those rows to disk."""
    return list(dict.fromkeys(cell.table for cell in cells if cell.table and _holds_rows(cell)))


def without_rows(cells: Sequence[DataCell]) -> list[DataCell]:
    """A notebook's cells for a zip: a pasted table's rows (written out in its read-only cell) taken
    out. (Outputs are dropped by the caller: they show rows too.)"""
    out: list[DataCell] = []
    for cell in cells:
        if cell.table and _holds_rows(cell):
            variable = variable_name(cell.table)
            stub = _stub(cell.table, variable, f"{cell.table} was pasted into the app.")
            out.append(DataCell(cell.kind, stub, cell.role, cell.table, cell.number))
        else:
            out.append(cell)
    return out


def data_requirements(text: str) -> list[str]:
    """What data.py needs installed, by what its code says."""
    needed = ["pandas"]
    if re.search(r"\b(?:duckdb|ddb)\.", text):
        needed.append("duckdb")
    if "read_excel" in text:
        needed.append("openpyxl")
    if re.search(r"\bsab\.", text):
        needed.append(
            "# swissarmybench: install Swiss Army Bench's wheel (data.py reads through one of its "
            "connections or blades)"
        )
    return needed


def merged_requirements(held: str | None, needed: Sequence[str]) -> str:
    """requirements.txt with what is needed added: the lines it already holds stay as they are."""
    lines = (held or "").rstrip("\n").split("\n") if (held or "").strip() else []
    have = {re.split(r"[<>=!~ \[;#]", line.strip())[0].lower() for line in lines if not line.startswith("#")}
    notes = {line.split(":")[0] for line in lines if line.startswith("#")}
    for line in needed:
        if line.startswith("#"):
            if line.split(":")[0] not in notes:
                lines.append(line)
        elif re.split(r"[<>=!~ \[;]", line)[0].lower() not in have:
            lines.append(line)
    return "\n".join(lines) + "\n"


def folder_title(path: str | None) -> str:
    """A project's name from its folder's path: `C:/work/Sales` -> `Sales`."""
    return re.split(r"[\\/]", (path or "").rstrip("\\/"))[-1] or "project"


def project_files(names: Iterable[str]) -> list[str]:
    """Which of a project folder's files the Workbench opens, in order: data.ipynb first, then the
    app's canvas, then the other notebooks, then scripts. data.py is an export: it is not opened, and
    neither are the project scaffold's other made files (adapter.py, connections.py, the sandbox mirror:
    domain/code_tree.py made_from; the Scripts page lists them under Project code)."""

    def rank(name: str) -> int:
        lowered = name.lower()
        if lowered == DATA_NOTEBOOK:
            return 0
        if lowered.endswith((".canvas.json", ".stapp.json", ".design.json")):
            return 1
        return 2 if lowered.endswith(".ipynb") else 3

    wanted = [
        n
        for n in set(names)
        if n.lower().endswith((".py", ".ipynb", ".canvas.json", ".stapp.json", ".design.json"))
        and not n.startswith(".")
        and n.lower() != DATA_FILE
        and made_from(n) is None
    ]
    return sorted(wanted, key=lambda n: (rank(n), n.lower()))[:MAX_FILES]
