"""The change log (domain/changes.py: the rules; Plans/changes.plan.md).

A service that changes something raises one event: it puts the change (rules.change: the object, the
structural difference, the words, the fingerprints) on the audit entry it writes (`change=`), or writes one
of its own (`changed`). The audit as every service writes it (services/session_log.py Heard) hands it here
and to the Session page, so both hear the same event. Here it is stamped (when, who: the user, the agent,
the app itself) and handed to the open project's history (services/history.py, 2026-12-02), its ONE writer:
a change of the session it belongs to, in `.sab/history/changes/`, so the change log is the history's view
(`changes` reads it back). An older project's `.sab/changes.jsonl` is read once into the history's first
session, "Before the history", and never written again. With no project open it stays in memory for the
session. Never a value.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from swissarmybench.domain import blades as blade_rules
from swissarmybench.domain import changes as rules
from swissarmybench.domain import connections as connection_rules
from swissarmybench.domain.blades import Blade


def raised(
    kind: str,
    name: str,
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any] | None,
    words: str = "",
    by: str = "",
) -> dict[str, Any]:
    """The audit details that carry a change: {"change": ...}, or {} when nothing changed (so a service
    writes `audit.write(who, action, dataset, **raised(...))` whatever happened). `by`: "app" when the app
    itself saw it (an API's drift), whoever's call it was."""
    made = rules.change(kind, name, before, after, words)
    if made is None:
        return {}
    return {"change": made | ({"by": by} if by else {})}


_NOT_SETTINGS = ("code", "path", "created_at", "updated_at", "stamp", "source")


def _connection_shape(blade: Blade | None) -> dict[str, Any] | None:
    """A connection's settings and sign-in: each setting its code names, its header's fields and its code,
    each by name (their values fingerprinted, never kept). None: not a connection (a blade's own code is
    not in the log)."""
    if blade is None or not connection_rules.is_connection(blade.kind, blade.template):
        return None
    header = {k: v for k, v in blade.to_json().items() if k not in _NOT_SETTINGS}
    settings = {s.name: s.value for s in blade_rules.detect_settings(blade.code)}
    return {"settings": settings, "header": header, "code": {"code": blade.code}}


def connection_change(was: Blade | None, now: Blade) -> dict[str, Any]:
    """The audit's change for a saved connection (services/blades.py): {} when nothing it says moved, or
    when it is not a connection."""
    after = _connection_shape(now)
    return raised("connection", now.name, _connection_shape(was), after) if after is not None else {}


class History(Protocol):
    """The project's history (services/history.py): the one writer of what the change log records."""

    def logged(
        self,
        event: Mapping[str, Any],
        actor: str,
        dataset: str | None,
        action: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> bool: ...

    def log_events(self) -> list[dict[str, Any]]: ...


class ChangeLog:
    def __init__(self, project: Callable[[], str | None], now: Callable[[], str]) -> None:
        self._project = project
        self._now = now
        self._lock = threading.Lock()
        self._session: list[rules.Change] = []  # with no project open (memory only)
        self._known_for: str | None = None  # the project whose log _known_of was read from
        self._known_of: dict[tuple[str, str], str] = {}  # (kind, name): its fingerprint as last logged
        self.history: History | None = None  # bound once made (bootstrap): the open project's history

    def _known(self, project: str) -> dict[tuple[str, str], str]:
        """Each object's fingerprint as the open project's history last has it (read once a project, then
        kept up as events are written). Held under the lock."""
        if self._known_for != project:
            self._known_of = {}
            for event in self.history.log_events() if self.history is not None else []:
                found = event["object"]
                self._known_of[(str(found.get("kind")), str(found.get("name")))] = str(
                    event.get("after") or ""
                )
            self._known_for = project
        return self._known_of

    def settled(self, made: Mapping[str, Any]) -> dict[str, Any] | None:
        """A change about something new to this session, against what the open project's history already
        knows: None when it is there in the same shape (the project was opened again and read its table
        again: nothing changed), said as changed since when it is there in another shape, else as made."""
        found = made.get("object")
        project = self._project()
        if made.get("before") or not project or not isinstance(found, Mapping):
            return dict(made)
        with self._lock:
            was = self._known(project).get((str(found.get("kind")), str(found.get("name"))))
        if not was:  # not in the log, or last removed: it really is new
            return dict(made)
        if was == made.get("after"):
            return None
        words = f"{found.get('name')} changed since this project last had it open"
        # What it was is not kept (fingerprints only), so the difference by name cannot be said: none is.
        return dict(made) | {"before": was, "words": words, "diff": {}}

    def heard(self, actor: str, action: str, dataset: str | None, details: Mapping[str, Any]) -> None:
        """An audit entry was written: its change, kept as it happens (the open project's history, else this
        session's memory)."""
        made = details.get("change")
        if not isinstance(made, dict) or not isinstance(made.get("object"), dict):
            return
        mine = {k: v for k, v in made.items() if k != "by"}
        who = str(made.get("by") or actor)
        event = rules.stamped(mine, self._now(), who)
        project = self._project()
        kept = (
            bool(project)
            and self.history is not None
            and self.history.logged(event, who, dataset, action, details)
        )
        with self._lock:
            if kept and project:
                found = event["object"]
                self._known(project)[(str(found.get("kind")), str(found.get("name")))] = str(
                    event.get("after") or ""
                )
            else:
                self._session.append(event)

    def events(self) -> list[rules.Change]:
        project = self._project()
        if not project or self.history is None:
            with self._lock:
                return list(self._session)
        return self.history.log_events()

    def view(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """The agent's changes(action, object, n, since, kind, who, word) (ChangesError for a bad one)."""
        try:
            most = int(query.get("n") or 20)
        except (TypeError, ValueError):
            raise rules.ChangesError("n is a whole number.") from None
        action = str(query.get("action") or "last")
        said = {k: str(query.get(k) or "") for k in ("since", "kind", "who", "word")}
        return {"action": action} | rules.view(
            self.events(), action, str(query.get("object") or ""), most, **said
        )
