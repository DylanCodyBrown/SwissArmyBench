"""Hot reload: tell every open grid page when a dataset changes (plan section 5.2, WS /ws).

Each grid page holds one WebSocket. On a push the server sends
{"type": "dataset_updated", "dataset": "orders", "version": 4} to all of them, and each page
refetches only if the dataset is its own. Like a SignalR hub with one broadcast method.

When a push (or the agent's open_grid) finds nothing on screen, the grid is shown: a VS Code window's
extension (it holds one more socket, as an opener: /ws?opener=1) is asked first, the one the user was last
in; with none, the desktop app opens the workspace (`fallback`, set by the running server: the browser where
the app cannot run). No caller ever opens a window of its own.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Callable
from time import monotonic
from typing import Any

from starlette.websockets import WebSocket

# How long a window a push was told to open may take to connect before the next push opens
# another. A browser that isn't running yet takes a few seconds to start and load the page.
WINDOW_GRACE_SECONDS: float = 15.0
# How long one page may take to take one notice before it is dropped and its socket closed.
SEND_TIMEOUT_SECONDS: float = 5.0


class LiveUpdates:
    """The set of connected grid pages, and the VS Code windows that show them."""

    def __init__(self) -> None:
        self._sockets: set[WebSocket] = set()
        # Which grid each page shows (it says so when it connects), so a push can tell whether
        # its grid is already on screen.
        self._grid_of: dict[WebSocket, str] = {}
        # Open workspace windows (the tab bar): a push adds its grid there as a tab.
        self._workspaces: set[WebSocket] = set()
        # Open Workbench windows, the one the user was last in at the end: the agent's
        # workbench_window commands go to it.
        self._workbenches: list[WebSocket] = []
        self._window_of: dict[WebSocket, str] = {}  # a Workbench window's id (its kernels carry it)
        # Which page a Workbench window is (notebooks or scripts: domain/workbench_pages.py).
        self._page_of: dict[WebSocket, str] = {}
        # When a caller was last told to open a window, until that window connects.
        self._window_promised: float | None = None
        # The blades pages (/catalog): app_navigate's catalog window.
        self._catalogs: set[WebSocket] = set()
        # The VS Code windows, the one the user was last in at the end.
        self._openers: list[WebSocket] = []
        # The app's windows (pages: not VS Code's openers, not the agent's event socket): the server's life.
        self._pages: set[WebSocket] = set()
        # Counted at every notice: context.md (services/context_md.py) looks again only after one.
        self.changes = 0
        # Told each notice as it goes out (the Environment follows what its list is made of).
        self.listeners: list[Callable[[dict[str, Any]], None]] = []
        # Told when one of the app's windows comes to the front (a feature's look on focus: Releases).
        self.focused: list[Callable[[], None]] = []
        # With no VS Code window to ask: the address shown elsewhere (the desktop app, else the browser);
        # True when it was. The running server sets it (server/__main__.py); none in tests.
        self.fallback: Callable[[str], bool] | None = None

    def add(
        self,
        websocket: WebSocket,
        grid: str | None = None,
        workspace: bool = False,
        opener: bool = False,
        workbench: bool = False,
        window: str | None = None,
        catalog: bool = False,
        page: bool = True,
        code_page: str | None = None,
    ) -> None:
        self.changes += 1  # a window opened: context.md's Windows
        self._sockets.add(websocket)
        if page and not opener:
            self._pages.add(websocket)
        if catalog and not workbench:  # the Workbench reads catalogs too, but is a window of its own
            self._catalogs.add(websocket)
        if workbench:
            self._workbenches.append(websocket)
            if window:
                self._window_of[websocket] = window
            if code_page in ("notebooks", "scripts"):
                self._page_of[websocket] = code_page
        if grid:
            self._grid_of[websocket] = grid
        if workspace:
            self._workspaces.add(websocket)
            self._window_promised = None  # the window it was waiting for has arrived
        if opener:
            self._openers.append(websocket)

    def discard(self, websocket: WebSocket) -> None:
        self.changes += 1
        self._sockets.discard(websocket)
        self._pages.discard(websocket)
        self._grid_of.pop(websocket, None)
        self._window_of.pop(websocket, None)
        self._page_of.pop(websocket, None)
        self._workspaces.discard(websocket)
        self._catalogs.discard(websocket)
        if websocket in self._workbenches:
            self._workbenches.remove(websocket)
        if websocket in self._openers:
            self._openers.remove(websocket)

    def place(self, websocket: WebSocket, kind: str) -> None:
        """A page says which window it is now (home, notebooks, scripts, canvas...): one page of the front end
        moves between them on one socket, so it says so as it moves. The Notebooks page and the Workbench (the
        Scripts page, 2026-12-03 the Tables page too: "workbench", "tables" and "grids" read as "scripts") are
        the Workbench windows (the agent's workbench_window and app_navigate reach the open one,
        the one the user was last in); any other page is not one."""
        if websocket not in self._sockets:
            return
        self.changes += 1  # context.md's Windows
        if websocket in self._workbenches:
            self._workbenches.remove(websocket)
        self._page_of.pop(websocket, None)
        kind = {"workbench": "scripts", "tables": "scripts", "grids": "scripts"}.get(kind, kind)
        if kind in ("notebooks", "scripts"):
            self._workbenches.append(websocket)
            self._page_of[websocket] = kind

    def focus(self, websocket: WebSocket) -> None:
        """A VS Code window came to the front: it shows the next grid that needs a window. A Workbench
        window came to the front: the agent's commands go to it."""
        if websocket in self._openers:
            self._openers.remove(websocket)
            self._openers.append(websocket)
        if websocket in self._workbenches:
            self._workbenches.remove(websocket)
            self._workbenches.append(websocket)
        for listener in self.focused:
            listener()

    def windows(self) -> int:
        """How many of the app's windows are connected (the desktop app's, a browser's tabs)."""
        return len(self._pages)

    def openers(self) -> int:
        """How many VS Code windows are connected."""
        return len(self._openers)

    def watching(self, grid: str) -> bool:
        """True when an open page shows this grid."""
        return any(g == grid and ws in self._sockets for ws, g in self._grid_of.items())

    def workspace_open(self) -> bool:
        """True when a workspace window is open (it shows every grid as a tab)."""
        return any(ws in self._sockets for ws in self._workspaces)

    def workbench_windows(self) -> set[str]:
        """The ids of the Workbench windows open now (a kernel started by one stops after it is gone)."""
        return {w for ws, w in self._window_of.items() if ws in self._sockets}

    def _of_page(self, page: str | None) -> list[WebSocket]:
        # A window that never said its page (an older page) is any page's.
        return [ws for ws in self._workbenches if page is None or self._page_of.get(ws) in (None, page)]

    def workbench_open(self, page: str | None = None) -> bool:
        """True when a Workbench window (of that page: notebooks or scripts) is connected."""
        return any(ws in self._sockets for ws in self._of_page(page))

    async def tell_workbench(self, message: dict[str, Any], page: str | None = None) -> int:
        """Send one notice to the Workbench window (of that page) the user was last in (1), or 0 when none
        took it. With two Workbench windows open, both answering would let the wrong one win."""
        for websocket in reversed(self._of_page(page)):
            try:
                await asyncio.wait_for(websocket.send_json(message), SEND_TIMEOUT_SECONDS)
                return 1
            except Exception:
                self.discard(websocket)  # a window closed mid-send: the one before it
        return 0

    def catalog_open(self) -> bool:
        """True when a blades page (/catalog) is connected."""
        return any(ws in self._sockets for ws in self._catalogs)

    def page_open(self) -> bool:
        """True when any grid page or workspace page is connected (a snapshot needs one to draw it)."""
        return self.workspace_open() or any(ws in self._sockets for ws in self._grid_of)

    def shown(self, grid: str) -> bool:
        """Will this grid be on screen without opening a window? (its page, or a workspace tab)"""
        return self.watching(grid) or self.workspace_open()

    def shown_or_opening(self, grid: str) -> bool:
        """`shown`, for a caller that has a window opened when the answer is False (a push, the
        MCP's open_grid). The first such caller with nothing open gets False, and a window is
        opened for it; the ones right behind it, while that window is still loading, get True and
        wait for it. Without this a script pushing three tables opened three windows: each push
        landed before the first window had connected, so each saw nothing on screen."""
        if self.shown(grid):
            return True
        now = monotonic()
        if self._window_promised is not None and now - self._window_promised < WINDOW_GRACE_SECONDS:
            return True
        self._window_promised = now
        return False

    async def ask_opener(self, url: str) -> bool:
        """Have `url` (the workspace) shown: the VS Code window the user was last in, else the desktop app
        (`fallback`: the browser where the app cannot run). False when nothing could show it: the grid
        then waits until the next push or open finds a window."""
        for websocket in reversed(list(self._openers)):
            try:
                await websocket.send_json({"type": "open_workspace", "url": url})
                return True
            except Exception:
                self.discard(websocket)  # a window closed mid-send: try the one before it
        if self.fallback is None:
            return False
        try:
            return bool(await asyncio.to_thread(self.fallback, url))
        except Exception:
            return False

    async def dataset_updated(self, dataset: str, version: int) -> None:
        await self.broadcast({"type": "dataset_updated", "dataset": dataset, "version": version})

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Send one notice to every page. Kinds: dataset_updated, dataset_closed,
        grid_updated (steps changed elsewhere, e.g. by an agent), grid_closed,
        cards_updated, approval_requested, approval_resolved.

        Encoded once, then sent page by page, each send given SEND_TIMEOUT_SECONDS. Without the
        limit a page that stopped reading (a frozen tab, its buffers full) could hold up every page
        after it, and the push or step change that broadcast, until the connection's ping timed out;
        now it holds up one broadcast by at most the limit and is dropped. (Sending to all pages at
        once costs a task per page: slower with 200 pages, 8.7 -> 10.5 ms, so it is not done.)"""
        # The Environment's own notice says what the notices before it said again (its list is made of
        # them): it is not counted, and no listener hears it.
        if message.get("type") != "environment_changed":
            self.changes += 1
            for listener in self.listeners:
                listener(message)
        if not self._sockets:
            return
        text = json.dumps(message, separators=(",", ":"), ensure_ascii=False)
        for websocket in list(self._sockets):
            await self._send(websocket, text)

    async def _send(self, websocket: WebSocket, text: str) -> None:
        try:
            async with asyncio.timeout(SEND_TIMEOUT_SECONDS):
                await websocket.send_text(text)
        except Exception:
            # Best effort on purpose: a tab closed mid-send must never fail the push. The socket's
            # own endpoint loop removes a closed one when it sees the disconnect; one that timed out
            # is closed here, so the page shows it is no longer live instead of silently missing updates.
            self.discard(websocket)
            with contextlib.suppress(Exception):
                await asyncio.wait_for(websocket.close(code=1011), SEND_TIMEOUT_SECONDS)
