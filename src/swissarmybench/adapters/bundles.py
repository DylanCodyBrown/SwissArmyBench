"""A Databricks bundle's files: a databricks.yml (or a file its include: names) read as YAML with its text
(PyYAML, as Structures reads it). The Databricks CLI itself is server/databricks_cli.py's (it starts a
process).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from swissarmybench.adapters.structure_files import Codecs


class BundleFiles:
    """A bundle's files: a databricks.yml (or an included file) read as YAML, with its text."""

    def read(self, path: str) -> tuple[str, Any, str | None]:
        """(its text, its parsed YAML or None, the parse's one sentence or None)."""
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        try:
            return text, Codecs().parse(text, "yaml"), None
        except Exception as error:
            return text, None, str(error)
