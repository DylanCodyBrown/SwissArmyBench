"""Every API's actions through api_adapter (Plans/api-adapter.plan.md; the owner, 2026-11-22: "every API,
yours or outside, goes through api_adapter"). The library's APIs (apis/<name>/) are read from their
specifications only; each call is api_adapter's run, one envelope.

  list      every action of every API: its method, path, whether it writes, its learned kind, its drift line
            and what it maps to
  describe  one action: its inputs and body fields, its learned contract (learn()), the last call this session
  run       one call (inputs checked first); a call that writes, by the agent, waits for the user's Allow; the
            endpoint's shape kept (apis/<name>/shapes/<action>.json, types only), its change said once
  shape     the kept shape and the contract; answer a rename offered (taken or declined, remembered)

Discover (and its Allow file) and Build's notebook cell and script function went with API building (the owner,
2027-01-01: "apis connections stay but building goes away"): their calls answer in one sentence.

A library API's calls run in a child process through its API blade (its sign-in, its secrets resolved there).
Values are never written anywhere: a shape holds paths and types only; the last call is memory only.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import replace
from types import ModuleType
from typing import Any, Protocol

from swissarmybench.domain import api_actions as rules
from swissarmybench.domain import apis as api_rules
from swissarmybench.services.changes import raised
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, NotFound, Workspace


class Files(Protocol):
    def read(self, path: str) -> str | None: ...

    def write(self, path: str, text: str) -> None: ...


class Explorer(Protocol):
    """What Actions reads from the API explorer (services/api_explorer.py Explorer): the library's APIs, an
    API's OpenAPI document, a library file's text, a run through an API's blade, Return as table switched on,
    and the variables a typed input names."""

    variables: Any  # services/variables.py Variables (resolve_all), once built; None before

    def apis(self) -> list[dict[str, Any]]: ...

    def document(self, api: Mapping[str, Any]) -> dict[str, Any]: ...

    def read(self, path: str) -> str | None: ...

    async def run_in_api_blade(self, name: str, command: str) -> dict[str, Any]: ...

    async def table_call(self, name: str, operation: str, records: str, who: str = "user") -> None: ...


class Stats(Protocol):
    """The calls' statistics (services/call_stats.py CallStats): an envelope's facts, and runs said here."""

    def api(self, answer: Mapping[str, Any], where: Mapping[str, Any] | None = None) -> None: ...

    def own(self) -> AbstractContextManager[None]: ...


def _join(folder: str, *parts: str) -> str:
    return "/".join([folder.rstrip("/\\"), *parts])


class Actions:
    def __init__(
        self,
        ws: Workspace,
        explorer: Explorer,
        files: Files,  # the library's and the project's files (written whole, only when the bytes change)
        approvals: Approvals,
        today: Callable[[], str],
        to_thread: Callable[..., Awaitable[Any]] = asyncio.to_thread,
        api_adapter: ModuleType | None = None,  # adapters/api_adapter.py, the module (the root hands it in)
        stats: Stats | None = None,  # each envelope's facts
    ) -> None:
        self.ws = ws
        self._explorer = explorer
        self._files = files
        self._approvals = approvals
        self._today = today
        self._thread = to_thread
        self._aa: Any = api_adapter
        self._stats = stats
        self._last: dict[tuple[str, str], dict[str, Any]] = {}  # the last call of each action (memory only)

    def _own(self) -> Any:
        """Runs said here from their envelopes: api_adapter's observe hook leaves them (call_stats.own)."""
        return self._stats.own() if self._stats is not None else contextlib.nullcontext()

    # ===== the actions, from each API's specification =====

    def _library_api(self, name: str) -> dict[str, Any] | None:
        for api in self._explorer.apis():
            if api["name"].casefold() == name.casefold():
                return dict(api)
        return None

    async def _spec(self, name: str) -> tuple[str, dict[str, Any], dict[str, Any]]:
        """An API's name, its specification and its library entry."""
        api = self._library_api(name)
        if api is None:
            raise NotFound(f"There is no API called {name}: actions(action=list) names them.")
        return str(api["name"]), self._explorer.document(api), api

    def _actions_of(self, name: str, doc: dict[str, Any]) -> dict[str, Any]:
        """The specification's actions, each named as the APIs page names its operation (a web call's)."""
        found = self._aa.actions(doc, name)
        try:
            named = {(o.method, o.path): o.name for o in api_rules.parse_spec(doc, "").operations}
        except api_rules.ApiError:
            named = {}
        return {(n := named.get((a.method, a.path), a.name)): replace(a, name=n) for a in found.values()}

    async def _action(self, api: str, action: str) -> tuple[str, Any, dict[str, Any], dict[str, Any]]:
        name, doc, entry = await self._spec(api)
        found = self._actions_of(name, doc)
        one = found.get(action) or next(
            (a for a in found.values() if a.name.casefold() == action.casefold()), None
        )
        if one is None:
            raise NotFound(f"{name} has no action {action}: actions(action=list, api={name}) names them.")
        return name, one, found, entry

    # ===== the kept shapes =====

    def _shape_path(self, api: str, entry: dict[str, Any], action: str) -> str:
        return _join(str(entry["folder"]), rules.SHAPES_FOLDER, self._aa.shape_file(action))

    def _shape(self, path: str | None) -> dict[str, Any]:
        text = self._files.read(path) if path else None
        try:
            found = json.loads(text) if text else {}
        except ValueError:
            return {}
        return found if isinstance(found, dict) else {}

    def _write_shape(self, path: str | None, shape: dict[str, Any]) -> None:
        if path is None:
            return
        text = self._aa.text(shape)
        if self._files.read(path) != text:  # only when its bytes change
            self._files.write(path, text)

    async def _kept(
        self, api: str, entry: dict[str, Any], action: str, answer: dict[str, Any], who: str
    ) -> None:
        path = self._shape_path(api, entry, action)
        was = self._shape(path)
        kept, change = self._aa.keep(was, answer, self._today())
        if kept:
            self._write_shape(path, kept)
        if change:  # said once: the Session log, the pages, the agent's next read
            words = self._aa.drift_words(change, kept.get("changed", ""))
            # The change log: the endpoint's learned shape (its fields and their types), seen by the app.
            logged = raised("endpoint", f"{api} {action}", _fields(was), _fields(kept), words, by="app")
            self.ws.audit.write(who, "api_shape_changed", f"{api} {action}", words=words, **logged)
            await self.ws.live.broadcast(
                {"type": "api_shape_changed", "api": api, "action": action, "words": words}
            )

    # ===== list and describe =====

    async def list(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        """Every API's actions ({"api"?: one}): each with its learned kind, drift line and what it maps to."""
        given = body if isinstance(body, dict) else {}
        names = [str(given["api"])] if given.get("api") else [a["name"] for a in self._explorer.apis()]
        apis: list[dict[str, Any]] = []
        for name in names:
            try:
                real, doc, entry = await self._spec(name)
                found = self._actions_of(real, doc)
            except (NotFound, self._aa.ActionError) as error:
                apis.append({"api": name, "problem": str(error), "actions": []})
                continue
            listed = []
            for one in found.values():
                learned = self._aa.learn(self._shape(self._shape_path(real, entry, one.name)), one)
                listed.append(
                    {
                        "name": one.name,
                        "method": one.method,
                        "path": one.path,
                        "summary": one.summary,
                        "writes": one.writes,
                        "kind": learned["kind"],
                        "learned": learned["learned"],
                        "drift": learned["drift"],
                        "maps_to": learned["maps_to"],
                        "offers": len(learned["offers"]),
                    }
                )
            apis.append({"api": real, "actions": listed})
        return {"apis": apis}

    async def describe(self, api: str, action: str, who: str = "user") -> dict[str, Any]:
        name, one, _, entry = await self._action(api, action)
        kept = self._shape(self._shape_path(name, entry, one.name))
        return {
            "api": name,
            "action": one.to_json(),
            "contract": self._aa.learn(kept, one),
            "shape": kept,
            "last": self._last.get((name, one.name)),
        }

    async def shape(self, api: str, action: str, who: str = "user") -> dict[str, Any]:
        """The kept shape (paths and types, both ways) and its contract."""
        described = await self.describe(api, action, who)
        return {k: described[k] for k in ("api", "shape", "contract")}

    async def answer_offer(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"api", "action", "from", "to", "take": bool}: a rename offered once, answered and remembered."""
        given = body if isinstance(body, dict) else {}
        name, one, _, entry = await self._action(str(given.get("api") or ""), str(given.get("action") or ""))
        path = self._shape_path(name, entry, one.name)
        kept = self._shape(path)
        offer = next((o for o in kept.get("offers") or [] if o.get("from") == given.get("from")), None)
        if offer is None:
            raise NotFound(f"{name} {one.name} offers no rename of {given.get('from')}.")
        kept = self._aa.answered(kept, str(offer["from"]), str(offer["to"]), bool(given.get("take")))
        self._write_shape(path, kept)
        self.ws.audit.write(who, "api_rename_answered", f"{name} {one.name}", take=bool(given.get("take")))
        return {"api": name, "contract": self._aa.learn(kept, one)}

    # ===== run =====

    async def run(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{"api", "action", "inputs"?, "required"?: [paths]}: one call, its one envelope. A call that writes,
        made by the agent, waits for the user's Allow."""
        given = body if isinstance(body, dict) else {}
        name, one, _, entry = await self._action(str(given.get("api") or ""), str(given.get("action") or ""))
        inputs = dict(given.get("inputs") or {}) if isinstance(given.get("inputs"), dict) else {}
        if one.writes and who == "agent":
            await self._approvals.allowed(
                who,
                subject=name,
                action=f"call {one.name}",
                detail=f"{one.method} {one.path} on {name}: it changes something outside the app.",
                otherwise="nothing was sent",
            )
        path = self._shape_path(name, entry, one.name)
        kept = self._shape(path)
        options = {
            "known": kept.get("returned"),
            "renames": kept.get("renames") or {},
            "required": [str(p) for p in given.get("required") or []],
            "who": who,
        }
        with self._own():
            answer = await self._run_library(name, one, inputs, options)
        if self._stats is not None:  # its facts, and where it came from (a cell)
            self._stats.api(answer, given.get("where") if isinstance(given.get("where"), dict) else {})
        await self._kept(name, entry, one.name, answer, who)
        self._last[(name, one.name)] = {
            "at": self._today(),
            "inputs": inputs,
            "status": answer["status"],
            "ok": answer["ok"],
            "kind": answer["kind"],
            "paging": answer["paging"],
            "sent": answer["sent"],
            "records": len(answer.get("records") or ()),
        }
        self.ws.audit.write(who, "api_action", f"{name} {one.name}", status=answer["status"])
        return answer

    async def _run_library(
        self, name: str, one: Any, inputs: dict[str, Any], options: dict[str, Any]
    ) -> dict[str, Any]:
        """One run in a child process through the API blade (its sign-in), api_adapter's run there."""
        variables = self._explorer.variables
        if variables is not None:  # an input's ${NAME} (12.7): its value sent
            inputs = await variables.resolve_all(inputs, f"{name} {one.name}")
        command = _child_command(
            f"_aa.run(_aa.Action.from_json(_j.loads({json.dumps(json.dumps(one.to_json()))})), "
            f"_j.loads({json.dumps(json.dumps(inputs, default=str))}), api=_aa.from_client(conn), "
            f"**_j.loads({json.dumps(json.dumps(options, default=str))}))"
        )
        return await self._in_child(name, command)

    async def _in_child(self, name: str, command: str) -> dict[str, Any]:
        done = await self._explorer.run_in_api_blade(name, command)
        rows = done["table"].to_pylist()
        if not rows:
            raise Conflict(f"{name}'s API blade answered nothing.")
        found = json.loads(str(rows[0]["envelope"]))
        return found if isinstance(found, dict) else {}


def _fields(shape: dict[str, Any] | None) -> dict[str, Any] | None:
    """A kept shape's answer as the change log names it: each field's path and type (never a value)."""
    fields = ((shape or {}).get("returned") or {}).get("fields")
    if not isinstance(fields, dict):
        return None
    return {"fields": {str(p): str((f or {}).get("type") or "") for p, f in fields.items()}}


def _child_command(expression: str) -> str:
    """The read box a library API's run is: api_adapter run in the child, its envelope as one row."""
    return (
        "import json as _j\n"
        "from swissarmybench.adapters import api_adapter as _aa\n"
        f"_answer = {expression}\n"
        "[{'envelope': _j.dumps(_answer, default=str)}]"
    )
