"""The Blazor Releases page (the Git feature's; the owner, 2026-11-28: "the git page becomes a way to bump
versions only not track progress"), against GitHub stood in for on 127.0.0.1 (tests/github_standin.py;
real GitHub is never reached), made-up files only: signed out, a token's sign-in; Connect to a GitHub
repository; Release a new version (1.0.0, the first); a file changed: "1 file changed since 1.0.0"; 1.1.0;
the list with what changed and a file's difference; 1.0.0 opened as a read-only copy. Light and dark
screenshots when SAB_SHOTS names a folder."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.blazor.conftest import FIRST_LOAD_MS
from tests.github_standin import LOGIN, TOKEN, GitHubStandin

ROOT = Path(__file__).resolve().parents[3]
REPO = f"{LOGIN}/orders"
SHOTS = os.environ.get("SAB_SHOTS")


@pytest.fixture(scope="module")
def hub() -> Iterator[GitHubStandin]:
    with GitHubStandin() as standin:
        standin.repository(REPO, {"README.md": b"# orders\n"})
        yield standin


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory, hub: GitHubStandin) -> Iterator[dict[str, Any]]:
    """A server of its own with GitHub stood in for."""
    tmp = tmp_path_factory.mktemp("blazor-releases")
    env = os.environ | {
        "SWISSARMYBENCH_INFO": str(tmp / "server.json"),
        "SWISSARMYBENCH_STATE": str(tmp / "state"),
        "SWISSARMYBENCH_CLAUDE_DIR": str(tmp / "claude"),
        "SWISSARMYBENCH_PROJECTS_DIR": str(tmp / "projects"),
        "SWISSARMYBENCH_WORKBENCH_DIR": str(tmp / "workbench"),
        "SWISSARMYBENCH_NO_BROWSER": "1",
        "SWISSARMYBENCH_SYSTEM_DIALOGS": "off",
        "SWISSARMYBENCH_PROJECT_VENV": "off",
        "SWISSARMYBENCH_GITHUB_API": hub.url,
        "SWISSARMYBENCH_GITHUB_WEB": hub.url,
        "PYTHON_KEYRING_BACKEND": "tests.file_keyring.FileKeyring",
        "SAB_TEST_KEYRING_FILE": str(tmp / "keyring.json"),
        "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "src")]),
    }
    process = subprocess.Popen([sys.executable, "-m", "swissarmybench.server", "--port", "0"], env=env)
    info: dict[str, Any] | None = None
    for _ in range(300):
        try:
            info = json.loads((tmp / "server.json").read_text())
            break
        except (OSError, ValueError):
            time.sleep(0.1)
    assert info is not None, "the server did not start"
    yield info | {"tmp": tmp}
    process.terminate()
    process.wait(timeout=20)


def post(server: dict[str, Any], path: str, body: dict[str, Any]) -> Any:
    request = urllib.request.Request(
        f"http://127.0.0.1:{server['port']}{path}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {server['token']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310 (127.0.0.1)
        return json.loads(answer.read())


def open_releases(browser: Browser, server: dict[str, Any], dark: bool = False) -> Page:
    page = browser.new_page(
        viewport={"width": 1400, "height": 900},
        device_scale_factor=2 if SHOTS else 1,
        color_scheme="dark" if dark else "light",
    )
    page.set_default_timeout(15_000)
    page.goto(f"http://127.0.0.1:{server['port']}/blazor/x-scm#token={server['token']}")
    page.wait_for_selector(".releases-page", timeout=FIRST_LOAD_MS)
    return page


def shot(page: Page, name: str) -> None:
    if SHOTS:
        expect(page.locator(".note-corner .toast")).to_have_count(0, timeout=20_000)  # the corner clear
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / name))


def release(page: Page, bump: str, notes: str, number: str) -> None:
    """Released from History (the owner, 2026-12-02: "History's only"), then back on the Releases page."""
    page.locator(".releases-history").click()
    page.locator(".history-release").click()
    dialog = page.locator(".release-dialog")
    expect(dialog.locator(f".release-bump[data-bump={bump}] .release-bump-number")).to_have_text(number)
    dialog.locator(f".release-bump[data-bump={bump}] input").check()
    expect(dialog.locator(".release-go")).to_be_disabled()
    dialog.locator(".release-notes-input").fill(notes)
    expect(dialog.locator(".release-go")).to_have_text(f"Release {number}")
    dialog.locator(".release-go").click()
    expect(page.locator(".release-dialog")).to_have_count(0, timeout=30_000)
    expect(page.locator(f".history-release-row[data-version='{number}']")).to_be_visible(timeout=30_000)
    page.go_back()
    expect(page.locator(".release-card .release-version").first).to_have_text(number, timeout=30_000)


def test_connect_release_change_release_again_and_open_a_copy(
    browser: Browser, server: dict[str, Any], hub: GitHubStandin
) -> None:
    folder = server["tmp"] / "projects" / "Orders"
    post(server, "/project/new", {"path": str(folder)})
    (folder / "notes.md").write_text("A made-up plan\n")
    page = open_releases(browser, server)
    # Not connected: Releases is off the rail (the owner, 2026-11-29: "Show when relevant"), the page
    # reached all the same; Home's project card offers Connect to releases.
    expect(page.locator(".nav-rail-item[data-area=scm]")).to_have_count(0)
    shot(page, "rail-without-releases-light.png")
    if SHOTS:
        dark = open_releases(browser, server, dark=True)
        expect(dark.locator(".nav-rail-item[data-area=scm]")).to_have_count(0)
        shot(dark, "rail-without-releases-dark.png")
        dark.close()
    home = browser.new_page(viewport={"width": 1400, "height": 900})
    home.goto(f"http://127.0.0.1:{server['port']}/blazor/#token={server['token']}")
    expect(home.locator(".summary-head .area-action")).to_have_text(
        "Connect to releases", timeout=FIRST_LOAD_MS
    )
    home.close()
    expect(page.locator(".releases-sign-in h2")).to_have_text("Sign in to GitHub")
    if not page.locator(".team-token").is_visible():
        page.locator(".team-token-part summary").click()  # folded while Sign in with GitHub is offered
    page.locator(".team-token").fill(TOKEN)
    page.get_by_role("button", name="Use the token").click()

    expect(page.locator(".releases-connect h2")).to_contain_text("Connect Orders to a GitHub repository")
    page.locator(".releases-repo").select_option(REPO)
    page.locator(".releases-connect-go").click()
    expect(page.locator(".releases-list")).to_contain_text("Nothing released yet: the first is 1.0.0")
    # Connected: Releases comes onto the rail by itself.
    expect(page.locator(".nav-rail-item[data-area=scm]")).to_have_count(1)
    shot(page, "rail-with-releases-light.png")
    if SHOTS:
        dark = open_releases(browser, server, dark=True)
        expect(dark.locator(".nav-rail-item[data-area=scm]")).to_have_count(1)
        shot(dark, "rail-with-releases-dark.png")
        dark.close()
    expect(page.locator(".releases-unreleased-words")).to_contain_text("files to release")

    release(page, "major", "First cut", "1.0.0")
    assert "v1.0.0" in hub.repos[REPO].tags
    expect(page.locator(".releases-unreleased-words")).to_have_text("No changes since 1.0.0")

    (folder / "notes.md").write_text("A made-up plan\nWith a second line\n")
    page.reload()
    expect(page.locator(".releases-unreleased-words")).to_have_text("1 file changed since 1.0.0")
    page.locator('.releases-unreleased .release-file[data-path="notes.md"] .release-file-open').click()
    expect(page.locator(".releases-diff .monaco-diff-editor")).to_be_visible(timeout=20_000)
    expect(page.locator(".releases-unreleased .release-counts")).to_contain_text("+1")

    expect(page.locator(".releases-new")).to_have_count(0)  # one Release a new version: History's
    expect(page.locator(".releases-where")).to_contain_text("History's page")
    release(page, "minor", "Adds the second line", "1.1.0")
    assert sorted(hub.repos[REPO].tags) == ["v1.0.0", "v1.1.0"]
    cards = page.locator(".release-card")
    expect(cards).to_have_count(2)
    expect(cards.first.locator(".release-notes")).to_have_text("Adds the second line")
    cards.first.locator(".release-files-toggle").click()
    expect(cards.first.locator('.release-file[data-path="notes.md"]')).to_be_visible()
    shot(page, "releases-two-versions-light.png")

    if SHOTS:
        dark = open_releases(browser, server, dark=True)
        expect(dark.locator(".release-card")).to_have_count(2)
        dark.locator(".release-card").first.locator(".release-files-toggle").click()
        shot(dark, "releases-two-versions-dark.png")
        dark.close()

    page.locator('.release-card[data-version="1.0.0"] .release-open').click()
    said = "read-only copy of release 1.0.0 of Orders"
    expect(page.locator(".releases-copy")).to_contain_text(said, timeout=30_000)
    copy = server["tmp"] / "state" / "releases" / "Orders" / "1.0.0" / "Orders"
    assert (copy / "notes.md").read_text() == "A made-up plan\n"
    assert (folder / "notes.md").read_text() == "A made-up plan\nWith a second line\n"
    shot(page, "release-copy-light.png")
    if SHOTS:
        dark = open_releases(browser, server, dark=True)
        expect(dark.locator(".releases-copy")).to_be_visible()
        shot(dark, "release-copy-dark.png")
        dark.close()
    # A write into the open copy is refused in one sentence (the owner, 2026-11-29: "Block every write").
    refused_in_copy(browser, server, False)
    if SHOTS:
        refused_in_copy(browser, server, True)
    page.locator(".releases-back").click()
    expect(page.locator(".release-card")).to_have_count(2, timeout=30_000)
    page.close()


def refused_in_copy(browser: Browser, server: dict[str, Any], dark: bool) -> None:
    """New file into the open read-only copy: the dialog stays and says the copy's sentence."""
    page = browser.new_page(
        viewport={"width": 1400, "height": 900},
        device_scale_factor=2 if SHOTS else 1,
        color_scheme="dark" if dark else "light",
    )
    page.set_default_timeout(15_000)
    page.goto(f"http://127.0.0.1:{server['port']}/blazor/scripts?new=python#token={server['token']}")
    dialog = page.locator(".dialog[aria-label='New Python script']")
    expect(dialog).to_be_visible(timeout=FIRST_LOAD_MS)
    dialog.get_by_label("Name").fill("load_orders")
    dialog.get_by_role("button", name="Create").click()
    expect(
        page.get_by_text("This is a copy of 1.0.0; Copy into a new project to change it.").first
    ).to_be_visible()
    shot(page, f"refused-write-in-copy-{'dark' if dark else 'light'}.png")
    page.close()
