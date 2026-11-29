"""Releases' rules (domain/releases.py): the next numbers, the first release, notes, what changed with line
counts, behind and the rebase's words, a copy's names. Made-up names only."""

from __future__ import annotations

import pytest

from swissarmybench_git.domain import releases as words
from swissarmybench_git.domain import sync as rules


def test_the_next_numbers() -> None:
    latest = words.parse("v1.2.3")
    assert latest == words.Version(1, 2, 3) and latest.tag == "v1.2.3"
    assert words.next_versions(latest) == {"patch": "1.2.4", "minor": "1.3.0", "major": "2.0.0"}
    assert words.default_bump(latest) == "patch"
    assert words.check_bump("MINOR", latest) == ("minor", words.Version(1, 3, 0))
    with pytest.raises(words.ReleaseError, match="Pick patch"):
        words.check_bump("huge", latest)
    # Ordered as numbers, not as text.
    found = [v for t in ("v1.9.0", "v1.10.0", "v1.2.0") if (v := words.parse(t))]
    assert words.latest(found) == words.Version(1, 10, 0)
    assert words.parse("release-2") is None and words.parse("v01.2.3") is None


def test_the_first_release_is_1_0_0_or_0_1_0() -> None:
    assert words.next_versions(None) == {"major": "1.0.0", "minor": "0.1.0"}
    assert words.default_bump(None) == "major"
    assert words.check_bump(None, None) == ("major", words.Version(1, 0, 0))
    assert words.check_bump("minor", None) == ("minor", words.Version(0, 1, 0))
    with pytest.raises(words.ReleaseError):
        words.check_bump("patch", None)


def test_notes_are_one_line_and_required() -> None:
    with pytest.raises(words.ReleaseError, match="Write a line of notes"):
        words.check_notes("   ")
    assert words.check_notes("Adds the\n  Q3 close ") == "Adds the Q3 close"
    assert words.message(words.Version(1, 3, 0), "Adds the Q3 close") == "Release 1.3.0: Adds the Q3 close"


def test_what_changed_with_line_counts() -> None:
    before = {"a.md": "1", "b.md": "2", "gone.md": "3"}
    after = {"a.md": "1", "b.md": "22", "new.md": "4"}
    assert words.changed_files(before, after) == [
        ("b.md", "changed"),
        ("gone.md", "removed"),
        ("new.md", "added"),
    ]
    assert words.line_counts(b"one\ntwo\nthree\n", b"one\nTWO\nthree\nfour\n") == (2, 1)
    assert words.line_counts(None, b"x\ny\n") == (2, 0)
    assert words.line_counts(b"\0binary", b"text") is None
    row = words.change_row("b.md", "changed", (2, 1))
    assert row == {"path": "b.md", "change": "changed", "letter": "M", "added": 2, "removed": 1}
    assert words.changes_words(1, "1.0.0") == "1 file changed since 1.0.0"
    assert words.changes_words(4, None) == "4 files to release"
    assert words.changes_words(0, "1.2.0") == "No changes since 1.2.0"


def test_what_a_release_leaves_out() -> None:
    ignore = rules.Ignore([("", "scratch/\n")], words.left_out())
    for path in (
        ".sab/data/orders.parquet",
        ".sab/versions/1.json",
        ".sab/presence/sam.json",
        ".sab/queries/20261129T140207123Z-abc123.json",  # the query history: never part of a version
        ".sab/guard.json",  # the project guard's, named even when .sab/.gitignore is not there
        ".sab/.gitignore",
        ".sab/versions/notes.md/20261128T101500000Z",
        ".sab/backup/2026-11-28/a.md",
        "sandbox/sandbox.duckdb",
        ".venv/bin/python",
        "local/variables.toml",
        "scratch/x.txt",
        "notes.md.theirs",
    ):
        assert ignore.ignored(path), path
    for path in (".sab/project.json", "notes.md", "scripts/load.py", "docs/sandbox/notes.md"):
        assert not ignore.ignored(path), path


def test_behind_and_the_rebase_words() -> None:
    assert words.is_behind("1.2.0", "1.4.0") and words.is_behind(None, "1.0.0")
    assert not words.is_behind("1.4.0", "1.4.0") and not words.is_behind(None, None)
    assert (
        words.behind_words("1.4.0", 3)
        == "Behind 1.4.0: rebase needed (your 3 unreleased changes stay on top)"
    )
    assert words.behind_words("1.4.0", 0) == "Behind 1.4.0: rebase needed"
    assert words.behind_refusal("1.4.0").startswith("Rebase onto 1.4.0 first")
    steps = [
        rules.Step("theirs.md", "take", "s1"),
        rules.Step("both.md", "merge", "s2"),
        rules.Step("clash.md", "merge", "s3"),
        rules.Step("gone.md", "delete", None),
    ]
    rows = words.rebase_rows(steps, {"both.md": b"merged", "clash.md": None}, ["mine.md"])
    assert {r["path"]: r["action"] for r in rows} == {
        "both.md": "merged",
        "clash.md": "conflict",
        "gone.md": "deleted",
        "mine.md": "kept",
        "theirs.md": "taken",
    }
    said = words.rebase_words("1.4.0", rows, dry=True)
    assert said.startswith("Rebase onto 1.4.0 would bring: 1 taken, 1 merged, 1 deleted, 1 kept")
    assert "1 conflict" in said
    assert (
        words.new_release_words("sam", "1.3.0", "Adds the Q3 close")
        == "sam released 1.3.0: Adds the Q3 close"
    )
    assert words.others_words(["sam"]) == "sam has this project open: rebase anyway?"
    done = words.rebase_words("1.4.0", rows, dry=False, versions=3)
    assert done.endswith(". The files as they were are kept in .sab/versions/")
    both = words.rebase_words("1.4.0", rows, dry=False, versions=2, backup=".sab/backup/2026-11-28")
    assert both.endswith("kept in .sab/versions/ and .sab/backup/2026-11-28/")
    assert "kept in" not in words.rebase_words("1.4.0", rows, dry=False)


def test_a_copys_names() -> None:
    assert words.copy_name(None, "Orders", "1.0.0") == "Orders 1.0.0"
    with pytest.raises(words.ReleaseError):
        words.copy_name("../up", "Orders", "1.0.0")
    assert words.project_name("Q3: close") == "Q3- close"
    assert "read-only copy of release 1.0.0 of Orders" in words.copy_words("1.0.0", "Orders")
