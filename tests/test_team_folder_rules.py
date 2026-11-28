"""A team folder's rules (domain/team_folder.py): the marker's text, byte-stable and read back; names and
paths checked; the layout; an older team library told by its names. Made-up names only."""

from __future__ import annotations

import pytest

from swissarmybench.domain import team_folder as rules


def test_the_marker_is_byte_stable_and_reads_back() -> None:
    marker = rules.made("Finance team", "Sam", "2026-11-28T10:15:00Z", "\\\\files\\share\\Team")
    text = rules.marker_text(marker)
    assert text == rules.marker_text(rules.read_marker(text) or marker)
    again = rules.joined_at(marker, "T:\\Team")
    assert again is not None and rules.joined_at(again, "T:\\Team") is None
    assert (
        rules.marker_text(again).splitlines()[-1]
        == 'used_at = ["T:\\\\Team", "\\\\\\\\files\\\\share\\\\Team"]'
    )
    assert rules.read_marker(rules.marker_text(again)) == again
    assert 'name = "Finance team"' in text and "format = 1" in text and 'made_by = "Sam"' in text
    for word in ("password", "token"):
        assert f"{word} =" not in text


def test_a_marker_that_is_not_ours_is_not_read() -> None:
    assert rules.read_marker(None) is None
    assert rules.read_marker("not toml [") is None
    assert rules.read_marker('name = "x"\n') is None  # no format
    assert rules.read_marker("format = 1\n", "Team").name == "Team"  # type: ignore[union-attr]


def test_names_and_folders_are_checked() -> None:
    assert rules.check_name("  Finance   team ") == "Finance team"
    with pytest.raises(rules.TeamFolderError):
        rules.check_name('a "quoted" name')
    for good in ("\\\\files\\share\\Team", "T:\\Team", "/Volumes/Team", "~/Team"):
        assert rules.check_folder(good) == good
    for bad in ("", "Team", "share\\Team"):
        with pytest.raises(rules.TeamFolderError):
            rules.check_folder(bad)


def test_the_layout_and_an_older_library() -> None:
    files = rules.layout(rules.made("Ops", "Ana", "2026-11-28T00:00:00Z", "/mnt/ops"))
    assert set(files) == {rules.MARKER, "README.md", ".gitignore", "projects/README.md"}
    assert rules.is_older_library(["README.md", "projects", "connections", "variables.toml"])
    assert not rules.is_older_library(["README.md", "projects"])
    assert rules.mirrored("connections/Warehouse.blade.py") and rules.mirrored("catalog/Warehouse.json")
    assert not rules.mirrored("projects/Close/plan.md") and not rules.mirrored("local/variables.toml")
    assert rules.mirror_parts("\\\\files\\share\\Team") == ("team-folders", "share-Team")


def test_known_team_folders() -> None:
    record = [{"name": "Ops", "path": "/mnt/ops"}, {"name": "Ops", "path": "/mnt/ops"}]
    joined = {"kind": "folder", "name": "Finance", "folder": "T:\\Team"}
    assert rules.known(record, joined) == [
        {"name": "Ops", "path": "/mnt/ops"},
        {"name": "Finance", "path": "T:\\Team"},
    ]
