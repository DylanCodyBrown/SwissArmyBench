"""The Blazor front end's Settings (the theme remembered by this browser; Follow the agent, kept on this
computer, is the Session page's alone since 2026-12-02) and the Session page (the agent's entries live, the rail's count, Me and Both)."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page


def test_settings_theme_and_follow(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server, "settings")
    page.check("input[name=theme][value=dark]")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.check("input[name=theme][value=system]")
    expect(page.locator(".follow-fieldset")).to_have_count(0)
    expect(page.locator(".mcp-prompt")).to_contain_text("swissarmybench-mcp")
    page.close()
    page = open_page(browser, server, "session")
    follow = page.get_by_role("switch", name="Follow the agent")
    follow.uncheck()
    expect(follow).not_to_be_checked()
    assert call(server, "GET", "/session-log")["follow"] is False
    follow.check()
    assert call(server, "GET", "/session-log")["follow"] is True
    page.close()


def test_session_shows_the_agents_work_live(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server)
    call(server, "POST", "/samples/store")  # not the agent: the user's own
    page.click(".nav-rail-item[data-area=session]")
    expect(page.locator("h1")).to_contain_text("Session")
    page.click("button:has-text('Me')")
    expect(page.locator(".session-log")).to_contain_text("Opened orders")
    page.click("button:has-text('Everyone')")
    expect(page.locator(".session-log tbody tr").first).to_be_visible()
    # Each entry with a place is a link named for it (Go to it), and the empty log offers Launch Claude.
    expect(page.locator(".session-log .session-link").first).to_have_attribute(
        "title", __import__("re").compile("^Go to it")
    )
    page.close()


def test_an_empty_session_offers_launch_claude(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server, "session")
    page.click("button:has-text('The agent')")
    expect(page.locator(".empty-state")).to_contain_text(
        "What your agent opens, changes and makes this session shows here"
    )
    expect(page.locator(".empty-state").get_by_role("button", name="Launch Claude")).to_be_visible()
    page.close()
