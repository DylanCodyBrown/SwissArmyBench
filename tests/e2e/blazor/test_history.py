"""History in the browser (the Session page was; the owner, 2026-12-02): a made-up script edited twice is one
session with its changes; a change opens beside the tree as a side by side diff, its added line green; a
comment on it; a search finds the comment's words and the difference's, unfolding only that release, session
and change with the word marked; a local release closes Unreleased and the next edit is Unreleased again."""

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


def _as_agent(server: dict[str, Any], path: str, body: dict[str, Any]) -> Any:
    import json
    import urllib.request

    request = urllib.request.Request(
        f"http://127.0.0.1:{server['port']}{path}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {server['token']}",
            "Content-Type": "application/json",
            "X-Actor": "agent",
            "X-Agent-Name": "Claude Opus 5.5",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310 (127.0.0.1)
        return json.loads(answer.read())


def test_hovering_a_line_says_who_last_changed_it(browser: Browser, server: dict[str, Any]) -> None:
    folder = server["tmp"] / "projects" / "made_up_lines"
    call(server, "POST", "/project/new", {"path": str(folder)})
    call(server, "PUT", "/collaboration/profile", {"name": "Avery Lin"})
    script = folder / "totals.py"
    call(
        server,
        "POST",
        "/workbench/save",
        {"path": str(script), "text": "a = 1\nb = 2\nc = 3\n", "force": True},
    )
    _as_agent(server, "/history/purpose", {"purpose": "Fix the b total"})
    _as_agent(
        server, "/workbench/save", {"path": str(script), "text": "a = 1\nb = 20\nc = 3\n", "force": True}
    )

    page = open_page(browser, server, f"scripts?path={script}")
    expect(page.locator(".wb-script-editor .view-lines")).to_contain_text("b = 20")
    marks = page.locator(".wb-script-editor .sab-blame-quiet")
    expect(marks).to_have_count(3)
    tops = sorted(range(3), key=lambda i: marks.nth(i).bounding_box()["y"])  # type: ignore[index]
    marks.nth(tops[1]).hover()
    hover = page.locator(".monaco-hover:visible")
    expect(hover).to_contain_text("Claude Opus 5.5 · agent")
    expect(hover).to_contain_text("Edited totals.py")
    page.mouse.move(0, 0)
    marks.nth(tops[0]).hover()
    expect(page.locator(".monaco-hover:visible")).to_contain_text("Avery Lin")
    # The switch tints each line by its session (off by default).
    page.mouse.move(0, 0)
    expect(page.locator(".wb-script-editor .sab-blame")).to_have_count(0)
    # A click on the agent's line opens its change in History, the tree unfolded to it.
    marks.nth(tops[1]).click()
    expect(page).to_have_url(re.compile(r"/history\?change="))
    expect(page.locator(".history-diff .history-diff-words")).to_contain_text("Edited totals.py")
    expect(page.locator(".history-change-row.focused")).to_be_visible()
    page.close()
