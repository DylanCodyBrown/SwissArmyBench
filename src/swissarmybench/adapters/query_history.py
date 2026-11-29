"""The query history's files (services/query_history.py): the open project's `.sab/queries/`, one small file a
run (written whole, never over another's: each name has its own id), and the cheap looks at a source that say
whether it changed since a query ran (a file's or a folder's time, a Delta table's log) and whether a script's
text is the one that ran (its fingerprint). Nothing here reads a row."""

from __future__ import annotations

import os
import re
from pathlib import Path

from swissarmybench.adapters.atomic_files import remove_file, write_atomic
from swissarmybench.domain.query_history import fingerprint

_DELTA_LOG = re.compile(r"^(\d{20})\.json$")
_MOST_FILES = 2000  # a folder's newest time looks at this many files at most
_SKIPPED = {".git", ".venv", "__pycache__", "node_modules", ".sab", "_delta_log"}


class QueryFiles:
    def names(self, folder: str) -> list[str]:
        """The folder's entries' file names, oldest first (none: the folder is not there yet)."""
        try:
            return sorted(n for n in os.listdir(folder) if n.endswith(".json"))
        except OSError:
            return []

    def read(self, path: str) -> str | None:
        try:
            return Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def write(self, path: str, text: str) -> None:
        target = Path(path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(target, text, newline="\n")
        except OSError:
            pass  # a project folder that went away (or a frozen team folder): nothing more

    def remove(self, path: str) -> None:
        try:
            remove_file(path)
        except OSError:
            pass

    def digest(self, path: str) -> str | None:
        """The script's fingerprint now (None: it is gone or not text)."""
        try:
            return fingerprint(Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            return None

    def changed_at(self, path: str) -> tuple[float, str] | None:
        """When a file, a folder or a Delta table last changed, and how it says so ("changed", or its log's
        version): a folder's newest file, a Delta table's newest log entry. None: it is not there."""
        target = Path(path)
        try:
            log = target / "_delta_log"
            if log.is_dir():
                versions = sorted(p for p in os.listdir(log) if _DELTA_LOG.match(p))
                if versions:
                    newest = versions[-1]
                    return (log / newest).stat().st_mtime, f"wrote version {int(newest[:20])} of its log"
            if target.is_dir():
                return self._newest(target), "changed"
            return target.stat().st_mtime, "changed"
        except OSError:
            return None

    def _newest(self, folder: Path) -> float:
        newest, seen = folder.stat().st_mtime, 0
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in _SKIPPED]
            for name in files:
                seen += 1
                if seen > _MOST_FILES:
                    return newest
                try:
                    newest = max(newest, os.stat(os.path.join(root, name)).st_mtime)
                except OSError:
                    continue
        return newest
