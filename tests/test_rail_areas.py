"""The rail's built-in areas shown when relevant (the owner, 2026-11-29: "Show when relevant"): GET /app/areas
carries each area's `when` in words and whether the rail draws it now (`shown`, the backend's decision), and a
way to make it relevant (`action`: Connect to releases); every one stays a place of app_navigate. Releases is
shown while the open project is connected (tests/test_releases.py connects one); the Power BI area went with
its feature (2027-01-01). Made-up projects only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench.domain import navigation as rules
from tests.conftest import AUTH, make_client
from tests.test_scm import ok


def areas(client: TestClient) -> dict[str, dict[str, Any]]:
    return {a["area"]: a for a in ok(client.get("/app/areas", headers=AUTH))["areas"]}


def test_releases_shows_when_relevant_and_power_bi_is_gone(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        found = areas(client)
        assert found["scm"]["shown"] is False and "action" not in found["scm"]
        assert found["scm"]["when"] == "the open project is connected to a repository"
        assert "powerbi" not in found
        # A project open, not connected: Releases stays off the rail and offers Connect to releases.
        ok(client.post("/project/new", json={"path": str(tmp_path / "Orders")}, headers=AUTH))
        found = areas(client)
        assert found["scm"]["shown"] is False
        assert found["scm"]["action"] == {"title": "Connect to releases", "to": "x-scm"}


def test_the_agent_goes_to_releases_always() -> None:
    extra = {"scm": "scm", "Releases": "scm"}
    for to, address in (("releases", "x-scm"), ("scm", "x-scm")):
        assert rules.place("home", to, None, extra) == {"window": "home", "to": address}
    with pytest.raises(rules.NavigationError):
        rules.place("home", "releases")  # without the areas it is no place
