"""Browse lakes (the owner, 2027-01-01: "Walk a container or bucket, find every Delta table in it, and add
them to a connection in one step"): what the look found said in plain words, and the Delta tables chosen
written into the connection's own code, so it lists them from then on (however deep, with no walk to find
them).

The added tables are one marked section at the end of the connection's code (the app rewrites only that part;
everything above it is the user's, byte for byte):

    # ===== Delta tables added by Browse lakes (the app rewrites this part) =====
    ADDED_DELTA_TABLES = ["sales/orders", "finance/ledger"]
    ...
    conn = with_added_tables(conn, ADDED_DELTA_TABLES)
    # ===== end of the Delta tables added by Browse lakes =====

It wraps the connection's own listing (its `tables`), so a connection made long ago takes it too. Pure text
and rules: no I/O, no clock (the caller gives the time).
"""

from __future__ import annotations

import ast
import datetime
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from swissarmybench.domain import lakes

KINDS: tuple[str, ...] = (lakes.DELTA, lakes.DATALAKE, lakes.ONELAKE)  # the connections Browse lakes walks
START = "# ===== Delta tables added by Browse lakes (the app rewrites this part) ====="
END = "# ===== end of the Delta tables added by Browse lakes ====="
MAX_ADDED = 2_000

_WRAP = r'''

def with_added_tables(conn, paths):
    """The connection listing these Delta tables too (each a folder holding a _delta_log, below its place)."""
    listed = conn.tables

    def tables():
        if conn.found is None:
            try:
                found = listed()
            except LakeError:
                found = []
            known = {t["path"] for t in found}
            for path in paths:
                if path in known:
                    continue
                schema, _, name = path.rpartition("/")
                if schema.startswith("Tables/") or schema == "Tables":
                    schema = schema[len("Tables"):].strip("/")
                found.append({"schema": schema, "table": name, "kind": "delta", "format": "delta",
                              "path": path, "files": [], "size": 0, "partitions": []})
            conn.found = found
        return [dict(t) for t in conn.found]

    conn.tables = tables
    return conn
'''


class BrowseError(ValueError):
    """What cannot be added, in one sentence."""


def browsable(dialect: str | None) -> bool:
    return dialect in KINDS


def clean(path: Any) -> str:
    """A path below the connection's place: folders with /, no `..`."""
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p and p != "."]
    if ".." in parts:
        raise BrowseError("A path stays below the connection's place: no .. in it.")
    return "/".join(parts)


def added_in(code: str) -> list[str]:
    """The tables a connection's code already has added."""
    start, end = code.find(START), code.find(END)
    if start < 0 or end < start:
        return []
    found = re.search(r"^ADDED_DELTA_TABLES = (\[.*?\])$", code[start:end], re.MULTILINE | re.DOTALL)
    if not found:
        return []
    try:
        value = ast.literal_eval(found.group(1))
    except (ValueError, SyntaxError):
        return []
    return [str(v) for v in value] if isinstance(value, list) else []


def without_section(code: str) -> str:
    start, end = code.find(START), code.find(END)
    if start < 0 or end < start:
        return code
    return code[:start].rstrip("\n") + "\n" + code[end + len(END) :].lstrip("\n")


def with_added(code: str, paths: Iterable[str]) -> tuple[str, list[str]]:
    """The connection's code with these Delta tables added to the ones it had (sorted, each once), and which
    are new."""
    had = added_in(code)
    wanted = [clean(p) for p in paths]
    if not wanted or any(not p for p in wanted):
        raise BrowseError("Choose the Delta tables to add (their paths below the connection's place).")
    merged = sorted(set(had) | set(wanted), key=str.casefold)
    if len(merged) > MAX_ADDED:
        raise BrowseError(f"A connection takes at most {MAX_ADDED:,} added Delta tables.")
    new = sorted(set(wanted) - set(had), key=str.casefold)
    listed = "[\n" + "".join(f"    {p!r},\n" for p in merged) + "]"
    section = (
        f"{START}\nADDED_DELTA_TABLES = {listed}\n{_WRAP}\n\n"
        f"conn = with_added_tables(conn, ADDED_DELTA_TABLES)\n{END}\n"
    )
    return without_section(code).rstrip("\n") + "\n\n\n" + section, new


def size_words(size: Any) -> str:
    if not isinstance(size, int | float) or size <= 0:
        return ""
    value, unit = float(size), "bytes"
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            break
        value /= 1024
    return f"{value:,.0f} {unit}" if unit == "bytes" else f"{value:,.1f} {unit}"


def ago(stamp_ms: Any, now: datetime.datetime) -> str:
    if not isinstance(stamp_ms, int | float) or stamp_ms <= 0:
        return ""
    seconds = max(0.0, now.timestamp() - stamp_ms / 1000)
    for size, word in ((86_400, "day"), (3_600, "hour"), (60, "minute")):
        if seconds >= size:
            n = int(seconds // size)
            return f"{n} {word}{'' if n == 1 else 's'} ago"
    return "just now"


def rows(
    found: Mapping[str, Any], already: Sequence[str], listed: Sequence[str], now: datetime.datetime
) -> list[dict[str, Any]]:
    """What the look found, each with its words and whether the connection lists it already."""
    have = {p.casefold() for p in [*already, *listed]}
    out = []
    for t in found.get("tables") or []:
        path = str(t.get("path") or "")
        parts = [
            f"version {t['version']}" if isinstance(t.get("version"), int) else "",
            f"{t['columns']} column{'' if t.get('columns') == 1 else 's'}"
            if isinstance(t.get("columns"), int)
            else "",
            f"last commit {ago(t.get('timestamp'), now)}" if ago(t.get("timestamp"), now) else "",
            size_words(t.get("size")),
            f"partitioned by {', '.join(t['partitions'])}" if t.get("partitions") else "",
            str(t.get("problem") or ""),
        ]
        out.append(
            {
                "path": path,
                "name": str(t.get("name") or path.rsplit("/", 1)[-1]),
                "version": t.get("version"),
                "timestamp": t.get("timestamp"),
                "columns": t.get("columns"),
                "size": t.get("size"),
                "partitions": list(t.get("partitions") or []),
                "listed": path.casefold() in have,
                "words": " · ".join(p for p in parts if p),
            }
        )
    return out


def found_words(found: Mapping[str, Any], count: int) -> str:
    where = found.get("path") or "the connection's place"
    depth = found.get("depth")
    more = " (the first ones: there are more; look in a folder below)" if found.get("truncated") else ""
    if not count:
        return f"No Delta table under {where}, to a depth of {depth} folders."
    return (
        f"{count} Delta table{'' if count == 1 else 's'} under {where}, to a depth of {depth} folders{more}."
    )
