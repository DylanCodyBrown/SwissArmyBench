"""Each line's last change (the owner, 2026-12-02: "Yes add it", after reading how Scion keeps blame as
derived data): for every text file the history covers, which change last touched each line, worked out from
the history's own records (each change's unified difference), never by running git. A file's map is made
once a change, from the one before (services/history.py keeps it in the state folder's cache, rebuilt from
.sab/history/ when missing), never again for a hover. A line older than the history is "Before the
history"; one changed outside the app is that change's, of the "Outside Swiss Army Bench" session. Pure
rules: no I/O, no clock."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from swissarmybench.domain.history import HUNK, Change

BEFORE_ID = ""  # a line older than the history: "Before the history"


def apply_diff(lines: Sequence[str], diff: str, change_id: str) -> list[str]:
    """A file's line map (each line's last change, by id) after a change's unified difference: context lines
    keep theirs, removed lines go, added lines are this change's. Lines past what is known are older than the
    history."""
    old = list(lines)
    out: list[str] = []
    at = 0  # the next line of the file before, 0-based

    def take() -> str:
        return old[at] if at < len(old) else BEFORE_ID

    for line in diff.splitlines():
        if line.startswith(("---", "+++")):
            continue
        found = HUNK.match(line)
        if found:
            start = max(int(found.group(1)) - 1, 0) if int(found.group(2) or 1) else int(found.group(1))
            while at < start:
                out.append(take())
                at += 1
            continue
        mark = line[:1]
        if mark in (" ", ""):
            out.append(take())
            at += 1
        elif mark == "-":
            at += 1
        elif mark == "+":
            out.append(change_id)
    out.extend(old[at:])
    return out


def line_map(path: str, changes: Sequence[Change]) -> list[str]:
    """A file's line map built from its changes in time order (a rename carries the old file's map along; a
    delete clears it; a change with no difference kept leaves it as it was)."""
    ordered = file_changes(changes)
    return _map_upto(path, ordered, len(ordered))


def _map_upto(path: str, ordered: Sequence[Change], stop: int) -> list[str]:
    current: list[str] = []
    for i, c in enumerate(ordered[:stop]):
        if c.target == path:
            current = next_map(current, c, ordered, i)
    return current


def next_map(current: Sequence[str], c: Change, ordered: Sequence[Change], index: int) -> list[str]:
    """A file's map after one more of its changes (`ordered` every file change in time order, `index` this
    one's place in it: a rename takes the old file's map as it was then)."""
    if c.action == "renamed" and c.was:
        return _map_upto(c.was, ordered, index)
    if c.action == "deleted":
        return []
    if c.diff:
        return apply_diff([] if c.action == "made" else current, c.diff, c.id)
    return list(current)


def file_changes(changes: Iterable[Change]) -> list[Change]:
    """Every file change in time order (what the line maps are made from)."""
    return sorted((c for c in changes if c.kind == "file"), key=lambda c: (c.time, c.id))


def signature(path: str, changes: Sequence[Change]) -> list[list[Any]]:
    """What a file's map was made from: its changes' ids and edits, in order (a merged edit changes it)."""
    mine = [c for c in file_changes(changes) if c.target == path]
    return [[c.id, c.edits] for c in mine]


def ranges(lines: Sequence[str], first: int = 1, last: int | None = None) -> list[tuple[int, int, str]]:
    """Runs of lines (1-based, inclusive) with the same last change, from `first` to `last`."""
    end = last if last is not None else max(len(lines), first)
    out: list[tuple[int, int, str]] = []
    for n in range(max(first, 1), end + 1):
        ident = lines[n - 1] if n - 1 < len(lines) else BEFORE_ID
        if out and out[-1][2] == ident and out[-1][1] == n - 1:
            out[-1] = (out[-1][0], n, ident)
        else:
            out.append((n, n, ident))
    return out
