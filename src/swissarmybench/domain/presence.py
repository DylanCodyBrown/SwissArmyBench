"""Who is in a project now (the owner, 2026-11-28: "I need something else for real time collaborations" /
"Feel like none of this is lightweight enough to work"): one small file per open app, no server, no account.

  the file     .sab/presence/<user>-<computer>.json, written every 30 seconds while the app has the project
               open, removed when it closes: the name (profile.json's, else the system's), the computer, when,
               what is open (the page and a file's path inside the project: names only) and the files saved in
               the last two minutes (so a teammate's "Sam saved orders.sql" can say who). Git-ignored
  fresh        a file written within 90 seconds is someone here; an older one is ignored, and one older than
               ten minutes removed by whoever looks next
  the words  "Sam is in this project: orders.sql"; "Sam and Ana are in this project"; "Sam, Ana and 2 others"

Pure rules: no I/O, no clock (the time is passed in, as seconds since the epoch).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

FOLDER: str = ".sab/presence"
EVERY: float = 30.0  # seconds between writes
FRESH: float = 90.0  # a file this new is someone here
STALE: float = 600.0  # a file this old is cleaned up
SAVED_FOR: float = 120.0  # a save is told about this long
MOST_SAVED: int = 20
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class Here:
    name: str
    computer: str
    at: float
    page: str = ""
    file: str = ""
    saved: tuple[tuple[str, float], ...] = field(default_factory=tuple)

    def to_json(self, now: float) -> dict[str, Any]:
        return {
            "name": self.name,
            "computer": self.computer,
            "page": self.page,
            "file": self.file,
            "seconds_ago": max(0, int(now - self.at)),
        }


def file_name(name: str, computer: str) -> str:
    """<user>-<computer>.json, letters, digits, '.', '-' and '_' only."""
    user = _SAFE.sub("-", name).strip(".-")[:40] or "someone"
    host = _SAFE.sub("-", computer).strip(".-")[:40] or "computer"
    return f"{user}-{host}.json"


def record(
    name: str, computer: str, at: float, page: str, file: str, saved: Iterable[tuple[str, float]]
) -> str:
    """The file's text (sorted keys, one line)."""
    recent = sorted(((p, t) for p, t in saved if at - t <= SAVED_FOR), key=lambda s: -s[1])[:MOST_SAVED]
    data = {
        "name": name[:80],
        "computer": computer[:80],
        "at": round(at, 3),
        "page": page[:80],
        "file": file[:300],
        "saved": [{"path": p[:300], "at": round(t, 3)} for p, t in recent],
    }
    return json.dumps(data, sort_keys=True) + "\n"


def read(text: str | None) -> Here | None:
    if text is None:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("at"), int | float) or not data.get("name"):
        return None
    raw = data.get("saved")
    saved: list[Any] = raw if isinstance(raw, list) else []
    return Here(
        name=str(data["name"])[:80],
        computer=str(data.get("computer") or "")[:80],
        at=float(data["at"]),
        page=str(data.get("page") or "")[:80],
        file=str(data.get("file") or "")[:300],
        saved=tuple(
            (str(s["path"]), float(s["at"]))
            for s in saved
            if isinstance(s, dict) and isinstance(s.get("path"), str) and isinstance(s.get("at"), int | float)
        ),
    )


def fresh(found: Mapping[str, Here | None], own: str, now: float) -> list[Here]:
    """The others here now (their file within 90 seconds; never this app's own), by name."""
    return sorted(
        (h for name, h in found.items() if h and name != own and now - h.at <= FRESH),
        key=lambda h: (h.name.casefold(), h.computer.casefold()),
    )


def stale(found: Mapping[str, Here | None], now: float) -> list[str]:
    """The files to clean up: older than ten minutes, or not readable as ours."""
    return sorted(name for name, h in found.items() if h is None or now - h.at > STALE)


def saved_by(others: Iterable[Here], path: str, now: float) -> str | None:
    """Who saved this file (a path inside the project) within the last two minutes, else None."""
    best: tuple[float, str] | None = None
    for h in others:
        for p, t in h.saved:
            if p == path and now - t <= SAVED_FOR and (best is None or t > best[0]):
                best = (t, h.name)
    return best[1] if best else None


def words(others: list[Here]) -> str | None:
    if not others:
        return None
    names = list(dict.fromkeys(h.name for h in others))
    if len(names) == 1:
        file = next((h.file for h in others if h.file), "")
        tail = f": {file.rsplit('/', 1)[-1]}" if file else ""
        return f"{names[0]} is in this project{tail}"
    if len(names) == 2:
        return f"{names[0]} and {names[1]} are in this project"
    rest = len(names) - 2
    return f"{names[0]}, {names[1]} and {rest} other{'' if rest == 1 else 's'} are in this project"


def inside(path: str, project: str) -> str:
    """A file's path as presence names it: inside the project, relative with slashes; else its name only."""
    p, top = path.replace("\\", "/"), project.replace("\\", "/").rstrip("/")
    if p.casefold().startswith(top.casefold() + "/"):
        return p[len(top) + 1 :]
    return p.rsplit("/", 1)[-1]
