"""The query history through the app (services/query_history.py, server/routes_query_history.py): every query
run recorded, in the open project's .sab/queries/ (memory with none open), a table's query and how out of date
it is after the project opens again, Open as script, Diff, Copy, Run again. Made-up data only."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench.adapters.query_history import QueryFiles
from swissarmybench.domain import query_history as rules
from swissarmybench.services.query_history import QueryHistory, from_source
from tests.conftest import AGENT, AUTH, make_client
from tests.fake_keyring import memory_keyring
from tests.test_cli import Live, live  # noqa: F401 (the running server)
from tests.test_sab_projects import shop


@pytest.fixture(autouse=True)
def vault() -> Iterator[None]:
    with memory_keyring():
        yield


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def history(client: TestClient, **query: str) -> list[dict[str, Any]]:
    return list(ok(client.get("/queries/history", params=query, headers=AUTH))["entries"])


def made_up(tmp_path: Path) -> Path:
    csv = tmp_path / "orders.csv"
    csv.write_text("order_id,region,units\n1,North,3\n2,East,9\n3,South,5\n", encoding="utf-8")
    return csv


def project_with_a_sql_table(client: TestClient, tmp_path: Path) -> tuple[Path, Path]:
    folder = tmp_path / "sales"
    ok(client.post("/project/new", json={"path": str(folder)}, headers=AUTH))
    csv = made_up(folder)
    ok(client.post("/datasets/orders/load", json={"path": str(csv)}, headers=AUTH))
    script = folder / "scripts" / "north.sql"
    script.parent.mkdir()
    script.write_text("-- the north\nSELECT * FROM orders WHERE region = 'North'\n", encoding="utf-8")
    ok(client.post("/scripts/sql/run", json={"path": str(script)}, headers=AUTH))
    return folder, script


def test_a_sql_file_run_is_recorded_in_the_project_byte_stable(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        folder, script = project_with_a_sql_table(client, tmp_path)
        [entry] = history(client)
        assert entry["table"] == "north" and entry["rows"] == 1 and entry["language"] == "sql"
        assert entry["source"] == {"kind": "file", "path": "scripts/north.sql", "line": 2}
        assert entry["first_line"] == "SELECT * FROM orders WHERE region = 'North'"
        assert entry["script"] == rules.fingerprint(script.read_text(encoding="utf-8"))
        files = list((folder / ".sab" / "queries").glob("*.json"))
        assert len(files) == 1 and files[0].name.endswith(f"-{entry['id']}.json")
        text = files[0].read_text(encoding="utf-8")
        assert text == rules.text_of(rules.parse(text))
        assert "North,3" not in text  # never a row
        # Its failure is a run too, with the error's one sentence.
        failed = client.post(
            "/scripts/sql/run", json={"text": "SELECT nope FROM orders", "table": "x"}, headers=AUTH
        )
        assert failed.status_code == 400
        [bad] = history(client, filter="failed")
        assert bad["error"].startswith("Binder Error") and bad["table"] is None


def test_the_agents_query_and_a_connections_read_are_recorded(tmp_path: Path) -> None:
    database = tmp_path / "shop.sqlite"
    with sqlite3.connect(database) as made:
        made.execute("CREATE TABLE customers (customer_id INTEGER, city TEXT)")
        made.executemany("INSERT INTO customers VALUES (?, ?)", [(1, "Springfield"), (2, "Shelbyville")])
    with make_client(tmp_path) as client:
        grid = ok(client.post("/datasets/orders/load", json={"path": str(made_up(tmp_path))}, headers=AUTH))[
            "grid"
        ]
        ok(client.post(f"/grids/{grid}/sql", json={"sql": "SELECT count(*) FROM grid"}, headers=AGENT))
        ok(client.post("/connections", json=shop(database), headers=AUTH))
        ok(client.post("/connections/Shop/open", json={"table": "customers"}, headers=AUTH))
        agent = history(client, filter="agent")
        assert len(agent) == 1 and agent[0]["source"]["kind"] == "agent" and agent[0]["rows"] == 1
        read = [e for e in history(client) if e["source"]["kind"] == "read"]
        assert read and read[0]["connection"] == "Shop" and read[0]["table"] == "customers"
        assert history(client, connection="shop")[0]["table"] == "customers"
        # With no project open, the history is memory only: nothing written anywhere.
        assert ok(client.get("/queries/history", headers=AUTH))["kept_in"] == "memory"
        assert not list(tmp_path.rglob(".sab/queries"))


def test_a_connections_table_that_does_not_open_is_recorded_with_its_error(tmp_path: Path) -> None:
    database = tmp_path / "shop.sqlite"
    with sqlite3.connect(database) as made:
        made.execute("CREATE TABLE customers (customer_id INTEGER, city TEXT)")
    with make_client(tmp_path) as client:
        ok(client.post("/connections", json=shop(database), headers=AUTH))
        failed = client.post("/connections/Shop/open", json={"table": "no_such_table"}, headers=AUTH)
        assert failed.status_code >= 400
        [bad] = history(client, filter="failed")
        assert bad["source"]["kind"] == "read" and bad["connection"] == "Shop"
        assert bad["text"] == "[Shop].no_such_table" and bad["table"] is None and bad["error"]


def test_the_query_history_is_ignored_by_git(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        folder, _ = project_with_a_sql_table(client, tmp_path)
        ignored = (folder / ".sab" / ".gitignore").read_text(encoding="utf-8").splitlines()
        assert "queries/" in ignored and list((folder / ".sab" / "queries").glob("*.json"))


def test_a_power_query_run_is_recorded_as_m(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        ok(client.post("/datasets/orders/load", json={"path": str(made_up(tmp_path))}, headers=AUTH))
        pq = tmp_path / "big.pq"
        pq.write_text(
            "let\n    Source = orders,\n    Big = Table.SelectRows(Source, each [units] > 4)\nin\n    Big\n"
        )
        ok(client.post("/scripts/pq/run", json={"path": str(pq)}, headers=AUTH))
        [entry] = history(client, filter="made")
        assert entry["language"] == "m" and entry["table"] == "big" and "Table.SelectRows" in entry["text"]
        assert entry["source"]["kind"] == "file" and entry["source"]["line"] == 1


def test_a_reopened_table_shows_its_maker_its_time_and_what_changed(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        folder, script = project_with_a_sql_table(client, tmp_path)
        ok(client.post("/project/save", json={}, headers=AUTH))
        ok(client.post("/project/close", json={}, headers=AUTH))
        script.write_text("SELECT * FROM orders WHERE region = 'South'\n", encoding="utf-8")
        later = time.time() + 7200
        os.utime(folder / "orders.csv", (later, later))  # the source touched two hours after
        ok(client.post("/project/open", json={"path": str(folder), "wait": True}, headers=AUTH))
        said = ok(client.post("/queries/table/north/check", headers=AUTH))
        assert said["maker"] == "Made by north.sql, line 2 · read again as the project opened"
        words = [line["words"] for line in said["lines"]]
        assert words[0].startswith("Ran ") and words[0].endswith(" ago")
        assert words[1] == "north.sql changed since this ran"
        assert (
            words[2].startswith("The source has newer data (orders.csv changed")
            and "after this ran" in words[2]
        )
        assert said["stale"] is True
        assert "north" in ok(client.get("/queries/stale", headers=AUTH))["tables"]
        assert "SELECT" in said["formatted"] and said["runs"] == 2

        # Diff: the query as it ran beside the script now.
        diff = ok(client.get("/queries/history/diff", params={"a": said["entry"]["id"]}, headers=AUTH))
        assert "'North'" in diff["left"]["text"] and "'South'" in diff["right"]["text"]
        assert diff["right"]["label"] == "north.sql now, line 1" and diff["left"]["label"] == "As it ran"
        assert diff["left"]["when"] and diff["added"] >= 1 and diff["removed"] == 1
        # Two runs of the same table.
        first, second = sorted(history(client, table="north"), key=lambda e: e["ran_at"])
        both = ok(
            client.get("/queries/history/diff", params={"a": second["id"], "b": first["id"]}, headers=AUTH)
        )
        assert both["left"]["id"] == first["id"]
        # Copy: as written.
        assert ok(client.get(f"/queries/history/{first['id']}/copy", headers=AGENT))["text"].endswith(
            "'North'"
        )
        # Open as script: its file is there, at its line.
        opened = ok(client.post("/queries/history/script", json={"table": "north"}, headers=AUTH))
        assert (Path(opened["path"]), opened["line"], opened["made"]) == (script, 2, False)
        # Its file gone: a new scripts/north_2.sql? No: north.sql is free again, so north.sql made from it.
        script.unlink()
        made = ok(client.post("/queries/history/script", json={"table": "north"}, headers=AGENT))
        assert made["made"] is True and Path(made["path"]).name == "north.sql"
        assert "'North'" in Path(made["path"]).read_text(encoding="utf-8")


def test_run_again_keeps_the_tables_steps(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        ok(client.post("/datasets/orders/load", json={"path": str(made_up(tmp_path))}, headers=AUTH))
        built = ok(
            client.post(
                "/scripts/sql/run", json={"text": "SELECT * FROM orders", "table": "every"}, headers=AUTH
            )
        )
        step = {"kind": "sort", "params": {"keys": [["units", "desc"]]}}
        ok(client.post(f"/grids/{built['grid']}/steps", json={"steps": [step]}, headers=AUTH))
        again = ok(client.post("/queries/history/run", json={"table": "every"}, headers=AGENT))
        assert again["grid"] == built["grid"]
        assert [s["kind"] for s in ok(client.get(f"/grids/{built['grid']}", headers=AUTH))["steps"]] == [
            "sort"
        ]
        assert len(history(client, table="every")) == 2
        nothing = history(client)[0]
        refused = client.post("/queries/history/run", json={"id": "000000000000"}, headers=AUTH)
        assert refused.status_code == 404 and nothing


def test_two_computers_on_one_team_folder_see_each_others_runs(tmp_path: Path) -> None:
    project = tmp_path / "team" / "projects" / "sales"
    (project / ".sab").mkdir(parents=True)
    here = QueryHistory(QueryFiles(), lambda: str(project), now=lambda: 1_796_000_000.0)
    there = QueryHistory(QueryFiles(), lambda: str(project), now=lambda: 1_796_000_060.0)
    with from_source({"kind": "file", "path": str(project / "a.sql"), "line": 1}, "SELECT 1"):
        here.record("SELECT 1", table="a", rows=1)
    there.record("SELECT 2", who="agent", source={"kind": "agent"})
    assert [e.text for e in here.entries()] == ["SELECT 1", "SELECT 2"]
    assert [e.text for e in rules.newest_first(there.entries())] == ["SELECT 2", "SELECT 1"]
    assert here.entries()[0].source["path"] == "a.sql"  # relative to the project
    assert len(set((project / ".sab" / "queries").iterdir())) == 2
    # context.md's line for the table: names only, as code.
    assert here.made_words("a") == "made by `a.sql`, line 1; out of date: a.sql is gone"
    (project / "a.sql").write_text("SELECT 1", encoding="utf-8")
    assert here.made_words("a") == "made by `a.sql`, line 1"
    assert here.made_words("nothing") == ""


def test_a_kernels_sql_cell_is_recorded_with_its_document(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        said = ok(
            client.post(
                "/queries/history/ran",
                json={"text": "SELECT 42 AS answer", "language": "sql", "ms": 3, "rows": 1, "cell": 7},
                headers=AUTH,
            )
        )
        assert said["id"]
        [entry] = history(client)
        assert (
            entry["source"] == {"kind": "kernel"}
            and entry["rows"] == 1
            and entry["text"] == "SELECT 42 AS answer"
        )
        assert set(entry) >= {"text", "rows", "error", "ms"} and "answer" not in json.dumps(entry["source"])


def test_a_sql_cell_in_a_real_kernel_is_recorded(live: Live, tmp_path: Path) -> None:  # noqa: F811
    from tests.test_sql_sees_grids import lines

    kernel = live.user("POST", "/workbench/kernels", {"path": str(tmp_path / "report.ipynb")})["kernel"]
    try:
        body = {
            "kind": "sql",
            "code": "SELECT 6 * 7 AS answer",
            "cell": 7,
            "document": str(tmp_path / "report.ipynb"),
        }
        out = lines(live, f"/workbench/kernels/{kernel}/execute", body)
        assert out[-1]["done"]["ok"], out
        entry: dict[str, Any] = {}
        for _ in range(50):  # the kernel tells the app as the cell ends (a thread of its own)
            found = live.user("GET", "/queries/history")["entries"]
            if found:
                entry = found[0]
                break
            time.sleep(0.1)
        assert entry["text"] == "SELECT 6 * 7 AS answer" and entry["rows"] == 1
        assert entry["source"] == {"kind": "cell", "path": str(tmp_path / "report.ipynb"), "cell": 7}
    finally:
        live.user("DELETE", f"/workbench/kernels/{kernel}")


def test_the_agents_commands_reach_every_action(live: Live, tmp_path: Path) -> None:  # noqa: F811
    from tests.test_cli import run

    csv = made_up(tmp_path)
    live.user("POST", "/datasets/orders/load", {"path": str(csv)})
    script = tmp_path / "east.sql"
    script.write_text("SELECT * FROM orders WHERE region = 'East'\n", encoding="utf-8")
    live.user("POST", "/scripts/sql/run", {"path": str(script)})
    listed = run("connections_queries", history=True, search="east")
    assert [e["table"] for e in listed["entries"]] == ["east"]
    said = run("connections_queries", table="east")
    assert said["maker"] == "Made by east.sql, line 1" and said["lines"][0]["kind"] == "ran"
    assert run("connections_queries", table="east", action="copy")["text"].startswith("SELECT * FROM orders")
    script.write_text("SELECT * FROM orders WHERE region = 'West'\n", encoding="utf-8")
    diff = run("connections_queries", table="east", action="diff")
    assert "'East'" in diff["left"]["text"] and "'West'" in diff["right"]["text"]
    checked = run("connections_queries", table="east", action="check")
    assert any(line["words"] == "east.sql changed since this ran" for line in checked["lines"])
    assert run("connections_queries", table="east", action="script")["path"] == str(script)
    again = run("connections_queries", id=listed["entries"][0]["id"], action="run")
    assert again["table"] == "east"
    assert len(run("connections_queries", history=True, table="east")["entries"]) == 2
