"""A large query never freezes the app (the owner, 2026-12-01: "larger queries so the grid can just say
loading"): while a table's rows are read on the server, the grid says Loading… with Cancel, the rest of the
page answers within 100 ms (hover, another page), and Cancel stops the read. Every read of rows here takes at
least 4 s (SWISSARMYBENCH_SLOW_ROWS: DuckDB kept busy, so Cancel interrupts it), whatever the computer's
speed; the table is a million made-up rows.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page

from .conftest import call, open_page, serve

MILLION = (
    "SELECT range AS line_id, range % 9973 AS order_id, (range * 7919) % 5000 / 100.0 AS amount "
    "FROM range(1000000)"
)


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    os.environ["SWISSARMYBENCH_SLOW_ROWS"] = "4"
    try:
        yield from serve(tmp_path_factory.mktemp("loading"))
    finally:
        os.environ.pop("SWISSARMYBENCH_SLOW_ROWS", None)


def _answers_quickly(page: Page) -> float:
    """How long the page's own thread takes to answer a hover's worth of work (ms)."""
    began = time.perf_counter()
    page.mouse.move(300, 200)
    page.evaluate("document.elementFromPoint(300, 200) && 1")
    return (time.perf_counter() - began) * 1000


def test_a_slow_read_says_loading_with_cancel_and_the_page_stays_live(
    browser: Browser, server: dict[str, Any]
) -> None:
    made = call(server, "POST", "/datasets/order_lines/query", {"sql": MILLION})
    grid = made.get("grid") or made.get("id")
    assert grid, made
    page = open_page(browser, server, f"workbench?grid={grid}")
    try:
        loading = page.wait_for_selector(".grid-loading", timeout=15_000)
        assert loading is not None and "Loading" in loading.inner_text()
        assert page.locator(".grid-loading button", has_text="Cancel").is_visible()
        # The page's thread is free while the server reads: a hover answers within 100 ms, three times.
        assert max(_answers_quickly(page) for _ in range(3)) < 100
        # Cancel stops the read: the Loading goes well before the 4 s read would have ended.
        began = time.perf_counter()
        with page.expect_response(lambda r: r.url.endswith("/cancel")) as cancelled:
            page.locator(".grid-loading button", has_text="Cancel").click()
        assert cancelled.value.json()["interrupted"] >= 1  # the read running on DuckDB was stopped
        page.wait_for_selector(".grid-loading", state="detached", timeout=3000)
        assert time.perf_counter() - began < 1.5
        page.wait_for_selector("text=Cancelled: the rows were not read.", timeout=3000)
    finally:
        page.close()


def test_another_page_opens_at_once_while_rows_are_read(browser: Browser, server: dict[str, Any]) -> None:
    made = call(server, "POST", "/datasets/order_lines_b/query", {"sql": MILLION})
    grid = made.get("grid") or made.get("id")
    page = open_page(browser, server, f"workbench?grid={grid}")
    try:
        page.wait_for_selector(".grid-loading", timeout=15_000)
        began = time.perf_counter()
        page.locator(".nav-rail a[href*='notebooks']").first.click()
        page.wait_for_url("**/notebooks**", timeout=3000)
        assert time.perf_counter() - began < 1.5
    finally:
        page.close()
