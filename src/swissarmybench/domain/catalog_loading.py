"""Catalogs that never slow a project's open (the owner, 2026-12-01: "I have a hunch our catalog builder is
what's killing the projects when I open. It could probably use a bit of dynamic SQL magic to speed it up and
load one schema at a time"). The rules; services/catalog_loading.py runs them.

  never at open   the app's start and a project's open read no catalog from its source: the library's shared
                  catalog (what was last listed, here or on a teammate's computer) is the first answer, said
                  as known from the library
  a piece a time  a connection whose kind reads a schema at a time (its record's by_schema) lists its
                  schemas (names and counts), then one schema's tables and columns when it is opened in the
                  tree, named by a query or the agent, or holds the open project's own tables (after the
                  open, behind everything else); a kind that lists whole does so lazily, on first use
  failures        a failed load is remembered for the session with its one sentence (what kind of failure:
                  a sign-in, a missing value, a driver missing, no answer in time) and a Retry; it is not
                  tried again by itself
  sign-ins        a connection that signs in with a window or a phone prompt never starts one by itself:
                  only the user's or the agent's own ask does

Pure rules: no I/O, no clock.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

KNOWN_SHARED = "shared"  # a catalog's rows from the library's shared catalog, not yet from the source

SIGN_IN = "sign_in"
MISSING_VALUE = "missing_value"
DRIVER = "driver"
TIMEOUT = "timeout"
OTHER = "other"

_SIGN_IN_WORDS = re.compile(
    r"sign[ -]?in|log ?in|login|AADSTS|password authentication|authentication failed|access denied|"
    r"not authori[sz]ed|unauthori[sz]ed|token|credential|\b401\b|\b403\b",
    re.IGNORECASE,
)
_DRIVER_WORDS = re.compile(r"no module named|is not installed|install (it|the)|ModuleNotFoundError", re.I)
_TIMEOUT_WORDS = re.compile(r"did not (answer|finish) within|timed? ?out", re.IGNORECASE)


@dataclass(frozen=True)
class Failure:
    """Why a connection's catalog did not load, in one sentence, and which kind of failure it is."""

    kind: str
    words: str

    def to_json(self) -> dict[str, object]:
        return {"state": "failed", "error": self.words, "failure": self.kind, "retry": True}


def failure(message: str, missing: Sequence[str] = (), missing_module: str | None = None) -> Failure:
    """A load's failure read from its message (the source's own words, already masked) and what it lacked."""
    if missing:
        return Failure(MISSING_VALUE, f"needs {', '.join(missing)} (a value not set on this computer)")
    words = " ".join(str(message).split())[:500] or "The catalog did not load."
    if missing_module or _DRIVER_WORDS.search(words):
        return Failure(DRIVER, words)
    if _TIMEOUT_WORDS.search(words):
        return Failure(TIMEOUT, words)
    if _SIGN_IN_WORDS.search(words):
        return Failure(SIGN_IN, words)
    return Failure(OTHER, words)


def waiting_words() -> dict[str, object]:
    """A connection that signs in with a window: it waits for the user's own Load or Retry."""
    return {
        "state": "waiting",
        "error": "It signs in with a window, so its tables are read only when you open them.",
        "retry": True,
    }


def schemas_named(parts: Sequence[str], listed: Iterable[str]) -> list[str]:
    """The listed schemas a reference names (`[Conn].sales.orders`: sales; `db.sales.orders`: sales), in any
    case, as the source spells them; none for a bare table name."""
    by_word = {s.casefold(): s for s in listed}
    found: list[str] = []
    for part in parts[:-1]:
        hit = by_word.get(str(part).casefold())
        if hit is not None and hit not in found:
            found.append(hit)
    return found


def fresh_words(read_at: float | None, now: float, known: str = "") -> str:
    """How fresh a schema is, in words: read from the source some time ago, or known from the library."""
    if read_at is None:
        return "known from the library's shared catalog" if known == KNOWN_SHARED else "not read yet"
    seconds = max(0, int(now - read_at))
    if seconds < 60:
        return "read from the source just now"
    if seconds < 3600:
        return f"read from the source {seconds // 60} min ago"
    return f"read from the source {seconds // 3600} h ago"


def shared_rows(
    tables: Iterable[tuple[str, str, str, str, Iterable[tuple[str, str, bool | None]]]],
) -> tuple[list[str], list[list[object]]]:
    """The shared catalog's tables (database, schema, name, kind, its columns: name, type, nullable) as a
    catalog's listing rows: names and types only."""
    columns = ["table_catalog", "table_schema", "table_name", "table_type", "column_name", "data_type",
               "is_nullable"]  # fmt: skip
    rows: list[list[object]] = []
    for database, schema, name, kind, cols in tables:
        table_type = "VIEW" if kind == "view" else "BASE TABLE"
        for column, type_, nullable in cols:
            said = "" if nullable is None else ("YES" if nullable else "NO")
            rows.append([database, schema, name, table_type, column, type_, said])
    return columns, rows
