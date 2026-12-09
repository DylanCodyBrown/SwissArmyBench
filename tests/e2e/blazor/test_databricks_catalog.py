"""A Databricks connection's Unity Catalog in the Blazor Connections page (the owner, 2026-12-09, "1-4"): the
tree goes catalog, schema, table when the schemas span more than one catalog; a schema opened is read from the
source (the made-up workspace of tests/databricks_standin.py, which the connection's own code puts first on
its path: a blade runs in isolated mode); the Add connection form offers the four sign-ins, the personal
access token a Local connection."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, expect

from tests.e2e.blazor.conftest import call, open_page, serve

ROOT = Path(__file__).resolve().parents[3]

# The stand-in package the connection's code imports in the server's child processes: the made-up workspace,
# any token taken (the sign-ins are tests/test_databricks.py's).
PACKAGE = """from tests import databricks_standin as _made_up

_workspace = _made_up.Workspace().made_up()
_workspace.connect = lambda host, path, token, options: _made_up.Connection(_workspace)
sql = _workspace.module().sql
"""


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp = tmp_path_factory.mktemp("databricks")
    (tmp / "standin" / "databricks").mkdir(parents=True)
    (tmp / "standin" / "databricks" / "__init__.py").write_text(PACKAGE, encoding="utf-8")
    yield from serve(tmp)


def _lakehouse(server: dict[str, Any]) -> None:
    from tests import databricks_standin as made_up

    paths = [str(server["tmp"] / "standin"), str(ROOT)]
    code = (
        f"import sys\n\nsys.path[:0] = {paths!r}\n"
        "from databricks import sql  # noqa: E402\n\nconn = sql.connect(\n"
        f'    server_hostname="{made_up.HOST}",\n    http_path="{made_up.HTTP_PATH}",\n'
        f'    access_token="{made_up.PERSONAL_TOKEN}",\n)'
    )  # the stand-in's made-up token: this server has no keyring
    kind = next(t for t in call(server, "GET", "/blades/templates")["templates"] if t["id"] == "databricks")
    body = {
        "name": "Lakehouse",
        "kind": "sql",
        "template": "databricks",
        "dialect": "databricks",
        "code": code,
    }
    call(server, "POST", "/connections", body | {"variable": "conn", "catalog": kind["catalog"]})


def test_unity_catalog_is_catalog_then_schema_then_table(browser: Browser, server: dict[str, Any]) -> None:
    _lakehouse(server)
    page = open_page(browser, server, "connections?name=Lakehouse")
    sales = page.locator(".conn-tree-database[data-database]", has_text="sales")
    finance = page.locator(".conn-tree-database[data-database]", has_text="finance")
    expect(sales).to_be_visible(timeout=30_000)
    expect(finance).to_be_visible()
    retail = sales.locator(".conn-tree-group[data-group=retail]")
    expect(retail).to_contain_text("Not read yet")
    retail.locator("summary").click()
    expect(retail.locator(".conn-tree-table", has_text="orders")).to_be_visible(timeout=30_000)
    expect(retail.locator(".conn-tree-table", has_text="customers")).to_be_visible()
    # Both catalogs have a schema named shared: each sits under its own catalog.
    expect(sales.locator(".conn-tree-group[data-group=shared]")).to_have_count(1)
    expect(finance.locator(".conn-tree-group[data-group=shared]")).to_have_count(1)
    page.close()


def test_the_form_offers_the_portable_sign_ins_first(server: dict[str, Any]) -> None:
    kind = next(t for t in call(server, "GET", "/connections/types")["types"] if t.get("id") == "databricks")
    ways = kind["sign_ins"]
    assert [w["label"] for w in ways] == [
        "Service principal (OAuth machine-to-machine)",
        "App registration (Microsoft Entra)",
        "Managed identity (in Azure: a Function App, App Service or VM)",
        "Personal access token",
    ]
    assert [bool(w.get("local")) for w in ways] == [False, False, False, True]
