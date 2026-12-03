"""The six graphical upgrades (the owner, 2026-11-27: "Fix it all") on made-up data: Home's four figure tiles
and its shortened path; the ERD's shared header and empty state; a connection card's short amber badge with
the whole sentence on hover; the Canvas landing's cards (Open, Play, Export); the Project Explorer's card;
Settings in one column with its section list; and the Canvas's bottom bar on one line at 1,360 px."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page
from tests.e2e.blazor.test_connections_parity import saved_shop


def made_up_project(server: dict[str, Any], name: str, kind: str = "bi") -> Path:
    """A made-up project with the sample store's tables, one more notebook and one script."""
    made = call(server, "POST", "/project/new", {"name": name, "type": kind})
    folder = Path(made["project"]["path"])
    call(server, "POST", "/samples/store", {})
    (folder / "analysis.ipynb").write_text(
        '{"cells": [], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}\n', encoding="utf-8"
    )
    (folder / "load.py").write_text("print('made up')\n", encoding="utf-8")
    return folder


def test_homes_figure_tiles_and_short_path(browser: Browser, server: dict[str, Any]) -> None:
    folder = made_up_project(server, "made_up_figures")
    summary = call(server, "GET", "/project/summary")
    page = open_page(browser, server)
    tiles = page.locator(".summary-figures .summary-figure")
    expect(tiles).to_have_count(4)

    # Each tile's number is the summary's own count; the tables' tile adds up the rows in memory.
    rows = sum(t["rows"] or 0 for t in summary["tables"])
    tables = page.locator("[data-figure=tables]")
    expect(tables.locator("strong")).to_have_text(str(len(summary["tables"])))
    expect(tables).to_contain_text(f"{rows:,} rows in memory")
    notebooks = [d["name"] for d in summary["documents"] if d["kind"] == "notebook"]
    scripts = [d["name"] for d in summary["documents"] if d["kind"] == "script"]
    assert "analysis.ipynb" in notebooks and "load.py" in scripts
    expect(page.locator("[data-figure=notebooks] strong")).to_have_text(str(len(notebooks)))
    expect(page.locator("[data-figure=notebooks]")).to_contain_text(notebooks[0])
    expect(page.locator("[data-figure=scripts] strong")).to_have_text(str(len(scripts)))
    expect(page.locator("[data-figure=connections] strong")).to_have_text(str(len(summary["connections"])))
    # The four sit on one line at this width, above the sections.
    tops = tiles.evaluate_all("els => els.map(e => Math.round(e.getBoundingClientRect().top))")
    assert len(set(tops)) == 1
    assert tops[0] < page.locator("[data-section=tables]").bounding_box()["y"]  # type: ignore[index]

    # The path is its end; the whole of it is the hover's.
    path = page.locator("[data-fact=folder] code")
    expect(path).to_have_text(f"…/{folder.parent.name}/{folder.name}")
    expect(path).to_have_attribute("title", str(folder))

    # A tile is a link, reached by the keyboard, to where its things live.
    tables.focus()
    assert tables.evaluate("e => getComputedStyle(e).outlineStyle") != "none"
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"/blazor/workbench\?tables=1$"))
    page.close()


def test_the_erd_has_the_shared_header_and_empty_state(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/samples/store", {})
    opened = len(call(server, "GET", "/grids")["grids"])
    page = open_page(browser, server, "erd")
    head = page.locator(".erd-page .area-page-head")
    expect(head.locator(".area-page-title")).to_have_text("ERD")
    expect(head.get_by_role("button", name="Manage relationships")).to_be_visible()
    expect(head).to_contain_text("Import relationships")
    empty = page.locator(".erd-page .empty-state")
    expect(empty.locator("strong")).to_have_text("No relationships yet")
    expect(empty).to_contain_text(f"looks through the {opened} open tables")
    expect(empty.get_by_role("button", name="Find relationships")).to_be_visible()
    # Centred in the page, as every other page's empty state.
    box, body = empty.bounding_box(), page.locator(".erd-page .area-page-body").bounding_box()
    assert box and body
    assert abs((box["x"] + box["width"] / 2) - (body["x"] + body["width"] / 2)) < 24
    page.close()


def test_a_connection_cards_badge_says_the_whole_sentence_on_hover(
    browser: Browser, server: dict[str, Any]
) -> None:
    name = saved_shop(server)
    card = next(c for c in call(server, "GET", "/connections/usage")["connections"] if c["name"] == name)
    whole = "\n".join(note["words"] for note in card["local"])
    assert whole.startswith("Only works on your machine: ")
    page = open_page(browser, server, "connections")
    badge = page.locator(f".connection-card[data-name={name}] .local-only-badge")
    # In view: the short words only. On hover and for a screen reader: the whole sentence.
    expect(badge.locator("[aria-hidden=true]").last).to_have_text("Local connection")
    expect(badge).to_have_attribute("title", whole)
    expect(badge.locator(".sr-only")).to_have_text(whole.replace("\n", " "))
    assert badge.evaluate("e => e.getBoundingClientRect().height") < 30  # one short line, never a paragraph
    link = page.locator(f".connection-card[data-name={name}]")
    assert link.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    page.close()


def test_the_project_explorers_card(browser: Browser, server: dict[str, Any]) -> None:
    folder = made_up_project(server, "made_up_card_shop")
    page = open_page(browser, server, "?view=projects")
    card = page.locator(".explorer-card", has_text="made_up_card_shop")
    expect(card.locator("[data-fact=type]")).to_have_text("Analysis")
    expect(card.locator("[data-fact=where]")).to_have_text("Local")
    expect(card.locator("[data-fact=opened]")).to_have_text(
        re.compile(r"^Opened (just now|\d+ minutes? ago)$")
    )
    counts = card.locator(".explorer-count")
    expect(counts.filter(has_text="notebook")).to_have_text("2 notebooks")
    expect(counts.locator("svg").first).to_be_visible()
    shown = card.locator(".explorer-folder span")
    expect(shown).to_have_text("…/" + "/".join(folder.parts[-4:]))
    expect(card.locator(".explorer-folder")).to_have_attribute("title", str(folder))
    # The open project's stripe is the on accent's (never the red: the visual review's finding 2).
    accent = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--on').trim()")
    probe = "e => { const s = getComputedStyle(e); return [s.borderLeftWidth, s.borderLeftColor]; }"
    width, colour = card.evaluate(probe)
    expected = page.evaluate(
        "c => { const e = document.createElement('i'); e.style.color = c; document.body.append(e);"
        " const v = getComputedStyle(e).color; e.remove(); return v; }",
        accent,
    )
    assert (width, colour) == ("4px", expected)
    expect(card.get_by_role("button", name="Show in folder")).to_be_visible()
    page.close()


def test_settings_section_list_jumps_and_marks_the_section_in_view(
    browser: Browser, server: dict[str, Any]
) -> None:
    page = open_page(browser, server, "settings")
    page.set_viewport_size({"width": 1360, "height": 620})
    nav = page.locator(".settings-nav")
    expect(nav.locator(".settings-nav-item").first).to_have_text("Theme")
    expect(nav.locator(".settings-nav-item").nth(1)).to_have_text("Team")
    expect(nav.locator("[aria-current=true]")).to_have_text("Theme")
    # One column: every box under the one before it, the Team box first after Theme.
    boxes = page.locator(".settings-sections .fieldset")
    lefts = boxes.evaluate_all("els => els.map(e => Math.round(e.getBoundingClientRect().left))")
    assert len(set(lefts)) == 1 and len(lefts) >= 6
    assert "team-fieldset" in (boxes.nth(1).get_attribute("class") or "")

    # A click jumps: the box comes into view and its line is marked.
    nav.get_by_role("button", name="Beta").click()
    expect(page.locator(".beta-fieldset")).to_be_in_viewport()
    expect(nav.locator("[aria-current=true]")).to_have_text("Beta")
    expect(nav).to_be_in_viewport()  # the list stays where it is as the page scrolls

    # Scrolled by hand, the mark follows the box in view.
    page.locator(".area-page-body").evaluate("e => e.scrollTo({ top: 0 })")
    page.locator(".area-page-body").dispatch_event("wheel")
    expect(nav.locator("[aria-current=true]")).to_have_text("Theme")

    # By the keyboard: Enter on a line jumps and the focus goes on from that box.
    nav.get_by_role("button", name="Claude").focus()
    page.keyboard.press("Enter")
    expect(nav.locator("[aria-current=true]")).to_have_text("Claude")
    expect(page.locator(".claude-fieldset")).to_be_focused()
    page.close()
