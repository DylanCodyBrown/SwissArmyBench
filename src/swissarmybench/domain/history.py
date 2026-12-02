"""The project's history (the owner, 2026-12-02: "make each set of changes part of a searchable history so
agents and humans can search a release, search its changes, see comments from human and agent about individual
changes. The grouping is release -> agent or human session -> changes -> comments";
asked: "Yes, local releases too", "Everything", "Close or 2 hours idle", "Keep everything").

Everything is small text files under the project folder's `.sab/history/`, laid out like `.sab/collaboration/`
so two computers never write one file and a merge never conflicts. Each file's name carries its time, its
author and its id; only the computer whose session made a record ever writes it again (a session's end, a
change's next edit within its minute):

  sessions/<UTC start>-<who>-<id>.json      a person's sitting (opened to closed, or 2 hours with no change),
                                            the agent's (from its first call; its one-line purpose), or what
                                            changed outside Swiss Army Bench
  changes/<UTC time>-<who>-<id>.json        one change: a file edited, made, renamed, deleted or restored with
                                            its unified difference; a table's steps, a connection, a pin, a
                                            setting and the rest the change log knows; a query that made a
                                            table (its query history entry linked)
  comments/<UTC time>-<who>-<id>.json       a comment on a release, a session or a change; written once
  comments/_events/<UTC time>-<who>-<id>.json   one event on a comment: edit, resolve, reopen, delete
  releases/<UTC time>-<who>-<id>.json       a release: its version, notes, who and when. The changes since
                                            the release before it are its own; a change after the last is
                                            Unreleased

Never a row, a value or a secret: a data file and a file over 5 MB keep a fingerprint and a size only; a
difference's lines that look like they hold a secret are masked (a known secret's value, `password = ...`, a
bearer token, a long key). Each file is JSON with sorted keys: the same bytes for the same record.

It reads top to bottom: 1. the records and their files, 2. a file's difference, 3. sessions and grouping in
time, 4. releases and the tree, 5. comments, 6. search, 7. the tables SQL names. Pure rules: no I/O, no clock
(the service gives the time and the ids).
"""

from __future__ import annotations

import difflib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from swissarmybench.domain.collaboration import Person, compact, person_of, slug

FOLDER = ".sab/history"
SESSIONS, CHANGES, COMMENTS, RELEASES = "sessions", "changes", "comments", "releases"
EVENTS = "comments/_events"
FORMAT = 1
MERGE_SECONDS = (
    60  # an edit to the same file within a minute is the same change (typing makes one, not hundreds)
)
IDLE_SECONDS = 2 * 60 * 60  # a session ends after 2 hours with no change
LARGEST_DIFFED = 5 * 1024 * 1024  # larger files keep a fingerprint and a size only
DATA_ENDINGS = (
    ".csv",
    ".tsv",
    ".parquet",
    ".xlsx",
    ".xlsm",
    ".xls",
    ".xlsb",
    ".json.gz",
    ".duckdb",
    ".db",
    ".sqlite",
    ".feather",
    ".arrow",
    ".avro",
    ".orc",
    ".pbix",
    ".zip",
    ".jsonl",
    ".ndjson",
)
MAX_WORDS = 4_000  # a comment's words
MAX_NAME = 120  # a session's name or purpose
MAX_QUERY = 20_000  # a query's text kept on its change
UNRELEASED = "Unreleased"
OUTSIDE = "Outside Swiss Army Bench"
BEFORE = "Before the history"
MASK = "••••••••"
FILE_ACTIONS = ("edited", "made", "renamed", "deleted", "restored")
COMMENT_ACTIONS = ("edit", "resolve", "reopen", "delete")
ON = ("release", "session", "change")
AGENT_MAY_NOT = "Only a person resolves a comment: the agent adds comments and edits or deletes its own."
NOT_YOURS = "Only its author edits or deletes a comment."
AGENT_NAMES_NOT = "Only a person names a session: the agent gives its own session a purpose."


class HistoryError(ValueError):
    """A request that cannot be: said in one sentence."""


def text_of(record: Mapping[str, Any]) -> str:
    """A record's file: JSON, sorted keys, one way to write one thing."""
    return json.dumps(dict(record), sort_keys=True, indent=1, ensure_ascii=False) + "\n"


def _read(text: str, what: str) -> dict[str, Any]:
    try:
        raw = json.loads(text)
    except ValueError:
        raise HistoryError(f"This {what} file is not one the app wrote.") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        raise HistoryError(f"This {what} file is not one the app wrote.")
    return raw


def _kept(values: Mapping[str, Any]) -> dict[str, Any]:
    """Only what says something (an empty field left out, so a record stays short)."""
    return {k: v for k, v in values.items() if v not in (None, "", [], {}, 0, False) or k in ("id",)}


def _parse_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def seconds_between(earlier: str, later: str) -> float:
    a, b = _parse_time(earlier), _parse_time(later)
    return (b - a).total_seconds() if a and b else float("inf")


def is_data(path: str) -> bool:
    return path.lower().endswith(DATA_ENDINGS)


# ===== 1. The records and their files =====


@dataclass
class Session:
    id: str
    who: Person
    computer: str
    started: str
    ended: str = ""
    name: str = ""  # a person's short name for it
    purpose: str = ""  # the agent's one line (beside the title, never in its place)
    kind: str = "person"  # person, agent, outside, before
    title: str = ""  # the app's own (domain/history_summary.py), made again when its changes change
    summary: str = ""
    counted: int = 0  # how many changes the title and summary were made from

    @property
    def file(self) -> str:
        return f"{SESSIONS}/{compact(self.started)}-{slug(self.who.login)}-{self.id}.json"

    def to_json(self) -> dict[str, Any]:
        return _kept(
            {
                "format": FORMAT,
                "id": self.id,
                "who": self.who.to_json(),
                "computer": self.computer,
                "started": self.started,
                "ended": self.ended,
                "name": self.name,
                "purpose": self.purpose,
                "kind": self.kind,
                "title": self.title,
                "summary": self.summary,
                "counted": self.counted,
            }
        )


def parse_session(text: str) -> Session:
    raw = _read(text, "session")
    kind = str(raw.get("kind") or "person")
    return Session(
        id=raw["id"],
        who=person_of(raw.get("who")),
        computer=str(raw.get("computer") or ""),
        started=str(raw.get("started") or ""),
        ended=str(raw.get("ended") or ""),
        name=str(raw.get("name") or ""),
        purpose=str(raw.get("purpose") or ""),
        kind=kind if kind in ("person", "agent", "outside", "before") else "person",
        title=str(raw.get("title") or ""),
        summary=str(raw.get("summary") or ""),
        counted=int(raw.get("counted") or 0),
    )


@dataclass
class Change:
    id: str
    session: str
    time: str  # its first edit
    kind: str  # file, query, or a change log kind (table, connection, pin, setting...)
    target: str  # a file's path in the project, or the object's name
    words: str
    who: str = "user"  # user, agent, app, outside
    login: str = ""  # its session's author, for its file's name
    last: str = ""  # its latest edit (an edit within a minute merges into it)
    action: str = ""  # a file's: edited, made, renamed, deleted, restored
    diff: str = ""  # a text file's unified difference, secrets masked
    added: int = 0
    removed: int = 0
    before: str = ""  # a file's sha256 before (the guard's fingerprint), or the change log's fingerprint
    after: str = ""
    size: int = 0  # a file's bytes after
    was_size: int = 0  # and before
    sections: list[str] = field(default_factory=list)  # the functions, classes or headings it changed
    note: str = ""  # why no difference is kept (a data file, over 5 MB, not text)
    edits: int = 1
    was: str = ""  # a renamed file's old path
    detail: str = ""  # the change log's words for a document's parts ("cells added cell 4")
    log: dict[str, Any] = field(default_factory=dict)  # the change log's event: object, diff, fingerprints
    query: str = ""  # a query that made a table: its query history entry's id
    text: str = ""  # that query's text as written
    restored: str = ""  # a restore: the change it put the file back from

    @property
    def file(self) -> str:
        return f"{CHANGES}/{compact(self.time)}-{slug(self.login or self.who)}-{self.id}.json"

    def to_json(self) -> dict[str, Any]:
        out = _kept(
            {
                "format": FORMAT,
                "id": self.id,
                "session": self.session,
                "time": self.time,
                "kind": self.kind,
                "target": self.target,
                "words": self.words,
                "who": self.who,
                "login": self.login,
                "last": self.last if self.last != self.time else "",
                "action": self.action,
                "diff": self.diff,
                "added": self.added,
                "removed": self.removed,
                "before": self.before,
                "after": self.after,
                "size": self.size,
                "was_size": self.was_size,
                "sections": self.sections,
                "note": self.note,
                "was": self.was,
                "detail": self.detail,
                "log": self.log,
                "query": self.query,
                "text": self.text,
                "restored": self.restored,
            }
        )
        if self.edits > 1:
            out["edits"] = self.edits
        return out

    @property
    def latest(self) -> str:
        return self.last or self.time


def parse_change(text: str) -> Change:
    raw = _read(text, "change")
    if not isinstance(raw.get("session"), str) or not isinstance(raw.get("time"), str):
        raise HistoryError("This change file is not one the app wrote.")
    log = raw.get("log")
    edits = raw.get("edits")
    return Change(
        id=raw["id"],
        session=raw["session"],
        time=raw["time"],
        kind=str(raw.get("kind") or "file"),
        target=str(raw.get("target") or ""),
        words=str(raw.get("words") or ""),
        who=str(raw.get("who") or "user"),
        login=str(raw.get("login") or ""),
        last=str(raw.get("last") or ""),
        action=str(raw.get("action") or ""),
        diff=str(raw.get("diff") or ""),
        added=int(raw.get("added") or 0),
        removed=int(raw.get("removed") or 0),
        before=str(raw.get("before") or ""),
        after=str(raw.get("after") or ""),
        size=int(raw.get("size") or 0),
        was_size=int(raw.get("was_size") or 0),
        sections=[str(x) for x in raw.get("sections") or [] if isinstance(x, str)][:20],
        note=str(raw.get("note") or ""),
        edits=edits if isinstance(edits, int) and edits > 1 else 1,
        was=str(raw.get("was") or ""),
        detail=str(raw.get("detail") or ""),
        log=dict(log) if isinstance(log, Mapping) else {},
        query=str(raw.get("query") or ""),
        text=str(raw.get("text") or ""),
        restored=str(raw.get("restored") or ""),
    )


@dataclass(frozen=True)
class Release:
    id: str
    version: str
    notes: str
    who: Person
    time: str
    github: str = ""  # its GitHub Release's address when it went there too

    @property
    def file(self) -> str:
        return f"{RELEASES}/{compact(self.time)}-{slug(self.who.login)}-{self.id}.json"

    def to_json(self) -> dict[str, Any]:
        return _kept(
            {
                "format": FORMAT,
                "id": self.id,
                "version": self.version,
                "notes": self.notes,
                "who": self.who.to_json(),
                "time": self.time,
                "github": self.github,
            }
        )


def parse_release(text: str) -> Release:
    raw = _read(text, "release")
    if not isinstance(raw.get("version"), str) or not isinstance(raw.get("time"), str):
        raise HistoryError("This release file is not one the app wrote.")
    return Release(
        raw["id"],
        raw["version"],
        str(raw.get("notes") or ""),
        person_of(raw.get("who")),
        raw["time"],
        str(raw.get("github") or ""),
    )


def agent_person(name: str | None) -> Person:
    """The agent as a session's or a comment's author: its model's name, else "The agent"; marked so."""
    shown = " ".join((name or "").split())[:60] or "The agent"
    return Person(shown, f"agent-{slug(shown)}"[:63], agent=True)


OUTSIDE_PERSON = Person(OUTSIDE, "outside")


def check_name(raw: Any, what: str = "name") -> str:
    said = " ".join(str(raw or "").split())
    if not said:
        raise HistoryError(f"A session's {what} is a few words.")
    if len(said) > MAX_NAME:
        raise HistoryError(f"A session's {what} is at most {MAX_NAME} characters.")
    return said


# ===== 2. A file's difference =====

_KEYED = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret|authorization|"
    r"connection[_-]?string|sas)\b(\s*[\"']?\s*[=:]\s*)(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;&)]+)"
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)(\s+)([A-Za-z0-9+/=._\-]{8,})")
_PASSWORD_IN = re.compile(r"(?i)((?:password|pwd)=)([^;\s\"']+)")  # a connection string's
_LONG_KEY = re.compile(
    r"(?<![\w/.\-])(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[A-Za-z])[A-Za-z0-9+/_\-]{32,}={0,2}(?![\w/.\-])"
)
_PLACEHOLDER = re.compile(r"^[\"']?(\$\{[A-Z0-9_]+\}|os\.environ|secret\(|<[^>]*>|\.\.\.|None|null)", re.I)


def _keyed(match: re.Match[str]) -> str:
    value = match.group(3)
    if _PLACEHOLDER.match(value) or value.strip("\"'") == "":
        return match.group(0)  # a reference to where the secret comes from, never one
    quote = value[0] if value[:1] in ("'", '"') else ""
    return f"{match.group(1)}{match.group(2)}{quote}{MASK}{quote}"


def mask_line(line: str, secrets: Iterable[str] = ()) -> str:
    """A line of a difference with whatever looks like a secret masked: a known secret's value, `password =
    ...`, a bearer token, a long key. A reference to where a secret comes from (`${NAME}`, os.environ) is
    left: it is not one."""
    for secret in sorted({s for s in secrets if len(s) >= 4}, key=len, reverse=True):
        line = line.replace(secret, MASK)
    line = _KEYED.sub(_keyed, line)
    line = _PASSWORD_IN.sub(lambda m: m.group(1) + MASK, line)
    line = _BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}", line)
    return _LONG_KEY.sub(MASK, line)


def unified(before: str, after: str, path: str, secrets: Iterable[str] = ()) -> tuple[str, int, int]:
    """Two texts' unified difference (3 lines of context), every line masked as above, and the lines added and
    removed. The common start and end are set aside first, so a long file with a small edit is quick."""
    old, new = before.splitlines(), after.splitlines()
    head = 0
    while head < len(old) and head < len(new) and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < len(old) - head and tail < len(new) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    start = max(0, head - 3)
    old_part, new_part = old[start : len(old) - max(0, tail - 3)], new[start : len(new) - max(0, tail - 3)]
    lines = list(difflib.unified_diff(old_part, new_part, f"a/{path}", f"b/{path}", lineterm="", n=3))
    known = list(secrets)
    out, added, removed = [], 0, 0
    for line in lines:
        if line.startswith("@@"):
            line = _shifted(line, start)
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
        out.append(line if line.startswith(("---", "+++", "@@")) else line[:1] + mask_line(line[1:], known))
    return ("\n".join(out) + "\n" if out else ""), added, removed


_DEF = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def _shifted(line: str, by: int) -> str:
    """A hunk's line numbers moved by the lines set aside before it."""
    found = _HUNK.match(line)
    if not found or not by:
        return line
    a, b = int(found.group(1)), int(found.group(3))
    old = f"{a + by if a else a}" + (f",{found.group(2)}" if found.group(2) is not None else "")
    new = f"{b + by if b else b}" + (f",{found.group(4)}" if found.group(4) is not None else "")
    return f"@@ -{old} +{new} @@{found.group(5)}"


def sides(diff: str) -> tuple[str, str]:
    """A unified difference as its two sides for a side by side view: each hunk's lines at their own line
    numbers, the unchanged stretches between hunks blank on both sides (the viewer folds them), so the line
    numbers are the file's."""
    left: list[str] = []
    right: list[str] = []
    for line in diff.splitlines():
        if line.startswith(("---", "+++")):
            continue
        found = _HUNK.match(line)
        if found:
            old_at, new_at = int(found.group(1)), int(found.group(3))
            while len(left) < old_at - 1 or len(right) < new_at - 1:
                if len(left) < old_at - 1:
                    left.append("")
                if len(right) < new_at - 1:
                    right.append("")
            continue
        mark, rest = line[:1], line[1:]
        if mark in (" ", ""):
            left.append(rest)
            right.append(rest)
        elif mark == "-":
            left.append(rest)
        elif mark == "+":
            right.append(rest)
    return "\n".join(left), "\n".join(right)


def described(log: Mapping[str, Any]) -> tuple[str, str]:
    """A change of a thing that is not a file (a table's steps, a connection's settings, a pin) as its two
    sides, by name: what each part had before and has after (a column's type said; never a value)."""
    left: list[str] = []
    right: list[str] = []
    diff = log.get("diff") if isinstance(log.get("diff"), Mapping) else {}
    for part, one in sorted((diff or {}).items()):
        if not isinstance(one, Mapping):
            continue
        types = one.get("types") if isinstance(one.get("types"), Mapping) else {}
        for name in one.get("removed") or []:
            left.append(f"{part}: {name}")
        for name in one.get("added") or []:
            right.append(f"{part}: {name}")
        for name in one.get("changed") or []:
            said = types.get(name) if isinstance(types, Mapping) else None
            was = f" ({said['was']})" if isinstance(said, Mapping) else " (as it was)"
            now = f" ({said['now']})" if isinstance(said, Mapping) else " (changed)"
            left.append(f"{part}: {name}{was}")
            right.append(f"{part}: {name}{now}")
    return "\n".join(left), "\n".join(right)


def sections(path: str, after: str | None, diff: str) -> list[str]:
    """The function, class or heading each changed line is in (a Python file's enclosing def or class, a
    Markdown file's heading), in the file's order; [] when the file says none."""
    if after is None or not diff:
        return []
    lines = after.splitlines()
    numbers = new_lines(diff)
    found: list[str] = []
    for n in numbers:
        name = _enclosing(lines, n - 1, path)
        if name and name not in found:
            found.append(name)
    return found


def new_lines(diff: str) -> list[int]:
    """The changed lines' numbers in the file after (a removed line: where it was)."""
    out: list[int] = []
    at = 0
    for line in diff.splitlines():
        if line.startswith("@@"):
            found = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
            at = int(found.group(1)) if found else at
        elif line.startswith(("+++", "---")):
            continue
        elif line.startswith("+"):
            out.append(at)
            at += 1
        elif line.startswith("-"):
            out.append(max(at, 1))
        else:
            at += 1
    return sorted(set(out))


def _enclosing(lines: Sequence[str], index: int, path: str) -> str:
    if path.endswith(".md"):
        for i in range(min(index, len(lines) - 1), -1, -1):
            found = _HEADING.match(lines[i])
            if found:
                return found.group(1)
        return ""
    if not path.endswith(".py"):
        return ""
    depth: int | None = None
    for i in range(min(index, len(lines) - 1), -1, -1):
        line = lines[i]
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        found = _DEF.match(line)
        if found and (depth is None or indent < depth):
            return f"{found.group(1)}()" if "def" in line.split(found.group(1))[0] else found.group(1)
        depth = indent if depth is None else min(depth, indent)
        if depth == 0:
            return ""
    return ""


def lines_word(n: int) -> str:
    return f"{n} line{'' if n == 1 else 's'}"


def file_words(
    action: str,
    path: str,
    added: int = 0,
    removed: int = 0,
    edits: int = 1,
    was: str = "",
    note: str = "",
    outside: bool = False,
    inside: Sequence[str] = (),
) -> str:
    """A file's change in plain words: "Edited orders.sql: 2 lines added, 1 removed, in load_orders()"."""
    where = " outside Swiss Army Bench" if outside else ""
    places = ""
    if inside:
        shown = list(inside[:2]) + ([f"{len(inside) - 2} more"] if len(inside) > 2 else [])
        places = ", in " + (shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}")
    times = f" {edits} times" if edits > 1 else ""
    counts = ""
    if added or removed:
        counts = ": " + ", ".join(
            [*([f"{lines_word(added)} added"] if added else []), *([f"{removed} removed"] if removed else [])]
        )
    if action == "renamed":
        return f"Renamed {was} to {path}{where}"
    if action == "deleted":
        return f"Deleted {path}{where}"
    if note:
        counts = f" ({note})"
    if action == "made":
        return f"Made {path}{where}" + (
            f" ({lines_word(added)})" if added and not note else counts if note else ""
        )
    if action == "restored":
        return f"Restored {path} as it was before an earlier change{counts}"
    return f"Edited {path}{times}{where}{counts}{places}"


def no_difference(path: str, size: int, is_text: bool) -> str:
    """Why a file keeps a fingerprint and a size only ("" when its difference is kept)."""
    if is_data(path):
        return "a data file: its fingerprint and size kept"
    if size > LARGEST_DIFFED:
        return "over 5 MB: its fingerprint and size kept"
    if not is_text:
        return "not text: its fingerprint and size kept"
    return ""


@dataclass(frozen=True)
class FileWrite:
    """One write of a guarded file of the open project, as the guard saw it (adapters/project_guard.py)."""

    project: str
    path: str  # relative, / between parts
    existed: bool
    before: bytes | None  # its bytes before (None: a data file, over 5 MB, or none)
    before_sha: str
    after: bytes | None  # its bytes now (None: removed, or not kept)
    after_sha: str
    size: int
    gone: bool = False
    before_size: int = 0


def as_text(data: bytes | None) -> str | None:
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


# ===== 3. Sessions and grouping in time =====


def idle(last: str, now: str) -> bool:
    """Has a session gone 2 hours with no change?"""
    return seconds_between(last, now) >= IDLE_SECONDS


def merges(change: Change, path: str, session: str, now: str) -> bool:
    """Is a new edit of this file part of that change (the same session and file, within a minute of its
    latest edit, an edit or a file just made)?"""
    return (
        change.kind == "file"
        and change.session == session
        and change.target == path
        and change.action in ("edited", "made")
        and seconds_between(change.latest, now) <= MERGE_SECONDS
    )


def session_words(s: Session) -> str:
    """A session in a few words: the name a person gave it, else the app's own title (its summary's first
    line, domain/history_summary.py), else who. The agent's purpose is shown beside it, never instead."""
    if s.kind == "before":
        return s.name or s.title or BEFORE
    if s.kind == "outside":
        return s.name or (f"{OUTSIDE}: {s.title}" if s.title else OUTSIDE)
    return s.name or s.title or f"{s.who.name}'s session"


def ended_at(s: Session, changes: Sequence[Change]) -> str:
    """When a session ended: its own end, else its last change (one never ended: the app stopped)."""
    if s.ended:
        return s.ended
    mine = [c.latest for c in changes if c.session == s.id]
    return max(mine) if mine else s.started


def from_change_log(
    events: Sequence[Mapping[str, Any]], session_id: str, ids: Iterable[str], computer: str
) -> tuple[Session, list[Change]]:
    """An older project's change log (.sab/changes.jsonl) as the history's first session, "Before the
    history":
    each event a change of its own, as it was told."""
    made = iter(ids)
    first = str(events[0].get("at") or "") if events else ""
    last = str(events[-1].get("at") or first) if events else ""
    session = Session(session_id, Person(BEFORE, "before"), computer, first, last, kind="before")
    changes = []
    for event in events:
        found = _object(event)
        changes.append(
            Change(
                next(made),
                session_id,
                str(event.get("at") or first),
                str(found.get("kind") or "setting"),
                str(found.get("name") or ""),
                str(event.get("words") or ""),
                str(event.get("who") or "app"),
                "before",
                log=_log_of(event),
            )
        )
    return session, changes


def _object(event: Mapping[str, Any]) -> Mapping[str, Any]:
    found = event.get("object")
    return found if isinstance(found, Mapping) else {}


def _log_of(event: Mapping[str, Any]) -> dict[str, Any]:
    return {k: event[k] for k in ("object", "diff", "before", "after") if event.get(k) not in (None, "", {})}


def log_change(event: Mapping[str, Any], change_id: str, session: str, who: str, login: str) -> Change:
    """One of the change log's events (a table's steps, a connection, a pin, a setting...) as a change."""
    found = _object(event)
    return Change(
        change_id,
        session,
        str(event.get("at") or ""),
        str(found.get("kind") or "setting"),
        str(found.get("name") or ""),
        str(event.get("words") or ""),
        who,
        login,
        log=_log_of(event),
    )


def as_log_event(c: Change) -> dict[str, Any] | None:
    """A change as the change log's event (services/changes.py's view of the history): None for one it did
    not record (a file's own edit with no parts said, a query)."""
    if not c.log:
        return None
    return {
        "at": c.time,
        "who": c.who if c.who in ("user", "agent", "app") else "app",
        "object": dict(c.log.get("object") or {"kind": c.kind, "name": c.target}),
        "words": c.detail or c.words,
        "diff": c.log.get("diff") or {},
        "before": c.log.get("before") or "",
        "after": c.log.get("after") or "",
    }


def query_place(source: Mapping[str, Any], agent: bool) -> str:
    """Where a query was written, in words: "orders.sql", "data.ipynb's cell 4", "the agent's query"."""
    path = str(source.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1]
    if path and source.get("cell"):
        return f"{path}'s cell {source['cell']}"
    if path:
        return path
    return "the agent's query" if agent else "a query"


def query_words(table: str, where: str, rows: int | None = None, again: bool = False) -> str:
    """ "Ran orders.sql, which made the table orders (1,204 rows)"."""
    counted = f" ({rows:,} row{'' if rows == 1 else 's'})" if isinstance(rows, int) else ""
    made = "made the table" if not again else "made the table again:"
    return f"Ran {where or 'a query'}, which {made} {table}{counted}"


# ===== 4. Releases and the tree =====


def release_of(time: str, releases: Sequence[Release]) -> Release | None:
    """The release a change at this time belongs to: the first made at or after it (None: Unreleased)."""
    for r in sorted(releases, key=lambda r: (r.time, r.id)):
        if time <= r.time:
            return r
    return None


def by_release(changes: Sequence[Change], releases: Sequence[Release]) -> dict[str, list[Change]]:
    """Each release's changes by its id ("" for Unreleased), each list in time order."""
    ordered = sorted(releases, key=lambda r: (r.time, r.id))
    out: dict[str, list[Change]] = {r.id: [] for r in ordered}
    out[""] = []
    for c in sorted(changes, key=lambda c: (c.time, c.id)):
        found = release_of(c.time, ordered)
        out[found.id if found else ""].append(c)
    return out


def session_row(s: Session, changes: Sequence[Change], all_changes: Sequence[Change]) -> dict[str, Any]:
    """A session as the History page's left column lists it under a release."""
    ended = ended_at(s, all_changes)
    return {
        "id": s.id,
        "who": s.who.name,
        "agent": s.who.agent,
        "kind": s.kind,
        "computer": s.computer,
        "started": s.started,
        "ended": ended,
        "open": not s.ended,
        "seconds": max(0, int(seconds_between(s.started, ended))) if ended else 0,
        "name": s.name,
        "purpose": s.purpose,
        "title": s.title,
        "summary": s.summary,
        "words": session_words(s),
        "changes": len(changes),
    }


def tree(
    sessions: Sequence[Session],
    changes: Sequence[Change],
    releases: Sequence[Release],
    open_ids: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Release -> session: Unreleased first, then each release newest first, each with the sessions that made
    its changes (newest first) and their counts. A session still open with no change yet is Unreleased's."""
    grouped = by_release(changes, releases)
    known = {s.id: s for s in sessions}
    live = set(open_ids)
    out = []
    for release in [None, *sorted(releases, key=lambda r: (r.time, r.id), reverse=True)]:
        mine = grouped[release.id if release else ""]
        ids = {c.session for c in mine} | (live if release is None else set())
        rows = [
            session_row(known[i], [c for c in mine if c.session == i], changes) for i in ids if i in known
        ]
        rows.sort(key=lambda r: (r["started"], r["id"]), reverse=True)
        out.append(
            {
                "version": release.version if release else UNRELEASED,
                "id": release.id if release else "",
                "notes": release.notes if release else "",
                "who": release.who.name if release else "",
                "agent": release.who.agent if release else False,
                "time": release.time if release else "",
                "github": release.github if release else "",
                "changes": len(mine),
                "sessions": rows,
            }
        )
    return out


def before_time(c: Change, changes: Sequence[Change]) -> str:
    """When the file was as the change's left side shows it: its change before this one, if any."""
    earlier = [x.latest for x in changes if x.kind == "file" and x.target == c.target and x.latest < c.time]
    return max(earlier) if earlier else ""


def fingerprints(c: Change) -> dict[str, Any]:
    """A data file's or a large file's two sides: its fingerprint and size before and after."""
    return {"before": c.before, "after": c.after, "was_size": c.was_size, "size": c.size, "note": c.note}


def change_sides(c: Change, before: str, s: Session | None) -> dict[str, Any]:
    """A change's two sides for the side by side view: a file's lines at their own numbers; a data file's
    fingerprints and sizes; a query's text; any other change its description by name before and after.
    Each side labelled with when (and, after, who)."""
    by = f"{s.who.name} · agent" if s and s.who.agent else (s.who.name if s else "")
    if c.kind == "file" and c.note:
        left = f"fingerprint {c.before[:16] or '(none)'}\nsize {c.was_size:,} bytes" if c.before else ""
        right = f"fingerprint {c.after[:16] or '(none)'}\nsize {c.size:,} bytes" if c.after else ""
    elif c.kind == "file":
        left, right = sides(c.diff)
    elif c.kind == "query":
        left, right = "", c.text
    else:
        left, right = described(c.log)
    language = "sql" if c.kind == "query" else "plaintext" if c.kind != "file" or c.note else ""
    return {
        "left": {"label": "Before", "when": before or None, "text": left},
        "right": {"label": "After", "when": c.latest, "text": right, "by": by},
        "file": c.target if c.kind == "file" else f"{c.target}.{'sql' if c.kind == 'query' else 'txt'}",
        "language": language,
        "added": c.added if c.kind == "file" else len(right.splitlines()),
        "removed": c.removed if c.kind == "file" else len(left.splitlines()),
        "words": c.words,
    }


def change_row(c: Change) -> dict[str, Any]:
    """A change as the middle column lists it (no difference: the right column asks for it)."""
    return {
        "id": c.id,
        "session": c.session,
        "time": c.time,
        "last": c.latest,
        "kind": c.kind,
        "action": c.action,
        "target": c.target,
        "file": c.target if c.kind == "file" else "",
        "was": c.was,
        "words": c.words,
        "detail": c.detail,
        "who": c.who,
        "added": c.added,
        "removed": c.removed,
        "edits": c.edits,
        "note": c.note,
        "query": c.query,
        "has_diff": bool(c.diff or c.text),
        "restorable": c.kind == "file" and bool(c.before) and c.action in ("edited", "deleted", "restored"),
    }


# ===== 5. Comments =====


@dataclass(frozen=True)
class Comment:
    id: str
    on: str  # release, session or change
    target: str  # its id
    words: str
    author: Person
    time: str

    @property
    def file(self) -> str:
        return f"{COMMENTS}/{compact(self.time)}-{slug(self.author.login)}-{self.id}.json"

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "id": self.id,
            "on": self.on,
            "target": self.target,
            "words": self.words,
            "author": self.author.to_json(),
            "time": self.time,
        }


def parse_comment(text: str) -> Comment:
    raw = _read(text, "comment")
    if raw.get("on") not in ON or not isinstance(raw.get("target"), str):
        raise HistoryError("This comment file is not one the app wrote.")
    return Comment(
        raw["id"],
        raw["on"],
        raw["target"],
        str(raw.get("words") or ""),
        person_of(raw.get("author")),
        str(raw.get("time") or ""),
    )


@dataclass(frozen=True)
class CommentEvent:
    id: str
    comment: str
    action: str
    author: Person
    time: str
    words: str = ""

    @property
    def file(self) -> str:
        return f"{EVENTS}/{compact(self.time)}-{slug(self.author.login)}-{self.id}.json"

    def to_json(self) -> dict[str, Any]:
        return _kept(
            {
                "format": FORMAT,
                "id": self.id,
                "comment": self.comment,
                "action": self.action,
                "author": self.author.to_json(),
                "time": self.time,
                "words": self.words,
            }
        )


def parse_event(text: str) -> CommentEvent:
    raw = _read(text, "comment event")
    if raw.get("action") not in COMMENT_ACTIONS or not isinstance(raw.get("comment"), str):
        raise HistoryError("This comment event is not one the app wrote.")
    return CommentEvent(
        raw["id"],
        raw["comment"],
        raw["action"],
        person_of(raw.get("author")),
        str(raw.get("time") or ""),
        str(raw.get("words") or ""),
    )


@dataclass
class Folded:
    comment: Comment
    words: str
    status: str = "open"
    resolved_by: str = ""
    edited: str = ""
    deleted: bool = False


def fold(comments: Iterable[Comment], events: Iterable[CommentEvent]) -> dict[str, Folded]:
    """Every comment with its events applied in the order they were made."""
    out = {c.id: Folded(c, c.words) for c in comments}
    for e in sorted(events, key=lambda e: (e.time, e.id)):
        found = out.get(e.comment)
        if found is None or found.deleted:
            continue
        if e.action == "edit" and e.words:
            found.words, found.edited = e.words, e.time
        elif e.action == "resolve":
            found.status, found.resolved_by = "resolved", e.author.name
        elif e.action == "reopen":
            found.status, found.resolved_by = "open", ""
        elif e.action == "delete":
            found.deleted = True
    return out


def comment_row(f: Folded, me: Person) -> dict[str, Any]:
    c = f.comment
    return {
        "id": c.id,
        "on": c.on,
        "target": c.target,
        "words": f.words,
        "author": c.author.to_json(),
        "agent": c.author.agent,
        "time": c.time,
        "edited": f.edited,
        "status": f.status,
        "resolved_by": f.resolved_by,
        "mine": c.author.login == me.login and not c.author.agent,
    }


def check_words(raw: Any) -> str:
    said = raw.strip() if isinstance(raw, str) else ""
    if not said:
        raise HistoryError("A comment says something: its words.")
    if len(said) > MAX_WORDS:
        raise HistoryError(f"A comment's words are at most {MAX_WORDS:,} characters.")
    return said


def may_resolve(who: str) -> None:
    if who == "agent":
        raise HistoryError(AGENT_MAY_NOT)


def may_change(f: Folded, who: str, me: Person, agent: Person) -> None:
    """Edit and delete are the author's: a person's comment its person's; the agent's its own (by its name),
    or a person may delete an agent's."""
    author = f.comment.author
    if who == "agent":
        if not author.agent or author.login != agent.login:
            raise HistoryError("You edit or delete only comments you wrote yourself, under your own name.")
        return
    if author.agent or author.login != me.login:
        raise HistoryError(NOT_YOURS)


# ===== 6. Search (domain/history_search.py ranks; here: each change's text, filters, the groups) =====


@dataclass(frozen=True)
class Filters:
    words: str = ""
    release: str = ""  # a version, or "unreleased"
    who: str = ""  # a person's name, "agent", or the agent's model name
    kind: str = ""
    file: str = ""

    @property
    def empty(self) -> bool:
        return not (self.words or self.release or self.who or self.kind or self.file)


@dataclass(frozen=True)
class Texts:
    """What the search reads: each change's whole text (words), each record's own text (meaning, by the
    record's id), and the records about each change (its comments, its session, its release)."""

    words: dict[str, str]
    meaning: dict[str, str]
    about: dict[str, list[str]]


def _said(comments: Mapping[str, Folded]) -> dict[tuple[str, str], list[tuple[str, str]]]:
    out: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for folded in comments.values():
        if not folded.deleted:
            key = (folded.comment.on, folded.comment.target)
            out.setdefault(key, []).append((folded.comment.id, folded.words))
    return out


def texts(
    sessions: Sequence[Session],
    changes: Sequence[Change],
    releases: Sequence[Release],
    comments: Mapping[str, Folded],
    first_lines: Any,
) -> Texts:
    """Every change's searchable text and every record's own (`first_lines`: a difference's first lines)."""
    known = {s.id: s for s in sessions}
    said = _said(comments)
    grouped = by_release(changes, releases)
    release_of_change = {c.id: r for r in [None, *releases] for c in grouped[r.id if r else ""]}
    words: dict[str, str] = {}
    meaning: dict[str, str] = {}
    about: dict[str, list[str]] = {}
    for one in sessions:
        meaning[f"s:{one.id}"] = " ".join(x for x in (one.name, one.purpose) if x)
    for made in releases:
        meaning[f"r:{made.id}"] = f"{made.version} {made.notes}"
    for (_on, _target), found in said.items():
        for ident, text in found:
            meaning[f"m:{ident}"] = text
    for c in changes:
        s = known.get(c.session)
        r = release_of_change.get(c.id)
        own_comments = said.get(("change", c.id), [])
        session_said = [t for _i, t in said.get(("session", c.session), [])]
        release_said = [t for _i, t in said.get(("release", r.id if r else ""), [])]
        people = [s.who.name, s.name, s.purpose, session_words(s)] if s else []
        words[c.id] = "\n".join(
            [
                c.words,
                c.detail,
                c.kind,
                c.action,
                c.target,
                c.was,
                c.diff,
                c.text,
                *(t for _i, t in own_comments),
                *people,
                *session_said,
                r.version if r else UNRELEASED,
                r.notes if r else "",
                *release_said,
            ]
        )
        meaning[c.id] = f"{c.words}. {c.detail}\n{first_lines(c.diff or c.text)}".strip()
        about[c.id] = (
            [f"m:{i}" for i, _t in own_comments]
            + ([f"s:{c.session}"] if s else [])
            + ([f"r:{r.id}"] if r else [])
        )
    return Texts(words, {k: v for k, v in meaning.items() if v.strip()}, about)


def filtered(
    sessions: Sequence[Session], changes: Sequence[Change], releases: Sequence[Release], f: Filters
) -> list[Change]:
    """The changes the filters keep (a release, who, a kind, a file), before any words."""
    known = {s.id: s for s in sessions}
    grouped = by_release(changes, releases)
    out = []
    for release in [None, *releases]:
        version = release.version if release else UNRELEASED
        if f.release and f.release.casefold() not in (version.casefold(), release.id if release else ""):
            if not (f.release.casefold() == "unreleased" and release is None):
                continue
        for c in grouped[release.id if release else ""]:
            s = known.get(c.session)
            if s is not None and _filtered(c, s, f):
                out.append(c)
    return out


def _filtered(c: Change, s: Session, f: Filters) -> bool:
    if f.kind and c.kind != f.kind and c.action != f.kind:
        return False
    if f.file and f.file.casefold() not in f"{c.target} {c.was}".casefold():
        return False
    if f.who:
        wanted = f.who.casefold()
        if wanted == "agent":
            return s.who.agent
        if wanted in ("person", "people"):
            return not s.who.agent and s.kind == "person"
        return wanted in s.who.name.casefold()
    return True


def where_found(c: Change, s: Session | None, query_words: Sequence[str]) -> list[str]:
    """Where a change's words matched: its words, its difference, its file, its session."""
    places = {
        "words": f"{c.words} {c.detail} {c.kind} {c.action}",
        "difference": f"{c.diff}\n{c.text}",
        "file": f"{c.target} {c.was}",
        "session": " ".join([s.who.name, s.name, s.purpose]) if s else "",
    }
    return [k for k, v in places.items() if any(w in v.casefold() for w in query_words)]


def grouped(
    found: Sequence[tuple[str, float, str]],
    sessions: Sequence[Session],
    changes: Sequence[Change],
    releases: Sequence[Release],
    query_words: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Ranked results (change id, score, how found) grouped release -> session -> change: a group where its
    best result stands, each change in its rank's order."""
    known = {s.id: s for s in sessions}
    by_id = {c.id: c for c in changes}
    version_of = {
        c.id: r for r in [None, *releases] for c in by_release(changes, releases)[r.id if r else ""]
    }
    out: dict[str, dict[str, Any]] = {}
    for rank, (ident, score, how) in enumerate(found, start=1):
        c = by_id.get(ident)
        if c is None:
            continue
        r = version_of.get(ident)
        s = known.get(c.session)
        group = out.setdefault(
            r.id if r else "",
            {
                "version": r.version if r else UNRELEASED,
                "id": r.id if r else "",
                "notes": r.notes if r else "",
                "time": r.time if r else "",
                "sessions": {},
            },
        )
        row = group["sessions"].setdefault(
            c.session, (session_row(s, [], changes) if s else {"id": c.session, "words": ""}) | {"found": []}
        )
        row["found"].append(
            change_row(c)
            | {
                "rank": rank,
                "score": round(score, 6),
                "matched": how,
                "why": where_found(c, s, query_words) if how != "meaning" else [],
            }
        )
    return [g | {"sessions": list(g["sessions"].values())} for g in out.values()]


# ===== 7. The tables SQL names ([History].changes, sessions, comments, releases) =====

TABLES: dict[str, tuple[tuple[str, str], ...]] = {
    "changes": (
        ("id", "text"),
        ("release", "text"),
        ("session", "text"),
        ("time", "time"),
        ("last", "time"),
        ("kind", "text"),
        ("action", "text"),
        ("target", "text"),
        ("description", "text"),
        ("difference", "text"),
        ("added", "int"),
        ("removed", "int"),
        ("edits", "int"),
        ("size", "int"),
        ("before", "text"),
        ("after", "text"),
        ("who", "text"),
        ("person", "text"),
        ("agent", "bool"),
        ("query", "text"),
        ("note", "text"),
    ),
    "sessions": (
        ("id", "text"),
        ("who", "text"),
        ("agent", "bool"),
        ("kind", "text"),
        ("computer", "text"),
        ("started", "time"),
        ("ended", "time"),
        ("name", "text"),
        ("purpose", "text"),
        ("changes", "int"),
    ),
    "comments": (
        ("id", "text"),
        ("on", "text"),
        ("target", "text"),
        ("words", "text"),
        ("author", "text"),
        ("agent", "bool"),
        ("time", "time"),
        ("edited", "time"),
        ("status", "text"),
    ),
    "releases": (
        ("id", "text"),
        ("version", "text"),
        ("notes", "text"),
        ("who", "text"),
        ("time", "time"),
        ("changes", "int"),
        ("github", "text"),
    ),
}


def rows(
    sessions: Sequence[Session],
    changes: Sequence[Change],
    releases: Sequence[Release],
    comments: Mapping[str, Folded],
) -> dict[str, list[dict[str, Any]]]:
    """Every record as the four tables' rows (TABLES: their columns and types)."""
    known = {s.id: s for s in sessions}
    grouped = by_release(changes, releases)
    version_of = {
        c.id: (r.version if r else UNRELEASED) for r in [None, *releases] for c in grouped[r.id if r else ""]
    }
    counted: dict[str, int] = {}
    for c in changes:
        counted[c.session] = counted.get(c.session, 0) + 1
    out_changes = []
    for c in sorted(changes, key=lambda c: (c.time, c.id)):
        s = known.get(c.session)
        out_changes.append(
            {
                "id": c.id,
                "release": version_of.get(c.id, UNRELEASED),
                "session": c.session,
                "time": c.time,
                "last": c.latest,
                "kind": c.kind,
                "action": c.action or None,
                "target": c.target,
                "description": c.words + (f" ({c.detail})" if c.detail else ""),
                "difference": c.diff or c.text or None,
                "added": c.added,
                "removed": c.removed,
                "edits": c.edits,
                "size": c.size or None,
                "before": c.before or None,
                "after": c.after or None,
                "who": c.who,
                "person": s.who.name if s else None,
                "agent": bool(s and s.who.agent),
                "query": c.query or None,
                "note": c.note or None,
            }
        )
    return {
        "changes": out_changes,
        "sessions": [
            {
                "id": s.id,
                "who": s.who.name,
                "agent": s.who.agent,
                "kind": s.kind,
                "computer": s.computer,
                "started": s.started,
                "ended": ended_at(s, changes),
                "name": s.name or None,
                "purpose": s.purpose or None,
                "changes": counted.get(s.id, 0),
            }
            for s in sorted(sessions, key=lambda s: (s.started, s.id))
        ],
        "comments": [
            {
                "id": f.comment.id,
                "on": f.comment.on,
                "target": f.comment.target,
                "words": f.words,
                "author": f.comment.author.name,
                "agent": f.comment.author.agent,
                "time": f.comment.time,
                "edited": f.edited or None,
                "status": f.status,
            }
            for f in sorted(comments.values(), key=lambda f: (f.comment.time, f.comment.id))
            if not f.deleted
        ],
        "releases": [
            {
                "id": r.id,
                "version": r.version,
                "notes": r.notes,
                "who": r.who.name,
                "time": r.time,
                "changes": len(grouped[r.id]),
                "github": r.github or None,
            }
            for r in sorted(releases, key=lambda r: (r.time, r.id))
        ],
    }


def merged(
    change: Change,
    now: str,
    before_text: str | None,
    after_text: str | None,
    write: FileWrite,
    secrets: Iterable[str],
) -> Change:
    """A change with the next edit of its file merged in: its difference the whole of the minute's change."""
    edits = change.edits + 1
    note = no_difference(write.path, write.size, after_text is not None)
    diff, added, removed = ("", 0, 0)
    if not note and before_text is not None and after_text is not None:
        diff, added, removed = unified(before_text, after_text, write.path, secrets)
    inside = sections(write.path, after_text, diff) if change.action != "made" else []
    words = file_words(
        change.action,
        write.path,
        added,
        removed,
        edits,
        note=note,
        outside=change.who == "outside",
        inside=inside,
    )
    return replace(
        change,
        sections=inside,
        last=now,
        edits=edits,
        diff=diff,
        added=added,
        removed=removed,
        after=write.after_sha,
        size=write.size,
        note=note,
        words=words,
    )
