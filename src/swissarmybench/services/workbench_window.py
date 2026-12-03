"""The Workbench window, for the agent: any command of its palette, run in the window and answered.

The golden rule (the owner, 2026-11-14): whatever the user can do, the agent can do too. The window's
own actions (show a pane, switch documents, add or delete a cell, run the statement at the cursor) live
in the page, so the server is the go-between, as it is for snapshots:

    agent  --command-->  server  --"workbench_command" to the Workbench windows-->  window
    agent  <--answer---  server  <--the window's answer (the command's result)----  window

The window's command list (workbenchCommands.ts) is the one the palette and the keys use; the command
"commands" lists it. Only the window answers (the door refuses the agent), so an agent cannot make up
the window's answer. Nothing is kept; each command is written to the audit log.
"""

from __future__ import annotations

import asyncio
import re
import secrets
from typing import Any

from swissarmybench.domain import workbench_pages
from swissarmybench.services.workspace import Conflict, Workspace

_COMMAND = re.compile(r"^[A-Za-z][A-Za-z.]{0,63}$")
# Long enough for a command that runs code and waits for it (run.cell, run.primary).
ANSWER_SECONDS: float = 600.0

Answer = asyncio.Future[Any]

# The commands that only ask, with their answer when no Notebooks or Scripts page is open (a refusal there
# is noise: the Catalog page asks where Insert would go each time it opens).
_WITH_NO_PAGE: dict[str, dict[str, Any]] = {"explorer.target": {"document": None, "cell": None}}
# The annotations' commands (saved and shared since 2026-12-02): answered by the server from the project's
# .sab/annotations/, never by a window, so they work with no page open and sign the agent's notes.
ANNOTATIONS = ("comments", "comments.add", "comments.remove")
NO_PATH = 'path names the document (a file of the open project; the command "documents" lists the open ones).'


class WindowRefused(Exception):
    """The window could not do it (no such command, nothing open...): its reason."""


class WindowUnanswered(Exception):
    """No Workbench window answered in time."""


class WorkbenchWindow:
    def __init__(self, ws: Workspace, answer_seconds: float = ANSWER_SECONDS) -> None:
        self.ws = ws
        self.answer_seconds = answer_seconds
        self._pending: dict[str, Answer] = {}
        self.annotations: Any = None  # services/annotations.py Annotations (set at wiring)

    async def _annotate(self, command: str, args: dict[str, Any], who: str, agent: str | None) -> Any:
        """comments: the document's notes ({path, resolved?}); comments.add: a note on whole lines ({path,
        line, end?, cell?, comment, as?}: signed with the agent's own model name); comments.remove: one of the
        agent's own notes ({id})."""
        if not isinstance(args.get("path"), str) and command != "comments.remove":
            raise ValueError(NO_PATH)
        if command == "comments":
            return await self.annotations.listing({"path": args["path"], "resolved": args.get("resolved")})
        if command == "comments.add":
            body = {k: args.get(k) for k in ("path", "cell", "line", "end", "as")} | {
                "words": args.get("comment")
            }
            return await self.annotations.add(body, who, agent)
        return await self.annotations.delete({"id": args.get("id"), "as": args.get("as")}, who, agent)

    async def ask(
        self, command: object, args: object, who: str, page: object = None, agent: str | None = None
    ) -> Any:
        """Have the Workbench window run `command` with `args`; its result. `page` (notebooks or scripts):
        that page's window; without it, the page of args.path's file, else the window last used."""
        if not isinstance(command, str) or not _COMMAND.match(command):
            raise ValueError(
                'command is a Workbench command\'s name, such as "documents" or "cell.insertBelow".'
            )
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ValueError("args is an object of the command's arguments.")
        if command in ANNOTATIONS and who == "agent" and self.annotations is not None:
            return await self._annotate(command, args, who, agent)
        to = workbench_pages.page_for_command(page, args, command)
        if not self.ws.live.workbench_open(to) and command in _WITH_NO_PAGE:
            return dict(_WITH_NO_PAGE[command])  # a question with an answer when no page is open
        if not self.ws.live.workbench_open(to):
            words = workbench_pages.WORDS[to] if to else "Notebooks or Workbench"
            which = (
                f"The {words} page is not open"
                if to
                else "Neither the Notebooks page nor the Workbench is open"
            )
            raise Conflict(
                f"{which}: the rail's {words} opens it."
                " (Files and kernels work without it: workbench_open, workbench_run.)"
            )
        request_id = secrets.token_hex(6)
        waiting: Answer = asyncio.get_running_loop().create_future()
        self._pending[request_id] = waiting
        try:
            await self.ws.live.tell_workbench(
                {"type": "workbench_command", "id": request_id, "command": command, "args": args},
                to,
            )
            answered = await asyncio.wait_for(waiting, self.answer_seconds)
        except TimeoutError:
            raise WindowUnanswered(
                f"The Workbench window did not answer within {self.answer_seconds:.0f} seconds. A run "
                'goes on in its kernel: the command "documents" shows its state.'
            ) from None
        finally:
            self._pending.pop(request_id, None)
        result = answered.get("result") if isinstance(answered, dict) else None
        # Where it happened (the window says: the front document and its selected cell), for the Session
        # page's link. A path and a number, never the cell's text.
        place = answered.get("place") if isinstance(answered, dict) else None
        place = place if isinstance(place, dict) else {}
        where = {
            k: place[k]
            for k, typed in (("path", str), ("title", str), ("cell", int))
            if isinstance(place.get(k), typed) and not isinstance(place.get(k), bool)
        }
        self.ws.audit.write(who, "workbench_window", None, command=command, **where)
        return result

    def waiting(self, request_id: str) -> Answer | None:
        """The request still waiting for that answer, if there is one."""
        found = self._pending.get(request_id)
        return None if found is None or found.done() else found

    @staticmethod
    def answer(waiting: Answer, body: object) -> bool:
        """The window's answer: {"result": ..., "place": {"path", "title", "cell"}} or {"error": "why"}.
        False when the request ended
        (timed out, or another window answered first)."""
        if waiting.done():
            return False
        if isinstance(body, dict) and isinstance(body.get("error"), str):
            waiting.set_exception(WindowRefused(body["error"]))
        else:
            waiting.set_result(body if isinstance(body, dict) else None)
        return True
