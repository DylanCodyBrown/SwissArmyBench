"""The project's history (domain/history.py has the records and the rules; the owner, 2026-12-02:
"Everything that is touched from release to release is tracked like one giant session"). Every record is a
small file in the open project's `.sab/history/`; this service writes them as things happen and reads them
back off the loop.

  wrote      the guard's watcher saw an app write of a guarded file (adapters/project_guard.py): a change of
             the session of whoever's request it was (the agent's by X-Actor, else the person's); an edit of
             the same file within a minute merges into it, its difference the whole of that minute's change
  logged     the change log's event (services/changes.py hands every one here: the history is its one writer;
             the change log is the history's view): a table's steps, a connection, a pin, a setting...; a
             notebook's or a script's parts said on the file change its save just made
  outside    the guard's look found a file changed outside Swiss Army Bench: a change of that session
  moved      a document renamed (code_file_moved)
  ran        a query that made a table (services/query_history.py): a linked line
  opened     a project opened: the person's session starts (an older project's change log becomes "Before
             the history" once); look: every few seconds, off the loop, a session 2 hours idle ends, a closed
             project's sessions end, and new files (a teammate's) are said as `history_changed`
  listing, session, change, search, release_of_version   what the History page and the agent read
  comment    add (anyone's; the agent's signed with its model's name), edit and delete (the author's), resolve
             (a person's)
  name       a person names their session; purpose: the agent's one line for its own
  restore    a file put back as it was before a change: the guard's version, asked first (the agent's on
             Allow),
             itself a change
  released   a release recorded (the Releases service's: local, and GitHub's too when connected)
  tables     [History].changes, sessions, comments, releases: read-only, rebuilt when the files change
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import secrets
import threading
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Protocol

from swissarmybench.domain import history as rules
from swissarmybench.domain import history_lines as lines_rules
from swissarmybench.domain import history_search as search_rules
from swissarmybench.domain import history_summary as summary_rules
from swissarmybench.domain import project_paths
from swissarmybench.domain import session_log as session_rules
from swissarmybench.domain.collaboration import Person
from swissarmybench.domain.history import Change, FileWrite, Session
from swissarmybench.services import background
from swissarmybench.services.connection_slots import CURRENT
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, NotFound, Refused, Workspace

Stamp = tuple[int, int]
_RESTORING: ContextVar[str] = ContextVar("sab_history_restoring", default="")
LOG_FILE = ".sab/changes.jsonl"  # an older project's change log, read once into "Before the history"


class Files(Protocol):
    """adapters/collaboration.py CollaborationFiles: small text files, written atomically when they change."""

    def read(self, path: str) -> str | None: ...

    def write(self, path: str, data: str | bytes) -> bool: ...

    def stamps(self, folder: str) -> dict[str, Stamp]: ...

    def exists(self, path: str) -> bool: ...


class Meaning(Protocol):
    """adapters/history.py Meaning: the small model, here or not, fetched once, each record's cosine."""

    def ready(self) -> bool: ...

    def can_fetch(self) -> bool: ...

    def fetch(self) -> int: ...

    def scores(self, key: str, records: Mapping[str, str], query: str) -> dict[str, float]: ...


class Lines(Protocol):
    """adapters/history.py LineCache: each project's line maps, derived data in the state folder."""

    def read(self, key: str) -> dict[str, Any]: ...

    def write(self, key: str, maps: Mapping[str, Any]) -> None: ...


class Guard(Protocol):
    """adapters/project_guard.py GuardFiles: a file's kept versions, its bytes now, and the restore."""

    def version_bytes(self, folder: str, rel: str, sha: str) -> bytes | None: ...

    def bytes_of(self, folder: str, rel: str) -> bytes | None: ...

    def restore(self, folder: str, rel: str, data: bytes) -> Any: ...


def _key(project: str) -> str:
    """The project's key for its vectors' cache in the state folder."""
    return hashlib.sha1(project_paths.key(project).encode(), usedforsecurity=False).hexdigest()[:16]


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass
class Records:
    sessions: dict[str, Session] = field(default_factory=dict)
    changes: dict[str, Change] = field(default_factory=dict)
    releases: list[rules.Release] = field(default_factory=list)
    comments: list[rules.Comment] = field(default_factory=list)
    events: list[rules.CommentEvent] = field(default_factory=list)
    version: str = ""

    @property
    def folded(self) -> dict[str, rules.Folded]:
        return rules.fold(self.comments, self.events)


class History:
    def __init__(
        self,
        ws: Workspace,
        files: Files,
        guard: Guard,
        project: Callable[[], str | None],
        writable: Callable[[], str | None],
        me: Callable[[], Person],
        computer: str,
        approvals: Approvals,
        *,
        known_secrets: Callable[[], list[str]] = lambda: [],
        meaning: Meaning | None = None,
        lines: Lines | None = None,
        to_table: Callable[[list[dict[str, Any]], Sequence[tuple[str, str]]], Any] = lambda rows, columns: (
            rows
        ),
        now: Callable[[], str] = _utc_now,
        new_id: Callable[[], str] = lambda: secrets.token_hex(5),
        every: float = 2.0,
    ) -> None:
        self.ws = ws
        self._files = files
        self._guard = guard
        self._project = project
        self._writable = writable
        self._me = me
        self._computer = computer
        self._approvals = approvals
        self._secrets = known_secrets
        self._to_table = to_table
        self._now = now
        self._new_id = new_id
        self._every = every
        self._lock = threading.RLock()
        self._folder: str | None = None  # the project the open sessions are of
        self._open: dict[str, Session] = {}  # person, agent:<login>, outside
        self._last: dict[str, str] = {}  # each open session's latest change
        self._pending: dict[
            tuple[str, str], tuple[Change, str | None]
        ] = {}  # (session, path): its text before
        self._parsed: dict[str, tuple[Stamp, Any]] = {}
        self._kept: tuple[str | None, str, Records] = (None, "", Records())
        self._looked: tuple[str | None, str] = (None, "")
        self._dirty = False
        self._meaning = meaning
        self._lines = lines
        self._maps: tuple[str | None, dict[str, Any]] = (None, {})  # a project's line maps, by path
        self._maps_version: tuple[str | None, str] = (None, "")
        self._fetching = False
        self._index: tuple[tuple[str, str], rules.Texts, search_rules.Index] | None = None

    # ===== the folder and the records =====

    @staticmethod
    def _dir(project: str) -> str:
        return f"{project.rstrip(chr(92) + '/')}/{rules.FOLDER}"

    def _write(self, project: str, name: str, text: str) -> None:
        self._files.write(f"{self._dir(project)}/{name}", text)
        self._dirty = True

    def _records(self, project: str) -> Records:
        """Every record of the project (a file parsed again only when its stamp moved)."""
        top = self._dir(project)
        stamps = self._files.stamps(top)
        version = hashlib.sha1(repr(sorted(stamps.items())).encode(), usedforsecurity=False).hexdigest()[:12]
        with self._lock:
            kept_for, kept_version, kept = self._kept
            if kept_for == project and kept_version == version:
                return kept
        out = Records(version=version)
        parsers: dict[str, Callable[[str], Any]] = {
            rules.SESSIONS: rules.parse_session,
            rules.CHANGES: rules.parse_change,
            rules.RELEASES: rules.parse_release,
            rules.COMMENTS: rules.parse_comment,
            rules.EVENTS: rules.parse_event,
        }
        for name in sorted(stamps):
            if not name.endswith(".json"):
                continue
            folder = name.rsplit("/", 1)[0] if "/" in name else ""
            parse = parsers.get(folder)
            if parse is None:
                continue
            path = f"{top}/{name}"
            held = self._parsed.get(path)
            if held is None or held[0] != stamps[name]:
                try:
                    held = (stamps[name], parse(self._files.read(path) or ""))
                except (rules.HistoryError, ValueError, TypeError):
                    held = (stamps[name], None)  # a file not the app's: left alone
                self._parsed[path] = held
            record = held[1]
            if isinstance(record, Session):
                out.sessions[record.id] = record
            elif isinstance(record, Change):
                out.changes[record.id] = record
            elif isinstance(record, rules.Release):
                out.releases.append(record)
            elif isinstance(record, rules.Comment):
                out.comments.append(record)
            elif isinstance(record, rules.CommentEvent):
                out.events.append(record)
        with self._lock:
            self._kept = (project, version, out)
        return out

    def _need(self) -> tuple[str, Records]:
        project = self._project()
        if not project:
            raise Conflict("Open a project first: its history is kept with it.")
        return project, self._records(project)

    # ===== sessions =====

    def _agent(self) -> Person | None:
        """The agent, when this is its request (X-Actor), by its model's name (X-Agent-Name)."""
        caller = CURRENT.get()
        if caller is None or caller.role != "agent":
            return None
        return rules.agent_person(getattr(caller, "name", "") or None)

    def _agent_name(self) -> str | None:
        agent = self._agent()
        return agent.name if agent else None

    def _end(self, project: str, key: str, at: str) -> None:
        found = self._open.pop(key, None)
        last = self._last.pop(key, None)
        if found is None:
            return
        found.ended = last if last and rules.idle(last, at) else at
        if found.ended < found.started:
            found.ended = found.started
        self._write(project, found.file, rules.text_of(found.to_json()))
        self._pending = {k: v for k, v in self._pending.items() if k[0] != found.id}

    def _start_session(self, project: str, key: str, who: Person, kind: str, at: str) -> Session:
        made = Session(self._new_id(), who, self._computer, at, kind=kind)
        self._open[key] = made
        self._last[key] = at
        self._write(project, made.file, rules.text_of(made.to_json()))
        return made

    def _session(self, project: str, key: str, who: Person, kind: str, at: str) -> Session:
        """The open session of this key; a new one after 2 hours with no change (the old one ended at its
        last change)."""
        self._follow(project, at)
        found = self._open.get(key)
        if found is not None and rules.idle(self._last.get(key) or found.started, at):
            self._end(project, key, at)
            found = None
        if found is None:
            found = self._start_session(project, key, who, kind, at)
        self._last[key] = at
        return found

    def _follow(self, project: str, at: str) -> None:
        """The open sessions belong to the project open now: another one's are ended first."""
        if self._folder is not None and project_paths.key(self._folder) != project_paths.key(project):
            for key in list(self._open):
                self._end(self._folder, key, at)
            self._pending.clear()
        if self._folder is None or project_paths.key(self._folder) != project_paths.key(project):
            self._folder = project
            self._settle_stale(project, at)

    def _settle_stale(self, project: str, at: str) -> None:
        """This computer's sessions never ended (the app stopped) end at their last change; an older project's
        change log becomes the first session, "Before the history"."""
        records = self._records(project)
        open_ids = {s.id for s in self._open.values()}
        for s in records.sessions.values():
            if not s.ended and s.computer == self._computer and s.id not in open_ids and s.kind != "before":
                s.ended = rules.ended_at(s, list(records.changes.values()))
                self._write(project, s.file, rules.text_of(s.to_json()))
        if not records.sessions and not records.changes:
            self._migrate(project)

    def _migrate(self, project: str) -> None:
        from swissarmybench.domain import changes as log_rules  # the change log's own reading of its file

        text = self._files.read(f"{project.rstrip(chr(92) + '/')}/{LOG_FILE}")
        events = log_rules.parse(text or "")
        if not events:
            return
        session, made = rules.from_change_log(
            events, self._new_id(), iter(self._new_id, None), self._computer
        )
        self._write(project, session.file, rules.text_of(session.to_json()))
        for change in made:
            self._write(project, change.file, rules.text_of(change.to_json()))

    def _who_key(self) -> tuple[str, Person, str, str]:
        """This request's session: (key, who, kind, who-word for a change)."""
        agent = self._agent()
        if agent is not None:
            return f"agent:{agent.login}", agent, "agent", "agent"
        return "person", self._me(), "person", "user"

    async def opened(self, folder: str, extra: Mapping[str, Any] | None = None) -> None:
        """A project opened (or made): the person's session starts."""
        await asyncio.to_thread(self.start, folder)

    def start(self, folder: str) -> None:
        project = self._writable()
        if not project:
            return
        at = self._now()
        with self._lock:
            self._follow(project, at)
            if "person" not in self._open:
                self._start_session(project, "person", self._me(), "person", at)

    # ===== the records written as things happen =====

    def wrote(self, write: FileWrite) -> None:
        """An app write of a guarded file (the guard's watcher): a change, or the next edit of one."""
        project = self._writable()
        if not project or project_paths.key(project) != project_paths.key(write.project):
            return
        at = self._now()
        restoring = _RESTORING.get()
        with self._lock:
            key, who, kind, word = self._who_key()
            session = self._session(project, key, who, kind, at)
            self._record_write(project, session, write, at, word, restoring)

    def _write_texts(self, write: FileWrite) -> tuple[str | None, str | None, str]:
        before = rules.as_text(write.before) if write.existed else ""
        after = rules.as_text(write.after) if not write.gone else ""
        note = "" if write.gone else rules.no_difference(write.path, write.size, after is not None)
        return before, after, note

    def _record_write(
        self, project: str, session: Session, write: FileWrite, at: str, who: str, restoring: str = ""
    ) -> Change | None:
        before, after, note = self._write_texts(write)
        pending = self._pending.get((session.id, write.path))
        if (
            pending
            and not restoring
            and not write.gone
            and rules.merges(pending[0], write.path, session.id, at)
        ):
            change = rules.merged(pending[0], at, pending[1], after, write, self._secrets())
            self._pending[(session.id, write.path)] = (change, pending[1])
            self._write(project, change.file, rules.text_of(change.to_json()))
            return change
        if write.existed and not write.gone and write.before_sha and write.before_sha == write.after_sha:
            return None  # the same bytes written again: nothing changed
        action = (
            "restored" if restoring else "deleted" if write.gone else "edited" if write.existed else "made"
        )
        diff, added, removed = "", 0, 0
        if not note and before is not None and after is not None and not write.gone:
            diff, added, removed = rules.unified(before, after, write.path, self._secrets())
        elif write.gone and before is not None and not rules.no_difference(write.path, len(before), True):
            diff, added, removed = rules.unified(before, "", write.path, self._secrets())
        inside = rules.sections(write.path, after, diff) if action in ("edited", "restored") else []
        words = rules.file_words(
            action, write.path, added, removed, note=note, outside=who == "outside", inside=inside
        )
        change = Change(
            self._new_id(), session.id, at, "file", write.path, words, who, session.who.login, action=action,
            diff=diff, added=added, removed=removed, before=write.before_sha, after=write.after_sha,
            size=write.size, was_size=write.before_size, note=note, restored=restoring, sections=inside,
        )  # fmt: skip
        self._write(project, change.file, rules.text_of(change.to_json()))
        self._pending[(session.id, write.path)] = (change, before)
        return change

    def logged(
        self,
        event: Mapping[str, Any],
        actor: str,
        dataset: str | None,
        action: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> bool:
        """One of the change log's events, kept as a change (whether it was: a project open). A notebook's or
        a
        script's parts are said on the file change its save just made."""
        project = self._writable()
        if not project:
            return False
        at = self._now()  # one clock for every record (the log stamps whole seconds)
        with self._lock:
            agent = self._agent() if actor == "agent" else None
            key, who, kind = (
                (f"agent:{agent.login}", agent, "agent") if agent else ("person", self._me(), "person")
            )
            if actor == "agent" and agent is None:
                agent = rules.agent_person(None)
                key, who, kind = f"agent:{agent.login}", agent, "agent"
            session = self._session(project, key, who, kind, self._now())
            found = event.get("object") if isinstance(event.get("object"), Mapping) else {}
            relative = project_paths.relative_in(dataset, project) if dataset else None
            pending = self._pending.get((session.id, relative)) if relative else None
            if pending and found and found.get("kind") in ("notebook", "script"):
                change = replace(
                    pending[0],
                    detail=str(event.get("words") or ""),
                    log=rules.as_log_event(rules.log_change(event, "", "", "", "")) or {},
                )
                change.log = {
                    k: v for k, v in change.log.items() if k in ("object", "diff", "before", "after")
                }
                self._pending[(session.id, str(relative))] = (change, pending[1])
                self._write(project, change.file, rules.text_of(change.to_json()))
                return True
            said = session_rules.entry(actor, action, dataset, dict(details or {})) if action else None
            words = str(said["what"]) if said else str(event.get("words") or "")
            change = rules.log_change(
                {**event, "at": at, "words": words},
                self._new_id(),
                session.id,
                actor if actor in ("user", "agent", "app") else "app",
                session.who.login,
            )
            if said and event.get("words") and event.get("words") != words:
                change.detail = str(event["words"])  # the change log's own words: what parts changed
            self._write(project, change.file, rules.text_of(change.to_json()))
        return True

    def outside(self, folder: str, found: Any, kept: Mapping[str, Any]) -> None:
        """The guard's look: each file changed, deleted or added outside Swiss Army Bench, a change of that
        session, once (one already kept with the same fingerprint is not written again)."""
        project = self._writable()
        if not project or project_paths.key(project) != project_paths.key(folder):
            return
        paths = [*found.changed, *found.deleted, *found.added]
        if not paths:
            return
        records = self._records(project)
        at = self._now()
        known = {
            (c.target, c.after, c.action == "deleted") for c in records.changes.values() if c.kind == "file"
        }
        with self._lock:
            for rel in paths:
                was = kept.get(rel)
                gone = rel in found.deleted
                data = None if gone else self._guard.bytes_of(project, rel)
                sha = hashlib.sha256(data).hexdigest() if data is not None else ""
                if (rel, sha, gone) in known or (not gone and data is None):
                    continue
                before = self._guard.version_bytes(project, rel, was.sha) if was is not None else None
                write = FileWrite(
                    project,
                    rel,
                    was is not None,
                    before,
                    was.sha if was else "",
                    data,
                    sha,
                    len(data or b""),
                    gone,
                )
                session = self._session(project, "outside", rules.OUTSIDE_PERSON, "outside", at)
                self._record_write(project, session, write, at, "outside")
                known.add((rel, sha, gone))

    def moved(self, message: Mapping[str, Any]) -> None:
        """A live notice: a document renamed or moved in the open project (code_file_moved) is a change; the
        project closed or another opened (project_changed) ends the sessions of the one before."""
        if message.get("type") == "project_changed":
            self._closed_now()
            return
        if message.get("type") != "code_file_moved" or not message.get("to"):
            return
        project = self._writable()
        if not project:
            return
        before = project_paths.relative_in(str(message.get("from") or ""), project)
        after = project_paths.relative_in(str(message.get("to") or ""), project)
        if not before or not after:
            return
        at = self._now()
        with self._lock:
            key, who, kind, word = self._who_key()
            if message.get("by") == "agent" and kind != "agent":
                who = rules.agent_person(None)
                key, kind, word = f"agent:{who.login}", "agent", "agent"
            session = self._session(project, key, who, kind, at)
            change = Change(
                self._new_id(),
                session.id,
                at,
                "file",
                after,
                rules.file_words("renamed", after, was=before),
                word,
                session.who.login,
                action="renamed",
                was=before,
            )
            self._write(project, change.file, rules.text_of(change.to_json()))

    def ran(self, entry: Any) -> None:
        """A query that made a table (services/query_history.py): a linked line (a project's table read again
        as it opens is not one)."""
        project = self._writable()
        source = getattr(entry, "source", {}) or {}
        if not project or not getattr(entry, "made", False) or source.get("kind") == "reopen":
            return
        where = rules.query_place(source, entry.who == "agent")
        at = self._now()
        again = any(
            c.kind == "query" and c.target == entry.table for c in self._records(project).changes.values()
        )
        with self._lock:
            key, who, kind, word = self._who_key()
            if entry.who == "agent" and kind != "agent":
                who = rules.agent_person(None)
                key, kind, word = f"agent:{who.login}", "agent", "agent"
            session = self._session(project, key, who, kind, at)
            change = Change(
                self._new_id(),
                session.id,
                at,
                "query",
                str(entry.table),
                rules.query_words(entry.table, where, getattr(entry, "rows", None), again),
                word,
                session.who.login,
                query=str(entry.id),
                text=str(entry.text)[: rules.MAX_QUERY],
                log={"again": True} if again else {},
            )
            self._write(project, change.file, rules.text_of(change.to_json()))

    def released(self, version: str, notes: str, who: str = "user", github: str = "") -> dict[str, Any]:
        """A release recorded: the changes since the one before are its own; the next edit is Unreleased."""
        project = self._writable()
        if not project:
            raise Conflict("Open a project first: a release is the open project's.")
        with self._lock:
            person = self._agent() or (rules.agent_person(None) if who == "agent" else self._me())
            made = rules.Release(self._new_id(), version, notes, person, self._now(), github)
            self._write(project, made.file, rules.text_of(made.to_json()))
            self._pending.clear()
        self.ws.audit.write(who, "history_release", version)
        self._tell()
        return made.to_json()

    # ===== reading =====

    def _open_ids(self, project: str) -> list[str]:
        same = self._folder and project_paths.key(self._folder) == project_paths.key(project)
        return [s.id for s in self._open.values()] if same else []

    def _listing(self, project: str) -> dict[str, Any]:
        r = self._records(project)
        changes = list(r.changes.values())
        tree = rules.tree(list(r.sessions.values()), changes, r.releases, self._open_ids(project))
        unreleased = rules.by_release(changes, r.releases)[""]
        return {
            "project": project,
            "releases": tree,
            "unreleased": len(unreleased),
            "draft": summary_rules.release_notes(unreleased, list(r.sessions.values()), changes),
            "open": self._open_ids(project),
            "me": self._me().to_json(),
            "version": r.version,
        }

    async def listing(self, query: Mapping[str, Any] | None = None) -> dict[str, Any]:
        project = self._project()
        if not project:
            return {"project": None, "releases": [], "unreleased": 0, "draft": "", "open": []}
        return await asyncio.to_thread(self._listing, project)

    def _comments_on(self, r: Records, on: str, target: str) -> list[dict[str, Any]]:
        me = self._me()
        found = [
            f
            for f in r.folded.values()
            if not f.deleted and f.comment.on == on and f.comment.target == target
        ]
        return [rules.comment_row(f, me) for f in sorted(found, key=lambda f: (f.comment.time, f.comment.id))]

    def _session_view(self, ident: str, version: str | None) -> dict[str, Any]:
        project, r = self._need()
        found = r.sessions.get(ident)
        if found is None:
            raise NotFound("No such session in this project's history.")
        changes = list(r.changes.values())
        mine = [c for c in changes if c.session == ident]
        if version:
            grouped = rules.by_release(changes, r.releases)
            release = next((x for x in r.releases if x.version == version or x.id == version), None)
            ids = {c.id for c in grouped[release.id if release else ""]}
            mine = [c for c in mine if c.id in ids]
        mine.sort(key=lambda c: (c.time, c.id))
        counts: dict[str, int] = {}
        for f in r.folded.values():
            if not f.deleted and f.comment.on == "change":
                counts[f.comment.target] = counts.get(f.comment.target, 0) + 1
        return {
            "session": rules.session_row(found, mine, changes)
            | {"open": ident in self._open_ids(project), "mine": self._is_mine(found)},
            "changes": [rules.change_row(c) | {"comments": counts.get(c.id, 0)} for c in mine],
            "comments": self._comments_on(r, "session", ident),
        }

    def _is_mine(self, s: Session) -> bool:
        return s.kind == "person" and s.computer == self._computer and s.who.login == self._me().login

    async def session(self, ident: str, version: str | None = None) -> dict[str, Any]:
        return await asyncio.to_thread(self._session_view, ident, version)

    def _change_view(self, ident: str) -> dict[str, Any]:
        _project, r = self._need()
        c = r.changes.get(ident)
        if c is None:
            raise NotFound("No such change in this project's history.")
        changes = list(r.changes.values())
        s = r.sessions.get(c.session)
        release = rules.release_of(c.time, r.releases)
        return {
            "change": rules.change_row(c) | {"sections": c.sections},
            "diff": c.diff,
            "sides": rules.change_sides(c, rules.before_time(c, changes), s),
            "fingerprints": rules.fingerprints(c) if c.note else None,
            "session": rules.session_row(s, [], changes) if s else None,
            "release": release.version if release else rules.UNRELEASED,
            "comments": self._comments_on(r, "change", ident),
        }

    async def change(self, ident: str) -> dict[str, Any]:
        return await asyncio.to_thread(self._change_view, ident)

    def _release_view(self, version: str) -> dict[str, Any]:
        _project, r = self._need()
        wanted = version.strip()
        if wanted.casefold() in ("", "unreleased"):
            release = None
        else:
            release = next((x for x in r.releases if wanted in (x.version, x.id)), None)
            if release is None:
                raise NotFound(f"No release {wanted} in this project's history.")
        tree = rules.tree(list(r.sessions.values()), list(r.changes.values()), r.releases)
        row = next(t for t in tree if t["id"] == (release.id if release else ""))
        return row | {"comments": self._comments_on(r, "release", release.id if release else "")}

    async def release(self, version: str) -> dict[str, Any]:
        return await asyncio.to_thread(self._release_view, version)

    def _search(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """One box, two halves fused (domain/history_search.py): words (BM25) and meaning (the small model,
        when it is here; else words only, said in one line and the model fetched once in the background)."""
        project, r = self._need()
        mode = search_rules.check_mode(query.get("mode"))
        f = rules.Filters(*(str(query.get(k) or "").strip() for k in ("q", "release", "who", "kind", "file")))
        sessions, changes = list(r.sessions.values()), list(r.changes.values())
        kept = rules.filtered(sessions, changes, r.releases, f)
        ids = {c.id for c in kept}
        note = ""
        if not f.words:  # filters alone: newest first
            newest = sorted(kept, key=lambda c: (c.time, c.id), reverse=True)[: search_rules.MOST]
            found = [(c.id, 0.0, "filters") for c in newest]
        else:
            texts, index = self._texts(project, r)
            words: list[str] = []
            meaning: list[str] = []
            if mode != "meaning":
                words = [i for i in search_rules.ranked(index.scores(f.words)) if i in ids]
            if mode != "words":
                if self._meaning is not None and self._meaning.ready():
                    scores = self._meaning.scores(_key(project), texts.meaning, f.words)
                    best = search_rules.best_of(ids, texts.about, scores)
                    meaning = search_rules.ranked(best)[: search_rules.MEANING_MOST]
                else:
                    note = search_rules.NO_MODEL
                    self._fetch_soon()
            found = [
                (i, score, search_rules.matched(i, words, meaning))
                for i, score in search_rules.fuse(words, meaning)[: search_rules.MOST]
            ]
        terms = list(dict.fromkeys(search_rules.tokens(f.words)))
        results = rules.grouped(found, sessions, changes, r.releases, terms)
        return {
            "project": project,
            "mode": mode,
            "filters": {k: v for k, v in f.__dict__.items() if v},
            "results": results,
            "count": len(found),
            "note": note,
        }

    def _texts(self, project: str, r: Records) -> tuple[rules.Texts, search_rules.Index]:
        """Each change's text and the word index over them, kept while the records are the same."""
        held = self._index
        if held is not None and held[0] == (project, r.version):
            return held[1], held[2]
        texts = rules.texts(
            list(r.sessions.values()),
            list(r.changes.values()),
            r.releases,
            r.folded,
            search_rules.first_lines,
        )
        index = search_rules.Index.of(texts.words)
        self._index = ((project, r.version), texts, index)
        return texts, index

    def _fetch_soon(self) -> None:
        """The meaning model fetched once, in the background (a failure: words only, tried at the next
        start)."""
        if self._meaning is None or self._fetching or not self._meaning.can_fetch():
            return
        self._fetching = True

        async def fetch() -> None:
            if self._meaning is not None:
                await asyncio.to_thread(self._meaning.fetch)

        with contextlib.suppress(RuntimeError):
            background.keep(fetch(), "history: the meaning model fetched once")

    async def search(self, query: Mapping[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(self._search, query)

    def draft(self) -> str:
        project = self._project()
        if not project:
            return ""
        r = self._records(project)
        changes = list(r.changes.values())
        unreleased = rules.by_release(changes, r.releases)[""]
        return summary_rules.one_line(
            summary_rules.release_notes(unreleased, list(r.sessions.values()), changes)
        )

    def facts(self) -> dict[str, Any]:
        """context.md's line (names only): the current release, the Unreleased count, the agent's open
        session."""
        project = self._project()
        if not project:
            return {}
        r = self._records(project)
        latest = max(r.releases, key=lambda x: (x.time, x.id), default=None)
        unreleased = rules.by_release(list(r.changes.values()), r.releases)[""]
        agent = next((s for k, s in self._open.items() if k.startswith("agent:")), None)
        return {
            "release": latest.version if latest else None,
            "unreleased": len(unreleased),
            "agent_session": (agent.purpose or "no purpose given yet") if agent else None,
        }

    def log_events(self) -> list[dict[str, Any]]:
        """The change log's events as the history keeps them (services/changes.py's view), oldest first."""
        project = self._project()
        if not project:
            return []
        changes = sorted(self._records(project).changes.values(), key=lambda c: (c.time, c.id))
        return [e for c in changes if (e := rules.as_log_event(c)) is not None]

    # ===== comments =====

    def _author(self, who: str, agent: str | None) -> Person:
        if who == "agent":
            return rules.agent_person(agent or self._agent_name())
        return self._me()

    def _target(self, r: Records, body: Mapping[str, Any]) -> tuple[str, str]:
        for on in rules.ON:
            value = body.get(on)
            if isinstance(value, str) and value.strip():
                value = value.strip()
                if on == "change" and value not in r.changes:
                    raise NotFound("No such change in this project's history.")
                if on == "session" and value not in r.sessions:
                    raise NotFound("No such session in this project's history.")
                if on == "release":
                    found = next((x for x in r.releases if value in (x.version, x.id)), None)
                    if found is None and value.casefold() != "unreleased":
                        raise NotFound(f"No release {value} in this project's history.")
                    value = found.id if found else ""
                return on, value
        raise ValueError(
            'Name what the comment is on: {"change": id}, {"session": id} or {"release": version}.'
        )

    async def comment(self, body: Any, who: str = "user", agent: str | None = None) -> dict[str, Any]:
        """{change | session | release, words, as?}: a new comment."""
        if not isinstance(body, dict):
            raise ValueError('Send {"change": id, "words": "..."}.')
        project = self._writable()
        if not project:
            raise Conflict("Open a project first: its history is kept with it.")
        r = await asyncio.to_thread(self._records, project)
        try:
            words = rules.check_words(body.get("words"))
        except rules.HistoryError as error:
            raise ValueError(str(error)) from None
        on, target = self._target(r, body)
        name = body.get("as") if isinstance(body.get("as"), str) else agent
        made = rules.Comment(self._new_id(), on, target, words, self._author(who, name), self._now())
        await asyncio.to_thread(self._write, project, made.file, rules.text_of(made.to_json()))
        self.ws.audit.write(who, "history_comment", on, chars=len(words))
        self._tell()
        return rules.comment_row(rules.Folded(made, words), self._me())

    async def comment_event(
        self, body: Any, action: str, who: str = "user", agent: str | None = None
    ) -> dict[str, Any]:
        """{id, words?, reopen?}: edit or delete (the author's), resolve or reopen (a person's)."""
        if not isinstance(body, dict) or not isinstance(body.get("id"), str):
            raise ValueError('Send {"id": the comment\'s id}.')
        project = self._writable()
        if not project:
            raise Conflict("Open a project first: its history is kept with it.")
        r = await asyncio.to_thread(self._records, project)
        found = r.folded.get(body["id"])
        if found is None or found.deleted:
            raise NotFound("No such comment in this project's history.")
        name = body.get("as") if isinstance(body.get("as"), str) else agent
        words = ""
        try:
            if action == "resolve":
                rules.may_resolve(who)
                action = "reopen" if body.get("reopen") else "resolve"
            else:
                rules.may_change(found, who, self._me(), self._author("agent", name))
                if action == "edit":
                    words = rules.check_words(body.get("words"))
        except rules.HistoryError as error:
            raise Refused(str(error)) from None
        event = rules.CommentEvent(
            self._new_id(), found.comment.id, action, self._author(who, name), self._now(), words
        )
        await asyncio.to_thread(self._write, project, event.file, rules.text_of(event.to_json()))
        self.ws.audit.write(who, f"history_comment_{action}", found.comment.on)
        self._tell()
        return {"id": found.comment.id, "action": action}

    # ===== sessions named, the agent's purpose =====

    async def name(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{session?, name}: a person names their own session (the open one by default)."""
        if who == "agent":
            raise Refused(rules.AGENT_NAMES_NOT)
        if not isinstance(body, dict):
            raise ValueError('Send {"session": id, "name": "a few words"}.')
        project = self._writable()
        if not project:
            raise Conflict("Open a project first: its history is kept with it.")
        try:
            name = rules.check_name(body.get("name"))
        except rules.HistoryError as error:
            raise ValueError(str(error)) from None
        r = await asyncio.to_thread(self._records, project)
        with self._lock:
            ident = body.get("session") or (self._open["person"].id if "person" in self._open else None)
            found = (
                self._open.get("person")
                if self._open.get("person") and self._open["person"].id == ident
                else r.sessions.get(str(ident))
            )
            if found is None:
                raise NotFound("No such session in this project's history.")
            if not self._is_mine(found):
                raise Refused("Only the person whose session it is names it.")
            found.name = name
            self._write(project, found.file, rules.text_of(found.to_json()))
        self.ws.audit.write(who, "history_session_name", None)
        self._tell()
        return {"session": found.id, "name": name}

    async def purpose(self, body: Any, who: str = "agent", agent: str | None = None) -> dict[str, Any]:
        """{purpose, as?}: the agent says what its session is about (its open session; one is started)."""
        if who != "agent":
            raise Refused("A purpose is the agent's line for its own session: a person names theirs.")
        if not isinstance(body, dict):
            raise ValueError('Send {"purpose": "what you are about to do"}.')
        project = self._writable()
        if not project:
            raise Conflict("Open a project first: its history is kept with it.")
        try:
            said = rules.check_name(body.get("purpose"), "purpose")
        except rules.HistoryError as error:
            raise ValueError(str(error)) from None
        name = body.get("as") if isinstance(body.get("as"), str) and body["as"].strip() else agent
        person = rules.agent_person(name or self._agent_name())
        at = self._now()

        def set_it() -> Session:
            with self._lock:
                key = f"agent:{person.login}"
                found = self._open.get(key)
                if found is not None and found.purpose and found.purpose != said:
                    self._end(project, key, at)  # a new purpose: a new session
                session = self._session(project, key, person, "agent", at)
                session.purpose = said
                self._write(project, session.file, rules.text_of(session.to_json()))
                return session

        session = await asyncio.to_thread(set_it)
        self.ws.audit.write(who, "history_purpose", None)
        self._tell()
        return {"session": session.id, "purpose": said, "who": person.name}

    # ===== restore =====

    async def restore(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{change}: the file put back as it was before that change (the guard's kept version). The agent's
        waits for the user's Allow; it is itself a change."""
        ident = body.get("change") if isinstance(body, dict) else None
        project = self._writable()
        if not project:
            raise Conflict("Open a project first: its history is kept with it.")
        r = await asyncio.to_thread(self._records, project)
        found = r.changes.get(str(ident))
        if found is None:
            raise NotFound("No such change in this project's history.")
        if found.kind != "file" or found.action == "renamed":
            raise Refused("Only a file's edit or delete is restored: this change has no file before it.")
        if found.action == "made" or not found.before:
            raise Refused(f"{found.target} was made by this change: there is nothing before it to put back.")
        data = await asyncio.to_thread(self._guard.version_bytes, project, found.target, found.before)
        if data is None:
            raise NotFound(
                f"That version of {found.target} is no longer kept (the guard keeps a file's last 10, never "
                "a data file or one over 5 MB)."
            )
        await self._approvals.allowed(
            who,
            subject="History",
            action="restore a file",
            detail=f"Put {found.target} back as it was before: {found.words}",
            otherwise="nothing was restored",
        )
        token = _RESTORING.set(found.id)
        try:
            await asyncio.to_thread(self._guard.restore, project, found.target, data)
        finally:
            _RESTORING.reset(token)
        self.ws.audit.write(who, "history_restore", found.target)
        self._tell()
        return {"restored": found.target, "from": found.id}

    # ===== each line's last change (made once a change, from the one before; never for a hover) =====

    def _maps_for(self, project: str) -> dict[str, Any]:
        if self._maps[0] != project:
            self._maps = (project, self._lines.read(_key(project)) if self._lines is not None else {})
        return self._maps[1]

    def _update_lines(self, project: str, r: Records, only: str | None = None) -> None:
        """Each file's line map brought up to its newest change: from the map it had (its new changes
        applied), from the one before its last (that change merged an edit since), else made again from its
        records."""
        with self._lock:
            if self._maps_version == (project, r.version):
                return
            ordered = lines_rules.file_changes(r.changes.values())
            places: dict[str, list[int]] = {}
            for i, c in enumerate(ordered):
                places.setdefault(c.target, []).append(i)
            maps = self._maps_for(project)
            changed = False
            for path, at in places.items():
                if only is not None and path != only:
                    continue
                changed = self._update_one(maps, path, at, ordered) or changed
            if changed and self._lines is not None:
                self._lines.write(_key(project), maps)
            if only is None:
                self._maps_version = (project, r.version)

    @staticmethod
    def _update_one(maps: dict[str, Any], path: str, at: list[int], ordered: list[Change]) -> bool:
        sig = [[ordered[i].id, ordered[i].edits] for i in at]
        held = maps.get(path) if isinstance(maps.get(path), dict) else None
        if held is not None and held.get("applied") == sig:
            return False
        applied = list(held.get("applied") or []) if held else []
        if held is not None and sig[: len(applied)] == applied:
            current, start = list(held.get("map") or []), len(applied)
        elif held is not None and applied and sig[: len(applied) - 1] == applied[:-1] and "previous" in held:
            current, start = list(held.get("previous") or []), len(applied) - 1
        else:
            current, start = [], 0
        previous = current
        for k in range(start, len(at)):
            previous = current
            current = lines_rules.next_map(current, ordered[at[k]], ordered, at[k])
        maps[path] = {"applied": sig, "map": current, "previous": previous}
        return True

    def _lines_view(self, project: str, path: str, first: int, last: int | None) -> dict[str, Any]:
        r = self._records(project)
        self._update_lines(project, r, only=path)
        held = self._maps_for(project).get(path) or {}
        folded = r.folded
        counted: dict[str, int] = {}
        for f in folded.values():
            if not f.deleted and f.comment.on == "change":
                counted[f.comment.target] = counted.get(f.comment.target, 0) + 1
        out = []
        for start, end, ident in lines_rules.ranges(list(held.get("map") or []), first, last):
            c = r.changes.get(ident)
            s = r.sessions.get(c.session) if c else None
            out.append({
                "from": start, "to": end, "change": ident or None,
                "who": s.who.name if s else rules.BEFORE, "agent": bool(s and s.who.agent),
                "session": s.id if s else None, "title": rules.session_words(s) if s else rules.BEFORE,
                "when": c.latest if c else None,
                "words": c.words if c else "Older than the project's history",
                "comments": counted.get(ident, 0),
            })  # fmt: skip
        return {"path": path, "lines": out, "known": len(held.get("map") or [])}

    async def lines(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """{path, from?, to?}: each run of lines with its last change, session, who and when (the cache)."""
        project = self._project()
        if not project:
            return {"path": query.get("path"), "lines": [], "known": 0}
        raw = query.get("path")
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("path is the file's, in the open project.")
        path = project_paths.relative_in(raw, project) or raw.strip().replace("\\", "/")
        try:
            first = int(query.get("from") or 1)
            last = int(query["to"]) if query.get("to") not in (None, "") else None
        except (TypeError, ValueError):
            raise ValueError("from and to are line numbers.") from None
        return await asyncio.to_thread(self._lines_view, project, path, max(first, 1), last)

    # ===== the tables SQL names =====

    def version(self) -> str:
        project = self._project()
        return self._records(project).version if project else ""

    def table(self, name: str) -> Any:
        _project, r = self._need()
        wanted = name.casefold()
        if wanted not in rules.TABLES:
            raise LookupError(f"[History] has the tables {', '.join(rules.TABLES)}: not {name}.")
        made = rules.rows(list(r.sessions.values()), list(r.changes.values()), r.releases, r.folded)
        return self._to_table(made[wanted], rules.TABLES[wanted])

    # ===== the look =====

    def _tell(self) -> None:
        self._dirty = True
        try:
            asyncio.get_running_loop()
        except RuntimeError:  # off the loop: the next look says it
            return
        background.keep(self._say(), "history: said")

    async def _say(self) -> None:
        if self._dirty:
            self._dirty = False
            await self.ws.live.broadcast({"type": "history_changed"})

    def _closed_now(self) -> None:
        """The open sessions' project is no longer the open one: they end now."""
        project = self._writable()
        with self._lock:
            if self._folder and (
                not project or project_paths.key(project) != project_paths.key(self._folder)
            ):
                for key in list(self._open):
                    self._end(self._folder, key, self._now())
                self._folder = None
                self._pending.clear()

    def _look_now(self) -> bool:
        """Sessions 2 hours idle end; a closed project's end; whether the folder's files moved (a
        teammate's)."""
        project = self._writable()
        at = self._now()
        with self._lock:
            if self._folder and (
                not project or project_paths.key(project) != project_paths.key(self._folder)
            ):
                for key in list(self._open):
                    self._end(self._folder, key, at)
                self._folder = None
                self._pending.clear()
            for key in list(self._open):
                if project and rules.idle(self._last.get(key) or self._open[key].started, at):
                    self._end(project, key, at)
        if not project:
            return False
        self._summarize(project)
        self._update_lines(project, self._records(project))
        version = self._records(project).version
        was_for, was = self._looked
        self._looked = (project, version)
        return was_for == project and was != version

    def _summarize(self, project: str) -> None:
        """Each of this computer's sessions given its title and summary again when its changes changed
        (domain/history_summary.py; stored in its record, so the search finds them)."""
        r = self._records(project)
        changes = list(r.changes.values())
        mine: dict[str, list[Change]] = {}
        for c in changes:
            mine.setdefault(c.session, []).append(c)
        with self._lock:
            for s in r.sessions.values():
                made = mine.get(s.id, [])
                if s.computer != self._computer or not made or s.counted == sum(c.edits for c in made):
                    continue
                live = next((o for o in self._open.values() if o.id == s.id), s)
                live.title = summary_rules.title(made, changes)
                live.summary = summary_rules.summary(made, changes)
                live.counted = sum(c.edits for c in made)
                self._write(project, live.file, rules.text_of(live.to_json()))

    async def look(self) -> None:
        moved = await asyncio.to_thread(self._look_now)
        if moved:
            self._dirty = True
        await self._say()

    async def run_forever(self) -> None:
        while True:
            with contextlib.suppress(Exception):  # a folder that went away: the next look again
                await self.look()
            await asyncio.sleep(self._every)


class HistoryAlias:
    """[History] in DuckDB SQL: the open project's history as four read-only tables (services/hooks.py
    DatasetAlias, the Sandbox's way). Its words carry the files' version, so a read after a change is read
    again."""

    NAME = "History"

    def __init__(self, history: History) -> None:
        self._history = history

    def words(self) -> str:
        return f"the project's history, version {self._history.version()}"

    async def tables(self) -> list[str]:
        return list(rules.TABLES)

    async def read(self, table: str) -> Any:
        return await asyncio.to_thread(self._history.table, table)

    async def dax(self, query: str) -> Any:
        raise LookupError("The history is read with SQL, not DAX.")
