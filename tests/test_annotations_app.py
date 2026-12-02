"""Annotations saved and shared, and Home's pinned documents, through the app (services/annotations.py,
services/pins.py, server/routes_annotations.py; the owner, 2026-12-02). A note's files on disk, placed again
after an edit, its text gone, the agent signed with its model's name (its own `as`, else its MCP client's),
the agent refused resolve and a person's delete, pins following a rename, a gone file's card. Made-up data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from tests.conftest import AGENT, AUTH

PLAN = "# Month-end plan\n\nCheck the totals for the north region.\n\n- [ ] Tie out the ledger\n- [x] Load\n"


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def _project(client: TestClient, tmp_path: Path) -> Path:
    project = tmp_path / "shop"
    ok(client.post("/project/new", json={"path": str(project)}, headers=AUTH))
    ok(client.put("/collaboration/profile", json={"name": "Avery Lin"}, headers=AUTH))
    (project / "docs").mkdir(exist_ok=True)
    (project / "docs" / "plan.md").write_text(PLAN, encoding="utf-8")
    return project


def _add(client: TestClient, quote: str, words: str, headers: dict[str, str] = AUTH, **more: Any) -> Any:
    line = next(i for i, text in enumerate(PLAN.split("\n"), 1) if quote in text)
    column = PLAN.split("\n")[line - 1].index(quote) + 1
    place = {"source": PLAN, "line": line, "column": column, "end": line, "end_column": column + len(quote)}
    body = {"path": "docs/plan.md", "words": words, "place": place} | more
    return ok(client.post("/annotations", json=body, headers=headers))


def test_a_note_is_files_placed_again_and_said_gone(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    made = _add(client, "totals for the north", "Which totals?")
    assert (made["line"], made["column"], made["author"]["name"]) == (3, 11, "Avery Lin")
    folder = project / ".sab" / "annotations"
    files = sorted(p.name for p in folder.glob("*.toml"))
    assert len(files) == 1 and "-avery-lin-" in files[0]
    before = (folder / files[0]).read_bytes()
    # Lines added above it: the note follows its text.
    (project / "docs" / "plan.md").write_text("Intro.\n\n" + PLAN, encoding="utf-8")
    listed = ok(client.get("/annotations", params={"path": "docs/plan.md"}, headers=AUTH))
    assert [(n["line"], n["gone"]) for n in listed["notes"]] == [(5, False)] and listed["open"] == 1
    # An edit of the words is an event file of its own; the note's file is untouched.
    ok(client.post("/annotations/edit", json={"id": made["id"], "words": "Which ones?"}, headers=AUTH))
    assert (folder / files[0]).read_bytes() == before and len(list((folder / "_events").glob("*.toml"))) == 1
    # Its text rewritten: kept, and said gone.
    (project / "docs" / "plan.md").write_text("# Month-end plan\n\nAll new.\n", encoding="utf-8")
    gone = ok(client.get("/annotations", params={"path": "docs/plan.md"}, headers=AUTH))["notes"][0]
    assert gone["gone"] and gone["words"] == "Which ones?"
    # Resolved: hidden, unless asked for.
    ok(client.post("/annotations/resolve", json={"id": made["id"]}, headers=AUTH))
    assert ok(client.get("/annotations", params={"path": "docs/plan.md"}, headers=AUTH))["notes"] == []
    every = ok(client.get("/annotations", params={"path": "docs/plan.md", "resolved": "1"}, headers=AUTH))
    assert every["notes"][0]["status"] == "resolved" and every["notes"][0]["resolved_by"] == "Avery Lin"


def test_the_agent_signs_with_its_model_name_and_may_not_resolve(client: TestClient, tmp_path: Path) -> None:
    _project(client, tmp_path)
    person = _add(client, "Tie out the ledger", "Before Friday.")
    named = _add(client, "totals for the north", "These do not add up.", AGENT, **{"as": "Claude Opus 5.5"})
    assert named["author"] == {"name": "Claude Opus 5.5", "login": "agent-claude-opus-5-5", "agent": True}
    # No `as`: its MCP client's name (the X-Agent-Name its MCP server sends), else "The agent".
    client_named = _add(client, "Load", "Loaded twice?", AGENT | {"X-Agent-Name": "claude-code 2.1.0"})
    assert client_named["author"]["name"] == "claude-code 2.1.0"
    assert _add(client, "Load", "Again?", AGENT)["author"]["name"] == "The agent"
    wrong = client.post(
        "/annotations",
        json={"path": "docs/plan.md", "words": "x", "line": 3, "as": "<b>Claude</b>"},
        headers=AGENT,
    )
    assert wrong.status_code == 400 and "model name" in wrong.json()["error"]
    refused = client.post("/annotations/resolve", json={"id": person["id"]}, headers=AGENT)
    assert refused.status_code == 403 and "Only a person resolves" in refused.json()["error"]
    assert client.post("/annotations/delete", json={"id": person["id"]}, headers=AGENT).status_code == 403
    assert (
        client.post("/annotations/edit", json={"id": person["id"], "words": "x"}, headers=AGENT).status_code
        == 403
    )
    # The agent deletes its own; a person resolves and deletes an agent's note.
    gone = {"id": named["id"], "as": "Claude Opus 5.5"}
    ok(client.post("/annotations/delete", json=gone, headers=AGENT))
    ok(client.post("/annotations/resolve", json={"id": client_named["id"]}, headers=AUTH))
    ok(client.post("/annotations/delete", json={"id": client_named["id"]}, headers=AUTH))
    left = ok(client.get("/annotations", params={"path": "docs/plan.md", "resolved": "1"}, headers=AUTH))
    assert {n["words"] for n in left["notes"]} == {"Before Friday.", "Again?"}


def test_workbench_window_comments_are_answered_by_the_server(client: TestClient, tmp_path: Path) -> None:
    _project(client, tmp_path)
    args = {"path": "docs/plan.md", "line": 5, "comment": "Who owns this?", "as": "Claude Opus 5.5"}
    made = ok(client.post("/workbench/window", json={"command": "comments.add", "args": args}, headers=AGENT))
    note = made["result"]
    assert note["quote"] == "- [ ] Tie out the ledger" and note["agent"] and note["line"] == 5
    listed = ok(
        client.post(
            "/workbench/window", json={"command": "comments", "args": {"path": "docs/plan.md"}}, headers=AGENT
        )
    )["result"]
    assert [n["words"] for n in listed["notes"]] == ["Who owns this?"]
    removed = {"command": "comments.remove", "args": {"id": note["id"], "as": "Claude Opus 5.5"}}
    ok(client.post("/workbench/window", json=removed, headers=AGENT))


def test_send_to_agent_marks_the_notes_sent_and_keeps_them(client: TestClient, tmp_path: Path) -> None:
    _project(client, tmp_path)
    made = _add(client, "Tie out the ledger", "Before Friday.")
    assert client.post("/annotations/sent", json={"ids": [made["id"]]}, headers=AGENT).status_code == 403
    assert ok(client.post("/annotations/sent", json={"ids": [made["id"]]}, headers=AUTH))["marked"] == 1
    note = ok(client.get("/annotations", params={"path": "docs/plan.md"}, headers=AUTH))["notes"][0]
    assert note["sent"] and note["status"] == "open"


def test_pins_are_cards_follow_a_rename_and_say_a_gone_file(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    (project / "todo.md").write_text("# To do\n\n- [x] One\n- [ ] Two\n", encoding="utf-8")
    assert ok(client.get("/project/pins", headers=AUTH))["how"].startswith("Nothing pinned yet")
    ok(client.post("/project/pins", json={"action": "pin", "path": "docs/plan.md"}, headers=AUTH))
    cards = ok(client.post("/project/pins", json={"action": "pin", "path": "todo.md"}, headers=AGENT))["pins"]
    assert [c["title"] for c in cards] == ["Month-end plan", "To do"]
    assert cards[1]["tasks"]["words"] == "1 of 2 done"
    assert cards[0]["excerpt"].startswith("Check the totals for the north region.")
    assert "**" not in cards[0]["excerpt"] and "[ ]" not in cards[0]["excerpt"]
    _add(client, "Load", "Twice?")
    assert ok(client.get("/project/pins", headers=AUTH))["pins"][0]["annotations"] == 1
    manifest = json.loads((project / ".sab" / "project.json").read_text(encoding="utf-8"))
    assert manifest["pins"] == ["docs/plan.md", "todo.md"]
    moved = ok(
        client.post("/project/pins", json={"action": "move", "path": "todo.md", "to": "left"}, headers=AUTH)
    )
    assert [c["path"] for c in moved["pins"]] == ["todo.md", "docs/plan.md"]
    # A rename takes its pin (and its notes) along.
    ok(
        client.post(
            "/workbench/rename",
            json={"path": str(project / "docs" / "plan.md"), "to": "month.md"},
            headers=AUTH,
        )
    )
    pins = ok(client.get("/project/pins", headers=AUTH))["pins"]
    assert [c["path"] for c in pins] == ["todo.md", "docs/month.md"]
    assert ok(client.get("/annotations", params={"path": "docs/month.md"}, headers=AUTH))["open"] == 1
    # A file gone keeps its card, which says so.
    (project / "todo.md").unlink()
    gone = ok(client.get("/project/pins", headers=AUTH))["pins"][0]
    assert gone["gone"] and "not in the project" in gone["words"]
    after = ok(client.post("/project/pins", json={"action": "unpin", "path": "todo.md"}, headers=AUTH))[
        "pins"
    ]
    assert [c["path"] for c in after] == ["docs/month.md"]
    refused = client.post("/project/pins", json={"action": "pin", "path": "data.csv"}, headers=AUTH)
    assert refused.status_code == 400 and "Markdown" in refused.json()["error"]


def test_a_teammates_pin_on_disk_is_seen_and_kept_by_a_save(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    manifest_path = project / ".sab" / "project.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_path.write_text(json.dumps(manifest | {"pins": ["docs/plan.md"]}), encoding="utf-8")
    assert [c["path"] for c in ok(client.get("/project/pins", headers=AUTH))["pins"]] == ["docs/plan.md"]
    ok(client.post("/project/save", json={}, headers=AUTH))
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["pins"] == ["docs/plan.md"]


def test_the_mcp_clients_name_from_initialize_goes_with_each_call() -> None:
    from types import SimpleNamespace

    from swissarmybench.cli import api
    from swissarmybench.mcp.server import client_name

    info = SimpleNamespace(name="claude-code", title=None, version="2.1.0")
    ctx = SimpleNamespace(session=SimpleNamespace(client_params=SimpleNamespace(client_info=info)))
    assert client_name(ctx) == "claude-code 2.1.0"
    assert client_name(None) is None
    api.agent_name = client_name(ctx)
    try:
        assert api._agent_headers() == {"X-Agent-Name": "claude-code 2.1.0"}
    finally:
        api.agent_name = None
    assert api._agent_headers() == {}
