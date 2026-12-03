"""A file opened as a table and imported (the owner, 2026-12-03: "ask the user if they want to import the data
or save as a live connection to the file"): its bytes copied into the open project's data/ folder, written
whole through the atomic writer (so the project guard sees an app write), never over a file that is there (a
free name beside it instead). A paste imported is written there as CSV."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from swissarmybench.adapters.atomic_files import replacing, write_atomic


def _free(target: Path) -> Path:
    """`target`, or the same name with _2, _3... when a file is there already."""
    if not target.exists():
        return target
    number = 2
    while True:
        candidate = target.with_name(f"{target.stem}_{number}{target.suffix}")
        if not candidate.exists():
            return candidate
        number += 1


class DataImports:
    """Copies into the project's data/ folder; each answer is the path written."""

    def copy(self, source: str, target: str) -> str:
        """The file at `source` copied to `target` (a free name), its folder made."""
        place = _free(Path(target))
        with replacing(place) as temporary:
            shutil.copyfile(source, temporary)
        return str(place)

    def write_bytes(self, data: bytes, target: str) -> str:
        """A dropped file's bytes written at `target` (a free name)."""
        place = _free(Path(target))
        place.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(place, data)
        return str(place)

    def write_csv(self, table: Any, target: str) -> str:
        """An Arrow table (a paste) written as CSV at `target` (a free name)."""
        import pyarrow.csv as arrow_csv  # imported here: the server's own

        place = _free(Path(target))
        with replacing(place) as temporary:
            arrow_csv.write_csv(table, str(temporary))
        return str(place)
