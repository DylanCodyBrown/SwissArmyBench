"""The rail's built-in areas shown when relevant (the owner, 2026-11-29: "Show when relevant"): GET /app/areas
carries each area's `when` in words and whether the rail draws it now (`shown`, the backend's decision), and a
way to make it relevant (`action`: Connect to releases); every one stays a place of app_navigate. Releases is
shown while the open project is connected (tests/test_releases.py connects one); Power BI while a Power BI
project is open or a Power BI connection is saved. Made-up projects and connections only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from swissarmybench.domain import navigation as rules
from swissarmybench_powerbi.domain import pbix_file as pf
from tests.conftest import AUTH, make_client
from tests.test_scm import ok


def areas(client: TestClient) -> dict[str, dict[str, Any]]:
    return {a["area"]: a for a in ok(client.get("/app/areas", headers=AUTH))["areas"]}


def test_releases_and_power_bi_show_when_relevant(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        found = areas(client)
        assert found["scm"]["shown"] is False and "action" not in found["scm"]
        assert found["scm"]["when"] == "the open project is connected to a repository"
        assert found["powerbi"]["shown"] is False and "Power BI project" in found["powerbi"]["when"]
        # A project open, not connected: Releases stays off the rail and offers Connect to releases.
        ok(client.post("/project/new", json={"path": str(tmp_path / "Orders")}, headers=AUTH))
        found = areas(client)
        assert found["scm"]["shown"] is False
        assert found["scm"]["action"] == {"title": "Connect to releases", "to": "x-scm"}
        assert found["powerbi"]["shown"] is False
        # A .pbix file connection saved: Power BI shows, whatever project is open.
        body = pf.connection_body("Sales file", "${REPORTS}/Sales.pbix")
        ok(client.post("/connections", json=body, headers=AUTH))
        assert areas(client)["powerbi"]["shown"] is True
    with make_client(tmp_path / "second") as client:
        ok(
            client.post(
                "/project/new", json={"path": str(tmp_path / "Report"), "type": "powerbi"}, headers=AUTH
            )
        )
        assert areas(client)["powerbi"]["shown"] is True


def test_the_agent_goes_to_either_always() -> None:
    extra = {"scm": "scm", "Releases": "scm", "powerbi": "powerbi", "Power BI": "powerbi"}
    for to, address in (("releases", "x-scm"), ("scm", "x-scm"), ("power bi", "x-powerbi")):
        assert rules.place("home", to, None, extra) == {"window": "home", "to": address}
    with pytest.raises(rules.NavigationError):
        rules.place("home", "releases")  # without the areas it is no place
