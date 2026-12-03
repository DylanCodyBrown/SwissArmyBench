"""The query history in the browser (the owner, 2026-11-29: "I wish we could have a query history and tie it
to a table so when a project and its tables are reopened we can read the SQL that created that table and how
out of date it is along with an option to open as a script, diff against a current script, or copy the query";
then "I want a side by side diff" and "Git style with highlights"), on made-up data: a project's .sql file run
into a table, the file edited and its source touched, the project closed and opened again; the table says "Ran
… ago", "changed since" and newer data, its tab is marked; Diff shows both sides labelled, side by side, Git
style; Open as script opens the file; Copy puts the SQL on the clipboard; the Queries window's History tab
lists the runs.

SAB_QH_SHOTS=<folder> also takes the screenshots (light and dark, at twice the pixels)."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, expect

from tests.e2e.blazor.conftest import FIRST_LOAD_MS, call

SHOTS = os.environ.get("SAB_QH_SHOTS", "")
NORTH = "-- the north's orders\nSELECT * FROM orders WHERE region = 'North'\n"
ORDERS = "order_id,region,units\n1,North,3\n2,East,9\n3,South,5\n4,North,7\n"


def opened(browser: Browser, server: dict[str, Any], path: str, dark: bool = False) -> Page:
    """A page at twice the pixels (the screenshots'), allowed the clipboard."""
    context = browser.new_context(
        viewport={"width": 1360, "height": 860},
        device_scale_factor=2,
        color_scheme="dark" if dark else "light",
    )
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.goto(f"http://127.0.0.1:{server['port']}/blazor/{path}#token={server['token']}")
    page.wait_for_selector(".nav-rail", timeout=FIRST_LOAD_MS)
    return page


def shot(page: Page, name: str, target: Any = None) -> None:
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        (target or page).screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def a_project_with_a_query_table(server: dict[str, Any]) -> tuple[Path, Path]:
    folder = Path(server["tmp"]) / f"made_up_sales_{int(time.time() * 1000)}"
    call(server, "POST", "/project/new", {"path": str(folder)})
    (folder / "orders.csv").write_text(ORDERS, encoding="utf-8")
    call(server, "POST", "/datasets/orders/load", {"path": str(folder / "orders.csv")})
    script = folder / "scripts" / "north.sql"
    script.parent.mkdir(exist_ok=True)
    script.write_text(NORTH, encoding="utf-8")
    return folder, script


def test_a_reopened_query_table_says_how_out_of_date_it_is(browser: Browser, server: dict[str, Any]) -> None:
    folder, script = a_project_with_a_query_table(server)
    page = opened(browser, server, f"scripts?path={script}")
    page.click(".wb-gcontrols button:has-text('Run file')")
    expect(page).to_have_url(re.compile(r"/blazor/workbench\?grid="), timeout=60_000)
    expect(page.locator(".query-made-by")).to_have_text("Made by north.sql, line 2")
    page.context.close()

    # The file edited, the source touched two hours later, the project closed and opened again.
    call(server, "POST", "/project/save", {})
    call(server, "POST", "/project/close", {})
    script.write_text(NORTH.replace("North'", "South'"), encoding="utf-8")
    later = time.time() + 7200
    os.utime(folder / "orders.csv", (later, later))
    call(server, "POST", "/project/open", {"path": str(folder), "wait": True})  # its query table read again
    grid = next(g["grid"] for g in call(server, "GET", "/grids")["grids"] if g["dataset"] == "north")

    for dark in (False, True):
        page = opened(browser, server, f"workbench?grid={grid}", dark)
        made = page.locator(".pane .query-made")
        expect(made.locator(".query-made-by")).to_have_text(
            "Made by north.sql, line 2 · read again as the project opened"
        )
        page.locator(".query-check").click()
        lines = made.locator(".query-stale-line")
        expect(lines.nth(0)).to_have_text(re.compile(r"^Ran .* ago$"))
        expect(lines.nth(1)).to_have_text("north.sql changed since this ran")
        expect(lines.nth(2)).to_contain_text("The source has newer data (orders.csv changed")
        mark = page.locator(".wb-gband .output-toggle-stale")
        said = re.compile(r"^Out of date: north\.sql changed since this ran")
        expect(mark).to_have_attribute("title", said)
        theme = "dark" if dark else "light"
        shot(page, f"reopened-query-table-{theme}", page.locator(".pane .query-shown"))
        shot(page, f"tab-out-of-date-mark-{theme}", page.locator(".wb-gband"))

        # Diff: side by side, Git style, each side labelled; the count at the top.
        page.locator(".pane .query-diff-button").click()
        dialog = page.locator(".dialog.query-diff-dialog")
        expect(dialog.locator(".side-left")).to_contain_text("As it ran")
        expect(dialog.locator(".side-right")).to_have_text("north.sql now, line 2")
        expect(dialog.locator(".query-diff-count")).to_contain_text("removed")
        editor = dialog.locator(".monaco-diff-editor")
        expect(editor.locator(".editor.original .view-lines")).to_contain_text("'North'")
        expect(editor.locator(".editor.modified .view-lines")).to_contain_text("'South'")
        # The characters that changed, highlighted on both sides.
        expect(editor.locator(".editor.modified .char-insert").first).to_be_visible()
        expect(editor.locator(".editor.original .char-delete").first).to_be_visible()
        expect(dialog.locator(".insert-sign, .codicon-diff-insert").first).to_be_attached()  # the + beside it
        expect(dialog.locator(".diff-inline input")).not_to_be_checked()
        added = page.evaluate(
            "getComputedStyle(document.querySelector('.query-diff-dialog .char-insert')).backgroundColor"
        )
        token = page.evaluate(
            "(() => { const d = document.createElement('div');"
            " d.style.background = 'var(--diff-added-text)'; document.body.append(d);"
            " const c = getComputedStyle(d).backgroundColor; d.remove(); return c; })()"
        )
        assert added == token, (added, token)  # the theme's own colour
        shot(page, f"diff-side-by-side-{theme}", dialog)
        dialog.get_by_role("button", name="Close").click()
        expect(dialog).to_have_count(0)
        # The palette has Diff too, beside the history's other actions.
        page.keyboard.press("Control+Shift+P")
        page.keyboard.type("diff north")
        palette = page.get_by_role("dialog", name="Command palette")
        expect(palette.locator(".wb-palette-item").first).to_contain_text("Diff north's query")
        page.keyboard.press("Enter")
        expect(page.locator(".dialog.query-diff-dialog .query-diff-count")).to_contain_text("removed")
        page.context.close()

    page = opened(browser, server, f"workbench?grid={grid}")
    # Copy: the SQL as written, on the clipboard.
    page.locator(".pane .query-copy").click()
    expect(page.locator(".note-corner")).to_contain_text("Copied")
    assert page.evaluate("navigator.clipboard.readText()") == "SELECT * FROM orders WHERE region = 'North'"
    # Open as script: its own file, at its line.
    page.locator(".pane .query-open-script").click()
    expect(page).to_have_url(re.compile(r"/blazor/workbench\?path=.*north\.sql"))
    expect(page.locator(".wb-tab.active .tab-label")).to_have_text("north.sql")
    page.context.close()

    # The Queries window's History tab.
    for dark in (False, True):
        page = opened(browser, server, "connections?queries=&history=", dark)
        expect(page.locator(".queries-tab-history")).to_have_attribute("aria-selected", "true")
        expect(page.locator(".history-row").first).to_be_visible()
        assert page.locator(".history-row").count() >= 2
        expect(page.locator(".history-kept")).to_contain_text("kept in this project")
        page.locator(".history-row").first.click()
        expect(page.locator(".history-detail .query-copy")).to_be_visible()
        shot(page, f"history-tab-{'dark' if dark else 'light'}")
        page.context.close()
