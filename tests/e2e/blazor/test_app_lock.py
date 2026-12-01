"""The ONE lock of the whole app in a real window (the owner, 2026-12-01: "When something is working the app
just appears to freeze it doesn't show loading or grey out the app while it's working"): a project opened
from the page shows the thin progress bar, then the lock with its words over every page; the page's own
thread stays free (it answers within 100 ms) while the server works; a click on the rail beneath goes
nowhere; the lock lifts by itself. Every lock here lasts at least 2.5 s (SWISSARMYBENCH_LOCK_LEAST),
whatever the computer's speed. Screenshots, light and dark, go to the folder SAB_SWEEP_DIR names (the
scratchpad's sweep/speed/).
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page

from .conftest import call, open_page, serve

SHOTS = os.environ.get("SAB_SWEEP_DIR", "")


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    os.environ["SWISSARMYBENCH_LOCK_LEAST"] = "2.5"
    try:
        yield from serve(tmp_path_factory.mktemp("lock"))
    finally:
        os.environ.pop("SWISSARMYBENCH_LOCK_LEAST", None)


def _project(server: dict[str, Any]) -> str:
    folder = Path(server["tmp"]) / "projects" / "larkfield"
    if not folder.exists():
        call(server, "POST", "/project/new", {"name": "larkfield", "path": str(folder)})
    if call(server, "GET", "/project")["project"]:
        call(server, "POST", "/project/close", {"discard": True})
    return str(folder)


def _open_from_the_page(page: Page, folder: str) -> None:
    page.evaluate(
        """folder => { window.__opened = fetch('/project/open', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({path: folder})}); }""",
        folder,
    )


def _answers_quickly(page: Page) -> float:
    """How long the page's own thread takes to answer a hover's worth of work (ms)."""
    began = time.perf_counter()
    page.mouse.move(400, 300)
    page.evaluate("document.elementFromPoint(400, 300) && 1")
    return (time.perf_counter() - began) * 1000


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_opening_a_project_locks_the_app_with_its_words_then_lifts(
    browser: Browser, server: dict[str, Any], dark: bool
) -> None:
    folder = _project(server)
    page = open_page(browser, server, dark=dark)
    try:
        page.wait_for_selector(".nav-rail a")
        address = page.url
        _open_from_the_page(page, folder)
        page.wait_for_selector("#sab-progress.on", timeout=3000)  # the call ran past 300 ms: the bar
        lock = page.wait_for_selector(".app-lock", timeout=3000)
        assert lock is not None and "Opening larkfield…" in lock.inner_text()
        assert page.get_attribute(".page-frame", "inert") is not None
        # The page's thread is free while the server works: hover and its answer within 100 ms.
        assert _answers_quickly(page) < 100
        if SHOTS:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(SHOTS) / f"app-lock-{'dark' if dark else 'light'}.png"))
        # A click on the rail beneath goes nowhere while the lock shows.
        box = page.locator(".nav-rail a").nth(1).bounding_box()
        assert box is not None
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(200)
        assert page.url == address
        page.wait_for_selector(".app-lock", state="detached", timeout=10_000)
        assert page.get_attribute(".page-frame", "inert") is None
        page.wait_for_selector("#sab-progress.on", state="detached", timeout=3000)
    finally:
        page.close()
