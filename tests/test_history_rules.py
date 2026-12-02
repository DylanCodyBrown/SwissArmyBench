"""The project's history, its rules (domain/history.py, domain/history_search.py; the owner, 2026-12-02): the
records' files byte-stable and never two writers of one file, a minute's edits one change, the 2-hour idle
end, a release closing Unreleased, secrets masked in a difference, the side by side view's sides, every
change's line written by the app, the search's fusion and the tables SQL names. Made-up data."""

from __future__ import annotations

from typing import Any

import pytest

from swissarmybench.domain import history as h
from swissarmybench.domain import history_lines as hl
from swissarmybench.domain import history_search as s
from swissarmybench.domain.collaboration import Person

AVERY = Person("Avery Lin", "avery-lin")
T0 = "2026-12-02T10:00:00.000000Z"


def at(minute: int, second: int = 0) -> str:
    return f"2026-12-02T{10 + minute // 60:02d}:{minute % 60:02d}:{second:02d}.000000Z"


def change(ident: str, time: str, session: str = "s1", **more: Any) -> h.Change:
    fields: dict[str, Any] = {"kind": "file", "target": "orders.sql", "words": "Edited orders.sql"} | more
    return h.Change(ident, session, time, **fields)


# ===== the files =====


def test_each_record_is_its_own_byte_stable_file() -> None:
    session = h.Session("a1", AVERY, "desk-7", T0, name="Month end")
    text = h.text_of(session.to_json())
    assert h.text_of(h.parse_session(text).to_json()) == text
    assert session.file == "sessions/20261202T100000.000000Z-avery-lin-a1.json"
    made = change("c1", at(1), action="edited", diff="@@ -1 +1 @@\n-a\n+b\n", added=1, removed=1)
    again = h.text_of(h.parse_change(h.text_of(made.to_json())).to_json())
    assert again == h.text_of(made.to_json())
    # Two computers' records never share a file: each name carries its time, its author and its id.
    other = h.Session("b2", Person("Sam Ortiz", "sam-ortiz"), "desk-9", T0)
    assert other.file != session.file
    release = h.Release("r1", "1.0.0", "First cut", AVERY, at(5))
    assert h.parse_release(h.text_of(release.to_json())) == release
    with pytest.raises(h.HistoryError):
        h.parse_change("{not json")


# ===== a minute's edits, the idle end =====


def test_edits_within_a_minute_merge_and_a_later_one_does_not() -> None:
    first = change("c1", at(0), action="edited")
    assert h.merges(first, "orders.sql", "s1", at(0, 50))
    assert not h.merges(first, "orders.sql", "s1", at(2))
    assert not h.merges(first, "load.py", "s1", at(0, 10))
    assert not h.merges(first, "orders.sql", "s2", at(0, 10))
    write = h.FileWrite("/p", "orders.sql", True, None, "a", b"select 2\n", "b", 9)
    merged = h.merged(first, at(0, 40), "select 1\n", "select 2\n", write, [])
    assert merged.edits == 2 and merged.last == at(0, 40) and merged.time == at(0)
    assert merged.words == "Edited orders.sql 2 times: 1 line added, 1 removed"
    # The minute runs from the latest edit: typing keeps one change going.
    assert h.merges(merged, "orders.sql", "s1", at(1, 30))


def test_a_session_ends_after_two_hours_with_no_change() -> None:
    assert not h.idle(at(0), at(119))
    assert h.idle(at(0), at(120))
    s1 = h.Session("s1", AVERY, "desk-7", at(0))
    assert h.ended_at(s1, [change("c1", at(3)), change("c2", at(40))]) == at(40)


# ===== releases =====


def test_a_release_closes_unreleased_and_the_next_change_is_unreleased() -> None:
    changes = [change("c1", at(1)), change("c2", at(2))]
    release = h.Release("r1", "1.0.0", "First cut", AVERY, at(3))
    later = change("c3", at(4))
    grouped = h.by_release([*changes, later], [release])
    assert [c.id for c in grouped["r1"]] == ["c1", "c2"] and [c.id for c in grouped[""]] == ["c3"]
    sessions = [h.Session("s1", AVERY, "desk-7", at(0))]
    tree = h.tree(sessions, [*changes, later], [release])
    assert [t["version"] for t in tree] == [h.UNRELEASED, "1.0.0"]
    assert tree[0]["changes"] == 1 and tree[1]["sessions"][0]["changes"] == 2


# ===== a difference =====


def test_secrets_are_masked_in_a_difference() -> None:
    before = 'host = "db.example"\npassword = "s3cret-one"\n'
    after = 'host = "db.example"\npassword = "s3cret-two"\ntoken: abcdef0123456789abcdef0123456789zz\n'
    diff, added, removed = h.unified(before, after, "conn.py", ["db.example"])
    assert "s3cret" not in diff and "abcdef0123456789" not in diff and "db.example" not in diff
    assert h.MASK in diff and (added, removed) == (2, 1)
    # Where a secret comes from is not one: left as it is.
    kept, _a, _r = h.unified("", 'password = os.environ["DB_PASSWORD"]\nkey = "${API_KEY}"\n', "c.py")
    assert 'os.environ["DB_PASSWORD"]' in kept and "${API_KEY}" in kept


def test_the_sides_keep_the_files_line_numbers() -> None:
    before = "".join(f"line {n}\n" for n in range(1, 31))
    after = before.replace("line 20\n", "line twenty\n")
    diff, _a, _r = h.unified(before, after, "notes.txt")
    left, right = h.sides(diff)
    assert left.split("\n")[19] == "line 20" and right.split("\n")[19] == "line twenty"
    assert left.split("\n")[0] == "" and len(left.split("\n")) == 23  # its context, the rest blank


def test_the_app_writes_every_changes_line() -> None:
    code = "def load_orders(path):\n    rows = read(path)\n    return rows\n"
    edited = code.replace("    return rows", "    rows = [r for r in rows if r.amount > 0]\n    return rows")
    diff, added, removed = h.unified(code, edited, "load.py")
    inside = h.sections("load.py", edited, diff)
    assert h.file_words("edited", "load.py", added, removed, inside=inside) == (
        "Edited load.py: 1 line added, in load_orders()"
    )
    plan = "# Plan\n\n## Close\n\n- one\n"
    moved, _added, _removed = h.unified(plan, plan + "- two\n", "plan.md")
    assert h.sections("plan.md", plan + "- two\n", moved) == ["Close"]
    assert h.file_words("made", "notes.md", 4) == "Made notes.md (4 lines)"
    assert h.file_words("renamed", "load_orders.py", was="load.py") == "Renamed load.py to load_orders.py"
    assert h.file_words("deleted", "old.py") == "Deleted old.py"
    assert h.file_words("edited", "sales.csv", note=h.no_difference("sales.csv", 10, True)) == (
        "Edited sales.csv (a data file: its fingerprint and size kept)"
    )
    assert (
        h.query_words("orders", "orders.sql", 1204)
        == "Ran orders.sql, which made the table orders (1,204 rows)"
    )
    log = {"diff": {"columns": {"added": ["segment"], "removed": [], "changed": ["amount"],
                                "types": {"amount": {"was": "VARCHAR", "now": "DOUBLE"}}}}}  # fmt: skip
    left, right = h.described(log)
    assert left == "columns: amount (VARCHAR)" and right == "columns: segment\ncolumns: amount (DOUBLE)"


def test_a_data_file_shows_its_fingerprints_and_sizes() -> None:
    made = change("c1", at(1), target="sales.csv", action="edited", before="a" * 64, after="b" * 64, size=900,
                  was_size=800, note="a data file: its fingerprint and size kept")  # fmt: skip
    sides = h.change_sides(made, at(0), h.Session("s1", AVERY, "desk-7", at(0)))
    assert "size 800 bytes" in sides["left"]["text"] and "size 900 bytes" in sides["right"]["text"]
    assert sides["right"]["by"] == "Avery Lin" and sides["left"]["label"] == "Before"


# ===== search =====


def test_bm25_ranks_and_splits_names() -> None:
    index = s.Index.of({"a": "Edited tax.py vat_rate = 0.21", "b": "Edited load.py rows", "c": "vat vat vat"})
    ranked = s.ranked(index.scores("vat rate"))
    assert ranked[0] == "a" and "b" not in ranked
    assert s.tokens("loadOrders vat_rate") == ["loadorders", "load", "orders", "vat_rate", "vat", "rate"]


def test_the_fusion_orders_a_fixed_set() -> None:
    words = ["a", "b", "c"]
    meaning = ["c", "d", "a"]
    fused = [i for i, _ in s.fuse(words, meaning)]
    assert fused == ["a", "c", "b", "d"]
    assert s.fuse(["x"])[0][1] == pytest.approx(1 / (s.K + 1))
    assert s.matched("a", words, meaning) == "both" and s.matched("d", words, meaning) == "meaning"


def test_the_tables_rows_name_every_record() -> None:
    sessions = [h.Session("s1", AVERY, "desk-7", at(0))]
    changes = [change("c1", at(1), diff="+x\n", added=1), change("c2", at(9))]
    releases = [h.Release("r1", "1.0.0", "First cut", AVERY, at(5))]
    comments = h.fold([h.Comment("m1", "change", "c1", "Why x?", AVERY, at(2))], [])
    made = h.rows(sessions, changes, releases, comments)
    assert [(r["id"], r["release"]) for r in made["changes"]] == [("c1", "1.0.0"), ("c2", h.UNRELEASED)]
    assert made["sessions"][0]["changes"] == 2 and made["releases"][0]["changes"] == 1
    assert made["comments"][0]["words"] == "Why x?"
    assert {name for name, _ in h.TABLES["changes"]} >= set(made["changes"][0])


# ===== each line's last change =====


def _edit(ident: str, minute: int, before: str, after: str, action: str = "edited", **more: Any) -> h.Change:
    diff, added, removed = h.unified(before, after, "load.py")
    return change(
        ident, at(minute), target="load.py", action=action, diff=diff, added=added, removed=removed, **more
    )


def test_lines_moved_and_edited_keep_their_change() -> None:
    v1 = "a\nb\nc\nd\ne\n"
    v2 = "a\nB\nc\nd\ne\n"  # c2 edits line 2
    v3 = "new\na\nB\nc\nd\ne\nf\n"  # c3 adds a line above (everything moves down) and one at the end
    changes = [_edit("c1", 1, "", v1, "made"), _edit("c2", 2, v1, v2), _edit("c3", 3, v2, v3)]
    assert hl.line_map("load.py", changes) == ["c3", "c1", "c2", "c1", "c1", "c1", "c3"]
    assert hl.ranges(hl.line_map("load.py", changes), 1, 3) == [(1, 1, "c3"), (2, 2, "c1"), (3, 3, "c2")]


def test_a_deleted_and_readded_line_is_its_new_changes() -> None:
    v1 = "a\nb\nc\n"
    changes = [
        _edit("c1", 1, "", v1, "made"),
        _edit("c2", 2, v1, "a\nc\n"),
        _edit("c3", 3, "a\nc\n", v1),
    ]
    assert hl.line_map("load.py", changes) == ["c1", "c3", "c1"]


def test_lines_before_the_history_and_outside_edits() -> None:
    before = "".join(f"line {n}\n" for n in range(1, 21))
    edited = before.replace("line 10\n", "line ten\n")
    outside = _edit("c9", 5, before, edited, who="outside", session="outside-1")
    lines = hl.line_map("load.py", [outside])
    assert lines[9] == "c9" and lines[0] == hl.BEFORE_ID
    assert hl.ranges(lines, 18, 20) == [(18, 20, hl.BEFORE_ID)]  # past what is known: before the history


def test_a_rename_carries_the_map_and_the_map_is_the_same_rebuilt() -> None:
    v1 = "a\nb\n"
    made = _edit("c1", 1, "", v1, "made")
    moved = change("c2", at(2), target="load_orders.py", action="renamed", was="load.py")
    edited = change(
        "c3", at(3), target="load_orders.py", action="edited", diff=h.unified(v1, "a\nB\n", "x")[0]
    )
    changes = [made, moved, edited]
    assert hl.line_map("load_orders.py", changes) == ["c1", "c3"]
    assert hl.line_map("load_orders.py", list(reversed(changes))) == ["c1", "c3"]
    assert hl.signature("load_orders.py", changes) == [["c2", 1], ["c3", 1]]
