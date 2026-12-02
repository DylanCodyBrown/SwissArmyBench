"""The Scripts page with no document open (the owner, 2026-12-01: "each of those cards should have a
delete button with a pop up that asks if we are sure. and remove that new script button the new file button is
the only button needed"), in the browser on made-up files: a script's card asks, Cancel keeps it, Move to the
trash sends it to the trash (a made-up one) and the card goes; a library connection's card says
Delete (it goes for good: the owner, 2026-12-02) and takes it out of the library; any other recent
card is only taken off the recent list. The Notebooks page's cards have the same button."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.blazor.conftest import call, loose_file, open_page, serve


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """A server whose system trash is a made-up folder (the freedesktop Trash under XDG_DATA_HOME)."""
    tmp = tmp_path_factory.mktemp("cards")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XDG_DATA_HOME", str(tmp / "share"))
        yield from serve(tmp)


def card(page: Page, name: str) -> Any:
    return page.locator(".wb-doc-card-wrap").filter(has=page.locator(".card-title", has_text=name))


def answer(page: Page, title: str, words: str, button: str) -> None:
    dialog = page.get_by_role("dialog", name=title)
    expect(dialog).to_contain_text(words)
    dialog.get_by_role("button", name=button, exact=True).click()
    expect(dialog).to_have_count(0)


def test_a_scripts_card_asks_then_goes_to_the_trash(browser: Any, server: dict[str, Any]) -> None:
    state = call(server, "POST", "/project/new", {"path": str(server["tmp"] / "projects" / "made_up_cards")})
    folder = Path(state.get("folder") or state["project"]["folder"])
    script = folder / "scripts" / "made_up_tidy.py"
    script.parent.mkdir(exist_ok=True)
    script.write_text("x = 1\n", encoding="utf-8")
    page = open_page(browser, server, "scripts")
    expect(page.locator(".wb-landing button", has_text="New")).to_have_count(0)  # New is the top bar's only
    tidy = card(page, "made_up_tidy.py")
    delete = tidy.get_by_role("button", name="Delete made_up_tidy.py")
    expect(delete).to_have_css("opacity", "0")  # shown on hover and on keyboard focus only
    before = tidy.bounding_box()
    tidy.hover()
    expect(delete).to_have_css("opacity", "1")
    assert tidy.bounding_box() == before  # nothing moves when it shows
    delete.click()
    answer(page, "Delete made_up_tidy.py?", "made_up_tidy.py goes to the trash.", "Cancel")
    expect(tidy).to_have_count(1)
    assert script.is_file() and "path=" not in page.url  # the card was not opened
    delete.click()
    answer(page, "Delete made_up_tidy.py?", "goes to the trash", "Move to the trash")
    expect(tidy).to_have_count(0)
    assert not script.exists()
    assert (server["tmp"] / "share" / "Trash" / "files" / "made_up_tidy.py").is_file()
    page.close()


def test_a_notebooks_card_asks_then_goes_to_the_trash(browser: Any, server: dict[str, Any]) -> None:
    state = call(
        server, "POST", "/project/new", {"path": str(server["tmp"] / "projects" / "made_up_notebook_cards")}
    )
    folder = Path(state.get("folder") or state["project"]["folder"])
    notebook = folder / "made_up_sums.ipynb"
    cells = [{"kind": "markdown", "source": "# Made-up sums", "number": 1}]
    call(server, "POST", "/workbench/save", {"path": str(notebook), "cells": cells, "next_cell": 2})
    page = open_page(browser, server, "notebooks")
    expect(page.locator(".wb-landing button", has_text="New")).to_have_count(0)  # New is the top bar's only
    sums = card(page, "made_up_sums.ipynb")
    sums.hover()
    sums.get_by_role("button", name="Delete made_up_sums.ipynb").click()
    answer(page, "Delete made_up_sums.ipynb?", "goes to the trash", "Move to the trash")
    expect(sums).to_have_count(0)
    assert not notebook.exists()
    page.close()


def test_a_library_connections_card_removes_it_and_another_comes_off_recent(
    browser: Any, server: dict[str, Any]
) -> None:
    orders = {"name": "made_up_orders", "kind": "other", "template": "csv", "code": "path = 'orders.csv'"}
    call(server, "POST", "/blades", orders)
    blade = next((server["tmp"] / "state").rglob("connections/made_up_orders.blade.py"))
    loose = loose_file(server, "made_up_scratch")
    for path in (blade, loose):
        call(server, "POST", "/workbench/open", {"path": str(path)})
    page = open_page(browser, server, "scripts")
    scratch = card(page, loose.name)
    scratch.get_by_role("button", name=f"Remove {loose.name} from Recent").click()  # nothing to ask
    expect(scratch).to_have_count(0)
    assert loose.is_file()
    recent = [Path(r["path"]).name for r in call(server, "GET", "/workbench/home")["recent"]]
    assert loose.name not in recent
    connection = card(page, "made_up_orders.blade.py")
    connection.get_by_role("button", name="Delete made_up_orders from your library").click()
    answer(page, "Delete the made_up_orders connection?", "for every project", "Cancel")
    expect(connection).to_have_count(1)
    connection.get_by_role("button", name="Delete made_up_orders from your library").click()
    answer(page, "Delete the made_up_orders connection?", "cannot be undone", "Delete")
    expect(connection).to_have_count(0)
    assert not blade.exists()
    names = [b["name"] for b in call(server, "GET", "/blades")["blades"]]
    assert "made_up_orders" not in names
    page.close()
