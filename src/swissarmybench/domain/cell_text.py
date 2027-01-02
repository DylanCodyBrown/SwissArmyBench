"""What a cell's text needs whatever its kind (split from the HTML cells' rules when they went, 2027-01-01):
a string a script or a blade file holds on lines of its own, where Markdown holds code, and a pane's height.
Pure rules, no I/O, standard library only.

  script_body    a text as one Python string on lines of its own (a raw string whenever Python can hold it
                 that way): a snippet's `snippet = r\"\"\"...\"\"\"`
  script_string  that string read back, and the last line it takes
  markdown_code  where Markdown holds code: fenced blocks, then code spans
  check_height   a saved pane's height as the pane takes it
"""

from __future__ import annotations

import ast
import math
import re
from typing import Any

HEIGHT_MIN: int = 60
HEIGHT_MAX: int = 2_000

_OWN_LINE = re.compile(r"^[ \t]*#")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_TICKS = re.compile(r"`+")


def check_height(height: Any) -> int | None:
    """A saved height as the pane takes it (None: its own height)."""
    if isinstance(height, bool) or not isinstance(height, int | float) or not math.isfinite(height):
        return None
    return max(HEIGHT_MIN, min(HEIGHT_MAX, round(height)))


def script_body(text: str) -> str:
    """A text's lines in a Python file: the text as one string on lines of its own, written as it is (a raw
    string) whenever Python can hold it that way."""
    inner = text[:-1] if text.endswith("\n") else text
    for quotes in ('"""', "'''"):
        if quotes not in inner and "\r" not in inner:
            return f"r{quotes}\n{inner}\n{quotes}\n"
    escaped = inner.replace("\\", "\\\\").replace('"""', '\\"\\"\\"').replace("\r", "\\r")
    return f'"""\n{escaped}\n"""\n'


def script_string(body: str) -> tuple[str | None, str | None, int]:
    """The text a Python file's lines hold as one string, as (text, None, the last line it takes), or
    (None, what is wrong, 0). The first statement is the text: a string by itself, or a string given a name
    (`snippet = \"\"\"...\"\"\"`)."""
    try:
        tree = ast.parse(body)
    except (SyntaxError, ValueError, RecursionError):
        return None, "This text is not a whole Python string yet (check its quotes).", 0
    for node in tree.body:
        value = node.value if isinstance(node, ast.Expr | ast.Assign | ast.AnnAssign) else None
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            held = value.value
            held = held[1:] if held.startswith("\n") else held
            return (held[:-1] if held.endswith("\n") else held), None, node.end_lineno or node.lineno
        break
    if not any(line.strip() and not _OWN_LINE.match(line) for line in body.split("\n")):
        return "", None, 0
    return None, 'The text is held as one string: r""" ... """ (not an f-string).', 0


def _fences(text: str) -> list[tuple[int, int]]:
    """Markdown's fenced blocks, as (start, end)."""
    found: list[tuple[int, int]] = []
    at, fence, opened = 0, "", 0
    for line in text.split("\n"):
        mark = _FENCE.match(line)
        if fence:
            if mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence):
                found.append((opened, at + len(line)))
                fence = ""
        elif mark:
            fence, opened = mark.group(1), at
        at += len(line) + 1
    if fence:
        found.append((opened, len(text)))
    return found


def markdown_code(text: str) -> list[tuple[int, int]]:
    """Where Markdown holds code, as (start, end): fenced blocks, then the code spans outside them (a run of
    backticks up to the next run of the same length)."""
    spans: list[tuple[int, int]] = _fences(text)
    blocks = list(spans)
    index = 0
    while True:
        found = _TICKS.search(text, index)
        if found is None:
            break
        index = found.end()
        if any(a <= found.start() < b for a, b in blocks):
            continue
        close = re.compile(rf"(?<!`){found.group(0)}(?!`)").search(text, found.end())
        if close is None:
            continue
        spans.append((found.start(), close.end()))
        index = close.end()
    return spans
