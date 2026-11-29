"""Projects guarded by the app (the owner, 2026-11-28: "it should all be packaged somehow. So users cant
destroy a project from within a folder without the application"; asked, "Folder, guarded by the app"). A
project stays a folder: the app keeps each file's fingerprint as an app (on any computer) last wrote or saw
it, says plainly when one was changed, deleted or added outside it, and keeps the last versions so it can
put them back. Git keeps working beside it.

  .sab/guard/       each guarded file's fingerprint in a small file of its own, named by the sha256 of its
                    path (<sha>.json: its path, sha256, size and time; never its contents): two saves on two
                    computers at the same instant never write the same file (the owner, 2026-11-29: "Make it
                    airtight"); shared on a file share, so a teammate's app save is not "outside";
                    byte-stable.
                    An older project's single .sab/guard.json is read once, written as these, then removed
  guarded           every file of the project but what Git ignores (its top .gitignore), .sab/ (the app's own
                    state: guard.json, versions, presence, collaboration), sandbox/, .venv/, .git/, builds/,
                    caches, an atomic write's temporary file and Excel's owner file
  the plan          changed (other bytes), deleted, added (not fingerprinted), unchanged
  versions          .sab/versions/<path>/<UTC time>: a guarded file's bytes before and after each app write
                    (a data file or one over 5 MB is fingerprinted, never kept); the last 10 a file,
                    50 MB a project, the oldest dropped first; Git-ignored (.sab/.gitignore, itself ignored)
  pinned            a rebase's versions (and its .sab/backup/ copy) named in .sab/pinned.json: never pruned
                    until the project's next release succeeds, then they age out like any other (the owner,
                    2026-11-29: "Pin until next release")
  the words         "3 files were changed outside Swiss Army Bench: orders.sql, data.ipynb, …"; each file's
                    choices: Keep their change, Put mine back (a version is kept), Show the difference

Pure rules: no I/O, no clock.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

GUARD_FILE: str = ".sab/guard.json"  # an older project's one file: read once, converted, removed
GUARD_FOLDER: str = ".sab/guard"  # one fingerprint file a guarded file
VERSIONS: str = ".sab/versions"
PINNED: str = ".sab/pinned.json"  # a rebase's versions, kept until the next release
FORMAT: int = 1
KEEP_EACH: int = 10  # versions a file
KEEP_BYTES: int = 50 * 1024 * 1024  # versions a project
LARGEST_KEPT: int = 5 * 1024 * 1024  # a file over this is fingerprinted, never kept as a version
NAMED_IN_WORDS: int = 3  # files the notice names before "…"
SKIPPED_TOP: frozenset[str] = frozenset({".sab", "sandbox", ".venv", ".git", "builds", "node_modules"})
SKIPPED_ANYWHERE: frozenset[str] = frozenset(
    {"__pycache__", ".ipynb_checkpoints", ".pytest_cache", ".mypy_cache"}
)
# .sab/.gitignore's lines (it ignores itself too: opening a project never leaves Git a change to push).
GITIGNORE: str = ".sab/.gitignore"
GITIGNORE_LINES: tuple[str, ...] = (
    "/.gitignore",
    "/guard.json",
    "/guard/",
    "/versions/",
    "/presence/",
    "/pinned.json",
)
STATES: tuple[str, ...] = ("changed", "deleted", "added")
# A data file is fingerprinted, never kept as a version: rows are never copied into .sab/ by the guard.
DATA_ENDINGS: tuple[str, ...] = (
    ".csv",
    ".tsv",
    ".parquet",
    ".xlsx",
    ".xlsm",
    ".xls",
    ".xlsb",
    ".duckdb",
    ".db",
    ".sqlite",
    ".jsonl",
    ".ndjson",
    ".arrow",
    ".feather",
    ".pbix",
    ".avro",
    ".orc",
)
_TEMPORARY = re.compile(r"^\..+\.\d+\.[0-9a-f]{8}\.tmp$")


@dataclass(frozen=True)
class Print:
    """One file's fingerprint."""

    sha: str
    size: int
    mtime: int = 0  # nanoseconds: a cheap look first; the hash decides

    def to_json(self) -> dict[str, Any]:
        return {"sha": self.sha, "size": self.size, "mtime": self.mtime}


class Ignore:
    """The project's top .gitignore, enough of Git's rules for the guard: blank lines and # comments skipped,
    ! taken back, a trailing / a folder only, a leading or inner / anchored at the top, * ? [] as fnmatch,
    and **."""

    def __init__(self, text: str = "") -> None:
        self.rules: list[tuple[bool, bool, bool, str]] = []  # negated, folder only, anchored, pattern
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            line = line[1:] if negated else line
            folder = line.endswith("/")
            line = line.rstrip("/")
            anchored = "/" in line
            self.rules.append((negated, folder, anchored, line.lstrip("/")))

    def _hits(self, path: str, is_folder: bool) -> bool:
        hit = False
        for negated, folder, anchored, pattern in self.rules:
            if folder and not is_folder:
                continue
            target = path if anchored else path.rsplit("/", 1)[-1]
            if fnmatch.fnmatchcase(target, pattern) or (
                "**" in pattern and fnmatch.fnmatchcase(target, pattern.replace("**/", ""))
            ):
                hit = not negated
        return hit

    def ignored(self, path: str) -> bool:
        parts = path.split("/")
        return any(self._hits("/".join(parts[:i]), i < len(parts)) for i in range(1, len(parts) + 1))


def guarded(path: str, ignore: Ignore | None = None) -> bool:
    """Is this relative path (slashes) one the guard keeps?"""
    parts = [p for p in path.split("/") if p]
    if not parts or ".." in parts or parts[0] in SKIPPED_TOP or set(parts) & SKIPPED_ANYWHERE:
        return False
    name = parts[-1]
    if _TEMPORARY.match(name) or name.startswith("~$") or name.endswith((".tmp", ".part", ".theirs")):
        return False
    return not (ignore and ignore.ignored("/".join(parts)))


def versioned(path: str, size: int) -> bool:
    """Is a version of this file kept? Text and code up to 5 MB; never a data file (its rows stay put)."""
    return size <= LARGEST_KEPT and not path.lower().endswith(DATA_ENDINGS)


def guard_text(prints: Mapping[str, Print]) -> str:
    """guard.json's text: sorted, one file a line, the same bytes for the same files."""
    lines = [f"  {json.dumps(p)}: {json.dumps(prints[p].to_json(), sort_keys=True)}" for p in sorted(prints)]
    return '{\n "format": 1,\n "files": {\n' + ",\n".join(f" {line}" for line in lines) + "\n }\n}\n"


def print_name(path: str) -> str:
    """A guarded file's fingerprint file in .sab/guard/: the sha256 of its relative path (slashes), so two
    files never share one and the name says nothing of the path."""
    return hashlib.sha256(path.encode("utf-8")).hexdigest() + ".json"


def print_text(path: str, printed: Print) -> str:
    """One fingerprint file's text: its path and print, sorted keys, the same bytes for the same file."""
    return json.dumps({"format": FORMAT, "path": path} | printed.to_json(), sort_keys=True) + "\n"


def read_print(text: str | None) -> tuple[str, Print] | None:
    """One fingerprint file read back (None: not one we can read; the file is then looked at again)."""
    try:
        raw = json.loads(text) if text is not None else None
    except ValueError:
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("path"), str):
        return None
    if not isinstance(raw.get("sha"), str) or not isinstance(raw.get("size"), int):
        return None
    mtime = raw.get("mtime")
    return str(raw["path"]), Print(raw["sha"], int(raw["size"]), int(mtime) if isinstance(mtime, int) else 0)


def read_guard(text: str | None) -> dict[str, Print] | None:
    """guard.json read back (None: none yet, or not one we can read: the project gets its first look)."""
    if text is None:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return None
    out: dict[str, Print] = {}
    for path, raw in files.items():
        if isinstance(raw, dict) and isinstance(raw.get("sha"), str) and isinstance(raw.get("size"), int):
            out[str(path)] = Print(raw["sha"], int(raw["size"]), int(raw.get("mtime") or 0))
    return out


@dataclass(frozen=True)
class Plan:
    changed: tuple[str, ...]
    deleted: tuple[str, ...]
    added: tuple[str, ...]
    unchanged: tuple[str, ...]

    @property
    def outside(self) -> list[str]:
        return [*self.changed, *self.deleted, *self.added]


def plan(kept: Mapping[str, Print], now: Mapping[str, Print]) -> Plan:
    """The files as fingerprinted against the files as they are: changed, deleted, added, unchanged."""
    changed = sorted(p for p in kept.keys() & now.keys() if kept[p].sha != now[p].sha)
    return Plan(
        changed=tuple(changed),
        deleted=tuple(sorted(kept.keys() - now.keys())),
        added=tuple(sorted(now.keys() - kept.keys())),
        unchanged=tuple(sorted(p for p in kept.keys() & now.keys() if kept[p].sha == now[p].sha)),
    )


def entries(
    found: Plan, versions: Mapping[str, Iterable[str]], kept: Mapping[str, Print]
) -> list[dict[str, Any]]:
    """Each file outside the app's word: its state and what may be done (Put mine back needs a version of
    the bytes the app last wrote or saw; an added file has none)."""
    out: list[dict[str, Any]] = []
    for state, paths in (("changed", found.changed), ("deleted", found.deleted), ("added", found.added)):
        for path in paths:
            restorable = state != "added" and path in kept and kept[path].sha in set(versions.get(path, ()))
            out.append(
                {
                    "path": path,
                    "state": state,
                    "keep": True,
                    "restore": restorable,
                    "diff": state == "changed" and restorable,
                }
            )
    return out


def words(paths: list[str]) -> str | None:
    """One short notice naming the files (None: nothing outside)."""
    if not paths:
        return None
    names = [p.rsplit("/", 1)[-1] for p in paths]
    shown = ", ".join(names[:NAMED_IN_WORDS]) + (", …" if len(names) > NAMED_IN_WORDS else "")
    count = len(paths)
    verb = "was" if count == 1 else "were"
    return f"{count} file{'' if count == 1 else 's'} {verb} changed outside Swiss Army Bench: {shown}"


def version_name(now_iso_compact: str) -> str:
    """A version's file name: its UTC time, sortable (20261128T101500123Z)."""
    return re.sub(r"[^0-9TZ]", "", now_iso_compact)[:20] or "0"


@dataclass(frozen=True)
class Version:
    path: str  # the guarded file's
    name: str  # its time
    size: int


def to_drop(
    versions: Iterable[Version],
    each: int = KEEP_EACH,
    most: int = KEEP_BYTES,
    pinned: frozenset[tuple[str, str]] = frozenset(),
) -> list[Version]:
    """The versions pruned: past the last `each` of a file, then the oldest first until `most` bytes. A pinned
    one ((path, name): a rebase's, until the next release) is never dropped nor counted."""
    by_file: dict[str, list[Version]] = {}
    for v in versions:
        if (v.path, v.name) in pinned:
            continue
        by_file.setdefault(v.path, []).append(v)
    drop: list[Version] = []
    kept: list[Version] = []
    for items in by_file.values():
        items.sort(key=lambda v: v.name)
        drop += items[:-each] if len(items) > each else []
        kept += items[-each:]
    total = sum(v.size for v in kept)
    for v in sorted(kept, key=lambda v: (v.name, v.path)):
        if total <= most:
            break
        drop.append(v)
        total -= v.size
    return drop


# ===== a rebase's versions, pinned until the next release =====


def pinned_text(pins: Mapping[str, Any]) -> str:
    """.sab/pinned.json's text: {"format", "rebase": the version rebased onto, "backup": its .sab/backup/
    folder or null, "files": {path: [version names]}}; sorted, the same bytes for the same pins."""
    raw = pins.get("files")
    files: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
    data = {
        "format": FORMAT,
        "rebase": pins.get("rebase"),
        "backup": pins.get("backup"),
        "files": {str(p): sorted({str(n) for n in names}) for p, names in sorted(files.items()) if names},
    }
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


def read_pinned(text: str | None) -> dict[str, Any]:
    """.sab/pinned.json read back ({} : none, or not one we can read)."""
    try:
        raw = json.loads(text) if text is not None else None
    except ValueError:
        return {}
    if not isinstance(raw, dict) or not isinstance(raw.get("files"), dict):
        return {}
    files = {
        str(p): [str(n) for n in names if isinstance(n, str)]
        for p, names in raw["files"].items()
        if isinstance(names, list)
    }
    return {"rebase": raw.get("rebase"), "backup": raw.get("backup"), "files": files}


def pinned_set(pins: Mapping[str, Any]) -> frozenset[tuple[str, str]]:
    """The pinned versions as (path, name) pairs, for to_drop."""
    raw = pins.get("files")
    files: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
    return frozenset((str(p), str(n)) for p, names in files.items() for n in names)


def gitignore_with(text: str | None) -> str | None:
    """.sab/.gitignore with the guard's lines added (None: they are there already)."""
    have = {line.strip() for line in (text or "").splitlines()}
    missing = [line for line in GITIGNORE_LINES if line not in have and line.rstrip("/") not in have]
    if not missing:
        return None
    base = text or ""
    if base and not base.endswith("\n"):
        base += "\n"
    return (
        base
        + "# Swiss Army Bench's guard: kept versions, who is here, the fingerprints (this folder only).\n"
        + ("\n".join(missing) + "\n")
    )


def conflict_words(name: str, by: str | None) -> str:
    """A save over a file someone else changed: never silent."""
    who = f" by {by}" if by else ""
    return f"{name} was changed{who} since you opened it: Reload, or Keep mine to save over it."
