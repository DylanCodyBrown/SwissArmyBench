"""The query history (the owner, 2026-11-29: "I wish we could have a query history and tie it to a table so
when a project and its tables are reopened we can read the SQL that created that table and how out of date it
is along with an option to open as a script, diff against a current script, or copy the query"; asked, "Every
query run" and all three of "Time since it ran", "Script changed since" and "Source data changed").

Every query that runs through the app is one entry: its text exactly as written (`${NAME}` as written, never
resolved), its language and connection, where it came from (a file and its line, a notebook and its cell, the
agent, a table's reopen...), when it ran (UTC), how long it took, who ran it, the outcome (a count of rows, or
the error's one sentence with its quoted values taken out), the table it made, and a fingerprint of its
script's text at that moment. NEVER a row, a value, a parameter's value, a secret or a password.

In a project each entry is one small file, `.sab/queries/<UTC time>-<id>.json`, byte-stable (sorted keys), so
two computers on a team folder never write the same file. The last KEEP runs are kept, oldest dropped first;
every table's most recent making run is never dropped while the table is in the project (prune).

How out of date a table is, in plain words and this order (staleness): the time since it ran (always), its
script changed since (or gone), and its source's newer data (or "Not known for this source": never a guess).
Pure rules: no I/O, no clock (the times are given)."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

FORMAT: int = 1
FOLDER: str = ".sab/queries"
KEEP: int = 1000  # runs kept per project (and in memory with none open)
LANGUAGES: tuple[str, ...] = ("sql", "m", "dax")
# Where a run came from: a .sql or .pq file (path, line), a notebook's or script's cell (path, cell), the
# agent's
# SQL, the SQL box, the "+" tab's query, a connection table's read, a project's reopening (made_by: the run it
# repeats), a Workbench kernel with no document known.
SOURCE_KINDS: tuple[str, ...] = ("file", "cell", "agent", "box", "tab", "read", "reopen", "kernel")
FILTERS: tuple[str, ...] = ("made", "failed", "agent")
MAX_TEXT: int = 200_000
MAX_ERROR: int = 300
_ID = re.compile(r"^[a-z0-9]{6,32}$")
_QUOTED = re.compile(r"'(?:[^']|'')*'")
_BRACKETED = re.compile(r"\[([^\]\n]{1,200})\]\s*\.")
NOT_KNOWN: str = "Not known for this source"


class HistoryError(ValueError):
    """A request the history cannot answer (why, in words)."""


@dataclass(frozen=True)
class Entry:
    """One query run. Never a row or a value: its text as written, names, times, a count."""

    id: str
    ran_at: float  # seconds since the epoch, UTC
    text: str
    language: str = "sql"
    connection: str | None = None
    source: Mapping[str, Any] = field(default_factory=dict)
    who: str = "user"  # user or agent
    ms: int = 0
    rows: int | None = None
    error: str | None = None
    table: str | None = None  # the table it made
    script: str | None = None  # sha256 of the script's text when it ran

    @property
    def made(self) -> bool:
        return bool(self.table) and self.error is None

    @property
    def maker(self) -> Mapping[str, Any]:
        """Where the query was written: a reopen's is the run it repeats."""
        made_by = self.source.get("made_by")
        return (
            made_by if self.source.get("kind") == "reopen" and isinstance(made_by, Mapping) else self.source
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "id": self.id,
            "ran_at": iso(self.ran_at),
            "text": self.text,
            "language": self.language,
            "connection": self.connection,
            "source": dict(self.source),
            "who": self.who,
            "ms": self.ms,
            "rows": self.rows,
            "error": self.error,
            "table": self.table,
            "script": self.script,
        }


def fingerprint(text: str) -> str:
    """A script's text as one sha256 (its line ends as \\n, so a file read back gives the same)."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def iso(seconds: float) -> str:
    """A time as the file has it: UTC, to the millisecond."""
    moment = datetime.fromtimestamp(seconds, UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def from_iso(text: str) -> float:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC).timestamp()
    except (TypeError, ValueError):
        raise HistoryError("A history entry's time is not one this version reads.") from None


def text_of(entry: Entry) -> str:
    """The entry's file: the same bytes for the same entry (sorted keys, one line end)."""
    return json.dumps(entry.to_json(), sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def file_name(entry: Entry) -> str:
    """`<UTC time>-<id>.json`: sorted by name is sorted by time; two computers never pick one name."""
    moment = datetime.fromtimestamp(entry.ran_at, UTC)
    return moment.strftime("%Y%m%dT%H%M%S") + f"{moment.microsecond // 1000:03d}Z-{entry.id}.json"


def _short(value: Any, most: int) -> str | None:
    return value[:most] if isinstance(value, str) and value else None


def _source(raw: Any) -> dict[str, Any]:
    """A source's names only: kind, path, line, cell, table, made_by (a reopen's)."""
    if not isinstance(raw, Mapping) or raw.get("kind") not in SOURCE_KINDS:
        return {"kind": "kernel"}
    out: dict[str, Any] = {"kind": raw["kind"]}
    for key in ("path", "table"):
        if isinstance(raw.get(key), str) and raw[key]:
            out[key] = raw[key][:1000]
    for key in ("line", "cell"):
        if isinstance(raw.get(key), int) and not isinstance(raw.get(key), bool) and raw[key] > 0:
            out[key] = raw[key]
    if raw["kind"] == "reopen" and isinstance(raw.get("made_by"), Mapping):
        made_by = _source(raw["made_by"])
        if made_by.get("kind") != "reopen":
            out["made_by"] = made_by
    return out


def entry(
    entry_id: str,
    ran_at: float,
    text: str,
    language: str = "sql",
    connection: str | None = None,
    source: Mapping[str, Any] | None = None,
    who: str = "user",
    ms: float = 0,
    rows: int | None = None,
    error: str | None = None,
    table: str | None = None,
    script: str | None = None,
) -> Entry:
    """An entry checked: the text cut at MAX_TEXT, its error's one sentence, quoted values out."""
    if not _ID.match(entry_id):
        raise HistoryError("A history entry's id is letters and digits.")
    if language not in LANGUAGES:
        raise HistoryError(f"A query's language is one of {', '.join(LANGUAGES)}.")
    return Entry(
        id=entry_id,
        ran_at=float(ran_at),
        text=text[:MAX_TEXT],
        language=language,
        connection=_short(connection, 200),
        source=_source(source or {"kind": "kernel"}),
        who="agent" if who == "agent" else "user",
        ms=max(0, round(ms)),
        rows=rows if isinstance(rows, int) and not isinstance(rows, bool) and rows >= 0 else None,
        error=error_words(error) if error else None,
        table=_short(table, 64),
        script=_short(script, 64),
    )


def error_words(said: str) -> str:
    """An error's one sentence, its quoted values taken out ('Acme' is a value; "orders" a name)."""
    line = said.strip().split("\n", 1)[0].strip()
    line = _QUOTED.sub("'…'", line)
    return line if len(line) <= MAX_ERROR else line[: MAX_ERROR - 1] + "…"


def parse(text: str) -> Entry:
    """An entry's file read back (HistoryError: not one this version reads)."""
    try:
        raw = json.loads(text)
    except (TypeError, ValueError):
        raise HistoryError("A history entry is not JSON.") from None
    if (
        not isinstance(raw, dict)
        or not isinstance(raw.get("text"), str)
        or not isinstance(raw.get("id"), str)
    ):
        raise HistoryError("A history entry has no query.")
    if isinstance(raw.get("format"), int) and raw["format"] > FORMAT:
        raise HistoryError("A history entry was written by a newer version.")
    return entry(
        raw["id"],
        from_iso(str(raw.get("ran_at"))),
        raw["text"],
        str(raw.get("language") or "sql"),
        raw.get("connection"),
        raw.get("source"),
        str(raw.get("who") or "user"),
        float(raw["ms"]) if isinstance(raw.get("ms"), int | float) else 0.0,
        raw.get("rows"),
        raw.get("error") if isinstance(raw.get("error"), str) else None,
        raw.get("table"),
        raw.get("script"),
    )


def newest_first(entries: Iterable[Entry]) -> list[Entry]:
    return sorted(entries, key=lambda e: (e.ran_at, e.id), reverse=True)


def last_making(entries: Iterable[Entry], table: str) -> Entry | None:
    """A table's most recent making run (None: none in the history)."""
    wanted = table.casefold()
    found = [e for e in entries if e.made and (e.table or "").casefold() == wanted]
    return newest_first(found)[0] if found else None


def prune(entries: Sequence[Entry], tables: Iterable[str], keep: int = KEEP) -> list[Entry]:
    """The entries to drop: past the newest `keep`, oldest first; each of `tables`' most recent making run
    is kept whatever its age."""
    ordered = newest_first(entries)
    if len(ordered) <= keep:
        return []
    kept = {e.id for e in (last_making(ordered, t) for t in tables) if e is not None}
    return [e for e in reversed(ordered[keep:]) if e.id not in kept]


# ===== search =====


def where_from(source: Mapping[str, Any]) -> str:
    """A run's place in a few words: orders.sql, line 3 · data.ipynb, cell 7 · the agent · the SQL box."""
    kind = source.get("kind")
    name = _base(str(source.get("path") or ""))
    if kind == "file" and name:
        return f"{name}, line {source['line']}" if source.get("line") else name
    if kind == "cell" and name:
        return f"{name}, cell {source['cell']}" if source.get("cell") else name
    if kind == "reopen":
        made_by = source.get("made_by")
        before = where_from(made_by) if isinstance(made_by, Mapping) else ""
        return (
            f"{before} · read again as the project opened" if before else "read again as the project opened"
        )
    return {
        "agent": "the agent",
        "box": "the SQL box",
        "tab": "a new table's query",
        "read": "a connection's table",
        "kernel": "a Workbench kernel",
        "file": "a file",
        "cell": "a cell",
    }.get(str(kind), "the app")


def maker_words(found: Entry) -> str:
    """Made by orders.sql, line 3 / Made by the agent / Made in data.ipynb, cell 7."""
    source = found.maker
    if found.who == "agent" and source.get("kind") in ("agent", "box", "tab"):
        return "Made by the agent"
    place = where_from(source)
    said = f"Made in {place}" if source.get("kind") == "cell" else f"Made by {place}"
    return said + (" · read again as the project opened" if found.source.get("kind") == "reopen" else "")


def _base(path: str) -> str:
    return re.split(r"[\\/]", path.rstrip("\\/"))[-1] if path else ""


def first_line(text: str) -> str:
    """The query's first line that says something (a comment's header skipped)."""
    for line in text.splitlines():
        said = line.strip()
        if said and not said.startswith("--") and not said.startswith("//"):
            return said[:200]
    return text.strip().split("\n", 1)[0][:200]


def matches(found: Entry, words: str = "", filters: Iterable[str] = (), connection: str = "") -> bool:
    """Words in its text, table, connection or file (each word, any case); every filter it passes."""
    hay = " ".join(
        [found.text, found.table or "", found.connection or "", str(found.maker.get("path") or "")]
    ).casefold()
    if any(word not in hay for word in words.casefold().split()):
        return False
    wanted = set(filters)
    if not wanted <= set(FILTERS):
        raise HistoryError(f"A filter is one of {', '.join(FILTERS)}.")
    if "made" in wanted and not found.made:
        return False
    if "failed" in wanted and found.error is None:
        return False
    if "agent" in wanted and found.who != "agent":
        return False
    return not connection or (found.connection or "").casefold() == connection.casefold()


def search(
    entries: Iterable[Entry],
    words: str = "",
    filters: Iterable[str] = (),
    connection: str = "",
    table: str = "",
    most: int = 200,
) -> list[Entry]:
    """The matching entries, newest first (a table's runs: `table`)."""
    wanted = table.casefold()
    found = [
        e
        for e in entries
        if matches(e, words, filters, connection) and (not wanted or (e.table or "").casefold() == wanted)
    ]
    return newest_first(found)[:most]


# ===== how out of date =====


def ago(seconds: float) -> str:
    """3 minutes, 3 hours, 3 days (a moment: "a moment")."""
    s = max(0.0, seconds)
    for unit, size in (("day", 86_400), ("hour", 3_600), ("minute", 60)):
        if s >= size:
            n = int(s // size)
            return f"{n} {unit}{'' if n == 1 else 's'}"
    return "a moment"


@dataclass(frozen=True)
class Script:
    """The script a run came from, now: same, changed, gone or none (no file)."""

    state: str
    path: str = ""


@dataclass(frozen=True)
class Probe:
    """One source of a query, asked whether it changed: when it last changed (None: it cannot say) and why."""

    name: str
    changed_at: float | None = None
    how: str = ""  # changed, made again, its log... the words before the time
    why: str = ""  # why it cannot say


@dataclass(frozen=True)
class Line:
    kind: str  # ran, script, source
    words: str
    stale: bool = False

    def to_json(self) -> dict[str, Any]:
        return {"kind": self.kind, "words": self.words, "stale": self.stale}


def script_line(found: Entry, script: Script) -> Line | None:
    name = _base(script.path) or "Its script"
    if script.state == "changed":
        return Line("script", f"{name} changed since this ran", True)
    if script.state == "gone":
        return Line("script", f"{name} is gone", True)
    if script.state == "same":
        return Line("script", f"{name} is as it was when this ran")
    return None


def source_line(found: Entry, probes: Sequence[Probe] | None, checked_at: float | None = None) -> Line:
    """The newest source change after the run, with how long after; else none newer; else not known."""
    if probes is None:
        return Line("source", "Checking the source…")
    newer = [p for p in probes if p.changed_at is not None and p.changed_at > found.ran_at]
    if newer:
        first = max(newer, key=lambda p: p.changed_at or 0.0)
        after = ago((first.changed_at or 0.0) - found.ran_at)
        how = first.how or "changed"
        return Line("source", f"The source has newer data ({first.name} {how} {after} after this ran)", True)
    known = [p for p in probes if p.changed_at is not None]
    unknown = [p for p in probes if p.changed_at is None]
    if not probes or not known:
        why = next((p.why for p in unknown if p.why), "")
        return Line("source", f"{NOT_KNOWN}: {why}" if why else NOT_KNOWN)
    if unknown:
        names = ", ".join(p.name for p in unknown[:3])
        return Line(
            "source", f"No newer data in {', '.join(p.name for p in known[:3])}; {names}: {NOT_KNOWN.lower()}"
        )
    return Line("source", "The source has no newer data")


def staleness(
    found: Entry,
    now: float,
    script: Script,
    probes: Sequence[Probe] | None,
    checked_at: float | None = None,
) -> dict[str, Any]:
    """The three lines in their order (time, script, source), whether it is out of date (by the script or the
    source) and the reason in one line for the tab's mark."""
    lines = [Line("ran", f"Ran {ago(now - found.ran_at)} ago")]
    said = script_line(found, script)
    if said is not None:
        lines.append(said)
    lines.append(source_line(found, probes, checked_at))
    stale = [line for line in lines if line.stale]
    return {
        "lines": [line.to_json() for line in lines],
        "stale": bool(stale),
        "reason": "; ".join(line.words for line in stale),
    }


# ===== the names a query reads =====


def names_in(text: str, dialect: str = "duckdb") -> tuple[list[str], list[tuple[str, str]]]:
    """The plain tables a query names and its `[Conn].table` references, each once, in order. Names only: a
    query sqlglot cannot read names none (its source is then not known)."""
    connections: list[tuple[str, str]] = []
    for match in _BRACKETED.finditer(text):
        rest = text[match.end() :].lstrip()
        table = re.match(r'"([^"]+)"|\[([^\]]+)\]|([A-Za-z_][\w$]*)', rest)
        if table:
            pair = (match.group(1), next(g for g in table.groups() if g))
            if pair not in connections:
                connections.append(pair)
    plain = _BRACKETED.sub("sab_connection_.", _QUOTED.sub("''", text))
    try:
        import sqlglot
        from sqlglot import exp

        tree = sqlglot.parse(plain, read=dialect or "duckdb")
    except Exception:
        return [], connections
    named: list[str] = []
    ctes = {c.alias_or_name.casefold() for s in tree if s is not None for c in s.find_all(exp.CTE)}
    for statement in tree:
        if statement is None:
            continue
        for node in statement.find_all(exp.Table):
            if node.db == "sab_connection_" or not node.name or node.name.casefold() in ctes:
                continue
            if node.name not in named:
                named.append(node.name)
    return named, connections


def with_maker(found: Entry, earlier: Iterable[Entry]) -> Entry:
    """A reopen's run: its table's last run that was not a reopen named as what it repeats, its script's
    fingerprint carried."""
    if found.source.get("kind") != "reopen" or not found.table:
        return found
    before = last_making(
        [e for e in earlier if e.source.get("kind") != "reopen" or e.source.get("made_by")], found.table
    )
    if before is None:
        return found
    return replace(found, source={"kind": "reopen", "made_by": dict(before.maker)}, script=before.script)


def brief(found: Entry, now: float) -> dict[str, Any]:
    """An entry as the History tab lists it: first line, connection, where from, when, how long, rows, its
    table; its text too (the Copy and the diff take it as written)."""
    return found.to_json() | {
        "first_line": first_line(found.text),
        "from": where_from(found.source),
        "ago": f"{ago(now - found.ran_at)} ago",
        "made": found.made,
    }


def diff_counts(before: str, after: str) -> dict[str, Any]:
    """A diff's count, as Git tools say it at the top: lines added and removed, and in words."""
    added = removed = 0
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    if not added and not removed:
        return {"added": 0, "removed": 0, "words": "No changes"}
    parts = [f"{added} line{'' if added == 1 else 's'} added"] if added else []
    if removed:
        parts.append(
            f"{removed} removed" if parts else f"{removed} line{'' if removed == 1 else 's'} removed"
        )
    return {"added": added, "removed": removed, "words": ", ".join(parts)}
