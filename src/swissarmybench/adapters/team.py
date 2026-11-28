"""A team's local copy and this computer's library as files (services/team.py): each file's hash (to compare
two
folders without reading them twice), files copied from one folder to another, a new team's layout written, a
folder made, and Show its folder (the system's file manager, the user's click). A team folder on a share
(2026-11-28): whether it answers in time (a dead share can hang a stat for half a minute: asked in a thread
that is not waited for past its seconds), its marker read and written, its top's names (an older team
library is told by them), its projects counted, its library's last read copy kept (only the files whose size
or time moved), and the frozen folders a write is refused in (adapters/atomic_files.py FROZEN)."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

from swissarmybench.adapters import atomic_files
from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.domain import team_folder as folder_rules


def answers(folder: str, seconds: float = folder_rules.REACH_SECONDS) -> bool:
    """Is the folder there, answering within `seconds`? (A thread that is never waited for past them.)"""
    return bool(said(folder, seconds))


def said(folder: str, seconds: float = folder_rules.REACH_SECONDS) -> bool | None:
    """The folder there (True), not there (False), or no answer within `seconds` (None: a share that
    hangs)."""
    found: list[bool] = []

    def look() -> None:
        try:
            found.append(Path(folder).expanduser().is_dir())
        except OSError:
            found.append(False)

    worker = threading.Thread(target=look, daemon=True, name="sab-team-reach")
    worker.start()
    worker.join(seconds)
    return found[0] if found else None


class TeamFiles:
    def __init__(self, show: Callable[[str], None]) -> None:
        self._show = show

    @staticmethod
    def hashes(folder: str) -> dict[str, str]:
        """Every file under the folder (relative slash path -> sha256), .git/ and links left out."""
        root = Path(folder).expanduser()
        out: dict[str, str] = {}
        if not root.is_dir():
            return out
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d != ".git")
            for name in sorted(filenames):
                path = Path(dirpath) / name
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(root).as_posix()
                out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        return out

    @staticmethod
    def copy(source: str, target: str, paths: list[str]) -> None:
        """Each named file copied from source to the same place under target (folders made)."""
        top, to = Path(source).expanduser(), Path(target).expanduser()
        for rel in paths:
            if rel.startswith("/") or ".." in rel.split("/"):
                continue
            destination = to / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(top / rel, destination)

    @staticmethod
    def write(folder: str, files: dict[str, bytes]) -> None:
        root = Path(folder).expanduser()
        for rel, data in files.items():
            write_atomic(root / rel, data, if_changed=True)

    # ===== a team folder =====

    @staticmethod
    def reachable(folder: str) -> bool:
        return answers(folder)

    @staticmethod
    def marker(folder: str) -> str | None:
        try:
            return (Path(folder).expanduser() / folder_rules.MARKER).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    @staticmethod
    def names(folder: str) -> list[str]:
        try:
            return sorted(entry.name for entry in os.scandir(Path(folder).expanduser()))
        except OSError:
            return []

    @staticmethod
    def projects(folder: str) -> int:
        try:
            top = Path(folder).expanduser() / "projects"
            return sum(
                1 for e in os.scandir(top) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")
            )
        except OSError:
            return 0

    @staticmethod
    def mirror(source: str, target: str, keep: Callable[[str], bool]) -> int:
        """The source's files `keep` takes, copied into target when their size or time moved; one gone from
        the source taken away from target. How many changed."""
        top, to = Path(source).expanduser(), Path(target).expanduser()
        if not top.is_dir():
            return 0
        seen: set[str] = set()
        changed = 0
        for dirpath, dirnames, filenames in os.walk(top):
            here = Path(dirpath)
            rel_dir = here.relative_to(top).as_posix()
            dirnames[:] = sorted(
                d for d in dirnames if not d.startswith(".") and (rel_dir != "." or d != "projects")
            )
            for name in filenames:
                rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                if not keep(rel):
                    continue
                seen.add(rel)
                src, dst = here / name, to / rel
                try:
                    a = src.stat()
                    b = dst.stat() if dst.is_file() else None
                    if b is None or (a.st_size, int(a.st_mtime)) != (b.st_size, int(b.st_mtime)):
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)
                        changed += 1
                except OSError:
                    continue
        if to.is_dir():
            for dirpath, _dirs, filenames in os.walk(to):
                for name in filenames:
                    rel = (Path(dirpath) / name).relative_to(to).as_posix()
                    if rel not in seen and keep(rel):
                        (Path(dirpath) / name).unlink(missing_ok=True)
                        changed += 1
        return changed

    @staticmethod
    def freeze(folders: list[str], words: str) -> None:
        for folder in folders:
            atomic_files.FROZEN[atomic_files.folder_key(folder)] = words

    @staticmethod
    def thaw(folders: list[str]) -> None:
        for folder in folders:
            atomic_files.FROZEN.pop(atomic_files.folder_key(folder), None)

    @staticmethod
    def make(folder: str) -> None:
        Path(folder).expanduser().mkdir(parents=True, exist_ok=True)

    def show(self, folder: str) -> None:
        self._show(folder)

    @staticmethod
    def under(folder: str, *parts: str) -> str:
        return str(Path(folder).expanduser().joinpath(*parts))

    @staticmethod
    def same(one: str, other: str) -> bool:
        return Path(one).expanduser().resolve() == Path(other).expanduser().resolve()
