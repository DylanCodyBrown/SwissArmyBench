"""What a team's library holds and what Leave keeps (the owner, 2026-11-19: "you have made linking a meta
store and shared project folder way too difficult; the settings menu makes no sense"). A team is ONE team
folder on a file share (domain/team_folder.py; a team held in a GitHub repository went, the owner
2026-11-29: "Remove it"): the team's library (connections, key vaults, variables, blades, APIs,
relationship sets, colours, the shared catalog) at its top and the team's shared projects in its projects/
folder. The screen calls the shared library the Team library (the code keeps its names: library,
shared_folder).

  items        what a team's library item is (Leave's copy takes these and nothing else)
  a new team   this computer's library files copied in on the user's word (never .git/, projects/ or the
               layout's own README.md and .gitignore)
  leave        stops sharing: the library goes back to this computer's own (the folder it was before), the
               shared projects folder to what it was; asked first whether to keep a copy of the team's items
               (a file this computer's library has already, different, stays as it is); the team folder stays

Pure rules: no I/O, no clock.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from swissarmybench.domain import library as library_rules

PROJECTS: str = "projects"  # the shared projects' folder inside the team folder
# What a team's library item is (Leave's copy takes these and nothing else: not projects/, not README.md).
ITEM_FOLDERS: tuple[str, ...] = (
    library_rules.CONNECTIONS,
    library_rules.VAULTS,
    library_rules.BLADES,
    library_rules.APIS,
    library_rules.RELATIONSHIP_SETS,
)
ITEM_FILES: tuple[str, ...] = (library_rules.VARIABLES_FILE, library_rules.COLOURS_FILE)
# Never copied into a new team folder from this computer's library (the layout writes its own).
NOT_COPIED: tuple[str, ...] = ("README.md", ".gitignore")

GITIGNORE: str = """# This computer only: paths and values that differ per computer.
local/
# A project's kept rows stay on the computer that kept them.
.sab/data/
# Files being written.
*.tmp
*.part
"""

PROJECTS_README: str = """# Shared projects

Each folder here is one of the team's projects. Share a project from the Projects page; Make a local copy
works on one without changing the team's.
"""


class TeamError(ValueError):
    """A team request that cannot be done as asked (why, in words)."""


# ===== what goes into a new team, what Leave keeps =====


def is_item(path: str) -> bool:
    """A library item's file: under connections/, vaults/, blades/, apis/, relationship-sets/, or
    variables.toml, colours.toml (never local/, catalog/, projects/, README.md, .gitignore)."""
    top = path.split("/", 1)[0]
    return path in ITEM_FILES or ("/" in path and top in ITEM_FOLDERS)


def copied_to_new_team(paths: Iterable[str]) -> list[str]:
    """This computer's library files that go into a new team's repository: everything but .git/ and the
    layout's own README.md and .gitignore (local/ is copied too: .gitignore keeps it here)."""
    return sorted(
        p
        for p in paths
        if p not in NOT_COPIED and p.split("/", 1)[0] != ".git" and p.split("/", 1)[0] != PROJECTS
    )


def leave_plan(team: Mapping[str, str], own: Mapping[str, str], keep: bool) -> dict[str, list[str]]:
    """Leave's copy: path -> content hash on each side. keep: every team item this computer's own library
    lacks is copied; one it has already, the same, is skipped; different, it stays as it is (kept)."""
    if not keep:
        return {"copy": [], "same": [], "kept": []}
    items = sorted(p for p in team if is_item(p))
    return {
        "copy": [p for p in items if p not in own],
        "same": [p for p in items if own.get(p) == team[p]],
        "kept": [p for p in items if p in own and own[p] != team[p]],
    }


def leave_question(repository: str) -> dict[str, Any]:
    """What Leave asks first (the user's answer is its keep)."""
    return {
        "question": f"Leave {repository}? Keep a copy of the team's connections, vaults, variables and "
        "blades in this computer's own library?",
        "choices": [
            {"keep": True, "label": "Keep a copy"},
            {"keep": False, "label": "Leave without a copy"},
        ],
    }
