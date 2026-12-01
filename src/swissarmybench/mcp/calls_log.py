"""The MCP server's own beta log lines (logs/mcp-*.jsonl beside the app's; adapters/beta_log.py ProcessLog).

Its own file, not a route of the app: the MCP server runs in a process of its own, started by Claude, and its
most telling lines are exactly the ones the app is not there to take (not running, the token refused, a
timeout). The same switch (beta.json, SWISSARMYBENCH_BETA), the same redaction, rotation and caps, and the
same export (Settings' Export beta log… zips every file in logs/).

Each tool call is one line: its name, how long it took, its outcome (ok, refused, error, timeout, unreachable)
and its arguments' names, never their values; the app not reached, then reached again; its start, its stop
and a run before it that did not stop cleanly; an exception nobody caught (its frames).
"""

from __future__ import annotations

import atexit
import platform
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from swissarmybench import __version__
from swissarmybench.adapters.beta_log import ProcessLog
from swissarmybench.domain import beta_log as rules
from swissarmybench.server.lifecycle import process_alive
from swissarmybench.settings import _state_dir


class CallsLog:
    def __init__(self, log: ProcessLog) -> None:
        self.log = log
        self._reachable: bool | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self.log.started()
        atexit.register(self.log.stopped)
        before = sys.excepthook

        def uncaught(kind: type[BaseException], error: BaseException, tb: Any) -> None:
            self.log.error(error.with_traceback(tb), "mcp")
            self.log.files.flush(2.0)
            before(kind, error, tb)

        sys.excepthook = uncaught
        threading.excepthook = lambda hook: self.log.error(hook.exc_value, "mcp") if hook.exc_value else None

    def call(self, tool: str, args: list[str], run: Callable[[], Any]) -> Any:
        """Run one tool call and say how it went (a failure raised again, as it came)."""
        began = time.perf_counter()
        try:
            result = run()
        except Exception as error:
            words = str(error)
            if type(error).__name__ in ("CommandError", "GridServerError"):
                outcome, kind = rules.call_outcome(words)
            else:
                outcome, kind, words = "error", type(error).__name__, words
            self._said(tool, began, outcome, args, kind, words)
            raise
        self._said(tool, began, "ok", args)
        return result

    def _said(
        self, tool: str, began: float, outcome: str, args: list[str], kind: str = "", words: str = ""
    ) -> None:
        ms = (time.perf_counter() - began) * 1000
        with self._lock:
            reached = outcome != "unreachable"
            if self._reachable is not None and reached != self._reachable:
                self.log.event({"kind": "mcp", "event": "reached" if reached else "unreachable"})
            self._reachable = reached
        self.log.event(rules.tool_call(tool, ms, outcome, args, kind, words, self.log.home))


def make() -> CallsLog:
    facts = {
        "version": __version__,
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
    }
    return CallsLog(ProcessLog(_state_dir(), "mcp", facts, process_alive))
