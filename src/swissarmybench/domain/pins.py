"""Pinned documents (the owner, 2026-12-02: "I want a way to pin markdown files in the project. This pins
them to the project home page where they can be fully rendered ... This is how we can pin a project plan or a
data model context file or a to do list to a project and keep up with work"; then "it could be a card that
pops out"; asked, "Anyone, shared").

The pins are the open project's: `.sab/project.json`'s `pins`, an ordered list of Markdown files by their path
relative to the project (sorted keys, no timestamp, as project.json is), so every collaborator sees the same
cards on Home and a release carries them. Anyone pins, unpins and moves one; the agent too. A pinned file that
is gone keeps its card, which says so; a renamed file takes its pin with it.

Each card: its title (the first heading, else its name), a few lines of plain text (no Markdown marks), a
to-do
list's tasks done of all, its open annotations, and when it changed and by whom where that is known.
Pure rules: no I/O, no clock.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from swissarmybench.domain import markdown_blocks as blocks
from swissarmybench.domain import sab_files

KEY = "pins"
MOST = 24
EXCERPT_LINES = 3
EXCERPT_CHARS = 280
HOW = (
    "Nothing pinned yet: pin a Markdown file from its right click in the Scripts page's Files pane, "
    "or from its tab's … menu."
)
_TICKED = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s", re.MULTILINE)
_MARKS = re.compile(
    r"!\[([^\]]*)\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)|[*_`~#>|]|^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?", re.M
)


class PinError(ValueError):
    """A pin that cannot be: said in one sentence."""


def entry(path: Any) -> str:
    """A pin's path: a Markdown file inside the project, relative to it with / between parts."""
    if not isinstance(path, str) or not path.strip():
        raise PinError("path is a Markdown file of the project (.md).")
    try:
        relative = sab_files.check_entry(path.strip().replace("\\", "/"))
    except sab_files.SabError as error:
        raise PinError(str(error)) from None
    if not relative.lower().endswith(".md"):
        raise PinError(f"Only a Markdown file (.md) is pinned: {relative} is not one.")
    return relative


def read(raw: Any) -> list[str]:
    """project.json's pins as kept: each a Markdown file's path, once, in order (anything else dropped)."""
    out: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        try:
            path = entry(item)
        except PinError:
            continue
        if path.casefold() not in (p.casefold() for p in out):
            out.append(path)
    return out[:MOST]


def _at(pins: list[str], path: str) -> int:
    folded = path.casefold()
    return next((i for i, p in enumerate(pins) if p.casefold() == folded), -1)


def pin(pins: Iterable[str], path: Any) -> list[str]:
    kept = list(pins)
    relative = entry(path)
    if _at(kept, relative) >= 0:
        return kept
    if len(kept) >= MOST:
        raise PinError(f"A project pins {MOST} documents at most: unpin one first.")
    return [*kept, relative]


def unpin(pins: Iterable[str], path: Any) -> list[str]:
    kept = list(pins)
    at = _at(kept, entry(path))
    if at < 0:
        raise PinError("That document is not pinned.")
    return kept[:at] + kept[at + 1 :]


def move(pins: Iterable[str], path: Any, to: Any) -> list[str]:
    """One pin moved: to "left" or "right" (one place), or to a place in the list (from 0)."""
    kept = list(pins)
    at = _at(kept, entry(path))
    if at < 0:
        raise PinError("That document is not pinned.")
    if to == "left":
        place = at - 1
    elif to == "right":
        place = at + 1
    elif isinstance(to, int) and not isinstance(to, bool):
        place = to
    else:
        raise PinError('to is "left", "right" or a place in the list (from 0).')
    place = max(0, min(place, len(kept) - 1))
    item = kept.pop(at)
    kept.insert(place, item)
    return kept


def renamed(pins: Iterable[str], before: str, after: str | None) -> list[str]:
    """A file (or a folder) renamed or moved inside the project takes its pins with it; a file gone keeps its
    pin (its card says so). Paths are relative to the project."""
    if not after:
        return list(pins)
    old = before.replace("\\", "/").strip("/").casefold()
    out = []
    for p in pins:
        folded = p.casefold()
        if folded == old:
            out.append(after.replace("\\", "/").strip("/"))
        elif folded.startswith(old + "/"):
            out.append(after.replace("\\", "/").strip("/") + p[len(old) :])
        else:
            out.append(p)
    return read(out)


# ===== a card's facts =====


def title(text: str, path: str) -> str:
    return blocks.title(text) or path.rsplit("/", 1)[-1]


def tasks(text: str) -> tuple[int, int]:
    """A to-do list's tasks: (done, all)."""
    found = _TICKED.findall(text)
    return sum(1 for mark in found if mark in "xX"), len(found)


def excerpt(text: str) -> str:
    """A few lines of the document's own words, plain: no heading (the title is the card's), no code, no
    Markdown marks."""
    lines: list[str] = []
    for block in blocks.blocks(text):
        if block.kind in ("heading", "front_matter", "code", "diagram", "rule", "table"):
            continue
        for raw in block.text.split("\n"):
            plain = _MARKS.sub(lambda m: m.group(1) or m.group(2) or "", raw)
            plain = " ".join(plain.split())
            if plain:
                lines.append(plain)
        if len(lines) >= EXCERPT_LINES:
            break
    said = "\n".join(lines[:EXCERPT_LINES])
    return said if len(said) <= EXCERPT_CHARS else said[: EXCERPT_CHARS - 1].rstrip() + "…"


def card(
    path: str, text: str | None, open_notes: int, changed: float | None, by: str | None
) -> dict[str, Any]:
    """One pinned document's card; text None: its file is gone."""
    name = path.rsplit("/", 1)[-1]
    if text is None:
        gone = f"{path} is not in the project any more."
        return {"path": path, "title": name, "gone": True, "excerpt": "", "annotations": open_notes,
                "tasks": None, "changed": None, "by": None, "words": gone}  # fmt: skip
    done, total = tasks(text)
    return {
        "path": path,
        "title": title(text, path),
        "gone": False,
        "excerpt": excerpt(text),
        "annotations": open_notes,
        "tasks": {"done": done, "all": total, "words": f"{done} of {total} done"} if total else None,
        "changed": changed,
        "by": by,
        "words": "",
    }
