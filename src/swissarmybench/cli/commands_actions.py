"""The agent's actions_* commands: every API's actions through api_adapter: list, run, shapes and drift.

Registered into cli/commands.py's REGISTRY when it imports this module (the tool list's order is the areas',
then each command's place here). Standard library only.
"""

from __future__ import annotations

from typing import Any

from swissarmybench.cli import api
from swissarmybench.cli.api import CommandError
from swissarmybench.cli.command_kit import _q, command, opt, req

_ACTIONS = ("list", "describe", "run", "shape", "offer")
# Discover, its Allow and Build went with API building (the owner, 2027-01-01: "apis connections stay but building
# goes away"): each answers in one sentence.
GONE = (
    "{action} went with API building: Swiss Army Bench is for data modeling only now. An API's tables (its web "
    "calls with Return as table on), its explorer and its actions' runs stay."
)


@command(
    "actions",
    "Every API's actions through api_adapter (guide: apis). "
    "Every API's actions through api_adapter, one envelope (guide: apis); a run that writes waits for Allow",
    req("action", ", ".join(_ACTIONS) + "."),
    opt("api", "The API's name (the library's)."),
    opt("name", "The action's name (describe, run, shape, offer)."),
    opt(
        "args",
        "The action's arguments, an object (guide: apis). "
        'run: {"inputs": {...}, "required"?: [paths]}; offer: {"from", "to", "take": bool}.',
        "json",
    ),
)
def actions_command(a: dict[str, Any]) -> Any:
    action = str(a["action"])
    if action in ("discover", "allow", "build"):
        raise CommandError(GONE.format(action=action.capitalize()))
    if action not in _ACTIONS:
        raise CommandError(f"action is one of: {', '.join(_ACTIONS)}.")
    given = dict(a.get("args") or {})
    which = {"api": a.get("api") or "", "action": a.get("name") or ""}
    if action == "list":
        return api.call("GET", "/actions" + (f"?api={_q(a['api'])}" if a.get("api") else ""))
    if action in ("describe", "shape"):
        found = api.call("GET", f"/actions/{_q(which['api'])}/{_q(which['action'])}")
        return found if action == "describe" else {k: found[k] for k in ("api", "shape", "contract")}
    posted = {"run": "/actions/run", "offer": "/actions/offer"}
    return api.call("POST", posted[action], given | which, timeout=900)
