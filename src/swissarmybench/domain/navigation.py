"""Getting around (the owner, 2026-11-16: "there is no navigation in the app to get back to the home page or
go back anywhere"): the places an agent can send a window to, as `app_navigate` names them.

The rail (the Blazor shell's Layout/Rail.razor) names the areas, the same from every window; each is a
page (the owner, 2026-11-16: "clicking the rail should land on a page not open a form"). The pages keep
their views in their addresses (under /blazor/): a connection's detail and its forms, a blade's tab on the
Scripts page, the Workbench's landing page for a kind. The agent moves them as the user does:
Home (the mark), Back and Forward (the browser's own), or a named view where the page has one.
Pure rules, no I/O: a request read into the notice the window acts on.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

# The windows that move: the home page (/workspace), the Notebooks and Scripts pages. "catalog", the old
# blades page's (it went 2026-11-21: the Scripts page's Blades pane), is read as "scripts" for one release.
WINDOWS: tuple[str, ...] = ("home", "catalog", "workbench", "notebooks", "scripts")
OLD_WINDOWS: dict[str, str] = {"catalog": "scripts"}
# The Notebooks and Scripts pages are two Workbench windows (the owner, 2026-11-21: "notebooks and scripts
# should not reuse the same page"); "workbench" is either, the one the user was last in.
CODE_WINDOWS: tuple[str, ...] = ("notebooks", "scripts")

# The rail's areas (the owner, 2026-11-16: "this app needs a navigation pane somehow"; a slim icon
# rail down the left of every page and window), in its order: each is a place from every window, as a
# rail click goes there (Layout/Rail.razor). A window that does not show the area brings forward the one
# that does (the home window for the Tables page and the ERD; the Workbench for notebooks,
# scripts and apps, each its kind's mode; the blades page). Tables (Grids until 2026-11-23) is the open
# tables as tabs, only the tables; projects (the mark, the rail's first item: the owner, 2026-11-18) is the
# Projects page over the home page (the Project Explorer and the tour), and home goes there too.
AREAS: tuple[str, ...] = (
    "projects",
    # In the order of the work (the owner, 2026-11-17): where data comes from, getting and shaping it, web
    # data, tools, building, presenting, the log; Settings at the bottom.
    "connections",
    "apis",
    # The Environment (the owner, 2026-11-21/22): everything the project holds, in the Structures and
    # Variables places (Structures stays a place: the viewer its rows open into; variables goes here).
    "environment",
    "data",  # the one place to browse tables (the owner, 2026-11-17: "a standalone DATA rail icon")
    "erd",
    # The Workbench (the owner, 2026-12-03: "just move all the script functionality to this page for tables
    # and scripts and call it the workbench"): the Scripts page and the Tables page in one, each tab's Script
    # | Output; its area id stays "scripts", "workbench", "tables" and "grids" read as it. Blades are its pane
    # on the right (the owner, 2026-11-22: "remove blades rail icon").
    "scripts",
    "notebooks",
    "session",
    # My extensions went into Settings (2027-01-01): a built-in feature's own panel and the library's folder
    # extensions are Settings' sections; "extensions" is read as settings.
    "settings",
)
# The old names, one release (2026-11-18: the Start view is the Projects page).
SAME: dict[str, str] = {
    "start": "projects",
    "catalog": "data",  # 2026-11-21: the Data Catalog is the Catalog
    "variables": "environment",  # 2026-11-22: the settings are the Environment's Settings and secrets tab
    "grids": "scripts",  # 2026-11-23: the Grids page is the Tables page; 2026-12-03 the Workbench's tables
    "tables": "scripts",  # 2026-12-03: the Tables page is the Workbench
    "workbench": "scripts",
    "history": "session",  # 2026-12-02: the Session page is History (its area id stays session)
    "extensions": "settings",  # 2027-01-01: My extensions is Settings' Built in and Advanced sections
}
# The code areas: each may open in a Workbench window of its own (the owner's "external tab").
CODE: tuple[str, ...] = ("notebooks", "scripts")
# Every window: home (the mark), the rail's areas, the browser's Back and Forward, a connection's
# detail on the Connections page, and the forms inside Connections.
EVERYWHERE: tuple[str, ...] = (
    "home",
    *AREAS,
    "structures",  # the Structures viewer (a structure's row opens into it)
    "blades",  # no rail icon (2026-11-22): the Scripts page with its Blades pane shown
    "back",
    "forward",
    "connection:<name>",
    "add_connection",
    "add_api",
    # A new SQL file on the Scripts page (the owner, 2026-11-24: "clicking the + in grids menu jumps to the
    # scripts page with an open script"; SQL is written only there): new_sql:<connection> its header set.
    "new_sql",
)
# Each window's own views. `grid:<id>` (a table's tab) and `blade:<name>` name one. The New query page and its
# draft went 2026-11-24 (SQL is written only on the Scripts page): their words, new_query, query and
# query:<connection>, are read as new_sql (OLD_QUERY_WORDS).
OWN: dict[str, tuple[str, ...]] = {
    "home": ("grid:<id>",),
    "workbench": (),
    "notebooks": (),
    # The Workbench: a table's tab (its script on Output), a blade's tab, New blade.
    "scripts": ("grid:<id>", "blade:<name>", "new_blade"),
}
NAMED: tuple[str, ...] = ("grid", "blade", "connection")
OLD_QUERY_WORDS: tuple[str, ...] = ("new_query", "query")
MAX_NAME: int = 512


class NavigationError(ValueError):
    """A window or a place that is not one: what can be said instead."""


def places(window: str) -> tuple[str, ...]:
    """What `window` can be sent to, as the agent writes it."""
    return EVERYWHERE + OWN[OLD_WINDOWS.get(window, window)]


def extra_place(to: Any, extra: Mapping[str, str]) -> str | None:
    """A built-in feature's rail area by its id or its name in any case ("scm", "Releases", "Power BI"), as
    the page's address (x-scm): reachable always, whether the rail shows it now or not (2026-11-29)."""
    if not isinstance(to, str):
        return None
    words = to.strip().casefold()
    found = {k.casefold(): v for k, v in extra.items()}.get(words)
    return f"x-{found}" if found else None


# Places that went, each with its one sentence (the owner, 2027-01-01: "I want to make swiss army bench about
# data modeling only").
GONE_PLACES: dict[str, str] = {
    "analyze": "The Analyze page went (2027-01-01): Swiss Army Bench is for data modeling only. Compare, the "
    "Profile and the Key Finder are on each table's Output in the Workbench.",
}


def place(
    window: Any, to: Any, new_window: Any = None, extra: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """The notice for `window` to go `to`: {"window", "to"} and, for a named view, its names;
    `new_window` (notebooks, scripts, apps): in a Workbench window of its own. `extra`: the built-in features'
    rail areas (id or name -> id), each a place of the home window."""
    window = "home" if window is None else window
    if window in ("home", None) and (found := extra_place(to, extra or {})) is not None and not new_window:
        return {"window": "home", "to": found}
    if window not in WINDOWS:
        raise NavigationError(f"window is one of {', '.join(w for w in WINDOWS if w not in OLD_WINDOWS)}.")
    window = OLD_WINDOWS.get(window, window)
    if not isinstance(to, str) or not to.strip():
        raise NavigationError(f"to is where to go: {', '.join(places(window))}.")
    to = SAME.get(to.strip(), to.strip())
    if to.casefold() in GONE_PLACES:
        raise NavigationError(GONE_PLACES[to.casefold()])
    kind, _, name = to.partition(":")
    if kind in OLD_QUERY_WORDS:  # the New query page's words (2026-11-24): a new SQL file instead
        to, kind = (f"new_sql:{name}" if name else "new_sql"), "new_sql"
    wanted = kind if name or kind in NAMED else to
    allowed = {p.partition(":")[0] for p in places(window)}
    if wanted not in allowed or (kind in ("grid", "blade", "connection") and not name):
        raise NavigationError(
            f"The {window} window cannot go to {to!r}. It can go to: {', '.join(places(window))}."
        )
    if len(name) > MAX_NAME:
        raise NavigationError(f"That name is longer than {MAX_NAME} characters.")
    if new_window not in (None, False):
        if new_window is not True:
            raise NavigationError("new_window is true or false.")
        if to not in CODE:
            raise NavigationError(f"Only {', '.join(CODE)} open in a new window.")
    notice: dict[str, Any] = {"window": window, "to": kind}
    if new_window is True:
        notice["new_window"] = True
    if kind == "grid":
        notice["grid"] = name
    elif kind in ("blade", "connection") or (kind == "new_sql" and name):
        notice["name"] = name
    return notice


def said(notice: dict[str, Any]) -> str:
    """The move in the audit log's words: "home window to grid g1", never more than the names."""
    named = [str(notice[k]) for k in ("grid", "name") if k in notice]
    where = f"{notice['window']} window to {notice['to']}{' ' + '/'.join(named) if named else ''}"
    return where + (", in a new window" if notice.get("new_window") else "")


# ===== which window a page is =====
# One page of the front end moves between the rail's areas on one socket, so it says which window it is as
# it moves: {"type": "window", "kind": "notebooks"}. The kind is the page's first address word (home for
# the first page): a short plain word, anything else is not taken.
MAX_KIND: int = 32


def window_kind(said: str) -> str | None:
    """The kind a page's socket message names, or None when it is not that message (or not a plain word)."""
    if len(said) > 256:
        return None
    try:
        message = json.loads(said)
    except ValueError:
        return None
    if not isinstance(message, dict) or message.get("type") != "window":
        return None
    kind = message.get("kind")
    if not isinstance(kind, str) or not 0 < len(kind) <= MAX_KIND:
        return None
    return kind if kind.replace("-", "").replace("_", "").isalnum() and kind.isascii() else None


# ===== the rail's names (the owner, 2026-11-19) =====
# The rail shows each area's name beside its icon (a wider rail) or the icons alone. The names are on until
# the user turns them off, so a first run sees the words; the choice is this computer's (rail.json).


def rail_labels(saved: Any) -> bool:
    """Whether the rail shows its names: what rail.json kept, else on."""
    if isinstance(saved, dict) and isinstance(saved.get("labels"), bool):
        return bool(saved["labels"])
    return True


def rail_change(sent: Any) -> bool:
    """The switch as sent: {"labels": true} (the rail with its names) or {"labels": false} (icons only)."""
    if not isinstance(sent, dict) or not isinstance(sent.get("labels"), bool):
        raise NavigationError('Send {"labels": true} (the rail with its names) or {"labels": false}.')
    return bool(sent["labels"])


# ===== the front end: Blazor only =====
# The owner, 2026-11-23: "we can swap over to full Blazer do not keep both in sync in parallel".
# The app's pages are the Blazor front end's (blazor/, at /blazor/); the classic pages (web/) are gone.

HOME: str = "/blazor/"

# An old page's address (the classic pages', gone 2026-11-23), and the Blazor page that shows the same thing:
# every way in that names one, a bookmark, the desktop app, a pushed table, an agent's window, lands on the
# Blazor page. The address's own words go with it: the Blazor pages read the same ones (?path=, ?grid=...).
OLD_PAGES: dict[str, str] = {
    "/workspace": "",
    "/notebooks": "notebooks",
    "/scripts": "scripts",
    # (The Canvas's, the Widgets window's and the analyzer's went with the app builders, 2026-12-03.)
}
# The home page's ?open= layers and ?view= views, each a Blazor page (an extension's area, unnamed here,
# is the Blazor page of its own name: its panel's page).
OPEN_PAGES: dict[str, str] = {"projects": "", "data": "catalog", "variables": "environment", "scm": "x-scm"}
VIEW_PAGES: dict[str, str] = {
    "erd": "erd",
    "analyze": "analyze",  # the page went (2027-01-01): its old address says so in one line (Placeholders)
    "grids": "workbench",  # 2026-12-03: the Tables page is the Workbench
    "tables": "workbench",
    "new": "workbench",
    "start": "",
}
# The words an old page read and the Blazor page does not (said by the path now).
OLD_WORDS: frozenset[str] = frozenset({"open", "view", "kind", "classic"})


def is_old_page(path: str) -> bool:
    """An old page's address (/workspace, /g/<grid>, /notebooks...): it answers with its Blazor page."""
    return path in OLD_PAGES or (path.startswith("/g/") and len(path) > 3)


def blazor_page(path: str, query: dict[str, str]) -> tuple[str, dict[str, str]]:
    """The Blazor page for an old page's address and the words that go with it: /workspace?open=connections
    is ("connections", {}), /g/<id> is ("workbench", {"grid": <id>}), /notebooks?path=x is ("notebooks",
    {"path": "x"}). The rest of the address's words kept; ?panel= (a pop-out panel): the panel page."""
    words = {k: v for k, v in query.items() if k not in OLD_WORDS}
    if path in ("/notebooks", "/scripts") and "file" in words and "path" not in words:
        words["path"] = words.pop("file")  # the old pages' ?file= is the Blazor pages' ?path=
    if path.startswith("/g/"):
        page, words = "workbench", {"grid": path[3:]} | words
    elif path == "/workspace":
        opened, view = query.get("open", ""), query.get("view", "")
        page = OPEN_PAGES.get(opened, opened) if opened else VIEW_PAGES.get(view, "")
    else:
        page = OLD_PAGES.get(path, "")
    return ("panel" if "panel" in words else page), words
