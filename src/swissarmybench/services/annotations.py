"""Annotations, saved and shared (the owner, 2026-12-02; domain/annotations.py has the format and the rules):
every note anyone makes on a document of the open project, kept in its `.sab/annotations/`, shown to every
collaborator, placed again on the document as it is each time it is read.

  listing   a document's notes (open ones; with resolved, every one), each placed on its text as the file is
            now, or said gone; off the loop
  counts    the open notes of every document (Home's pinned cards, the tabs)
  add       a note: on an anchor sent whole, on a selection of an editor's text (place), or on a selection of
            the rendered Markdown (rendered: its source found past the marks). The agent's is signed with its
            model's name (its `as`, else its MCP client's, else "The agent") and marked as the agent's
  edit      the author's new words (a person's own note)
  resolve   anyone's but the agent's; reopen the same
  delete    the author's: a person's own note, or an agent's note by that agent or by a person
  sent      the user's Send to agent marks the open notes sent (they stay open until resolved)
  moved     a document renamed or moved: its notes follow (a move event each)
  look      every few seconds, off the loop: a teammate's new files said as `annotations_changed` {paths}

Each write is one small file of its own; nothing in a document's file changes.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Protocol

from swissarmybench.domain import annotations as rules
from swissarmybench.domain import notebooks, project_paths, sab_files
from swissarmybench.domain.collaboration import Person
from swissarmybench.services.workspace import Conflict, NotFound, Refused, Workspace

Stamp = tuple[int, int]


class Files(Protocol):
    """adapters/collaboration.py CollaborationFiles: the same small text files."""

    def read(self, path: str) -> str | None: ...

    def write(self, path: str, data: str | bytes) -> bool: ...

    def stamps(self, folder: str) -> dict[str, Stamp]: ...


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Annotations:
    def __init__(
        self,
        ws: Workspace,
        files: Files,
        project: Callable[[], str | None],
        writable: Callable[[], str | None],
        me: Callable[[], Person],
        *,
        now: Callable[[], str] = _utc_now,
        new_id: Callable[[], str] = lambda: secrets.token_hex(4),
        every: float = 3.0,
    ) -> None:
        self.ws = ws
        self._files = files
        self._project = project  # the open project's folder
        self._writable = writable  # the same, None for a read-only copy
        self._me = me
        self._now = now
        self._new_id = new_id
        self._every = every
        self._kept: tuple[str | None, dict[str, Stamp], dict[str, rules.Annotation]] = (None, {}, {})
        self._looked: tuple[str | None, dict[str, Stamp]] = (None, {})

    # ===== the folder =====

    def _root(self, write: bool = False) -> str:
        folder = self._writable() if write else self._project()
        if not folder:
            if write and self._project():
                raise Refused("This project opened read-only: its annotations are not written.")
            raise Conflict("Open a project first: annotations are kept with the project.")
        return folder

    @staticmethod
    def _dir(project: str) -> str:
        return f"{project.rstrip(chr(92) + '/')}/{rules.FOLDER}"

    def _load(self, project: str) -> dict[str, rules.Annotation]:
        """Every note of the project, folded (parsed again only when its files changed)."""
        top = self._dir(project)
        stamps = self._files.stamps(top)
        kept_for, kept_stamps, kept = self._kept
        if kept_for == project and kept_stamps == stamps:
            return kept
        notes, events = [], []
        for name in sorted(stamps):
            if not name.endswith(".toml"):
                continue
            text = self._files.read(f"{top}/{name}") or ""
            try:
                if name.startswith(f"{rules.EVENTS}/") and name.count("/") == 1:
                    events.append(rules.parse_event(text))
                elif "/" not in name:
                    notes.append(rules.parse_note(text))
            except (rules.AnnotationError, ValueError):
                continue  # a file not the app's: left alone
        folded = rules.fold(notes, events)
        self._kept = (project, stamps, folded)
        return folded

    def relative(self, path: Any, project: str | None = None) -> str:
        """A document's path relative to the open project (a whole path in it, or one already relative)."""
        folder = project or self._root()
        if not isinstance(path, str) or not path.strip():
            raise ValueError("path is the document's: its file in the project.")
        inner = project_paths.relative_in(path, folder)
        if inner:
            return inner
        try:
            return sab_files.check_entry(path.strip().replace("\\", "/"))
        except sab_files.SabError:
            raise Refused(f"Annotations are kept with the open project: {path} is outside it.") from None

    def _whole(self, project: str, relative: str) -> str:
        return f"{project.rstrip(chr(92) + '/')}/{relative}"

    def _text(self, project: str, relative: str, cell: int | None) -> str | None:
        """The document's text as its file is now (a notebook's cell by its number); None: gone."""
        text = self._files.read(self._whole(project, relative))
        if text is None or cell is None:
            return text
        try:
            cells = notebooks.read_notebook(text)
        except (notebooks.NotebookError, ValueError):
            return None
        return next((c.source for c in cells if c.number == cell), None)

    # ===== reading =====

    def _listed(self, project: str, relative: str, resolved: bool) -> list[dict[str, Any]]:
        me = self._me()
        texts: dict[int | None, str | None] = {}
        out = []
        for found in self._load(project).values():
            if found.deleted or found.path.casefold() != relative.casefold():
                continue
            if found.status == "resolved" and not resolved:
                continue
            cell = found.note.cell
            if cell not in texts:
                texts[cell] = self._text(project, relative, cell)
            text = texts[cell]
            placed = rules.place(found.note.anchor, text) if text is not None else None
            out.append(rules.listed(found, placed, me))
        return rules.ordered(out)

    async def listing(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """{path, resolved?}: the document's notes as its file is now."""
        project = self._project()
        if not project:
            return {"path": query.get("path"), "notes": [], "open": 0, "kept": False}
        relative = self.relative(query.get("path"), project)
        resolved = str(query.get("resolved") or "").lower() in ("1", "true", "yes")
        notes = await asyncio.to_thread(self._listed, project, relative, resolved)
        opened = sum(1 for n in notes if n["status"] == "open")
        return {"path": relative, "notes": notes, "open": opened, "kept": True, "me": self._me().to_json()}

    def counts_now(self) -> dict[str, int]:
        project = self._project()
        if not project:
            return {}
        out: dict[str, int] = {}
        for found in self._load(project).values():
            if not found.deleted and found.status == "open":
                out[found.path] = out.get(found.path, 0) + 1
        return out

    async def counts(self) -> dict[str, Any]:
        return {"counts": await asyncio.to_thread(self.counts_now)}

    # ===== writing =====

    def _author(self, who: str, name: str | None) -> Person:
        return rules.agent_person(name) if who == "agent" else self._me()

    def _anchor(self, body: Mapping[str, Any]) -> tuple[rules.Anchor, str | None]:
        """The anchor sent, and the text it was taken from (to place it in the answer)."""
        if isinstance(body.get("anchor"), Mapping):
            return rules.anchor_of(body["anchor"]), None
        place, shown = body.get("place"), body.get("rendered")
        for given in (place, shown):
            if isinstance(given, Mapping) and isinstance(given.get("source"), str):
                if len(given["source"]) > rules.MAX_SOURCE:
                    raise rules.AnnotationError("The document is too long to annotate here.")
        if isinstance(place, Mapping) and isinstance(place.get("source"), str):
            nums = [place.get(k) for k in ("line", "column", "end", "end_column")]
            if not all(isinstance(n, int) and not isinstance(n, bool) for n in nums):
                raise rules.AnnotationError("place has the selection's line, column, end and end_column.")
            line, column, end, end_column = (int(n) for n in nums if isinstance(n, int))
            return rules.anchor_in(place["source"], line, column, end, end_column), place["source"]
        if isinstance(shown, Mapping) and isinstance(shown.get("source"), str):
            first, last = shown.get("line"), shown.get("end", shown.get("line"))
            if not isinstance(first, int) or not isinstance(last, int):
                raise rules.AnnotationError("rendered has the block's line and end.")
            selected = str(shown.get("selected") or "")
            return rules.from_rendered(shown["source"], first, last, selected), shown["source"]
        raise rules.AnnotationError("Send the selection: place (an editor's) or rendered (the Markdown's).")

    async def _lines(
        self, project: str, relative: str, cell: int | None, body: Mapping[str, Any]
    ) -> tuple[rules.Anchor, str]:
        """Whole lines of the document as its file is now (the agent's note names lines, not a selection)."""
        source = await asyncio.to_thread(self._text, project, relative, cell)
        if source is None:
            where = f"cell {cell} of {relative}" if cell else relative
            raise rules.AnnotationError(f"{where} is not there to annotate.")
        line = int(body["line"])
        given = body.get("end")
        end = given if isinstance(given, int) else line
        if line < 1 or line > source.count("\n") + 1:
            raise rules.AnnotationError(
                f"line is one of the document's lines, 1 to {source.count(chr(10)) + 1}."
            )
        return rules.anchor_in(source, line, 1, max(line, end), 10**9), source

    def _write(self, project: str, name: str, text: str) -> None:
        self._files.write(f"{self._dir(project)}/{name}", text)

    async def _said(self, project: str, paths: list[str]) -> None:
        stamps = await asyncio.to_thread(self._files.stamps, self._dir(project))
        self._looked = (project, stamps)
        await self.ws.live.broadcast({"type": "annotations_changed", "paths": sorted(set(paths))})

    async def add(self, body: Any, who: str = "user", agent: str | None = None) -> dict[str, Any]:
        """{path, cell?, words, anchor | place | rendered, as?}: a new note; the note as listed."""
        if not isinstance(body, dict):
            raise ValueError('Send {"path", "words", "place": {...} or "rendered": {...}}.')
        project = self._root(write=True)
        try:
            relative = self.relative(body.get("path"), project)
            words = rules.words_of(body.get("words"))
            name = rules.agent_name(body.get("as")) or rules.agent_name(agent, strict=False)
            cell = body.get("cell")
            if cell is not None and (not isinstance(cell, int) or isinstance(cell, bool) or cell < 1):
                raise rules.AnnotationError("cell is a notebook cell's number.")
            source: str | None
            if isinstance(body.get("line"), int) and not any(
                body.get(k) for k in ("anchor", "place", "rendered")
            ):
                anchor, source = await self._lines(project, relative, cell, body)
            else:
                anchor, source = self._anchor(body)
        except rules.AnnotationError as error:
            raise ValueError(str(error)) from None
        note = rules.Note(self._new_id(), relative, anchor, words, self._author(who, name), self._now(), cell)
        await asyncio.to_thread(self._write, project, note.file, rules.note_text(note))
        self.ws.audit.write(who, "annotation_add", relative, chars=len(words))
        await self._said(project, [relative])
        if source is None:
            source = await asyncio.to_thread(self._text, project, relative, cell)
        placed = rules.place(anchor, source) if source is not None else None
        return rules.listed(rules.Annotation(note, words, relative), placed, self._me())

    def _found(self, project: str, ident: Any) -> rules.Annotation:
        if not isinstance(ident, str):
            raise ValueError("id is an annotation's.")
        found = self._load(project).get(ident)
        if found is None or found.deleted:
            raise NotFound("No such annotation in this project.")
        return found

    async def _event(self, project: str, found: rules.Annotation, action: str, who: str, words: str = "",
                     agent: str | None = None) -> dict[str, Any]:  # fmt: skip
        event = rules.Event(
            self._new_id(), found.note.id, action, self._author(who, agent), self._now(), words
        )
        await asyncio.to_thread(self._write, project, event.file, rules.event_text(event))
        self.ws.audit.write(who, f"annotation_{action}", found.path)
        await self._said(project, [found.path])
        return {"id": found.note.id, "action": action, "path": found.path}

    async def edit(self, body: Any, who: str = "user") -> dict[str, Any]:
        project = self._root(write=True)
        found = self._found(project, (body or {}).get("id") if isinstance(body, dict) else None)
        try:
            rules.may_edit(found, who, self._me())
            words = rules.words_of(body.get("words"))
        except rules.AnnotationError as error:
            raise Refused(str(error)) from None
        return await self._event(project, found, "edit", who, words)

    async def resolve(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{id, reopen?}: resolved (or opened again); anyone's but the agent's."""
        try:
            rules.may_resolve(who)
        except rules.AnnotationError as error:
            raise Refused(str(error)) from None
        project = self._root(write=True)
        found = self._found(project, (body or {}).get("id") if isinstance(body, dict) else None)
        action = "reopen" if body.get("reopen") else "resolve"
        if (found.status == "resolved") == (action == "resolve"):
            return {"id": found.note.id, "action": action, "path": found.path, "already": True}
        return await self._event(project, found, action, who)

    async def delete(self, body: Any, who: str = "user", agent: str | None = None) -> dict[str, Any]:
        project = self._root(write=True)
        found = self._found(project, (body or {}).get("id") if isinstance(body, dict) else None)
        name = rules.agent_name(body.get("as"), strict=False) or rules.agent_name(agent, strict=False)
        try:
            rules.may_delete(found, who, self._me(), rules.agent_person(name))
        except rules.AnnotationError as error:
            raise Refused(str(error)) from None
        return await self._event(project, found, "delete", who, agent=name)

    async def sent(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{ids}: the notes the user's Send to agent just sent, marked so (they stay open)."""
        if who == "agent":
            raise Refused(rules.AGENT_SENDS_NOT)
        project = self._root(write=True)
        ids = body.get("ids") if isinstance(body, dict) else None
        if not isinstance(ids, list):
            raise ValueError('Send {"ids": [the notes sent]}.')
        folded = self._load(project)
        marked, paths = 0, []
        for ident in ids[: rules.MAX_WORDS]:
            found = folded.get(ident) if isinstance(ident, str) else None
            if found is None or found.deleted:
                continue
            event = rules.Event(self._new_id(), ident, "sent", self._me(), self._now())
            await asyncio.to_thread(self._write, project, event.file, rules.event_text(event))
            marked += 1
            paths.append(found.path)
        if paths:
            await self._said(project, paths)
        return {"marked": marked}

    def moved(self, message: Mapping[str, Any]) -> None:
        """A document renamed or moved (code_file_moved): its notes follow it, a move event each."""
        if message.get("type") != "code_file_moved" or not message.get("to"):
            return
        project = self._writable()
        if not project:
            return
        before = project_paths.relative_in(str(message.get("from") or ""), project)
        after = project_paths.relative_in(str(message.get("to") or ""), project)
        if not before or not after:
            return
        for found in self._load(project).values():
            path = found.path
            if found.deleted:
                continue
            if path.casefold() == before.casefold():
                to = after
            elif path.casefold().startswith(before.casefold() + "/"):
                to = after + path[len(before) :]
            else:
                continue
            event = rules.Event(self._new_id(), found.note.id, "move", self._me(), self._now(), to)
            self._write(project, event.file, rules.event_text(event))

    # ===== the look =====

    async def look(self) -> list[str]:
        """The project's folder looked at (off the loop): the documents whose notes changed since."""
        project = self._project()
        if not project:
            self._looked = (None, {})
            return []
        stamps = await asyncio.to_thread(self._files.stamps, self._dir(project))
        was_for, was = self._looked
        self._looked = (project, stamps)
        if was_for != project or stamps == was:
            return []
        changed = set(stamps) ^ set(was) | {p for p in stamps.keys() & was.keys() if stamps[p] != was[p]}
        if not changed:
            return []
        folded = await asyncio.to_thread(self._load, project)
        names = {f"{a.note.file}" for a in folded.values()}
        paths = sorted({a.path for a in folded.values()} if changed - names else {
            a.path for a in folded.values() if a.note.file in changed
        })  # fmt: skip
        await self.ws.live.broadcast({"type": "annotations_changed", "paths": paths})
        return paths

    async def run_forever(self) -> None:
        while True:
            try:
                await self.look()
            except Exception:  # noqa: S110 (a folder that went away: the next look again)
                pass
            await asyncio.sleep(self._every)
