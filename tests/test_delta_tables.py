# ruff: noqa: E501, S608 (a test's sentences and its DuckDB reads of made-up tables are written whole)
"""Delta tables modeled on a lake connection and lakes browsed (domain/delta_tables.py, domain/lake_tools.py,
domain/lake_browse.py, services/lake_tables.py; the owner, 2027-01-01): the design's rules and words, real Delta
tables made and changed in a folder here (read back by DuckDB's delta_scan, and by the deltalake package when
SAB_DELTALAKE_PATH names one), the same on the Azure Data Lake Storage and S3 stand-ins, the dry run writing
nothing, the agent's apply waiting for the user's Allow, Browse lakes' list, find, add and Cancel, and no secret in
any answer. Every value is made up."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest
from starlette.testclient import TestClient

from swissarmybench.domain import delta_tables as dt
from swissarmybench.domain import lake_browse, lake_tools, lakes
from tests import lake_standins as made_up
from tests import s3_standin as s3
from tests.conftest import AGENT, AUTH, make_client
from tests.fake_keyring import memory_keyring

DELTALAKE = os.environ.get("SAB_DELTALAKE_PATH", "")

ORDERS = {
    "columns": [
        {"name": "order_id", "type": "BIGINT", "nullable": False},
        {"name": "amount", "type": "DECIMAL(12,2)", "comment": "made-up money"},
        {"name": "region", "type": "VARCHAR"},
    ],
    "partitions": ["region"],
    "constraints": [{"name": "positive", "check": "amount >= 0"}],
}


@pytest.fixture(autouse=True)
def keyring() -> Iterator[None]:
    with memory_keyring():
        yield


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def delta_scan(folder: Path) -> list[tuple[Any, ...]]:
    duck = duckdb.connect()
    duck.execute("LOAD delta")
    return duck.execute(f"SELECT * FROM delta_scan('{folder}') ORDER BY 1").fetchall()


def local_code(root: Path) -> str:
    return lakes.DELTA_LOCAL.replace('r"C:\\lake"', f'r"{root}"')


def save(client: TestClient, name: str, code: str, template: str = "delta", secrets: Any = None) -> None:
    body: dict[str, Any] = {"name": name, "kind": "sql", "template": template, "dialect": template}
    body |= {"code": code, "variable": "conn", "catalog": {"language": "python", "command": lakes.CATALOG}}
    if secrets:
        body["secrets"] = secrets
    ok(client.post("/connections", json=body, headers=AUTH))


def pending(client: TestClient) -> Any:
    return lambda: client.get("/agent/approvals", headers=AUTH).json()["pending"]


def answer(client: TestClient) -> Any:
    return lambda request, yes: client.post(
        f"/agent/approvals/{request}", headers=AUTH, json={"approve": yes}
    )


# ===== the rules =====


def test_types_read_in_duckdbs_words_or_deltas_and_the_widenings_delta_allows() -> None:
    assert dt.delta_type("BIGINT") == "long" and dt.delta_type("varchar") == "string"
    assert (
        dt.delta_type("DECIMAL(18, 2)") == "decimal(18,2)"
        and dt.delta_type("timestamp_ntz") == "timestamp_ntz"
    )
    assert (
        dt.delta_type("TIMESTAMP WITH TIME ZONE") == "timestamp"
        and dt.duckdb_type("timestamp") == "TIMESTAMP WITH TIME ZONE"
    )
    with pytest.raises(dt.DesignError, match="not a type a Delta table holds"):
        dt.delta_type("HUGEINT")
    with pytest.raises(dt.DesignError, match="precision of 1 to 38"):
        dt.delta_type("DECIMAL(40,2)")
    assert (
        dt.widens("integer", "long") and dt.widens("float", "double") and dt.widens("date", "timestamp_ntz")
    )
    assert dt.widens("decimal(10,2)", "decimal(12,3)") and not dt.widens("decimal(10,2)", "decimal(11,4)")
    assert dt.widens("integer", "decimal(12,2)") and not dt.widens("integer", "decimal(11,2)")
    assert dt.widens("long", "decimal(20,0)") and not dt.widens("long", "double")
    assert not dt.widens("long", "integer") and not dt.widens("string", "long")


def test_a_design_is_checked_in_one_sentence() -> None:
    with pytest.raises(dt.DesignError, match="at least one column"):
        dt.design_from({"columns": []})
    with pytest.raises(dt.DesignError, match="Two columns are named ID"):
        dt.design_from({"columns": [{"name": "id", "type": "BIGINT"}, {"name": "ID", "type": "BIGINT"}]})
    with pytest.raises(dt.DesignError, match="Every column cannot be a partition column"):
        dt.design_from({"columns": [{"name": "region", "type": "VARCHAR"}], "partitions": ["region"]})
    with pytest.raises(dt.DesignError, match="names total, which is not a column"):
        dt.design_from({"columns": [{"name": "amount", "type": "DOUBLE"}],
                        "constraints": [{"name": "c", "check": "total > 0"}]})  # fmt: skip
    with pytest.raises(dt.DesignError, match="not a query"):
        dt.design_from({"columns": [{"name": "amount", "type": "DOUBLE"}],
                        "constraints": [{"name": "c", "check": "amount IN (SELECT 1)"}]})  # fmt: skip
    design = dt.design_from(ORDERS)
    assert dt.design_from(design.to_json()) == design  # the form's round trip


def test_a_new_tables_plan_says_each_thing_and_its_protocol() -> None:
    made = dt.plan(
        "sales/orders", None, dt.design_from(ORDERS), now_ms=1_798_000_000_000, table_id="made-up-id"
    )
    said = made.to_json()
    assert (
        said["ready"]
        and said["version"] == 0
        and said["summary"].startswith("A new Delta table at sales/orders")
    )
    assert "Column order_id: BIGINT, may not be empty" in said["changes"]
    assert "Partitioned by region: one folder per value" in said["changes"]
    assert any("writer version 3" in n for n in said["notes"])
    protocol = made.actions[1]["protocol"]
    assert protocol == {"minReaderVersion": 1, "minWriterVersion": 3}
    meta = made.actions[2]["metaData"]
    assert (
        meta["configuration"] == {"delta.constraints.positive": "amount >= 0"} and meta["id"] == "made-up-id"
    )
    over = dt.plan("sales/orders", None, dt.design_from(ORDERS), now_ms=1, table_id="x", has_files=True)
    assert not over.ready and "already holds files that are not a Delta table" in over.refused[0]


def _table(protocol: dict[str, Any] | None = None, configuration: dict[str, str] | None = None) -> dt.Table:
    made = dt.plan("t", None, dt.design_from(ORDERS), now_ms=1, table_id="made-up-id")
    meta = dict(made.actions[2]["metaData"]) | {"configuration": configuration or {}}
    return dt.Table(3, protocol or {"minReaderVersion": 1, "minWriterVersion": 2}, meta)


def _changed(**columns: Any) -> dict[str, Any]:
    design = json.loads(json.dumps(ORDERS))
    design["constraints"] = []
    for c in design["columns"]:
        c.update(columns.get(c["name"], {}))
    return dict(design)


def test_a_change_refuses_what_a_metadata_commit_cannot_do() -> None:
    table = _table()
    narrow = dt.plan(
        "t", table, dt.design_from(_changed(amount={"type": "DECIMAL(10,2)"})), now_ms=1, table_id="x"
    )
    assert any("cannot go from DECIMAL(12,2) to DECIMAL(10,2): it is narrower" in r for r in narrow.refused)
    assert narrow.actions == [] and "Nothing will be written" in narrow.to_json()["summary"]
    other = dt.plan("t", table, dt.design_from(_changed(amount={"type": "VARCHAR"})), now_ms=1, table_id="x")
    assert any("not a widening Delta allows" in r for r in other.refused)
    wide = dt.plan(
        "t", table, dt.design_from(_changed(amount={"type": "DECIMAL(14,2)"})), now_ms=1, table_id="x"
    )
    assert any("needs Delta's type widening" in r for r in wide.refused)
    renamed = _changed(order_id={"name": "id", "was": "order_id"})
    assert any(
        "needs column mapping" in r
        for r in dt.plan("t", table, dt.design_from(renamed), now_ms=1, table_id="x").refused
    )
    dropped = dict(_changed(), columns=_changed()["columns"][1:])
    assert any(
        "Dropping order_id needs column mapping" in r
        for r in dt.plan("t", table, dt.design_from(dropped), now_ms=1, table_id="x").refused
    )
    added = dict(
        _changed(), columns=[*_changed()["columns"], {"name": "note", "type": "VARCHAR", "nullable": False}]
    )
    assert any(
        "cannot be added as NOT NULL" in r
        for r in dt.plan("t", table, dt.design_from(added), now_ms=1, table_id="x").refused
    )
    moved = dict(_changed(), partitions=[])
    assert any(
        "partition columns stay region" in r
        for r in dt.plan("t", table, dt.design_from(moved), now_ms=1, table_id="x").refused
    )
    odd = _table({"minReaderVersion": 3, "minWriterVersion": 7, "readerFeatures": ["madeUpFeature"],
                  "writerFeatures": ["madeUpFeature"]})  # fmt: skip
    assert (
        "madeUpFeature, which this app does not write"
        in dt.plan("t", odd, dt.design_from(ORDERS), now_ms=1, table_id="x").refused[0]
    )
    same = dt.plan("t", table, dt.design_from(_changed()), now_ms=1, table_id="x")
    assert same.refused == [] and same.actions == [] and "Nothing to change" in same.to_json()["summary"]


def test_a_change_raises_the_protocol_only_as_far_as_it_needs() -> None:
    table = _table()
    checked = dict(_changed(), constraints=[{"name": "positive", "check": "amount >= 0"}])
    made = dt.plan("t", table, dt.design_from(checked), now_ms=1, table_id="x")
    assert made.actions[1] == {"protocol": {"minReaderVersion": 1, "minWriterVersion": 3}}
    assert made.checks and made.checks[0]["where"].startswith("NOT coalesce(")
    mapped = dict(_changed(order_id={"name": "id", "was": "order_id"}), column_mapping=True)
    made = dt.plan("t", table, dt.design_from(mapped), now_ms=1, table_id="x")
    assert made.actions[1] == {"protocol": {"minReaderVersion": 2, "minWriterVersion": 5}}
    fields = json.loads(made.actions[2]["metaData"]["schemaString"])["fields"]
    assert (
        fields[0]["name"] == "id" and fields[0]["metadata"]["delta.columnMapping.physicalName"] == "order_id"
    )
    widened = dict(_changed(amount={"type": "DECIMAL(14,2)"}), type_widening=True)
    made = dt.plan("t", table, dt.design_from(widened), now_ms=1, table_id="x")
    protocol = made.actions[1]["protocol"]
    assert (protocol["minReaderVersion"], protocol["minWriterVersion"]) == (3, 7)
    assert set(protocol["writerFeatures"]) == {"appendOnly", "invariants", "typeWidening"}
    assert protocol["readerFeatures"] == ["typeWidening"]
    assert any("cannot use it afterwards" in n for n in made.notes)


# ===== real tables in a folder here =====


def _run(conn_code: str, request: dict[str, Any], secrets: dict[str, str] | None = None) -> Any:
    from swissarmybench.adapters.blade_run import run_code

    conn, names = run_code(conn_code, "conn", secrets or {}, "Lake")
    exec(lake_tools.TOOLS, names)  # noqa: S102 (the app's own text, as the child process runs it)
    return names["lake_tool"](conn, request)


def test_a_table_is_made_changed_and_read_back_in_a_folder_here(tmp_path: Path) -> None:
    code = local_code(tmp_path)
    assert _run(code, {"op": "state", "path": "sales/orders"}) == {"exists": False, "has_files": False}
    made = dt.plan(
        "sales/orders", None, dt.design_from(ORDERS), now_ms=int(time.time() * 1000), table_id="made-up"
    )
    done = _run(
        code, {"op": "commit", "path": "sales/orders", "version": 0, "lines": dt.lines_of(made.actions)}
    )
    assert done["how"] == "a new name, refused if taken"
    assert delta_scan(tmp_path / "sales" / "orders") == []  # an empty table DuckDB reads
    with pytest.raises(Exception, match="is at version 0 now, not -1"):
        _run(code, {"op": "commit", "path": "sales/orders", "version": 0, "lines": dt.lines_of(made.actions)})
    state = _run(code, {"op": "state", "path": "sales/orders"})
    assert state["exists"] and state["version"] == 0
    table = dt.table_from(state)
    assert table is not None and dt.design_of(table).to_json()["columns"][1]["comment"] == "made-up money"
    more = json.loads(json.dumps(ORDERS))
    more["columns"].append({"name": "note", "type": "VARCHAR"})
    plan = dt.plan("sales/orders", table, dt.design_from(more), now_ms=int(time.time() * 1000), table_id="x")
    assert plan.changes == ["Add column note: VARCHAR, may be empty (empty in every row there now)"]
    _run(code, {"op": "commit", "path": "sales/orders", "version": 1, "lines": dt.lines_of(plan.actions)})
    duck = duckdb.connect()
    duck.execute("LOAD delta")
    names = [
        r[0]
        for r in duck.execute(
            f"DESCRIBE SELECT * FROM delta_scan('{tmp_path / 'sales' / 'orders'}')"
        ).fetchall()
    ]
    assert names == ["order_id", "amount", "region", "note"]


def test_the_deltalake_package_reads_and_enforces_what_was_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if DELTALAKE and Path(DELTALAKE).is_dir():
        monkeypatch.syspath_prepend(DELTALAKE)
    deltalake = pytest.importorskip("deltalake")
    import pyarrow as pa

    code = local_code(tmp_path)
    made = dt.plan("orders", None, dt.design_from(ORDERS), now_ms=int(time.time() * 1000), table_id="made-up")
    _run(code, {"op": "commit", "path": "orders", "version": 0, "lines": dt.lines_of(made.actions)})
    table = deltalake.DeltaTable(str(tmp_path / "orders"))
    assert table.metadata().partition_columns == ["region"]
    assert table.metadata().configuration == {"delta.constraints.positive": "amount >= 0"}
    rows = pa.table(
        {
            "order_id": pa.array([1], pa.int64()),
            "amount": pa.array([5], pa.decimal128(12, 2)),
            "region": ["North"],
        }
    )
    deltalake.write_deltalake(str(tmp_path / "orders"), rows, mode="append")
    bad = rows.set_column(1, "amount", pa.array([-5], pa.decimal128(12, 2)))
    with pytest.raises(Exception, match="failed validation"):  # the constraint holds for every writer
        deltalake.write_deltalake(str(tmp_path / "orders"), bad, mode="append")


def _client_with_orders(tmp_path: Path) -> Iterator[TestClient]:
    made_up.write_delta(tmp_path / "lake" / "sales" / "orders", [made_up.ORDERS_V0, made_up.ORDERS_V1])
    with make_client(tmp_path / "app") as client:
        save(client, "Lake", local_code(tmp_path / "lake"))
        yield client


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _client_with_orders(tmp_path)


def test_the_dry_run_counts_rows_and_writes_nothing(client: TestClient, tmp_path: Path) -> None:
    orders = tmp_path / "lake" / "sales" / "orders"
    logged = sorted(p.name for p in (orders / "_delta_log").iterdir())
    state = ok(client.post("/connections/Lake/delta/state", json={"path": "sales/orders"}, headers=AGENT))
    assert state["exists"] and state["version"] == 1 and state["design"]["partitions"] == ["region"]
    design = state["design"] | {"constraints": [{"name": "big", "check": "amount >= 100"}]}
    design["columns"][0]["nullable"] = False
    plan = ok(
        client.post(
            "/connections/Lake/delta/plan", json={"path": "sales/orders", "design": design}, headers=AGENT
        )
    )
    assert plan["ready"] is False and plan["rows"] == 5
    assert any(r.startswith("3 rows of 5 are rows breaking big (amount >= 100)") for r in plan["refused"])
    assert sorted(p.name for p in (orders / "_delta_log").iterdir()) == logged  # nothing written
    refused = client.post(
        "/connections/Lake/delta/apply", json={"path": "sales/orders", "design": design}, headers=AUTH
    )
    assert refused.status_code == 403 and "3 rows of 5" in refused.json()["error"]


def test_the_agents_apply_waits_for_the_users_allow(client: TestClient, tmp_path: Path) -> None:
    from tests.approval_helpers import answering

    orders = tmp_path / "lake" / "sales" / "orders"
    design = ok(client.post("/connections/Lake/delta/state", json={"path": "sales/orders"}, headers=AGENT))[
        "design"
    ]
    design["columns"].append({"name": "channel", "type": "VARCHAR", "comment": "made-up channel"})
    design["columns"][0]["nullable"] = False
    design["constraints"] = [{"name": "positive", "check": "amount > 0"}]
    body = {"path": "sales/orders", "design": design}
    plan = ok(client.post("/connections/Lake/delta/plan", json=body, headers=AGENT))
    assert plan["ready"] and plan["checks"] == [
        {"name": "order_id not null", "words": "rows where order_id is empty"},
        {"name": "positive", "words": "rows breaking positive (amount > 0)"},
    ]
    with answering(pending(client), answer(client), approve=False) as asked:
        declined = client.post("/connections/Lake/delta/apply", json=body, headers=AGENT)
    assert declined.status_code == 403 and "nothing was written to sales/orders" in declined.json()["error"]
    assert "Add column channel" in asked[0]["detail"]
    assert not (orders / "_delta_log" / f"{2:020d}.json").exists()
    with answering(pending(client), answer(client), approve=True):
        done = ok(client.post("/connections/Lake/delta/apply", json=body, headers=AGENT))
    assert done["applied"] and done["version"] == 2
    rows = delta_scan(orders)
    assert len(rows) == 5 and rows[0][-1] is None  # the new column, empty in every row there
    again = ok(client.post("/connections/Lake/delta/state", json={"path": "sales/orders"}, headers=AGENT))
    assert again["protocol"]["writer"] == 3 and again["design"]["constraints"] == [
        {"name": "positive", "check": "amount > 0"}
    ]


def test_a_path_that_climbs_out_and_a_connection_that_is_no_lake_are_refused(client: TestClient) -> None:
    climbed = client.post("/connections/Lake/delta/state", json={"path": "../elsewhere"}, headers=AUTH)
    assert climbed.status_code == 400 and "no .. in it" in climbed.json()["error"]
    missing = client.post("/connections/Nope/delta/state", json={"path": "x"}, headers=AUTH)
    assert missing.status_code == 404


# ===== Browse lakes =====


def test_browse_lists_finds_and_adds_delta_tables_to_the_connection(
    client: TestClient, tmp_path: Path
) -> None:
    deep = tmp_path / "lake" / "archive" / "2025" / "q4" / "old" / "made" / "up" / "returns"
    made_up.write_delta(deep, [made_up.ORDERS_V0])
    listed = ok(
        client.post("/connections/Lake/lake/browse", json={"action": "list", "path": "sales"}, headers=AGENT)
    )
    assert listed["folders"] == [{"path": "sales/orders", "name": "orders", "delta": True}]
    found = ok(
        client.post("/connections/Lake/lake/browse", json={"action": "find", "depth": 8}, headers=AGENT)
    )
    paths = {t["path"]: t for t in found["tables"]}
    assert set(paths) == {"sales/orders", "archive/2025/q4/old/made/up/returns"}
    orders = paths["sales/orders"]
    assert orders["version"] == 1 and orders["columns"] == 3 and orders["partitions"] == ["region"]
    assert "version 1 · 3 columns · last commit" in orders["words"] and orders["listed"] is False
    assert found["words"].startswith("2 Delta tables under the connection's place")
    # The connection's own listing looks 4 deep: the archive's table is too deep for it, until it is added.
    tree = ok(client.get("/connections/Lake/tree", headers=AGENT))
    assert not any("returns" in t["sql"] for g in tree["groups"] for t in g["tables"])
    added = ok(
        client.post(
            "/connections/Lake/lake/add",
            json={"paths": ["archive/2025/q4/old/made/up/returns"]},
            headers=AGENT,
        )
    )
    assert added["added"] == ["archive/2025/q4/old/made/up/returns"]
    code = ok(client.get("/blades/Lake/code", headers=AUTH))["code"]
    assert lake_browse.START in code and lake_browse.added_in(code) == ["archive/2025/q4/old/made/up/returns"]
    ok(client.post("/blades/Lake/refresh", json={}, headers=AUTH))
    tree = ok(client.get("/connections/Lake/tree", headers=AGENT))
    assert any("returns" in t["sql"] for g in tree["groups"] for t in g["tables"])
    again = ok(
        client.post(
            "/connections/Lake/lake/add",
            json={"paths": ["archive/2025/q4/old/made/up/returns"]},
            headers=AGENT,
        )
    )
    assert again["added"] == [] and "lists them already" in again["words"]
    found = ok(
        client.post("/connections/Lake/lake/browse", json={"action": "find", "depth": 8}, headers=AGENT)
    )
    assert {t["path"]: t["listed"] for t in found["tables"]}["archive/2025/q4/old/made/up/returns"] is True


def test_the_added_section_is_rewritten_alone() -> None:
    code = "conn = 1\n"
    once, new = lake_browse.with_added(code, ["b/t", "a/t"])
    assert new == ["a/t", "b/t"] and once.startswith("conn = 1\n")
    twice, new = lake_browse.with_added(once, ["c/t", "a/t"])
    assert new == ["c/t"] and lake_browse.added_in(twice) == ["a/t", "b/t", "c/t"]
    assert twice.count(lake_browse.START) == 1
    with pytest.raises(lake_browse.BrowseError):
        lake_browse.with_added(code, ["../x"])


def test_a_running_look_is_cancelled() -> None:
    from swissarmybench.services.lake_tables import LakeTables

    class Blades:
        def get(self, name: str) -> Any:
            from types import SimpleNamespace

            return SimpleNamespace(name=name, dialect="delta")

        def code(self, name: str) -> dict[str, Any]:
            return {"code": "", "stamp": ""}

        async def update(self, name: str, body: Any, who: str = "user") -> dict[str, Any]:
            return {}

        async def lake(self, blade: Any, tools: str, request: Any) -> dict[str, Any]:
            await asyncio.sleep(30)
            return {}

    class Audit:
        def write(self, *a: Any, **k: Any) -> None:
            return None

    async def go() -> dict[str, Any]:
        from types import SimpleNamespace

        lakes_ = LakeTables(SimpleNamespace(audit=Audit()), Blades(), None)  # type: ignore[arg-type]
        look = asyncio.ensure_future(lakes_.browse("Lake", {"action": "find"}))
        await asyncio.sleep(0.05)
        assert lakes_.cancel("lake")["cancelled"] is True
        return await look

    said = asyncio.run(go())
    assert said["cancelled"] is True and "nothing was added" in said["words"]


# ===== Azure Data Lake Storage and S3, on their stand-ins =====


def test_a_table_is_made_on_azure_data_lake_storage_by_a_rename_that_refuses_a_taken_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made_up.make_lake(tmp_path / "storage")
    standin = made_up.StandIn(tmp_path / "storage").start()
    try:
        for name, value in standin.environment().items():
            monkeypatch.setenv(name, value)
        code = next(c for label, _, c in lakes.DATALAKE_SIGN_INS if label.startswith("App registration"))
        code = code.replace("my-tenant-id", made_up.TENANT).replace("my-client-id", made_up.CLIENT)
        code = code.replace("my-storage-account", made_up.ACCOUNT).replace("my-container", made_up.CONTAINER)
        code = code.replace('folder_in_container = ""', 'folder_in_container = "lake"')
        secrets = {"client secret": made_up.SECRET}
        assert _run(code, {"op": "state", "path": "targets"}, secrets)["exists"] is False
        made = dt.plan(
            "targets", None, dt.design_from(ORDERS), now_ms=int(time.time() * 1000), table_id="made-up"
        )
        request = {"op": "commit", "path": "targets", "version": 0, "lines": dt.lines_of(made.actions)}
        done = _run(code, request, secrets)
        assert done["how"] == "a rename that refuses a name that is there"
        log = tmp_path / "storage" / made_up.ACCOUNT / made_up.CONTAINER / "lake" / "targets" / "_delta_log"
        assert [p.name for p in log.iterdir()] == [f"{0:020d}.json"]
        assert "rename" in [r["action"] for r in standin.seen("storage write")]
        found = _run(code, {"op": "find", "path": "", "depth": 4}, secrets)
        assert {t["path"] for t in found["tables"]} == {"orders", "targets"}
        assert found["tables"][0]["size"] and found["tables"][0]["version"] == 1
        said = json.dumps(found) + json.dumps(done)
        assert not any(s in said for s in made_up.NOT_TO_BE_SEEN)
    finally:
        standin.stop()


def _s3_code(way: str, endpoint: str) -> str:
    code = next(c for label, _, c in lakes.DELTA_SIGN_INS if label.startswith(way))
    return code.replace('endpoint = ""', f'endpoint = "{endpoint}"').replace(
        "s3://my-bucket/lake", f"s3://{s3.BUCKET}/lake"
    )


def test_s3_temporary_keys_browse_read_and_make_a_table(tmp_path: Path) -> None:
    made_up.write_delta(
        tmp_path / s3.BUCKET / "lake" / "sales" / "orders", [made_up.ORDERS_V0, made_up.ORDERS_V1]
    )
    standin = s3.S3StandIn(tmp_path, token=s3.SESSION_TOKEN).start()
    try:
        code = _s3_code("Amazon S3: temporary keys", standin.endpoint)
        secrets = {
            "aws access key id": s3.KEY_ID,
            "aws secret access key": s3.SECRET_KEY,
            "aws session token": s3.SESSION_TOKEN,
        }
        found = _run(code, {"op": "find", "path": "", "depth": 4}, secrets)
        assert [t["path"] for t in found["tables"]] == ["sales/orders"] and found["tables"][0]["columns"] == 3
        made = dt.plan(
            "sales/targets", None, dt.design_from(ORDERS), now_ms=int(time.time() * 1000), table_id="made-up"
        )
        request = {"op": "commit", "path": "sales/targets", "version": 0, "lines": dt.lines_of(made.actions)}
        done = _run(code, request, secrets)
        assert "S3 cannot refuse a second writer" in done["how"]
        written = tmp_path / s3.BUCKET / "lake" / "sales" / "targets" / "_delta_log" / f"{0:020d}.json"
        assert [json.loads(line) for line in written.read_text().splitlines()] == made.actions
        with pytest.raises(Exception, match="is at version 0 now"):
            _run(code, request, secrets)
        said = json.dumps(found) + json.dumps(done)
        assert not any(s in said for s in s3.NOT_TO_BE_SEEN)
        wrong = dict(secrets, **{"aws session token": "made-up-wrong-token"})
        with pytest.raises(Exception):  # noqa: B017 (the store's own refusal, whatever DuckDB calls it)
            _run(code, {"op": "find", "path": ""}, wrong)
    finally:
        standin.stop()


class _Duck:
    """What a store would run in DuckDB, kept (no extension loads, nothing is reached)."""

    def __init__(self) -> None:
        self.said: list[str] = []

    def execute(self, sql: str, *args: Any) -> _Duck:
        self.said.append(sql)
        return self


def test_each_s3_sign_in_makes_its_own_duckdb_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    from swissarmybench.adapters.blade_run import run_code

    def secret_of(way: str, env: dict[str, str], secrets: dict[str, str] | None = None) -> str:
        for name in (
            "AWS_ACCESS_KEY_ID",
            "AWS_ROLE_ARN",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
            "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
        ):
            monkeypatch.delenv(name, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        conn, _ = run_code(_s3_code(way, ""), "conn", secrets or {}, "Lake")
        duck = _Duck()
        conn.store.prepare(duck)
        return next(s for s in duck.said if "CREATE OR REPLACE SECRET" in s)

    role = secret_of("Amazon S3: the role this runs with", {})
    assert "PROVIDER credential_chain, CHAIN 'instance'" in role and "REGION 'us-east-1'" in role
    lambda_ = secret_of("Amazon S3: the role this runs with", {"AWS_ACCESS_KEY_ID": "MADEUP"})
    assert "CHAIN 'env;instance'" in lambda_
    eks = secret_of("Amazon S3: the role this runs with", {"AWS_ROLE_ARN": "arn:aws:iam::000000000000:role/made-up",
                                                             "AWS_WEB_IDENTITY_TOKEN_FILE": "/made/up/token"})  # fmt: skip
    assert "CHAIN 'web_identity;instance'" in eks
    container = secret_of(
        "Amazon S3: the role this runs with", {"AWS_CONTAINER_CREDENTIALS_RELATIVE_URI": "/v2/made-up"}
    )
    assert "CHAIN 'container;instance'" in container
    assumed = secret_of("Amazon S3: a role assumed", {})
    assert "CHAIN 'sts', ASSUME_ROLE_ARN 'arn:aws:iam::123456789012:role/my-lake-role'" in assumed
    keys = secret_of(
        "Amazon S3: an access key", {}, {"aws access key id": "MADEUPKEY", "aws secret access key": "made-up"}
    )
    assert "KEY_ID 'MADEUPKEY'" in keys and "SESSION_TOKEN" not in keys
    conn, _ = run_code(_s3_code("Amazon S3: an access key", "http://127.0.0.1:9"), "conn",
                       {"aws access key id": "K", "aws secret access key": "S"}, "Lake")  # fmt: skip
    duck = _Duck()
    conn.store.prepare(duck)
    assert "ENDPOINT '127.0.0.1:9', URL_STYLE 'path', USE_SSL false" in duck.said[-1]
    profile = next(c for label, _, c in lakes.DELTA_SIGN_INS if label.startswith("Amazon S3: a profile"))
    from swissarmybench.domain import portability

    assert [n.key for n in portability.check(profile, "delta")] == ["aws_profile"]
    for label, _, c in lakes.DELTA_SIGN_INS:
        if label.startswith("Amazon S3") and "profile" not in label:
            assert portability.check(c, "delta") == [], label
            assert 'secret_access_key = "' not in c  # never a key typed into the code


def test_a_new_table_starts_from_an_open_tables_columns(client: TestClient) -> None:
    import pyarrow as pa

    from tests.conftest import push

    made = pa.table({"customer_id": pa.array([1], pa.int64()), "name": ["Avery Made-up"]})
    assert push(client, "customers", made).status_code == 200
    state = ok(
        client.post(
            "/connections/Lake/delta/state",
            json={"path": "sales/customers", "from_table": "customers"},
            headers=AGENT,
        )
    )
    assert state["exists"] is False and [c["name"] for c in state["design"]["columns"]] == [
        "customer_id",
        "name",
    ]
    plan = ok(
        client.post(
            "/connections/Lake/delta/plan",
            json={"path": "sales/customers", "design": state["design"]},
            headers=AGENT,
        )
    )
    assert plan["ready"] and plan["changes"][0] == "Column customer_id: BIGINT, may be empty"


def test_the_agents_commands_reach_the_same_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    from swissarmybench.cli import api, commands

    sent: list[tuple[str, str, Any]] = []

    def call(method: str, path: str, body: Any = None) -> Any:
        sent.append((method, path, body))
        return {}

    monkeypatch.setattr(api, "call", call)
    commands.execute("connections_delta", {"name": "My Lake", "path": "sales/orders", "action": "state"})
    commands.execute("connections_delta", {"name": "My Lake", "path": "sales/orders", "design": ORDERS})
    commands.execute(
        "connections_delta", {"name": "My Lake", "path": "sales/orders", "action": "apply", "design": ORDERS}
    )
    commands.execute("connections_lake", {"name": "My Lake", "action": "find", "path": "sales", "depth": 3})
    commands.execute("connections_lake", {"name": "My Lake", "action": "add", "paths": ["sales/orders"]})
    commands.execute("connections_lake", {"name": "My Lake", "action": "cancel"})
    assert [p for _, p, _ in sent] == [
        "/connections/My%20Lake/delta/state",
        "/connections/My%20Lake/delta/plan",
        "/connections/My%20Lake/delta/apply",
        "/connections/My%20Lake/lake/browse",
        "/connections/My%20Lake/lake/add",
        "/connections/My%20Lake/lake/cancel",
    ]
    assert sent[3][2] == {"action": "find", "path": "sales", "depth": 3}


def test_a_table_whose_older_commits_went_is_read_from_its_checkpoint(tmp_path: Path) -> None:
    made_up.write_delta(tmp_path / "orders", [made_up.ORDERS_V0, made_up.ORDERS_V1], checkpoint=True)
    state = _run(local_code(tmp_path), {"op": "state", "path": "orders"})
    assert state["exists"] and state["version"] == 1
    assert state["protocol"] == {"minReaderVersion": 1, "minWriterVersion": 2}
    assert state["metadata"]["partitionColumns"] == ["region"] and state["metadata"]["configuration"] == {}
