"""The Blazor My extensions page (the owner, 2026-11-29: "Rename it 'My extensions'"): every packaged
extension is built in (2026-11-27), so the page lists only what the server lists (a built-in feature's own
panel, and the user's folder extensions) with no Install and no Remove of anything built in; the rail draws
Releases and Power BI only while relevant (2026-11-29: "Show when relevant"); the palette reaches both
always."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page


def test_the_page_draws_what_the_server_lists_with_nothing_to_install(
    browser: Browser, server: dict[str, Any]
) -> None:
    listed = call(server, "GET", "/extensions")["extensions"]
    assert [e["status"] for e in listed] == ["builtin"]  # one panel of its own; no folder extension yet
    page = open_page(browser, server, "extensions")
    cards = page.locator(".extension-card")
    expect(cards).to_have_count(len(listed))
    card = page.locator(f".extension-card[data-extension={listed[0]['id']}]")
    expect(card).to_contain_text(listed[0]["name"])
    expect(card.locator(".extension-status")).to_have_text("Built in")
    expect(card.locator(".extension-install, .extension-remove")).to_have_count(0)
    expect(page.locator("button:has-text('New extension…')")).to_be_visible()
    expect(page.locator(".extension-card[data-extension=streamlit]")).to_have_count(0)
    page.close()


def test_the_rail_draws_releases_and_power_bi_when_relevant(browser: Browser, server: dict[str, Any]) -> None:
    found = call(server, "GET", "/app/areas")["areas"]
    assert [a["area"] for a in found] == ["scm", "powerbi"]
    page = open_page(browser, server, "extensions")
    expect(page.locator("h1.area-page-title")).to_have_text("My extensions")
    rail = page.locator(".nav-rail")
    for area in found:
        item = rail.locator(f".nav-rail-item[data-area={area['area']}]")
        expect(item).to_have_count(1 if area["shown"] else 0)
    page.keyboard.press("Control+Shift+P")
    for area in found:  # the palette reaches every one, on the rail or not
        expect(page.locator(".wb-palette-item", has_text=area["name"]).first).to_be_visible()
    page.keyboard.press("Escape")
    page.close()


def test_a_new_folder_extension(browser: Browser, server: dict[str, Any]) -> None:
    """New extension… makes a made-up folder extension, loaded at once: its card says Installed (folder), its
    path, Remove and Show its folder; Remove takes it away (a folder's goes at once, no restart)."""
    listed = call(server, "GET", "/extensions")["extensions"]
    page = open_page(browser, server, "extensions")
    page.click("button:has-text('New extension…')")
    dialog = page.locator(".dialog[aria-label='New extension']")
    dialog.locator("input[name=id]").fill("madeupstock")
    dialog.locator("input[name=name]").fill("Made-up stock")
    dialog.locator("button:has-text('Make it')").click()
    card = page.locator(".extension-card[data-extension=madeupstock]")
    expect(card.locator(".extension-status")).to_have_text("Installed (folder)")
    expect(card.locator(".extension-path")).to_be_visible()
    expect(card.locator("button:has-text('Show its folder')")).to_be_visible()
    card.locator("button:has-text('Remove')").click()
    # The user's Remove is always asked first: the question is waited for (a look at once, before the server
    # answered, saw no dialog and left the extension there).
    asked = page.locator(".dialog[aria-label='Remove Made-up stock']")
    asked.locator("button.danger").click()
    expect(card).to_have_count(0)
    assert call(server, "GET", "/extensions")["extensions"] == listed
    page.close()
