"""Pinned documents' files (services/pins.py): a pinned Markdown file's text and when it last changed, and the
pins as `.sab/project.json` holds them on disk now (a teammate's pin on a team folder is seen at
once)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MOST_BYTES = 2_000_000  # a card reads this much of its document at most


class PinFiles:
    def read(self, path: str) -> str | None:
        try:
            with Path(path).open("rb") as file:
                return file.read(MOST_BYTES).decode("utf-8", errors="replace")
        except OSError:
            return None

    def modified(self, path: str) -> float | None:
        try:
            return Path(path).stat().st_mtime
        except OSError:
            return None

    def manifest_pins(self, project: str) -> Any:
        """project.json's `pins` as written on disk (None: none, or no file)."""
        try:
            raw = json.loads(Path(project, ".sab", "project.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return None
        return raw.get("pins") if isinstance(raw, dict) else None
