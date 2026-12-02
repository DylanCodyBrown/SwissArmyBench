"""The footer's common marks (the classic appFooter.ts: the version, the zoom, Launch Claude, the credit) and
the open project's actions, all on Home's summary (the owner, 2026-12-02: Save, Copy project to…, Export
outline, Autosave, Private; the status bar keeps Save, the Tables page's header has none of them)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from playwright.sync_api import Browser, Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.e2e.blazor.conftest import call, open_page


def _until(page: Page, done: Callable[[], bool]) -> None:
    """The server's answer, once the switch's request has landed (a few seconds at most)."""
    for _ in range(50):
        if done():
            return
        page.wait_for_timeout(100)
    assert done()


def test_the_footer_zooms_and_the_project_group_saves(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/project/new", {"name": "made_up_footer_shop", "discard": True})
    call(server, "POST", "/project/autosave", {"on": False})  # so its tables leave it unsaved: Save shows
    call(server, "POST", "/samples/store", {})
    page = open_page(browser, server, "grids")
    footer = page.locator(".status-bar")
    expect(footer).to_contain_text("Swiss Army Bench")
    expect(footer).to_contain_text("Created by Dylan Brown")
    expect(footer.get_by_role("button", name="Launch Claude")).to_be_visible()
    zoom = footer.get_by_role("group", name="Zoom")
    expect(zoom).to_contain_text("100%")
    zoom.get_by_role("button", name="Zoom in").click()
    expect(zoom).to_contain_text("110%")
    page.keyboard.press("Control+0")
    expect(zoom).to_contain_text("100%")

    # The Tables page's header: its own New SQL file, Open a file as a table… and Paste data…, no project
    # action.
    head = page.locator(".grids-page .page-header")
    expect(head.locator(".page-header-title")).to_have_text("Tables")
    expect(head.get_by_role("link", name="New SQL file")).to_be_visible()
    expect(head.get_by_role("button", name="Open a file as a table…")).to_be_visible()
    expect(head.get_by_role("button", name="Paste data…")).to_be_visible()
    for gone in ("Save", "Copy to…", "Export outline"):
        expect(head.get_by_role("button", name=gone)).to_have_count(0)
    expect(head.get_by_label("Autosave")).to_have_count(0)

    footer.locator(".status-project-name").click()  # its summary on Home
    summary = page.locator(".project-summary")
    expect(summary).to_contain_text("made_up_footer_shop")
    summary.get_by_role("button", name="Export outline").click()
    expect(page.locator(".note-corner")).to_contain_text("ARCHITECTURE.md")
    summary.locator(".page-header").get_by_role("button", name="Save").click()
    # The made-up store's pushed tables have no source to read again: Keep its rows is asked (once a table on
    # this server, so another test may have answered it already), left unticked.
    asked = page.get_by_role("dialog", name="Save project")
    try:
        asked.wait_for(timeout=3_000)
        asked.get_by_role("button", name="Save").click()
    except PlaywrightTimeoutError:
        pass
    expect(footer).not_to_contain_text("●")
    expect(page.locator(".note-corner")).to_contain_text("Saved")
    summary.get_by_label("Private").check()
    expect(summary.get_by_label("Private")).to_be_checked()
    _until(page, lambda: call(server, "GET", "/project")["project"]["private"] is True)
    summary.get_by_label("Autosave").check()
    expect(summary.get_by_label("Autosave")).to_be_checked()
    _until(page, lambda: call(server, "GET", "/project")["project"]["autosave"] is True)
    expect(summary.get_by_role("button", name="Copy project to…")).to_be_visible()
    page.close()


def test_save_asks_keep_its_rows_once(browser: Browser, server: dict[str, Any]) -> None:
    """A pasted table has no source to read again: Save asks Keep its rows once (the classic chooseRows)."""
    call(server, "POST", "/project/new", {"name": "made_up_rows_shop", "discard": True})
    page = open_page(browser, server, "tables")
    page.locator(".page-header").get_by_role("button", name="Paste data…").click()
    page.get_by_label("Pasted table").fill("city\tvisits\nNorthvale\t3\n")
    page.locator(".dialog-foot").get_by_role("button", name="Open").click()
    expect(page.locator(".grid-tab.tab-item.current")).to_contain_text("pasted_")
    page.locator(".ag-root").first.click()
    page.keyboard.press("Control+s")  # the Tables page's Save: the one way every Save takes
    asked = page.get_by_role("dialog", name="Save project")
    expect(asked).to_contain_text("Keep its rows")
    asked.locator("input[type=checkbox]").first.check()
    asked.get_by_role("button", name="Save").click()
    expect(page.locator(".note-corner:not(.pasted-corner)")).to_contain_text("Saved")
    tables = call(server, "GET", "/project")["project"]["tables"]
    assert any(t["keep_rows"] for t in tables if t["name"].startswith("pasted_"))
    # Asked once: the next Save (Ctrl+S on the Tables page) goes straight through.
    page.locator(".ag-root").first.click()
    page.keyboard.press("Control+s")
    expect(page.get_by_role("dialog", name="Save project")).to_have_count(0)
    page.close()
