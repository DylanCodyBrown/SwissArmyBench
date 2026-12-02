"""Annotations, saved and shared (the owner, 2026-12-02: "Collaborators can annotate markdown file by
highlighting and right clicking and when I hover over the annotation you can see the comments left"; asked,
"One kind, saved").

An annotation is a note on a part of a document of the open project: the words someone wrote, who wrote them
and when, and an anchor on the text they selected. It is never text of the document. Everything is ordinary
text files under the project folder's `.sab/annotations/`, laid out like `.sab/collaboration/` so two
computers never write one file and a Git merge never conflicts:

  <UTC time>-<author>-<id>.toml            one note: its document, its anchor, its words, its author; written
                                           once and never again
  _events/<UTC time>-<author>-<id>.toml    one event on a note: edit (its new words), resolve, reopen, delete,
                                           sent (to the agent) or move (its document renamed: the new path);
                                           one small file each

Only what people write and the text they selected; never a row, a value or a secret.

The anchor follows edits: the selected text itself, a little text before and after it (CONTEXT characters),
and its lines. When the document is read the note is placed again by finding that text: every place it
occurs is scored by how much of the text before and after it still matches, and the line range only breaks
ties. A note whose text is gone is kept and said ("its text is gone"): still readable, resolvable and
deletable, never dropped. A selection in the rendered Markdown anchors on the source it came from
(from_rendered: the Markdown's marks are looked past; failing that, the whole block).

It reads top to bottom: 1. names and the files, 2. anchors and placing, 3. a note folded, 4. who may do what.
Pure rules: no I/O, no clock, no randomness (the service gives the time and the ids).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from swissarmybench.domain.collaboration import Person, check_id, compact, person_of, slug, toml_text

FOLDER = ".sab/annotations"
EVENTS = "_events"
CONTEXT = 40  # the characters kept before and after a note's text
MAX_WORDS = 4_000
MAX_QUOTE = 4_000
MAX_SOURCE = 4_000_000  # the document's text sent to anchor a selection on
MAX_AGENT_NAME = 60
ACTIONS = ("edit", "resolve", "reopen", "delete", "sent", "move")
GONE_WORDS = "its text is gone"
AGENT_MAY_NOT = "Only a person resolves an annotation: the agent adds annotations and reads them."
NOT_YOURS = "Only its author edits or deletes an annotation."
AGENT_SENDS_NOT = "Only the user sends annotations to the agent."
_MARKUP = re.compile(r"[<>\[\]{}`*_#|\\]")


class AnnotationError(ValueError):
    """A request that cannot be: said in one sentence."""


# ===== 1. Names and the files =====


def agent_name(raw: Any, strict: bool = True) -> str | None:
    """The agent's own name for its notes (its model's name, as it gave it): one line of plain text, at most
    MAX_AGENT_NAME characters, no markup. None when none was given. A name that is not one: refused
    (strict), else left out (a client's own name read from MCP's initialize)."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    said = " ".join(raw.split()) if isinstance(raw, str) else ""
    fine = bool(said) and "\n" not in str(raw).strip() and len(said) <= MAX_AGENT_NAME
    if fine and not _MARKUP.search(said):
        return said
    if strict:
        raise AnnotationError(
            f"as is the agent's own model name: one line of plain text, at most {MAX_AGENT_NAME} characters, "
            "no markup (such as Claude Opus 5.5)."
        )
    return None


def agent_person(name: str | None) -> Person:
    """The agent as a note's author: its model's name, else "The agent"; marked as the agent's."""
    shown = name or "The agent"
    return Person(shown, f"agent-{slug(shown)}"[:63], agent=True)


@dataclass(frozen=True)
class Anchor:
    """The selected text, a little before and after it, and the lines it was on (1-based)."""

    text: str
    before: str = ""
    after: str = ""
    line: int = 1
    end: int = 1

    def to_json(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "before": self.before,
            "after": self.after,
            "line": self.line,
            "end": self.end,
        }


def _whole(value: Any, least: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise AnnotationError("An annotation's lines are whole numbers from 1.")
    return value


def anchor_of(raw: Any) -> Anchor:
    if not isinstance(raw, Mapping) or not isinstance(raw.get("text"), str):
        raise AnnotationError("An annotation's anchor has its text.")
    line = _whole(raw.get("line", 1))
    return Anchor(
        str(raw["text"])[:MAX_QUOTE],
        str(raw.get("before") or "")[-CONTEXT:],
        str(raw.get("after") or "")[:CONTEXT],
        line,
        max(line, _whole(raw.get("end", line))),
    )


@dataclass
class Note:
    id: str
    path: str  # relative to the project, / between parts
    anchor: Anchor
    words: str
    author: Person
    time: str
    cell: int | None = None  # a notebook's cell, by its number (which never changes)

    @property
    def file(self) -> str:
        return f"{compact(self.time)}-{slug(self.author.login)}-{self.id}.toml"


def note_text(n: Note) -> str:
    """A note's file (the same bytes for the same note)."""
    top: dict[str, Any] = {"id": n.id, "path": n.path, "time": n.time, "words": n.words}
    if n.cell is not None:
        top["cell"] = n.cell
    return toml_text(top, {"author": n.author.to_json(), "anchor": n.anchor.to_json()})


def _toml(text: str, what: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise AnnotationError(f"This {what} file is not one the app wrote.") from None


def parse_note(text: str) -> Note:
    raw = _toml(text, "annotation")
    path = raw.get("path")
    if not isinstance(path, str) or not path.strip():
        raise AnnotationError("This annotation file names no document.")
    cell = raw.get("cell")
    return Note(
        id=check_id(raw.get("id"), "annotation"),
        path=path,
        anchor=anchor_of(raw.get("anchor")),
        words=str(raw.get("words") or ""),
        author=person_of(raw.get("author")),
        time=str(raw.get("time") or ""),
        cell=cell if isinstance(cell, int) and not isinstance(cell, bool) and cell > 0 else None,
    )


@dataclass(frozen=True)
class Event:
    id: str
    note: str
    action: str
    author: Person
    time: str
    words: str = ""  # an edit's new words; a move's new path

    @property
    def file(self) -> str:
        return f"{EVENTS}/{compact(self.time)}-{slug(self.author.login)}-{self.id}.toml"


def event_text(e: Event) -> str:
    top: dict[str, Any] = {"id": e.id, "note": e.note, "action": e.action, "time": e.time}
    if e.action == "edit":
        top["words"] = e.words
    elif e.action == "move":
        top["to"] = e.words
    return toml_text(top, {"author": e.author.to_json()})


def parse_event(text: str) -> Event:
    raw = _toml(text, "annotation event")
    action = raw.get("action")
    if action not in ACTIONS:
        raise AnnotationError("This annotation event is not one the app wrote.")
    return Event(
        id=check_id(raw.get("id"), "event"),
        note=check_id(raw.get("note"), "annotation"),
        action=str(action),
        author=person_of(raw.get("author")),
        time=str(raw.get("time") or ""),
        words=str(raw.get("words") or raw.get("to") or ""),
    )


def words_of(raw: Any) -> str:
    said = raw.strip() if isinstance(raw, str) else ""
    if not said:
        raise AnnotationError("An annotation says something: its words.")
    if len(said) > MAX_WORDS:
        raise AnnotationError(f"An annotation's words are at most {MAX_WORDS:,} characters.")
    return said


# ===== 2. Anchors and placing =====


@dataclass(frozen=True)
class Placed:
    """Where a note stands in a text now: 1-based lines and columns (Monaco's), and its offsets."""

    line: int
    column: int
    end: int
    end_column: int
    start: int
    stop: int

    def to_json(self) -> dict[str, Any]:
        return {"line": self.line, "column": self.column, "end": self.end, "end_column": self.end_column}


def _position(text: str, offset: int) -> tuple[int, int]:
    before = text[:offset]
    line = before.count("\n") + 1
    return line, offset - (before.rfind("\n") + 1) + 1


def placed_at(text: str, start: int, stop: int) -> Placed:
    line, column = _position(text, start)
    end, end_column = _position(text, stop)
    return Placed(line, column, end, end_column, start, stop)


def _offset(text: str, line: int, column: int) -> int:
    """A 1-based line and column as an offset into the text (clamped to it)."""
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    row = min(max(line, 1), len(starts)) - 1
    stop = starts[row + 1] - 1 if row + 1 < len(starts) else len(text)
    return min(starts[row] + max(column, 1) - 1, stop)


def anchor_at(text: str, start: int, stop: int) -> Anchor:
    """The anchor of a stretch of a text: the stretch, CONTEXT characters each side, its lines."""
    start, stop = max(0, min(start, len(text))), max(0, min(stop, len(text)))
    start, stop = min(start, stop), max(start, stop)
    placed = placed_at(text, start, stop)
    return Anchor(
        text[start:stop][:MAX_QUOTE],
        text[max(0, start - CONTEXT) : start],
        text[stop : stop + CONTEXT],
        placed.line,
        placed.end,
    )


def anchor_in(text: str, line: int, column: int, end: int, end_column: int) -> Anchor:
    """A selection of an editor (its 1-based lines and columns) as an anchor; nothing selected: its line."""
    start, stop = _offset(text, line, column), _offset(text, end, end_column)
    if start == stop:
        start, stop = _offset(text, line, 1), _offset(text, line, 10**9)
    return anchor_at(text, start, stop)


def _shared_tail(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def _shared_head(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[n] == b[n]:
        n += 1
    return n


def place(anchor: Anchor, text: str) -> Placed | None:
    """Where the note's text is in the document now; None when it is gone. Each place its text occurs is
    scored by how much of the text before and after it still matches; the line range breaks a tie."""
    if not anchor.text:
        lines = text.split("\n")
        if anchor.line > len(lines):
            return None
        start = _offset(text, anchor.line, 1)
        return placed_at(text, start, start + len(lines[anchor.line - 1]))
    best: tuple[int, int, int] | None = None  # (score, -distance, -start)
    found = text.find(anchor.text)
    while found >= 0:
        stop = found + len(anchor.text)
        score = _shared_tail(text[max(0, found - CONTEXT) : found], anchor.before) + _shared_head(
            text[stop : stop + CONTEXT], anchor.after
        )
        line = text.count("\n", 0, found) + 1
        ranked = (score, -abs(line - anchor.line), -found)
        if best is None or ranked > best:
            best = ranked
        found = text.find(anchor.text, found + 1)
    if best is None:
        return None
    start = -best[2]
    return placed_at(text, start, start + len(anchor.text))


# What the rendered Markdown does not show: a link's address, list and quote marks at a line's start, a
# heading's #, a task's box, emphasis and code marks, a table's pipes.
_HIDDEN = re.compile(
    r"\]\([^)\n]*\)"
    r"|^[ \t]*(?:[-*+][ \t]+(?:\[[ xX]\][ \t]+)?|\d+[.)][ \t]+(?:\[[ xX]\][ \t]+)?|>[ \t]?|#{1,6}[ \t]+)"
    r"|[*_`~|\[\]!]",
    re.MULTILINE,
)


def _plain(text: str) -> tuple[str, list[int]]:
    """The text as it reads rendered (the marks above dropped, each run of white space one space), and each
    kept character's offset in the text."""
    hidden = [False] * len(text)
    for m in _HIDDEN.finditer(text):
        for i in range(m.start(), m.end()):
            hidden[i] = True
    out: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        if hidden[i]:
            continue
        if ch.isspace():
            if out and out[-1] == " ":
                continue
            ch = " "
        out.append(ch)
        where.append(i)
    return "".join(out), where


def from_rendered(source: str, line: int, end: int, selected: str) -> Anchor:
    """A selection made in the rendered Markdown (the blocks on lines line..end of the source) as an anchor on
    the source text it came from: found past the Markdown's marks; failing that, the whole block."""
    if len(source) > MAX_SOURCE:
        raise AnnotationError("The document is too long to annotate here.")
    line = max(1, line)
    end = max(line, end)
    top, bottom = _offset(source, line, 1), _offset(source, end, 10**9)
    block = source[top:bottom]
    plain, where = _plain(block)
    wanted, _ = _plain(selected.strip())
    wanted = wanted.strip()
    at = plain.find(wanted) if wanted else -1
    if at >= 0:
        return anchor_at(source, top + where[at], top + where[at + len(wanted) - 1] + 1)
    lead = len(block) - len(block.lstrip())
    return anchor_at(source, top + lead, top + len(block.rstrip()))


# ===== 3. A note folded =====


@dataclass
class Annotation:
    note: Note
    words: str
    path: str = ""  # its document now (a move follows a rename); the note's own path until one
    status: str = "open"  # open or resolved
    deleted: bool = False
    edited: str = ""
    resolved_by: str = ""
    sent: str = ""
    events: list[Event] = field(default_factory=list)


def fold(notes: Iterable[Note], events: Iterable[Event]) -> dict[str, Annotation]:
    """Every note with its events applied in the order they were made."""
    folded = {n.id: Annotation(n, n.words, n.path) for n in notes}
    for e in sorted(events, key=lambda e: (e.time, e.id)):
        found = folded.get(e.note)
        if found is None or found.deleted:
            continue
        found.events.append(e)
        if e.action == "edit" and e.words:
            found.words, found.edited = e.words, e.time
        elif e.action == "resolve":
            found.status, found.resolved_by = "resolved", e.author.name
        elif e.action == "reopen":
            found.status, found.resolved_by = "open", ""
        elif e.action == "delete":
            found.deleted = True
        elif e.action == "sent":
            found.sent = e.time
        elif e.action == "move" and e.words:
            found.path = e.words
    return folded


def listed(found: Annotation, placed: Placed | None, me: Person) -> dict[str, Any]:
    """A note as the pages and the agent read it: its words, who and when, open or resolved, where it is now
    (or that its text is gone)."""
    n = found.note
    out: dict[str, Any] = {
        "id": n.id,
        "path": found.path or n.path,
        "cell": n.cell,
        "words": found.words,
        "quote": n.anchor.text,
        "author": n.author.to_json(),
        "time": n.time,
        "edited": found.edited,
        "status": found.status,
        "resolved_by": found.resolved_by,
        "sent": found.sent,
        "gone": placed is None,
        "mine": n.author.login == me.login and not n.author.agent,
        "agent": n.author.agent,
    }
    return out | (placed.to_json() if placed else {"line": n.anchor.line, "end": n.anchor.end})


def ordered(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The document's order: cells by number, lines within; a gone note where its lines were."""
    return sorted(items, key=lambda i: (i.get("cell") or 0, i["line"], i.get("column") or 0, i["time"]))


# ===== 4. Who may do what =====


def may_resolve(who: str) -> None:
    """Resolve and reopen are anyone's but the agent's."""
    if who == "agent":
        raise AnnotationError(AGENT_MAY_NOT)


def may_delete(found: Annotation, who: str, me: Person, agent: Person) -> None:
    """Delete is the author's: a person's note its person's; an agent's note the agent's (by its own command)
    or a person's."""
    author = found.note.author
    if author.agent:
        if who == "agent" and author.login != agent.login:
            raise AnnotationError("You delete only notes you wrote yourself, under your own name.")
        return
    if who == "agent":
        raise AnnotationError("Only its author deletes an annotation: that one is a person's.")
    if author.login != me.login:
        raise AnnotationError(NOT_YOURS)


def may_edit(found: Annotation, who: str, me: Person) -> None:
    if who == "agent":
        raise AnnotationError("The agent adds annotations and reads them: a note's words are its author's.")
    if found.note.author.agent or found.note.author.login != me.login:
        raise AnnotationError(NOT_YOURS)
