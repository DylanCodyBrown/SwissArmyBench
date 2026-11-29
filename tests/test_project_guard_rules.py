"""The guard's rules (domain/project_guard.py): what is guarded, guard.json's text, the plan, each file's
choices, the words, version pruning, the .gitignore lines. Made-up paths only."""

from __future__ import annotations

from swissarmybench.domain import project_guard as rules
from swissarmybench.domain.project_guard import Print, Version


def test_what_is_guarded() -> None:
    ignore = rules.Ignore("# made-up\n*.log\n/out/\ndata/*.csv\n!data/keep.csv\n")
    assert rules.guarded("scripts/orders.sql", ignore)
    for path in (
        ".sab/guard.json",
        ".sab/data/x.parquet",
        "sandbox/sandbox.duckdb",
        ".venv/lib/x.py",
        "a/__pycache__/x.pyc",
        "run.log",
        "out/report.csv",
        "data/big.csv",
        ".orders.sql.12.abcdef01.tmp",
        "~$Book.xlsx",
        "x.theirs",
    ):
        assert not rules.guarded(path, ignore), path
    assert rules.guarded("data/keep.csv", ignore)
    assert rules.guarded("sub/out/x.txt", ignore)  # anchored: only the top's out/


def test_guard_json_is_byte_stable() -> None:
    prints = {"b.py": Print("bb", 2, 5), "a.sql": Print("aa", 1)}
    text = rules.guard_text(prints)
    assert text == rules.guard_text(dict(reversed(prints.items())))
    assert rules.read_guard(text) == prints
    assert rules.read_guard(None) is None and rules.read_guard("[]") is None


def test_the_plan_and_the_words() -> None:
    kept = {"a.sql": Print("1", 1), "b.py": Print("2", 1), "c.md": Print("3", 1)}
    now = {"a.sql": Print("1", 1), "b.py": Print("9", 2), "d.ipynb": Print("4", 1)}
    found = rules.plan(kept, now)
    assert (found.changed, found.deleted, found.added, found.unchanged) == (
        ("b.py",),
        ("c.md",),
        ("d.ipynb",),
        ("a.sql",),
    )
    listed = rules.entries(found, {"b.py": ["2", "8"], "c.md": []}, kept)
    assert [(e["path"], e["state"], e["restore"], e["diff"]) for e in listed] == [
        ("b.py", "changed", True, True),
        ("c.md", "deleted", False, False),
        ("d.ipynb", "added", False, False),
    ]
    assert rules.words([]) is None
    assert rules.words(["scripts/orders.sql"]) == "1 file was changed outside Swiss Army Bench: orders.sql"
    assert rules.words(["s/orders.sql", "data.ipynb", "a.py", "b.py"]) == (
        "4 files were changed outside Swiss Army Bench: orders.sql, data.ipynb, a.py, …"
    )


def test_versions_are_pruned_oldest_first() -> None:
    many = [Version("a.py", f"2026112{i:02d}", 10) for i in range(12)]
    drop = rules.to_drop(many)
    assert [v.name for v in drop] == ["202611200", "202611201"]
    big = [Version("a.py", "1", 30), Version("b.py", "2", 30), Version("a.py", "3", 30)]
    assert [v.name for v in rules.to_drop(big, most=60)] == ["1"]
    assert rules.to_drop(big, most=100) == []
    assert rules.version_name("2026-11-28T10:15:00.123Z") == "20261128T101500123Z"


def test_the_gitignore_lines_and_the_conflict() -> None:
    added = rules.gitignore_with("made-up/\n")
    assert added is not None and "/versions/" in added and "/.gitignore" in added
    assert added.startswith("made-up/\n")
    assert rules.gitignore_with(added) is None
    assert rules.conflict_words("orders.sql", "Sam") == (
        "orders.sql was changed by Sam since you opened it: Reload, or Keep mine to save over it."
    )


def test_one_fingerprint_file_and_the_pins_are_byte_stable() -> None:
    printed = Print("ab" * 32, 7, 9)
    text = rules.print_text("scripts/orders.sql", printed)
    assert rules.read_print(text) == ("scripts/orders.sql", printed)
    assert rules.read_print("{") is None and rules.read_print('{"path": 1}') is None
    assert rules.print_name("a.sql") != rules.print_name("b.sql") and rules.print_name("a.sql").endswith(
        ".json"
    )
    pins = {"rebase": "1.4.0", "backup": None, "files": {"b.md": ["2", "1"], "a.md": ["3"]}}
    text = rules.pinned_text(pins)
    assert rules.pinned_text(rules.read_pinned(text)) == text
    assert rules.pinned_set(rules.read_pinned(text)) == {("a.md", "3"), ("b.md", "1"), ("b.md", "2")}
    many = [Version("a.md", f"2026112{i:02d}", 10) for i in range(12)]
    assert rules.to_drop(many, pinned=frozenset({("a.md", "202611200")})) == [
        Version("a.md", "202611201", 10)
    ]
