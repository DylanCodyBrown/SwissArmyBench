"""The agent's history command: the open project's history, release -> session -> change -> comment (the
owner, 2026-12-02). The project is the top: everything here is the open project's, never another's.

Registered into cli/commands.py's REGISTRY when it imports this module. Standard library only.
"""

from __future__ import annotations

from typing import Any

from swissarmybench.cli import api
from swissarmybench.cli.api import CommandError
from swissarmybench.cli.command_kit import _q, command, opt

ACTIONS = (
    "list", "search", "release", "session", "change", "comment", "comment_edit", "comment_delete", "purpose",
    "restore", "lines",
)  # fmt: skip


@command(
    "history",
    "The open project's history: release -> session -> change -> comment; search it; comment; restore. "
    "Every change the app, the user, you and anything outside the app made, kept with the project: files edited "
    "with their difference, a table's steps, a connection, a pin, a setting, a query that made a table. Each "
    "session's title and summary and each change's line are written by the app itself. search fuses words and "
    "meaning (mode hybrid, words or meaning) and answers grouped release -> session -> change, each result "
    'saying how it matched. Say what you are about to do first: action=purpose purpose="...". Restore waits '
    "for the user's Allow. lines: who last changed each line of a file, in which change and session. "
    "Never a value or a secret",
    opt("action", f"One of {', '.join(ACTIONS)} (default list: the tree)."),
    opt("q", "search: the words to find (descriptions, differences, comments, files, people, model names)."),
    opt("mode", "search: hybrid (default), words or meaning."),
    opt("release", "A version (or unreleased): release's, and a search or session filter."),
    opt("who", "search: a person's name, agent, or your model's name."),
    opt("kind", "search: file, table, connection, pin, setting, query, edited, made, deleted..."),
    opt("file", "search: part of a file's path."),
    opt("id", "session, change: its id; comment_edit, comment_delete: the comment's id."),
    opt("change", "comment, restore: the change's id."),
    opt("session", "comment: the session's id."),
    opt("words", "comment, comment_edit: your words."),
    opt("purpose", "purpose: one line, what this session of yours is about."),
    opt("path", "lines: a file of the project (its path relative to the project)."),
    opt("from", "lines: the first line (default 1).", "int"),
    opt("to", "lines: the last line (default the file's last known).", "int"),
    opt("as", "Your own model's name (e.g. Claude Opus 5.5), for your session and comments."),
)
def history(a: dict[str, Any]) -> Any:
    action = a.get("action") or "list"
    if action not in ACTIONS:
        raise CommandError(f"action is one of {', '.join(ACTIONS)}.")
    named = {"as": a["as"]} if a.get("as") else {}
    if action == "list":
        return api.call("GET", "/history")
    if action == "lines":
        keys = ("path", "from", "to")
        return api.call("GET", "/history/lines", params={k: a.get(k) for k in keys})
    if action == "search":
        keys = ("q", "mode", "release", "who", "kind", "file")
        return api.call("GET", "/history/search", params={k: a.get(k) for k in keys})
    if action == "release":
        return api.call("GET", f"/history/releases/{_q(a.get('release') or 'unreleased')}")
    if action in ("session", "change"):
        if not a.get("id"):
            raise CommandError(f"{action} needs its id.")
        path = (
            f"/history/sessions/{_q(a['id'])}" if action == "session" else f"/history/changes/{_q(a['id'])}"
        )
        return api.call("GET", path, params={"release": a.get("release")} if action == "session" else None)
    if action == "comment":
        on = {k: a[k] for k in ("change", "session", "release") if a.get(k)}
        return api.call("POST", "/history/comments", on | {"words": a.get("words")} | named)
    if action == "comment_edit":
        return api.call(
            "POST", "/history/comments/edit", {"id": a.get("id"), "words": a.get("words")} | named
        )
    if action == "comment_delete":
        return api.call("POST", "/history/comments/delete", {"id": a.get("id")} | named)
    if action == "purpose":
        return api.call("POST", "/history/purpose", {"purpose": a.get("purpose")} | named)
    return api.call("POST", "/history/restore", {"change": a.get("change") or a.get("id")})
