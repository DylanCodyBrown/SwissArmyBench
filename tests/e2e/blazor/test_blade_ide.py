"""The Blazor Scripts page's blade IDE on a made-up blade: New blade (its name checked, its kind), the IDE as
a tab (Save, Run with its Result table, Properties), the Blades pane (Open, Pin, Copy the sab.blade line),
Save as…, a starter's Copy as your own, and Remove."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page


def test_new_blade_run_save_as_and_remove(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server, "scripts")
    page.click(".wb-status button:has-text('Blades')")
    pane = page.locator(".blades-pane")
    pane.locator("button[aria-label='New blade']").click()
    dialog = page.locator(".dialog", has_text="New blade")
    dialog.locator("input[aria-label=Name]").fill("made_up_orders")
    expect(dialog.locator("input[type=radio][value=table]")).to_be_checked()
    expect(dialog.locator(".new-blade-templates")).to_contain_text("Summary of every column")
    dialog.locator("button:has-text('Create')").click()
    ide = page.locator(".blade-ide")
    expect(ide.locator(".ide-name")).to_have_text("made_up_orders")
    expect(page.locator(".wb-tab.active")).to_contain_text("made_up_orders")
    expect(ide.locator(".ide-props")).to_be_visible()  # a new blade: Properties open

    ide.locator(".ide-bar button:has-text('Run')").click()
    expect(ide.locator(".ide-run")).to_contain_text("It made a table: 3 rows", timeout=60_000)
    expect(ide.locator(".ide-run table")).to_contain_text("Ada Lane")
    # The code's own zoom: Ctrl+= in the code, the bar's size, a click back to 100%.
    ide.locator(".monaco-editor").click()
    page.keyboard.press("Control+Equal")
    expect(ide.locator(".ide-zoom")).to_have_text("107%")
    ide.locator(".ide-zoom").click()
    expect(ide.locator(".ide-zoom")).to_have_count(0)

    ide.locator("textarea[aria-label=Description]").fill("Made-up orders")
    # The page's top bar's Save and Save as… are the blade's (no Save on its own bar: the owner, 2026-12-02).
    expect(ide.locator(".ide-bar button", has_text="Save")).to_have_count(0)
    page.locator(".wb-top-save").click()
    expect(ide.locator(".dirty-dot")).to_have_count(0)
    assert call(server, "GET", "/blades/made_up_orders")["description"] == "Made-up orders"

    page.locator(".wb-top-save-as").click()
    save_as = page.locator(".dialog", has_text="Save as")
    save_as.locator("input[aria-label='New name']").fill("made_up_orders_two")
    save_as.locator("button:has-text('Save')").click()
    expect(page.locator(".wb-tab.active")).to_contain_text("made_up_orders_two")

    item = pane.locator(".blade-item", has_text="made_up_orders_two")
    item.locator("button[aria-label=Pin]").click()
    expect(item.locator("button[aria-label=Unpin]")).to_be_visible()

    ide.locator(".ide-bar button[aria-label=More]").click()
    page.locator(".context-menu [role=menuitem]:has-text('Delete…')").click()
    page.locator(".dialog-foot .btn.danger, .dialog-foot .btn.primary").last.click()
    expect(page.locator(".wb-tab", has_text="made_up_orders_two")).to_have_count(0)
    page.close()


def test_a_starter_is_copied_as_your_own(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server, "scripts")
    page.click(".wb-status button:has-text('Blades')")
    pane = page.locator(".blades-pane")
    pane.locator("input[aria-label='Search blades']").fill("Power BI list datasets")
    item = pane.locator(".blade-item", has_text="Power BI list datasets").first
    item.locator("button[aria-label='Copy as your own']").click()
    expect(page.locator(".wb-tab.active")).to_contain_text("Power BI list datasets", timeout=15_000)
    expect(page.locator(".blade-ide .ide-readonly")).to_have_count(0)
    page.close()


# A DAX snippet of the user's own (the built-in HTML, Markdown and DAX snippets went, 2027-01-01).
MADE_UP_SNIPPET = """# /// swissarmybench-blade
# format = 1
# name = "Made up date checks"
# kind = "snippet"
# description = "Days listed in a made-up date table"
# tags = ["dax"]
# family = "DAX"
# language = "dax"
# ///
snippet = r\"\"\"
EVALUATE ROW ( "Days listed", COUNTROWS ( DISTINCT ( '<<date table>>'[<<date column>>] ) ) )
\"\"\"
"""


def test_insert_a_snippet_fills_its_placeholders(browser: Browser, server: dict[str, Any]) -> None:
    blades = server["tmp"] / "state" / "library" / "blades"
    blades.mkdir(parents=True, exist_ok=True)
    (blades / "made_up_date_checks.blade.py").write_text(MADE_UP_SNIPPET, encoding="utf-8")
    path = str(server["tmp"] / "workbench" / "snippets.ipynb")
    cells = [{"kind": "dax", "source": "", "number": 1}]
    call(server, "POST", "/workbench/save", {"path": path, "cells": cells, "next_cell": 2})
    page = open_page(browser, server, f"notebooks?path={path}")
    cell = page.locator(".wb-cell").first
    cell.locator("button[aria-label='More actions']").click()
    page.locator(".context-menu [role=menuitem]:has-text('Insert a snippet…')").click()
    picker = page.locator(".dialog", has_text="Insert a DAX snippet")
    picker.locator("input[aria-label='Search snippets']").fill("date checks")
    picker.locator(".snippet-choice").first.click()
    form = page.locator(".dialog", has_text="Made up date checks")
    form.locator("input[aria-label='Date table']").fill("MadeUpDates")
    form.locator("input[aria-label='Date column']").fill("Day")
    form.locator("button:has-text('Insert')").click()
    expect(cell.locator(".view-lines")).to_contain_text("MadeUpDates", timeout=15_000)
    page.close()


def test_a_loaded_catalog_is_the_data_explorers_not_the_blades_panes(
    browser: Browser, server: dict[str, Any]
) -> None:
    """The Blades pane lists blades only (2026-12-02): a loaded catalog's tables and columns are found in the
    Data Explorer, the one search and tree (the Catalog page)."""
    from tests.test_catalog_routes import CATALOG

    call(server, "PUT", "/catalogs/MadeUpBakery?dialect=postgres", CATALOG)
    page = open_page(browser, server, "scripts")
    page.click(".wb-status button:has-text('Blades')")
    pane = page.locator(".blades-pane")
    expect(pane).to_be_visible()
    expect(pane.locator("select[aria-label=Catalog]")).to_have_count(0)
    page.close()
    page = open_page(browser, server, "catalog")
    page.fill(".catalog-search", "placed")
    expect(page.locator(".db-tree")).to_contain_text("placed_at")
    expect(page.locator(".db-tree")).to_contain_text("orders")
    page.close()
