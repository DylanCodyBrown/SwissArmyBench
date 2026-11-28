"""A team on a file share in the browser (the owner, 2026-11-28): Settings' Team box finds the made-up team
folder on a stand-in computer (SWISSARMYBENCH_FIND_HOME: a network mount under it), joins it from the list,
Home shows who else is in the shared project, and a file changed outside the app is said in the guard's bar
and put back. Screenshots of each, light and dark, at twice the pixels, when SWISSARMYBENCH_SHOTS names a
folder."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.blazor.conftest import FIRST_LOAD_MS, call, serve

SHOTS = os.environ.get("SWISSARMYBENCH_SHOTS", "")
MARKER = """format = 1
name = "Finance team"
made = "2026-11-28T09:00:00Z"
made_by = "Sam"
used_at = []
"""


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp = tmp_path_factory.mktemp("teamfolder")
    home = tmp / "home"
    share = home / "srv" / "share" / "Team"
    (share / "projects").mkdir(parents=True)
    (share / "swissarmybench-team.toml").write_text(MARKER)
    (home / "proc").mkdir()
    (home / "proc" / "mounts").write_text("//made-up-files/share /srv/share cifs rw 0 0\n")
    kept = {k: os.environ.get(k) for k in ("SWISSARMYBENCH_FIND_HOME", "SWISSARMYBENCH_FIND_SYSTEM")}
    os.environ["SWISSARMYBENCH_FIND_HOME"] = str(home)
    os.environ["SWISSARMYBENCH_FIND_SYSTEM"] = "linux"
    try:
        for info in serve(tmp):
            yield info | {"share": share}
    finally:
        for key, value in kept.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _page(browser: Browser, info: dict[str, Any], path: str, dark: bool = False) -> Page:
    page = browser.new_page(
        viewport={"width": 1280, "height": 820},
        device_scale_factor=2,
        color_scheme="dark" if dark else "light",
    )
    page.set_default_timeout(15_000)
    page.goto(f"http://127.0.0.1:{info['port']}/blazor/{path}#token={info['token']}")
    page.wait_for_selector(".nav-rail", timeout=FIRST_LOAD_MS)
    return page


def _shot(page: Page, name: str, target: Any = None) -> None:
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        (target or page).screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def _both(
    browser: Browser, info: dict[str, Any], path: str, name: str, selector: str, before: Any = None
) -> None:
    """The same view in the dark theme too, for the screenshots."""
    if not SHOTS:
        return
    dark = _page(browser, info, path, dark=True)
    if before:
        before(dark)
    expect(dark.locator(selector).first).to_be_visible()
    _shot(dark, f"{name}-dark", dark.locator(selector).first)
    dark.close()


def test_find_join_presence_and_the_guard(browser: Browser, server: dict[str, Any]) -> None:
    share: Path = server["share"]
    page = _page(browser, server, "settings")
    team = page.locator(".team-fieldset")
    expect(team.locator(".team-folder-join-open")).to_be_visible()
    _shot(page, "team-box-choices-light", team)
    _both(browser, server, "settings", "team-box-choices", ".team-fieldset")

    # Find team folders: the made-up share under the stand-in computer's network mount.
    team.locator(".team-folder-find").click()
    dialog = page.locator(".dialog[aria-label='Join a team folder']")
    found = dialog.locator(".team-found-item").filter(has_text="Finance team")
    expect(found).to_contain_text("0 projects · a network mount")
    _shot(page, "team-scan-results-light", dialog)

    def scanned(dark: Page) -> None:
        dark.locator(".team-folder-find").click()
        expect(dark.locator(".team-found-item").first).to_be_visible()

    _both(
        browser, server, "settings", "team-scan-results", ".dialog[aria-label='Join a team folder']", scanned
    )
    found.locator(".team-found-join").click()
    expect(dialog.locator(".team-joined-title")).to_contain_text("Team folder: Finance team")
    dialog.locator("button:has-text('Done')").click()
    expect(team.locator(".team-name-words")).to_contain_text("Team folder: Finance team")
    assert "Finance team" in json.dumps(call(server, "GET", "/team"))

    # A shared project open here, and a made-up teammate in it (their presence file, fresh).
    project = share / "projects" / "Close"
    call(server, "POST", "/project/new", {"path": str(project)})
    call(
        server,
        "POST",
        "/workbench/save",
        {"path": str(project / "orders.sql"), "text": "select 1 as made_up\n"},
    )
    presence = project / ".sab" / "presence"
    presence.mkdir(parents=True, exist_ok=True)
    sam = {
        "name": "Sam",
        "computer": "LAPTOP-7",
        "at": time.time(),
        "page": "scripts",
        "file": "orders.sql",
        "saved": [],
    }
    (presence / "Sam-LAPTOP-7.json").write_text(json.dumps(sam))
    assert call(server, "GET", "/project/guard")["files"] == []  # the first look: every file as it is
    home = _page(browser, server, "")
    expect(home.locator(".project-presence .presence-words")).to_have_text(
        "Sam is in this project: orders.sql"
    )
    _shot(home, "presence-line-light", home.locator(".project-summary"))
    _both(browser, server, "", "presence-line", ".project-summary")

    # orders.sql changed in a text editor, outside the app: the bar says so; Put mine back.
    (project / "orders.sql").write_text("select 'edited outside' as made_up\n")
    call(server, "GET", "/project/guard")  # a look now (the server's own runs every few seconds)
    bar = home.locator(".guard-bar")
    expect(bar.locator(".guard-bar-words")).to_have_text(
        "1 file was changed outside Swiss Army Bench: orders.sql"
    )
    bar.locator(".guard-bar-review").click()
    expect(bar.locator(".guard-file[data-path='orders.sql'] .guard-restore")).to_be_visible()
    _shot(home, "changed-outside-notice-light", bar)

    def reviewed(dark: Page) -> None:
        dark.locator(".guard-bar-review").click()

    _both(browser, server, "", "changed-outside-notice", ".guard-bar", reviewed)
    bar.locator(".guard-file[data-path='orders.sql'] .guard-restore").click()
    expect(home.locator(".guard-bar")).to_have_count(0)
    assert (project / "orders.sql").read_text() == "select 1 as made_up\n"
    call(server, "POST", "/team/leave", {"keep": False})
    for opened in (page, home):
        opened.close()
