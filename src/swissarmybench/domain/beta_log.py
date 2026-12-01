"""The beta log's rules: what an event may hold, and the redaction that keeps the user's data out of it
(the owner, 2026-11-15: "a log that I can dump back to you that doesn't expose data but lets you have
enough info to fix issues the server runs into").

An event is one JSON line: server errors (their stack as file:line and function names), slow requests
(the route's pattern and the time), the app's child processes (kernels, Streamlit, blades, catalogs:
starts, ends, crashes, exit codes), page errors, the beta notes, and the app's version, OS and Python.

Never in it: cell values or rows, SQL or code, secrets, tokens, environment values, file contents, and
the user's names in paths (the home folder is `~`, a path's folders and file name hidden). Table and
column names are aliased (`table#1`, `col#3`), the mapping kept in memory only. Exception messages
are redacted: quoted text, long numbers, e-mail addresses, key=value secrets and long tokens become
the HIDDEN mark; a SQL echo (DuckDB's `LINE 1: ...`) is dropped.

Beta mode is one switch for the log and the notes together. BETA_MODE_DEFAULT is the default for a
server with no saved choice and no SWISSARMYBENCH_BETA: on for the 0.0.1 beta; the release after the
beta flips this one constant (docs/ideas.md, "Beta mode").

Pure rules: the caller gives the clock, the home folder and the secrets.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

# The default when nothing is saved and no environment variable says otherwise. ONE line to flip.
BETA_MODE_DEFAULT: bool = True

HIDDEN = "\u2039\u2026\u203a"  # a small "hidden" mark: single angle quotes around an ellipsis
# The kinds of event, in the order the guide lists them.
KINDS: tuple[str, ...] = (
    "start", "stop", "error", "refused", "slow", "process", "page", "note", "dropped",
    # 2026-12-01 (the owner: "several crashes and reloads that were not captured"; "more comprehensive
    # logging and even from the MCP server"): the run before that ended badly, the loop held, every request
    # in a summary, the live sockets, the windows, the agent's approvals, a failure the user was told of, the
    # desktop app's own lines and the MCP server's (their own files beside these: desktop-*, mcp-*).
    "crash", "lag", "requests", "socket", "window", "approval", "notice", "desktop", "mcp", "file",
)  # fmt: skip
PROCESS_KINDS: tuple[str, ...] = (
    "kernel", "streamlit", "blade", "catalog", "server", "install", "api", "dialog", "tool", "language",
)  # fmt: skip
PROCESS_EVENTS: tuple[str, ...] = (
    "start",
    "end",
    "crash",
    "failed",
    "restart",
    "timeout",
    "cancelled",
    "interrupt",
)

MAX_MESSAGE_CHARS = 600
MAX_FRAMES = 40
MAX_NOTE_CHARS = 4000
MAX_ACTIONS = 20
# Events a minute past which the log drops them (and says how many it dropped). Notes are never dropped.
EVENTS_PER_MINUTE = 600


class BetaError(ValueError):
    """A note or a page error that is not in the shape the page sends."""


# ===== names: aliased, the mapping in memory only =====


@dataclass
class Aliases:
    """Each table and column name the app knows, as a short stable alias."""

    _by_kind: dict[str, dict[str, str]] = field(default_factory=dict)
    _plain: dict[str, str] = field(default_factory=dict)  # a name that is one word, by its case fold
    _other: list[tuple[str, str]] = field(default_factory=list)  # names with spaces or signs, longest first

    PREFIX: ClassVar[dict[str, str]] = {"table": "table", "column": "col", "source": "source"}

    def alias(self, kind: str, name: str) -> str:
        names = self._by_kind.setdefault(kind, {})
        key = name.casefold()
        if key not in names:
            names[key] = f"{self.PREFIX[kind]}#{len(names) + 1}"
            self._index(name, names[key])
        return names[key]

    def learn(self, names: Mapping[str, Iterable[str]]) -> None:
        """Every name the app holds now, by kind ("table", "column", "source"). Tables first, so a name
        that is a table and a column reads as the table."""
        for kind in ("table", "source", "column"):
            for name in names.get(kind, ()):
                if name and (kind == "table" or name.casefold() not in self._plain):
                    self.alias(kind, name)

    def _index(self, name: str, alias: str) -> None:
        if re.fullmatch(r"\w+", name):
            self._plain.setdefault(name.casefold(), alias)
        elif len(name) >= 2:
            self._other.append((name, alias))
            self._other.sort(key=lambda pair: -len(pair[0]))

    def replace(self, text: str) -> str:
        """`text` with every known name as its alias (whole words only)."""
        for name, alias in self._other:
            text = re.sub(re.escape(name), alias, text, flags=re.IGNORECASE)
        if not self._plain:
            return text
        return re.sub(r"\w+", lambda m: self._plain.get(m.group(0).casefold(), m.group(0)), text)


# ===== redaction =====

_ALIAS = re.compile(r"(?:table|col|source)#\d+")
_SQL_ECHO = re.compile(r"^\s*(LINE \d+:.*|\^+\s*)$", re.MULTILINE)
_QUOTED = re.compile(
    r"'[^'\n]{0,500}'|\"[^\"\n]{0,500}\"|`[^`\n]{0,500}`|\u2018[^\u2019\n]{0,500}\u2019|\u201c[^\u201d\n]{0,500}\u201d"
)
_KEYED = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret|authorization)"
    r"(\s*[=:]\s*)([^\s,;&]+)"
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)(\s+)([A-Za-z0-9+/=._\-]{6,})")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_LONG_TOKEN = re.compile(
    r"(?<![\w#])(?=[A-Za-z0-9+/_\-]*\d)(?=[A-Za-z0-9+/_\-]*[A-Za-z])[A-Za-z0-9+/_\-]{24,}={0,2}"
)
_NUMBER = re.compile(r"(?<![\w#])[-+]?\d[\d,._]*\d(?![\w])")
# A file's name on its own (a notebook's tab, "acme_q3.csv"): the user's word, its kind kept.
_FILE_NAME = re.compile(
    r"(?<![\w/\\.\-])[\w\-.]{0,80}?[\w\-]\.(ipynb|py|csv|tsv|xlsx|xlsm|xls|parquet|json|zip|sql|txt|dax|pbix)(?![\w])",
    re.IGNORECASE,
)
_WINDOWS_PATH = re.compile(r"(?<![\w])[A-Za-z]:[\\/][^\s'\"<>|*?]*")
_UNIX_PATH = re.compile(r"(?<![\w:/.~])(~/|/)(?:[^\s'\"<>/]+/)*[^\s'\"<>/]*")


def _digits(text: str) -> int:
    return sum(ch.isdigit() for ch in text)


def mask_path(path: str) -> str:
    """A path's folders and file name as HIDDEN, its extension kept (`~/<hidden>/<hidden>.csv`). The
    home folder is already `~` by then."""
    parts = re.split(r"[\\/]", path)
    shown = []
    for i, part in enumerate(parts):
        if part in ("", "~") or (i == 0 and re.fullmatch(r"[A-Za-z]:", part)):
            shown.append(part)
            continue
        stem, dot, ext = part.rpartition(".")
        shown.append(f"{HIDDEN}.{ext}" if dot and stem and re.fullmatch(r"[A-Za-z0-9]{1,8}", ext) else HIDDEN)
    return "/".join(shown)


def _home_forms(home: str) -> list[str]:
    if not home or len(home) < 3:
        return []
    forms = {home, home.replace("\\", "/"), home.replace("/", "\\")}
    return sorted(forms, key=len, reverse=True)


def redact(text: str, aliases: Aliases | None = None, home: str = "", secrets: Iterable[str] = ()) -> str:
    """A message with nothing of the user's left in it, at most MAX_MESSAGE_CHARS long."""
    text = str(text)[: MAX_MESSAGE_CHARS * 4]
    for secret in sorted({s for s in secrets if s and len(s) >= 6}, key=len, reverse=True):
        text = text.replace(secret, HIDDEN)
    for form in _home_forms(home):
        text = re.sub(re.escape(form), "~", text, flags=re.IGNORECASE)
    text = _SQL_ECHO.sub("", text)
    if aliases is not None:
        text = aliases.replace(text)
    text = _KEYED.sub(lambda m: f"{m.group(1)}{m.group(2)}{HIDDEN}", text)
    text = _BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}{HIDDEN}", text)

    def quoted(match: re.Match[str]) -> str:
        inner = match.group(0)[1:-1]
        return match.group(0) if _ALIAS.fullmatch(inner) else match.group(0)[0] + HIDDEN + match.group(0)[-1]

    text = _QUOTED.sub(quoted, text)
    text = _WINDOWS_PATH.sub(lambda m: mask_path(m.group(0)), text)
    text = _UNIX_PATH.sub(
        lambda m: (
            mask_path(m.group(0)) if m.group(0).count("/") >= 2 or m.group(0).startswith("~/") else m.group(0)
        ),
        text,
    )
    text = _FILE_NAME.sub(lambda m: f"{HIDDEN}.{m.group(1)}", text)
    text = _EMAIL.sub(HIDDEN, text)
    text = _LONG_TOKEN.sub(HIDDEN, text)
    text = _NUMBER.sub(lambda m: HIDDEN if _digits(m.group(0)) >= 5 else m.group(0), text)
    text = re.sub(r"\n{2,}", "\n", text).strip()
    return text[:MAX_MESSAGE_CHARS] + ("…" if len(text) > MAX_MESSAGE_CHARS else "")


def label(text: Any, aliases: Aliases | None, limit: int = 80) -> str:
    """A short piece of the page's own text (a button's words, a tab's name), redacted, on one line."""
    if not isinstance(text, str):
        return ""
    one = " ".join(text.split())[: limit * 2]
    return redact(one, aliases)[:limit]


# ===== stacks =====


def frame(filename: str, line: int | None, function: str) -> str:
    """One server frame as `swissarmybench/services/grids.py:120 in rows`: the app's files from its
    package, a library's from its own folder, the standard library's as `python/...`, anything else
    (the user's own file) as HIDDEN with its extension."""
    path = filename.replace("\\", "/")
    for marker in ("/site-packages/", "/dist-packages/"):
        if marker in path:
            path = path.split(marker, 1)[1]
            break
    else:
        if "/swissarmybench/" in path:
            path = "swissarmybench/" + path.rsplit("/swissarmybench/", 1)[1]
        elif re.search(r"/lib/python3[\d.]*/", path):
            path = "python/" + re.split(r"/lib/python3[\d.]*/", path, maxsplit=1)[1]
        elif re.search(r"/Lib/", path):
            path = "python/" + path.split("/Lib/", 1)[1]
        elif path.startswith("<"):
            path = path[:40]
        else:
            path = mask_path(path.rsplit("/", 1)[-1])
    name = re.sub(r"[^\w<>.]", "", function)[:60]
    return f"{path}:{line or 0} in {name}"


def frames(entries: Iterable[tuple[str, int | None, str]]) -> list[str]:
    """A traceback's frames (file, line, function), innermost last, at most MAX_FRAMES (the last ones)."""
    shown = [frame(file, line, function) for file, line, function in entries]
    return shown[-MAX_FRAMES:]


_CHROME_FRAME = re.compile(
    r"^\s*at (?:(?P<fn>[^(]+?) \()?(?P<url>[^()\s]+?):(?P<line>\d+):(?P<col>\d+)\)?\s*$"
)
_FIREFOX_FRAME = re.compile(r"^\s*(?P<fn>[^@]*)@(?P<url>\S+?):(?P<line>\d+):(?P<col>\d+)\s*$")


def page_frames(stack: Any) -> list[str]:
    """A page error's stack as `fn @ /blazor/js/agGrid.js:1:2345` lines: only frames in the app's own
    files (by their path on this server, no host, no query); a line that is not a frame is dropped."""
    if not isinstance(stack, str):
        return []
    shown: list[str] = []
    for line in stack.splitlines()[:80]:
        found = _CHROME_FRAME.match(line) or _FIREFOX_FRAME.match(line)
        if not found:
            continue
        url = re.sub(r"^[a-z]+://[^/]+", "", found.group("url")).split("?", 1)[0].split("#", 1)[0]
        if not re.fullmatch(r"/blazor/[\w./\-]+\.js", url):
            url = HIDDEN
        fn = re.sub(r"[^\w$.<> ]", "", (found.group("fn") or "").strip())[:60] or "?"
        shown.append(f"{fn} @ {url}:{found.group('line')}:{found.group('col')}")
    return shown[:MAX_FRAMES]


# ===== events =====

_SLUG = re.compile(r"[^\w.\-]")


def slug(value: Any, limit: int = 40) -> str:
    return _SLUG.sub("", value)[:limit] if isinstance(value, str) else ""


def page_error(body: Any, aliases: Aliases | None, home: str = "") -> dict[str, Any]:
    """A page's error as the page sends it ({message, stack, page, window, kind}), redacted."""
    if not isinstance(body, dict) or not isinstance(body.get("message"), str):
        raise BetaError('Send {"message": "...", "stack": "...", "page": "grid"}.')
    return {
        "kind": "page",
        "page": slug(body.get("page")),
        "window": slug(body.get("window")),
        "what": "rejection" if body.get("kind") == "rejection" else "error",
        "message": redact(body["message"], aliases, home),
        "frames": page_frames(body.get("stack")),
    }


def _box(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    return {k: int(v) for k, v in value.items() if k in ("x", "y", "w", "h") and isinstance(v, int | float)}


def _css_path(value: Any, aliases: Aliases | None) -> str:
    """The element's path through the app's own ids and classes (`div.ribbon > button.btn`), redacted
    like a message, then only the signs a CSS path uses."""
    if not isinstance(value, str):
        return ""
    kept = redact(" ".join(value.split())[:600], aliases)
    return re.sub(rf"[^\w#.\->: \[\]=\"{HIDDEN}]", "", kept)[:400]


# Where the page shows the user's data: an element there never has its words or its name kept, whatever
# the page sent (the page sends none; this is the server's own guard).
DATA_ROLES = frozenset({"gridcell", "cell", "row", "textbox", "searchbox", "combobox", "document", "log"})
DATA_PLACES = ("ag-cell", "ag-row", "wb-output", "monaco", "value-viewer", "sab-card-body", "wb-err")


def element(value: Any, aliases: Aliases | None) -> dict[str, Any]:
    """The picked element's description: role, name (aria-label or title), its words (a button's, a
    tab's; never a cell's), its CSS path through the app's ids and classes, and its box."""
    if not isinstance(value, dict):
        return {}
    role, path = slug(value.get("role"), 30), _css_path(value.get("path"), aliases)
    data = role in DATA_ROLES or any(place in path for place in DATA_PLACES)
    shown = {
        "tag": slug(value.get("tag"), 20),
        "role": role,
        "name": "" if data else label(value.get("name"), aliases),
        "text": "" if data else label(value.get("text"), aliases),
        "path": path,
        "box": _box(value.get("box")),
    }
    return {k: v for k, v in shown.items() if v}


def note(body: Any, aliases: Aliases | None) -> dict[str, Any]:
    """A note as the page sends it. The note's own words are kept as the user typed them; everything the
    page worked out (the element, the actions) is redacted."""
    if not isinstance(body, dict):
        raise BetaError('Send {"text": "what is wrong", "element": {...}}.')
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise BetaError("Say what is wrong in the note.")
    if len(text) > MAX_NOTE_CHARS:
        raise BetaError(f"A note is at most {MAX_NOTE_CHARS:,} characters.")

    def listed(key: str, most: int, limit: int) -> list[str]:
        items = body.get(key)
        return [
            shown
            for item in (items if isinstance(items, list) else [])[:most]
            if (shown := label(item, aliases, limit))
        ]

    return {
        "kind": "note",
        "text": text.strip(),
        "page": slug(body.get("page")),
        "window": slug(body.get("window")),
        "element": element(body.get("element"), aliases),
        "tabs": listed("tabs", 40, 40),
        "actions": listed("actions", MAX_ACTIONS, 80),
        "page_errors": [
            e
            for e in (body.get("page_errors") or [])[:10]
            if isinstance(e, str) and re.fullmatch(r"e[0-9a-f]{6,16}", e)
        ],
        "viewport": _box(body.get("viewport")),
    }


def process(
    kind: str,
    event: str,
    code: int | None = None,
    seconds: float | None = None,
    reason: str = "",
    aliases: Aliases | None = None,
    home: str = "",
) -> dict[str, Any]:
    """A child process's start, end, crash, failed start, restart or timeout."""
    entry: dict[str, Any] = {
        "kind": "process",
        "process": kind if kind in PROCESS_KINDS else "other",
        "event": event if event in PROCESS_EVENTS else "end",
    }
    if code is not None:
        entry["exit_code"] = int(code)
    if seconds is not None:
        entry["seconds"] = round(float(seconds), 3)
    if reason:
        entry["reason"] = redact(reason, aliases, home)
    return entry


# ===== the app's own life (2026-12-01) =====

# What a page sends of its own (POST /beta/page-events): each `what` and the fields it may carry. Anything
# else
# a page sends is dropped here: the page's words are never trusted to be redacted.
PAGE_WHATS: dict[str, tuple[str, ...]] = {
    "error": ("message", "stack"),
    "rejection": ("message", "stack"),
    "dotnet": ("message", "stack", "category"),
    "error-ui": ("message",),
    "reload": ("asked",),
    "navigation": ("from", "to", "ms"),
    "socket": ("event", "seconds", "code", "tries"),
    "timing": ("action", "first_ms", "settled_ms"),
    "window": ("event",),
    "boot": ("ms", "wasm_ms"),
    "longtask": ("ms", "action"),
}
MAX_PAGE_EVENTS = 100
_PAGE_EVENT_WORDS = re.compile(r"[^\w .:/\-#>]")
_FAULT_FRAME = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+) in (?P<fn>\S+)')


def page_events(body: Any, aliases: Aliases | None, home: str = "") -> list[dict[str, Any]]:
    """A page's events as it sends them ({"events": [{what, page, window, at, ...}]}, queued in its storage
    and sent after a reload too): each kept only in its own shape, its words redacted, its numbers numbers."""
    if not isinstance(body, dict) or not isinstance(body.get("events"), list):
        raise BetaError('Send {"events": [{"what": "error", "page": "tables", ...}]}.')
    shown: list[dict[str, Any]] = []
    for raw in body["events"][:MAX_PAGE_EVENTS]:
        if not isinstance(raw, dict) or raw.get("what") not in PAGE_WHATS:
            continue
        what = str(raw["what"])
        entry: dict[str, Any] = {"kind": "page", "what": what, "page": slug(raw.get("page"))}
        if slug(raw.get("window")):
            entry["window"] = slug(raw.get("window"))
        if isinstance(raw.get("at"), str) and re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+Z?", raw["at"]):
            entry["at"] = raw["at"]  # when the page saw it (an event sent after a reload is older)
        for key in PAGE_WHATS[what]:
            value = raw.get(key)
            if value is None:
                continue
            if key == "stack":
                entry["frames"] = page_frames(value)
            elif key == "message":
                entry["message"] = redact(str(value), aliases, home)
            elif key in ("ms", "wasm_ms", "first_ms", "settled_ms", "seconds", "code", "tries"):
                if isinstance(value, int | float) and not isinstance(value, bool):
                    entry[key] = round(float(value), 1) if key == "seconds" else int(value)
            elif key == "asked":
                entry[key] = value is True
            elif key in ("from", "to"):
                entry[key] = slug(value)
            else:  # event, category, action: the page's own words for what happened, never the user's
                entry[key] = label(_PAGE_EVENT_WORDS.sub("", str(value)), aliases, 80)
        shown.append(entry)
    return shown


def lag(
    milliseconds: float, entries: Iterable[tuple[str, int | None, str]], during: Iterable[str]
) -> dict[str, Any]:
    """The event loop held past the mark: how long, what it was running (frames, innermost last) and which
    requests were waiting on it (their routes' patterns)."""
    return {
        "kind": "lag",
        "ms": round(milliseconds),
        "frames": frames(entries)[-15:],
        "during": [slug(r, 80) if not r.startswith("/") else r[:80] for r in during][:10],
    }


def fault_frames(text: str) -> list[str]:
    """Python's faulthandler output (`File "...", line 12 in name`) as the log's frames, innermost last (the
    first thread it lists is the one that crashed)."""
    first: list[str] = []
    for line in text.splitlines():
        if line.startswith(("Thread ", "Current thread ")) and first:
            break
        found = _FAULT_FRAME.match(line)
        if found:
            first.append(frame(found.group("file"), int(found.group("line")), found.group("fn")))
    return list(reversed(first))[-MAX_FRAMES:]


def last_run(
    running: dict[str, Any] | None, fault: str, now: float, aliases: Aliases | None = None, home: str = ""
) -> dict[str, Any] | None:
    """The run before this one, read at start: None when it stopped cleanly. Else a crash event: Python's
    own fatal error (`fatal`, its first line and frames) or an end with no clean stop (`unclean`: killed, the
    power, a crash below Python), its version and how long it ran."""
    if not running and not fault.strip():
        return None
    running = running or {}
    entry: dict[str, Any] = {"kind": "crash", "what": "fatal" if fault.strip() else "unclean"}
    if isinstance(running.get("version"), str):
        entry["version"] = running["version"][:40]
    for key in ("process",):
        if isinstance(running.get(key), str):
            entry[key] = slug(running[key])
    started = running.get("started")
    if isinstance(started, int | float):
        entry["ran_seconds"] = round(max(0.0, now - float(started)), 1)
    if fault.strip():
        head = next((line for line in fault.splitlines() if line.strip()), "")
        entry["error"] = redact(head, aliases, home)
        entry["frames"] = fault_frames(fault)
    return entry


def requests_summary(seconds: float, counted: Mapping[str, list[float]]) -> dict[str, Any]:
    """Every request of a span in one line: "GET /grids/{grid_id}/rows 200" -> [count, total ms, worst ms]."""
    return {
        "kind": "requests",
        "seconds": round(seconds),
        "count": int(sum(v[0] for v in counted.values())),
        "routes": {k: [int(v[0]), round(v[1]), round(v[2])] for k, v in sorted(counted.items())},
    }


def socket_event(
    event: str, window: str, seconds: float | None = None, code: int | None = None
) -> dict[str, Any]:
    """A live socket of a window: open, close (how long it lived, its close code)."""
    entry: dict[str, Any] = {"kind": "socket", "event": slug(event, 20), "window": slug(window) or "page"}
    if seconds is not None:
        entry["seconds"] = round(seconds, 1)
    if code is not None:
        entry["code"] = int(code)
    return entry


def approval(action: str, who: str, seconds: float, answer: str) -> dict[str, Any]:
    """An Allow the agent waited on: what for (the action's word), how long, and the answer."""
    return {
        "kind": "approval",
        "action": slug(action, 60),
        "who": slug(who, 20),
        "seconds": round(seconds, 1),
        "answer": slug(answer, 20),
    }


def notice(kind: str, words: Any, aliases: Aliases | None = None, home: str = "") -> dict[str, Any]:
    """A notice that told the user something failed: its type, its words redacted."""
    return {"kind": "notice", "type": slug(kind, 60), "message": redact(str(words), aliases, home)}


def parse_switch(value: str) -> bool | None:
    """SWISSARMYBENCH_BETA as set: 1/true/on/yes, 0/false/off/no; anything else (or unset) is None."""
    word = value.strip().casefold()
    if word in ("1", "true", "on", "yes"):
        return True
    if word in ("0", "false", "off", "no"):
        return False
    return None


def is_on(variable: str, saved: bool | None) -> bool:
    """Beta mode: the environment variable wins, then what the user saved, then the default."""
    forced = parse_switch(variable)
    if forced is not None:
        return forced
    return BETA_MODE_DEFAULT if saved is None else saved


def error_event(
    error: BaseException, where: str, aliases: Aliases | None = None, home: str = ""
) -> dict[str, Any]:
    """An exception nobody expected, outside a request (the desktop app's, the MCP server's)."""
    import traceback

    return {
        "kind": "error",
        "where": slug(where, 20),
        "type": type(error).__name__,
        "message": redact(str(error), aliases, home),
        "frames": frames((f.filename, f.lineno, f.name) for f in traceback.extract_tb(error.__traceback__)),
    }


# ===== the MCP server's own lines (its own file: logs/mcp-*.jsonl) =====

SLOW_CALL_MS = 2000
_STATUS = re.compile(r"^(\d{3}): ")


def call_outcome(words: str) -> tuple[str, str]:
    """A failed tool call's outcome from the client's one sentence: unreachable (no app, or the connection
    refused), timeout, refused (a 4xx, its status the type; 401 and 403 the token or the user's), error
    (a 5xx, or the command's own refusal before the app was asked: `bad call`)."""
    if "isn't running" in words or "closed the event connection" in words:
        return "unreachable", "not running"
    if "did not answer within" in words:
        return "timeout", "timeout"
    found = _STATUS.match(words)
    if found:
        status = int(found.group(1))
        return ("refused" if status < 500 else "error"), f"status {status}"
    return "refused", "bad call"


def tool_call(
    tool: str,
    milliseconds: float,
    outcome: str,
    args: Iterable[str],
    kind: str = "",
    words: str = "",
    home: str = "",
) -> dict[str, Any]:
    """One tool call of the agent's: its name, how long, its outcome, its arguments' NAMES only; a refusal's
    or an error's type and its first sentence, redacted."""
    entry: dict[str, Any] = {
        "kind": "mcp",
        "event": "call",
        "tool": slug(tool, 60),
        "ms": round(milliseconds),
        "outcome": slug(outcome, 20),
        "args": sorted(slug(a, 40) for a in args)[:20],
    }
    if milliseconds >= SLOW_CALL_MS:
        entry["slow"] = True
    if kind:
        entry["type"] = kind[:40]
    # The app's own refusal is in the server's log already, its names as aliases (this process knows none):
    # here
    # only its status. The client's own sentences (not running, a timeout, a call it refused) are kept.
    if words and not kind.startswith("status"):
        first = _STATUS.sub("", words).split(". ")[0]
        entry["message"] = redact(first, None, home)
    return entry


# ===== reading it back =====


def since_seconds(value: Any) -> float | None:
    """A look-back as the agent gives it: "90m", "2h", "3d", "45s" (None: everything)."""
    if value in (None, ""):
        return None
    found = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smhd]?)\s*", str(value))
    if not found:
        raise BetaError('since is a look-back like "30m", "2h" or "7d".')
    return float(found.group(1)) * {"": 60, "s": 1, "m": 60, "h": 3600, "d": 86400}[found.group(2)]


def kinds_of(value: Any) -> set[str] | None:
    """Kinds as the agent gives them: "error,page" or ["note"] (None: every kind)."""
    if value in (None, "", []):
        return None
    listed = value.split(",") if isinstance(value, str) else value if isinstance(value, list) else []
    chosen = {str(k).strip() for k in listed if str(k).strip()}
    unknown = sorted(chosen - set(KINDS))
    if unknown:
        raise BetaError(f"No event kind {unknown[0]!r}. The kinds: {', '.join(KINDS)}.")
    return chosen


@dataclass
class RateCap:
    """At most `per_minute` events in any minute; past that they are counted, not written."""

    per_minute: int = EVENTS_PER_MINUTE
    _window: float = 0.0
    _count: int = 0
    dropped: int = 0

    def allow(self, now: float) -> bool:
        if now - self._window >= 60:
            self._window, self._count = now, 0
        if self._count >= self.per_minute:
            self.dropped += 1
            return False
        self._count += 1
        return True

    def take_dropped(self) -> int:
        dropped, self.dropped = self.dropped, 0
        return dropped
