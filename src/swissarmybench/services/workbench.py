"""The Workbench (Plans/workbench-and-connections.plan.md): notebooks and scripts, opened and saved,
and the IPython kernels that run them. The user and the agent alike (the owner's golden rule,
2026-11-14: whatever the user can do, the agent can do through the MCP, running code included); the
audit log names who did each."""

from __future__ import annotations

import asyncio
import json
import secrets as tokens
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from typing import Any, Protocol

from swissarmybench.domain import changes as change_rules
from swissarmybench.domain import (
    code_tree,
    dictionary,
    errors,
    html_cells,
    notebook_flow,
    project_paths,
    project_python,
    workbench_pages,
)
from swissarmybench.domain import environments as envs
from swissarmybench.domain import notebooks as rules
from swissarmybench.domain import project_guard as guard_rules
from swissarmybench.domain.datasets import validate_name
from swissarmybench.services.changes import raised
from swissarmybench.services.hooks import AppDocument, Hooks
from swissarmybench.services.text_documents import TextDocuments
from swissarmybench.services.workspace import Conflict, NotFound, Workspace

MAX_KERNELS: int = 12
# How long a kernel outlives the Workbench window that started it (a reload or a slip keeps it a minute).
ORPHAN_SECONDS: float = 60.0
# A document moving to another Workbench window (handoffs): how long it waits to be taken.
HANDOFF_SECONDS: float = 120.0
MAX_HANDOFFS: int = 20


class Documents(Protocol):
    default_folder: Any

    def read(self, path: str) -> tuple[str, str, float]: ...

    def modified(self, path: str) -> float | None: ...

    def write(self, path: str, text: str, force: bool = False) -> tuple[str, float]: ...

    def recent(self) -> list[dict[str, Any]]: ...

    def remember(self, path: str, when: float) -> None: ...

    def forget(self, path: str) -> bool: ...

    def environment(self, path: str) -> str | None: ...

    def remember_environment(self, path: str, python: str) -> None: ...

    def forget_environment(self, path: str) -> None: ...

    def scratch(self, text: str) -> str: ...

    def made_default_folder(self) -> str: ...

    def move(self, path: str, to: str) -> str: ...

    def read_bytes(self, path: str, most: int) -> bytes: ...

    def write_bytes(self, path: str, data: bytes) -> tuple[str, bool]: ...


class Kernel(Protocol):
    python: str

    def execute(
        self, code: str, silent: bool = False, stdin: bool = True
    ) -> AsyncIterator[dict[str, Any]]: ...

    async def complete(self, code: str, offset: int) -> dict[str, Any]: ...

    async def is_complete(self, code: str) -> dict[str, Any]: ...

    def answer_input(self, value: str) -> None: ...

    async def alive(self) -> bool: ...

    async def inspect(self, code: str, offset: int) -> str: ...

    def idle(self) -> bool: ...

    async def evaluate(self, expression: str) -> Any: ...

    async def variables(self, env_names: list[str]) -> dict[str, Any] | None: ...

    async def html_marks(self, names: list[str]) -> dict[str, Any] | None: ...

    async def lineage_values(self, names: list[str]) -> dict[str, Any] | None: ...

    async def grid(self, expression: str, name: str) -> str | None: ...

    async def structure(self, name: str) -> Any: ...

    async def interrupt(self) -> None: ...

    async def restart(self) -> None: ...

    async def shutdown(self) -> None: ...


class Kernels(Protocol):
    async def start(self, python: str, folder: str | None, environ: dict[str, str]) -> Kernel: ...

    def check_python(self, python: str) -> dict[str, Any]: ...

    def candidates(self, folders: list[str]) -> list[str]: ...

    def create_environment(
        self, folder: str, version: str | None, packages: list[str]
    ) -> AsyncIterator[dict[str, Any]]: ...

    def beside(self, folder: str) -> str | None: ...


class Workbench:
    def __init__(
        self,
        ws: Workspace,
        documents: Documents,
        kernels: Kernels,
        environ: Mapping[str, str],
        now: Callable[[], float],
        folder_of: Callable[[str], str],
        secret_names: Callable[[], list[str]] = list,
        vault_environment: Callable[[], Awaitable[tuple[dict[str, str], list[str]]]] | None = None,
        hooks: Hooks | None = None,
        library_item: Callable[[str], dict[str, str] | None] = lambda path: None,
    ) -> None:
        self.ws = ws
        self._documents = documents
        self._library_item = library_item  # the library's connection or key vault kept in a file: name, kind
        # Text documents: a Markdown file's blocks, a preview's pictures (services/text_documents.py).
        self.text = TextDocuments(documents.read, self.save, documents)
        self._kernels = kernels
        self._environ = environ
        self._now = now
        self._folder_of = folder_of  # a file's folder (pathlib lives in the adapters)
        # The environment variables vaults, secret blades and connection passwords use (names only).
        self._secret_names = secret_names
        # Every vault's entries (variable -> value) and the vaults that failed, read as a kernel starts: the
        # values go into that kernel's environment and nowhere else (never in an answer, never saved).
        self._vault_environment = vault_environment
        # The variables the vaults set at the last kernel start (names only): a vault that loads every
        # secret names them only when it runs, and the Variables pane lists them.
        self._vault_names: set[str] = set()
        # Told when a kernel stops (set_kernel_stopped: its connection slots go back).
        self._kernel_stopped: Callable[[str], Awaitable[None]] | None = None
        # Each kernel's runs still going, in order: who started each ("user" or "agent") and the document
        # it runs for (the project's one session runs every document's).
        self._runs: dict[str, list[tuple[str, str | None]]] = {}
        self._cells: dict[str, int | None] = {}  # each kernel's cell running now, or last (by its number)
        # One Python per project (the owner, 2026-11-21; domain/project_python.py): the open project's
        # folder and its Python (services/project_python.py's session; None: no project), the ONE kernel
        # every document of the project runs in, and the documents that joined it.
        self.project: Callable[[], tuple[str, str] | None] = lambda: None
        # A document opened with a Python remembered for it alone, in a project: read once and offered
        # (services/project_python.py's moved); None: nothing to say.
        self.moved_environment: Callable[[str, str], dict[str, Any] | None] | None = None
        self._session: str | None = None
        self._session_documents: list[str] = []
        self._session_start = asyncio.Lock()
        # An extension's part (services/hooks.py): which cells are shown live, an app's own file.
        self._hooks = hooks or Hooks()
        self._running: dict[str, Kernel] = {}
        # The Workbench window that started each kernel, and since when that window has been gone.
        self._owner: dict[str, str] = {}
        self._gone_since: dict[str, float] = {}
        # The document each kernel was started for (a table it sends was made there: a project
        # says so, services/sab_projects.py).
        self._documents_of: dict[str, str] = {}
        # Documents moving between Workbench windows, by their one-time id (memory only).
        self._handoffs: dict[str, dict[str, Any]] = {}

    # ===== a notebook's run order: its stale cells and its outline (domain/notebook_flow.py) =====

    def flow(self, body: Any) -> dict[str, Any]:
        """{"cells": [{"number", "kind", "source", "ran", "order", "name"?}]}: each Python cell's makes,
        reads and state (notRun, edited, outOfDate with `because`, current), and the Outline."""
        sent = body.get("cells") if isinstance(body, dict) else None
        cells = notebook_flow.flow(notebook_flow.read_cells(sent))
        return {"cells": [c.to_json() for c in cells], "outline": notebook_flow.outline(sent or [])}

    # ===== files =====

    def _app_document(self) -> AppDocument:
        """An app's own file is the feature's that makes apps (Streamlit, built in; none wired: said)."""
        if self._hooks.app_document is None:
            raise NotFound("A Streamlit app's file cannot be opened here: Streamlit did not start.")
        return self._hooks.app_document

    def home(self) -> dict[str, Any]:
        """Where Save as starts, and the recent files, each with what its card may do (`delete`: "trash",
        "library" with its library_name and library_kind, or None: only Remove from Recent). Reads the disk:
        off the event loop."""
        project = self.project()
        folder = project[0] if project is not None else None
        recent = [r | self._card(r["path"], folder, r["exists"]) for r in self._documents.recent()]
        return {"folder": str(self._documents.default_folder), "recent": recent}

    def _card(self, path: str, folder: str | None, there: bool) -> dict[str, Any]:
        """What a recent file's card may do: `delete` "trash" for a file of the user's own in the open
        project (the Scripts page's Delete, services/script_ide.py), "library" for the library's connection or
        key vault kept in it (the Connections page's Remove: its `library_name` and `library_kind`), else None
        (only off the recent list)."""
        relative = project_paths.relative_in(path, folder) if folder else None
        if there and code_tree.own_file(relative):
            return {"delete": "trash", "library_name": None, "library_kind": None}
        item = self._library_item(path) if there else None
        if item is None:
            return {"delete": None, "library_name": None, "library_kind": None}
        return {"delete": "library", "library_name": item["name"], "library_kind": item["kind"]}

    def forget_recent(self, path: Any) -> dict[str, Any]:
        """{path}: a file taken off the recent list (nothing deleted); the list as it is now."""
        if not isinstance(path, str) or not path.strip():
            raise ValueError('Send {"path"}: the path of a recent file.')
        if not self._documents.forget(path):
            raise NotFound(f"{path[:200]} is not on the recent list.")
        return self.home()

    def open(self, path: Any) -> dict[str, Any]:
        if not isinstance(path, str) or not path.strip():
            raise ValueError('Send {"path": "C:\\\\...\\\\analysis.ipynb"}.')
        kind = rules.opened_kind_of(path)
        if kind == "app":
            self._app_document()  # said before the file is read or remembered
        try:
            text, full, modified = self._documents.read(path)
        except FileNotFoundError as error:
            raise NotFound(str(error)) from None
        self._documents.remember(full, self._now())
        self.ws.audit.write("user", "open_document", full)
        # Its environment: the one chosen for it before, else a .venv beside it.
        python = self._documents.environment(full) or self._kernels.beside(self._folder_of(full))
        # A document of the open project runs in the project's one Python session: a Python remembered for
        # it alone is read once, its libraries offered to the project, and said in one line.
        moved: dict[str, Any] | None = None
        project = self.project()
        if project is not None and project_python.in_project(full, project[0]) and kind != "app":
            own = self._documents.environment(full)
            if own and self.moved_environment is not None:
                moved = self.moved_environment(full, own)
            python = project[1]
        session = {"session": self.session_of(full)} | ({"moved_environment": moved} if moved else {})
        if kind == "notebook":
            read, next_cell = rules.read_document(text)
            cells = [c.to_json() for c in read]
            return {
                "path": full,
                "kind": kind,
                "modified": modified,
                "cells": cells,
                # A project's data.ipynb: its data dictionary's descriptions (domain/dictionary.py).
                "dictionary": dictionary.of_notebook(text),
                "python": python,
                "next_cell": next_cell,  # the number the next new cell gets (never one used before)
            } | session
        if kind == "app":
            # An app's canvas (the Streamlit extension's): its pages and blocks, as the extension reads them.
            opened: dict[str, Any] = self._app_document().open(text, full)
            return {"path": full, "kind": kind, "modified": modified} | opened
        return {"path": full, "kind": kind, "modified": modified, "text": text, "python": python} | session

    def save(self, body: Any, who: str = "user") -> dict[str, Any]:
        """Save a notebook's cells or a script's text. A file changed on disk since it was opened is not
        overwritten unless the body says to (`"force": true`). `who`: user or agent (the change log)."""
        if not isinstance(body, dict) or not isinstance(body.get("path"), str):
            raise ValueError('Send {"path": "...", "cells": [...]} or {"path": "...", "text": "..."}.')
        path = body["path"]
        kind = rules.opened_kind_of(path)
        if kind == "notebook":
            following = body.get("next_cell")
            text = rules.write_notebook(
                rules.read_cells(body.get("cells")),
                next_number=following if isinstance(following, int) and following > 0 else None,
                dictionary=dictionary.check(body.get("dictionary")),
            )
        elif kind == "app":
            text = self._app_document().write(body, path)
        else:
            script = body.get("text")
            if not isinstance(script, str) or len(script) > rules.MAX_CELL_CHARS * 5:
                raise ValueError("Send the script's text (at most five million characters).")
            text = script
        opened = body.get("modified")
        on_disk = self._documents.modified(path)
        if (
            on_disk is not None
            and isinstance(opened, int | float)
            and on_disk > opened + 0.001
            and not body.get("force")
        ):
            # Never silent (the guard): a teammate's save on a share, or an editor outside the app.
            raise Conflict(guard_rules.conflict_words(path.replace("\\", "/").rsplit("/", 1)[-1], None))
        was = self._document_shape(kind, path)
        try:
            full, modified = self._documents.write(path, text, force=bool(body.get("force")))
        except FileNotFoundError as error:
            raise NotFound(str(error)) from None
        except PermissionError as error:
            raise Conflict(str(error)) from None
        self._documents.remember(full, self._now())
        # The change log (services/changes.py): a notebook's cells by number, a script's code (fingerprinted).
        name = full.replace("\\", "/").rsplit("/", 1)[-1]
        change = (
            raised(kind, name, was, change_rules.document_shape(kind, text))
            if kind in ("notebook", "script")
            else {}
        )
        self.ws.audit.write(who, "save_document", full, **change)
        return {"path": full, "modified": modified}

    async def rename(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path, to}: a document renamed in its folder (a tab's Rename…: a notebook, a SQL file, a script
        outside
        the project; a project's .py goes through the Scripts IDE's move, its imports following). Its kind's
        ending kept, never over another file, a made file refused; its recent entry follows. {from, to}."""
        if not isinstance(body, dict) or not isinstance(body.get("path"), str) or not body["path"].strip():
            raise ValueError('Send {"path": "...", "to": "new name"}.')
        path = body["path"]
        rules.opened_kind_of(path)  # a notebook, a script, a SQL file or a text file
        target = workbench_pages.renamed(path, body.get("to"))
        project = self.project()
        if project is not None:
            relative = project_paths.relative_in(path, project[0])
            made = code_tree.made_from(relative) if relative else None
            if made:
                raise Conflict(f"{relative} is made from {made}: rename its source instead.")
        try:
            full = self._documents.move(path, target)
        except FileNotFoundError as error:
            raise NotFound(str(error)) from None
        except FileExistsError as error:
            raise Conflict(str(error)) from None
        self.ws.audit.write(who, "rename_document", path, to=full)
        await self.ws.live.broadcast({"type": "code_file_moved", "from": path, "to": full, "by": who})
        return {"from": path, "to": full}

    def _document_shape(self, kind: str, path: str) -> dict[str, Any] | None:
        """A notebook's or a script's structure as it is on disk before a save (None: a new file)."""
        if kind not in ("notebook", "script"):
            return None
        try:
            text, _, _ = self._documents.read(path)
        except (OSError, ValueError, LookupError):
            return None
        return change_rules.document_shape(kind, text)

    # ===== environments: a notebook's own Python =====

    def environments(self) -> dict[str, Any]:
        """What the New environment dialog offers: libraries by group, presets, Python versions."""
        return envs.catalog()

    def create_environment(self, body: Any) -> AsyncIterator[dict[str, Any]]:
        """Make a virtual environment with the kernel and the libraries chosen; its progress as it goes.
        When done, it is remembered for the document named in `body["document"]` (if any)."""
        folder, version, packages = envs.check_request(body)
        document = body.get("document") if isinstance(body.get("document"), str) else None
        # The change log: the libraries a new environment holds (names and pins as asked, nothing else).
        where = folder.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        libraries = {"libraries": {str(p): str(p) for p in packages}}
        change = raised(
            "library",
            f"{where} environment",
            None,
            libraries,
            f"Made {where}'s environment with {', '.join(packages) or 'no libraries'}",
        )
        self.ws.audit.write("user", "create_environment", f"{folder} ({', '.join(packages)})", **change)

        async def run() -> AsyncIterator[dict[str, Any]]:
            async for event in self._kernels.create_environment(folder, version, packages):
                done = event.get("done")
                if done and done.get("ok") and document:
                    self._documents.remember_environment(document, str(done["python"]))
                yield event

        return run()

    def choose_environment(self, body: Any) -> dict[str, Any]:
        """Remember the Python chosen for a document (the Workbench's Python picker)."""
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("path"), str)
            or not isinstance(body.get("python"), str)
        ):
            raise ValueError('Send {"path": "the document", "python": "its Python"}.')
        checked = self._kernels.check_python(body["python"])
        project = self.project()
        if project is not None and project_python.in_project(body["path"], project[0]):
            return (
                checked  # a project's document runs in the project's one Python: nothing of its own to keep
            )
        self._documents.remember_environment(body["path"], str(checked["python"]))
        return checked

    # ===== kernels =====

    def pythons(self) -> dict[str, Any]:
        """The Pythons a kernel can run in: this server's own first, then projects' environments."""
        folders = [self._folder_of(r["path"]) for r in self._documents.recent()]
        found = []
        for python in self._kernels.candidates(folders):
            try:
                found.append(self._kernels.check_python(python))
            except ValueError:  # not a Python that runs here: left out
                continue
        return {"pythons": found}

    async def start(self, body: Any) -> dict[str, Any]:
        """A kernel for one document, in the Python chosen (this server's own when none is)."""
        if not isinstance(body, dict):
            body = {}
        await self._prune()
        path = body.get("path")
        project = self.project()
        if project is not None and (
            project_python.in_project(path, project[0]) or (not path and body.get("project") is True)
        ):
            return await self._join(project, path if isinstance(path, str) and path else None)
        if len(self._running) >= MAX_KERNELS:
            raise Conflict(f"{MAX_KERNELS} kernels are running: close a notebook or script first.")
        python = body.get("python") or self.pythons()["pythons"][0]["python"]
        # A document not saved yet runs where Save as puts it first (the app's own folder), so a relative
        # path in its code names the same file in the Workbench and in a scheduled run of the saved file.
        folder = (
            self._folder_of(path) if isinstance(path, str) and path else self._documents.made_default_folder()
        )
        from_vaults: dict[str, str] = {}
        problems: list[str] = []
        if self._vault_environment is not None:
            from_vaults, problems = await self._vault_environment()
        kernel_id = tokens.token_hex(6)
        # The kernel knows which one it is: a table it sends to the grid says so, and that table's
        # read-only cell goes into this kernel's document (services/table_cells.py).
        environ = dict(self._environ) | from_vaults | {"SWISSARMYBENCH_KERNEL": kernel_id}
        kernel = await self._kernels.start(str(python), folder, environ)
        self._running[kernel_id] = kernel
        if isinstance(path, str) and path:
            self._documents_of[kernel_id] = path  # a table it sends comes from this document
        window = body.get("window")
        if isinstance(window, str) and 0 < len(window) <= 64:
            self._owner[kernel_id] = window  # the agent's kernels have none: they stop when it says
        self.ws.audit.write("user", "start_kernel", str(python))
        self._vault_names |= set(from_vaults)
        if from_vaults:
            self.ws.audit.write("user", "vault_variables", ", ".join(sorted(from_vaults)))
        # Names only: which variables the vaults set, and why a vault could not.
        vaults = {"set": sorted(from_vaults), "problems": problems}
        return {"kernel": kernel_id, "python": kernel.python, "vaults": vaults, "session": None}

    # ===== one Python session per project (the owner, 2026-11-21) =====

    def session_of(self, path: str | None) -> dict[str, Any] | None:
        """What a document's session is, for the page's words: None for a loose file (a kernel of its own),
        else {"shared": True, "words", "kernel"} (Interrupt and Restart are the whole project's)."""
        project = self.project()
        if project is None or (path and not project_python.in_project(path, project[0])):
            return None
        return {"shared": True, "words": project_python.SESSION_WORDS, "kernel": self.session_kernel()}

    def session_kernel(self) -> str | None:
        """The project's one session's kernel, while it runs."""
        return self._session if self._session in self._running else None

    async def _session_environ(self, kernel_id: str) -> tuple[dict[str, str], dict[str, Any]]:
        from_vaults: dict[str, str] = {}
        problems: list[str] = []
        if self._vault_environment is not None:
            from_vaults, problems = await self._vault_environment()
        self._vault_names |= set(from_vaults)
        if from_vaults:
            self.ws.audit.write("user", "vault_variables", ", ".join(sorted(from_vaults)))
        environ = dict(self._environ) | from_vaults | {"SWISSARMYBENCH_KERNEL": kernel_id}
        return environ, {"set": sorted(from_vaults), "problems": problems}

    async def _start_session(self, kernel_id: str, folder: str, python: str) -> tuple[Kernel, dict[str, Any]]:
        """The project's session started in the project's Python; in the app's own, said, when the
        project's does not run (a `.venv` half made, or without the kernel's library)."""
        environ, vaults = await self._session_environ(kernel_id)
        own = str(self.pythons()["pythons"][0]["python"])
        try:
            kernel = await self._kernels.start(python, folder, environ)
        except ValueError:
            if python == own:
                raise
            kernel = await self._kernels.start(own, folder, environ)
            vaults["problems"] = [*vaults["problems"], project_python.FALLBACK_WORDS]
        self.ws.audit.write("user", "start_kernel", kernel.python)
        return kernel, vaults

    async def _join(self, project: tuple[str, str], path: str | None) -> dict[str, Any]:
        """A document of the open project joins the project's one session (started by the first)."""
        folder, python = project
        async with self._session_start:
            kernel_id = self.session_kernel()
            vaults: dict[str, Any] = {"set": [], "problems": []}
            if kernel_id is None:
                if len(self._running) >= MAX_KERNELS:
                    raise Conflict(f"{MAX_KERNELS} kernels are running: close a notebook or script first.")
                kernel_id = tokens.token_hex(6)
                kernel, vaults = await self._start_session(kernel_id, folder, python)
                self._running[kernel_id] = kernel
                self._session = kernel_id
                self._session_documents = []
            if path and path not in self._session_documents:
                self._session_documents.append(path)
            if path and kernel_id not in self._documents_of:
                self._documents_of[kernel_id] = path
        session = {"shared": True, "words": project_python.SESSION_WORDS, "kernel": kernel_id}
        return {
            "kernel": kernel_id,
            "python": self._running[kernel_id].python,
            "vaults": vaults,
            "session": session,
        }

    async def end_session(self) -> None:
        """The project's session ends (the project closed, or another opened)."""
        kernel_id, self._session, self._session_documents = self._session, None, []
        if kernel_id is not None:
            await self.stop(kernel_id)
            await self.ws.live.broadcast(
                {"type": "session_ended", "kernel": kernel_id, "words": project_python.STOPPED_WORDS}
            )

    async def leave(self, kernel_id: str, everything: bool = False) -> dict[str, Any]:
        """A document closed (or its window): its own kernel stops; the project's session goes on for the
        other documents, unless `everything` says to stop it (Stop the session; a run starts a new one)."""
        if kernel_id == self._session and kernel_id in self._running and not everything:
            return {"ok": True, "stopped": False, "session": True}
        if kernel_id == self._session:
            await self.end_session()
            return {"ok": True, "stopped": True, "session": True}
        await self.stop(kernel_id)
        return {"ok": True, "stopped": True, "session": False}

    def document_of(self, kernel_id: str | None) -> str | None:
        """The document a kernel's code runs for: the run going now says (the project's session runs every
        document's), else the last one that ran there, else the one it was started for (None: not known)."""
        if not kernel_id:
            return None
        runs = self._runs.get(kernel_id) or []
        if runs and runs[0][1]:
            return runs[0][1]
        return self._documents_of.get(kernel_id)

    def kernel_for(self, path: str) -> str | None:
        """The running kernel started for a document (the newest; None: none). Lineage's values come from
        it when no extension holds the document (live cells went, 2026-11-21: nothing else says)."""
        wanted = path.replace("\\", "/").casefold()
        session = self.session_kernel()
        if session and any(d.replace("\\", "/").casefold() == wanted for d in self._session_documents):
            return session
        project = self.project()
        if session and project is not None and project_python.in_project(path, project[0]):
            return session  # one session a project: any of its documents, whether or not it joined yet
        found = [
            k
            for k, d in self._documents_of.items()
            if k in self._running and d.replace("\\", "/").casefold() == wanted
        ]
        return found[-1] if found else None

    def running_documents(self) -> list[str]:
        """The documents a running kernel was started for (context.md's Windows)."""
        joined = set(self._session_documents) if self.session_kernel() else set()
        return sorted({d for k, d in self._documents_of.items() if k in self._running and d} | joined)

    def kernel_count(self) -> int:
        """How many kernels are running (the question before an update)."""
        return len(self._running)

    def running_kernels(self) -> list[str]:
        """The running kernels' ids (the Environment reads each one's variables)."""
        return list(self._running)

    async def kernel_call(self, kernel_id: str, function: str, *args: Any) -> Any:
        """One of client/kernel_variables.py's functions run in a kernel without printing or entering its
        history (forget, rename: the Environment's Remove and Rename): its JSON answer. None while the
        kernel is busy; an empty answer when it is gone or its Python has no package."""
        kernel = self._running.get(kernel_id)
        if kernel is None or function not in ("forget", "rename"):
            return []
        said = ", ".join(repr(a) for a in args)
        try:
            text = await kernel.evaluate(
                f"__import__('swissarmybench.client.kernel_variables', fromlist=['x']).{function}({said})"
            )
        except ValueError:
            return []
        return None if text is None else json.loads(text)

    def kernel_or_none(self, kernel_id: str) -> Kernel | None:
        """A running kernel by its id (the editors' intelligence asks it; None: not running)."""
        return self._running.get(kernel_id)

    def open_tables(self) -> list[str]:
        """The tables open in Grids (a tab each): what a SQL cell's missing table may be."""
        ws = self.ws
        return [i.name for i in ws.store.all() if ws.grids.first_for(i.name) is not None]

    def _kernel(self, kernel_id: str) -> Kernel:
        kernel = self._running.get(kernel_id)
        if kernel is None:
            raise NotFound("That kernel is not running (the server restarted, or it was closed). Run again.")
        return kernel

    def set_kernel_stopped(self, stopped: Callable[[str], Awaitable[None]]) -> None:
        """What runs when a kernel stops (bootstrap: its connection slots go back, then the extensions')."""
        self._kernel_stopped = stopped

    def cell_of(self, kernel_id: str) -> int | None:
        """The number of the cell a kernel runs now, or ran last (None: not a numbered cell)."""
        return self._cells.get(kernel_id)

    def runner_of(self, kernel_id: str) -> tuple[str, str]:
        """Who runs a kernel's code now (the user or the agent: the first of its runs still going, as a
        kernel runs its cells one at a time) and its document's words (Notebook sales.ipynb, Script
        load.py): what a connection's slot is counted as (services/connection_slots.py)."""
        runs = self._runs.get(kernel_id) or []
        role = runs[0][0] if runs else "user"
        path = self.document_of(kernel_id) or ""
        name = path.replace("\\", "/").rsplit("/", 1)[-1]
        words = (
            (("Notebook " if name.endswith(".ipynb") else "Script ") + name) if name else "A Workbench kernel"
        )
        return role, words

    def execute(self, kernel_id: str, body: Any, actor: str = "user") -> AsyncIterator[dict[str, Any]]:
        """Run code (kind code), a SQL cell (kind sql, its connection), a DAX cell (kind dax, its
        connection naming a Power BI workspace's dataset: Finance/Sales model), an HTML cell (kind html:
        `code`
        is its HTML; each `{{ name }}` is filled from the kernel's variables and the design comes back
        as the output), a table's read-only cell (kind
        table, with `table`: it starts from the original the user's code made, so running it again
        never transforms a transformed table) or a script file (kind file: `path` of a saved script,
        or `code` of an unsaved one, run with %run: its own __main__, __file__ and sys.argv, as
        `python script.py` would). A kernel that dies is dropped."""
        if not isinstance(body, dict):
            raise ValueError('Send {"code": "..."}.')
        kind = body.get("kind") or "code"
        if kind == "file":
            path = body.get("path")
            if not isinstance(path, str) or not path:
                if not isinstance(body.get("code"), str):
                    raise ValueError("A file run sends the script's path, or its code when it is not saved.")
                path = self._documents.scratch(body["code"])
            args = body.get("args") if isinstance(body.get("args"), str) else ""
            line = rules.quote_path(path) + (" " + args if args else "")
            # %sab_run is %run with the script's table cells run safely (client/table_cells.py); a
            # Python without the package runs the file as it is.
            code = (
                "get_ipython().run_line_magic("
                f"'sab_run' if 'sab_run' in get_ipython().magics_manager.magics['line'] else 'run', {line!r})"
            )
        elif not isinstance(body.get("code"), str):
            raise ValueError('Send {"code": "..."}.')
        elif kind == "table":
            table = body.get("table")
            if not isinstance(table, str) or not table.isidentifier():
                raise ValueError('A table\'s cell runs with {"kind": "table", "table": "its name", "code"}.')
            code = f"get_ipython().run_cell_magic('sab_table', {table!r}, {body['code']!r})"
        elif kind == "html":
            if len(body["code"]) > rules.MAX_CELL_CHARS:
                raise ValueError("An HTML cell holds at most a million characters.")
            code = f"get_ipython().run_cell_magic('sab_html', '', {body['code']!r})"
        elif kind in ("sql", "dax"):
            connection = body.get("connection")
            named = connection if isinstance(connection, str) else None
            code = rules.code_of(rules.Cell(kind, body["code"], named))
        else:
            code = body["code"]
        kernel = self._kernel(kernel_id)

        stdin = body.get("stdin") is not False
        # The document the code runs for (the page says; a file run is its own): a table the run sends
        # goes into that document's Tables group, and a connection's slot is counted as its.
        document = body.get("document") if isinstance(body.get("document"), str) else None
        if kind == "file" and isinstance(body.get("path"), str) and body["path"]:
            document = body["path"]

        cell = (
            body.get("cell") if isinstance(body.get("cell"), int) else None
        )  # its number (the query history)

        # A script's run (Run file, or a script's lines): its error's fixes are a script's, never a cell's.
        script = kind == "file" or (document or "").lower().endswith(".py")

        async def run() -> AsyncIterator[dict[str, Any]]:
            runs = self._runs.setdefault(kernel_id, [])
            runs.append(("agent" if actor == "agent" else "user", document))
            self._cells[kernel_id] = cell
            try:
                async for item in outputs():
                    yield item
            finally:
                if runs:
                    runs.pop(0)
                if document and kernel_id in self._running:
                    self._documents_of[kernel_id] = document  # the last to run there

        async def outputs() -> AsyncIterator[dict[str, Any]]:
            usage = ""  # a SQL cell's error is IPython's usage error, written to stderr
            async for item in kernel.execute(code, stdin=stdin):
                if "error_detail" in item:
                    item = {
                        "error_detail": errors.explain_detail(
                            item["error_detail"], kernel.python, self.open_tables(), script=script
                        )
                    }
                elif item.get("output_type") == "stream" and item.get("name") == "stderr":
                    usage = (usage + str(item.get("text", "")))[-20_000:]
                    if kind in ("sql", "dax") and "UsageError" in usage:
                        continue  # the error panel says it once (feel-a: never the raw text above it too)
                if "done" in item and kind in ("sql", "dax") and "UsageError" in usage:
                    message = usage[usage.index("UsageError") :].split(":", 1)[-1].strip()
                    entry = sql_error_entry(message)
                    yield {
                        "error_detail": errors.explain_detail(
                            {"chain": [entry]}, open_tables=self.open_tables()
                        )
                    }
                if item.get("done", {}).get("dead") and self._running.get(kernel_id) is kernel:
                    await self.stop(kernel_id)  # gone: it no longer counts against the limit
                yield item

        return run()

    # ===== a document moving to another Workbench window (the owner, 2026-11-15) =====
    #
    # A tab popped out (or moved back) MOVES: its unsaved text, its cell numbers and its kernel go with
    # it, and the window it leaves closes its tab once the other has taken it. Never two live copies.
    # The document is the page's own state (its cells or text, its pages, its name), kept here only
    # until the other window takes it: memory, a few minutes at most.

    def _expire_handoffs(self) -> None:
        now = self._now()
        for key, old in list(self._handoffs.items()):
            if now - old["made"] > HANDOFF_SECONDS:
                del self._handoffs[key]

    def _handoff(self, handoff_id: str) -> dict[str, Any]:
        self._expire_handoffs()
        held = self._handoffs.get(handoff_id)
        if held is None:
            raise NotFound("That document is no longer on its way to another window: move it again.")
        return held

    async def hand_off(self, body: Any) -> dict[str, Any]:
        """A document on its way to another window: {"document": the page's state of it, "kernel"?:
        its running kernel, "to"?: a window's id, or "main" (a window the user opened, not one a tab
        was popped into: the first to answer takes it), and that window is told; without it, the
        window opened for it takes it by the id}. Its one-time id."""
        if not isinstance(body, dict) or not isinstance(body.get("document"), dict):
            raise ValueError('Send {"document": {...}, "kernel"?, "to"?}.')
        # The Data Explorer moves too (popped out, moved back): its search and filters, never a value.
        if body["document"].get("kind") not in ("notebook", "script", "app", "explorer"):
            raise ValueError(
                "Only a notebook, a script, a Streamlit app or the Data Explorer moves to another window."
            )
        kernel = body.get("kernel")
        if kernel is not None and (not isinstance(kernel, str) or kernel not in self._running):
            raise NotFound("That kernel is not running: move the document without it.")
        to = body.get("to")
        if to is not None and (not isinstance(to, str) or not 0 < len(to) <= 64):
            raise ValueError("to is a Workbench window's id.")
        self._expire_handoffs()
        if len(self._handoffs) >= MAX_HANDOFFS:
            raise Conflict("Too many documents are on their way between windows: wait a moment.")
        handoff_id = tokens.token_urlsafe(12)
        self._handoffs[handoff_id] = {
            "document": body["document"],
            "kernel": kernel,
            "to": to,
            "made": self._now(),
            "taken": False,
        }
        if to is not None:
            # Its page (notebooks or scripts): a window of the other page never takes it.
            page = workbench_pages.page_of_kind(body["document"].get("kind"))
            await self.ws.live.broadcast(
                {"type": "workbench_handoff", "id": handoff_id, "to": to, "page": page}
            )
        return {"id": handoff_id}

    def take_handoff(self, handoff_id: str, body: Any) -> dict[str, Any]:
        """The window that takes the document: {"window": its id}. The document, and its kernel, now
        that window's (it stops a minute after that window is gone, as any other)."""
        held = self._handoff(handoff_id)
        window = body.get("window") if isinstance(body, dict) else None
        if not isinstance(window, str) or not 0 < len(window) <= 64:
            raise ValueError('Send {"window": the Workbench window\'s id}.')
        if held["taken"]:
            raise Conflict("Another window took that document already.")
        if held["to"] not in (None, "main", window):
            raise Conflict("That document is on its way to another window.")
        # A notebook never lands on the Scripts page, nor a script on the Notebooks page (the owner,
        # 2026-11-21): the window says its page; the drop is refused in one line.
        page = body.get("page")
        if page is not None:
            if page not in workbench_pages.PAGES:
                raise ValueError("page is notebooks or scripts.")
            wrong = workbench_pages.wrong_page(held["document"].get("kind"), page)
            if wrong:
                raise Conflict(wrong)
        held["taken"] = True
        kernel = held["kernel"] if held["kernel"] in self._running else None
        if kernel is not None and kernel != self._session:
            # (The project's one session is no window's: it lives with the project, whichever window left.)
            self._owner[kernel] = window
            self._gone_since.pop(kernel, None)
        return {"document": held["document"], "kernel": kernel}

    def handoff(self, handoff_id: str) -> dict[str, Any]:
        """Whether the document was taken (the window it leaves closes its tab then)."""
        held = self._handoff(handoff_id)
        if held["taken"]:
            del self._handoffs[handoff_id]
            return {"taken": True}
        return {"taken": False}

    def cancel_handoff(self, handoff_id: str) -> dict[str, Any]:
        """No window took it: it stays where it was. False when it was taken meanwhile."""
        held = self._handoffs.pop(handoff_id, None)
        if held is not None and held["taken"]:
            return {"cancelled": False}
        return {"cancelled": True}

    async def stop_orphans(self, open_windows: set[str]) -> list[str]:
        """Stop each kernel whose Workbench window has been gone (closed, or reloaded into a new one)
        for ORPHAN_SECONDS: the owner's call, 2026-11-14, so a reload or a slip keeps the variables a
        minute. A kernel no window started (the agent's) is left alone. The kernels stopped."""
        stopped: list[str] = []
        now = self._now()
        for kernel_id, window in list(self._owner.items()):
            if kernel_id not in self._running:
                self._owner.pop(kernel_id, None)
                self._gone_since.pop(kernel_id, None)
            elif window in open_windows:
                self._gone_since.pop(kernel_id, None)
            elif now - self._gone_since.setdefault(kernel_id, now) >= ORPHAN_SECONDS:
                await self.stop(kernel_id)
                self._owner.pop(kernel_id, None)
                self._gone_since.pop(kernel_id, None)
                stopped.append(kernel_id)
        return stopped

    async def _prune(self) -> None:
        """Drop the kernels that died (out of memory, os._exit) without saying so."""
        for kernel_id, kernel in list(self._running.items()):
            if not await kernel.alive():
                await self.stop(kernel_id)

    def answer_input(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """The line typed for input(), getpass or pdb."""
        value = body.get("value") if isinstance(body, dict) else None
        if not isinstance(value, str) or len(value) > 100_000:
            raise ValueError('Send {"value": "the line typed"}.')
        self._kernel(kernel_id).answer_input(value)
        return {"ok": True}

    async def is_complete(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """Whether the console's code is a whole statement yet (Enter runs it, or goes to a new line)."""
        if not isinstance(body, dict) or not isinstance(body.get("code"), str):
            raise ValueError('Send {"code": "..."}.')
        return await self._kernel(kernel_id).is_complete(body["code"])

    @staticmethod
    def statement(body: Any) -> dict[str, Any]:
        """The whole statement at a script's line (Ctrl+Enter runs it, then the cursor moves to the next)."""
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("code"), str)
            or not isinstance(body.get("line"), int)
        ):
            raise ValueError('Send {"code": "...", "line": n} (the first line is 1).')
        if len(body["code"]) > rules.MAX_CELL_CHARS:
            raise ValueError("The code is over a million characters.")
        found = rules.statement_at(body["code"], body["line"])
        if found is None:
            return {"start": None, "end": None, "next": None}
        start, end, after = found
        return {"start": start, "end": end, "next": after}

    @staticmethod
    def _code_at(body: Any) -> tuple[str, int]:
        if not isinstance(body, dict) or not isinstance(body.get("code"), str):
            raise ValueError('Send {"code": "...", "offset": n}.')
        code: str = body["code"]
        offset = body.get("offset")
        if not isinstance(offset, int) or not 0 <= offset <= len(code) or len(code) > rules.MAX_CELL_CHARS:
            raise ValueError("The offset is a place in the code (0 to its length).")
        return code, offset

    async def complete(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """The kernel's completions at a place in the code (Python; a %%sql cell's names too)."""
        code, offset = self._code_at(body)
        return await self._kernel(kernel_id).complete(code, offset)

    async def inspect(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """The signature and help of the name at a place in the code."""
        code, offset = self._code_at(body)
        return {"help": await self._kernel(kernel_id).inspect(code, offset)}

    async def variables(self, kernel_id: str) -> dict[str, Any]:
        """The Variables overlay: every variable, the connections and blades, the environment's names
        (values hidden). `busy`: the kernel is running code; ask again when it is done."""
        names = sorted(set(self._secret_names()) | self._vault_names)
        found = await self._kernel(kernel_id).variables(names)
        return {"busy": True} if found is None else found | {"busy": False}

    async def lineage_values(self, kernel_id: str, names: list[str]) -> dict[str, Any] | None:
        """Some names' values in a kernel, summarised (services/lineage.py). None: the kernel is busy,
        has no package, or is gone."""
        kernel = self._running.get(kernel_id)
        if kernel is None:
            return {}
        return await kernel.lineage_values(names)

    # ===== HTML cells =====

    @staticmethod
    def html_fill(body: Any) -> dict[str, Any]:
        """An HTML cell's design: its HTML with each `{{ name }}` filled from `values` (what the cell's
        last run gave; none: every name shows as written, marked). Nothing runs; the filling is
        domain/html_cells.py's, so data can never become markup or script. A Markdown cell's text comes
        as {"markdown": "..."} instead: its names filled as text (text cells on the canvas, 2026-11-15)."""
        markdown = isinstance(body, dict) and isinstance(body.get("markdown"), str)
        if not isinstance(body, dict) or not (markdown or isinstance(body.get("html"), str)):
            raise ValueError(
                'Send {"html": "...", "values": {name: value}} (values as a run gave them), or '
                '{"markdown": "...", "values": ...} for a Markdown cell.'
            )
        text = str(body["markdown"] if markdown else body["html"])
        if len(text) > rules.MAX_CELL_CHARS:
            raise ValueError("A cell holds at most a million characters.")
        sent = body.get("values") or {}
        if not isinstance(sent, dict) or not all(isinstance(v, dict) for v in sent.values()):
            raise ValueError("values is {name: value}, as an HTML cell's run gave them.")
        if markdown:
            filled = html_cells.fill_markdown(text, sent).to_json()
            return {"markdown": filled.pop("html")} | filled
        return html_cells.fill(text, sent).to_json() | {"policy": html_cells.FRAME_POLICY}

    async def html_marks(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """A mark of what each name would draw in an HTML cell now. The page compares it with the mark
        from the cell's last run: a different mark, and the cell is out of date. `busy`: the kernel is
        running code (or its Python has no package); ask again later."""
        names = body.get("names") if isinstance(body, dict) else None
        if (
            not isinstance(names, list)
            or len(names) > html_cells.MAX_NAMES
            or not all(isinstance(n, str) and n.isidentifier() for n in names)
        ):
            raise ValueError('Send {"names": ["orders", "total"]}: the names an HTML cell asks for.')
        found = await self._kernel(kernel_id).html_marks(names)
        return {"busy": True, "marks": {}} if found is None else {"busy": False, "marks": found}

    async def grid(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """Open a table as a grid: a variable {"name"}, or a cell's result {"output": n, "name"?}
        (IPython keeps it as Out[n]; the grid is named `name`, else out_<n>)."""
        name = body.get("name") if isinstance(body, dict) else None
        output = body.get("output") if isinstance(body, dict) else None
        if output is not None:
            if isinstance(output, bool) or not isinstance(output, int) or output < 1:
                raise ValueError('Send {"output": the result\'s number (In [n]), "name": "a table name"}.')
            name = name or f"out_{output}"
            if not isinstance(name, str):
                raise ValueError("The table's name is text.")
            validate_name(name)
            expression = f"Out[{output}]"
        elif not isinstance(name, str) or not name.isidentifier():
            raise ValueError('Send {"name": "a variable\'s name"}, or {"output": n} for a result.')
        else:
            expression = name
        url = await self._kernel(kernel_id).grid(expression, name)
        if url is None:
            raise Conflict("The kernel is running code: open it on the Tables page when the run is done.")
        self.ws.audit.write("user", "variable_to_grid", name, output=output)
        return {"url": url, "dataset": name}

    async def structure(self, kernel_id: str, body: Any) -> dict[str, Any]:
        """A variable (a dict or a list) opened on the Structures page: {"name"} (sent from the kernel)."""
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or not name.isidentifier():
            raise ValueError('Send {"name": "a variable\'s name"}.')
        opened = await self._kernel(kernel_id).structure(name)
        if opened is None:
            raise Conflict("The kernel is running code: open it when the run is done.")
        self.ws.audit.write("user", "variable_to_structure", name)
        return opened if isinstance(opened, dict) else {"opened": opened}

    async def interrupt(self, kernel_id: str) -> None:
        await self._kernel(kernel_id).interrupt()

    async def restart(self, kernel_id: str) -> None:
        """A fresh Python. The project's session restarts for every document of the project (each window
        is told), in the project's Python as it is now: a `.venv` made since it started is used."""
        kernel = self._kernel(kernel_id)
        if kernel_id != self._session:
            await kernel.restart()
            return
        project = self.project()
        if project is not None and project[1] != kernel.python:
            try:
                fresh, _ = await self._start_session(kernel_id, project[0], project[1])
            except ValueError:
                await kernel.restart()
            else:
                self._running[kernel_id] = fresh
                await kernel.shutdown()
        else:
            await kernel.restart()
        await self.ws.live.broadcast(
            {
                "type": "session_restarted",
                "kernel": kernel_id,
                "python": self._running[kernel_id].python,
                "words": project_python.RESTARTED_WORDS,
            }
        )

    async def stop(self, kernel_id: str) -> None:
        kernel = self._running.pop(kernel_id, None)
        if kernel_id == self._session:
            self._session, self._session_documents = None, []
        if kernel is not None:
            await kernel.shutdown()
            if self._kernel_stopped is not None:
                await self._kernel_stopped(kernel_id)

    async def stop_all(self) -> None:
        for kernel_id in list(self._running):
            await self.stop(kernel_id)


def sql_error_entry(message: str) -> dict[str, Any]:
    """A SQL cell's error (IPython's usage error) as an error entry with every field the kernel's own
    entries carry (client/kernel_errors.py), so the page's error panel reads it as it reads a Python one."""
    return {
        "type": "UsageError",
        "module": "",
        "message": message,
        "hint": "",
        "relation": None,
        "notes": [],
        "facts": {},
        "syntax": None,
        "frames": [],
        "group": [],
        "your_frame": None,
    }
