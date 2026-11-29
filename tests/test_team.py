"""Settings' Team box over HTTP (services/team.py): a team is a team folder on a file share only (the
owner, 2026-11-29, on a team held in a GitHub repository: "Remove it"; the team folder itself is
tests/test_team_folder.py's). A Join or Start naming a repository is refused in one sentence, the old routes
are gone, the old commands answer in one sentence, and an older GitHub team found on this computer is put
away at the next start: the library and the shared projects folder back as Leave would, nothing deleted,
said once. Made-up data only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from swissarmybench.cli import commands
from swissarmybench.cli.api import CommandError
from swissarmybench.domain import team_folder as folder_rules
from tests.conftest import AGENT, AUTH, make_client
from tests.test_scm import CONNECTION, ok


def test_a_repository_join_or_start_is_refused_in_one_sentence(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        for route, body in (
            ("/team/join", {"repository": "made-up-team/team-library"}),
            ("/team/start", {"name": "finance-team", "owner": "made-up-team"}),
        ):
            for who in (AUTH, AGENT):
                refused = client.post(route, json=body, headers=who)
                assert refused.status_code == 403
                assert refused.json()["error"] == folder_rules.REPOSITORY_GONE
        for route in ("/team/pull", "/team/push", "/team/pending", "/team/repositories", "/team/owners"):
            assert client.post(route, json={}, headers=AUTH).status_code in (404, 405), route
        status = ok(client.get("/team", headers=AUTH))
        assert status["state"] == "none" and "sync_on" not in status and "signed_in" not in status
    for name, args in (("team_join", {"repository": "made-up-team/x"}), ("team_start", {"name": "x"})):
        with pytest.raises(CommandError, match="team folder on a file share"):
            commands.execute(name, args)


def test_an_older_github_team_is_put_away_once_at_the_next_start(tmp_path: Path) -> None:
    state = tmp_path / "state"
    copy = state / "team" / "made-up-team-team-library"
    (copy / "connections").mkdir(parents=True)
    (copy / "connections" / "Warehouse.blade.py").write_bytes(CONNECTION)
    (copy / "projects" / "Close").mkdir(parents=True)
    (copy / "projects" / "Close" / "plan.md").write_text("alpha\n")
    with make_client(tmp_path) as client:
        own = ok(client.get("/team", headers=AUTH))["library_folder"]
        ok(client.put("/library", json={"folder": str(copy)}, headers=AUTH))
        ok(
            client.post(
                "/projects/folder", json={"which": "shared", "folder": str(copy / "projects")}, headers=AUTH
            )
        )
    # What an older install left: a team held in a GitHub repository (no kind folder).
    (state / "team.json").write_text(
        json.dumps(
            {
                "team": {
                    "repository": "made-up-team/team-library",
                    "folder": str(copy),
                    "before": {"library": None, "shared": None},
                }
            }
        )
    )
    with make_client(tmp_path) as client:
        team = client.app.state.ctx.team  # type: ignore[attr-defined]
        words = client.portal.call(team.put_away)  # type: ignore[union-attr]
        assert words is None or "your GitHub team's copy is left at" in words
        status = ok(client.get("/team", headers=AGENT))  # the agent reads it without taking it
        said = f"Teams now live in a team folder on a file share; your GitHub team's copy is left at {copy}."
        assert status["moved"].startswith(said)
        status = ok(client.get("/team", headers=AUTH))  # the page's read takes it: said once
        assert status["moved"].startswith(said) and status["state"] == "none"
        assert status["library_folder"] == own and status["library_default"] is True
        assert status["shared_folder"] is None
        assert "moved" not in ok(client.get("/team", headers=AUTH))
        notices = ok(client.get("/library", headers=AUTH))["notices"]
        assert any(n["kind"] == "team" and said in n["text"] for n in notices)
        # Nothing was deleted: the copy and its projects are where they were.
        assert (copy / "connections" / "Warehouse.blade.py").read_bytes() == CONNECTION
        assert (copy / "projects" / "Close" / "plan.md").is_file()
        assert "team" not in json.loads((state / "team.json").read_text())
        assert client.portal.call(team.put_away) is None  # type: ignore[union-attr]
