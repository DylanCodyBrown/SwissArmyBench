"""The history's one search box (the owner, 2026-12-02: "A semantic search keyword hybrid would be the power
move. For each project as the top level of course"; asked, "Small local model" and "This project only").

Two halves, each a ranked list of the open project's changes, fused by reciprocal rank fusion:

  words     BM25 over each change's text: its description, its difference, its file, its comments, its
            session's names (who, the agent's model name, the session's name or purpose) and its release.
            Written here (DuckDB's fts extension is a download, and the app's DuckDB loads nothing from the
            network); a word is split at its underscores and its case too ("vat_rate" is vat, rate, vat_rate)
  meaning   each record's text embedded by a small static model (services/history.py asks the adapter): a
            change's description and the first lines of its difference, a comment, a session's name and
            purpose, a release's notes; a change's score is the best of its own and of what is about it
  fused     score = sum over the halves of 1 / (K + rank); each result says whether words, meaning or both
            found it

Pure rules: no I/O, no clock.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

K = 60  # reciprocal rank fusion's constant (Cormack, Clarke and Büttcher, 2009): the one place it is set
K1, B = 1.5, 0.75  # BM25's usual two
DIFF_LINES = 40  # the first lines of a difference that go into a record's text
MEANING_FLOOR = 0.12  # a cosine below this is no match by meaning (a small static model's are low: measured)
MEANING_NEAR = 0.8  # and one below this share of the best match's is not near enough to count
MEANING_MOST = 50  # the most changes the meaning half ranks
MOST = 500  # the most results a search gives
MODES = ("hybrid", "words", "meaning")
NO_MODEL = "Searching by keywords only: the meaning model is not downloaded yet."
_WORD = re.compile(r"[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def tokens(text: str) -> list[str]:
    """Words in lower case; a snake_case or camelCase word also as its parts."""
    out: list[str] = []
    for found in _WORD.findall(text):
        whole = found.lower()
        out.append(whole)
        parts = [p for chunk in found.split("_") for p in _CAMEL.split(chunk) if p]
        if len(parts) > 1:
            out += [p.lower() for p in parts]
    return out


def first_lines(text: str, most: int = DIFF_LINES) -> str:
    """A difference's first changed and context lines, without its file headers."""
    kept = [line for line in text.splitlines() if not line.startswith(("---", "+++", "@@"))]
    return "\n".join(kept[:most])


@dataclass(frozen=True)
class Index:
    """BM25's numbers over a set of documents, by id."""

    terms: dict[str, Counter[str]]
    lengths: dict[str, int]
    frequency: Counter[str]
    average: float

    @classmethod
    def of(cls, documents: Mapping[str, str]) -> Index:
        terms = {i: Counter(tokens(text)) for i, text in documents.items()}
        lengths = {i: sum(c.values()) for i, c in terms.items()}
        frequency: Counter[str] = Counter()
        for counted in terms.values():
            frequency.update(counted.keys())
        average = (sum(lengths.values()) / len(lengths)) if lengths else 0.0
        return cls(terms, lengths, frequency, average or 1.0)

    def scores(self, query: str) -> dict[str, float]:
        """Each document's BM25 score for the query's words (only those with a score)."""
        wanted = list(dict.fromkeys(tokens(query)))
        n = len(self.terms)
        out: dict[str, float] = {}
        for word in wanted:
            df = self.frequency.get(word, 0)
            if not df:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for ident, counted in self.terms.items():
                tf = counted.get(word, 0)
                if tf:
                    norm = tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lengths[ident] / self.average))
                    out[ident] = out.get(ident, 0.0) + idf * norm
        return out


def ranked(scores: Mapping[str, float]) -> list[str]:
    """Ids by score, highest first (an id breaks a tie, so the order is always the same)."""
    return [i for i, _ in sorted(scores.items(), key=lambda item: (-item[1], item[0]))]


def fuse(*lists: Sequence[str], k: int = K) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: each id's sum of 1 / (k + its rank) over the lists, highest first."""
    total: dict[str, float] = {}
    for one in lists:
        for rank, ident in enumerate(one, start=1):
            total[ident] = total.get(ident, 0.0) + 1.0 / (k + rank)
    return sorted(total.items(), key=lambda item: (-item[1], item[0]))


def best_of(
    change_ids: Iterable[str], about: Mapping[str, Sequence[str]], scores: Mapping[str, float]
) -> dict[str, float]:
    """A change's meaning score: the best of its own record's and of the records about it (its comments, its
    session, its release), each record's score by its own id."""
    out: dict[str, float] = {}
    for ident in change_ids:
        found = [scores[r] for r in (ident, *about.get(ident, ())) if r in scores]
        if found:
            out[ident] = max(found)
    best = max(out.values(), default=0.0)
    return {i: v for i, v in out.items() if v >= max(MEANING_FLOOR, MEANING_NEAR * best)}


def matched(ident: str, words: Iterable[str], meaning: Iterable[str]) -> str:
    """How a result was found: words, meaning or both."""
    by_words, by_meaning = ident in set(words), ident in set(meaning)
    return "both" if by_words and by_meaning else "words" if by_words else "meaning"


def check_mode(raw: object) -> str:
    said = str(raw or "hybrid").strip().lower()
    if said not in MODES:
        raise ValueError(f"mode is one of {', '.join(MODES)}.")
    return said
