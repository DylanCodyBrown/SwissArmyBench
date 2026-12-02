"""What every route module shares for speaking HTTP: reading a request (bodies with a cap, JSON, who
is asking) and shaping the answer (cell values as JSON, and each error as its status and plain words, in
the one refusal shape of design principle 9.5: {"error", "where", "fixes", "details"}, domain/refusals.py).

The use cases know nothing of this: they take plain values and raise plain errors, and this file is
where an error becomes a status code.
"""

from __future__ import annotations

import asyncio
import errno
import inspect
import json
import math
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, TypeVar
from uuid import UUID

import duckdb
import sqlglot
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import BaseRoute, Route

from swissarmybench.domain import refusals
from swissarmybench.domain.blades import BladeError, VaultUnavailableError
from swissarmybench.domain.catalogs import CatalogError
from swissarmybench.domain.datasets import (
    DatasetError,
    DatasetLimitError,
    DatasetTooLargeError,
    mib,
)
from swissarmybench.domain.export import ExportError
from swissarmybench.domain.grids import GridLimitError, StaleRequestError
from swissarmybench.domain.packages import MissingPackagesError
from swissarmybench.domain.sql_guard import SqlRefused
from swissarmybench.domain.steps import StepError
from swissarmybench.domain.variable_refs import MissingVariables
from swissarmybench.server.beta_requests import report
from swissarmybench.services.workspace import Conflict, NotFound, Refused, TimedOut

T = TypeVar("T")
# A route's handler: a request in, a response out.
Handler = Callable[[Request], Awaitable[Response]]

# JavaScript numbers are exact only up to 2**53; larger integers travel as text.
_JS_SAFE_INTEGER: int = 2**53 - 1
# The largest JSON body a control request may send (steps, a query, a selection, a model).
MAX_JSON_BODY_BYTES: int = 64 * 1024 * 1024


def jsonable(value: Any) -> Any:
    """A cell value as JSON the browser can show without losing information."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return value if abs(value) <= _JS_SAFE_INTEGER else str(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else repr(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Decimal | UUID | timedelta):
        return str(value)
    if isinstance(value, bytes | bytearray):
        return f"<{len(value)} bytes>"
    if isinstance(value, list | tuple):
        return _jsonable_list(value)
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    return str(value)


def _jsonable_list(values: list[Any] | tuple[Any, ...]) -> list[Any] | tuple[Any, ...]:
    """`jsonable` for a list (a window of rows is a list of lists): values that are already plain
    JSON are passed over inline, without a call each, and the list is copied only when one of its
    values had to change. json.dumps writes a tuple as an array, so a tuple can stay one. A
    1,000 x 50 window: 7.6 ms -> 2.3 ms."""
    changed: list[Any] | None = None
    isfinite = math.isfinite
    for i, value in enumerate(values):
        kind = type(value)
        if kind is str or value is None or kind is bool:
            continue
        if kind is int:
            if -_JS_SAFE_INTEGER <= value <= _JS_SAFE_INTEGER:
                continue
        elif kind is float and isfinite(value):
            continue
        shown = jsonable(value)
        if shown is not value:
            if changed is None:
                changed = list(values)
            changed[i] = shown
    return values if changed is None else changed


def json_response(content: Any, status_code: int = 200, max_bytes: int | None = None) -> Response:
    body = json.dumps(jsonable(content), separators=(",", ":"))
    if max_bytes is not None and len(body) > max_bytes:
        words = (
            f"The response would be {len(body) / 1048576:.1f} MiB; the limit is "
            f"{max_bytes / 1048576:.0f} MiB. Ask for fewer rows or columns."
        )
        return Response(json.dumps({"error": words}), status_code=413, media_type="application/json")
    return Response(body, status_code=status_code, media_type="application/json")


def _refused(content: dict[str, Any], status_code: int) -> Response:
    """A refusal's JSON, its words as they read (UTF-8, not \\u escapes): the agent reads them too."""
    body = json.dumps(jsonable(content), separators=(",", ":"), ensure_ascii=False)
    return Response(body, status_code=status_code, media_type="application/json")


def error_response(error: Exception) -> Response:
    """Map the engine's error types to HTTP status codes with plain-language messages. An error that is
    not one of a use case's outcomes goes to the beta log too (redacted: server/beta_requests.py)."""
    response = _error_response(error)
    if not isinstance(
        error,
        Refused
        | NotFound
        | TimedOut
        | Conflict
        | StaleRequestError
        | MissingPackagesError
        | MissingVariables,
    ):
        report(error, response.status_code)
    return response


def safely(handler: Handler) -> Handler:
    """`handler` with any error it raises answered by `error_response` (its status, the one shape). The app
    puts every route's handler under it once (guarded); a route module never writes its own."""

    async def guarded(request: Request) -> Response:
        try:
            return await handler(request)
        except Exception as error:
            return error_response(error)

    return guarded


def guarded(routes: Sequence[BaseRoute]) -> list[BaseRoute]:
    """Every HTTP route's async handler under `safely`, once, at the app: a crash in any route answers the
    one refusal shape. WebSocket routes, mounts and plain (sync) handlers are left as they are."""
    out: list[BaseRoute] = []
    for route in routes:
        if isinstance(route, Route) and inspect.iscoroutinefunction(route.endpoint):
            methods = sorted(route.methods - {"HEAD"}) if route.methods else None
            route = Route(route.path, safely(route.endpoint), methods=methods, name=route.name)
        out.append(route)
    return out


async def off_loop[T](work: Callable[..., T], *args: Any) -> T:
    """A use case's reading done in a thread, so the event loop answers every other window meanwhile
    (2026-12-01:
    a page's GET that read files, imported a package or walked a folder on the loop held every request
    behind it; on Windows for seconds). For reads only: a list changed under it by the loop is read again."""
    for attempt in range(3):
        try:
            return await asyncio.to_thread(work, *args)
        except RuntimeError as error:
            if "changed size during iteration" not in str(error) or attempt == 2:
                raise
    raise AssertionError("unreachable")


def answered(work: Callable[[Request], Awaitable[Any]]) -> Handler:
    """A route that answers what `work(request)` returns as JSON (an error: the app's guard)."""

    async def handle(request: Request) -> Response:
        return json_response(await work(request))

    return handle


async def _json_lines(events: AsyncIterator[Any]) -> AsyncIterator[bytes]:
    try:
        async for event in events:
            yield (json.dumps(event) + "\n").encode()
    except Exception as error:  # the run went away part-way (a kernel that stopped)
        yield (json.dumps({"done": {"ok": False, "error": str(error)}}) + "\n").encode()


def json_lines(events: AsyncIterator[Any]) -> Response:
    """A run's events streamed as they come, one JSON line each; a failure part-way is its last line."""
    return StreamingResponse(
        _json_lines(events), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )


def with_body(run: Callable[[Any, str], Awaitable[Any]]) -> Handler:
    """A route that runs `run(its JSON body, who is asking)` and answers its result (an error in the
    one shape)."""

    async def handle(request: Request) -> Response:
        return json_response(await run(await read_json(request), actor(request)))

    return handle


def with_actor(run: Callable[[str], Awaitable[Any]]) -> Handler:
    """A route that runs `run(who is asking)` and answers its result (an error in the one shape)."""

    async def handle(request: Request) -> Response:
        return json_response(await run(actor(request)))

    return handle


def refusal(
    what: str,
    status_code: int,
    *,
    where: str | None = None,
    fixes: list[dict[str, Any]] | None = None,
    details: str | None = None,
    **kept: Any,
) -> Response:
    """A refusal in the one shape (design principle 9.5; domain/refusals.py): {"error", "where", "fixes",
    "details"} and the fields a page or the agent already reads. Every route's error answers this way."""
    body = refusals.shape(what, where=where, fixes=fixes, details=details, **kept)
    return _refused(body, status_code=status_code)


def error_as(error: Exception, status_code: int) -> Response:
    """`error` answered with `status_code` in the one shape (a route that picks its own status)."""
    return _refused(refusals.of(error), status_code=status_code)


def _error_response(error: Exception) -> Response:
    status = 500
    # What a use case ended in besides its answer (services/workspace.py).
    for outcome, code in ((Refused, 403), (NotFound, 404), (TimedOut, 408), (Conflict, 409)):
        if isinstance(error, outcome):
            return _refused(refusals.of(error), status_code=code)
    if isinstance(error, MissingPackagesError):  # the page's prompt and the agent read the same shape
        command = error.missing.get("command") if isinstance(error.missing, dict) else None
        return refusal(
            str(error),
            422,
            fixes=[refusals.install(command if isinstance(command, str) else None)],
            missing=error.missing,
        )
    if isinstance(error, VaultUnavailableError):  # no keyring on this computer: the user's to act on
        return _refused(refusals.of(error), status_code=409)
    if isinstance(error, MissingVariables):  # 12.7 and 9.5: "NAME is not set on this computer", Set it
        return _refused(error.to_json(), status_code=422)
    if isinstance(error, PermissionError) and len(error.args) == 1 and isinstance(error.args[0], str):
        return refusal(error.args[0], 409)  # a frozen folder's sentence (a team folder that does not answer)
    if isinstance(error, DatasetTooLargeError | BodyTooLargeError):
        status = 413
    elif isinstance(error, DatasetLimitError | GridLimitError | StaleRequestError):
        status = 409
    elif isinstance(
        error, DatasetError | StepError | SqlRefused | ExportError | CatalogError | BladeError | ValueError
    ):
        status = 400
    elif isinstance(error, OSError) and error.errno == errno.ENAMETOOLONG:  # no disk takes it
        return refusal("That path is too long for this computer's file system.", 400)
    elif isinstance(error, LookupError):
        status = 404
    elif isinstance(error, duckdb.Error):  # DuckDB's own words are the details; the sentence says whose
        said = str(error)
        return refusal(f"DuckDB: {refusals.first_sentence(said)}", 400, details=f"DuckDB: {said}")
    elif isinstance(error, sqlglot.errors.SqlglotError):  # SQL that could not be read: the sender's
        said = str(error)
        return refusal(f"Could not read the SQL: {said.splitlines()[0][:300]}", 400, details=said)
    if type(error) is KeyError:  # its str() is the key quoted ("'azure'", 0.0.44): never the words alone
        key = error.args[0] if error.args else ""
        if isinstance(key, str) and key.rstrip().endswith("."):
            return refusal(key.strip(), status)  # raised with a sentence: that sentence, unquoted
        words = f"Swiss Army Bench looked for {key!r} and it was not there."
        return refusal(words, status, details=f"KeyError: {error}")
    message = "A newer request replaced this one." if isinstance(error, StaleRequestError) else str(error)
    return _refused(refusals.of(error, message or type(error).__name__), status_code=status)


class BodyTooLargeError(ValueError):
    """A request body over its cap. Maps to HTTP 413."""


async def read_body(request: Request, cap: int) -> bytes:
    """The request body, refused past `cap` bytes: on Content-Length first, then while reading,
    so an oversized body is never held in memory whole."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > cap:
        raise BodyTooLargeError(f"The request body is over the {mib(cap)} limit.")
    chunks: list[bytes] = []
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > cap:
            raise BodyTooLargeError(f"The request body is over the {mib(cap)} limit.")
        chunks.append(chunk)
    return b"".join(chunks)


async def read_json(request: Request) -> Any:
    """The JSON body of a control request (steps, a query, a card...), at most MAX_JSON_BODY_BYTES.
    Data arrives by push or paste, which have their own, larger cap."""
    body = await read_body(request, MAX_JSON_BODY_BYTES)
    try:
        return json.loads(body)
    except ValueError as error:
        raise ValueError("The request body is not valid JSON.") from error


async def read_json_object(request: Request, shape: str) -> dict[str, Any]:
    """`read_json`, refusing anything but an object with `shape` (the message names what to send)."""
    body = await read_json(request)
    if not isinstance(body, dict):
        raise ValueError(f"Send a JSON object: {shape}.")
    return body


def query_int(request: Request, name: str, default: int | None = None) -> int | None:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a whole number.") from error


def client_of(request: Request) -> str:
    """The page's random client id (query `client`), which scopes request generations."""
    return request.query_params.get("client", "")[:40]


def actor(request: Request) -> str:
    """Who made the request, for the audit log: the MCP launcher marks itself as the agent."""
    if request.headers.get("x-actor") == "agent":
        _heard_agent(request.headers.get("x-agent-name"))
        return "agent"
    return "user"


_agent_named: list[str] = []  # the agent's own name as its last request gave it (one, in memory only)


def _heard_agent(name: str | None) -> None:
    said = " ".join((name or "").split())[:60]
    if said:
        _agent_named[:] = [said]


def agent_name(request: Request) -> str | None:
    """The agent's own name its MCP server sends (`X-Agent-Name`: its client's name and version from MCP's
    initialize); None for a person's request or none given. Checked where it is used
    (domain/annotations.py)."""
    if request.headers.get("x-actor") != "agent":
        return None
    said = request.headers.get("x-agent-name")
    return said.strip() if said and said.strip() else None


def last_agent_name() -> str:
    """The agent's name as its last request said it, for what it changed (a pinned card's "by")."""
    return _agent_named[0] if _agent_named else "The agent"
