"""Ports: what the service layer needs from outside, as protocols the adapters satisfy.

A use case names the ports it needs in its constructor (or its arguments); bootstrap.py hands it the
concrete adapters. Nothing here imports an adapter, so a test can pass a fake.

These are the ports several features share. A port only one feature uses sits beside that feature's
use cases: `TableReader` (datasets.py), `ExportWriter` (export.py), `Catalogs` (catalogs.py), `Blades`
(blades.py), `BladeShelf` (agent.py), `Notebook` (notebook.py), `ModelLibrary` (relationships.py).

`Approvals` is the one way a use case waits for the user's Allow on what the agent asks to do (the golden
rule's safety exception, written once: services/agent.py's Approvals is the real one).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, AbstractContextManager, asynccontextmanager
from typing import Any, Protocol, TypeVar

from swissarmybench.domain.codegen import Outcome, Pasted
from swissarmybench.domain.datasets import Column, DatasetInfo, Opened
from swissarmybench.domain.grids import Window
from swissarmybench.domain.steps import CompiledView, Step, ViewSettings

T = TypeVar("T")

# Worker priorities: lower runs first.
INTERACTIVE: int = 0  # grid windows and counts
BACKGROUND: int = 5  # profiles, SQL box, exports
AGENT: int = 8  # MCP queries


class SqlSession(Protocol):
    """One conversation with the engine: run SQL, read rows. A DuckDB cursor is one."""

    @property
    def description(self) -> Sequence[Any] | None: ...

    def execute(self, query: Any, parameters: object = None, /) -> Any: ...

    def fetchone(self) -> tuple[Any, ...] | None: ...

    def fetchall(self) -> list[Any]: ...

    def fetchmany(self, size: int = 1, /) -> list[Any]: ...

    def interrupt(self) -> None: ...


class Views(Protocol):
    """A dataset run through a grid's steps: the compiled view, its windows and counts, and the
    relation other queries read it by (the view cache, adapters/views.py)."""

    def adapted(self, cursor: SqlSession) -> SqlSession:
        """The cursor with its rows only through the adapter (a grid's queries: windows, counts, profiles,
        analyses, the SQL box)."""
        ...

    def compile(
        self, cursor: SqlSession, info: DatasetInfo, steps: list[Step], settings: ViewSettings
    ) -> CompiledView: ...

    def window(
        self,
        cursor: SqlSession,
        info: DatasetInfo,
        steps: list[Step],
        settings: ViewSettings,
        start: int,
        end: int,
        upto: int | None = None,
    ) -> Window: ...

    def row_count(
        self,
        cursor: SqlSession,
        info: DatasetInfo,
        steps: list[Step],
        settings: ViewSettings,
        upto: int | None = None,
    ) -> int: ...

    def positioned_sql(
        self,
        cursor: SqlSession,
        info: DatasetInfo,
        steps: list[Step],
        settings: ViewSettings,
        upto: int | None = None,
    ) -> tuple[str, tuple[Column, ...]]: ...

    def reading(
        self,
        cursor: SqlSession,
        info: DatasetInfo,
        steps: list[Step],
        settings: ViewSettings,
        upto: int | None = None,
        ordered: bool = False,
    ) -> AbstractContextManager[str]: ...

    def rows_sql(
        self,
        cursor: SqlSession,
        info: DatasetInfo,
        steps: list[Step],
        settings: ViewSettings,
        upto: int | None = None,
    ) -> str: ...

    def step_counts(
        self, cursor: SqlSession, info: DatasetInfo, steps: list[Step], settings: ViewSettings
    ) -> list[int]: ...

    def cell(
        self,
        cursor: SqlSession,
        info: DatasetInfo,
        steps: list[Step],
        settings: ViewSettings,
        row: int,
        column: str,
    ) -> Any: ...

    def forget_dataset(self, name: str) -> None: ...


class CodeVerifier(Protocol):
    """Run copied code the way the user will, over `table` as it was pushed, and compare what it
    assigns with the rows the grid shows."""

    def verify(
        self,
        pasted: Pasted,
        session: SqlSession,
        table: str,
        expected_names: list[str],
        expected: list[list[Any]],
    ) -> Outcome: ...


class Datasets(Protocol):
    """The open datasets: each one a table in the locked database (adapters/datasets.py)."""

    @property
    def used_bytes(self) -> int: ...

    @property
    def max_total_bytes(self) -> int: ...

    @property
    def max_datasets(self) -> int: ...

    def replace(
        self,
        name: str,
        table: Any,
        source_kind: str,
        query: str | None = None,
        opened: Opened | None = None,
    ) -> DatasetInfo: ...

    def close(self, name: str) -> bool: ...

    def rename(self, old: str, new: str) -> DatasetInfo: ...

    def get(self, name: str) -> DatasetInfo | None: ...

    def all(self) -> list[DatasetInfo]: ...

    def cursor(self) -> Any:
        """A new session with the engine (a `SqlSession`; `Any` here because the engine's own cursor
        has a wider `execute` than the protocol spells out)."""
        ...


class Jobs(Protocol):
    """The worker pool: run `fn(*args)` off the event loop; a lower priority number runs first."""

    async def run(self, priority: int, fn: Callable[..., T], *args: Any) -> T: ...


class Audit(Protocol):
    """The audit log: who did what to which dataset, never a cell value."""

    def write(
        self,
        actor: str,
        action: str,
        dataset: str | None = None,
        query: str | None = None,
        rows: int | None = None,
        **details: Any,
    ) -> None: ...

    def tail(self, limit: int = 200, actor: str | None = None) -> list[dict[str, Any]]: ...


class QueryRun(Protocol):
    """One query running (services/query_history.py): its count of rows and the table it made."""

    rows: int | None
    table: str | None


class QueryRecorder(Protocol):
    """The query history: every query that runs through the app, recorded as it ends (its text as written)."""

    def run(
        self,
        text: str,
        language: str = "sql",
        connection: str | None = None,
        who: str = "user",
        table: str | None = None,
        source: dict[str, Any] | None = None,
    ) -> AbstractAsyncContextManager[QueryRun]: ...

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
    ) -> Any: ...

    def made_words(self, table: str) -> str: ...


class NoHistory:
    """No history (a test's workspace): every run goes unrecorded."""

    @asynccontextmanager
    async def run(
        self,
        text: str,
        language: str = "sql",
        connection: str | None = None,
        who: str = "user",
        table: str | None = None,
        source: dict[str, Any] | None = None,
    ) -> AsyncIterator[QueryRun]:
        yield _Unrecorded()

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
    ) -> Any:
        return None

    def made_words(self, table: str) -> str:
        return ""


class _Unrecorded:
    rows: int | None = None
    table: str | None = None


class Notifier(Protocol):
    """The open pages and VS Code windows: tell them, and ask what they show."""

    # Told when one of the app's windows comes to the front (a feature's look on focus: Releases).
    focused: list[Callable[[], None]]

    async def broadcast(self, message: dict[str, Any]) -> None: ...

    async def dataset_updated(self, dataset: str, version: int) -> None: ...

    def shown_or_opening(self, grid: str) -> bool: ...

    async def ask_opener(self, url: str) -> bool: ...

    def page_open(self) -> bool: ...

    def workbench_open(self, page: str | None = None) -> bool: ...

    def catalog_open(self) -> bool: ...

    async def tell_workbench(self, message: dict[str, Any], page: str | None = None) -> int: ...


class Approvals(Protocol):
    """The user's Allow for what the agent asks to do (the page's approval prompt).

    `allowed` returns at once for the user (their click was their word) and, for the agent, asks the user
    and returns once they allow it; declined or unanswered (three minutes) it raises Refused with one
    sentence, `refusals.declined(otherwise)`: "The user declined (or did not answer): <otherwise>."
    `subject` is what it is about (a project, an API, a table), `action` the request in a few words,
    `detail` what the user reads before they answer, `otherwise` what stays as it is. `even_the_user`
    asks whoever called (an Allow that is remembered, as Discover's)."""

    async def allowed(
        self,
        who: str,
        *,
        subject: str,
        action: str,
        detail: str,
        otherwise: str,
        even_the_user: bool = False,
    ) -> None: ...


class Dashboards(Protocol):
    """Saved Sandboxes: each name's versions, oldest first, each the cards as they were drawn."""

    def names(self) -> list[dict[str, Any]]: ...

    def read(self, name: str) -> dict[str, Any] | None: ...

    def add_version(self, name: str, cards: list[dict[str, Any]], saved: str) -> int: ...

    def delete(self, name: str) -> bool: ...


class ThemeShelf(Protocol):
    """The user's imported Visualizations themes, one file each (as themes.read_theme reads them)."""

    def all(self) -> list[dict[str, Any]]: ...

    def write(self, theme_id: str, file: dict[str, Any]) -> None: ...

    def delete(self, theme_id: str) -> bool: ...
