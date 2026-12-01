"""The Project Explorer on disk (domain/project_explorer.py has the rules; services/project_explorer.py the
use cases): projects.json, the projects folder's projects, each project's facts, and the user's own clicks
on a folder (show it in the system's file manager, rename it, move it to the trash).

  settings  projects.json in the state folder (None: in memory, a test's server without state files)
  scan      the projects folder's subfolders that are projects (.sab/project.json, or the scaffold's
            data.ipynb)
  facts     a project's type, documents, tables, Git (.git/HEAD read as text: git itself never runs), its
            folder's created and last changed times
  show      the folder in the system's file manager: the user's click (server/file_manager.py starts it)
  trash     the folder to the system's trash, never deleted outright: the user's click and typed name only
            (server/file_manager.py)

Nothing is written here but projects.json (the user's sort, order and folder), a rename the user asked for,
and a move to the trash the user confirmed by typing the project's name.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.adapters.project_guard import GuardFiles
from swissarmybench.adapters.team import said
from swissarmybench.domain import project_scope
from swissarmybench.domain import projects as project_rules
from swissarmybench.domain.project_explorer import read_settings, write_settings
from swissarmybench.domain.sab_files import MANIFEST_PATH, is_project, packed

# A projects folder's last listing and each project's last facts, for a share that does not answer in time.
_LAST_SCAN: dict[str, list[str]] = {}
_LAST_FACTS: dict[str, dict[str, Any]] = {}
# A card's facts kept while the project's top, its .sab/project.json, .sab/guard/ and .git/HEAD are as they
# were,
# at most KEEP_SECONDS (2026-12-01: every visit to Projects walked every project's files again, 7.7 s on the
# owner's Windows): (when read, the signature, the facts).
KEEP_SECONDS = 30.0
_KEPT: dict[str, tuple[float, tuple[float, ...], dict[str, Any]]] = {}


def _signature(root: Path) -> tuple[float, ...]:
    marks = []
    for path in (root, root / MANIFEST_PATH, root / ".sab" / "guard", root / ".git" / "HEAD"):
        try:
            marks.append(path.stat().st_mtime)
        except OSError:
            marks.append(0.0)
    return tuple(marks)


MAX_SCANNED: int = 500  # projects in the projects folder
MAX_FILES: int = 2_000  # a project's files looked at for its card
_SKIPPED = frozenset({"__pycache__", "venv", "node_modules"})


class ExplorerSettings:
    """projects.json: the projects folder, the custom order, the sort, the hidden ones, the strip put away."""

    def __init__(self, file: Path | None) -> None:
        self._file = file
        self._memory: dict[str, Any] = {}

    def read(self) -> dict[str, Any]:
        if self._file is None:
            return read_settings(self._memory)
        try:
            return read_settings(json.loads(self._file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return read_settings({})

    def write(self, settings: dict[str, Any]) -> None:
        if self._file is None:
            self._memory = dict(settings)
            return
        write_atomic(self._file, write_settings(settings), if_changed=True)


def _top(folder: Path) -> list[str]:
    try:
        names = [e.name for e in os.scandir(folder) if e.is_file()]
    except OSError:
        return []
    if (folder / MANIFEST_PATH).is_file():
        names.append(MANIFEST_PATH)
    return names


def _files(root: Path) -> list[tuple[str, int, float]]:
    """The project's own documents (path in it, size, last change), at most MAX_FILES."""
    found: list[tuple[str, int, float]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and d not in ("__pycache__", "venv", "node_modules")
        )
        for name in sorted(filenames):
            relative = (here / name).relative_to(root).as_posix()
            if not packed(relative):
                continue
            try:
                facts = (here / name).stat()
            except OSError:
                continue
            found.append((relative, facts.st_size, facts.st_mtime))
            if len(found) >= MAX_FILES:
                return found
    return found


def _git_head(root: Path) -> tuple[bool, str | None]:
    """Is it a repository, and .git/HEAD's text (a worktree's .git file followed to its own HEAD)."""
    git = root / ".git"
    try:
        if git.is_dir():
            return True, (git / "HEAD").read_text(encoding="utf-8", errors="replace")[:400]
        if git.is_file():
            said = git.read_text(encoding="utf-8", errors="replace")[:2000].strip()
            if said.startswith("gitdir:"):
                place = Path(said[7:].strip())
                place = place if place.is_absolute() else (root / place)
                return True, (place / "HEAD").read_text(encoding="utf-8", errors="replace")[:400]
            return True, None
    except OSError:
        return git.exists(), None
    return False, None


class ExplorerFiles:
    """The projects on disk, and the user's clicks on a project's folder."""

    def __init__(self, opener: Callable[[str], None], trasher: Callable[[str], str]) -> None:
        # The system's file manager and trash: processes the server starts (server/file_manager.py).
        self._opener = opener
        self._trasher = trasher

    @staticmethod
    def full(path: str) -> str:
        given = Path(path).expanduser()
        if not given.is_absolute():
            raise FileNotFoundError(
                f"{path[:200]} is not a full path: give the whole path, from the drive or /."
            )
        return str(given.resolve())

    @staticmethod
    def is_folder(path: str) -> bool:
        if path in _LAST_FACTS and said(path) is None:
            return True  # a shared project on a share that does not answer: its card as last read
        try:
            return Path(path).is_dir()
        except OSError:
            return False

    @staticmethod
    def scan(folder: str) -> list[str]:
        """The projects folder's projects: its subfolders that are projects (a share that does not answer in
        time: the projects as last listed)."""
        root = Path(folder).expanduser()
        if said(str(root)) is None:
            return list(_LAST_SCAN.get(folder, []))
        try:
            children = sorted(e.path for e in os.scandir(root) if e.is_dir() and not e.name.startswith("."))
        except OSError:
            return []
        found = [str(Path(c).resolve()) for c in children if is_project(_top(Path(c)))][:MAX_SCANNED]
        _LAST_SCAN[folder] = found
        return found

    @staticmethod
    def facts(folder: str) -> dict[str, Any] | None:
        """A project's facts for its card (None: the folder is not there; a share that does not answer in
        time: as last read, `offline`). `outside`: the guard has files changed outside the app
        (.sab/guard/)."""
        if folder in _LAST_FACTS and said(folder) is None:
            return _LAST_FACTS[folder] | {"offline": True}
        signature, now = _signature(Path(folder)), time.monotonic()
        kept = _KEPT.get(folder)
        if kept is not None and kept[1] == signature and now - kept[0] < KEEP_SECONDS:
            return kept[2]
        found = ExplorerFiles._facts(folder)
        if found is not None:
            _LAST_FACTS[folder] = found
            _KEPT[folder] = (now, signature, found)
        return found

    @staticmethod
    def _facts(folder: str) -> dict[str, Any] | None:
        root = Path(folder)
        if not root.is_dir():
            return None
        files = _files(root)
        manifest: dict[str, Any] = {}
        state = root / MANIFEST_PATH
        try:
            raw = json.loads(state.read_text(encoding="utf-8")) if state.is_file() else {}
            manifest = raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            manifest = {}
        tables = manifest.get("tables")
        repository, head = _git_head(root)
        try:
            facts = root.stat()
            created = float(getattr(facts, "st_birthtime", 0) or facts.st_ctime)
        except OSError:
            created = None
        times = [m for _, _, m in files]
        try:
            times.append(state.stat().st_mtime)
        except OSError:
            pass
        return {
            "type": project_rules.check_type(manifest.get("type"))
            if isinstance(manifest.get("type"), str)
            else "bi",
            "documents": project_scope.documents(files),
            "tables": len(tables) if isinstance(tables, list) else 0,
            "repository": repository,
            "head": head,
            "changed": max(times) if times else created,
            "created": created,
            "copied_from": manifest.get("copied_from")
            if isinstance(manifest.get("copied_from"), str)
            else None,
            "outside": GuardFiles().outside(folder),
        }

    @staticmethod
    def rename(folder: str, name: str) -> str:
        """The project's folder renamed in place (its parent kept); refused when the name is taken."""
        root = Path(folder)
        if not root.is_dir():
            raise FileNotFoundError(f"{root} is not there.")
        target = root.with_name(name)
        if target.exists():
            raise FileExistsError(f"{target} is there already: pick another name.")
        root.rename(target)
        return str(target)

    def show(self, folder: str) -> None:
        if not Path(folder).is_dir():
            raise FileNotFoundError(f"{folder} is not there.")
        self._opener(folder)

    def trash(self, folder: str) -> str:
        """The folder moved to the system's trash (server/file_manager.py); where it went, in words."""
        root = Path(folder).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"{root} is not there.")
        return self._trasher(str(root))
