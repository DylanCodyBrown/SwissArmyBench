"""Who is in a project, as files (services/presence.py; domain/presence.py the rules): the project's
.sab/presence/ listed and its small files read (one listing and a few reads a look, cheap on a share), this
app's own file written atomically (a temporary file beside it, then one replace) and removed, a stale one
cleaned up, and .sab/.gitignore given `/presence/` before the first write (it ignores itself)."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.domain import presence as rules
from swissarmybench.domain import project_guard as guard_rules

MOST_FILES = 200


class PresenceFiles:
    @staticmethod
    def _folder(project: str) -> Path:
        return Path(project) / rules.FOLDER

    def write(self, project: str, name: str, text: str) -> None:
        ignore = Path(project) / guard_rules.GITIGNORE
        with contextlib.suppress(OSError, UnicodeDecodeError):
            added = guard_rules.gitignore_with(
                ignore.read_text(encoding="utf-8") if ignore.is_file() else None
            )
            if added is not None:
                write_atomic(ignore, added, newline="\n")
        write_atomic(self._folder(project) / name, text, newline="\n")

    def remove(self, project: str, name: str) -> None:
        with contextlib.suppress(OSError):
            (self._folder(project) / name).unlink(missing_ok=True)

    def read_all(self, project: str) -> dict[str, str | None]:
        """Each presence file's text (None: not readable now)."""
        out: dict[str, str | None] = {}
        try:
            entries = [e for e in os.scandir(self._folder(project)) if e.name.endswith(".json")]
        except OSError:
            return out
        for entry in entries[:MOST_FILES]:
            try:
                out[entry.name] = Path(entry.path).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                out[entry.name] = None
        return out
