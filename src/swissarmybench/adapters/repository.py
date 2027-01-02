"""A repository opened as a workspace, as files: the bounded walk that finds its bundles, .sql files and data
model JSON (domain/repository.py says what is kept and skipped), .git/HEAD read as text (git is never run), a
file's text, and a file written atomically only when its bytes change (a .sql file's accepted connection line,
a relationship set saved into the repository on the user's word).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.domain import repository as rules


class RepositoryFiles:
    def names(self, folder: str) -> list[str]:
        try:
            return sorted(e.name for e in os.scandir(folder))
        except OSError:
            return []

    def head(self, folder: str) -> str | None:
        """.git/HEAD as text (a worktree's .git file points elsewhere: read as it says, at most one hop)."""
        git = Path(folder) / ".git"
        try:
            if git.is_file():
                pointed = git.read_text(encoding="utf-8", errors="replace").strip()
                if pointed.startswith("gitdir:"):
                    git = (Path(folder) / pointed.split(":", 1)[1].strip()).resolve()
            return (git / "HEAD").read_text(encoding="utf-8", errors="replace")[:500]
        except OSError:
            return None

    def walk(self, folder: str) -> tuple[list[tuple[str, str]], bool]:
        """Every file the look keeps, (its path relative to the folder, its kind), and whether a cap cut it
        (depth, entries, files kept, seconds). No link is followed."""
        root = Path(folder)
        try:
            ignore = rules.ignore_patterns(
                (root / ".gitignore").read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            ignore = []
        found: list[tuple[str, str]] = []
        looked = 0
        cut = False
        started = time.monotonic()
        stack: list[tuple[Path, str, int]] = [(root, "", 0)]
        while stack:
            where, relative, depth = stack.pop()
            try:
                entries = sorted(os.scandir(where), key=lambda e: e.name)
            except OSError:
                continue
            for entry in entries:
                looked += 1
                if looked > rules.MAX_FILES or time.monotonic() - started > rules.MAX_SECONDS:
                    return found, True
                path = f"{relative}/{entry.name}" if relative else entry.name
                if entry.is_dir(follow_symlinks=False):
                    if rules.skip_folder(path, entry.name, ignore):
                        continue
                    if depth + 1 > rules.MAX_DEPTH:
                        cut = True
                        continue
                    stack.append((Path(entry.path), path, depth + 1))
                elif entry.is_file(follow_symlinks=False):
                    kind = rules.wanted(path)
                    if kind is None or (kind != "project" and rules.ignored(path, ignore)):
                        continue
                    found.append((path, kind))
                    if len(found) >= rules.MAX_FOUND:
                        return found, True
        return sorted(found), cut

    def read(self, folder: str, relative: str) -> str:
        return (Path(folder) / relative).read_text(encoding="utf-8-sig", errors="replace")

    def write(self, folder: str, relative: str, text: str) -> bool:
        return bool(write_atomic(str(Path(folder) / relative), text, if_changed=True, newline=""))
