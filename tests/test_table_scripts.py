"""Every table has a script, and a file opened as a table is asked once (the owner, 2026-12-03: "every
table should have a sql script of some kind to attach to even if that is a select * from" / "ask the user if
they want to import the data or save as a live connection to the file"): the rules, then the server."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pytest
from starlette.testclient import TestClient

from swissarmybench.domain import table_scripts as rules
from swissarmybench.domain.table_cells import Origin
from tests.conftest import AGENT, AUTH, push

ORDERS = pa.table({"order_id": [1, 2, 3], "amount": [10.0, 20.0, 5.0]})


# ===== the rules =====


def test_the_mode_is_live_unless_import_is_asked() -> None:
    assert rules.mode_of(None) == rules.mode_of("") == "live"
    assert rules.mode_of(" Import ") == "import"
    with pytest.raises(ValueError, match="live"):
        rules.mode_of("copy")


def test_a_file_tables_script_points_at_the_file() -> None:
    origin = Origin("file", path="C:/data/orders.csv")
    text = rules.script_for("orders", origin, None)
    assert text.splitlines()[-1] == "SELECT * FROM 'C:/data/orders.csv'"
    # Inside the open project: relative to it. A workbook's sheet after #.
    inside = Origin("file", path="/work/shop/data/book.xlsx", sheet="Q1")
    assert (
        rules.script_for("book", inside, "/work/shop").splitlines()[-1] == "SELECT * FROM 'data/book.xlsx#Q1'"
    )
    assert rules.only_file(rules.script_for("book", inside, "/work/shop")) == rules.Pointer(
        "data/book.xlsx", "Q1"
    )


def test_any_other_tables_script_shows_it_as_it_is() -> None:
    text = rules.script_for("orders", Origin("python"), None)
    assert "pushed from Python" in text
    assert rules.reads_only(text, "orders")
    assert rules.script_for("odd name", None, None).splitlines()[-1] == 'SELECT * FROM "odd name"'
    assert not rules.reads_only("SELECT * FROM orders WHERE amount > 1", "orders")
    assert not rules.reads_only("SELECT * FROM customers", "orders")


def test_the_files_a_query_names_are_read_under_aliases() -> None:
    sql = (
        "SELECT o.*, c.name FROM 'data/o.csv' o JOIN 'c.parquet' c ON o.id = c.id "
        "JOIN 'data/o.csv' x USING (id)"
    )
    found = rules.file_names(sql)
    assert found == [rules.Pointer("data/o.csv"), rules.Pointer("c.parquet")]
    assert rules.with_aliases(sql, found) == (
        "SELECT o.*, c.name FROM sab_file_1 o JOIN sab_file_2 c ON o.id = c.id JOIN sab_file_1 x USING (id)"
    )
    # A quoted value that is not a data file is left alone.
    assert rules.file_names("SELECT * FROM orders WHERE note = 'x.csv'") == []
    assert rules.only_file("SELECT * FROM 'a.csv' WHERE 1 = 1") is None


def test_paths_resolve_from_the_project_else_the_scripts_folder() -> None:
    assert rules.resolved("data/o.csv", "/work/shop", "/elsewhere") == "/work/shop/data/o.csv"
    assert rules.resolved("o.csv", None, "/scripts") == "/scripts/o.csv"
    assert rules.resolved("C:\\data\\o.csv", "/work/shop", None) == "C:\\data\\o.csv"
    assert rules.written("/work/shop/data/o.csv", "/work/shop") == "data/o.csv"
    assert rules.written("/other/o.csv", "/work/shop") == "/other/o.csv"
    assert rules.imported_path("/work/shop", "orders", "C:/x/Orders.CSV") == "/work/shop/data/orders.csv"
    assert rules.imported_path("/work/shop", "pasted", "") == "/work/shop/data/pasted.csv"
    assert rules.folder_of("/work/shop/scripts/o.sql") == "/work/shop/scripts"
    assert rules.folder_of("C:\\shop\\o.sql") == "C:\\shop"
    assert rules.folder_of("o.sql") is None and rules.folder_of(None) is None


# ===== the server =====


def test_a_pushed_tables_script_shows_it_and_runs_without_a_copy(client: TestClient) -> None:
    push(client, "orders", ORDERS)
    made = client.post("/scripts/sql/for-table", json={"table": "orders"}, headers=AGENT)
    assert (made.status_code, made.json()["made"]) == (200, True), made.text
    path = Path(made.json()["path"])
    assert path.name == "orders.sql"
    ran = client.post("/scripts/sql/run", json={"path": str(path)}, headers=AUTH)
    assert ran.status_code == 200, ran.text
    assert (ran.json()["table"], ran.json()["rows"]) == ("orders", 3)
    # Asked again: the same file, never written over.
    path.write_text("-- mine\nSELECT * FROM orders\n")
    again = client.post("/scripts/sql/for-table", json={"table": "orders"}, headers=AUTH).json()
    assert (again["made"], path.read_text()) == (False, "-- mine\nSELECT * FROM orders\n")


def test_a_file_tables_script_reads_the_file_again(client: TestClient, tmp_path: Path) -> None:
    data = tmp_path / "sales.csv"
    data.write_text("id,amount\n1,5\n2,6\n")
    opened = client.post("/datasets/sales/load", json={"path": str(data)}, headers=AUTH)
    assert opened.status_code == 200, opened.text
    made = client.post("/scripts/sql/for-table", json={"table": "sales"}, headers=AUTH).json()
    script = Path(made["path"])
    assert str(data) in script.read_text()
    data.write_text("id,amount\n1,5\n2,6\n3,7\n")
    ran = client.post("/scripts/sql/run", json={"path": str(script)}, headers=AUTH)
    assert (ran.status_code, ran.json()["rows"]) == (200, 3), ran.text


def test_a_query_names_a_file_and_the_app_reads_it(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "sales.csv").write_text("id,amount\n1,5\n2,6\n3,7\n")
    script = tmp_path / "big_sales.sql"
    script.write_text("SELECT * FROM 'sales.csv' WHERE amount > 5\n")
    ran = client.post("/scripts/sql/run", json={"path": str(script)}, headers=AUTH)
    assert ran.status_code == 200, ran.text
    assert (ran.json()["table"], ran.json()["rows"]) == ("big_sales", 2)


def test_the_file_that_made_a_table_is_its_script(client: TestClient, tmp_path: Path) -> None:
    push(client, "orders", ORDERS)
    script = tmp_path / "big.sql"
    script.write_text("SELECT * FROM orders WHERE amount > 6\n")
    assert client.post("/scripts/sql/run", json={"path": str(script)}, headers=AUTH).status_code == 200
    found = client.post("/scripts/sql/for-table", json={"table": "big"}, headers=AUTH).json()
    assert (Path(found["path"]), found["made"]) == (script, False)


def test_import_needs_a_project_and_copies_into_its_data_folder(client: TestClient, tmp_path: Path) -> None:
    data = tmp_path / "outside" / "visits.csv"
    data.parent.mkdir()
    data.write_text("id,place\n1,North\n2,South\n")
    body = {"path": str(data), "mode": "import"}
    refused = client.post("/datasets/visits/load", json=body, headers=AUTH)
    assert refused.status_code == 403 and "open a project" in refused.text
    assert client.post("/datasets/visits/load", json=body | {"mode": "nope"}, headers=AUTH).status_code == 403
    made = client.post("/project/new", json={"path": str(tmp_path / "garden")}, headers=AUTH)
    assert made.status_code == 200, made.text
    loaded = client.post("/datasets/visits/load", json=body, headers=AGENT)
    assert loaded.status_code == 200, loaded.text
    copy = tmp_path / "garden" / "data" / "visits.csv"
    assert copy.read_text() == data.read_text()
    script = client.post("/scripts/sql/for-table", json={"table": "visits"}, headers=AUTH).json()
    assert Path(script["path"]) == tmp_path / "garden" / "scripts" / "visits.sql"
    assert Path(script["path"]).read_text().splitlines()[-1] == "SELECT * FROM 'data/visits.csv'"
    # A second import never writes over the first copy.
    client.post("/datasets/visits2/load", json=body | {"path": str(data)}, headers=AUTH)
    assert (tmp_path / "garden" / "data" / "visits2.csv").exists()
    # A paste imported is the project's data/<name>.csv; a drop's bytes the same.
    pasted = client.post("/datasets/typed/paste?mode=import", content=b"a\tb\n1\t2\n", headers=AUTH)
    assert pasted.status_code == 200, pasted.text
    assert (tmp_path / "garden" / "data" / "typed.csv").read_text().splitlines()[0] == '"a","b"'
    dropped = client.post(
        "/datasets/drop1/drop?filename=d.csv&mode=import", content=b"x,y\n1,2\n", headers=AUTH
    )
    assert dropped.status_code == 200, dropped.text
    assert (tmp_path / "garden" / "data" / "drop1.csv").read_bytes() == b"x,y\n1,2\n"
