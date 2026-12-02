"""A project's guard as files (services/project_guard.py; domain/project_guard.py the rules): the project's
files walked (os.scandir: on a Windows share a folder's listing carries each file's size and time, so a look
costs one listing a folder, and a file is hashed only when its size or time moved), .sab/guard/ read and
written (one small fingerprint file a guarded file, so two computers on one share saving two files at the same
instant never write the same one; an older .sab/guard.json converted once), the versions in
.sab/versions/<path>/<UTC time> (kept, listed, read, put back, pruned; a rebase's pinned in .sab/pinned.json
until the next release), and the watcher every atomic write tells (adapters/atomic_files.py WATCHERS): the
app's own writes of a guarded file of the open project keep the bytes before and after and take the new
fingerprint, so only a change made outside any Swiss Army Bench is ever said."""

from __future__ import annotations

import contextlib
import hashlib
import os
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from swissarmybench.adapters import atomic_files
from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.domain import project_guard as rules
from swissarmybench.domain.history import FileWrite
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
        # a fingerprint file's whole path -> (size, mtime_ns, what it says)
        self._prints: dict[str, tuple[int, int, tuple[str, Print] | None]] = {}
        self._pinning: tuple[str, dict[str, set[str]]] | None = None  # a rebase's: its folder, the names kept
        # The project's history (services/history.py wrote): told of each app write with its bytes before and
        # after (a data file's or one over 5 MB: fingerprints only). A listener's failure never fails a write.
        self.listeners: list[Callable[[FileWrite], None]] = []
        self._held: dict[str, tuple[bool, bytes | None, str, int]] = {}  # a path: existed, bytes, sha, size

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
        if found is None:
            return
        if not path.is_file():
            self._held[str(path)] = (False, None, "", 0)
            return
        root, rel = found
        try:
            stat = path.stat()
            if rules.versioned(rel, stat.st_size):
                data = path.read_bytes()
                self.keep_version(str(root), rel, data)
                self._held[str(path)] = (True, data, _sha(data), len(data))
            else:
                cached = self._hashes.get(str(path))
                same = cached is not None and cached[:2] == (stat.st_size, stat.st_mtime_ns)
                self._held[str(path)] = (True, None, cached[2] if cached and same else "", stat.st_size)
        except OSError:
            return

    def _tell(self, root: Path, rel: str, path: Path, after: bytes | None, sha: str, size: int) -> None:
        existed, before, before_sha, was = self._held.pop(str(path), (True, None, "", 0))
        kept = after if rules.versioned(rel, size) else None
        write = FileWrite(str(root), rel, existed, before, before_sha, kept, sha, size, after is None, was)
        for listener in list(self.listeners):
            try:
                listener(write)
            except Exception:  # noqa: S112 (a listener never fails a write)
                continue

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
        self._tell(root, rel, path, data, _sha(data), len(data))

    def removed(self, path: Path) -> None:
        """An app took this file away: let go of its fingerprint (its last bytes were kept by `before`)."""
        found = self._relative(path)
        if found is None:
            return
        root, rel = found
        self._hashes.pop(str(path), None)
        self.update(str(root), {}, [rel])
        self._tell(root, rel, path, None, "", 0)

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

    # ===== the fingerprints: .sab/guard/, one small file a guarded file =====

    @staticmethod
    def _ignore(root: Path) -> rules.Ignore:
        try:
            return rules.Ignore((root / ".gitignore").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return rules.Ignore()

    def _convert(self, folder: str) -> None:
        """An older project's single .sab/guard.json read once, written as one file a fingerprint (a print
        already in .sab/guard/ wins), then removed."""
        old = Path(folder) / rules.GUARD_FILE
        if not old.is_file():
            return
        with self._lock:
            try:
                prints = rules.read_guard(old.read_text(encoding="utf-8")) or {}
            except (OSError, UnicodeDecodeError):
                prints = {}
            place = Path(folder) / rules.GUARD_FOLDER
            place.mkdir(parents=True, exist_ok=True)
            for rel, printed in prints.items():
                target = place / rules.print_name(rel)
                if not target.exists():
                    write_atomic(target, rules.print_text(rel, printed), newline="\n")
            old.unlink(missing_ok=True)

    def read(self, folder: str) -> dict[str, Print] | None:
        """Every fingerprint (None: none yet: the project gets its first look). A fingerprint file is read
        again
        only when its size or time moved (a look costs one listing of .sab/guard/)."""
        self._convert(folder)
        place = Path(folder) / rules.GUARD_FOLDER
        try:
            entries = list(os.scandir(place))
        except OSError:
            return None
        out: dict[str, Print] = {}
        for entry in entries:
            if not entry.name.endswith(".json"):
                continue
            try:
                stat = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            cached = self._prints.get(entry.path)
            if cached is None or cached[:2] != (stat.st_size, stat.st_mtime_ns):
                try:
                    found = rules.read_print(Path(entry.path).read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError):
                    found = None
                cached = (stat.st_size, stat.st_mtime_ns, found)
                self._prints[entry.path] = cached
            found = cached[2]
            if found is not None and rules.print_name(found[0]) == entry.name:
                out[found[0]] = found[1]
        return out

    def _put(self, place: Path, rel: str, printed: Print) -> None:
        write_atomic(
            place / rules.print_name(rel), rules.print_text(rel, printed), if_changed=True, newline="\n"
        )

    def update(self, folder: str, prints: dict[str, Print], gone: list[str]) -> None:
        """These fingerprints written and these taken away, each its own file: nothing else is read or
        written, so another computer's save of another file at the same instant is never lost."""
        self._convert(folder)
        place = Path(folder) / rules.GUARD_FOLDER
        if not place.is_dir():
            return  # not guarded yet: the first look takes every file as it is
        with self._lock:
            for rel, printed in prints.items():
                self._put(place, rel, printed)
            for rel in gone:
                (place / rules.print_name(rel)).unlink(missing_ok=True)

    def replace(self, folder: str, prints: dict[str, Print]) -> None:
        """The first look: every fingerprint written, any other one taken away."""
        self._convert(folder)
        place = Path(folder) / rules.GUARD_FOLDER
        with self._lock:
            place.mkdir(parents=True, exist_ok=True)
            wanted = {rules.print_name(rel) for rel in prints}
            for rel, printed in prints.items():
                self._put(place, rel, printed)
            for item in place.glob("*.json"):
                if item.name not in wanted:
                    item.unlink(missing_ok=True)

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
        """Is anything changed outside the app (the Project Explorer's card)? False with no fingerprints
        yet."""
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
                        self._pinned_now(folder, rel, names[-1])
                        return False
                except OSError:
                    pass
            self._gitignore(Path(folder))
            name = base = _now_name()
            taken = set(names)
            n = 1
            while name in taken:  # two saves in one millisecond: base-001, base-002, still in time order
                name = f"{base}-{n:03d}"
                n += 1
            write_atomic(place / name, data)
            self._pinned_now(folder, rel, name)
            self.prune(folder)
        return True

    # ===== a rebase's versions, pinned until the next release =====

    def _pinned_now(self, folder: str, rel: str, name: str) -> None:
        if self._pinning is not None and os.path.abspath(self._pinning[0]) == os.path.abspath(folder):
            self._pinning[1].setdefault(rel, set()).add(name)

    @staticmethod
    def pins(folder: str) -> dict[str, Any]:
        try:
            return rules.read_pinned((Path(folder) / rules.PINNED).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return {}

    @contextlib.contextmanager
    def pinning(self, folder: str, rebase: str, backup: str | None) -> Iterator[None]:
        """Every version kept while the block runs (a rebase's writes) pinned in .sab/pinned.json, with the
        rebase's version and its backup folder: never pruned until unpin (the next release)."""
        with self._lock:
            self._pinning = (folder, {})
        try:
            yield
        finally:
            with self._lock:
                _place, kept = self._pinning or (folder, {})
                self._pinning = None
                pins = self.pins(folder)
                files: dict[str, list[str]] = dict(pins.get("files") or {})
                for rel, names in kept.items():
                    files[rel] = sorted({*files.get(rel, []), *names})
                if files or backup:
                    self._gitignore(Path(folder))
                    text = rules.pinned_text(
                        {"rebase": rebase, "backup": backup or pins.get("backup"), "files": files}
                    )
                    write_atomic(Path(folder) / rules.PINNED, text, if_changed=True, newline="\n")

    def unpin(self, folder: str) -> bool:
        """The pin lifted (the project's next release went): its versions age out like any other from now."""
        with self._lock:
            path = Path(folder) / rules.PINNED
            had = path.is_file()
            path.unlink(missing_ok=True)
            if had:
                self.prune(folder)
        return had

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
        dropped = rules.to_drop(found, pinned=rules.pinned_set(self.pins(folder)))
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
