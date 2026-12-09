"""The Databricks connection (domain/databricks.py; the owner, 2026-12-09): its four sign-ins against the
stand-ins on this computer (tests/databricks_standin.py: the workspace's OAuth, Microsoft Entra and a managed
identity on 127.0.0.1, databricks-sql-connector's seam over DuckDB), the token signed in again before it runs
out, the personal access token marked a Local connection, the keys Unity Catalog declares made the ERD's
relationships, when a table last changed, and sab.write and the Write starter on it. Made-up values only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pyarrow as pa
import pytest

from swissarmybench.adapters import adapter
from swissarmybench.adapters.blade_run import run_code
from swissarmybench.client.write_sql import ENGINES, SqlWrite, detect
from swissarmybench.client.writes import write_with
from swissarmybench.domain import blade_tables, connection_kinds, databricks, portability, sql_server
from swissarmybench.domain import write_capability as capability
from swissarmybench.server.blade_templates import BY_ID, INFORMATION_SCHEMA, OLD_CATALOGS, TEMPLATES
from tests import databricks_standin as made_up


@pytest.fixture
def workspace(monkeypatch: pytest.MonkeyPatch) -> made_up.Workspace:
    return made_up.Workspace().made_up().install(monkeypatch)


@pytest.fixture
def signins(workspace: made_up.Workspace, monkeypatch: pytest.MonkeyPatch) -> Iterator[made_up.SignIns]:
    running = made_up.SignIns(workspace).start()
    for name, value in running.environment().items():
        monkeypatch.setenv(name, value)
    yield running
    running.stop()


def filled(code: str) -> str:
    """A way's code, filled in for the stand-in's workspace and principals."""
    return (
        code.replace("adb-1234567890.12.azuredatabricks.net", made_up.HOST)
        .replace("/sql/1.0/warehouses/my_warehouse", made_up.HTTP_PATH)
        .replace("my-service-principal-client-id", made_up.CLIENT)
        .replace("my-tenant-id", made_up.TENANT)
        .replace("my-client-id", made_up.APP_CLIENT)
    )


WAYS: dict[str, tuple[str, dict[str, str]]] = {
    "service principal": (databricks.SERVICE_PRINCIPAL, {"client secret": made_up.SECRET}),
    "app registration": (databricks.APP, {"client secret": made_up.APP_SECRET}),
    "managed identity": (databricks.MANAGED, {}),
    "personal access token": (databricks.PERSONAL_TOKEN, {"token": made_up.PERSONAL_TOKEN}),
}


def connect(way: str) -> Any:
    code, secrets = WAYS[way]
    conn, _ = run_code(filled(code), "conn", secrets, "Lakehouse")
    return conn


# ===== the sign-ins =====


@pytest.mark.parametrize("way", list(WAYS))
def test_each_way_signs_in_and_reads_a_table_by_its_three_parts(way: str, signins: made_up.SignIns) -> None:
    source = adapter.source_from(connect(way), name="Lakehouse")
    assert isinstance(source, adapter.Sql) and source.dialect.name == "databricks"
    rows = adapter.read(source, "sales.retail.orders", adapter.Plan(columns=("order_id",)))[0].read_all()
    assert rows.num_rows > 0
    token = signins.workspace.opened[-1]["token"]
    wanted = {
        "service principal": "made-up-oauth-token-",
        "app registration": "made-up-entra-token-",
        "managed identity": "made-up-managed-token-",
        "personal access token": made_up.PERSONAL_TOKEN,
    }[way]
    assert token.startswith(wanted)


def test_the_service_principal_asks_the_workspace_for_all_apis_by_basic(signins: made_up.SignIns) -> None:
    connect("service principal").cursor()
    asked = [r for r in signins.requests if r["what"] == "oidc"]
    assert asked == [
        {
            "what": "oidc",
            "client": made_up.CLIENT,
            "form": {"grant_type": "client_credentials", "scope": "all-apis"},
        }
    ]


def test_entra_and_the_managed_identity_ask_for_azure_databricks_scope(signins: made_up.SignIns) -> None:
    connect("app registration").cursor()
    connect("managed identity").cursor()
    entra = next(r for r in signins.requests if r["what"] == "entra")
    assert entra["tenant"] == made_up.TENANT and entra["form"]["scope"] == databricks.SCOPE
    managed = next(r for r in signins.requests if r["what"] == "managed identity")
    assert managed["query"]["resource"] == "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d"


def test_a_token_is_signed_in_again_before_it_runs_out(signins: made_up.SignIns) -> None:
    """Signed in again five minutes before the end: a token said to last an hour is kept; one that lasts
    less than five minutes is asked for again at each cursor, and each new token is a new connection."""
    conn = connect("service principal")
    for _ in range(3):
        conn.cursor().execute("SELECT 1")
    assert signins.given == 1 and len(signins.workspace.opened) == 1
    signins.lifetime = 120
    short = connect("service principal")
    for _ in range(3):
        short.cursor().execute("SELECT 1")
    tokens = [o["token"] for o in signins.workspace.opened[1:]]
    assert len(tokens) == 3 and len(set(tokens)) == 3
    short.close()
    conn.close()


def test_a_refusal_says_why_and_never_the_secret(signins: made_up.SignIns) -> None:
    code, _ = WAYS["service principal"]
    conn, _ = run_code(filled(code), "conn", {"client secret": "made-up-wrong-secret"}, "Lakehouse")
    with pytest.raises(Exception) as refused:  # signed in at the first cursor: its own AzureError
        conn.cursor()
    said = str(refused.value)
    assert type(refused.value).__name__ == "AzureError"
    assert "The Databricks sign-in was refused (401)" in said and "made-up-wrong-secret" not in said


# ===== a Local connection: the personal access token only =====


def test_only_the_personal_access_token_is_a_local_connection() -> None:
    found = {label: portability.check(code, "databricks") for label, _, code in databricks.SIGN_INS}
    assert found.pop("Personal access token") == [portability.PERSONAL_TOKEN]
    assert all(not f for f in found.values()), found
    assert portability.PERSONAL_TOKEN.words().startswith("Only works on your machine: it signs in with")
    ways = [{"label": label, "mark": mark, "code": code} for label, mark, code in databricks.SIGN_INS]
    assert portability.portable_first("databricks", ways)


def test_the_starter_signs_in_as_a_service_principal_and_each_way_is_told_by_its_mark() -> None:
    starter = BY_ID["databricks"]
    assert starter.code == databricks.SERVICE_PRINCIPAL and starter.sign_ins == databricks.SIGN_INS
    for label, mark, code in databricks.SIGN_INS:
        holding = [other for other, _, text in databricks.SIGN_INS if mark in text]
        assert holding == [label], (label, holding)
        assert 'secret("' not in code.replace('secret("client secret")', "").replace('secret("token")', "")


def test_the_form_asks_no_scope_and_install_now_names_the_connector() -> None:
    from swissarmybench.domain.blade_settings import detect_settings
    from swissarmybench.domain.blades import needed

    for label, _, code in databricks.SIGN_INS:
        names = [s.name for s in detect_settings(code)]
        assert not any("scope" in n.casefold() for n in names), (label, names)
        pips = [p.pip for p in needed(code, lambda _: False)]
        assert "databricks-sql-connector" in pips and "databricks" not in pips, (label, pips)


def test_a_connection_saved_with_the_older_listing_lists_with_unity_catalogs() -> None:
    starter = BY_ID["databricks"]
    assert starter.catalog_command == databricks.LISTING
    assert blade_tables.superseded(INFORMATION_SCHEMA, OLD_CATALOGS["databricks"])
    assert "postgres" not in OLD_CATALOGS  # PostgreSQL's starter keeps the information schema one
    assert (
        blade_tables.listed_by_adapter(
            "sql", "databricks", "databricks", "sql", databricks.LISTING, TEMPLATES
        )
        == "databricks"
    )


# ===== Unity Catalog's keys into the ERD =====


def _results(conn: Any) -> list[dict[str, Any]]:
    out = []
    for query in databricks.RELATIONSHIP_QUERIES[0]:
        cursor = conn.cursor()
        cursor.execute(query)
        out.append({"columns": [d[0] for d in cursor.description], "rows": cursor.fetchall()})
    return out


def test_the_declared_foreign_keys_are_the_erds_relationships(signins: made_up.SignIns) -> None:
    model = sql_server.relationships_model("Lakehouse", _results(connect("service principal")))
    [found] = model.relationships
    assert (found.from_table, found.from_columns, found.to_table, found.to_columns) == (
        "orders",
        ("customer_id",),
        "customers",
        ("customer_id",),
    )
    assert found.kind == "many-to-one" and found.note == "foreign key orders_customer_fk" and found.active
    assert "import_relationships" in connection_kinds.engine("databricks").actions  # type: ignore[union-attr]


# ===== when a table last changed =====


def _changed(conn: Any, table: str) -> Any:
    record = connection_kinds.engine("databricks")
    assert record is not None and record.changed == "sql" and not record.unchanged
    cursor = conn.cursor()
    cursor.execute(record.changed_sql.format(table="'" + table.replace("'", "''") + "'"))
    return cursor.fetchall()[0][0]


def test_last_altered_says_when_a_table_changed_by_any_of_its_names(signins: made_up.SignIns) -> None:
    conn = connect("service principal")
    for name in ("orders", "retail.orders", "sales.retail.orders", "SALES.Retail.Orders"):
        assert _changed(conn, name) == made_up.ALTERED, name
    assert _changed(conn, "nowhere.orders") is None
    write_with("Lakehouse", conn, "sales.retail.orders", _rows(9001), "insert", None, False)
    assert _changed(conn, "sales.retail.orders") > made_up.ALTERED


# ===== writes: sab.write, the Write starter, what the page says =====


def _rows(*ids: int) -> pa.Table:
    return pa.table(
        {
            "order_id": list(ids),
            "customer_id": [1] * len(ids),
            "amount": [12.5] * len(ids),
            "placed": ["2026-11-03"] * len(ids),
        }
    )


def _count(workspace: made_up.Workspace, where: str = "") -> int:
    found = workspace.db.execute(f"SELECT COUNT(*) FROM sales.retail.orders {where}").fetchone()  # noqa: S608
    return int(found[0]) if found else 0


def test_sab_write_merges_through_the_connection(signins: made_up.SignIns) -> None:
    conn = connect("app registration")
    before = _count(signins.workspace)
    dry = write_with("Lakehouse", conn, "sales.retail.orders", _rows(10, 9002), "merge", "order_id", True)
    assert dry.dry_run and _count(signins.workspace) == before
    assert any("without a transaction" in n for n in dry.notes)
    done = write_with("Lakehouse", conn, "sales.retail.orders", _rows(10, 9002), "merge", "order_id", False)
    assert done.counts is not None
    assert done.counts["updated"] == 1 and done.counts["inserted"] == 1
    assert _count(signins.workspace) == before + 1
    assert _count(signins.workspace, "WHERE order_id = 10 AND amount = 12.5") == 1


def test_the_write_starter_finds_the_engine_and_writes_by_the_adapter(signins: made_up.SignIns) -> None:
    conn = connect("service principal")
    assert detect(conn) is ENGINES["databricks"]
    before = _count(signins.workspace)
    w = SqlWrite(conn, "sales.retail.orders", "append", _rows(9101, 9102), dry_run=False, engine="databricks")
    w.by_adapter()
    assert _count(signins.workspace) == before + 2
    assert any(s.startswith("INSERT INTO `sales`.`retail`.`orders`") for s in signins.workspace.statements)


def test_write_all_of_two_is_refused_in_one_sentence(signins: made_up.SignIns) -> None:
    source = adapter.source_from(connect("service principal"), name="Lakehouse")
    with pytest.raises(adapter.AdapterError, match="statement at a time without a transaction"):
        adapter.write_all(
            source,
            [("sales.retail.orders", _rows(9201).to_reader(), ["order_id"], "insert")] * 2,
        )


def test_the_connections_page_says_what_it_writes() -> None:
    said = capability.WRITABLE["databricks"]
    assert said.operations == ("append", "create", "replace", "upsert", "delete")
    assert "without a transaction" in said.how and "databricks" not in capability.READ_ONLY
    assert capability.starters_for("databricks", _starters()) == ["Databricks write"]


def _starters() -> list[dict[str, Any]]:
    from pathlib import Path

    from swissarmybench.domain.blades import read_blade

    folder = Path(__file__).resolve().parents[1] / "src" / "swissarmybench" / "starters"
    return [read_blade(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*databricks*.blade.py"))]
