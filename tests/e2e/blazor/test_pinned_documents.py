"""Pinned documents and their annotations in the browser (the owner, 2026-12-02: "pin markdown files in the
project ... to the project home page where they can be fully rendered" / "it could be a card that pops
out" / "Collaborators can annotate markdown file by highlighting and right clicking and when I hover over
the annotation you can see the comments left"). A made-up plan.md pinned from its tab's "…", its card on
Home, read full screen, a block edited in place, a selection of the rendered text annotated, the hover
saying who and what, a teammate's window seeing the note and the agent's edit live, a note another
computer wrote arriving by itself, and Resolve hiding it everywhere."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, expect

from tests.e2e.blazor.conftest import call, open_page

PLAN = (
    "# Month-end plan\n\n"
    "Check the totals for the north region.\n\n"
    "- [x] Load the orders\n"
    "- [ ] Tie out the ledger\n"
    "- [ ] Send the pack\n"
)

SELECT = """(block, words) => {
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const at = node.nodeValue.indexOf(words);
    if (at < 0) continue;
    const range = document.createRange();
    range.setStart(node, at);
    range.setEnd(node, at + words.length);
    const chosen = getSelection();
    chosen.removeAllRanges();
    chosen.addRange(range);
    const box = range.getBoundingClientRect();
    return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  }
  return null;
}"""


def as_agent(server: dict[str, Any], method: str, path: str, body: Any) -> Any:
    request = urllib.request.Request(
        f"http://127.0.0.1:{server['port']}{path}",
        data=json.dumps(body).encode(),
        method=method,
        headers={
            "Authorization": f"Bearer {server['token']}",
            "Content-Type": "application/json",
            "X-Actor": "agent",
            "X-Agent-Name": "made-up-client 1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (127.0.0.1)
        return json.loads(response.read())


def open_card(page: Page, title: str) -> Any:
    card = page.locator(".pin-card", has_text=title)
    expect(card).to_be_visible()
    card.locator(".pin-card-body").click()
    reader = page.locator(".pin-reader")
    expect(reader.locator(".md-block").first).to_be_visible()
    return reader


def test_a_pinned_plan_read_edited_annotated_and_shared(browser: Browser, server: dict[str, Any]) -> None:
    state = call(server, "POST", "/project/new", {"path": str(server["tmp"] / "projects" / "made_up_pins")})
    folder = Path(state.get("folder") or state["project"]["folder"])
    call(server, "PUT", "/collaboration/profile", {"name": "Avery Lin"})
    plan = folder / "docs" / "plan.md"
    plan.parent.mkdir(exist_ok=True)
    plan.write_text(PLAN, encoding="utf-8")

    # Pinned from its tab's "…" on the Scripts page.
    scripts = open_page(browser, server, f"scripts?path={plan}")
    expect(scripts.locator(".wb-tab.active .tab-label")).to_have_text("plan.md")
    scripts.get_by_role("button", name="Document menu").click()
    scripts.locator(".menu-item", has_text="Pin to project home").click()
    expect(scripts.locator(".note-corner")).to_contain_text("Pinned plan.md")
    scripts.close()

    # Its card on Home: title, a few plain lines, the tasks done.
    page = open_page(browser, server)
    card = page.locator(".pin-card", has_text="Month-end plan")
    expect(card.locator(".pin-card-excerpt")).to_contain_text("Check the totals for the north region.")
    expect(card.locator(".pin-card-tasks")).to_have_text("1 of 3 done")

    # Read full screen; a block edited in place is saved into only its characters.
    reader = open_card(page, "Month-end plan")
    expect(reader.locator(".pin-reader-title")).to_have_text("Month-end plan")
    reader.locator(".md-block", has_text="Check the totals").click()
    box = reader.locator("textarea.md-block-edit")
    box.fill("Check the totals for the south region.")
    box.press("Escape")
    expect(reader.locator(".md-block", has_text="south region")).to_be_visible()
    for _ in range(40):
        if "south region" in plan.read_text(encoding="utf-8"):
            break
        page.wait_for_timeout(100)
    assert plan.read_text(encoding="utf-8") == PLAN.replace("north", "south")
    expect(reader).to_be_visible()  # Escape left the block, not the reader

    # A selection of the rendered text, right-clicked: Annotate….
    block = reader.locator(".md-block", has_text="south region")
    at = block.evaluate(SELECT, "south region")
    page.mouse.click(at["x"], at["y"], button="right")
    page.locator(".menu-item", has_text="Annotate…").click()
    note = page.locator(".review-box")
    note.locator("textarea").fill("Which accounts?")
    note.locator("textarea").press("Control+Enter")
    expect(reader.locator("mark.md-annot")).to_have_text("south region")
    expect(reader.locator(".pin-reader-notes")).to_contain_text("1 annotation")
    assert plan.read_text(encoding="utf-8") == PLAN.replace("north", "south")  # never text of the file

    # Hovering it shows who wrote it and what.
    reader.locator("mark.md-annot").hover()
    hover = page.locator(".annotation-hover")
    expect(hover.locator(".annotation-author")).to_have_text("Avery Lin")
    expect(hover.locator(".annotation-words")).to_have_text("Which accounts?")
    page.mouse.move(5, 5)

    # The agent's screen says which pinned document is open full screen.
    for _ in range(40):
        if "pinned document docs/plan.md open full screen" in json.dumps(call(server, "GET", "/screen")):
            break
        page.wait_for_timeout(250)
    assert "pinned document docs/plan.md open full screen" in json.dumps(call(server, "GET", "/screen"))

    # A teammate's window (another browser context) sees the card and the note.
    teammate = open_page(browser, server)
    theirs = open_card(teammate, "Month-end plan")
    expect(theirs.locator("mark.md-annot")).to_have_text("south region")
    theirs.locator("mark.md-annot").hover()
    expect(teammate.locator(".annotation-hover .annotation-words")).to_have_text("Which accounts?")
    teammate.mouse.move(5, 5)

    # The agent edits the pinned file with the Markdown commands: both open readers show it at once, and the
    # card names the agent by its MCP client's name.
    as_agent(server, "POST", "/workbench/markdown", {"path": str(plan), "block": 2, "task": 1, "done": True})
    expect(theirs.locator("input[data-task='1']")).to_be_checked()
    expect(reader.locator("input[data-task='1']")).to_be_checked()
    pins = call(server, "GET", "/project/pins")["pins"]
    assert pins[0]["tasks"]["words"] == "2 of 3 done" and pins[0]["by"] == "made-up-client 1.0"

    # A note another computer wrote into the shared folder arrives by itself.
    made = folder / ".sab" / "annotations"
    made.joinpath("20261202T120000.000000Z-sam-ortiz-5a5a5a5a.toml").write_text(
        'id = "5a5a5a5a"\npath = "docs/plan.md"\ntime = "2026-12-02T12:00:00.000000Z"\n'
        'words = "Due Friday."\n\n'
        '[author]\nname = "Sam Ortiz"\nlogin = "sam-ortiz"\n\n'
        '[anchor]\ntext = "Send the pack"\nbefore = ""\nafter = ""\nline = 7\nend = 7\n',
        encoding="utf-8",
    )
    expect(reader.locator("mark.md-annot", has_text="Send the pack")).to_be_visible(timeout=15_000)

    # Resolve hides it in both windows.
    reader.locator("mark.md-annot", has_text="south region").hover()
    page.locator(".annotation-hover .annotation-resolve").click()
    expect(reader.locator("mark.md-annot", has_text="south region")).to_have_count(0)
    expect(theirs.locator("mark.md-annot", has_text="south region")).to_have_count(0)
    expect(theirs.locator("mark.md-annot", has_text="Send the pack")).to_be_visible()

    # Escape closes the reader; the card is there with its open annotation.
    page.keyboard.press("Escape")
    expect(page.locator(".pin-reader")).to_have_count(0)
    expect(page.locator(".pin-card", has_text="Month-end plan").locator(".pin-card-notes")).to_have_text("1")
    teammate.close()
    page.close()
