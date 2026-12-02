"""History in the browser (the Session page was; the owner, 2026-12-02): a made-up script edited twice is one
session with its changes; a change opens beside the tree as a side by side diff, its added line green; a comment
on it; a search finds the comment's words and the difference's, unfolding only that release, session and
change with the word marked; a local release closes Unreleased and the next edit is Unreleased again."""

from __future__ import annotations

import re
from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page

LOAD = "def load_orders(path):\n    rows = read(path)\n    return rows\n"


def test_edit_comment_search_and_release_here(browser: Browser, server: dict[str, Any]) -> None:
    folder = server["tmp"] / "projects" / "made_up_history"
    call(server, "POST", "/project/new", {"path": str(folder)})
    call(server, "PUT", "/collaboration/profile", {"name": "Avery Lin"})
    script = folder / "load.py"
    call(server, "POST", "/workbench/save", {"path": str(script), "text": LOAD, "force": True})
    edited = LOAD.replace("    return rows", "    reconcile_ledger(rows)\n    return rows")
    call(server, "POST", "/workbench/save", {"path": str(script), "text": edited, "force": True})

    page = open_page(browser, server, "history")
    expect(page.locator("h1")).to_contain_text("History · made_up_history")
    unreleased = page.locator(".history-release-row[data-version='Unreleased']")
    expect(unreleased).to_have_attribute("aria-expanded", "true")
    session = page.locator(".history-session-row").first
    expect(session).to_contain_text("Avery Lin")
    expect(session).to_have_attribute("aria-expanded", "true")
    change = page.locator(".history-change-row", has_text="load.py").first
    expect(change).to_contain_text("Made load.py")

    # Opened: the side by side difference beside the tree, the added line green.
    change.click()
    diff = page.locator(".history-diff")
    expect(diff.locator(".editor.modified")).to_contain_text("reconcile_ledger")
    expect(diff.locator(".query-diff-side.side-left")).to_contain_text("Before")
    expect(diff.locator(".query-diff-side.side-right")).to_contain_text("Avery Lin")
    added = diff.locator(".editor.modified .line-insert").first
    expect(added).to_be_attached()
    colour = added.evaluate("e => getComputedStyle(e).backgroundColor")
    assert colour not in ("rgba(0, 0, 0, 0)", "transparent"), colour

    # A comment on the change.
    box = page.locator(".history-comments-row[data-key^='m:c:'] .history-comment-input")
    box.fill("Check the ledger totals with finance")
    box.press("Enter")
    expect(page.locator(".history-comment-words")).to_contain_text("Check the ledger totals")

    # A search finds the comment's words, and the difference's: only its branch open, the word marked.
    search = page.locator(".history-search")
    search.fill("finance")
    search.press("Enter")
    expect(page.locator(".history-change-row.matched")).to_have_count(1)
    expect(page.locator(".history-found")).to_contain_text("1 change matches")
    search.fill("reconcile_ledger")
    search.press("Enter")
    expect(page.locator(".history-release-row")).to_have_count(1)
    expect(page.locator(".history-release-row")).to_have_attribute("aria-expanded", "true")
    expect(page.locator(".history-session-row")).to_have_count(1)
    expect(page.locator(".history-change-row.matched")).to_have_count(1)
    page.locator(".history-change-row.matched").click()
    expect(page.locator(".history-diff .history-match").first).to_be_attached()
    search.press("Escape")
    expect(page.locator(".history-found")).to_have_count(0)

    # Released here (no GitHub): Unreleased closes; the next edit is Unreleased again.
    page.locator(".history-release").click()
    notes = page.locator(".release-notes-input")
    expect(notes).not_to_have_value("")
    page.locator(".release-go").click()
    expect(page.locator(".history-release-row[data-version='1.0.0']")).to_be_visible()
    call(server, "POST", "/workbench/save", {"path": str(script), "text": edited + "# done\n", "force": True})
    expect(unreleased).to_contain_text(re.compile(r"1 change\b"))
    page.close()
