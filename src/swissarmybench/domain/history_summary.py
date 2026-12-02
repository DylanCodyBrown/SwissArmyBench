"""The history's one summary algorithm (the owner, 2026-12-02: "We should not rely on agents to add those
history descriptions" and "That should be some summary algorithm"): a session's title, a session's summary
and a release's starting notes, all from the same steps. Deterministic, no model: the same changes always give
the same words, in whatever order they come.

  1. Group   the changes by what they touched: a file (and the function, class or heading the difference is
             in); a table (its steps and the query that made it are one group); a connection; a setting; a pin
  2. Weigh   each group: lines added and removed (each change's capped), how many changes, its kind (a new
             file or a new table more than a re-run); a person's and the agent's alike
  3. Terms   the identifiers in the differences (functions, columns, tables, headings) scored by TF-IDF
             against the project's whole history: a word that is everywhere ranks low, one new here high;
             keywords and single letters left out
  4. Choose  the heaviest groups by maximal marginal relevance (two about the same file and terms never
             both), at most 3 for a title, 7 for a release; the rest rolled up ("and 4 more files")
  5. Write   with fixed sentences, one phrase a kind; names as code (backticks) where the page shows Markdown

Pure rules: no I/O, no clock.
"""

from __future__ import annotations

import keyword
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from swissarmybench.domain.history import Change, Session

LINES_CAP = 200  # one change's lines count up to this, so one huge paste does not drown everything else
LINE = 0.01  # each line added or removed: a hundred lines weigh as much as one change
CHANGE = 1.0  # each separate change: the steady unit of work
MADE = 3.0  # a new file, a new table or a new connection: something now exists that did not
DELETED = 1.5  # a file or a table gone
RERUN = 0.25  # a query run again that made the same table: barely news
TITLE_GROUPS = 3  # a session's title names at most this many groups
SUMMARY_GROUPS = 4
RELEASE_GROUPS = 7
TERMS_SHOWN = 3
SIMILAR = 0.7  # maximal marginal relevance: weight against likeness (1.0 would ignore likeness)
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_SQL_WORDS = frozenset(
    "select from where group order limit offset join left right inner outer full cross using with and not "
    "null true false case when then else end distinct union all insert into update delete values create "
    "table view replace drop alter cast count sum min max avg having between like ilike exists in is as on "
    "desc asc over partition rows range qualify window".split()
)
_COMMON = frozenset(
    "self cls none true false return import from def class pass print the and for with not this that "
    "let section shared each".split()
)
STOP = frozenset(w.lower() for w in keyword.kwlist) | _SQL_WORDS | _COMMON


def identifiers(text: str) -> list[str]:
    """The identifiers in a text: three characters or more, never a keyword."""
    return [w for w in _IDENT.findall(text) if w.lower() not in STOP and not w.isdigit()]


def changed_text(diff: str) -> str:
    """A difference's added and removed lines (its context and headers left out)."""
    return "\n".join(
        line[1:] for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))
    )


# ===== 1. Group =====


@dataclass
class Group:
    key: tuple[str, str]  # (kind, what): ("file", "orders.sql"), ("table", "orders")
    changes: list[Change] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    weight: float = 0.0
    terms: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str:
        return self.key[0]

    @property
    def name(self) -> str:
        return self.key[1]


def key_of(c: Change) -> tuple[str, str]:
    """What a change touched: its file, or its object (a query and the table it made are one group)."""
    if c.kind == "file":
        return ("file", c.target)
    if c.kind in ("query", "table"):
        return ("table", c.target)
    return (c.kind, c.target)


def grouped(changes: Iterable[Change]) -> list[Group]:
    out: dict[tuple[str, str], Group] = {}
    for c in sorted(changes, key=lambda c: (c.time, c.id)):
        group = out.setdefault(key_of(c), Group(key_of(c)))
        group.changes.append(c)
        for name in c.sections:
            if name not in group.sections:
                group.sections.append(str(name))
    return sorted(out.values(), key=lambda g: g.key)


# ===== 2. Weigh =====


def weight(c: Change) -> float:
    """One change's weight: the unit, its lines (capped), its kind's."""
    lines = min(c.added + c.removed, LINES_CAP)
    made = c.action == "made" or (c.kind in ("query", "connection") and not c.log.get("before"))
    bonus = MADE if made else DELETED if c.action == "deleted" else 0.0
    if c.kind == "query" and c.log.get("again"):
        return RERUN
    return CHANGE + LINE * lines + bonus


# ===== 3. Terms =====


def terms_of(c: Change) -> list[str]:
    """A change's identifiers: its difference's changed lines, its sections, its query, its object's parts."""
    parts = [changed_text(c.diff), c.text, " ".join(c.sections)]
    diff = c.log.get("diff") if isinstance(c.log.get("diff"), Mapping) else {}
    for part in diff.values() if isinstance(diff, Mapping) else []:
        if isinstance(part, Mapping):
            for names in (part.get("added"), part.get("removed"), part.get("changed")):
                parts.append(" ".join(str(n) for n in names or []))
    return identifiers("\n".join(parts))


def document_frequency(changes: Iterable[Change]) -> tuple[Counter[str], int]:
    """How many of the project's changes hold each term (lower case), and how many changes there are."""
    df: Counter[str] = Counter()
    n = 0
    for c in changes:
        n += 1
        df.update({t.lower() for t in terms_of(c)})
    return df, n


def top_terms(group: Group, df: Mapping[str, int], n: int, most: int = TERMS_SHOWN) -> list[str]:
    """The group's terms by TF-IDF against the whole project, highest first (a name's own case kept)."""
    counted: Counter[str] = Counter()
    shown: dict[str, str] = {}
    for c in group.changes:
        for t in terms_of(c):
            counted[t.lower()] += 1
            shown.setdefault(t.lower(), t)
    for s in group.sections:
        bare = s.rstrip("()")
        counted[bare.lower()] += 2  # a section the difference is in names the change best
        shown.setdefault(bare.lower(), s)
    own = {group.name.lower(), group.name.rsplit("/", 1)[-1].split(".")[0].lower()}
    scored = {
        t: tf * (math.log((n + 1) / (df.get(t, 0) + 1)) + 1.0)
        for t, tf in counted.items()
        if t not in own and df.get(t, 0) < max(2, n)  # in every change of the project: says nothing
    }
    ranked = sorted(scored, key=lambda t: (-scored[t], t))
    return [shown[t] for t in ranked[:most]]


# ===== 4. Choose =====


def _likeness(a: Group, b: Group) -> float:
    left = {a.name.lower(), *(t.lower() for t in a.terms)}
    right = {b.name.lower(), *(t.lower() for t in b.terms)}
    file_a, file_b = a.name.split("#")[0], b.name.split("#")[0]
    same_file = 0.5 if a.kind == b.kind == "file" and file_a == file_b else 0.0
    return max(same_file, len(left & right) / len(left | right) if left | right else 0.0)


def chosen(groups: Sequence[Group], most: int) -> list[Group]:
    """The heaviest groups by maximal marginal relevance: each next one the best by weight less likeness to
    those already chosen."""
    if not groups:
        return []
    top = max(g.weight for g in groups) or 1.0
    left = sorted(groups, key=lambda g: (-g.weight, g.key))
    picked: list[Group] = []
    while left and len(picked) < most:
        best = max(
            left,
            key=lambda g: (
                SIMILAR * g.weight / top
                - (1 - SIMILAR) * max((_likeness(g, p) for p in picked), default=0.0),
                -left.index(g),
            ),
        )
        if picked and max(_likeness(best, p) for p in picked) >= 0.99:
            left.remove(best)
            continue
        picked.append(best)
        left.remove(best)
    return picked


def ready(changes: Iterable[Change], everything: Iterable[Change]) -> list[Group]:
    """Steps 1 to 3: the groups, weighed, each with its standing-out terms."""
    df, n = document_frequency(everything)
    groups = grouped(changes)
    for g in groups:
        g.weight = sum(weight(c) for c in g.changes)
        g.terms = top_terms(g, df, n)
    return groups


# ===== 5. Write =====


def _code(name: str, markdown: bool) -> str:
    return f"`{name}`" if markdown else name


def _and(names: Sequence[str]) -> str:
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


PLURAL = {
    "file": "files",
    "table": "tables",
    "connection": "connections",
    "setting": "settings",
    "pin": "pins",
}


def _more(rest: Sequence[Group]) -> str:
    """The groups not chosen, rolled up: "4 more files" ("" for none)."""
    kinds = Counter(g.kind for g in rest)
    return _and([f"{n} more {PLURAL.get(k, k + 's') if n != 1 else k}" for k, n in sorted(kinds.items())])


def _listed(names: Sequence[str], rest: Sequence[Group]) -> str:
    """Names, then the rest rolled up: "orders.sql, load.py and 2 more files"."""
    more = _more(rest)
    return _and([*names, more] if more else list(names))


def phrase(g: Group, markdown: bool = False) -> str:
    """One group in words, by its kind: "load_orders() changed in orders.sql", "the table orders made"."""
    name = _code(g.name, markdown)
    actions = {c.action for c in g.changes}
    if g.kind == "file":
        if "made" in actions:
            return f"{name} made"
        if actions == {"deleted"}:
            return f"{name} deleted"
        if "renamed" in actions:
            was = next(c.was for c in g.changes if c.action == "renamed")
            return f"{_code(was, markdown)} renamed to {name}"
        where = _and([_code(s, markdown) for s in g.sections[:2]])
        return f"{where} changed in {name}" if where else f"{name} changed"
    if g.kind == "table":
        queries = [c for c in g.changes if c.kind == "query"]
        steps = [c for c in g.changes if c.kind == "table"]
        said = []
        if queries:
            said.append(f"the table {name} made by a query")
        if steps:
            said.append(f"{'its' if queries else f'the table {name}'} steps changed")
        return " and ".join(said)
    if g.kind == "connection":
        return f"the connection {name} saved"
    if g.kind == "pin":
        return f"{name} pinned"
    if g.kind == "setting":
        return f"the setting {name} changed"
    return f"the {g.kind} {name} changed"


def title(changes: Sequence[Change], everything: Sequence[Change], markdown: bool = False) -> str:
    """A session's title: "orders.sql and load.py: load_orders, vat_rate" (its weightiest groups' names, then
    the terms that stand out)."""
    groups = ready(changes, everything)
    if not groups:
        return ""
    picked = chosen(groups, TITLE_GROUPS)
    names = [_code(g.name, markdown) for g in picked]
    rest = [g for g in groups if g not in picked]
    terms: list[str] = []
    for g in picked:
        for t in g.terms:
            if t not in terms and len(terms) < TERMS_SHOWN:
                terms.append(t)
    words = _listed(names, rest)
    return words + (": " + ", ".join(_code(t, markdown) for t in terms) if terms else "")


def summary(changes: Sequence[Change], everything: Sequence[Change], markdown: bool = False) -> str:
    """A session's summary: "Mostly load.py (12 of 19 changes): load_orders() changed in load.py, around
    amount. Also tax.py and plan.md." when one group holds half the changes or more, else "6 changes: <the
    chosen groups' phrases>." """
    groups = ready(changes, everything)
    if not groups:
        return ""
    picked = chosen(groups, SUMMARY_GROUPS)
    rest = [g for g in groups if g not in picked]
    first, total = picked[0], len(changes)
    plural = f"{total} change{'' if total == 1 else 's'}"
    if len(first.changes) * 2 >= total and len(groups) > 1:
        said = phrase(first, markdown)
        if first.terms:
            said += f", around {', '.join(_code(t, markdown) for t in first.terms)}"
        text = f"Mostly {_code(first.name, markdown)} ({len(first.changes)} of {plural}): {said}."
        others = [_code(g.name, markdown) for g in picked[1:]]
        return text + (f" Also {_listed(others, rest)}." if others or rest else "")
    said = _and([phrase(g, markdown) for g in picked] + ([_more(rest)] if rest else []))
    return f"{plural[0].upper()}{plural[1:]}: {said}."


def _people(sessions: Iterable[Session]) -> str:
    people = sorted({s.who.name for s in sessions if s.kind == "person"})
    agents = sorted({s.who.name for s in sessions if s.who.agent})
    said = [f"{len(people)} {'person' if len(people) == 1 else 'people'}"] if people else []
    return _and(said + agents)


def release_notes(
    changes: Sequence[Change],
    sessions: Sequence[Session],
    everything: Sequence[Change],
    markdown: bool = False,
) -> str:
    """A release's notes to start from: one line a chosen group, then the counts ("4 sessions, 31 changes by
    2 people and Claude Opus 5.5")."""
    groups = ready(changes, everything)
    if not groups:
        return ""
    picked = chosen(groups, RELEASE_GROUPS)
    rest = [g for g in groups if g not in picked]
    lines = []
    for g in picked:
        n = len(g.changes)
        terms = f" ({', '.join(_code(t, markdown) for t in g.terms[:2])})" if g.terms else ""
        lines.append(f"- {phrase(g, markdown)}{terms}, {n} change{'' if n == 1 else 's'}")
    if rest:
        lines.append(f"- And {_more(rest)}")
    ids = {c.session for c in changes}
    mine = [s for s in sessions if s.id in ids]
    who = _people(mine)
    count = f"{len(mine)} session{'' if len(mine) == 1 else 's'}, {len(changes)} change" + (
        "" if len(changes) == 1 else "s"
    )
    lines.append(count + (f" by {who}" if who else ""))
    return "\n".join(lines)


def one_line(notes: str, most: int = 2000) -> str:
    """Notes as one line (a release's notes are one line): the lines joined by semicolons."""
    text = "; ".join(line.removeprefix("- ").strip() for line in notes.splitlines() if line.strip())
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def facts(changes: Sequence[Change]) -> dict[str, Any]:
    """A few counts the page shows beside a summary."""
    return {
        "changes": len(changes),
        "files": len({c.target for c in changes if c.kind == "file"}),
        "added": sum(c.added for c in changes),
        "removed": sum(c.removed for c in changes),
    }
