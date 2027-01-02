"""Databricks Asset Bundles and a repository opened as a workspace (the owner, 2027-01-01). Made-up data only:
a made-up repository in tmp_path, made-up workspaces and warehouses, the Databricks CLI stood in for by
tests/databricks_cli_standin.py. Nothing reaches Databricks."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from swissarmybench.domain import bundles as rules
from swissarmybench.domain import new_files
from swissarmybench.domain import repository as repo_rules
from swissarmybench.domain.databricks import SERVICE_PRINCIPAL
from swissarmybench.domain.relationships import Model, Relationship, write_set

HOST = "adb-1111111111111111.11.azuredatabricks.net"
PROD_HOST = "adb-2222222222222222.22.azuredatabricks.net"
SECRET = "made-up-client-secret-value-42"

BUNDLE = f"""bundle:
  name: sales_etl

include:
  - resources/*.yml

resources:
  jobs:
    nightly:
      name: nightly
      tasks:
        - task_key: load
          sql_task:
            warehouse_id: wh42
            file:
              path: ./sql/orders.sql

targets:
  dev:
    mode: development
    default: true
    workspace:
      host: https://{HOST}
  prod:
    mode: production
    workspace:
      host: https://{PROD_HOST}
"""

PIPELINE = """resources:
  pipelines:
    customers_pipeline:
      name: customers
      libraries:
        - notebook:
            path: ../notebooks/customers.py
"""


def _repository(root: Path) -> Path:
    """A made-up repository: a bundle with dev and prod, a job with a SQL task, an included pipeline, SQL
    files naming made-up Unity Catalog tables, a data model as a relationship set."""
    (root / ".git").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/feature/orders\n", encoding="utf-8")
    (root / ".gitignore").write_text("ignored/\n", encoding="utf-8")
    (root / "databricks.yml").write_text(BUNDLE, encoding="utf-8")
    (root / "resources").mkdir()
    (root / "resources" / "pipeline.yml").write_text(PIPELINE, encoding="utf-8")
    (root / "sql").mkdir()
    (root / "sql" / "orders.sql").write_text("SELECT * FROM main.sales.orders\n", encoding="utf-8")
    (root / "sql" / "customers.sql").write_text(
        "SELECT c.id FROM lakehouse.crm.customers c JOIN lakehouse.crm.regions r ON c.region = r.id\n",
        encoding="utf-8",
    )
    (root / "ignored").mkdir()
    (root / "ignored" / "skip.sql").write_text("SELECT 1\n", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "x.sql").write_text("SELECT 1\n", encoding="utf-8")
    (root / "model").mkdir()
    model = Model(
        name="sales", relationships=(Relationship("orders", ("customer_id",), "customers", ("id",)),)
    )
    (root / "model" / "sales.relationships.json").write_text(write_set(model), encoding="utf-8")
    return root


# ===== the rules =====


def _read(text: str = BUNDLE, included: dict[str, Any] | None = None) -> rules.Bundle:
    document = yaml.safe_load(text)
    return rules.read(document, "databricks.yml", included, rules.problems(document, text))


def test_a_bundle_is_read_as_the_cli_reads_it() -> None:
    bundle = _read(included={"resources/pipeline.yml": yaml.safe_load(PIPELINE)})
    assert bundle.name == "sales_etl"
    assert [(t.name, t.mode, t.default, t.host) for t in bundle.targets] == [
        ("dev", "development", True, HOST),
        ("prod", "production", False, PROD_HOST),
    ]
    job, pipeline = bundle.resources
    assert (job.kind, job.key, job.files, job.warehouses) == (
        "jobs",
        "nightly",
        ("sql/orders.sql",),
        ("wh42",),
    )
    # An included file's paths are relative to it.
    assert (pipeline.kind, pipeline.files) == ("pipelines", ("notebooks/customers.py",))
    assert bundle.problems == ()
    assert bundle.target(None).name == "dev"
    with pytest.raises(rules.BundleError, match="has no target test: dev, prod"):
        bundle.target("test")


def test_the_apps_own_check_names_each_problem_and_its_line() -> None:
    text = "bundle: {}\nwidgets: 1\ntargets:\n  dev:\n    mode: fast\n    default: true\n"
    text += "  prod:\n    default: true\n"
    text += "resources:\n  jobs:\n    j:\n      tasks:\n        - notebook_task: {}\n  spaceships: {}\n"
    found = rules.problems(yaml.safe_load(text), text)
    said = {p["message"]: (p["severity"], p["line"]) for p in found}
    assert said["The bundle needs a name: bundle: name: my_bundle."] == ("error", 1)
    assert said["widgets is not a key a bundle knows at its top."] == ("warning", 2)
    assert said["The target dev's mode is development or production, not fast."] == ("error", 5)
    assert said["Only one target may be the default: dev, prod."][0] == "error"
    assert said["Every task of the job j needs a task_key."][0] == "error"
    assert said["spaceships is not a resource kind the app knows: Validate asks the CLI."][0] == "warning"
    assert rules.problems(None, "") and rules.problems([1], "- 1")


def test_the_starter_is_a_valid_bundle_with_dev_and_prod_and_one_job() -> None:
    kind = new_files.type_of("bundle")
    relative = new_files.place(kind, "sales_etl", None, lambda _: False)
    assert relative == "sales_etl/databricks.yml"
    text = new_files.starter(kind, new_files.starter_name(kind, relative))
    document = yaml.safe_load(text)
    assert rules.problems(document, text) == []
    bundle = rules.read(document, relative)
    assert [t.name for t in bundle.targets] == ["dev", "prod"] and bundle.target(None).mode == "development"
    assert [r.kind for r in bundle.resources] == ["jobs"]
    with pytest.raises(new_files.NewFileError, match="not a bundle's name"):
        new_files.place(kind, "9 lives", None, lambda _: False)
    with pytest.raises(new_files.NameTaken):
        new_files.place(kind, "sales_etl", None, lambda path: path == "sales_etl/databricks.yml")


def test_each_action_is_one_command_line_and_the_agent_always_asks() -> None:
    assert rules.argv("databricks", "validate", "dev") == [
        "databricks",
        "bundle",
        "validate",
        "--target",
        "dev",
        "--output",
        "json",
    ]
    assert rules.argv("databricks", "deploy", "prod")[-1] == "--auto-approve"
    assert rules.argv("databricks", "run", "dev", "nightly") == [
        "databricks",
        "bundle",
        "run",
        "nightly",
        "--target",
        "dev",
        "--no-wait",
    ]
    with pytest.raises(rules.BundleError):
        rules.argv("databricks", "run", "dev", "x; rm -rf /")
    with pytest.raises(rules.BundleError):
        rules.argv("databricks", "format-disk", "dev")
    dev, prod = rules.Target("dev", "development"), rules.Target("prod", "production")
    assert not rules.needs_allow("deploy", dev, "user") and rules.needs_allow("deploy", prod, "user")
    assert rules.needs_allow("destroy", dev, "user") and rules.needs_allow("validate", dev, "agent")


def test_a_connection_signs_the_cli_in_by_its_own_way_and_no_secret_is_kept() -> None:
    settings = {"server": HOST, "client_id": "made-up-principal"}
    env, problem = rules.sign_in(SERVICE_PRINCIPAL, settings, {"client_secret": SECRET})
    assert problem is None
    assert env == {
        "DATABRICKS_HOST": f"https://{HOST}",
        "DATABRICKS_AUTH_TYPE": "oauth-m2m",
        "DATABRICKS_CLIENT_ID": "made-up-principal",
        "DATABRICKS_CLIENT_SECRET": SECRET,
    }
    assert rules.secret_roles(SERVICE_PRINCIPAL) == {"client_secret": "client secret"}
    _, missing = rules.sign_in(SERVICE_PRINCIPAL, settings, {})
    assert missing == "The connection's client secret is not set on this computer: set it on its card."
    assert rules.masked(f"token {SECRET} here", rules.secret_names(env)) == "token •••• here"


def test_the_pinned_release_and_its_checksum() -> None:
    assert rules.asset("linux", "x86_64") == f"databricks_cli_{rules.RELEASE}_linux_amd64.tar.gz"
    assert rules.asset("windows", "AMD64").endswith("_windows_amd64.zip")
    assert rules.asset("macos", "arm64").endswith("_darwin_arm64.tar.gz")
    sums = f"{'a' * 64}  databricks_cli_{rules.RELEASE}_linux_amd64.tar.gz\n{'b' * 64}  other.zip\n"
    assert rules.checksum_in(sums, rules.asset("linux", "x86_64")) == "a" * 64
    assert rules.checksum_in(sums, "missing.zip") is None


def test_the_walk_finds_bundles_sql_and_the_data_model_and_skips_what_it_should(tmp_path: Path) -> None:
    from swissarmybench.adapters.repository import RepositoryFiles

    root = _repository(tmp_path / "repo")
    found, cut = RepositoryFiles().walk(str(root))
    assert not cut
    assert dict(found) == {
        "databricks.yml": "bundle",
        "model/sales.relationships.json": "set",
        "resources/pipeline.yml": "yaml",
        "sql/customers.sql": "sql",
        "sql/orders.sql": "sql",
    }
    assert repo_rules.branch_of(RepositoryFiles().head(str(root))) == "feature/orders"


def test_a_proposal_says_why_and_never_picks_one_of_equals() -> None:
    bundle = _read()
    known = repo_rules.known_of(
        [
            {
                "name": "Sales warehouse",
                "template": "databricks",
                "host": HOST,
                "http_path": "/sql/1.0/warehouses/wh42",
            },
            {
                "name": "Prod warehouse",
                "template": "databricks",
                "host": PROD_HOST,
                "http_path": "/sql/1.0/warehouses/p1",
            },
            {
                "name": "Lakehouse A",
                "tables": sorted(
                    repo_rules.table_keys("lakehouse", "crm", "customers")
                    | repo_rules.table_keys("lakehouse", "crm", "regions")
                ),
            },
            {
                "name": "Lakehouse B",
                "tables": sorted(
                    repo_rules.table_keys("lakehouse", "crm", "customers")
                    | repo_rules.table_keys("lakehouse", "crm", "regions")
                ),
            },
        ]
    )
    by_bundle = repo_rules.propose("sql/orders.sql", "SELECT * FROM main.sales.orders", [bundle], known)
    assert by_bundle["chosen"] == "Sales warehouse"
    assert by_bundle["words"].startswith("Chosen because the bundle sales_etl's dev target runs on adb-")
    assert "SQL warehouse wh42" in by_bundle["words"]
    assert [p["connection"] for p in by_bundle["proposals"]] == ["Sales warehouse", "Prod warehouse"]
    sql = "SELECT c.id FROM lakehouse.crm.customers c JOIN lakehouse.crm.regions r ON 1 = 1"
    tied = repo_rules.propose("sql/customers.sql", sql, [bundle], known)
    assert tied["chosen"] is None and tied["ask"] == "2 connections match equally: pick the one to run it on."
    assert "every table the query names" in tied["proposals"][0]["why"]
    none = repo_rules.propose("x.sql", "SELECT 1", [bundle], known)
    assert none["proposals"] == [] and none["ask"].startswith("No saved connection matches")
    named = repo_rules.propose("x.sql", "SELECT * FROM [Lakehouse B].customers", [], known)
    assert named["chosen"] == "Lakehouse B"
    saved = repo_rules.accepted("SELECT 1\n", "lakehouse b", ["Lakehouse B"])
    assert saved.splitlines()[0] == "-- connection: Lakehouse B"


# ===== through the server =====


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from tests.conftest import AUTH, make_client

    monkeypatch.setenv(
        "SWISSARMYBENCH_DATABRICKS_CLI", str(Path(__file__).with_name("databricks_cli_standin.py"))
    )
    log = tmp_path / "standin.jsonl"
    monkeypatch.setenv("SWISSARMYBENCH_STANDIN_LOG", str(log))
    monkeypatch.setenv("DATABRICKS_TOKEN", "a-stray-token-from-elsewhere")  # never handed on
    monkeypatch.setenv("client_secret", SECRET)  # the connection's secret("client secret"), as a variable
    root = _repository(tmp_path / "repo")
    with make_client(tmp_path) as client:
        code = (
            SERVICE_PRINCIPAL.replace("adb-1234567890.12.azuredatabricks.net", HOST)
            .replace("my_warehouse", "wh42")
            .replace("my-service-principal-client-id", "made-up-principal")
        )
        saved = client.post(
            "/connections",
            headers=AUTH,
            json={
                "name": "Sales warehouse",
                "kind": "sql",
                "template": "databricks",
                "dialect": "databricks",
                "code": code,
            },
        )
        assert saved.status_code == 200, saved.text
        before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
        opened = client.post("/project/open", headers=AUTH, json={"path": str(root)})
        assert opened.status_code == 200, opened.text
        yield client, root, log, before


def test_a_repository_opens_as_a_workspace_and_nothing_is_written_into_it(workspace: Any) -> None:
    from tests.conftest import AUTH

    client, root, _, before = workspace
    assert client.get("/project", headers=AUTH).json()["project"]["folder"].endswith("repo")
    found = client.get("/repository", headers=AUTH).json()
    assert found["repository"] is True and found["branch"] == "feature/orders"
    assert found["sql"] == ["sql/customers.sql", "sql/orders.sql"]
    assert [b["name"] for b in found["bundles"]] == ["sales_etl"]
    assert found["bundles"][0]["includes"] == ["resources/pipeline.yml"]
    assert [m["path"] for m in found["models"]] == ["model/sales.relationships.json"]
    # The one data model opened in the ERD by itself.
    erd = client.get("/relationships", headers=AUTH).json()
    assert [(r["from"], r["to"]) for r in erd["relationships"]] == [("orders", "customers")]
    tree = client.get("/scripts/tree", headers=AUTH).json()
    names = [g["name"] for g in tree["groups"]]
    assert "Databricks bundles" in names and "Data model" in names and "SQL files" in names
    bundle_files = next(g for g in tree["groups"] if g["name"] == "Databricks bundles")["files"]
    first = bundle_files[0]
    assert (
        first["path"] == "databricks.yml" and "targets dev (development), prod (production)" in first["text"]
    )
    assert any(a["label"] == "Deploy prod" for a in first["actions"])
    assert {f["path"] for f in bundle_files} >= {
        "sql/orders.sql",
        "notebooks/customers.py",
        "resources/pipeline.yml",
    }
    sql = {f["path"]: f for f in next(g for g in tree["groups"] if g["name"] == "SQL files")["files"]}
    assert sql["sql/orders.sql"]["text"].startswith("Chosen because the bundle sales_etl's dev target runs")
    assert [a["label"] for a in sql["sql/orders.sql"]["actions"]] == ["Use Sales warehouse"]
    assert sql["sql/customers.sql"]["text"].startswith("No saved connection matches")
    after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    assert after == before, "opening a repository wrote into it"


def test_a_sql_file_gets_its_connection_proposed_then_accepted(workspace: Any) -> None:
    from tests.conftest import AGENT, AUTH

    client, root, _, _ = workspace
    proposal = client.post("/repository/sql/propose", headers=AGENT, json={"path": "sql/orders.sql"}).json()
    assert proposal["chosen"] == "Sales warehouse" and "dev target runs on" in proposal["words"]
    assert (
        (root / "sql" / "orders.sql").read_text(encoding="utf-8").startswith("SELECT")
    )  # nothing saved by itself
    done = client.post(
        "/repository/sql/accept",
        headers=AUTH,
        json={"path": "sql/orders.sql", "connection": "Sales warehouse"},
    )
    assert done.status_code == 200, done.text
    assert (root / "sql" / "orders.sql").read_text(encoding="utf-8").splitlines()[
        0
    ] == "-- connection: Sales warehouse"
    wrong = client.post(
        "/repository/sql/accept", headers=AUTH, json={"path": "sql/orders.sql", "connection": "Nope"}
    )
    assert wrong.status_code == 403
    outside = client.post("/repository/sql/propose", headers=AUTH, json={"path": "../elsewhere.sql"})
    assert outside.status_code == 403


def test_bundle_actions_sign_in_as_the_connection_and_keep_secrets_out(workspace: Any) -> None:
    from tests.approval_helpers import answering
    from tests.conftest import AGENT, AUTH

    client, _root, log, _ = workspace
    listing = client.get("/bundles", headers=AUTH).json()
    dev = listing["bundles"][0]["targets"][0]
    assert dev["connection"] == "Sales warehouse" and dev["why"].startswith(
        "the one saved Databricks connection"
    )
    assert listing["bundles"][0]["targets"][1]["connection"] is None  # nothing saved on the prod host
    checked = client.post("/bundles/check", headers=AUTH, json={"path": "databricks.yml"}).json()
    assert checked["ok"] is True
    validated = client.post("/bundles/do", headers=AUTH, json={"path": ".", "action": "validate"})
    assert validated.status_code == 200, validated.text
    answer = validated.json()
    assert answer["ok"] and answer["words"] == "sales_etl is valid for dev."
    assert SECRET not in json.dumps(answer) and "••••" in answer["output"]
    call = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    assert call["argv"] == ["bundle", "validate", "--target", "dev", "--output", "json"]
    assert call["env"] == {
        "DATABRICKS_HOST": f"https://{HOST}",
        "DATABRICKS_AUTH_TYPE": "oauth-m2m",
        "DATABRICKS_CLIENT_ID": "set",
        "DATABRICKS_CLIENT_SECRET": "set",
    }
    # Prod: no connection yet, said in one sentence; chosen, a Deploy waits for the user's own Allow.
    no_one = client.post(
        "/bundles/do", headers=AUTH, json={"path": ".", "action": "deploy", "target": "prod"}
    )
    assert no_one.status_code == 403 and "Say which saved Databricks connection" in no_one.json()["error"]
    chosen = client.post(
        "/bundles/choose", headers=AUTH, json={"path": ".", "target": "prod", "connection": "Sales warehouse"}
    )
    assert chosen.json()["connection"] == "Sales warehouse" and chosen.json()["why"] == "chosen"
    pending = lambda: client.get("/agent/approvals", headers=AUTH).json()["pending"]  # noqa: E731

    def answer_it(request: str, yes: bool) -> Any:
        return client.post(f"/agent/approvals/{request}", headers=AUTH, json={"approve": yes})

    with answering(pending, answer_it, approve=False) as asked:
        declined = client.post(
            "/bundles/do", headers=AUTH, json={"path": ".", "action": "deploy", "target": "prod"}
        )
    assert declined.status_code == 403 and "production" in asked[0]["detail"]
    # The agent's Run waits for the user's Allow too; it names its resource.
    with answering(pending, answer_it, approve=True) as asked:
        ran = client.post(
            "/bundles/do", headers=AGENT, json={"path": ".", "action": "run", "resource": "nightly"}
        )
    assert ran.status_code == 200, ran.text
    assert asked and ran.json()["words"].startswith("Started on dev: https://")
    with answering(pending, answer_it, approve=True):
        deployed = client.post(
            "/bundles/do", headers=AUTH, json={"path": ".", "action": "deploy", "target": "prod"}
        )
    assert deployed.status_code == 200 and deployed.json()["words"] == "Deployed sales_etl to prod."
    unknown = client.post(
        "/bundles/do", headers=AUTH, json={"path": ".", "action": "run", "resource": "nope"}
    )
    assert unknown.status_code == 403 and "has no job or pipeline nope" in unknown.json()["error"]
    # Each deploy and run is a change of the history's log (words, target, outcome), never a secret.
    audit = json.dumps(client.get("/changes?action=search&kind=bundle", headers=AUTH).json())
    assert "Deployed sales_etl to prod" in audit and "Ran nightly of sales_etl on dev" in audit
    assert SECRET not in audit
    runs = client.get("/bundles/runs", headers=AUTH).json()["runs"]
    assert [r["action"] for r in runs][:3] == ["deploy", "run", "validate"]
    assert SECRET not in json.dumps(runs)
    assert "a-stray-token" not in log.read_text(encoding="utf-8")


def test_a_failed_action_is_one_refusal_and_the_cli_status(
    workspace: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.conftest import AUTH

    client, root, _, _ = workspace
    status = client.get("/bundles/cli", headers=AUTH).json()
    assert status["found"] is True and status["version"] == "1.20.0"
    text = (root / "databricks.yml").read_text(
        encoding="utf-8"
    ) + f"  broken:\n    workspace:\n      host: https://{HOST}\n"
    (root / "databricks.yml").write_text(text, encoding="utf-8")
    failed = client.post(
        "/bundles/do", headers=AUTH, json={"path": ".", "action": "summary", "target": "broken"}
    )
    assert failed.status_code == 409
    assert failed.json()["error"].startswith("Summary of sales_etl on broken failed: Error: cannot resolve")
    monkeypatch.delenv("SWISSARMYBENCH_DATABRICKS_CLI")
    monkeypatch.setenv("PATH", "")
    gone = client.get("/bundles/cli", headers=AUTH).json()
    assert gone["found"] is False and gone["words"] == rules.NO_CLI


def test_the_install_checks_the_checksum_before_anything_is_unpacked(tmp_path: Path) -> None:
    import hashlib
    import io
    import platform
    import tarfile
    import zipfile

    from swissarmybench.server import databricks_cli as cli_files

    system = "windows" if sys.platform.startswith("win") else "macos" if sys.platform == "darwin" else "linux"
    name = rules.asset(system, platform.machine())
    binary = "databricks.exe" if system == "windows" else "databricks"
    buffer = io.BytesIO()
    if name.endswith(".zip"):
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(binary, b"#!/bin/sh\necho made-up\n")
    else:
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            data = b"#!/bin/sh\necho made-up\n"
            info = tarfile.TarInfo(binary)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    archive_bytes = buffer.getvalue()
    good = f"{hashlib.sha256(archive_bytes).hexdigest()}  {name}\n".encode()
    served = {rules.url_of(rules.sums_file()): good, rules.url_of(name): archive_bytes}
    cli = cli_files.DatabricksCli(tmp_path / "databricks-cli", fetch=served.__getitem__)
    made = cli.install()
    assert Path(made["path"]).read_bytes().startswith(b"#!/bin/sh")
    bad = cli_files.DatabricksCli(
        tmp_path / "other",
        fetch={**served, rules.url_of(rules.sums_file()): f"{'0' * 64}  {name}\n".encode()}.__getitem__,
    )
    with pytest.raises(ValueError, match="does not match its checksum"):
        bad.install()
    assert not (tmp_path / "other" / binary).exists()


def test_the_data_model_is_saved_into_the_repository_and_a_bundle_made_by_new_file(workspace: Any) -> None:
    from tests.approval_helpers import answering
    from tests.conftest import AGENT, AUTH

    client, root, _, _ = workspace
    saved = client.post(
        "/repository/model", headers=AUTH, json={"action": "save", "path": "model/erd.relationships.json"}
    ).json()
    assert saved["saved"] == "model/erd.relationships.json" and saved["written"] is True
    again = client.post(
        "/repository/model", headers=AUTH, json={"action": "save", "path": "model/erd.relationships.json"}
    ).json()
    assert again["written"] is False  # the same bytes: nothing written
    wrong = client.post("/repository/model", headers=AUTH, json={"action": "save", "path": "model/erd.json"})
    assert wrong.status_code == 403
    made = client.post("/scripts/files/new", headers=AUTH, json={"type": "bundle", "name": "marketing"})
    assert made.status_code == 200, made.text
    assert made.json()["relative"] == "marketing/databricks.yml"
    text = (root / "marketing" / "databricks.yml").read_text(encoding="utf-8")
    assert "name: marketing" in text and "mode: production" in text
    assert len(client.get("/bundles", headers=AUTH).json()["bundles"]) == 2
    # The agent's install waits for the user's Allow; declined, nothing is fetched.
    pending = lambda: client.get("/agent/approvals", headers=AUTH).json()["pending"]  # noqa: E731
    with answering(
        pending,
        lambda r, y: client.post(f"/agent/approvals/{r}", headers=AUTH, json={"approve": y}),
        approve=False,
    ) as asked:
        declined = client.post("/bundles/cli/install", headers=AGENT, json={})
    assert declined.status_code == 403 and "Databricks' GitHub releases" in asked[0]["detail"]


def test_a_workspace_is_written_only_once_the_user_saves(workspace: Any) -> None:
    from tests.conftest import AUTH

    client, root, _, _ = workspace
    assert not (root / ".sab").exists()
    assert client.get("/project", headers=AUTH).json()["project"]["autosave"] is False
    assert client.post("/project/save", headers=AUTH, json={}).status_code == 200
    assert (root / ".sab" / "project.json").is_file()
    assert not (root / "README.md").exists() and not (root / "data.ipynb").exists()
    assert (root / ".gitignore").read_text(encoding="utf-8") == "ignored/\n"
