"""The beta log at the HTTP door (services/beta_log.py): how long each request took to answer, and the
errors routes answer with; every request counted into one line each SUMMARY_SECONDS (route pattern, method,
status: count, total and worst milliseconds); the requests in flight (the loop watch names them).

A pure ASGI middleware: it times each request to its first byte (a streamed answer counts until it
starts) and, past the slow mark, logs the route's PATTERN (`/grids/{grid_id}/rows`), never the URL, which
names tables. It keeps the request's beta log in a context variable, so `report()` (called by
http.error_response) can log an error with its route. Beta mode off: one attribute read per request.
"""

from __future__ import annotations

import time
from contextvars import ContextVar
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from swissarmybench.services.beta_log import BetaLog

# Routes that wait on purpose (for the user, a page or a child process to answer): never "slow".
WAITS: frozenset[str] = frozenset(
    {
        "/snapshots",
        "/workbench/window",
        "/workbench/kernels",
        "/workbench/environments",
        "/agent/export-approval/{grid_id}",
        "/processes/{process}/requests",  # a Python session's listener: held until there is work (25 s)
    }
)

# Every request is counted into one `requests` line this often (a busy day: about 300 lines).
SUMMARY_SECONDS = 300.0

_current: ContextVar[tuple[BetaLog, Scope] | None] = ContextVar("beta_request", default=None)


def route_of(scope: Scope) -> str | None:
    """The pattern of the route that took the request, or None before one did."""
    path = getattr(scope.get("route"), "path", None)
    return path if isinstance(path, str) else None


def report(error: BaseException, status: int) -> None:
    """A route answered with an error: 5xx as a server error (its stack), 4xx as a refusal (its words)."""
    found = _current.get()
    if found is None:
        return
    beta, scope = found
    route, method = route_of(scope), scope.get("method")
    if status >= 500:
        beta.server_error(error, route, method)
    else:
        beta.refused(error, route, method, status)


class Traffic:
    """The requests in flight now and the ones counted since the last summary line (one per server)."""

    def __init__(self, beta: BetaLog) -> None:
        self.beta = beta
        self.flight: dict[int, Scope] = {}
        self._counted: dict[str, list[float]] = {}
        self._since = time.monotonic()

    def in_flight(self) -> list[str]:
        """The routes of the requests being answered now (the loop watch's `during`)."""
        return [route_of(scope) or "?" for scope in list(self.flight.values())]

    def count(self, route: str, method: str, status: int, milliseconds: float) -> None:
        key = f"{method} {route} {status}"
        counted = self._counted.setdefault(key, [0, 0.0, 0.0])
        counted[0] += 1
        counted[1] += milliseconds
        counted[2] = max(counted[2], milliseconds)
        if time.monotonic() - self._since >= SUMMARY_SECONDS:
            self.flush()

    def flush(self) -> None:
        """The requests counted since the last line, as one line (and at the server's stop)."""
        counted, self._counted = self._counted, {}
        seconds, self._since = time.monotonic() - self._since, time.monotonic()
        self.beta.requests(seconds, counted)


class BetaRequests:
    def __init__(
        self, app: ASGIApp, beta: BetaLog, slow_seconds: float, traffic: Traffic | None = None
    ) -> None:
        self.app = app
        self.beta = beta
        self.slow_seconds = slow_seconds
        self.traffic = traffic or Traffic(beta)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.beta.on:
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        answered: dict[str, Any] = {}

        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start" and not answered:
                answered["at"], answered["status"] = time.perf_counter(), int(message.get("status", 0))
            await send(message)

        token = _current.set((self.beta, scope))
        self.traffic.flight[id(scope)] = scope
        try:
            await self.app(scope, receive, sending)
        except Exception as error:
            self.beta.server_error(error, route_of(scope), scope.get("method"))
            raise
        finally:
            _current.reset(token)
            self.traffic.flight.pop(id(scope), None)
            seconds = answered.get("at", time.perf_counter()) - started
            route = route_of(scope)
            method = str(scope.get("method", ""))
            if route is not None:
                self.traffic.count(route, method, answered.get("status", 500), seconds * 1000)
            if seconds >= self.slow_seconds and route is not None and route not in WAITS:
                self.beta.slow(route, method, answered.get("status", 500), seconds * 1000)
