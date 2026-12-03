"""The Blazor Grids page's headers, values and steps (the classic gridView.ts headers, headerCard.ts,
valueViewer.ts, cellMenu.ts, profileView.ts, stepsStrip.ts, stepsPanel.ts) on the made-up sample store."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, ViewportSize, expect

from tests.e2e.blazor.conftest import call, open_page

WIDE: ViewportSize = {"width": 1900, "height": 900}


def orders(server: dict[str, Any]) -> str:
    made = call(server, "POST", "/samples/store", {})
    return str(next(t["grid"] for t in made["tables"] if t["name"].startswith("orders")))


def test_a_header_rests_renames_and_the_corner_selects_all(browser: Browser, server: dict[str, Any]) -> None:
    grid = orders(server)
    page = open_page(browser, server, f"workbench?grid={grid}")
    page.set_viewport_size(WIDE)
    header = page.locator(".ag-header-cell[col-id=status] .sab-header")
    expect(header).to_be_visible()
    header.hover()
    card = page.locator(".header-card")
    expect(card).to_contain_text("status")
    expect(card).to_contain_text("Distinct")
    page.mouse.move(5, 5)
    expect(card).to_have_count(0)

    # The corner is Select all's alone (the owner, 2026-11-23: "those cant share a box").
    expect(page.locator(".sab-corner-cell button")).to_have_count(1)
    page.click(".sab-corner")
    expect(page.locator(".status-selection")).to_contain_text("Count")
    # The column profiles in the headers: the Column row's Profiles in headers, pressed while on.
    profiles = page.locator(".ribbon-btn[data-tool=col-profiles]")
    profiles.click()
    expect(profiles).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".ag-header-cell[col-id=status] .sab-header-stats")).to_contain_text("distinct")
    profiles.click()
    expect(page.locator(".ag-header-cell[col-id=status] .sab-header-stats")).to_have_count(0)

    # A double-click on a name renames it there: a rename step.
    header.dblclick()
    box = page.get_by_label("New name for status")
    box.fill("state")
    box.press("Enter")
    expect(page.locator(".steps-strip")).to_contain_text("state")
    step = call(server, "GET", f"/grids/{grid}")["steps"][-1]
    assert step["kind"] == "rename" and step["params"]["mapping"] == {"status": "state"}
    page.close()


def test_a_cells_value_and_the_analyze_sends(browser: Browser, server: dict[str, Any]) -> None:
    grid = orders(server)
    page = open_page(browser, server, f"workbench?grid={grid}")
    page.set_viewport_size(WIDE)
    cell = page.locator(".ag-row[row-index='0'] .ag-cell[col-id=status]")
    expect(cell).not_to_have_text("")
    cell.dblclick()
    viewer = page.locator(".dialog")
    expect(viewer).to_contain_text("status, row 1")
    expect(viewer.locator(".badge")).to_contain_text("Text")
    viewer.get_by_role("button", name="Send to Analyze").click()
    expect(page.locator(".note-corner")).to_contain_text("On the Analyze board: a note.")
    viewer.locator(".dialog-foot").get_by_role("button", name="Close").click()

    cell.click(button="right")
    menu = page.locator(".context-menu")
    expect(menu).to_contain_text("Send the row to Analyze")
    menu.get_by_role("menuitem", name="Send the row to Analyze").click()
    expect(page.locator(".note-corner")).to_contain_text("On the Analyze board")

    # A header's menu: Profile… opens the column's profile; Profile to Analyze sends it.
    page.click(".ag-header-cell[col-id=amount] .sab-header-name", button="right")
    page.get_by_role("menuitem", name="Profile…").click()
    profile = page.locator(".dialog")
    expect(profile).to_contain_text("Profile of amount")
    expect(profile.locator(".stat-grid")).to_contain_text("Median")
    expect(profile).to_contain_text("Distribution")
    profile.get_by_label("Column to profile").select_option("status")
    expect(profile).to_contain_text("Profile of status")
    profile.get_by_role("button", name="Send to Analyze").click()
    # Its own line, said once both cards are on the board: the row's line above ("... a note.") still shows
    # for a few seconds, and waiting for the words they share read the board before the profile had arrived.
    expect(page.locator(".note-corner")).to_contain_text("On the Analyze board: a note and its chart.")
    cards = call(server, "GET", f"/grids/{grid}/cards")
    assert any(
        "Profile of status" in str(c)
        for c in (cards.get("cards", cards) if isinstance(cards, dict) else cards)
    )
    page.close()


def test_the_steps_panel_previews_and_undo_brings_a_step_back(
    browser: Browser, server: dict[str, Any]
) -> None:
    grid = orders(server)
    call(
        server,
        "POST",
        f"/grids/{grid}/step-ops",
        {"op": "add", "step": {"kind": "limit", "params": {"n": 10}}},
    )
    page = open_page(browser, server, f"workbench?grid={grid}")
    strip = page.locator(".steps-strip")
    expect(strip).to_contain_text("Keep the first 10 rows")
    # The Table row's Steps opens the steps in a window of their own (the classic ?panel=steps; the strip's
    # View steps went, 2026-12-02); a step's words preview it there.
    expect(page.locator("[data-tool=view-steps]")).to_have_count(0)
    with page.context.expect_page() as opened:
        page.click(".ribbon [data-tool=steps]")
    window = opened.value
    window.wait_for_selector(".panel-window", timeout=60_000)
    panel = window.locator(".dialog")
    expect(panel).to_contain_text("Source: orders")
    expect(panel).to_contain_text("(120 rows, version")
    expect(panel).to_contain_text("120 → 10 rows")
    panel.locator(".step:not(.source) .text").first.click()
    expect(panel.locator(".step.previewing")).to_have_count(1)
    window.close()

    # A step removed says so, with Undo; Clear the steps too.
    strip.get_by_role("button", name="Remove: Keep the first 10 rows").click()
    expect(page.locator(".note-corner")).to_contain_text("Removed the step: Keep the first 10 rows")
    page.locator(".note-corner").get_by_role("button", name="Undo").click()
    expect(strip).to_contain_text("Keep the first 10 rows")
    page.click("[data-tool=clear-steps]")
    expect(page.locator(".note-corner")).to_contain_text("Cleared the step")
    assert call(server, "GET", f"/grids/{grid}")["steps"] == []
    page.close()


def test_the_key_finder_finds_as_it_opens(browser: Browser, server: dict[str, Any]) -> None:
    grid = orders(server)
    page = open_page(browser, server, f"workbench?grid={grid}")
    # The Key Finder opens in a window of its own (the classic ?panel=keys).
    page.click(".ribbon-more")
    with page.context.expect_page() as opened:
        page.click("[data-tool=keyfinder]")
    grids = page
    page = opened.value
    page.wait_for_selector(".panel-window", timeout=60_000)
    dialog = page.locator(".dialog")
    expect(dialog).to_contain_text("Most distinct column combination in")
    expect(dialog).to_contain_text("tells every one of all 120 rows apart")
    expect(dialog).to_contain_text("column pairs share values")
    row = dialog.locator(".kf-row", has_text="customer_id").first
    row.click()
    expect(dialog.locator(".kf-sample")).to_contain_text("shared")
    row.get_by_role("button", name="Add as relationship").click()
    expect(row.get_by_role("button", name="Add as relationship")).to_be_disabled()
    assert any(
        r["from_columns"] == ["customer_id"] for r in call(server, "GET", "/relationships")["relationships"]
    )
    dialog.get_by_role("button", name="Send to Analyze").click()
    expect(page.locator(".note-corner")).to_contain_text("On the Analyze board")
    page.close()
    grids.close()


def test_a_header_click_edits_the_tables_one_sort(browser: Browser, server: dict[str, Any]) -> None:
    """The visual review's finding 6 (the owner, 2026-11-29: "Edit the one sort"): the arrow shows the sort
    step's direction; a click cycles ascending, descending, none on that one step, never a second one."""
    grid = orders(server)
    call(
        server,
        "POST",
        f"/grids/{grid}/step-ops",
        {"op": "add", "step": {"kind": "sort", "params": {"keys": [["amount", "desc"]]}}},
    )
    page = open_page(browser, server, f"workbench?grid={grid}")
    page.set_viewport_size(WIDE)
    arrow = page.locator(".ag-header-cell[col-id=amount] .sab-header-sort")
    expect(arrow).to_have_text("↓")
    strip = page.locator(".steps-strip")
    expect(strip).to_contain_text("Sort by amount descending")

    def sorts() -> list[Any]:
        return [s for s in call(server, "GET", f"/grids/{grid}")["steps"] if s["kind"] == "sort"]

    arrow.click()  # descending was on: the next is none, the one sort taken away
    expect(arrow).to_have_text("⇅")
    expect(strip).not_to_contain_text("Sort by")
    assert sorts() == []
    arrow.click()
    expect(arrow).to_have_text("↑")
    expect(strip).to_contain_text("Sort by amount ascending")
    arrow.click()
    expect(arrow).to_have_text("↓")
    expect(strip).to_contain_text("Sort by amount descending")
    assert [s["params"]["keys"] for s in sorts()] == [[["amount", "desc"]]]  # one sort step, edited
    page.locator(".ag-header-cell[col-id=order_id] .sab-header-sort").click(modifiers=["Shift"])
    expect(strip).to_contain_text("Sort by amount descending, order_id ascending")
    assert len(sorts()) == 1
    page.close()
