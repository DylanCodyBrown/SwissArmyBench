"""A team on a file share (the owner, 2026-11-28: "I think we should just let the share live in a file share";
asked, "File share; Git optional" and "Folder, guarded by the app"): two computers (two apps, two state
folders) and one made-up team folder. Start a team folder (asked first, the library copied once), Join it from
the other, presence seen both ways, a message posted on one read by the other, a file changed outside the app
said and put back, a save over a teammate's change refused (Reload or Keep mine), and the share unreachable
then back. Every name and every row is made up."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench.adapters import atomic_files
from tests.conftest import AGENT, AUTH, make_client
from tests.test_found_connections_routes import answer_next
from tests.test_scm import CONNECTION


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def _profile(client: TestClient, name: str) -> None:
    ok(client.put("/collaboration/profile", json={"name": name}, headers=AUTH))


def _project_in(client: TestClient, folder: Path) -> None:
    ok(client.post("/project/new", json={"path": str(folder)}, headers=AUTH))


@pytest.fixture
def share(tmp_path: Path) -> Path:
    folder = tmp_path / "share" / "Team"
    folder.mkdir(parents=True)
    return folder


def test_start_join_presence_messages_and_the_guard_on_one_share(tmp_path: Path, share: Path) -> None:
    sam_library = tmp_path / "sam" / "state" / "library" / "connections"
    sam_library.mkdir(parents=True)
    (sam_library / "Warehouse.blade.py").write_bytes(CONNECTION)
    with make_client(tmp_path / "sam") as sam, make_client(tmp_path / "ana") as ana:
        _profile(sam, "Sam")
        _profile(ana, "Ana")
        # Start: asked first; then the marker, README.md and projects/, Sam's library copied once.
        asked = ok(sam.post("/team/start", json={"folder": str(share), "name": "Finance team"}, headers=AUTH))
        assert [c["copy"] for c in asked["ask"]["choices"]] == [True, False] and "1 item" in asked["ask"][
            "question"
        ]
        started = ok(
            sam.post(
                "/team/start", json={"folder": str(share), "name": "Finance team", "copy": True}, headers=AUTH
            )
        )
        assert started["state"] == "joined" and started["team"]["kind"] == "folder"
        assert started["team"]["words"] == f"Team folder: Finance team ({share})"
        marker = (share / "swissarmybench-team.toml").read_text()
        assert 'name = "Finance team"' in marker and 'made_by = "Sam"' in marker
        assert (share / "connections" / "Warehouse.blade.py").read_bytes() == CONNECTION
        assert not (share / "local").exists()
        assert Path(ok(sam.get("/library", headers=AUTH))["folder"]) == share
        again = sam.post(
            "/team/start", json={"folder": str(share), "name": "Other", "copy": False}, headers=AUTH
        )
        assert again.status_code == 409 and "Join it instead" in again.json()["error"]
        # Nothing to pull or push in a team folder.
        assert sam.post("/team/pull", headers=AUTH).status_code == 409

        # Ana joins by its path (the agent's waits for Allow: refused here with no one to answer).
        assert (
            ana.post("/team/join", json={"folder": str(tmp_path / "nowhere")}, headers=AUTH).status_code
            == 409
        )
        joined = ok(ana.post("/team/join", json={"folder": str(share)}, headers=AUTH))
        assert joined["joined"] == "Finance team" and "heading" in joined["setup"]
        assert "Warehouse" in {b["name"] for b in ok(ana.get("/blades", headers=AUTH))["blades"]}
        assert Path(ok(ana.get("/projects/folder", headers=AUTH))["shared_folder"]) == share / "projects"

        # A shared project, open on both computers.
        project = share / "projects" / "Close"
        _project_in(sam, project)
        (project / "orders.sql").write_text("select 1 as made_up\n")
        ok(
            sam.post(
                "/workbench/save",
                json={"path": str(project / "orders.sql"), "text": "select 2\n"},
                headers=AUTH,
            )
        )
        ok(ana.post("/project/open", json={"path": str(project)}, headers=AUTH))

        # Presence, both ways, within one look.
        ok(sam.get("/presence", headers=AUTH))
        seen_by_ana = ok(ana.get("/presence", headers=AUTH))
        assert [h["name"] for h in seen_by_ana["here"]] == ["Sam"]
        assert seen_by_ana["words"].startswith("Sam is in this project")
        assert [h["name"] for h in ok(sam.get("/presence", headers=AUTH))["here"]] == ["Ana"]
        assert ".sab/presence/" in (project / ".gitignore").read_text()

        # A message posted by Sam is read by Ana at her next look.
        ok(sam.post("/collaboration/post", json={"body": "Made-up totals look right."}, headers=AUTH))
        threads = ok(ana.get("/collaboration", headers=AUTH))["items"]
        assert any("Made-up totals" in str(t) for t in threads)

        # Sam's app save is not "outside" for Ana: the fingerprints are the share's.
        assert ok(ana.get("/project/guard", headers=AUTH))["files"] == []

        # A file changed, one deleted, one added outside the app: said in one line, each put back or kept.
        (project / "orders.sql").write_text("select 'edited in a text editor'\n")
        (project / "README.md").unlink()
        (project / "notes.txt").write_text("a made-up note\n")
        guard = ok(ana.get("/project/guard", headers=AUTH))
        states = {f["path"]: f["state"] for f in guard["files"]}
        assert states == {"orders.sql": "changed", "README.md": "deleted", "notes.txt": "added"}
        assert guard["words"].startswith("3 files were changed outside Swiss Army Bench: ")
        card = next(
            c for c in ok(sam.get("/projects/explorer", headers=AUTH))["projects"] if c["name"] == "Close"
        )
        assert card["outside"] is True and card["where"] == "shared"
        diff = ok(ana.post("/project/guard", json={"action": "diff", "paths": ["orders.sql"]}, headers=AUTH))
        assert diff["mine"] == "select 2\n" and "text editor" in diff["theirs"]
        put = ok(
            ana.post(
                "/project/guard",
                json={"action": "restore", "paths": ["orders.sql", "README.md"]},
                headers=AUTH,
            )
        )
        assert put["restored"] == ["orders.sql", "README.md"]
        assert (project / "orders.sql").read_text() == "select 2\n" and (project / "README.md").is_file()
        kept = ok(ana.post("/project/guard", json={"action": "keep", "paths": ["notes.txt"]}, headers=AUTH))
        assert kept["files"] == [] and kept["words"] is None
        assert (
            ok(sam.get("/project/guard", headers=AUTH))["files"] == []
        )  # the same fingerprints on the share
        versions = project / ".sab" / "versions" / "orders.sql"
        assert len(list(versions.iterdir())) >= 2

        # A save over a teammate's change is refused: Reload, or Keep mine.
        opened = ok(ana.post("/workbench/open", json={"path": str(project / "orders.sql")}, headers=AUTH))
        os.utime(project / "orders.sql", (opened["modified"] - 10, opened["modified"] - 10))
        ok(
            sam.post(
                "/workbench/save",
                json={"path": str(project / "orders.sql"), "text": "select 3\n"},
                headers=AUTH,
            )
        )
        refused = ana.post(
            "/workbench/save",
            json={"path": str(project / "orders.sql"), "text": "select 4\n", "modified": opened["modified"]},
            headers=AUTH,
        )
        assert refused.status_code == 409 and "Reload, or Keep mine" in refused.json()["error"]
        assert (project / "orders.sql").read_text() == "select 3\n"

        # Ana leaves; the team folder stays.
        left = ok(ana.post("/team/leave", json={"keep": False}, headers=AUTH))
        assert left["state"] == "none" and "stays where it is" in left["words"]
        assert (share / "swissarmybench-team.toml").is_file()


def test_the_share_unreachable_then_back(tmp_path: Path, share: Path) -> None:
    with make_client(tmp_path / "kit") as kit:
        ok(kit.post("/team/start", json={"folder": str(share), "name": "Ops", "copy": False}, headers=AUTH))
        (share / "connections").mkdir()
        (share / "connections" / "Warehouse.blade.py").write_bytes(CONNECTION)
        team: Any = kit.app.state.ctx.team  # type: ignore[attr-defined]
        portal: Any = kit.portal  # type: ignore[attr-defined]
        assert portal.call(team.look) == "online"
        assert portal.call(team.look) == "online"
        team._mirrored = 0.0
        portal.call(team.look)
        moved = share.with_name("Team-away")
        share.rename(moved)  # off the network
        try:
            assert portal.call(team.look) == "offline"
            status = ok(kit.get("/team", headers=AUTH))
            assert status["team"]["reachable"] is False and "cannot be reached" in status["team"]["offline"]
            # The library as last read, read-only: never written to a stale guess.
            assert "Warehouse" in {b["name"] for b in ok(kit.get("/blades", headers=AUTH))["blades"]}
            library = Path(ok(kit.get("/library", headers=AUTH))["folder"])
            assert library != share and "team-folders" in str(library)
            with pytest.raises(PermissionError):
                atomic_files.write_atomic(library / "colours.toml", "made-up = 1\n")
        finally:
            moved.rename(share)
        assert portal.call(team.look) == "online"
        assert Path(ok(kit.get("/library", headers=AUTH))["folder"]) == share
        assert ok(kit.get("/team", headers=AUTH))["team"]["reachable"] is True
        atomic_files.write_atomic(share / "colours.toml", "made-up = 1\n")  # writable again
    assert atomic_files.FROZEN == {}


def test_find_from_the_page_and_the_agent_on_allow(
    tmp_path: Path, share: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home-standin"
    (home / "mnt").mkdir(parents=True)
    (home / "proc").mkdir()
    (home / "proc" / "mounts").write_text(f"//files/share {share.parent} cifs rw 0 0\n")
    monkeypatch.setenv("SWISSARMYBENCH_FIND_HOME", str(home))
    monkeypatch.setenv("SWISSARMYBENCH_FIND_SYSTEM", "linux")
    # The mount point as written is under the stand-in home: the made-up share's folder, linked there.
    (home / share.parent.relative_to("/")).parent.mkdir(parents=True)
    (home / share.parent.relative_to("/")).symlink_to(share.parent)
    with make_client(tmp_path / "lou") as lou:
        ok(lou.post("/team/start", json={"folder": str(share), "name": "Ops", "copy": False}, headers=AUTH))
        ok(lou.post("/team/leave", json={"keep": False}, headers=AUTH))
        found = ok(lou.post("/team/find", headers=AUTH))
        ops = [f for f in found["folders"] if f["name"] == "Ops"]
        assert ops and ops[0]["reachable"] is True and ops[0]["projects"] == 0 and ops[0]["joined"] is False
        assert found["words"].endswith("found.")
        thread = answer_next(lou, False)
        refused = lou.post("/team/find", headers=AGENT)
        thread.join()
        assert refused.status_code == 403
        thread = answer_next(lou, False)
        assert lou.post("/team/join", json={"folder": str(share)}, headers=AGENT).status_code == 403
        thread.join()
        assert ok(lou.post("/team/find/cancel", headers=AUTH))["cancelled"] is False
