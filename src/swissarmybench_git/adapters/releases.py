"""Releases at the edge (services/releases.py): a released version's files written into a folder of their own (the
state folder's releases/<project>/<version>/<project>/ for a read-only copy, or a new project folder in the user's
projects folder), and the copy's .sab/project.json marked read-only (its `read_only` sentence, which the app's
project opening reads) or, for a new project, `copied_from` written. Never the working project's folder.
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from swissarmybench.adapters.atomic_files import write_atomic

MANIFEST = ".sab/project.json"


def _manifest(folder: Path) -> dict[str, Any]:
    path = folder / MANIFEST
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {"format": 1, "swissarmybench": "project", "tables": []}
    return data


def _write_manifest(folder: Path, data: Mapping[str, Any]) -> None:
    # As the app writes it (domain/sab_files.py write_manifest): sorted, one space indented, no timestamp.
    text = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True, default=str) + "\n"
    write_atomic(folder / MANIFEST, text)


class ReleaseFolders:
    """Where released versions are written, and how."""

    def __init__(self, state_dir: str) -> None:
        self.root = Path(state_dir) / "releases"

    def copy_place(self, project: str, version: str) -> str:
        return str(self.root / project / version / project)

    def project_place(self, projects_folder: str, name: str) -> str:
        return str(Path(projects_folder).expanduser() / name)

    def exists(self, folder: str) -> bool:
        return Path(folder).exists()

    def is_copy(self, folder: str) -> bool:
        """A folder inside the state folder's releases/ (never a working project)."""
        try:
            Path(folder).resolve().relative_to(self.root.resolve())
        except ValueError:
            return False
        return True

    def write(self, folder: str, files: Mapping[str, bytes], fresh: bool) -> None:
        """Every file of the version into `folder` (fresh: a copy's folder emptied first; else a new folder
        that must not be there)."""
        root = Path(folder)
        if fresh and root.exists():
            if not self.is_copy(folder):
                raise FileExistsError(f"{folder} is not a release's copy.")
            shutil.rmtree(root)
        if not fresh and root.exists() and any(root.iterdir()):
            raise FileExistsError(f"{folder} is there already: pick another name.")
        root.mkdir(parents=True, exist_ok=True)
        for rel, data in sorted(files.items()):
            write_atomic(root / rel, data)

    def mark(self, folder: str, fields: Mapping[str, Any], drop: tuple[str, ...] = ()) -> None:
        """The folder's .sab/project.json with these fields set (and `drop` taken out)."""
        root = Path(folder)
        data = {k: v for k, v in _manifest(root).items() if k not in drop} | dict(fields)
        _write_manifest(root, data)

    def backup(self, folder: str, paths: list[str], day: str) -> str:
        """A copy of each of these files (those there) in the project's .sab/backup/<day>/ (its own .gitignore
        ignoring all of it), before a rebase writes them: the backup's folder, relative."""
        root = Path(folder)
        rel = f".sab/backup/{day}"
        into = root / rel
        for path in paths:
            source = root / path
            if source.is_file():
                write_atomic(into / path, source.read_bytes())
        ignore = root / ".sab" / "backup" / ".gitignore"
        if not ignore.exists():
            write_atomic(ignore, "*\n")
        return rel

    def present(self, folder: str, fresh_seconds: float = 120.0) -> list[str]:
        """Who else has the project open: the fresh files in its .sab/presence/ (each named after its person or
        computer; the team folder's presence files), none when there is no such folder."""
        place = Path(folder) / ".sab" / "presence"
        if not place.is_dir():
            return []
        now = time.time()
        found = []
        for entry in sorted(place.iterdir()):
            try:
                if entry.is_file() and now - entry.stat().st_mtime <= fresh_seconds:
                    found.append(entry.stem)
            except OSError:
                continue
        return found
