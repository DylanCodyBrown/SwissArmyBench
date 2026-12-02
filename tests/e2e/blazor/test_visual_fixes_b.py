"""The visual review's fixes on the editors and the other pages (the owner, 2026-11-29), in Chromium on
made-up data: Run all's bar and its Not run marks, a notebook error naming its cell, a script's own fixes, Run
file's Running… and Cancel and its Output line, the session chip, the Problems list inside the window, New
file's free name, Test connection's checks, Analyze's best table and its offer, the ERD's held joins, the
Canvas at Fit, the Analyze cards at 1024 wide."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, loose_file, open_page


def notebook(server: dict[str, Any], name: str, cells: list[dict[str, Any]]) -> str:
    path = str(Path(server["tmp"]) / "workbench" / name)
    numbered = [c | {"number": i + 1} for i, c in enumerate(cells)]
    call(server, "POST", "/workbench/save", {"path": path, "cells": numbered, "next_cell": len(cells) + 1})
    return path


def test_run_all_says_where_it_stopped_and_marks_what_did_not_run(
    browser: Browser, server: dict[str, Any]
) -> None:
    path = notebook(
        server,
        "stops.ipynb",
        [
            {"kind": "code", "source": "total = 1"},
            {"kind": "code", "source": "print(totl)"},
            {"kind": "code", "source": "after = 2"},
            {"kind": "code", "source": "print(after)"},
        ],
    )
    page = open_page(browser, server, f"notebooks?path={path}")
    page.click(".wb-run-all")
    bar = page.locator(".wb-run-stopped")
    expect(bar).to_contain_text("Run all stopped at cell #2: 2 cells not run", timeout=60_000)
    cells = page.locator(".wb-cell")
    expect(cells.nth(2).locator(".wb-not-run")).to_have_text("Not run")
    expect(cells.nth(3).locator(".wb-not-run")).to_have_text("Not run")
    expect(cells.nth(0).locator(".wb-not-run")).to_have_count(0)
    # Finding 8: the error names the cell by its own number, never its run's.
    expect(cells.nth(1).locator(".wb-err-where")).to_have_text(re.compile(r"In your code: cell #2, line 1"))
    # The notebook's cell fix stays a notebook's.
    expect(cells.nth(1).locator(".wb-err-fixes")).to_contain_text("Run the cell that makes")
    # Run the rest: the skipped cells run, the marks and the bar go.
    cells.nth(1).locator(".monaco-editor .view-lines").click()
    page.keyboard.press("Control+A")
    page.keyboard.type("print(total)")
    bar.get_by_role("button", name="Run the rest").click()
    expect(cells.nth(3).locator(".wb-outputs")).to_contain_text("2", timeout=60_000)
    expect(page.locator(".wb-not-run")).to_have_count(0)
    expect(bar).to_have_count(0)
    page.close()


def test_a_scripts_error_offers_a_scripts_fixes(browser: Browser, server: dict[str, Any]) -> None:
    script = loose_file(server, "made_up_typo", text="total = 3\n\nprint(totl)\n")
    page = open_page(browser, server, f"scripts?path={quote(str(script))}")
    page.click(".wb-gcontrols button:has-text('Run file')")
    fixes = page.locator(".wb-err-fixes")
    expect(fixes).to_contain_text("Go to the first use of", timeout=60_000)
    expect(fixes).not_to_contain_text("Run the cell")
    expect(page.locator(".wb-err-explain")).to_contain_text("Check its spelling")
    page.close()


def test_run_file_shows_running_with_cancel_then_its_output_line(
    browser: Browser, server: dict[str, Any]
) -> None:
    call(server, "POST", "/samples/store", {})
    slow = loose_file(server, "made_up_slow", "sql", "SELECT sum(hash(range)) AS n FROM range(1500000000)\n")
    page = open_page(browser, server, f"scripts?path={quote(str(slow))}")
    page.click(".wb-gcontrols button.wb-run-file")
    running = page.locator(".wb-gcontrols .wb-running")
    expect(running).to_contain_text("Running…")
    expect(running.locator(".busy-spinner")).to_be_visible()
    page.locator(".wb-gcontrols .wb-run-cancel").click()
    expect(page.locator(".wb-sql-output .sql-status")).to_have_text("Failed.")
    expect(page.locator(".wb-sql-error")).to_contain_text("Cancelled.")
    page.close()

    # Moved on to another file before the run ends: the Tables page is not brought forward.
    folder = Path(server["tmp"]) / "projects" / "made_up_run_file"
    call(server, "POST", "/project/new", {"path": str(folder)})
    (folder / "scripts").mkdir(exist_ok=True)
    quick = folder / "scripts" / "made_up_quick.sql"
    # Long enough to move on before it ends, short enough to end within the wait on a busy machine.
    quick.write_text("SELECT sum(hash(range)) AS n FROM range(300000000)\n", encoding="utf-8")
    (folder / "scripts" / "made_up_other.py").write_text("x = 1\n", encoding="utf-8")
    page = open_page(browser, server, f"scripts?path={quote(str(quick))}")
    expect(page.locator(".wb-tab.active .tab-label")).to_have_text("made_up_quick.sql")
    page.click(".wb-gcontrols button.wb-run-file")
    page.locator(".files-pane .files-item[data-path='scripts/made_up_other.py']").click()
    expect(page.locator(".wb-tab.active .tab-label")).to_have_text("made_up_other.py")
    page.wait_for_timeout(4000)
    expect(page).to_have_url(re.compile(r"/blazor/scripts"))  # never taken away to Tables
    expect(page.locator(".wb-tab.active .tab-label")).to_have_text("made_up_other.py")
    page.locator(".wb-tab", has_text="made_up_quick.sql").click()
    expect(page.locator(".wb-sql-output .sql-status")).to_contain_text("in made_up_quick", timeout=60_000)
    expect(page.locator(".wb-sql-output .wb-sql-open")).to_contain_text("Show in Tables")
    page.close()


def test_one_session_chip_and_the_problems_list_inside_the_window(
    browser: Browser, server: dict[str, Any]
) -> None:
    script = loose_file(
        server, "made_up_lint", text="\n".join(f"x{i} = undefined_{i}" for i in range(30)) + "\n"
    )
    page = open_page(browser, server, f"scripts?path={quote(str(script))}")
    page.set_viewport_size({"width": 1024, "height": 600})
    chip = page.locator(".wb-status .wb-session")
    expect(chip).to_contain_text("Python:")
    expect(chip).to_have_attribute("data-state", re.compile("off|ready|starting"))
    box = chip.bounding_box()
    assert box and box["height"] < 40  # one line, never wrapped
    chip.click()
    menu = page.locator(".context-menu[aria-label='Python session']")
    expect(menu.get_by_role("menuitem", name="Start", exact=True)).to_be_visible()
    expect(menu.get_by_role("menuitem", name="Interrupt", exact=True)).to_be_disabled()
    expect(menu.get_by_role("menuitem", name="Restart", exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".wb-status-panels .btn", has_text="Files")).to_be_visible()
    page.locator(".wb-problems").click()
    problems = page.locator(".context-menu[aria-label='Problems']")
    expect(problems).to_be_visible()
    shown = problems.bounding_box()
    assert shown and shown["y"] >= 0 and shown["y"] + shown["height"] <= 600 + 1
    page.close()


def test_new_file_waits_for_a_good_name_and_offers_a_free_one(
    browser: Browser, server: dict[str, Any]
) -> None:
    loose_file(server, "clean_orders")
    page = open_page(browser, server, "scripts?new=1")
    dialog = page.locator(".dialog.new-file")
    dialog.get_by_label("Name").fill("clean_orders")
    dialog.get_by_label("Folder", exact=True).fill(str(Path(server["tmp"]) / "workbench"))
    expect(dialog.locator(".new-file-check")).to_contain_text("there already")
    expect(dialog.locator(".new-file-create")).to_be_disabled()
    dialog.locator(".new-file-free").click()
    expect(dialog.get_by_label("Name")).to_have_value("clean_orders_2.py")
    expect(dialog.locator(".new-file-create")).to_be_enabled()
    dialog.get_by_label("Name").fill("clean orders!")
    expect(dialog.locator(".new-file-check")).to_contain_text("not a module's name")
    expect(dialog.locator(".new-file-free")).to_have_text("Use clean_orders_2.py")
    page.close()


def test_test_connection_marks_the_empty_boxes_first(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server, "connections?kind=postgres")
    form = page.locator(".connection-form")
    expect(form.locator(".crumbs")).to_contain_text("Add connection")
    expect(form.locator(".back-btn")).to_have_count(0)
    form.get_by_role("button", name="Test connection").click()
    expect(form.locator(".field-required").first).to_contain_text("Fill in")
    expect(form.locator(".connection-result .error-note")).to_contain_text("first.")
    expect(form.locator(".connection-result")).not_to_contain_text("secret(")
    page.goto(page.url.split("?")[0] + "?add=1")
    page.wait_for_selector(".connection-type")
    expect(page.locator(".connection-type .local-only-badge").first).to_contain_text("Local connection")
    page.close()


def test_analyze_starts_on_the_table_that_fits_and_offers_one(
    browser: Browser, server: dict[str, Any]
) -> None:
    call(server, "POST", "/samples/store", {})
    grids = {g["dataset"]: g["grid"] for g in call(server, "GET", "/grids")["grids"]}
    page = open_page(browser, server, f"analyze?analysis=benford&table={grids['customers']}")
    form = page.locator(".analyze-form")
    expect(form.locator(".analyze-instead button")).to_have_text(re.compile(r"Use (orders|products) instead"))
    form.locator(".analyze-instead button").click()
    expect(form.locator(".analyze-run")).to_be_enabled()
    page.close()
    page = open_page(browser, server, "analyze")
    page.locator(".analyze-pick[data-analysis=benford]").click()
    expect(page.locator(".analyze-form .analyze-run")).to_be_enabled()  # a table that fits, picked by itself
    page.close()


def test_the_erd_offers_a_date_and_a_name_unticked(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/samples/store", {})
    made = "SELECT customer_id, name, joined FROM customers ORDER BY customer_id LIMIT 10"
    call(server, "POST", "/datasets/top_customers/query", {"sql": made})
    page = open_page(browser, server, "erd")
    page.get_by_role("button", name="Manage relationships").click()
    page.locator(".rel-section button:has-text('Find relationships')").click()
    held = page.locator(".suggestion").filter(has=page.locator(".rel-held"))
    expect(held.first.locator(".rel-held")).to_contain_text("Not added by itself")
    expect(held.filter(has_text="joined").first).to_be_visible()
    for row in held.all():
        expect(row.locator("input[type=checkbox]")).not_to_be_checked()
    expect(
        page.locator(".suggestion", has_text="orders").first.locator("input[type=checkbox]")
    ).to_be_checked()
    page.close()


def test_the_canvas_opens_at_fit_with_its_name(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/project/new", {"name": "made_up_canvas_app", "type": "streamlit"})
    path = str(call(server, "GET", "/streamlit/canvases")["canvases"][0]["path"])
    page = open_page(browser, server, f"canvas?path={quote(path)}")
    expect(page.locator(".cvs-board")).to_be_visible(timeout=30_000)
    expect(page.locator(".cvs-canvas-name")).to_be_visible()
    expect(page.locator(".cvs-zoom-label")).not_to_have_text("100%")
    viewport = page.locator(".cvs-board").bounding_box()
    assert viewport and viewport["x"] + viewport["width"] <= 1360
    page.locator(".cvs-zoom-label").click()
    expect(page.locator(".cvs-zoom-label")).to_have_text("100%")
    page.close()


def test_analyze_cards_take_the_row_when_narrow(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/samples/store", {})
    grids = {g["dataset"]: g["grid"] for g in call(server, "GET", "/grids")["grids"]}
    call(server, "POST", "/analyze/run", {"analysis": "benford", "table": grids["orders"]})
    page = open_page(browser, server, "analyze")
    page.set_viewport_size({"width": 1024, "height": 768})
    board = page.locator(".analyze-board")
    cards = board.locator(".board-card")
    expect(cards.first).to_be_visible()
    width = board.bounding_box()
    first = cards.first.bounding_box()
    assert width and first and first["width"] > width["width"] * 0.85
    note = board.locator(".board-card[data-kind=note]").first
    style = note.get_attribute("style") or ""
    assert "min-height" in style
    page.close()


def test_opening_the_widgets_window_keeps_the_canvas_up(browser: Browser, server: dict[str, Any]) -> None:
    # The same crash as View steps (finding 1): window.open's answer read in C# took the page down.
    call(server, "POST", "/project/new", {"name": "made_up_widgets_window", "type": "streamlit"})
    path = str(call(server, "GET", "/streamlit/canvases")["canvases"][0]["path"])
    page = open_page(browser, server, f"canvas?path={quote(path)}")
    expect(page.locator(".cvs-board")).to_be_visible(timeout=30_000)
    with page.context.expect_page() as opened:
        page.get_by_role("button", name="Open the Widgets window").click()
    expect(opened.value).to_have_url(re.compile(r"/blazor/widgets"))
    page.wait_for_timeout(1000)
    expect(page.locator("#blazor-error-ui")).to_be_hidden()
    expect(page.locator(".cvs-board")).to_be_visible()
    opened.value.close()
    page.close()
