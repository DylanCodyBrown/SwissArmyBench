"""Every table has a script (the owner, 2026-12-03: "every table should have a sql script of some kind to
attach to even if that is a select * from"), and a file opened as a table is asked once how ("we should be
saving local links for files drug in as a pointer. but I think we should ask the user if they want to import
the data or save as a live connection to the file").

A table's script is a .sql file named after it (scripts/<table>.sql: the name a .sql file's run gives its
table, domain/sql_files.py), so the Workbench's tab of the file is the table's: its Script is the file, its
Output the table. A table a query made keeps that query; any other gets a small one:

- a file: a pointer to it where it lives, `SELECT * FROM 'C:/data/orders.csv'` (a file inside the open project
  written relative to the project: `'data/orders.csv'`; a workbook's sheet after a `#`); its run reads the
  file again;
- anything else (a push from Python, a paste kept in memory, a sample, an analysis's rows): `SELECT * FROM
  orders`, the table as it arrived; its run shows it as it is (it cannot read itself again).

The modes of a file opened as a table: `live` (the default: the script points at the file where it is) or
`import` (the file copied into the open project's data/ folder first, the script pointing at the copy; a paste
written there as data/<name>.csv). Pure rules, no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from swissarmybench.domain.table_cells import Origin

LIVE: str = "live"
IMPORT: str = "import"
MODES: tuple[str, ...] = (LIVE, IMPORT)
DATA_FOLDER: str = "data"
SHEET_MARK: str = "#"

# The files a pointer may name (adapters/datasets.py's readers), matched against its lower-cased name.
DATA_SUFFIXES: tuple[str, ...] = (
    ".csv",
    ".tsv",
    ".txt",
    ".parquet",
    ".json",
    ".jsonl",
    ".ndjson",
    ".arrow",
    ".feather",
    ".xlsx",
    ".xlsm",
)
NO_PROJECT: str = (
    "Import copies the data into the open project's data/ folder: open a project first, or choose a live "
    "connection to the file."
)
NO_PATH: str = (
    "A dropped file has no place on this computer the page can see: import it into the project, or open it "
    "with Open a file as a table… for a live connection."
)
MODE_WORDS: str = (
    'mode is "live" (point at the file where it is) or "import" (copy it into the project\'s data/).'
)

# A file named where a table goes: FROM or JOIN, then the file's path in single (or double) quotes.
_POINTER = re.compile(r"(?i)(\bFROM|\bJOIN)(\s+)'((?:[^']|'')+)'")
_COMMENT_LINE = re.compile(r"^\s*--.*$", re.MULTILINE)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_ONLY_FILE = re.compile(r"(?is)^\s*SELECT\s+\*\s+FROM\s+'((?:[^']|'')+)'\s*;?\s*$")
_ONLY_TABLE = re.compile(r'(?is)^\s*SELECT\s+\*\s+FROM\s+("?)([A-Za-z0-9_-]+)\1\s*;?\s*$')


def mode_of(value: Any) -> str:
    """The mode asked for: none is live; anything but live or import is refused with its words."""
    if value is None or value == "":
        return LIVE
    if isinstance(value, str) and value.strip().lower() in MODES:
        return value.strip().lower()
    raise ValueError(MODE_WORDS)


@dataclass(frozen=True)
class Pointer:
    """A file a script names: its path as written (relative to the project, or whole), a workbook's sheet."""

    path: str
    sheet: str | None = None


def is_data_file(name: str) -> bool:
    """A file name a pointer may read (its sheet, after `#`, left aside)."""
    base = name.split(SHEET_MARK, 1)[0].lower()
    return base.endswith(DATA_SUFFIXES)


def _plain(text: str) -> str:
    return _COMMENT_LINE.sub("", _BLOCK_COMMENT.sub(" ", text))


def _pointer(written: str) -> Pointer:
    text = written.replace("''", "'")
    base, mark, sheet = text.partition(SHEET_MARK)
    if mark and base.lower().endswith((".xlsx", ".xlsm")) and sheet:
        return Pointer(base, sheet)
    return Pointer(text)


def only_file(sql: str) -> Pointer | None:
    """The file of a script that is one pointer and nothing else (`SELECT * FROM 'orders.csv'`): its run reads
    the file again as the table, as Open a file as a table does. None for any other query."""
    found = _ONLY_FILE.match(_plain(sql))
    if found is None or not is_data_file(found.group(1).replace("''", "'")):
        return None
    return _pointer(found.group(1))


def reads_only(sql: str, table: str) -> bool:
    """Whether the query is `SELECT * FROM <table>` alone: a table's own script that shows it as it is."""
    found = _ONLY_TABLE.match(_plain(sql))
    return found is not None and found.group(2).casefold() == table.casefold()


def file_names(sql: str) -> list[Pointer]:
    """The files a query names after FROM or JOIN (each once, in order): the data files only."""
    seen: list[Pointer] = []
    for found in _POINTER.finditer(sql):
        written = found.group(3)
        if is_data_file(written.replace("''", "'")):
            pointer = _pointer(written)
            if pointer not in seen:
                seen.append(pointer)
    return seen


def file_alias(index: int) -> str:
    """The name a query's file is read under in DuckDB (the file's rows registered as a table)."""
    return f"sab_file_{index}"


def with_aliases(sql: str, pointers: list[Pointer]) -> str:
    """The query with each data file it names replaced by its alias (file_alias of its place in pointers)."""

    def swap(found: re.Match[str]) -> str:
        written = found.group(3)
        if not is_data_file(written.replace("''", "'")):
            return found.group(0)
        pointer = _pointer(written)
        if pointer not in pointers:
            return found.group(0)
        return f"{found.group(1)}{found.group(2)}{file_alias(pointers.index(pointer) + 1)}"

    return _POINTER.sub(swap, sql)


def _is_absolute(path: str) -> bool:
    return path.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:[\\/]", path))


def resolved(path: str, project: str | None, script_folder: str | None) -> str:
    """A pointer's path on this computer: whole as written, else from the open project's folder (else the
    script's own folder)."""
    if _is_absolute(path) or path.startswith("${"):
        return path
    base = project or script_folder
    if not base:
        return path
    return base.rstrip("\\/") + "/" + path.replace("\\", "/")


def written(path: str, project: str | None) -> str:
    """A file's path as its pointer writes it: relative to the open project when it is inside it (with /),
    else whole."""
    if project:
        root = project.replace("\\", "/").rstrip("/") + "/"
        plain = path.replace("\\", "/")
        if plain.casefold().startswith(root.casefold()):
            return plain[len(root) :]
    return path


def folder_of(path: str | None) -> str | None:
    """The folder a script lives in (either separator), for a pointer written relative to it; else None."""
    if not path:
        return None
    cut = max(path.rfind("/"), path.rfind("\\"))
    return path[:cut] if cut > 0 else None


def _quoted_path(path: str) -> str:
    return "'" + path.replace("'", "''") + "'"


def _quoted_name(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else '"' + name.replace('"', '""') + '"'


_WHERE_WORDS: dict[str, str] = {
    "python": "pushed from Python",
    "paste": "pasted",
    "dropped": "dropped on the page",
    "sample": "the made-up sample data",
    "structure": "read from a structure",
    "sandbox": "the project's sandbox",
    "connection": "read from a connection",
}


def script_for(table: str, origin: Origin | None, project: str | None) -> str:
    """The script of a table no query made: a pointer to its file, else the table as it arrived."""
    if origin is not None and origin.kind == "file" and origin.path:
        path = written(origin.path, project)
        where = path + (SHEET_MARK + origin.sheet if origin.sheet else "")
        return (
            f"-- {table}: a live connection to the file. Run it (F5) to read the file again.\n"
            f"SELECT * FROM {_quoted_path(where)}\n"
        )
    words = _WHERE_WORDS.get(origin.kind if origin is not None else "", "kept as it arrived")
    return (
        f"-- {table}: {words}. Its rows are kept as they arrived; this file shows them.\n"
        f"SELECT * FROM {_quoted_name(table)}\n"
    )


def imported_path(project: str, name: str, filename: str) -> str:
    """Where an imported file goes: the project's data/<table name><the file's ending> (a paste: .csv)."""
    leaf = re.split(r"[\\/]", filename or "")[-1]
    dot = leaf.rfind(".")
    ending = leaf[dot:].lower() if dot > 0 else ".csv"
    if not ending.endswith(DATA_SUFFIXES):
        ending = ".csv"
    return f"{project.rstrip(chr(92) + '/')}/{DATA_FOLDER}/{name}{ending}"
