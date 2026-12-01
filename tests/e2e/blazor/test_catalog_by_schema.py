"""A connection's tree a schema at a time (the owner, 2026-12-01: "load one schema at a time"), in the Blazor
Connections page against the test bed's PostgreSQL (skipped without it: python tools/testbed/testbed.py up): its
schemas listed with their counts, none read; one opened is read from the source then and shows its tables."""

from __future__ import annotations

from typing import Any

import pytest
from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page


def test_a_schema_is_read_when_it_is_opened(browser: Browser, server: dict[str, Any]) -> None:
    pytest.importorskip("psycopg")
    from tools.testbed import testbed

    state = (testbed.read_state() or {}).get("postgres") or {}
    if "port" not in state:
        pytest.skip("The test bed is not up (python tools/testbed/testbed.py up).")
    code = (
        "import psycopg\n\nconn = psycopg.connect(\n"
        f'    host="{state["host"]}",\n    port={state["port"]},\n    dbname="{state["database"]}",\n'
        f'    user="{state["user"]}",\n    password="{state["password"]}",\n)'
    )  # the test bed's made-up password: this server has no keyring
    kind = next(t for t in call(server, "GET", "/blades/templates")["templates"] if t["id"] == "postgres")
    body = {"name": "Bed", "kind": "sql", "template": "postgres", "dialect": "postgres", "code": code}
    call(server, "POST", "/connections", body | {"variable": "conn", "catalog": kind["catalog"]})
    schema = str(state["schema"])
    page = open_page(browser, server, "connections?name=Bed")
    group = page.locator(f".conn-tree-group[data-group={schema}]")
    expect(group).to_contain_text("Not read yet")
    group.locator("summary").click()
    expect(group.locator(".conn-tree-table").first).to_be_visible()
    expect(group).not_to_contain_text("Not read yet")
    listed = call(server, "GET", "/catalogs/Bed/schemas")["schemas"]
    assert any(s["schema"] == schema and s.get("loaded") for s in listed)
