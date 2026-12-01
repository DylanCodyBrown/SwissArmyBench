"""Catalogs that never slow a project's open (the owner, 2026-12-01: "I have a hunch our catalog builder is
what's killing the projects when I open. It could probably use a bit of dynamic SQL magic to speed it up and
load one schema at a time"). The rules (domain/catalog_loading.py) and the flow through the app: a schema
listed but not read is in the tree with its count, read when it is opened or named; a failure is kept with its
kind and Retry and never tried again by itself. The source is stood in for by a made-up warm worker (each
piece counted); the real worker and the adapter's queries are held in tests/test_catalog_by_schema.py and
against the test bed below. Made-up data only."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

import pytest

from swissarmybench.domain import catalog_loading as rules
from swissarmybench.server.blade_runner import RefreshError
from tests.conftest import AGENT, AUTH, make_client

COLUMNS = [
    "table_catalog",
    "table_schema",
    "table_name",
    "table_type",
    "column_name",
    "data_type",
    "is_nullable",
]
SOURCE = {
    "sales": [["shop", "sales", "orders", "BASE TABLE", "order_id", "integer", "NO"],
              ["shop", "sales", "orders", "BASE TABLE", "amount", "numeric", "YES"],
              ["shop", "sales", "customers", "BASE TABLE", "customer_id", "integer", "NO"]],
    "hr": [["shop", "hr", "staff", "BASE TABLE", "staff_id", "integer", "NO"]],
}  # fmt: skip


def test_a_failure_is_read_into_its_kind() -> None:
    assert rules.failure("x", missing=["WAREHOUSE_PASSWORD"]).kind == rules.MISSING_VALUE
    assert rules.failure('FATAL: password authentication failed for user "reader"').kind == rules.SIGN_IN
    assert rules.failure("AADSTS50076: multi-factor needed").kind == rules.SIGN_IN
    assert rules.failure("No module named 'psycopg'").kind == rules.DRIVER
    assert rules.failure("x", missing_module="mssql_python").kind == rules.DRIVER
    assert rules.failure("Shop did not answer within 600 seconds and was stopped.").kind == rules.TIMEOUT
    assert rules.failure("relation does not exist").kind == rules.OTHER
    said = rules.failure("password authentication failed").to_json()
    assert said["state"] == "failed" and said["retry"] is True


def test_the_schemas_a_reference_names() -> None:
    listed = ["Sales", "hr", "dbo"]
    assert rules.schemas_named(("sales", "orders"), listed) == ["Sales"]
    assert rules.schemas_named(("shop", "hr", "staff"), listed) == ["hr"]
    assert rules.schemas_named(("orders",), listed) == []


def test_the_shared_catalogs_tables_as_listing_rows() -> None:
    columns, rows = rules.shared_rows([("shop", "sales", "orders", "table", [("id", "int", False)])])
    assert columns[1] == "table_schema" and rows == [
        ["shop", "sales", "orders", "BASE TABLE", "id", "int", "NO"]
    ]
    assert rules.fresh_words(None, 100.0, rules.KNOWN_SHARED).startswith("known from the library")
    assert rules.fresh_words(40.0, 100.0) == "read from the source 1 min ago"


class _Source:
    """A warm worker stood in for: the made-up source, a schema at a time, each piece counted."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    async def __call__(self, blade: Any, request: dict[str, Any]) -> dict[str, Any]:
        self.asked.append((request["op"], str(request.get("schema") or "")))
        if request["op"] == "schemas":
            return {"schemas": [["shop", "sales", 2], ["shop", "hr", 1], ["shop", "locked", 4]]}
        if request.get("schema") == "locked":
            raise RefreshError('FATAL: password authentication failed for user "reader"')
        return {"columns": COLUMNS, "rows": SOURCE[str(request["schema"])]}


def _wait(predicate: Any, seconds: float = 20.0) -> None:
    deadline = time.monotonic() + seconds
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_a_catalog_reads_a_schema_at_a_time(tmp_path: Path) -> None:
    (tmp_path / "orders.csv").write_text("order_id\n1\n", encoding="utf-8")
    with make_client(tmp_path) as client:
        kind = next(
            t for t in client.get("/connections/types", headers=AUTH).json()["types"] if t["id"] == "csv"
        )
        code = f'from pathlib import Path\npath = Path(r"{tmp_path / "orders.csv"}")\n'
        body = {"name": "Shop", "kind": "other", "template": "csv", "dialect": "other", "code": code,
                "variable": "path", "catalog": kind["catalog"]}  # fmt: skip
        assert client.post("/connections", json=body, headers=AUTH).status_code == 200, body
        ctx: Any = client.app.state.ctx  # type: ignore[attr-defined]
        source = _Source()
        loading = ctx.catalog_loading
        loading._piece = source
        loading._by_schema = lambda blade: True  # the made-up source reads a schema at a time
        # The tree: the schemas listed with their counts, none read yet.
        tree = client.get("/connections/Shop/tree", headers=AUTH).json()
        assert {(g["schema"], g["loaded"], g["count"]) for g in tree["groups"]} == {
            ("sales", False, 2), ("hr", False, 1), ("locked", False, 4),
        }  # fmt: skip
        assert source.asked == [("schemas", "")]
        # Opened in the tree: that schema alone is read.
        sales = client.get("/connections/Shop/tree/schema", params={"schema": "sales"}, headers=AUTH).json()
        assert sorted(t["table"] for t in sales["tables"]) == ["customers", "orders"] and sales["loaded"]
        assert source.asked[-1] == ("schema", "sales") and len(source.asked) == 2
        tree = client.get("/connections/Shop/tree", headers=AUTH).json()
        groups = {g["schema"]: g for g in tree["groups"]}
        assert groups["sales"]["loaded"] and groups["sales"]["fresh"] == "read from the source just now"
        assert groups["hr"]["loaded"] is False
        # The agent names a schema: read and waited for; catalog_schemas says what is loaded.
        asked = client.post("/connections/Shop/catalog", json={"schema": "hr"}, headers=AGENT)
        assert asked.status_code == 200 and asked.json()["by_schema"] and "hr" in asked.json()["read"]
        schemas = client.get("/catalogs/Shop/schemas", headers=AGENT).json()
        assert {(s["schema"], s.get("loaded")) for s in schemas["schemas"]} == {
            ("sales", True), ("hr", True), ("locked", False),
        }  # fmt: skip
        found = client.get("/catalogs/Shop/search", params={"q": "staff"}, headers=AUTH).json()
        assert [t["table"] for t in found["tables"]] == ["staff"]
        # The shared catalog's file: each schema's tables, none marked gone by another schema's listing.
        _wait(lambda: len(_shared(tmp_path, "shop")) == 3)
        assert all(t["state"] == "present" for t in _shared(tmp_path, "shop").values())
        # A schema that fails: its kind and Retry kept; the open project's wish does not try it again.
        failed = client.get("/connections/Shop/tree/schema", params={"schema": "locked"}, headers=AUTH)
        assert failed.status_code == 400 and "password authentication" in failed.json()["error"]
        state = loading.state("Shop")
        assert state["failure"] == rules.SIGN_IN and state["retry"]
        tries = len(source.asked)

        client.portal.call(loading._after_open, [("Shop", "locked")], 0)  # type: ignore[union-attr]
        assert len(source.asked) == tries  # remembered for the session: not tried again by itself


def _shared(tmp_path: Path, name: str) -> dict[str, Any]:
    found = list((tmp_path / "state").rglob(f"catalog/{name}.json"))
    if not found:
        return {}
    tables: dict[str, Any] = json.loads(found[0].read_text(encoding="utf-8"))["tables"]
    return tables


def test_the_test_beds_postgres_reads_one_schema_through_a_warm_worker() -> None:
    """The real worker (server/blade_runner.py Warm) on the test bed's PostgreSQL, skipped without it: signed
    in once, its schemas and one schema as the whole listing has them."""
    pytest.importorskip("psycopg")
    from tools.testbed import testbed

    from swissarmybench.server.blade_runner import Warm

    state = (testbed.read_state() or {}).get("postgres") or {}
    if "port" not in state:
        pytest.skip("The test bed is not up (python tools/testbed/testbed.py up).")
    code = (
        "import psycopg\nconn = psycopg.connect("
        f'host="{state["host"]}", port={state["port"]}, dbname="{state["database"]}", '
        f'user="{state["user"]}", password=secret("password"))'
    )
    job: dict[str, Any] = {
        "label": "Shop", "kind": "sql", "mode": "catalog", "code": code, "variable": "conn",
        "secrets": {"password": state["password"]}, "vaults": [], "env": {}, "python": None,
        "catalog": {"language": "sql", "command": "", "adapter": "postgres"},
    }  # fmt: skip

    async def scenario() -> None:
        worker = await Warm.started(job, 60)
        try:
            schemas = (await worker.ask({"op": "schemas"}, 60))["schemas"]
            whole = await worker.ask({"op": "whole"}, 60)
            for _, schema, _count in schemas:
                one = await worker.ask({"op": "schema", "schema": schema}, 60)
                at = one["columns"].index("table_schema")
                assert {r[at] for r in one["rows"]} == {schema}
                expected = [r for r in whole["rows"] if r[whole["columns"].index("table_schema")] == schema]
                assert len(one["rows"]) == len(expected)
            assert worker.alive and worker.served == len(schemas) + 2
        finally:
            await worker.close()
        assert not worker.alive

    asyncio.run(scenario())
