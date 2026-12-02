"""Layout the pages keep, on made-up data: a project's card holds its long folder, the Analyze board's empty
sentence reads on one line, an empty state is centred as a whole, the Scripts page's Files rows keep their
mark and action apart, and in a narrow window (1,000 px) the Widgets window's bar and the status bar keep to
one line."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import Browser, Page, expect

from tests.e2e.blazor.conftest import FIRST_LOAD_MS, call, open_page

# Two boxes overlap when each starts before the other ends, both ways.
OVERLAP = """([a, b]) => {
  const x = document.querySelector(a).getBoundingClientRect();
  const y = document.querySelector(b).getBoundingClientRect();
  return x.left < y.right - 1 && y.left < x.right - 1 && x.top < y.bottom - 1 && y.top < x.bottom - 1;
}"""


def narrow_page(browser: Browser, info: dict[str, Any], path: str) -> Page:
    page = browser.new_page(viewport={"width": 1000, "height": 700})
    page.set_default_timeout(15_000)
    page.goto(f"http://127.0.0.1:{info['port']}/blazor/{path}#token={info['token']}")
    page.wait_for_selector(".nav-rail", timeout=FIRST_LOAD_MS)
    return page


def test_a_projects_card_holds_its_long_folder(browser: Browser, server: dict[str, Any]) -> None:
    name = "a_made_up_project_with_a_long_name_for_its_folder"
    call(server, "POST", "/project/new", {"name": name})
    page = open_page(browser, server, "?view=projects")
    card = page.locator(".explorer-card", has_text=name)
    expect(card).to_be_visible()
    spills = card.evaluate(
        """(card) => { const edge = card.getBoundingClientRect().right;
           return [...card.querySelectorAll('*')].filter((e) => e.getBoundingClientRect().right > edge + 1)
             .map((e) => e.className || e.tagName); }"""
    )
    assert spills == []
    page.close()


def test_the_empty_boards_sentence_reads_on_one_line(browser: Browser, server: dict[str, Any]) -> None:
    call(server, "POST", "/samples/store", {})
    page = open_page(browser, server, "analyze")
    sentence = page.locator(".analyze-board > p", has_text="The board is empty")
    expect(sentence).to_be_visible()
    box = sentence.bounding_box()
    assert box is not None and box["height"] < 30  # one line (it broke a word a line in one of 12 columns)
    page.close()


def test_an_empty_state_is_centred_as_a_whole(browser: Browser, server: dict[str, Any]) -> None:
    page = open_page(browser, server, "session")
    # Everyone's work shows by default (this module's tests did things): the agent's own log is empty.
    page.get_by_role("radiogroup", name="Whose").get_by_role("button", name="The agent").click()
    empty = page.locator(".empty-state")
    expect(empty).to_be_visible()
    words, button = empty.locator("p").first.bounding_box(), empty.locator(".btn").first.bounding_box()
    assert words is not None and button is not None
    middle = words["x"] + words["width"] / 2
    assert abs(button["x"] + button["width"] / 2 - middle) < 4  # the button sat at the left of centred words
    page.close()


def test_a_generated_files_row_keeps_its_mark_and_action_apart(
    browser: Browser, server: dict[str, Any]
) -> None:
    call(server, "POST", "/project/new", {"name": "made_up_rows"})
    call(server, "POST", "/samples/store", {})
    page = open_page(browser, server, "scripts")
    row = page.locator(".wb-codex-file-row", has=page.locator(".wb-codex-action")).first
    expect(row).to_be_visible()
    row.scroll_into_view_if_needed()
    row.evaluate("(row) => row.setAttribute('data-test-row', '1')")
    assert not page.evaluate(OVERLAP, ["[data-test-row] .chip", "[data-test-row] .wb-codex-action"])
    chip = row.locator(".chip").bounding_box()
    assert chip is not None and chip["height"] < 24  # "read-only" on one line
    page.close()


def test_a_narrow_widgets_bar_keeps_its_words_off_its_buttons(
    browser: Browser, server: dict[str, Any]
) -> None:
    page = narrow_page(browser, server, "widgets")
    page.locator(".wg-item, [data-widget]").first.wait_for()
    expect(page.locator(".wg-saved")).to_contain_text("Prebuilt")
    assert not page.evaluate(OVERLAP, [".wg-saved", ".wg-copy"])
    saved = page.locator(".wg-saved").bounding_box()
    assert saved is not None and saved["height"] < 24
    page.close()


def test_a_narrow_status_bar_keeps_to_one_line(browser: Browser, server: dict[str, Any]) -> None:
    made = call(server, "POST", "/samples/store", {})
    grid = next(t["grid"] for t in made["tables"] if t["name"].startswith("orders"))
    page = narrow_page(browser, server, f"tables?grid={grid}")
    expect(page.locator(".status-rows")).to_be_visible()
    tall = page.evaluate(
        """() => [...document.querySelectorAll('.status-bar > *')]
             .filter((e) => e.getBoundingClientRect().height > 26).map((e) => e.className)"""
    )
    assert tall == []
    page.close()


def test_the_apis_page_with_no_api_is_the_shared_empty_state(
    browser: Browser, server: dict[str, Any]
) -> None:
    """With no API imported the page said one grey line; it is the shared empty state now: the area's icon and
    one sentence. Add API is the header's only (2026-12-02: the empty state repeats no button), and opens the
    form."""
    page = open_page(browser, server, "apis")
    empty = page.locator(".empty-state.apis-none")
    expect(empty).to_contain_text("No imported APIs yet.")
    expect(empty.locator("svg[data-icon=apis]")).to_be_visible()
    expect(empty.get_by_role("link", name="Add API")).to_have_count(0)
    expect(page.get_by_role("link", name="Add API")).to_have_count(1)
    page.locator(".area-page-head").get_by_role("link", name="Add API").click()
    expect(page.locator("h1.area-page-title")).to_contain_text("Add API")
    page.close()


def test_the_notebooks_landing_gives_its_heading_and_cards_room(
    browser: Browser, server: dict[str, Any]
) -> None:
    """Your notebooks and the cards sat glued together (no gap between them). New notebook is the top
    bar's only (the owner, 2026-12-02), so the landing has no row of its own between them."""
    call(server, "POST", "/project/new", {"name": "made_up_landing"})
    page = open_page(browser, server, "notebooks")
    expect(page.locator(".wb-landing .card-grid .card").first).to_be_visible()
    expect(page.locator(".wb-landing > .form-row")).to_have_count(0)
    gap = page.evaluate(
        """() => { const box = (s) => document.querySelector(s).getBoundingClientRect();
           return box('.wb-landing .card-grid').top - box('.wb-landing-section').bottom; }"""
    )
    assert gap >= 8
    page.close()


def test_the_selected_rows_tab_mark_keeps_its_contrast(browser: Browser, server: dict[str, Any]) -> None:
    """In 1 tab on the Environment's selected row was blue on the selection's tint, 4.2 to 1 (under WCAG
    AA's 4.5): on that row it wears the row's own text colour."""
    call(server, "POST", "/samples/store", {})
    page = open_page(browser, server, "environment")
    row = page.locator(".env-row.sel").first
    expect(row.locator(".env-tag-grid")).to_be_visible()
    colours = row.evaluate(
        "(row) => [getComputedStyle(row.querySelector('.env-tag-grid')).color, getComputedStyle(row).color]"
    )
    assert colours[0] == colours[1]
    page.close()


def test_an_empty_files_group_says_none_under_its_heading(browser: Browser, server: dict[str, Any]) -> None:
    """The Scripts page's Files pane: the None of an empty group (APIs 0, Key vaults 0) sat flush to the
    pane's left edge; it starts where its heading's words start."""
    call(server, "POST", "/project/new", {"name": "made_up_none"})
    page = open_page(browser, server, "scripts")
    none = page.locator(".files-group .wb-codex-empty").first
    expect(none).to_be_visible()
    lefts = none.evaluate(
        """(none) => { const start = (node) => { const range = document.createRange();
             range.selectNodeContents(node); return range.getClientRects()[0].left; };
           const heading = [...none.closest('.files-group').querySelector('summary').childNodes]
             .find((n) => n.nodeType === Node.TEXT_NODE && n.textContent.trim());
           return [start(none), start(heading)]; }"""
    )
    assert abs(lefts[0] - lefts[1]) <= 3
    page.close()


def test_below_1280_the_rail_is_icons_side_panes_overlay_and_the_status_bar_sheds(
    browser: Browser, server: dict[str, Any]
) -> None:
    """The visual review's finding 21 (the owner, 2026-11-29: "Adapt below 1280"), at 1,024 px."""
    page = browser.new_page(viewport={"width": 1024, "height": 768})
    page.set_default_timeout(15_000)
    page.goto(f"http://127.0.0.1:{server['port']}/blazor/widgets#token={server['token']}")
    page.wait_for_selector(".nav-rail", timeout=FIRST_LOAD_MS)
    page.locator(".wg-item, [data-widget]").first.wait_for()
    rail = page.locator(".nav-rail").bounding_box()
    assert rail is not None and rail["width"] < 80  # icons only, the names switch on or not
    expect(page.locator(".nav-rail-name").first).to_be_hidden()
    home = page.locator(".nav-rail-item[data-area=projects]")
    home.hover()
    expect(home.locator(".nav-rail-tip")).to_be_visible()  # its name on hover
    # The side panes lie over the work: the code keeps the window's width beside the rail.
    center = page.locator(".dock-center").bounding_box()
    assert center is not None and center["width"] > 1024 - 80 - 40
    expect(page.locator(".status-bar .credit")).to_be_hidden()
    page.set_viewport_size({"width": 1360, "height": 768})
    expect(page.locator(".status-bar .credit")).to_be_visible()
    page.close()
