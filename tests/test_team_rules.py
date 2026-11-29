"""A team's library rules (domain/team.py): what a new team folder takes from this computer and Leave's
choices (a team held in a GitHub repository went, the owner 2026-11-29: "Remove it"; its layout, local copy,
steps and sync words with it). Made-up names only."""

from __future__ import annotations

from swissarmybench.domain import team as rules
from swissarmybench.domain import team_folder as folder_rules


def test_what_a_new_team_takes_from_this_computer() -> None:
    paths = [
        "README.md",
        ".gitignore",
        ".git/HEAD",
        "connections/Warehouse.blade.py",
        "variables.toml",
        "local/variables.toml",
        "catalog/Warehouse.json",
        "projects/Old/plan.md",
    ]
    assert rules.copied_to_new_team(paths) == [
        "catalog/Warehouse.json",
        "connections/Warehouse.blade.py",
        "local/variables.toml",
        "variables.toml",
    ]


def test_leaves_choices() -> None:
    team = {
        "connections/Warehouse.blade.py": "a",
        "connections/Sales.blade.py": "b",
        "variables.toml": "c",
        "projects/Close/plan.md": "d",
        "README.md": "e",
        "local/variables.toml": "f",
    }
    own = {"connections/Sales.blade.py": "b", "variables.toml": "mine"}
    assert rules.leave_plan(team, own, False) == {"copy": [], "same": [], "kept": []}
    assert rules.leave_plan(team, own, True) == {
        "copy": ["connections/Warehouse.blade.py"],
        "same": ["connections/Sales.blade.py"],
        "kept": ["variables.toml"],
    }
    asked = rules.leave_question("Finance team")
    assert [c["keep"] for c in asked["choices"]] == [True, False]
    assert "Leave Finance team?" in asked["question"]


def test_an_older_github_teams_words() -> None:
    said = folder_rules.moved_words("/made/up/state/team/acme-library")
    assert said.startswith(
        "Teams now live in a team folder on a file share; your GitHub team's copy is left at "
        "/made/up/state/team/acme-library."
    )
    assert "team folder" in folder_rules.REPOSITORY_GONE and "Releases" in folder_rules.REPOSITORY_GONE
