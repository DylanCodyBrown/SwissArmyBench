"""The project's history through the app (services/history.py, server/routes_history.py; the owner,
2026-12-02): a script saved twice within a minute is one change of one session, its records small files on
disk; the change log is the history's view; a comment on a change, the agent's signed with its model's name
and refused a person's; one search finds a comment's words and a difference's; a local release closes
Unreleased; the agent's Restore waits for the user's Allow; [History] is four tables SQL names; the meaning
half falls back to words when the model is not here. Made-up data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

from swissarmybench.adapters.history import Meaning, _standin
from tests.conftest import AGENT, AUTH
from tests.test_scm import answer

LOAD = "def load_orders(path):\n    rows = read(path)\n    return rows\n"


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def _project(client: TestClient, tmp_path: Path) -> Path:
    project = tmp_path / "shop"
    ok(client.post("/project/new", json={"path": str(project)}, headers=AUTH))
    ok(client.put("/collaboration/profile", json={"name": "Avery Lin"}, headers=AUTH))
    return project


def _save(client: TestClient, path: Path, text: str, headers: dict[str, str] = AUTH) -> None:
    ok(client.post("/workbench/save", json={"path": str(path), "text": text, "force": True}, headers=headers))


def _records(project: Path, folder: str) -> list[dict[str, Any]]:
    return [json.loads(p.read_text()) for p in sorted((project / ".sab" / "history" / folder).glob("*.json"))]


def test_two_saves_within_a_minute_are_one_change_of_one_session(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    script = project / "load.py"
    _save(client, script, LOAD)
    _save(
        client,
        script,
        LOAD.replace("    return rows", "    rows = [r for r in rows if r.amount > 0]\n    return rows"),
    )
    _save(client, script, LOAD.replace("read(path)", "read_csv(path)"))
    made = [c for c in _records(project, "changes") if c.get("target") == "load.py"]
    assert len(made) == 1 and made[0]["edits"] == 3 and made[0]["action"] == "made"
    tree = ok(client.get("/history", headers=AUTH))
    unreleased = tree["releases"][0]
    assert unreleased["version"] == "Unreleased" and len(unreleased["sessions"]) == 1
    session = ok(client.get(f"/history/sessions/{unreleased['sessions'][0]['id']}", headers=AUTH))
    assert any(c["target"] == "load.py" for c in session["changes"])
    # Each record its own small file, byte-stable: read and written again, the same bytes.
    for path in (project / ".sab" / "history").rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert json.dumps(json.loads(text), sort_keys=True, indent=1, ensure_ascii=False) + "\n" == text
    # The change log is the history's view: no .sab/changes.jsonl is written any more.
    assert not (project / ".sab" / "changes.jsonl").exists()


def test_comments_search_and_a_local_release(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    _save(client, project / "tax.py", "def tax(x):\n    vat_rate = 0.2\n    return x * vat_rate\n")
    change = next(c for c in _records(project, "changes") if c.get("target") == "tax.py")
    mine = ok(client.post("/history/comments", json={"change": change["id"], "words": "Check the ledger"},
                          headers=AUTH))  # fmt: skip
    theirs = ok(client.post("/history/comments", json={"change": change["id"], "words": "Looks right",
                                                       "as": "Claude Opus 5.5"}, headers=AGENT))  # fmt: skip
    assert theirs["author"]["name"] == "Claude Opus 5.5" and theirs["agent"]
    refused = client.post("/history/comments/edit", json={"id": mine["id"], "words": "x"}, headers=AGENT)
    assert refused.status_code == 403
    assert client.post("/history/comments/resolve", json={"id": mine["id"]}, headers=AGENT).status_code == 403
    ok(client.post("/history/comments/edit", json={"id": theirs["id"], "words": "Looks right to me",
                                                    "as": "Claude Opus 5.5"}, headers=AGENT))  # fmt: skip
    # One search: a comment's words and a difference's words, grouped release -> session -> change.
    by_comment = ok(client.get("/history/search", params={"q": "ledger"}, headers=AUTH))
    found = by_comment["results"][0]["sessions"][0]["found"][0]
    assert found["id"] == change["id"] and found["matched"] == "words"
    assert "keywords only" in by_comment["note"]
    by_diff = ok(client.get("/history/search", params={"q": "vat_rate", "mode": "words"}, headers=AUTH))
    assert "difference" in by_diff["results"][0]["sessions"][0]["found"][0]["why"]
    # A local release (no GitHub): Unreleased closes; the next edit is Unreleased.
    status = ok(client.get("/git/releases", headers=AUTH))
    assert status["local"] and status["next"]["major"] == "1.0.0" and status["draft"]
    made = ok(client.post("/git/releases/release", json={"bump": "major", "notes": status["draft"][:200]},
                          headers=AUTH))  # fmt: skip
    assert made["version"] == "1.0.0" and made["local"]
    tree = ok(client.get("/history", headers=AUTH))
    assert [r["version"] for r in tree["releases"]] == ["Unreleased", "1.0.0"] and tree["unreleased"] == 0
    _save(client, project / "tax.py", "def tax(x):\n    vat_rate = 0.21\n    return x * vat_rate\n")
    tree = ok(client.get("/history", headers=AUTH))
    assert tree["unreleased"] == 1 and tree["releases"][1]["changes"] >= 1
    assert json.loads((project / ".sab" / "project.json").read_text())["version"] == "1.0.0"


def test_the_agents_restore_waits_for_allow_and_is_itself_a_change(
    client: TestClient, tmp_path: Path
) -> None:
    project = _project(client, tmp_path)
    script = project / "load.py"
    _save(client, script, LOAD)
    ok(client.post("/history/purpose", json={"purpose": "Tidy the loader"}, headers=AGENT))
    _save(client, script, LOAD.replace("rows", "records"), AGENT)
    edited = next(c for c in _records(project, "changes") if c.get("action") == "edited")
    sessions = {s["id"]: s for s in _records(project, "sessions")}
    assert (
        sessions[edited["session"]]["who"]["agent"]
        and sessions[edited["session"]]["purpose"] == "Tidy the loader"
    )
    thread = answer(client, False)
    assert client.post("/history/restore", json={"change": edited["id"]}, headers=AGENT).status_code == 403
    thread.join()
    assert "records" in script.read_text()
    ok(client.post("/history/restore", json={"change": edited["id"]}, headers=AUTH))
    assert script.read_text() == LOAD
    restored = [c for c in _records(project, "changes") if c.get("action") == "restored"]
    assert len(restored) == 1 and restored[0]["restored"] == edited["id"]


def test_history_is_four_tables_sql_names(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    _save(client, project / "load.py", LOAD)
    made = ok(client.post("/datasets/h/query", json={"sql": "SELECT target, kind FROM [History].changes"},
                          headers=AUTH))  # fmt: skip
    assert made["rows"] >= 1
    sessions = ok(client.post("/datasets/s/query", json={"sql": "SELECT who FROM [History].sessions"},
                              headers=AUTH))  # fmt: skip
    assert sessions["rows"] >= 1


def test_the_meaning_half_ranks_and_its_cache_follows_the_model(tmp_path: Path) -> None:
    meaning = Meaning(tmp_path, embed=_standin)
    records = {"a": "vat rate changed", "b": "orders loaded", "c": "people"}
    scores = meaning.scores("p1", records, "vat rate")
    assert max(scores, key=lambda k: scores[k]) == "a"
    assert meaning.embedded("p1", records) == 0  # kept: nothing made again

    # Another model: every vector made again.
    def other(texts: list[str]) -> Any:
        return _standin([t.upper() + " x" for t in texts])

    assert Meaning(tmp_path, embed=other).embedded("p1", records) == 3
    # The model not here and no download allowed: not ready, never a request.
    off = Meaning(tmp_path, mode="off")
    assert not off.ready() and not off.can_fetch() and off.fetch() == 0


def test_a_search_never_crosses_projects(client: TestClient, tmp_path: Path) -> None:
    first = _project(client, tmp_path)
    _save(client, first / "tax.py", "vat_rate = 0.2\n")
    assert ok(client.get("/history/search", params={"q": "vat_rate"}, headers=AUTH))["count"] == 1
    ok(client.post("/project/close", json={"discard": True}, headers=AUTH))
    second = tmp_path / "other"
    ok(client.post("/project/new", json={"path": str(second)}, headers=AUTH))
    found = ok(client.get("/history/search", params={"q": "vat_rate"}, headers=AUTH))
    assert found["count"] == 0 and found["project"] == str(second)
    # The first project's session ended when it closed: its file says when.
    ended = [s for s in _records(first, "sessions") if s.get("ended")]
    assert ended


def test_hybrid_search_fuses_words_and_meaning(tmp_path: Path) -> None:
    from swissarmybench.domain import history as h
    from swissarmybench.domain import history_search as s

    meaning = Meaning(tmp_path, embed=_standin)
    texts = {"c1": "Edited tax.py: vat rate", "c2": "Edited load.py: orders loaded", "c3": "vat"}
    words = s.ranked(s.Index.of(texts).scores("vat"))
    near = s.ranked(s.best_of(texts, {}, meaning.scores("k", texts, "vat rate")))
    fused = [i for i, _ in s.fuse(words, near)]
    assert fused[0] in ("c1", "c3") and "c2" not in fused
    assert {s.matched(i, words, near) for i in fused} <= {"both", "words", "meaning"}
    assert h.UNRELEASED == "Unreleased"


def test_each_lines_last_change_from_the_cache(client: TestClient, tmp_path: Path) -> None:
    project = _project(client, tmp_path)
    script = project / "load.py"
    _save(client, script, "a = 1\nb = 2\nc = 3\n")
    first = next(c for c in _records(project, "changes") if c.get("target") == "load.py")
    found = ok(client.get("/history/lines", params={"path": "load.py"}, headers=AUTH))
    assert [(r["from"], r["to"], r["change"]) for r in found["lines"]] == [(1, 3, first["id"])]
    assert found["lines"][0]["who"] == "Avery Lin" and "Made load.py" in found["lines"][0]["words"]
    # The agent's edit of line 2, a day later (not merged into the first): its own change and session.
    history: Any = client.app.state.ctx.history  # type: ignore[attr-defined]
    history._now = lambda: "2030-01-01T00:00:00.000000Z"
    _save(client, script, "a = 1\nb = 20\nc = 3\n", AGENT | {"X-Agent-Name": "Claude Opus 5.5"})
    found = ok(client.get("/history/lines", params={"path": "load.py", "from": 2, "to": 2}, headers=AUTH))
    assert found["lines"][0]["who"] == "Claude Opus 5.5" and found["lines"][0]["agent"]
    # The cache is derived data: taken away, it is made again from the records, the same.
    whole = ok(client.get("/history/lines", params={"path": "load.py"}, headers=AUTH))["lines"]
    history._maps, history._maps_version = (None, {}), (None, "")
    history._lines = None  # nothing kept to read back
    again = ok(client.get("/history/lines", params={"path": "load.py"}, headers=AUTH))["lines"]
    assert again == whole and [r["who"] for r in again] == ["Avery Lin", "Claude Opus 5.5", "Avery Lin"]
