"""The Workbench's Script | Output slider and a file's Live or Import question (the owner, 2026-12-03: "a
slider at the top here and we can switch between the IDE script view and the output" / "Flip to output" /
"ask the user if they want to import the data or save as a live connection to the file"), on made-up data:
a .sql tab's slider under its tab, Run flips it to Output (the table's grid), Script and the arrow keys bring
it back, an edit since the run marks Output out of date; Open a file as a table… asks Live or Import while a
project is open, and Import copies the file into the project's data/ with a script pointing at the copy."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, choose_path, open_page


def test_run_flips_to_output_and_script_brings_it_back(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/samples/store", {})
    folder = Path(server["tmp"]) / "slider"
    folder.mkdir(exist_ok=True)
    file = folder / "made_up_big_orders.sql"
    file.write_text("SELECT * FROM orders WHERE amount > 100\n")
    page = open_page(browser, server, f"workbench?path={file}")
    expect(page.locator(".wb-tab.active .tab-label")).to_have_text("made_up_big_orders.sql")
    slider = page.get_by_role("radiogroup", name="Script or output")
    script = slider.get_by_role("radio", name="Script")
    output = slider.get_by_role("radio", name="Output")
    expect(script).to_have_attribute("aria-checked", "true")
    expect(output).to_have_attribute("data-ran", "false")  # never run: its hover says how
    expect(output).to_have_attribute("title", re.compile("F5"))

    page.click(".wb-gcontrols button:has-text('Run file')")
    # Flip to output: the table named after the file, in this tab.
    expect(output).to_have_attribute("aria-checked", "true", timeout=60_000)
    expect(page).to_have_url(re.compile(r"/blazor/workbench\?grid="))
    expect(page.locator(".wb-output .ag-root").first).to_be_visible()
    expect(page.locator(".wb-band-note")).to_contain_text("made_up_big_orders")
    expect(page.locator(".wb-sql .monaco-editor")).to_be_hidden()

    script.click()
    expect(script).to_have_attribute("aria-checked", "true")
    expect(page.locator(".wb-sql .monaco-editor")).to_be_visible()
    # A radio group: Right goes to Output, Left back.
    script.focus()
    page.keyboard.press("ArrowRight")
    expect(output).to_have_attribute("aria-checked", "true")
    expect(output).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(script).to_have_attribute("aria-checked", "true")

    # An edit since the run: Output out of date.
    page.click(".wb-sql .monaco-editor .view-lines")
    page.keyboard.press("Control+End")
    page.keyboard.type(" -- made up")
    expect(output.locator(".output-toggle-stale")).to_have_count(1)
    page.close()


def test_a_file_opened_as_a_table_asks_live_or_import(browser: Browser, server: dict[str, Any]) -> None:
    outside = Path(server["tmp"]) / "outside_slider"
    outside.mkdir(exist_ok=True)
    made_up = outside / "made_up_visits.csv"
    made_up.write_text("place,visits\nNorthvale,3\nWestmere,5\n", encoding="utf-8")
    project = Path(server["tmp"]) / "made_up_garden"
    call(server, "POST", "/project/new", {"name": "made_up_garden", "path": str(project)})
    page = open_page(browser, server, "workbench")
    page.locator(".wb-top-open").click()
    page.locator(".context-menu [role=menuitem]", has_text="Open a file as a table…").click()
    choose_path(page, made_up)
    dialog = page.locator(".intake-mode-dialog")
    expect(dialog).to_contain_text("How should made_up_visits.csv come in?")
    live = dialog.get_by_role("radio", name=re.compile("Live connection to the file"))
    expect(live).to_be_checked()  # live is the default
    dialog.get_by_role("radio", name=re.compile("Import into the project")).check()
    dialog.locator(".intake-mode-go").click()
    expect(dialog).to_have_count(0)

    # The copy in the project's data/, the table's script pointing at it, its tab on Output.
    copy = project / "data" / "made_up_visits.csv"
    expect(page.locator(".wb-tab.active .tab-label")).to_have_text("made_up_visits.sql", timeout=60_000)
    assert copy.read_text(encoding="utf-8") == made_up.read_text(encoding="utf-8")
    script = project / "scripts" / "made_up_visits.sql"
    assert script.read_text().splitlines()[-1] == "SELECT * FROM 'data/made_up_visits.csv'"
    output = page.get_by_role("radiogroup", name="Script or output").get_by_role("radio", name="Output")
    expect(output).to_have_attribute("aria-checked", "true")
    page.close()
