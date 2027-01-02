"""Extensions in Settings (My extensions went into it, 2027-01-01): a built-in feature's own panel in the
Built in section, with no Install and no Remove; the user's folder extensions in the Advanced section; the old
address lands there. The rail draws Releases only while relevant (2026-11-29: "Show when relevant"); the
palette reaches it always."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page


def test_settings_draws_what_the_server_lists_with_nothing_to_install(
    browser: Browser, server: dict[str, Any]
) -> None:
    listed = call(server, "GET", "/extensions")["extensions"]
    assert [e["status"] for e in listed] == ["builtin"]  # one panel of its own; no folder extension yet
    page = open_page(browser, server, "extensions")  # the old address lands on Settings' Advanced
    page.wait_for_url("**/settings?section=advanced")
    expect(page.locator(".nav-rail-item[data-area=extensions]")).to_have_count(0)
    builtin = page.locator(f"[data-section=builtin] [data-extension={listed[0]['id']}]")
    expect(builtin).to_contain_text(listed[0]["name"])
    expect(builtin.locator(".extension-panel")).to_have_count(1)
    expect(builtin.locator(".extension-install, .extension-remove")).to_have_count(0)
    advanced = page.locator("[data-section=advanced]")
    expect(advanced.locator(".extension-new")).to_be_visible()
    expect(advanced.locator(".extension-card")).to_have_count(0)
    page.close()


def test_the_rail_draws_releases_when_relevant(browser: Browser, server: dict[str, Any]) -> None:
    found = call(server, "GET", "/app/areas")["areas"]
    assert [a["area"] for a in found] == ["scm"]
    page = open_page(browser, server, "settings")
    expect(page.locator("h1.area-page-title")).to_have_text("Settings")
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
    path, Delete… and Show its folder; Delete… takes it away (a folder's goes at once, no restart)."""
    listed = call(server, "GET", "/extensions")["extensions"]
    page = open_page(browser, server, "settings?section=advanced")
    page.click("[data-section=advanced] .extension-new")
    dialog = page.locator(".dialog[aria-label='New extension']")
    dialog.locator("input[name=id]").fill("madeupstock")
    dialog.locator("input[name=name]").fill("Made-up stock")
    dialog.locator("button:has-text('Make it')").click()
    card = page.locator(".extension-card[data-extension=madeupstock]")
    expect(card.locator(".extension-status")).to_have_text("Installed (folder)")
    expect(card.locator(".extension-path")).to_be_visible()
    expect(card.locator("button:has-text('Show its folder')")).to_be_visible()
    card.locator("button:has-text('Delete…')").click()
    # The user's Delete… is always asked first: the question is waited for (a look at once, before the server
    # answered, saw no dialog and left the extension there).
    asked = page.locator(".dialog[aria-label='Delete Made-up stock']")
    asked.locator("button.danger").click()
    expect(card).to_have_count(0)
    assert call(server, "GET", "/extensions")["extensions"] == listed
    page.close()
