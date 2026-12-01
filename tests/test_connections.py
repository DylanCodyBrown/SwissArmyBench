"""Connections: database and file blades, seen apart from blades, and the Add connection window's forms.
Made-up data only: a sqlite file and a CSV written into the test's own folder."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench.domain.blades import env_name_for_secret, every_secret
from swissarmybench.domain.connections import (
    connection_kind,
    form_order,
    name_from_path,
    opens_in_code,
    picker,
    table_grid_name,
)
from tests.conftest import AGENT, AUTH
from tests.fake_keyring import memory_keyring


@pytest.fixture(autouse=True)
def vault() -> Iterator[None]:
    with memory_keyring():
        yield


def csv_connection(path: Path, name: str = "Orders file") -> dict[str, Any]:
    return {
        "name": name,
        "kind": "other",
        "template": "csv",
        "code": f'from pathlib import Path\npath = Path(r"{path}")',
    }


def test_databases_and_file_starters_are_connections_everything_else_is_a_blade() -> None:
    assert connection_kind("sql", "postgres") == "database"
    assert connection_kind("sql", None) == "database"  # hand-written database code is a connection too
    assert connection_kind("other", "excel") == "file"
    assert connection_kind("other", "blank") is None
    assert connection_kind("vault", "azure_key_vault") == "vault"  # a key vault is a connection too
    assert connection_kind("analysis", "summary") is None and connection_kind("secret", None) is None
    assert opens_in_code("file") and not opens_in_code("vault")  # no variable, no SQL cell: env vars
    assert picker({"name": "path", "key": "path"}, "csv") == "file"
    assert picker({"name": "folder", "key": "folder"}, "folder") == "folder"
    assert picker({"name": "server", "key": "host"}, "postgres") is None


def test_the_types_are_forms_fields_passwords_and_the_code_underneath(client: TestClient) -> None:
    types = {t["id"]: t for t in client.get("/connections/types", headers=AUTH).json()["types"]}
    assert {"postgres", "sqlserver", "sqlite", "csv", "excel", "folder"} <= set(types)
    assert not {"blank", "summary"} & set(types)  # other code and analyses: still blades
    azure = types["azure_key_vault"]  # a key vault is made here too: the passwords' source
    assert azure["connection"] == "vault" and azure["group"] == "Vaults" and azure["variable"] == "get"
    assert [f["name"] for f in azure["fields"]] == ["vault address"]
    postgres = types["postgres"]
    assert postgres["connection"] == "database" and postgres["group"] == "Databases"
    assert "password" in postgres["secrets"]
    assert {f["name"] for f in postgres["fields"]} >= {"server", "database"}
    csv = types["csv"]
    assert csv["connection"] == "file"
    assert [f["picker"] for f in csv["fields"] if f["name"] == "path"] == ["file"]


def test_saved_connections_are_listed_apart_and_marked_on_the_blades_list(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "orders.csv").write_text("order_id,amount\n1,10.5\n2,7\n", encoding="utf-8")
    saved = client.post("/connections", json=csv_connection(tmp_path / "orders.csv"), headers=AUTH)
    assert saved.status_code == 200, saved.text
    blade = {"name": "Weather API", "kind": "other", "code": "import json\nsession = json"}
    assert client.post("/blades", json=blade, headers=AUTH).status_code == 200
    listed = client.get("/connections", headers=AUTH).json()["connections"]
    assert [(c["name"], c["connection"], c["type"]) for c in listed] == [
        ("Orders file", "file", "A CSV file")
    ]
    marks = {b["name"]: b["connection"] for b in client.get("/blades", headers=AUTH).json()["blades"]}
    assert marks == {"Orders file": "file", "Weather API": None}
    form = client.get("/connections/Orders%20file", headers=AUTH).json()
    assert form["name"] == "Orders file" and [f["value"] for f in form["fields"]] == [
        str(tmp_path / "orders.csv")
    ]
    # Other code is a blade, not a connection.
    refused = client.post("/connections", json=blade | {"name": "Other"}, headers=AUTH)
    assert refused.status_code == 400 and "saved as a blade" in refused.text
    assert client.get("/connections/Weather%20API", headers=AUTH).status_code == 400


def test_a_connection_is_never_called_sandbox(client: TestClient, tmp_path: Path) -> None:
    """[Sandbox] is the project's sandbox in DuckDB SQL: a saved connection by that name (any case, saved or
    renamed, by the form or as a blade) is refused; a plain blade may be called so."""
    (tmp_path / "orders.csv").write_text("order_id,amount\n1,10.5\n", encoding="utf-8")
    for name in ("Sandbox", " sandbox "):
        refused = client.post(
            "/connections", json=csv_connection(tmp_path / "orders.csv", name), headers=AUTH
        )
        assert refused.status_code == 400 and "the project's sandbox" in refused.text, refused.text
        as_blade = client.post("/blades", json=csv_connection(tmp_path / "orders.csv", name), headers=AUTH)
        assert as_blade.status_code == 400
    saved = client.post("/connections", json=csv_connection(tmp_path / "orders.csv", "Orders"), headers=AUTH)
    assert saved.status_code == 200
    renamed = client.put(
        "/connections/Orders", json=csv_connection(tmp_path / "orders.csv", "SANDBOX"), headers=AUTH
    )
    assert renamed.status_code == 400 and "another name" in renamed.text
    blade = {"name": "Sandbox", "kind": "other", "code": "import json\nsession = json"}
    assert client.post("/blades", json=blade, headers=AUTH).status_code == 200


def test_test_runs_the_unsaved_form_with_the_typed_password_and_checks_paths(
    client: TestClient, tmp_path: Path
) -> None:
    there = client.post("/connections/test", json=csv_connection(tmp_path), headers=AUTH)
    assert there.status_code == 200, there.text
    assert there.json()["found"].startswith("a folder of")
    missing = client.post("/connections/test", json=csv_connection(tmp_path / "gone.csv"), headers=AUTH)
    assert missing.status_code == 422 and "is not there" in missing.text
    database = tmp_path / "shop.db"
    sqlite3.connect(database).close()
    form = {
        "name": "Shop",
        "kind": "sql",
        "dialect": "sqlite",
        "template": "sqlite",
        "code": (
            f'import sqlite3\nassert secret("password") == "pa55"\nconn = sqlite3.connect(r"{database}")'
        ),
    }
    typed = client.post("/connections/test", json=form | {"secrets": {"password": "pa55"}}, headers=AUTH)
    assert typed.status_code == 200, typed.text
    assert typed.json()["ok"] is True
    wrong = client.post("/connections/test", json=form | {"secrets": {"password": "nope"}}, headers=AUTH)
    assert wrong.status_code == 422 and "pa55" not in wrong.text and "nope" not in wrong.text
    assert client.get("/connections", headers=AUTH).json()["connections"] == []  # nothing was saved


def test_the_agent_may_use_every_connection_route(client: TestClient) -> None:
    for method, path in (
        ("GET", "/connections"),
        ("GET", "/connections/types"),
        ("POST", "/connections/test"),
        ("POST", "/connections"),
        ("GET", "/connections/Anything"),
    ):
        assert client.request(method, path, headers=AGENT, json={}).status_code != 403, path


def test_the_file_chooser_lists_folders_then_chosen_kinds_of_file(client: TestClient, tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    (shared / "data").mkdir(parents=True)
    (shared / ".hidden").mkdir()
    for name in ("orders.csv", "budget.xlsx", "notes.txt"):
        (shared / name).write_text("x", encoding="utf-8")
    found = client.get("/folders", params={"path": str(shared), "suffixes": ".csv,.xlsx"}, headers=AUTH)
    assert found.status_code == 200, found.text
    body = found.json()
    assert [f["name"] for f in body["folders"]] == ["data"]
    assert [f["name"] for f in body["files"]] == ["budget.xlsx", "orders.csv"]
    assert body["parent"] == str(tmp_path) and body["roots"]
    assert client.get("/folders", params={"path": str(shared / "gone")}, headers=AUTH).status_code == 404
    assert client.get("/folders", params={"suffixes": "csv"}, headers=AUTH).status_code == 400
    assert client.get("/folders", headers=AGENT).status_code == 200  # the golden rule


def test_a_password_comes_from_the_keyring_an_environment_variable_or_a_vault(client: TestClient) -> None:
    from swissarmybench.domain.connections import env_name_for, rename_secret

    code = 'import psycopg\nconn = psycopg.connect(host="h", password=secret("password"))'
    assert rename_secret(code, "password", "SHOP_PW").endswith('password=secret("SHOP_PW"))')
    assert env_name_for("Sales DB", "password") == "SALES_DB_PASSWORD"
    # An environment variable: the code asks for it by name.
    env = client.post(
        "/connections/source",
        json={"code": code, "secret": "password", "from": "env", "env": "SHOP_PW"},
        headers=AUTH,
    )
    assert env.status_code == 200, env.text
    assert 'secret("SHOP_PW")' in env.json()["code"]
    bad = client.post(
        "/connections/source",
        json={"code": code, "secret": "password", "from": "env", "env": "9 bad"},
        headers=AUTH,
    )
    assert bad.status_code == 400
    # A vault: one of its entries, or a new one added to the vault blade.
    vault = {
        "name": "Team vault",
        "kind": "vault",
        "code": "def get(name):\n    return 'made-up'",
        "variable": "get",
        "vault_mapping": [{"env": "WAREHOUSE_PASSWORD", "secret": "warehouse-pw"}],
    }
    assert client.post("/blades", json=vault, headers=AUTH).status_code == 200
    listed = client.get("/connections/vaults", headers=AUTH).json()["vaults"]
    assert listed == [
        {
            "name": "Team vault",
            "type": "",
            "description": "",
            "entries": [{"env": "WAREHOUSE_PASSWORD", "secret": "warehouse-pw"}],
            "every": False,
            "read_only": False,
        }
    ]
    picked = client.post(
        "/connections/source",
        json={
            "code": code,
            "secret": "password",
            "from": "vault",
            "vault": "Team vault",
            "env": "WAREHOUSE_PASSWORD",
        },
        headers=AUTH,
    ).json()
    assert 'secret("WAREHOUSE_PASSWORD")' in picked["code"]
    added = client.post(
        "/connections/source",
        json={
            "code": code,
            "secret": "password",
            "from": "vault",
            "vault": "Team vault",
            "vault_secret": "shop-pw",
            "connection": "Shop",
        },
        headers=AUTH,
    ).json()
    assert 'secret("SHOP_PASSWORD")' in added["code"]
    entries = client.get("/connections/vaults", headers=AUTH).json()["vaults"][0]["entries"]
    assert {"env": "SHOP_PASSWORD", "secret": "shop-pw"} in entries
    # A saved connection that asks for the vault's variable runs the vault first (no password saved).
    saved = {
        "name": "Shop",
        "kind": "sql",
        "dialect": "postgres",
        "template": "postgres",
        "code": added["code"],
    }
    assert client.post("/connections", json=saved, headers=AUTH).status_code == 200
    shop = next(
        c for c in client.get("/connections", headers=AUTH).json()["connections"] if c["name"] == "Shop"
    )
    assert shop["vaults"] == ["Team vault"]
    assert client.post("/connections/source", json={}, headers=AGENT).status_code == 400  # asked, not refused


def test_each_connection_has_a_name_in_code(client: TestClient, tmp_path: Path) -> None:
    from swissarmybench.domain.connections import code_names

    assert code_names(["Sales DB", "orders", "Orders", "2024 Budget", "class", "Café"]) == {
        "Sales DB": "sales_db",
        "orders": "orders",
        "Orders": "orders_2",
        "2024 Budget": "c_2024_budget",
        "class": "class_",
        "Café": "cafe",
    }
    (tmp_path / "orders.csv").write_text("order_id\n1\n", encoding="utf-8")
    client.post("/connections", json=csv_connection(tmp_path / "orders.csv", "Orders file"), headers=AUTH)
    listed = client.get("/connections", headers=AUTH).json()["connections"]
    assert [(c["name"], c["code_name"]) for c in listed] == [("Orders file", "orders_file")]


def test_a_cell_that_names_a_connection_opens_it_first(monkeypatch: pytest.MonkeyPatch) -> None:
    from IPython.core.interactiveshell import InteractiveShell

    from swissarmybench.client import blades_client, kernel_connections

    opened: list[str] = []

    def blade(name: str) -> Any:
        if name == "Broken":
            raise RuntimeError("the server said no")
        opened.append(name)
        return {"Sales DB": 41, "Orders file": "orders.csv"}[name]

    listed = [
        {"name": "Sales DB", "code_name": "sales_db"},
        {"name": "Orders file", "code_name": "orders_file"},
        {"name": "Broken", "code_name": "broken"},
    ]
    monkeypatch.setattr(blades_client, "_call", lambda method, path, *a: {"connections": listed})
    monkeypatch.setattr(blades_client, "blade", blade)
    monkeypatch.setattr(kernel_connections, "_names", [0.0, {}])
    shell: Any = InteractiveShell.instance()  # IPython's own methods carry no types
    try:
        assert kernel_connections.install(shell) and kernel_connections.install(shell)  # once
        assert shell.run_cell("answer = sales_db + 1").success
        assert shell.user_ns["answer"] == 42 and opened == ["Sales DB"]  # only what the cell used
        shell.user_ns["orders_file"] = "mine.csv"  # the user's own variable wins
        assert shell.run_cell("chosen = orders_file").success and shell.user_ns["chosen"] == "mine.csv"
        assert opened == ["Sales DB"]
        assert not shell.run_cell("broken").success  # NameError, after a line saying why
    finally:
        shell.ast_transformers.clear()
        InteractiveShell.clear_instance()


# A made-up vault in plain Python: the same shape as the Azure starter (get, names), no package needed.
MADE_UP_VAULT = """values = {"warehouse-password": "made-up-not-real", "api-key": "made-up", "3d-token": "x"}


def names():
    return list(values)


def get(name):
    return values[name]
"""


@pytest.mark.parametrize(
    ("secret", "env"),
    [
        ("SqlPassword", "SqlPassword"),  # the vault's own name, case kept
        ("Sql--Password", "Sql__Password"),  # Azure's section convention: -- in the vault, __ here
        ("warehouse-password", "warehouse_password"),
        ("op://Private/Warehouse/password", "Private_Warehouse_password"),
        ("3d-token", "_3d_token"),
        ("---", "SECRET"),
    ],
)
def test_a_secret_in_a_vault_is_a_variable_under_its_own_name(secret: str, env: str) -> None:
    assert env_name_for_secret(secret) == env


def test_every_secret_takes_its_own_name_but_a_rename_wins() -> None:
    found = every_secret(["SqlPassword", "api-key", "Sql--Password"], {"CRM_KEY": "api-key"})
    assert found == {"SqlPassword": "SqlPassword", "Sql__Password": "Sql--Password", "CRM_KEY": "api-key"}


@pytest.mark.parametrize("headers", [AUTH, AGENT], ids=["user", "agent"])
def test_a_vault_is_added_its_secrets_listed_by_name_and_mapped(
    client: TestClient, headers: dict[str, str]
) -> None:
    draft = {"name": "Team vault", "kind": "vault", "template": "azure_key_vault", "code": MADE_UP_VAULT}
    draft |= {"variable": "get"}
    listed = client.post("/connections/vaults/secrets", json=draft, headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json() == {
        "names": [
            {"secret": "3d-token", "env": "_3d_token"},
            {"secret": "api-key", "env": "api_key"},
            {"secret": "warehouse-password", "env": "warehouse_password"},
        ]
    }
    assert "made-up" not in listed.text  # names only: never a value
    # A vault whose code cannot list: the user types the names.
    plain = draft | {"code": "def get(name):\n    return 'made-up-not-real'"}
    assert client.post("/connections/vaults/secrets", json=plain, headers=headers).json() == {"names": None}
    # Saved with the secrets ticked: a connection like any other, listed with its entries.
    mapping = [{"env": "WAREHOUSE_PASSWORD", "secret": "warehouse-password"}]
    saved = client.post("/connections", json=draft | {"vault_mapping": mapping}, headers=headers)
    assert saved.status_code == 200, saved.text
    [listed_vault] = client.get("/connections", headers=headers).json()["connections"]
    assert listed_vault["connection"] == "vault" and listed_vault["entries"] == mapping
    assert listed_vault["code_name"] is None  # no variable in the Workbench: its secrets are env vars
    blades = {b["name"]: b["connection"] for b in client.get("/blades", headers=headers).json()["blades"]}
    assert blades == {"Team vault": "vault"}  # marked a connection on the blades list, as files are
    [vault] = client.get("/connections/vaults", headers=headers).json()["vaults"]
    assert vault["name"] == "Team vault" and vault["type"] == "Azure Key Vault"
    assert vault["entries"] == mapping
    form = client.get("/connections/Team%20vault", headers=headers).json()
    assert form["connection"] == "vault" and form["vault_mapping"] == mapping
    # Test reads it: the variables' names come back, never their values.
    tested = client.post("/blades/Team%20vault/test", json={}, headers=headers)
    assert tested.status_code == 200, tested.text
    assert tested.json()["variables"] == ["WAREHOUSE_PASSWORD"] and "made-up" not in tested.text
    again = client.post("/connections/vaults/secrets", json={"name": "Team vault"}, headers=headers)
    assert len(again.json()["names"]) == 3
    # A vault with nothing mapped is refused, plainly.
    empty = client.post("/connections", json=draft | {"name": "Empty", "vault_mapping": []}, headers=headers)
    assert empty.status_code == 400 and "at least one secret" in empty.text


def test_a_vault_may_load_every_secret_under_its_own_name(client: TestClient) -> None:
    vault: dict[str, Any] = {"name": "Team vault", "kind": "vault", "template": "azure_key_vault"}
    vault |= {"variable": "get"}
    vault |= {"code": MADE_UP_VAULT, "vault_all": True, "vault_mapping": []}  # nothing to tick
    saved = client.post("/connections", json=vault, headers=AGENT)  # the agent may (the golden rule)
    assert saved.status_code == 200, saved.text
    [listed] = client.get("/connections", headers=AUTH).json()["connections"]
    assert listed["every"] is True and listed["entries"] == []
    tested = client.post("/blades/Team%20vault/test", json={}, headers=AUTH).json()
    assert tested["variables"] == ["_3d_token", "api_key", "warehouse_password"]
    # A rename is the only entry kept; the rest take their own names each time.
    renamed = vault | {"vault_mapping": [{"env": "WAREHOUSE_PASSWORD", "secret": "warehouse-password"}]}
    assert client.put("/connections/Team%20vault", json=renamed, headers=AUTH).status_code == 200
    tested = client.post("/blades/Team%20vault/test", json={}, headers=AUTH).json()
    assert tested["variables"] == ["WAREHOUSE_PASSWORD", "_3d_token", "api_key"]
    # A password pointed at it uses the secret's own name, and the vault is left as it was.
    code = 'import psycopg\nconn = psycopg.connect(host="h", password=secret("password"))'
    body = {"code": code, "secret": "password", "from": "vault", "vault": "Team vault"}
    pointed = client.post("/connections/source", json=body | {"vault_secret": "api-key"}, headers=AUTH)
    assert 'secret("api_key")' in pointed.json()["code"]
    assert client.get("/connections/Team%20vault", headers=AUTH).json()["vault_all"] is True
    # Code with no names() cannot load every secret: Test says so plainly.
    plain = vault | {"name": "Plain", "code": "def get(name):\n    return 'made-up'\n"}
    assert client.post("/connections", json=plain, headers=AUTH).status_code == 200
    failed = client.post("/blades/Plain/test", json={}, headers=AUTH)
    assert failed.status_code == 422 and "no names()" in failed.text


def test_trino_links_a_pem_over_https_with_a_password() -> None:
    from swissarmybench.domain.blades import detect_settings, read_code
    from swissarmybench.server.blade_templates import TEMPLATES

    code = next(t for t in TEMPLATES if t.id == "trino").code
    found = {s.name: s for s in detect_settings(code)}
    names = {"user", "server", "port", "catalog", "scheme", "certificate file", "trust server certificate"}
    assert set(found) == names
    assert found["trust server certificate"].value is False  # checked: the certificate is not checked
    assert found["scheme"].value == "https" and found["certificate file"].value == ""
    assert picker(found["certificate file"].to_json(), "trino") == "file"  # Browse… offers .pem files
    assert read_code(code).secrets == ["password"]  # the Password box: keyring, variable or vault
    # The .pem wins even where REQUESTS_CA_BUNDLE names another bundle (requests prefers that otherwise).
    assert "session.trust_env = False" in code and "http_session=session" in code


@pytest.mark.parametrize(
    ("code", "key"),
    [
        (
            'conn = psycopg.connect(host="h", sslrootcert=r"C:\\certs\\ca.pem")',
            "sslrootcert",
        ),
        ('conn = pymysql.connect(host="h", ssl_ca="/etc/ssl/company-ca.pem")', "ssl_ca"),
        ('conn = trino.dbapi.connect(host="h", verify="/etc/ssl/company-ca.pem")', "verify"),
    ],
)
def test_a_certificate_file_is_a_field_with_a_file_picker(code: str, key: str) -> None:
    from swissarmybench.domain.blades import detect_settings

    [cert] = [s for s in detect_settings(code) if s.key == key]
    assert cert.name == "certificate file" and picker(cert.to_json(), None) == "file"


def test_trust_server_certificate_is_a_checkbox_in_code_and_connection_strings() -> None:
    from swissarmybench.domain.blades import apply_settings, detect_settings

    odbc = 'conn = pyodbc.connect("Server=s;Encrypt=yes;TrustServerCertificate=no;")'
    found = {s.name: s for s in detect_settings(odbc)}
    assert found["trust server certificate"].to_json()["type"] == "flag"
    turned = apply_settings(odbc, {found["trust server certificate"].id: "yes"})
    assert "TrustServerCertificate=yes;" in turned
    python = "trust_server_certificate = False\n"
    [flag] = detect_settings(python)
    assert flag.name == "trust server certificate" and flag.value is False
    assert apply_settings(python, {flag.id: "yes"}).startswith("trust_server_certificate = True")
    # Any other True/False stays out of the form: only known on/off settings are fields.
    assert detect_settings("debug = True\nfast = False\n") == []


@pytest.mark.parametrize("template", ["sqlserver", "azuresql"])
def test_sql_server_and_azure_sql_sign_in_every_way(template: str) -> None:
    from swissarmybench.domain.blades import detect_settings, read_code
    from swissarmybench.server.blade_templates import TEMPLATES

    starter = next(t for t in TEMPLATES if t.id == template)
    ways = {label: (mark, code) for label, mark, code in starter.sign_ins}
    assert starter.code == starter.sign_ins[0][2]  # the first way is the starter's own code
    assert len(ways) == (9 if template == "sqlserver" else 8)  # multi-factor sign-in since 2026-11-20
    assert "User name and password (SQL login)" in ways and any("managed identity" in w for w in ways)
    for label, (mark, code) in ways.items():
        assert mark in code and sum(mark in other for _, other in ways.values()) == 1  # tells them apart
        names = {s.name for s in detect_settings(code)}
        assert {"server", "database", "trust server certificate", "encryption"} <= names, label
        assert "driver" not in names, label  # mssql-python only: no ODBC driver to choose
        passwords = read_code(code).secrets
        wanted = ["password"] if "password" in label else ["client secret"] if "secret" in label else []
        assert passwords == wanted


def test_the_form_offers_the_ways_to_sign_in_new_and_saved(client: TestClient) -> None:
    types = {t["id"]: t for t in client.get("/connections/types", headers=AUTH).json()["types"]}
    # The first: one that runs on a Function App or a hosted Streamlit app as well as here (2026-11-17).
    assert types["sqlserver"]["sign_ins"][0]["label"] == "User name and password (SQL login)"
    assert (
        types["azuresql"]["sign_ins"][0]["label"]
        == "Microsoft Entra: app registration, its secret from a key vault"
    )
    assert types["postgres"]["sign_ins"] == []
    mfa = next(w for w in types["azuresql"]["sign_ins"] if "as you" in w["label"])
    body = {
        "name": "Sales",
        "kind": "sql",
        "template": "azuresql",
        "dialect": "sqlserver",
        "code": mfa["code"],
    }
    assert client.post("/connections", json=body, headers=AUTH).status_code == 200
    saved = client.get("/connections/Sales", headers=AUTH).json()
    assert len(saved["sign_ins"]) == 8 and mfa["mark"] in saved["code"]


def test_a_sign_in_that_opens_a_window_is_told_apart() -> None:
    from swissarmybench.domain.connections import signs_in_interactively

    assert signs_in_interactively('"Authentication=ActiveDirectoryInteractive;"')
    assert signs_in_interactively('snowflake.connector.connect(authenticator="externalbrowser")')
    assert not signs_in_interactively('"Trusted_Connection=yes;"')
    assert not signs_in_interactively('"Authentication=ActiveDirectoryIntegrated;"')  # Windows: no window


def _wait_for(client: TestClient, name: str, state: str | None, loaded: bool) -> dict[str, Any]:
    """The connection once its catalog is loaded (or in the state asked), within a minute."""
    import time

    deadline = time.monotonic() + 60
    while True:
        listed = {c["name"]: c for c in client.get("/connections", headers=AUTH).json()["connections"]}
        found: dict[str, Any] = listed[name]
        catalog_state = (found["catalog_state"] or {}).get("state")
        if found["catalog_loaded"] == loaded and catalog_state == state:
            return found
        assert time.monotonic() < deadline, found
        time.sleep(0.2)


def csv_with_catalog(client: TestClient, path: Path, name: str, comment: str = "") -> dict[str, Any]:
    kind = next(t for t in client.get("/connections/types", headers=AUTH).json()["types"] if t["id"] == "csv")
    return csv_connection(path, name) | {
        "catalog": kind["catalog"],
        "code": f"{comment}\n" + csv_connection(path, name)["code"],
    }


def test_catalogs_never_load_at_start_and_a_failure_is_remembered(tmp_path: Path) -> None:
    """The owner, 2026-12-01 ("our catalog builder is what's killing the projects when I open"): a connection
    saved loads its catalog (the user is there); the app's start reads no source, only the library's known
    names; a failed load is kept with its sentence and Retry, and not tried again by itself; a sign-in with a
    window never starts by itself."""
    import time

    from tests.conftest import make_client

    (tmp_path / "orders.csv").write_text("order_id,region,amount\n1,North,10.5\n", encoding="utf-8")
    with make_client(tmp_path, auto_load_catalogs=True) as client:
        saved = client.post(
            "/connections", json=csv_with_catalog(client, tmp_path / "orders.csv", "Orders"), headers=AUTH
        )
        assert saved.status_code == 200, saved.text
        _wait_for(client, "Orders", None, True)
        assert [c["name"] for c in client.get("/catalogs", headers=AUTH).json()["catalogs"]] == ["Orders"]
        mfa = csv_with_catalog(
            client, tmp_path / "orders.csv", "Entra", "# Authentication=ActiveDirectoryInteractive"
        )
        gone = csv_with_catalog(client, tmp_path / "gone.csv", "Gone")
    with make_client(tmp_path) as client:  # loading off: saved, not loaded
        for body in (mfa, gone):
            assert client.post("/connections", json=body, headers=AUTH).status_code == 200
    with make_client(tmp_path, auto_load_catalogs=True, catalogs_start_wait_seconds=0.3) as client:
        # Start-up: the names the library knows (the shared catalog), no source read; the rest untouched.
        known = _wait_for(client, "Orders", None, True)
        listed = client.get("/catalogs", headers=AUTH).json()["catalogs"]
        assert [(c["name"], c.get("known")) for c in listed] == [("Orders", "shared")], known
        time.sleep(0.5)
        for name in ("Gone", "Entra"):
            assert _wait_for(client, name, None, False)["catalog_loaded"] is False  # never tried
        # Asked: Gone fails, its sentence kept with Retry, and the next open does not try it again.
        assert client.post("/connections/Gone/catalog", headers=AUTH).status_code == 200
        failed = _wait_for(client, "Gone", "failed", False)
        assert "gone.csv" in failed["catalog_state"]["error"] and failed["catalog_state"]["retry"]
        # First use by the agent: the window's sign-in is asked for, so it loads.
        asked = client.post("/connections/Entra/catalog", headers=AGENT)
        assert asked.status_code == 200 and asked.json()["state"] in ("loading", "loaded")
        _wait_for(client, "Entra", None, True)
        assert client.post("/connections/Nope/catalog", headers=AUTH).status_code == 404


def test_a_catalog_taken_away_is_not_brought_back_by_start_ups_known_names(tmp_path: Path) -> None:
    """The sweep, 2026-11-22: start-up brought back a catalog the user had just removed. Start-up now puts
    only the library's known names in; one taken away this session stays away until Load."""
    import time

    from tests.conftest import make_client

    (tmp_path / "orders.csv").write_text("order_id,region\n1,North\n", encoding="utf-8")
    with make_client(tmp_path, auto_load_catalogs=True) as client:
        body = csv_with_catalog(client, tmp_path / "orders.csv", "Orders")
        assert client.post("/connections", json=body, headers=AUTH).status_code == 200
        _wait_for(client, "Orders", None, True)  # listed once: the library knows its names now
    with make_client(tmp_path, auto_load_catalogs=True, catalogs_start_wait_seconds=1.5) as client:
        # Before start-up's known names: the user loads it and takes it away again.
        assert client.post("/connections/Orders/catalog", headers=AUTH).status_code == 200
        _wait_for(client, "Orders", None, True)
        assert client.delete("/catalogs/Orders", headers=AUTH).status_code == 200
        time.sleep(2.5)  # start-up's known names have been put in by now
        assert _wait_for(client, "Orders", None, False)["catalog_loaded"] is False
        # Load still brings it.
        assert client.post("/connections/Orders/catalog", headers=AUTH).status_code == 200
        _wait_for(client, "Orders", None, True)


def test_a_form_not_named_yet_can_be_tested(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "orders.csv").write_text("order_id\n1\n", encoding="utf-8")
    draft = csv_connection(tmp_path / "orders.csv") | {"name": ""}
    tested = client.post("/connections/test", json=draft, headers=AUTH)
    assert tested.status_code == 200, tested.text  # once: "Blade name '' is not allowed"
    assert "blade" not in tested.text.lower()


def sqlite_connection(path: Path, row_limit: int | None = None) -> dict[str, Any]:
    code = (
        "import sqlite3\nfrom pathlib import Path\n\n"
        f'path = Path(r"{path}")\n'
        'conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)\n'
    )
    return {"name": "Shop", "kind": "sql", "template": "sqlite", "dialect": "sqlite", "code": code} | (
        {"row_limit": row_limit} if row_limit is not None else {}
    )


def test_a_database_table_opens_as_a_grid_its_first_rows_then_all(client: TestClient, tmp_path: Path) -> None:
    database = tmp_path / "shop.sqlite"
    with sqlite3.connect(database) as made_up:
        made_up.execute("CREATE TABLE orders (order_id INTEGER, region TEXT, ordered DATE)")
        made_up.executemany(
            "INSERT INTO orders VALUES (?, ?, ?)",
            [(i, "North", "2026-01-0" + str(i % 9 + 1)) for i in range(30)],
        )
    assert client.post("/connections", json=sqlite_connection(database, 10), headers=AUTH).status_code == 200
    assert client.get("/connections/Shop", headers=AUTH).json()["code"]  # saved, Rows to open 10
    opened = client.post("/connections/Shop/open", json={"table": "orders"}, headers=AGENT)  # the agent too
    assert opened.status_code == 200, opened.text
    assert opened.json()["shown"] == 10 and opened.json()["total"] == 30
    grid = client.get(f"/grids/{opened.json()['grid']}", headers=AUTH).json()
    assert grid["row_count"] == 10
    assert grid["opened"] == {
        "connection": "Shop", "database": "", "schema": "", "table": "orders", "shown": 10, "total": 30,
    }  # fmt: skip
    # Load all rows: the same table again, whole; the grid no longer says it was cut short.
    every = client.post("/connections/Shop/open", json={"table": "orders", "all": True}, headers=AUTH)
    grid = client.get(f"/grids/{every.json()['grid']}", headers=AUTH).json()
    assert grid["row_count"] == 30 and grid["opened"] is None and grid["dataset"] == "orders"
    preview = client.post("/connections/Shop/preview", json={"table": "orders"}, headers=AUTH).json()
    assert preview["columns"] == ["order_id", "region", "ordered"] and len(preview["rows"]) == 30
    assert client.post("/connections/Shop/open", json={}, headers=AUTH).status_code == 400  # name it


def test_load_all_rows_on_the_connection_opens_every_table_whole(client: TestClient, tmp_path: Path) -> None:
    """The owner (2026-11-16): "a box on the connection to load all rows": Rows to open 0 is every row."""
    database = tmp_path / "shop.sqlite"
    with sqlite3.connect(database) as made_up:
        made_up.execute("CREATE TABLE pears (pear_id INTEGER)")
        made_up.executemany("INSERT INTO pears VALUES (?)", [(i,) for i in range(10_250)])
    assert client.post("/connections", json=sqlite_connection(database, 0), headers=AUTH).status_code == 200
    opened = client.post("/connections/Shop/open", json={"table": "pears"}, headers=AUTH)
    assert opened.status_code == 200, opened.text
    grid = client.get(f"/grids/{opened.json()['grid']}", headers=AUTH).json()
    assert grid["row_count"] == 10_250 and grid["opened"] is None  # past the 10,000 default, not cut
    assert client.get("/connections/Shop", headers=AUTH).json()["row_limit"] == 0  # kept
    bad = client.post(
        "/connections", json=sqlite_connection(database, 60_000_000) | {"name": "Bad"}, headers=AUTH
    )
    assert bad.status_code == 400 and "0 for every row" in bad.text


def test_a_table_open_from_elsewhere_is_not_replaced_by_one_of_the_same_name() -> None:
    """The test bed's use case 6: customers from PostgreSQL, then customers from MariaDB. The second
    took the first one's name and replaced its rows under its grid without a word."""
    assert table_grid_name("customers", "Warehouse", None) == "customers"  # none open
    assert table_grid_name("customers", "Warehouse", "Warehouse") == "customers"  # its own: again
    assert table_grid_name("customers", "Warehouse", "Shop") == "Warehouse_customers"
    assert table_grid_name("customers", "Warehouse", "") == "Warehouse_customers"  # a file, Python
    assert table_grid_name("Date", "Finance", "Finance/Sales model") == "Date"  # the same workspace
    assert table_grid_name("orders", "Order book", "Shop") == "Order_book_orders"


def test_a_same_named_table_from_another_connection_opens_beside_the_first(
    client: TestClient, tmp_path: Path
) -> None:
    for name in ("shop", "warehouse"):
        with sqlite3.connect(tmp_path / f"{name}.sqlite") as made_up:
            made_up.execute("CREATE TABLE customers (customer_id INTEGER, town TEXT)")
            made_up.execute("INSERT INTO customers VALUES (1, ?)", (f"{name} town",))
            invoices = "Invoices" if name == "warehouse" else "invoices"
            made_up.execute(f"CREATE TABLE {invoices} (n INTEGER)")
            made_up.execute(f"INSERT INTO {invoices} VALUES (1)")  # noqa: S608 (a made-up table name)
    shop = sqlite_connection(tmp_path / "shop.sqlite")
    warehouse = sqlite_connection(tmp_path / "warehouse.sqlite") | {"name": "Warehouse"}
    for body in (shop, warehouse):
        assert client.post("/connections", json=body, headers=AUTH).status_code == 200
    first = client.post("/connections/Shop/open", json={"table": "customers"}, headers=AUTH).json()
    second = client.post("/connections/Warehouse/open", json={"table": "customers"}, headers=AGENT).json()
    again = client.post("/connections/Warehouse/open", json={"table": "customers"}, headers=AUTH).json()
    assert (first["dataset"], second["dataset"], again["dataset"]) == (
        "customers",
        "Warehouse_customers",
        "Warehouse_customers",
    )
    rows = client.get(f"/grids/{first['grid']}/rows?start=0&end=5", headers=AUTH).json()
    assert "shop town" in str(rows)  # the first grid still shows its own rows
    # Names that differ only in case are one table to DuckDB: Invoices (a Power BI dataset's, in the
    # test bed) and invoices (PostgreSQL's) once refused the second.
    upper = client.post("/connections/Warehouse/open", json={"table": "Invoices"}, headers=AUTH).json()
    lower = client.post("/connections/Shop/open", json={"table": "invoices"}, headers=AUTH)
    assert lower.status_code == 200, lower.text
    assert (upper["dataset"], lower.json()["dataset"]) == ("Invoices", "Shop_invoices")


def test_a_file_connection_and_a_folders_file_open_as_grids(client: TestClient, tmp_path: Path) -> None:
    folder = tmp_path / "exports"
    folder.mkdir()
    (folder / "orders.csv").write_text("order_id,amount\n1,10.5\n2,7\n", encoding="utf-8")
    (folder / "returns.csv").write_text("order_id\n2\n", encoding="utf-8")
    assert (
        client.post("/connections", json=csv_connection(folder / "orders.csv"), headers=AUTH).status_code
        == 200
    )
    one = client.post("/connections/Orders%20file/open", json={}, headers=AUTH)
    assert one.status_code == 200, one.text
    assert one.json()["dataset"] == "Orders_file"
    exports = {"name": "Exports", "kind": "other", "template": "folder"}
    exports["code"] = f'from pathlib import Path\nfolder = Path(r"{folder}")'
    assert client.post("/connections", json=exports, headers=AUTH).status_code == 200
    returns = client.post("/connections/Exports/open", json={"table": "returns.csv"}, headers=AUTH)
    assert returns.json()["dataset"] == "returns"
    peek = client.post("/connections/Exports/preview", json={"table": "orders.csv"}, headers=AUTH).json()
    assert peek == {"columns": ["order_id", "amount"], "rows": [[1, 10.5], [2, 7.0]]}
    bad = client.post("/connections/Exports/open", json={"table": "../secrets.csv"}, headers=AUTH)
    assert bad.status_code == 400


def test_a_file_connections_file_opens_through_the_adapter_with_duckdbs_types(
    client: TestClient, tmp_path: Path
) -> None:
    """Phase 4 (the owner, 2026-11-22): a file connection's Open as grid is the adapter's Files read, so its
    types are DuckDB's (its sniffer finds the semicolons; a date is a DATE, as DuckDB SQL over the file
    reads it), and a Reload reads it the same way again; Open file of the same file keeps the app's loader."""
    file = tmp_path / "orders.csv"
    file.write_text("order_id;placed;amount\n1;2026-01-03;10.5\n2;2026-01-04;7\n", encoding="utf-8")
    assert client.post("/connections", json=csv_connection(file), headers=AUTH).status_code == 200
    opened = client.post("/connections/Orders%20file/open", json={}, headers=AUTH)
    assert opened.status_code == 200, opened.text
    grid = opened.json()["grid"]

    def typed() -> dict[str, str]:
        found = client.get(f"/grids/{grid}", headers=AUTH).json()["columns"]
        return {str(c["name"]): str(c["type"]) for c in found}

    assert typed() == {"order_id": "BIGINT", "placed": "DATE", "amount": "DOUBLE"}
    file.write_text("order_id;placed;amount\n1;2026-01-03;10.5\n", encoding="utf-8")
    again = client.post("/datasets/Orders_file/reload", json={}, headers=AUTH)
    assert again.status_code == 200, again.text
    assert client.get("/datasets", headers=AUTH).json()["datasets"][0]["rows"] == 1
    assert typed()["placed"] == "DATE"  # read again through the adapter


# ===== a file connection: named after its file, and Test shows what is in it =====


def test_a_file_connection_takes_its_name_from_its_file() -> None:
    assert name_from_path(r"C:\data\Orders 2026.csv") == "Orders 2026"
    assert name_from_path("/home/me/sales.q1.parquet") == "sales.q1"
    assert name_from_path("/home/me/exports/") == "exports"  # a folder: its own name
    assert name_from_path("") == "" and name_from_path("   ") == ""
    assert len(name_from_path("/x/" + "a" * 200 + ".csv")) == 64  # a connection's name is 64 at most


def test_testing_a_file_connection_shows_its_columns_and_first_rows(
    client: TestClient, tmp_path: Path
) -> None:
    lines = ["order_id,region,amount"] + [
        f"{i},{'North' if i % 2 else 'South'},{i * 1.5}" for i in range(1, 41)
    ]
    (tmp_path / "orders.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    draft = csv_connection(tmp_path / "orders.csv") | {"name": ""}
    tested = client.post("/connections/test", json=draft, headers=AGENT)
    assert tested.status_code == 200, tested.text
    answer = tested.json()
    # No name typed: the file's own, given back so the form can show it.
    assert answer["name"] == "orders"
    assert answer["preview"]["columns"] == ["order_id", "region", "amount"]
    assert answer["preview"]["rows"][0] == [1, "North", 1.5] and len(answer["preview"]["rows"]) == 20
    # A typed name is kept; a folder has no one table to show.
    named = client.post("/connections/test", json=draft | {"name": "Sales"}, headers=AUTH).json()
    assert "name" not in named and named["preview"]["columns"][0] == "order_id"
    folder = client.post("/connections/test", json=csv_connection(tmp_path) | {"name": ""}, headers=AUTH)
    assert folder.status_code == 200 and "preview" not in folder.json()
    assert client.get("/connections", headers=AUTH).json()["connections"] == []  # nothing was saved


def test_a_file_that_cannot_be_read_still_passes_its_test_and_says_why_there_is_no_preview(
    client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "broken.parquet").write_text("this is not parquet", encoding="utf-8")
    draft = csv_connection(tmp_path / "broken.parquet") | {"template": "parquet", "name": ""}
    tested = client.post("/connections/test", json=draft, headers=AUTH)
    assert tested.status_code == 200, tested.text
    assert tested.json()["found"].startswith("a file of") and tested.json()["preview_error"]


# ===== a database form's order: where, who, then how it is secured =====


def test_every_database_form_has_one_order() -> None:
    # Trino's code names them user, certificate, trust, server, port, catalog, scheme.
    trino = ["user", "certificate file", "trust server certificate", "server", "port", "catalog", "scheme"]
    assert form_order(trino) == {
        "where": ["server", "port", "catalog", "scheme"],
        "who": ["user"],
        "security": ["certificate file", "trust server certificate"],
    }
    # SQL Server: the driver is not what people look for first; encrypt sits with the certificate.
    sqlserver = ["driver", "server", "database", "encrypt", "trust server certificate"]
    assert form_order(sqlserver) == {
        "where": ["server", "database", "driver"],
        "who": [],
        "security": ["encrypt", "trust server certificate"],
    }
    assert form_order(["database", "server", "port", "user"])["where"] == ["server", "port", "database"]
    # An account, a project or a data source stands where the server does; unknown settings keep
    # the order of the code, after the database.
    assert form_order(["account", "user", "warehouse", "database"]) == {
        "where": ["account", "database", "warehouse"],
        "who": ["user"],
        "security": [],
    }
    assert form_order(["User", "Data Source"])["where"] == ["Data Source"]  # whatever the letters' case


def test_the_forms_carry_their_order(client: TestClient) -> None:
    types = {t["id"]: t for t in client.get("/connections/types", headers=AUTH).json()["types"]}
    assert types["trino"]["field_order"] == {
        "where": ["server", "port", "catalog", "scheme"],
        "who": ["user"],
        "security": ["certificate file", "trust server certificate"],
    }
    for kind in ("postgres", "mysql", "vertica"):
        assert types[kind]["field_order"]["where"][:3] == ["server", "port", "database"], kind
        assert types[kind]["field_order"]["who"] == ["user"], kind
    # The rule itself goes with every form, for fields that come later (another way to sign in).
    assert types["sqlserver"]["field_places"]["user"] == {"part": "who", "rank": 0}
    assert types["sqlserver"]["field_places"]["certificate file"] == {"part": "security", "rank": 1}


def test_a_file_connections_file_in_a_project_is_read_again_through_its_connection(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test app one (BI review, 2026-11-22): a folder connection's file opened as a grid was saved in
    .sab/project.json as this disk's path, the connection (and the ${NAME} its path came from) lost. Now
    it is saved as the connection's table and read again through it: a folder that moved is followed."""
    first, moved = tmp_path / "first", tmp_path / "moved"
    for folder, rows in ((first, "order_id\n1\n2\n"), (moved, "order_id\n1\n2\n3\n")):
        folder.mkdir()
        (folder / "orders.csv").write_text(rows, encoding="utf-8")
    monkeypatch.setenv("SHOP_EXPORTS", str(first))
    exports = {"name": "Exports", "kind": "other", "template": "folder"}
    exports["code"] = 'import os\nfrom pathlib import Path\nfolder = Path(os.environ["SHOP_EXPORTS"])'
    assert client.post("/connections", json=exports, headers=AUTH).status_code == 200
    project = tmp_path / "shop"
    assert client.post("/project/new", json={"path": str(project)}, headers=AUTH).status_code == 200
    opened = client.post("/connections/Exports/open", json={"table": "orders.csv"}, headers=AUTH)
    assert opened.status_code == 200, opened.text
    assert client.post("/project/save", json={}, headers=AUTH).status_code == 200
    saved = json.loads((project / ".sab" / "project.json").read_text(encoding="utf-8"))
    (table,) = [t for t in saved["tables"] if t["name"] == "orders"]
    assert table["source"] == {
        "kind": "connection", "connection": "Exports", "database": "", "schema": "",
        "table": "orders.csv", "whole": True,
    }  # fmt: skip
    assert str(first) not in json.dumps(saved)  # no path of this disk
    assert client.post("/project/close", json={"discard": True}, headers=AUTH).status_code == 200
    monkeypatch.setenv("SHOP_EXPORTS", str(moved))
    again = client.post("/project/open", json={"path": str(project), "wait": True}, headers=AUTH)
    assert again.status_code == 200, again.text
    assert not again.json()["project"]["problems"]
    listed = {d["name"]: d for d in client.get("/datasets", headers=AUTH).json()["datasets"]}
    assert listed["orders"]["rows"] == 3  # read through the connection, from where it points now
