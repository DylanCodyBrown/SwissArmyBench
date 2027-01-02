"""A file changed on disk on the Blazor Grids page (the classic fileChanged.ts): a table read from a file that
changed on disk, its tab's dot and its pane's Reload and Not now. (A sandbox table's grid went with the data
sandbox, 2027-01-01.)"""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page


def test_a_file_changed_on_disk_offers_reload(browser: Browser, server: dict[str, Any]) -> None:
    made_up = server["tmp"] / "made_up_targets.csv"
    made_up.write_text("region,target\nNorth,10\n", encoding="utf-8")
    call(server, "POST", "/datasets/made_up_targets/load", {"path": str(made_up)})
    grid = next(
        g["grid"] for g in call(server, "GET", "/grids")["grids"] if g["dataset"] == "made_up_targets"
    )
    page = open_page(browser, server, f"workbench?grid={grid}")
    expect(page.locator(".status-rows")).to_contain_text("of 1")
    # The server looks at a watched file every few seconds: its first look keeps the file as it was read.
    page.wait_for_timeout(4_000)
    made_up.write_text("region,target\nNorth,10\nSouth,20\n", encoding="utf-8")
    bar = page.locator(".file-changed")
    expect(bar).to_contain_text("Changed on disk", timeout=30_000)
    bar.get_by_role("button", name="Reload").click()
    expect(page.locator(".status-rows")).to_contain_text("of 2")
    expect(page.locator(".file-changed")).to_have_count(0)
    expect(page.locator(".note-corner")).to_contain_text("made_up_targets updated to version")
    # A link to a grid that closed since says so (a Session entry's Go to it).
    call(server, "DELETE", f"/grids/{grid}")
    page.goto(page.url)
    expect(page.locator(".note-corner")).to_contain_text("It is not open any more.")
    page.close()
