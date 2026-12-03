"""The query history (the owner, 2026-11-29; domain/query_history.py the rules): every query that runs through
the app, recorded as it ends, and tied to the table it made.

Recording: a use case that runs a query wraps it in `ws.history.run(text, language, connection, who, table)`
(the "+" tab's query and every .sql or .pq file's run through services/datasets.py build_from_query, a
connection's query through services/connection_swap.py new_query, the SQL box and the agent's quick look, a
project's table read again, a connection's table opened); a Workbench kernel's SQL or DAX cell tells the
server (kernel_ran, from client/connection_use.py's path). Where it came from is the caller's to say: a .sql
file's run sets its path, line and its text's fingerprint around the work (from_source), a reopening says
"reopen" (the run it repeats is named). One run inside another (a file's run reading a connection's table) is
recorded once, as the outer one.

Kept: in the open project, `.sab/queries/<UTC time>-<id>.json` a run (the last 1,000; each open table's last
making run kept); with none open, in memory for the session. Read again from the folder each time it is asked
(a teammate's runs on the same team folder appear), each file parsed once.

How out of date (table_query): the time since it ran, the script changed since (its fingerprint), and the
source's newer data, asked cheaply off the loop as the project opens and on Check now (check): a file's or
folder's time, a Delta table's log, a database's own table time where its kind's record says how
(domain/connection_kinds.py source_changed, run through the connection's own read), another open table made
again since; else "Not known for this source". The `query_history` notice tells the pages when something
changed."""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import time
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from swissarmybench.domain import connection_kinds
from swissarmybench.domain import query_history as rules
from swissarmybench.domain.context_md import code
from swissarmybench.domain.query_history import Entry, Probe, Script
from swissarmybench.domain.query_text import format_sql
from swissarmybench.domain.refusals import first_sentence
from swissarmybench.domain.sql_files import statement_at
from swissarmybench.services import background
from swissarmybench.services.workspace import NotFound, Refused

# Where the query running now came from, and its script's fingerprint: set by the caller that knows.
_SOURCE: ContextVar[tuple[dict[str, Any], str | None] | None] = ContextVar("sab_query_source", default=None)
_RECORDING: ContextVar[bool] = ContextVar("sab_query_recording", default=False)
MOST_PROBES: int = 8  # sources asked for one query
PROBE_DEPTH: int = 2  # an open table made by a query: its own sources, this deep


@contextlib.contextmanager
def from_source(source: dict[str, Any], script_text: str | None = None) -> Iterator[None]:
    """The queries run inside are from `source` (a file and its line...), their script's text `script_text`.
    A project's reopening, once said, stays said for what runs inside it."""
    held = _SOURCE.get()
    if held is not None and held[0].get("kind") == "reopen":
        yield
        return
    token = _SOURCE.set((source, rules.fingerprint(script_text) if script_text is not None else None))
    try:
        yield
    finally:
        _SOURCE.reset(token)


class Files(Protocol):
    """adapters/query_history.py QueryFiles."""

    def names(self, folder: str) -> list[str]: ...

    def read(self, path: str) -> str | None: ...

    def write(self, path: str, text: str) -> None: ...

    def remove(self, path: str) -> None: ...

    def digest(self, path: str) -> str | None: ...

    def changed_at(self, path: str) -> tuple[float, str] | None: ...


@dataclass
class Run:
    """One query running: what it made, set by the work as it learns it."""

    rows: int | None = None
    table: str | None = None


class QueryHistory:
    def __init__(
        self,
        files: Files,
        project: Callable[[], str | None],
        live: Any = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._files = files
        self._project = project
        self._live = live
        self._now = now
        self._memory: list[Entry] = []  # with no project open
        self._parsed: dict[str, Entry | None] = {}  # a project's file by its path: parsed once
        self._probes: dict[str, tuple[float, list[Probe]]] = {}  # a table's sources as last asked
        self._checking: set[str] = set()
        # Bound once the services are made (bind): the open tables, where each came from, the connections, the
        # .sql files' run and Edit in Scripts, the Workbench's kernels.
        self._store: Any = None
        self._origins: Any = None
        self._connections: Any = None
        self._sql_files: Any = None
        self._kernels: Any = None
        # Told of each run kept in the open project (the project's history: a query that made a table).
        self.listeners: list[Callable[[Entry], None]] = []

    def bind(self, datasets: Any, connections: Any, sql_files: Any, kernels: Any, projects: Any) -> None:
        self._store, self._origins = datasets.ws.store, datasets.origins
        self._connections, self._sql_files, self._kernels = connections, sql_files, kernels
        projects.opened.append(self.opened)

    # ===== recording =====

    @contextlib.asynccontextmanager
    async def run(
        self,
        text: str,
        language: str = "sql",
        connection: str | None = None,
        who: str = "user",
        table: str | None = None,
        source: dict[str, Any] | None = None,
    ) -> AsyncIterator[Run]:
        """The query inside is recorded as it ends (its rows, or its error's one sentence); one inside another
        is the outer one's."""
        if _RECORDING.get():
            yield Run(table=table)
            return
        token = _RECORDING.set(True)
        started = time.perf_counter()
        run = Run(table=table)
        try:
            yield run
        except BaseException as error:
            said = str(error) or type(error).__name__
            ms = (time.perf_counter() - started) * 1000
            self.record(text, language, connection, who, None, source, ms, None, said)
            raise
        else:
            ms = (time.perf_counter() - started) * 1000
            self.record(text, language, connection, who, run.table, source, ms, run.rows)
        finally:
            _RECORDING.reset(token)

    def record(
        self,
        text: str,
        language: str = "sql",
        connection: str | None = None,
        who: str = "user",
        table: str | None = None,
        source: Mapping[str, Any] | None = None,
        ms: float = 0,
        rows: int | None = None,
        error: str | None = None,
    ) -> Entry | None:
        """One run kept (in the open project, else in memory); the oldest past the limit dropped."""
        held = _SOURCE.get()
        said = dict(source) if source else (dict(held[0]) if held else {"kind": "tab"})
        script = held[1] if held and not source else None
        project = self._project()
        if said.get("path"):
            said["path"] = _inside(str(said["path"]), project)
        try:
            found = rules.entry(
                secrets.token_hex(6), self._now(), text, language if language in rules.LANGUAGES else "sql",
                connection, said, who, ms, rows, error, table if error is None else None, script,
            )  # fmt: skip
        except rules.HistoryError:
            return None
        found = rules.with_maker(found, self.entries())
        if project:
            self._files.write(f"{_folder(project)}/{rules.file_name(found)}", rules.text_of(found))
            self._parsed[f"{_folder(project)}/{rules.file_name(found)}"] = found
        else:
            self._memory.append(found)
        self._prune(project)
        if found.table:
            self._probes.pop(found.table.casefold(), None)
        for listener in list(self.listeners) if project else []:
            with contextlib.suppress(Exception):  # a listener never fails a query
                listener(found)
        self._tell()
        return found

    def _prune(self, project: str | None) -> None:
        tables = [i.name for i in self._store.all()] if self._store is not None else []
        if not project:
            dropped = {e.id for e in rules.prune(self._memory, tables)}
            self._memory = [e for e in self._memory if e.id not in dropped]
            return
        entries = self.entries()
        for gone in rules.prune(entries, tables):
            path = f"{_folder(project)}/{rules.file_name(gone)}"
            self._files.remove(path)
            self._parsed.pop(path, None)

    def entries(self) -> list[Entry]:
        """Every run kept now: the open project's folder read again (a teammate's runs too), else memory."""
        project = self._project()
        if not project:
            return list(self._memory)
        folder = _folder(project)
        out: list[Entry] = []
        for name in self._files.names(folder):
            path = f"{folder}/{name}"
            if path not in self._parsed:
                text = self._files.read(path)
                try:
                    self._parsed[path] = rules.parse(text) if text is not None else None
                except rules.HistoryError:
                    self._parsed[path] = None  # a file this version cannot read is left alone
            found = self._parsed[path]
            if found is not None:
                out.append(found)
        return out

    def kernel_ran(self, body: Any, kernel: str) -> dict[str, Any]:
        """A Workbench kernel's SQL or DAX cell ({text, language, connection, ms, rows, error, cell?}): who
        ran it and the document it ran for come from the Workbench."""
        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            raise ValueError('Send {"text": "SELECT ...", "language": "sql"}.')
        role, document = "user", None
        if self._kernels is not None and kernel:
            role = self._kernels.runner_of(kernel)[0]
            document = self._kernels.document_of(kernel)
        cell = body.get("cell") if isinstance(body.get("cell"), int) else None
        if cell is None and self._kernels is not None and kernel:
            cell = self._kernels.cell_of(kernel)
        source: dict[str, Any] = (
            {"kind": "cell", "path": document, "cell": cell} if document else {"kind": "kernel"}
        )
        rows = body.get("rows") if isinstance(body.get("rows"), int) else None
        error = body.get("error") if isinstance(body.get("error"), str) and body["error"] else None
        ms = float(body["ms"]) if isinstance(body.get("ms"), int | float) else 0.0
        language = str(body.get("language") or "sql")
        connection = body.get("connection") if isinstance(body.get("connection"), str) else None
        found = self.record(body["text"], language, connection, role, None, source, ms, rows, error)
        return {"id": found.id if found else None}

    # ===== reading =====

    def _get(self, entry_id: str) -> Entry:
        found = next((e for e in self.entries() if e.id == entry_id), None)
        if found is None:
            raise NotFound("That query is not in the history (any more).")
        return found

    def listing(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """{search?, filter? (made, failed, agent), connection?, table?, n?}: newest first."""
        try:
            most = max(1, min(1000, int(query.get("n") or 200)))
        except (TypeError, ValueError):
            raise ValueError("n is a whole number.") from None
        filters = [f.strip() for f in str(query.get("filter") or "").split(",") if f.strip()]
        entries = self.entries()
        found = rules.search(
            entries, str(query.get("search") or ""), filters, str(query.get("connection") or ""),
            str(query.get("table") or ""), most,
        )  # fmt: skip
        now = self._now()
        return {
            "entries": [rules.brief(e, now) for e in found],
            "count": len(entries),
            "kept_in": "project" if self._project() else "memory",
            "connections": sorted({e.connection for e in entries if e.connection}, key=str.casefold),
        }

    def entry(self, entry_id: str) -> dict[str, Any]:
        """One run, its text as written and formatted for reading."""
        found = self._get(entry_id)
        return rules.brief(found, self._now()) | {"formatted": _formatted(found)}

    def copy(self, entry_id: str) -> dict[str, Any]:
        """The query's text as written (`${NAME}` never resolved): what Copy puts on the clipboard."""
        found = self._get(entry_id)
        return {"id": found.id, "text": found.text, "language": found.language}

    def table_query(self, table: str) -> dict[str, Any]:
        """A table's last making run: its query formatted, who made it and where, how out of date."""
        found = rules.last_making(self.entries(), table)
        if found is None:
            raise NotFound(f"{table} has no query in the history.")
        probes = self._probes.get(found.table.casefold() if found.table else "")
        now = self._now()
        lines = rules.staleness(found, now, self._script(found), probes[1] if probes else None)
        runs = rules.search(self.entries(), table=table, most=50)
        return {
            "table": found.table,
            "entry": rules.brief(found, now),
            "formatted": _formatted(found),
            "maker": rules.maker_words(found),
            "script": self._script_path(found),
            "checked_at": rules.iso(probes[0]) if probes else None,
            "runs": len(runs),
        } | lines

    def maker_script(self, table: str) -> str | None:
        """The .sql or Power Query file whose run last made `table`, when it is still there (a table's
        script)."""
        found = rules.last_making(self.entries(), table)
        if found is None or found.maker.get("kind") != "file":
            return None
        path = self._script_path(found)
        if path is None or not path.lower().endswith((".sql", ".pq", ".m")):
            return None
        return path if self._files.digest(path) is not None else None

    def made_words(self, table: str) -> str:
        """context.md's line for a query's table, names only: made by orders.sql, line 3; out of date: why."""
        found = rules.last_making(self.entries(), table)
        if found is None:
            return ""
        probes = self._probes.get(table.casefold())
        said = rules.staleness(found, self._now(), self._script(found), probes[1] if probes else None)
        source = found.maker
        name = str(source.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1]
        if name and source.get("kind") in ("file", "cell"):
            where = f", line {source['line']}" if source.get("line") else ""
            where = f", cell {source['cell']}" if source.get("cell") else where
            made = f"made by {code(name)}{where}"
        else:
            made = "made by " + rules.where_from(source)
        return f"{made}; out of date: {said['reason']}" if said["stale"] else made

    def stale(self) -> dict[str, Any]:
        """Each open table out of date by its script or its source, with the reason (the tabs' marks)."""
        if self._store is None:
            return {"tables": {}}
        entries = self.entries()
        out: dict[str, str] = {}
        now = self._now()
        for info in self._store.all():
            found = rules.last_making(entries, info.name)
            if found is None:
                continue
            probes = self._probes.get(info.name.casefold())
            said = rules.staleness(found, now, self._script(found), probes[1] if probes else None)
            if said["stale"]:
                out[info.name] = said["reason"]
        return {"tables": out}

    def _script_path(self, found: Entry) -> str | None:
        """The full path of the script a run came from (None: it came from none)."""
        path = found.maker.get("path")
        if not isinstance(path, str) or not path:
            return None
        project = self._project()
        if project and not (path.startswith("/") or path[1:3] in (":\\", ":/")):
            return f"{project.rstrip('/')}/{path}"
        return path

    def _script(self, found: Entry) -> Script:
        path = self._script_path(found)
        if path is None or found.maker.get("kind") not in ("file", "cell"):
            return Script("none")
        if found.script is None:
            return Script("none", path)
        now = self._files.digest(path)
        if now is None:
            return Script("gone", path)
        return Script("same" if now == found.script else "changed", path)

    # ===== whether the source changed (off the loop, as the project opens and on Check now) =====

    async def opened(self, folder: str, extra: Mapping[str, Any]) -> None:
        """A project opened: each of its query tables' sources asked, in the background."""
        background.keep(self.check_all(), "the query history's look at the sources")

    async def check_all(self) -> dict[str, Any]:
        entries = self.entries()
        names = [i.name for i in self._store.all()] if self._store is not None else []
        for name in names:
            found = rules.last_making(entries, name)
            if found is not None:
                await self._check(found)
        self._tell()
        return self.stale()

    async def check(self, table: str) -> dict[str, Any]:
        """Check now: the table's sources asked again; its query and staleness."""
        found = rules.last_making(self.entries(), table)
        if found is None:
            raise NotFound(f"{table} has no query in the history.")
        await self._check(found)
        self._tell()
        return self.table_query(table)

    async def _check(self, found: Entry) -> None:
        key = (found.table or "").casefold()
        if key in self._checking:
            return
        self._checking.add(key)
        try:
            probes = await self._sources(found, 0)
            self._probes[key] = (self._now(), probes[:MOST_PROBES])
        finally:
            self._checking.discard(key)

    async def _sources(self, found: Entry, depth: int) -> list[Probe]:
        if found.language == "m":
            return [Probe(found.table or "Power Query", why="a Power Query's sources are not asked yet")]
        if found.connection:
            name = found.connection.split("/", 1)[0]
            if found.language == "dax":
                return [await self._connection_probe(name, "")]
            dialect = self._dialect(name)
            plain, _ = rules.names_in(found.text, dialect)
            if not plain:
                return [Probe(name, why="its query names no table the app could tell")]
            return [await self._connection_probe(name, t) for t in plain[:MOST_PROBES]]
        plain, connections = rules.names_in(found.text)
        probes = [await self._open_table_probe(t, found, depth) for t in plain[:MOST_PROBES]]
        probes += [await self._connection_probe(c, t) for c, t in connections[:MOST_PROBES]]
        return probes

    def _dialect(self, name: str) -> str:
        try:
            blade = self._connections.blade(name)[0]
        except Exception:  # a connection gone: DuckDB's reading
            return "duckdb"
        from swissarmybench.domain import catalogs

        return catalogs.sqlglot_name(str(blade.dialect or "")) or "duckdb"

    async def _open_table_probe(self, name: str, found: Entry, depth: int) -> Probe:
        if self._store is None or self._store.get(name) is None:
            return Probe(name, why=f"{name} is not open")
        again = rules.last_making([e for e in self.entries() if e.source.get("kind") != "reopen"], name)
        if again is not None and again.ran_at > found.ran_at:
            return Probe(name, again.ran_at, "was made again")
        origin = self._origins.get(name)
        if origin.kind in ("file", "dropped") and origin.path:
            said = await asyncio.to_thread(self._files.changed_at, origin.path)
            label = origin.path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
            if said is None:
                return Probe(label, why=f"{label} is not there any more")
            return Probe(label, said[0], said[1])
        if origin.kind == "connection" and origin.connection and origin.place:
            return await self._connection_probe(origin.connection.split("/", 1)[0], origin.place[2])
        if origin.kind == "query" and again is not None and depth < PROBE_DEPTH:
            deeper = await self._sources(again, depth + 1)
            newer = [p for p in deeper if p.changed_at is not None]
            return (
                max(newer, key=lambda p: p.changed_at or 0.0)
                if newer
                else Probe(name, why=f"{name}'s sources cannot say")
            )
        return Probe(name, why=f"{name} came from {origin.label() or 'Python'}, which cannot say")

    async def _connection_probe(self, name: str, table: str) -> Probe:
        label = f"{name} · {table}" if table else name
        try:
            blade = self._connections.blade(name)[0]
        except Exception:
            return Probe(label, why=f"there is no connection called {name}")
        how, sql, why = connection_kinds.source_changed(blade.template or blade.dialect)
        if how != "sql" or not table:
            return Probe(
                label, why=why or f"{name}'s files are read through its connection, not looked at here"
            )
        query = sql.format(table="'" + table.replace("'", "''") + "'")
        try:
            read = await self._connections.read_query(blade.name, query, {})
            value = (
                read.table.column(0)[0].as_py() if read.table.num_rows and read.table.num_columns else None
            )
        except Exception as error:
            return Probe(label, why=first_sentence(str(error) or type(error).__name__))
        at = _epoch(value)
        return (
            Probe(label, at, "changed")
            if at is not None
            else Probe(label, why="it gave no time for this table")
        )

    # ===== the actions =====

    async def open_script(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{id} or {table}: the query as a script. Its own file when it is still there (at its line), else a
        new scripts/<table>.sql made from it (named first, never over a file)."""
        found = self._pick(body)
        path = self._script_path(found)
        if path is not None and found.maker.get("kind") == "file" and self._files.digest(path) is not None:
            return {"path": path, "line": found.maker.get("line") or 1, "made": False}
        if self._sql_files is None:
            raise Refused("Scripts cannot be made here.")
        if found.language == "m":
            raise NotFound("Its Power Query file is gone: the query is in the history to copy.")
        made: dict[str, Any] = await self._sql_files.from_history(
            found.table or "query", found.text, found.connection, who
        )
        return made | {"line": 1}

    def diff(self, query: Mapping[str, Any]) -> dict[str, Any]:
        """{a, b?}: the query as it ran (a) beside its script now, or a newer run of the same table (b)."""
        older = self._get(str(query.get("a") or ""))
        right: dict[str, Any]
        if query.get("b"):
            newer = self._get(str(query["b"]))
            if (older.table or "").casefold() != (newer.table or "").casefold() or not older.table:
                raise ValueError("Two runs are compared only when they made the same table.")
            if newer.ran_at < older.ran_at:
                older, newer = newer, older
            right = {
                "label": "A later run",
                "when": rules.iso(newer.ran_at),
                "text": newer.text,
                "id": newer.id,
            }
        else:
            path = self._script_path(older)
            if path is None or older.maker.get("kind") != "file":
                raise NotFound("This query came from no script to compare it with.")
            text = self._files.read(path)
            if text is None:
                raise NotFound(f"{path.rsplit('/', 1)[-1]} is gone: nothing to compare with.")
            name = path.rsplit("/", 1)[-1]
            line = older.maker.get("line")
            now = statement_at(text, line) if older.language == "sql" and isinstance(line, int) else None
            if now is not None:  # the statement at its line now: what ran is one statement of the file
                text, name = now.text, f"{name} now, line {now.line}"
            else:
                name = f"{name} now"
            right = {"label": name, "when": None, "text": text.rstrip() + "\n", "path": path}
        left = {
            "label": "As it ran",
            "when": rules.iso(older.ran_at),
            "text": older.text.rstrip() + "\n",
            "id": older.id,
        }
        suffix = ".pq" if older.language == "m" else ".sql"
        return rules.diff_counts(left["text"], right["text"]) | {
            "left": left,
            "right": right,
            "file": f"{older.table or 'query'}{suffix}",
            "language": older.language,
        }

    async def run_again(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{id} or {table}: the query run again as its table, the table's steps kept (the .sql file's run)."""
        found = self._pick(body)
        if not found.table:
            raise Refused("This query made no table: Open as script to run it.")
        if found.language != "sql":
            raise Refused("Run a Power Query or DAX query again from its file or its cell.")
        if self._sql_files is None:
            raise Refused("Queries cannot be run again here.")
        body = {"text": found.text, "table": found.table, "connection": found.connection or ""}
        with from_source(dict(found.maker), found.text if found.script else None):
            ran: dict[str, Any] = await self._sql_files.run(body, who)
            return ran

    def _pick(self, body: Any) -> Entry:
        if isinstance(body, Mapping) and isinstance(body.get("id"), str) and body["id"]:
            return self._get(body["id"])
        if isinstance(body, Mapping) and isinstance(body.get("table"), str) and body["table"]:
            found = rules.last_making(self.entries(), body["table"])
            if found is None:
                raise NotFound(f"{body['table']} has no query in the history.")
            return found
        raise ValueError('Send {"id": a history entry\'s id} or {"table": its name}.')

    def _tell(self) -> None:
        if self._live is None:
            return
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop()
            background.keep(self._send(), "the query_history notice")

    async def _send(self) -> None:
        with contextlib.suppress(Exception):
            await self._live.broadcast({"type": "query_history"} | self.stale())


def _folder(project: str) -> str:
    return f"{project.rstrip('/').rstrip(chr(92))}/{rules.FOLDER}"


def _inside(path: str, project: str | None) -> str:
    """A path relative to the project when it is inside it (forward slashes), else as given."""
    if not project:
        return path
    from swissarmybench.domain.project_paths import relative_in

    found = relative_in(path, project)
    return found if found else path


def _formatted(found: Entry) -> str:
    if found.language != "sql":
        return found.text
    return format_sql(found.text, "")


def _epoch(value: Any) -> float | None:
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value).timestamp()
        except ValueError:
            return None
    return None
