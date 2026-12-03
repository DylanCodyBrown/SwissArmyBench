""".sql files on the Scripts page (the owner, 2026-11-24: "also we should allow .sql files" / "then when you
run the file, it adds the table and opens the grid back on the grid menu" / "sql authorship will have one
place in scripts and not on the grid menu"; domain/sql_files.py the rules).

run: the file's one query (Run file) or the statement under the cursor (Run selection) becomes the open table
named after the file, through the same two paths the Tables page's query tab used: DuckDB over the open tables
(services/datasets.py build_from_query) or the connection's own SQL (services/connection_swap.py new_query). A
run again replaces that table; its grid, and so its steps, stay. A failure says the file's line it points at.

for_table: every open table's script (the owner, 2026-12-03: "every table should have a sql script of some
kind to attach to even if that is a select * from"; domain/table_scripts.py): the file whose run last made it,
else the project's scripts/<table>.sql (the app's own folder with no project open), written only when it is
not there yet, from its query or, for a table no query made, a pointer to its file or `SELECT * FROM <table>`;
the path to open. A table's script run again: a file pointer reads the file again (Open a file as a table's
way), `SELECT * FROM <table>` alone shows the table as it is, and files named in a bigger query are read by
the app (DuckDB stays locked) and named under an alias.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from typing import Any, Protocol

from swissarmybench.domain import refusals, table_scripts
from swissarmybench.domain import sql_files as rules
from swissarmybench.domain import workbook_queries as workbook_rules
from swissarmybench.domain.variable_refs import MissingVariables
from swissarmybench.services.m_files import PowerQueryFiles
from swissarmybench.services.query_history import from_source
from swissarmybench.services.workbook_queries import WorkbookQueries
from swissarmybench.services.workspace import NotFound, Workspace

ConnectionQuery = Callable[[str, Any, str], Awaitable[dict[str, Any]]]


class Tables(Protocol):
    """services/datasets.py's DatasetService: the "+" tab's query, and where each table came from."""

    origins: Any

    async def build_from_query(
        self,
        name: str,
        text: str,
        replace: bool,
        who: str,
        tables: Any = None,
        origin: Any = None,
        own: bool = False,
    ) -> dict[str, Any]: ...

    async def load_file(
        self, name: str, path: str, sheet: str | None, new_grid: bool, who: str
    ) -> dict[str, Any]: ...

    async def read_pointer(self, path: str, sheet: str | None) -> Any: ...


class Files(Protocol):
    """adapters/workbench.py's Documents: the Workbench's files."""

    def read(self, path: str) -> tuple[str, str, float]: ...

    def write(
        self, path: str, text: str, force: bool = False, make_folder: bool = False
    ) -> tuple[str, float]: ...

    def exists(self, path: str) -> bool: ...

    def made_default_folder(self) -> str: ...


class Projects(Protocol):
    """services/sab_projects.py's SabProjects: the open project (its folder), or None."""

    current: Any


class Swap(Protocol):
    """services/connection_swap.py's ConnectionSwap: a new table from a query on a connection."""

    async def new_query(self, name: str, body: Any, who: str = ...) -> dict[str, Any]: ...


class CodeFiles(Protocol):
    """services/code_files.py: the file_changed notice."""

    async def touched(self, path: str, who: str) -> Any: ...


class SqlFiles:
    def __init__(
        self,
        ws: Workspace,
        tables: Any,
        swap: Swap,
        files: Any,
        projects: Any,
        code_files: CodeFiles,
        connections: Any,
        hooks: Any,
    ) -> None:
        self.ws = ws
        self._tables: Tables = tables
        self._connection_query: ConnectionQuery = swap.new_query
        self._files: Files = files
        self._projects: Projects = projects
        self._touched = code_files.touched
        # The file whose run last made a table (services/query_history.py maker_script; set by bootstrap).
        self.maker_of: Callable[[str], str | None] = lambda table: None
        # The Scripts page's other query language (the owner, 2026-11-27): a Power Query file's run, held here
        # as a text document's service is held by the Workbench. New file's "Import Power BI queries…" is
        # its maker; a project's table a query of it made is run again by it.
        self.power_query = PowerQueryFiles(ws, tables, connections, files, projects, code_files.touched)
        hooks.new_file_makers["powerquery_import"] = self.power_query.import_new
        projects.power_query = self.power_query.reopen
        # A workbook's own Power Query as one linked file (the owner, 2026-11-28): held by the Power Query
        # service, whose run reads the linked workbook's tables.
        self.power_query.workbooks = WorkbookQueries(
            ws, files, projects, code_files.touched, connections.approvals
        )
        hooks.new_file_makers[workbook_rules.TYPE] = self.power_query.workbooks.open_new

    async def run(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path?, text?, connection?, line?, selection?, table?}: the file's query run; its table built.
        The text
        sent wins over the file's (the page's unsaved edits); with none, the file is read. `connection` sent
        (even "", the open tables) wins over the file's header. `line`: Run selection there (the selected
        text,
        else the statement at the line); none: Run file."""
        if not isinstance(body, dict):
            raise ValueError(
                'Send {"path": "orders_by_month.sql"} or {"text": "SELECT ...", "table": "..."}.'
            )
        path = body.get("path") if isinstance(body.get("path"), str) and body["path"].strip() else None
        text = body.get("text")
        if not isinstance(text, str):
            if path is None:
                raise ValueError('Send the file\'s "path" or its "text".')
            try:
                text = self._files.read(path)[0]
            except FileNotFoundError as error:
                raise NotFound(str(error)) from None
        given = body.get("connection")
        connection = (given.strip() or None) if isinstance(given, str) else rules.connection_of(text)
        line = body.get("line") if isinstance(body.get("line"), int) and body["line"] > 0 else None
        selection = body.get("selection") if isinstance(body.get("selection"), str) else None
        table = body.get("table") if isinstance(body.get("table"), str) and body["table"].strip() else None
        name = rules.table_name(table or path)
        statement = rules.to_run(text, selection, line)
        # The query history: this file and this line (no file: whoever called says, else the "+" tab's).
        told = (
            from_source({"kind": "file", "path": path, "line": statement.line}, text)
            if path
            else nullcontext()
        )
        try:
            with told:
                if connection:
                    built = await self._connection_query(
                        name, {"connection": connection, "sql": statement.text, "replace": True}, who
                    )
                else:
                    built = await self._run_open(name, statement.text, path, who)
        except (MissingVariables, refusals.Explained):
            raise  # their own fixes (Set it, Sign in) said as they are
        except Exception as error:
            said = str(error) or type(error).__name__
            raise rules.SqlFileError(
                refusals.first_sentence(said), rules.error_line(said, statement), said
            ) from None
        self.ws.audit.write(who, "sql_file_run", path or name, table=name, connection=connection or None)
        return built | {
            "table": name,
            "connection": connection,
            "line": statement.line,
            "end_line": statement.end_line,
        }

    def _project(self) -> str | None:
        current = self._projects.current
        return current.folder if current is not None else None

    async def _run_open(self, name: str, sql: str, path: str | None, who: str) -> dict[str, Any]:
        """A query over the open tables as the table `name`: a file pointer alone reads the file again, the
        table's own `SELECT * FROM <name>` shows it as it is, files a bigger query names are read first."""
        project = self._project()
        folder = os.path.dirname(path) if path else None
        pointer = table_scripts.only_file(sql)
        if pointer is not None:
            used = table_scripts.resolved(pointer.path, project, folder)
            loaded = await self._tables.load_file(name, used, pointer.sheet, False, who)
            info = self.ws.store.get(name)
            return loaded | {"rows": info.row_count if info is not None else None}
        if table_scripts.reads_only(sql, name) and (shown := self.ws.store.get(name)) is not None:
            grid = self.ws.grids.first_for(name) or self.ws.grids.create(name)
            await self.ws.live.broadcast({"type": "grid_shown", "grid": grid.id, "dataset": name})
            return {"dataset": name, "grid": grid.id, "version": shown.version, "rows": shown.row_count}
        pointers = table_scripts.file_names(sql)
        if not pointers:
            return await self._tables.build_from_query(name, sql, True, who, own=True)
        read = {}
        for index, each in enumerate(pointers, start=1):
            used = table_scripts.resolved(each.path, project, folder)
            read[table_scripts.file_alias(index)] = await self._tables.read_pointer(used, each.sheet)
        aliased = table_scripts.with_aliases(sql, pointers)
        return await self._tables.build_from_query(name, aliased, True, who, tables=read, own=True)

    async def for_table(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{table}: an open table's script (every table has one, 2026-12-03): the file whose run last made it,
        else scripts/<table>.sql, written when it is not there yet (from its query, else a pointer to its file
        or `SELECT * FROM <table>`); {path, made, connection, table}."""
        table = body.get("table") if isinstance(body, dict) else None
        if not isinstance(table, str) or not table.strip():
            raise ValueError('Send {"table": "orders_by_month"}.')
        if self.ws.store.get(table) is None:
            raise NotFound(f"{table} is not open.")
        origin = self._tables.origins.get(table)
        if origin is not None and origin.m:  # a Power Query file's query: its own file
            return await self.power_query.for_table(table, origin, who)
        maker = self.maker_of(table)
        if maker is not None:
            return {"path": maker, "made": False, "connection": None, "table": table}
        queried = (
            origin is not None and origin.kind in ("query", "connection") and origin.sql and not origin.dax
        )
        connection = origin.connection if origin is not None and origin.kind == "connection" else None
        project = self._project()
        base = project.rstrip("\\/") + "/scripts" if project else self._files.made_default_folder()
        path = f"{base}/{rules.file_name(table)}"
        made = False
        if not self._files.exists(path):
            text = (
                rules.file_for(table, origin.sql, connection)
                if queried and origin is not None
                else table_scripts.script_for(table, origin, project)
            )
            path = self._files.write(path, text, make_folder=True)[0]
            made = True
            await self._touched(path, who)
            self.ws.audit.write(who, "sql_file_made", path, table=table)
        return {"path": path, "made": made, "connection": connection, "table": table}

    async def from_history(
        self, table: str, text: str, connection: str | None, who: str = "user"
    ) -> dict[str, Any]:
        """A query of the history as a new .sql file (Open as script, its own file gone): scripts/<table>.sql,
        or <table>_2.sql when that name is taken (never over a file); {path, made: true}."""
        current = self._projects.current
        project = current.folder if current is not None else None
        base = project.rstrip("\\/") + "/scripts" if project else self._files.made_default_folder()
        stem = rules.table_name(table)
        path = f"{base}/{stem}.sql"
        number = 2
        while self._files.exists(path):
            path, number = f"{base}/{stem}_{number}.sql", number + 1
        path = self._files.write(path, rules.file_for(stem, text, connection), make_folder=True)[0]
        await self._touched(path, who)
        self.ws.audit.write(who, "sql_file_made", path, table=table)
        return {"path": path, "made": True, "connection": connection, "table": table}
