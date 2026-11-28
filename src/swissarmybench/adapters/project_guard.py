"""A project's guard as files (services/project_guard.py; domain/project_guard.py the rules): the project's
files walked (os.scandir: on a Windows share a folder's listing carries each file's size and time, so a look
costs one listing a folder, and a file is hashed only when its size or time moved), .sab/guard.json read and
written (read again and merged just before each write, so two computers on one share keep each other's
fingerprints), the versions in .sab/versions/<path>/<UTC time> (kept, listed, read, put back, pruned), and the
watcher every atomic write tells (adapters/atomic_files.py WATCHERS): the app's own writes of a guarded file
of
the open project keep the bytes before and after and take the new fingerprint, so only a change made outside
any Swiss Army Bench is ever said."""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from swissarmybench.adapters import atomic_files
from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.domain import project_guard as rules
from swissarmybench.domain.project_guard import Print

MOST_FILES = 20_000  # a project's files looked at, at most


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_of(path: Path) -> str | None:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _now_name() -> str:
    return rules.version_name(datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")[:-3] + "Z")


class GuardFiles:
    """One app's guard. `project`: the open project's folder (None: none open), asked as each write is
    told."""

    def __init__(self, project: Callable[[], str | None] = lambda: None) -> None:
        self._project = project
        self._lock = threading.RLock()
        self._hashes: dict[str, tuple[int, int, str]] = {}  # whole path -> (size, mtime_ns, sha)

    # ===== the watcher =====

    def watch(self) -> GuardFiles:
        if self not in atomic_files.WATCHERS:
            atomic_files.WATCHERS.append(self)
        return self

    def unwatch(self) -> None:
        while self in atomic_files.WATCHERS:
            atomic_files.WATCHERS.remove(self)

    def _relative(self, path: Path) -> tuple[Path, str] | None:
        folder = self._project()
        if not folder:
            return None
        root = Path(folder)
        try:
            rel = Path(os.path.abspath(path)).relative_to(os.path.abspath(root)).as_posix()
        except ValueError:
            return None
        return (root, rel) if rules.guarded(rel, self._ignore(root)) else None

    def before(self, path: Path) -> None:
        """An app write is about to replace this file: its bytes now kept as a version (when guarded)."""
        found = self._relative(path)
        if found is None or not path.is_file():
            return
        root, rel = found
        try:
            if rules.versioned(rel, path.stat().st_size):
                self.keep_version(str(root), rel, path.read_bytes())
        except OSError:
            return

    def after(self, path: Path, body: bytes | None) -> None:
        """An app wrote this file: the new bytes kept and fingerprinted."""
        found = self._relative(path)
        if found is None:
            return
        root, rel = found
        try:
            data = body if body is not None else path.read_bytes()
            stat = path.stat()
        except OSError:
            return
        if rules.versioned(rel, len(data)):
            self.keep_version(str(root), rel, data)
        self._hashes[str(path)] = (stat.st_size, stat.st_mtime_ns, _sha(data))
        self.update(str(root), {rel: Print(_sha(data), stat.st_size, stat.st_mtime_ns)}, [])

    def removed(self, path: Path) -> None:
        """An app took this file away: let go of its fingerprint (its last bytes were kept by `before`)."""
        found = self._relative(path)
        if found is None:
            return
        root, rel = found
        self._hashes.pop(str(path), None)
        self.update(str(root), {}, [rel])

    def keeps(self, folder: str, rel: str) -> bool:
        """Does an app write of this file keep its bytes before as a version (a guarded file of the open
        project, not a data file, 5 MB at most)? A missing file: nothing to keep, so True."""
        path = Path(folder) / rel
        found = self._relative(path)
        if found is None:
            return False
        try:
            return rules.versioned(found[1], path.stat().st_size) if path.is_file() else True
        except OSError:
            return False

    # ===== guard.json =====

    @staticmethod
    def _ignore(root: Path) -> rules.Ignore:
        try:
            return rules.Ignore((root / ".gitignore").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return rules.Ignore()

    @staticmethod
    def read(folder: str) -> dict[str, Print] | None:
        try:
            return rules.read_guard((Path(folder) / rules.GUARD_FILE).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return None

    def update(self, folder: str, prints: dict[str, Print], gone: list[str]) -> None:
        """guard.json read again, these fingerprints set and these taken out, written when it changes."""
        with self._lock:
            kept = self.read(folder)
            if kept is None:
                return  # not guarded yet: the first look takes every file as it is
            kept.update(prints)
            for path in gone:
                kept.pop(path, None)
            write_atomic(
                Path(folder) / rules.GUARD_FILE, rules.guard_text(kept), if_changed=True, newline="\n"
            )

    def replace(self, folder: str, prints: dict[str, Print]) -> None:
        with self._lock:
            write_atomic(
                Path(folder) / rules.GUARD_FILE, rules.guard_text(prints), if_changed=True, newline="\n"
            )

    # ===== the files as they are =====

    def walk(self, folder: str) -> dict[str, Print]:
        """Every guarded file now: its fingerprint (hashed only when its size or time moved)."""
        root = Path(folder)
        ignore = self._ignore(root)
        known = self.read(folder) or {}
        out: dict[str, Print] = {}
        stack = [(root, "")]
        while stack and len(out) < MOST_FILES:
            here, prefix = stack.pop()
            try:
                entries = list(os.scandir(here))
            except OSError:
                continue
            for entry in entries:
                rel = f"{prefix}{entry.name}"
                if not rules.guarded(rel, ignore):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((Path(entry.path), rel + "/"))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                out[rel] = self._print(Path(entry.path), rel, stat.st_size, stat.st_mtime_ns, known)
        return out

    def _print(self, path: Path, rel: str, size: int, mtime: int, known: dict[str, Print]) -> Print:
        cached = self._hashes.get(str(path))
        if cached and cached[:2] == (size, mtime):
            return Print(cached[2], size, mtime)
        said = known.get(rel)
        if said and said.size == size and said.mtime == mtime:
            return said
        sha = _sha_of(path) or ""
        self._hashes[str(path)] = (size, mtime, sha)
        return Print(sha, size, mtime)

    def outside(self, folder: str) -> bool:
        """Is anything changed outside the app (the Project Explorer's card)? False with no guard.json yet."""
        kept = self.read(folder)
        return kept is not None and bool(rules.plan(kept, self.walk(folder)).outside)

    # ===== the versions =====

    @staticmethod
    def _versions_of(folder: str, rel: str) -> Path:
        return Path(folder) / rules.VERSIONS / rel

    def keep_version(self, folder: str, rel: str, data: bytes) -> bool:
        """These bytes kept as the file's newest version, unless the newest already holds them."""
        place = self._versions_of(folder, rel)
        with self._lock:
            names = sorted(p.name for p in place.iterdir()) if place.is_dir() else []
            if names:
                try:
                    if (place / names[-1]).read_bytes() == data:
                        return False
                except OSError:
                    pass
            self._gitignore(Path(folder))
            name = base = _now_name()
            while name in names:
                name = f"{base}-{len(names)}"
                names.append(name)
            write_atomic(place / name, data)
            self.prune(folder)
        return True

    def versions(self, folder: str, rel: str) -> list[tuple[str, str]]:
        """A file's versions, oldest first: (time, sha)."""
        place = self._versions_of(folder, rel)
        if not place.is_dir():
            return []
        out = []
        for item in sorted(place.iterdir(), key=lambda p: p.name):
            sha = _sha_of(item) if item.is_file() else None
            if sha:
                out.append((item.name, sha))
        return out

    def version_bytes(self, folder: str, rel: str, sha: str) -> bytes | None:
        for name, found in reversed(self.versions(folder, rel)):
            if found == sha:
                return (self._versions_of(folder, rel) / name).read_bytes()
        return None

    def prune(self, folder: str) -> int:
        top = Path(folder) / rules.VERSIONS
        if not top.is_dir():
            return 0
        found = []
        for dirpath, _dirs, files in os.walk(top):
            here = Path(dirpath)
            for name in files:
                try:
                    size = (here / name).stat().st_size
                except OSError:
                    continue
                found.append(rules.Version(here.relative_to(top).as_posix(), name, size))
        dropped = rules.to_drop(found)
        for version in dropped:
            (top / version.path / version.name).unlink(missing_ok=True)
        return len(dropped)

    def _gitignore(self, root: Path) -> None:
        path = root / rules.GITIGNORE
        try:
            text = path.read_text(encoding="utf-8") if path.is_file() else None
        except (OSError, UnicodeDecodeError):
            return
        added = rules.gitignore_with(text)
        if added is not None:
            write_atomic(path, added, newline="\n")

    # ===== put back, read =====

    def restore(self, folder: str, rel: str, data: bytes) -> Print:
        """The file written back with these bytes (an app write: kept and fingerprinted by the watcher
        too)."""
        path = Path(folder) / rel
        write_atomic(path, data)
        stat = path.stat()
        printed = Print(_sha(data), stat.st_size, stat.st_mtime_ns)
        self._hashes[str(path)] = (stat.st_size, stat.st_mtime_ns, printed.sha)
        self.update(folder, {rel: printed}, [])
        return printed

    @staticmethod
    def bytes_of(folder: str, rel: str) -> bytes | None:
        try:
            return (Path(folder) / rel).read_bytes()
        except OSError:
            return None

    @staticmethod
    def text(folder: str, rel: str, most: int = 1_000_000) -> str | None:
        """A file's text as it is now (None: gone, too large, or not text)."""
        path = Path(folder) / rel
        try:
            if path.stat().st_size > most:
                return None
            return path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None
