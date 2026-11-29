"""The query history's rules (domain/query_history.py): an entry's text, pruning, search, how out of date."""

from __future__ import annotations

import json

import pytest

from swissarmybench.domain import query_history as rules

T0 = 1_796_000_000.0  # 2026-11-29 a made-up moment
HOUR = 3600.0


def made(n: int, table: str | None = "orders", error: str | None = None, **kw: object) -> rules.Entry:
    return rules.entry(
        f"e{n:06d}",
        T0 + n,
        kw.pop("text", "SELECT * FROM raw_" + str(n)),  # type: ignore[arg-type]  # noqa: S608 (made up)
        table=table,
        rows=None if error else 3,
        error=error,
        source=kw.pop("source", {"kind": "file", "path": "scripts/orders.sql", "line": 3}),  # type: ignore[arg-type]
        **kw,  # type: ignore[arg-type]
    )


def test_an_entrys_text_is_byte_stable_and_carries_no_value() -> None:
    one = rules.entry(
        "abc123",
        T0,
        "SELECT * FROM orders WHERE region = ${REGION}",
        connection="Warehouse",
        source={"kind": "cell", "path": "data.ipynb", "cell": 7, "value": "Acme", "rows": [[1, 2]]},
        who="agent",
        ms=12.4,
        rows=10,
        error=None,
        table="orders",
        script="a" * 64,
    )
    text = rules.text_of(one)
    assert text == rules.text_of(rules.parse(text))  # the same bytes again
    assert text.endswith("}\n") and list(json.loads(text)) == sorted(json.loads(text))
    assert "${REGION}" in text  # as written, never resolved
    assert "Acme" not in text and "[1, 2]" not in text  # what a source may not hold is dropped
    assert json.loads(text)["source"] == {"kind": "cell", "path": "data.ipynb", "cell": 7}
    assert rules.file_name(one).endswith("-abc123.json") and rules.file_name(one)[:8].isdigit()


def test_an_errors_quoted_values_are_taken_out() -> None:
    said = rules.error_words("Conversion Error: Could not convert string 'Acme Corp' to INT32\nLINE 1: ...")
    assert said == "Conversion Error: Could not convert string '…' to INT32"


def test_a_newer_entry_and_a_bad_one_are_refused() -> None:
    with pytest.raises(rules.HistoryError):
        rules.parse("not json")
    newer = json.loads(rules.text_of(made(1))) | {"format": 99}
    with pytest.raises(rules.HistoryError):
        rules.parse(json.dumps(newer))
    with pytest.raises(rules.HistoryError):
        rules.entry("bad id!", T0, "SELECT 1")


def test_pruning_keeps_the_newest_and_each_tables_last_making_run() -> None:
    entries = [made(0, table="customers")] + [made(n, table=None) for n in range(1, 1006)]
    dropped = rules.prune(entries, ["customers"], keep=1000)
    assert len(dropped) == 5  # 1,006 runs: six past the newest 1,000, customers' maker kept
    assert "e000000" not in {e.id for e in dropped}
    assert dropped[0].id == "e000001"  # oldest first
    assert rules.prune(entries[:10], ["customers"]) == []
    # A table gone from the project: its old maker goes like any other.
    assert "e000000" in {e.id for e in rules.prune(entries, [], keep=1000)}


def test_search_by_words_and_filters() -> None:
    entries = [
        made(1, text="SELECT * FROM orders"),
        made(
            2,
            table=None,
            text="SELECT count(*) FROM customers",
            who="agent",
            connection="Warehouse",
            source={"kind": "agent"},
        ),
        made(3, error="Catalog Error: Table x does not exist", text="SELECT * FROM x"),
    ]
    assert [e.id for e in rules.search(entries)] == ["e000003", "e000002", "e000001"]  # newest first
    assert [e.id for e in rules.search(entries, "CUSTOMERS")] == ["e000002"]
    assert [e.id for e in rules.search(entries, "orders.sql")] == ["e000003", "e000001"]  # by its file
    assert [e.id for e in rules.search(entries, filters=["made"])] == ["e000001"]
    assert [e.id for e in rules.search(entries, filters=["failed"])] == ["e000003"]
    assert [e.id for e in rules.search(entries, filters=["agent"])] == ["e000002"]
    assert [e.id for e in rules.search(entries, connection="warehouse")] == ["e000002"]
    assert [e.id for e in rules.search(entries, table="orders")] == ["e000003", "e000001"]
    with pytest.raises(rules.HistoryError):
        rules.search(entries, filters=["nope"])


def test_the_three_staleness_lines_in_their_order() -> None:
    run = made(1)
    now = run.ran_at + 3 * 86_400
    fresh = rules.staleness(
        run, now, rules.Script("same", "scripts/orders.sql"), [rules.Probe("orders.csv", T0)]
    )
    assert [line["kind"] for line in fresh["lines"]] == ["ran", "script", "source"]
    assert fresh["lines"][0]["words"] == "Ran 3 days ago"
    assert fresh["stale"] is False and fresh["reason"] == ""
    assert fresh["lines"][2]["words"] == "The source has no newer data"

    newer = rules.Probe("orders.csv", run.ran_at + 2 * HOUR)
    stale = rules.staleness(run, now, rules.Script("changed", "scripts/orders.sql"), [newer])
    words = [line["words"] for line in stale["lines"]]
    assert words[1] == "orders.sql changed since this ran"
    assert words[2] == "The source has newer data (orders.csv changed 2 hours after this ran)"
    assert stale["stale"] is True and "orders.sql changed" in stale["reason"]

    gone = rules.staleness(run, now, rules.Script("gone", "scripts/orders.sql"), [])
    assert gone["lines"][1]["words"] == "orders.sql is gone"
    assert gone["lines"][2]["words"] == rules.NOT_KNOWN

    cannot = rules.staleness(
        run, now, rules.Script("none"), [rules.Probe("Warehouse", why="it keeps no time")]
    )
    assert [line["kind"] for line in cannot["lines"]] == ["ran", "source"]  # no script: no line for it
    assert cannot["lines"][1]["words"] == "Not known for this source: it keeps no time"
    assert cannot["stale"] is False


def test_where_a_run_came_from_in_words() -> None:
    assert rules.maker_words(made(1)) == "Made by orders.sql, line 3"
    assert rules.maker_words(made(1, source={"kind": "cell", "path": "data.ipynb", "cell": 7})) == (
        "Made in data.ipynb, cell 7"
    )
    assert rules.maker_words(made(1, source={"kind": "agent"}, who="agent")) == "Made by the agent"
    first = made(1)
    again = rules.with_maker(made(2, source={"kind": "reopen"}, script=None), [first])
    assert again.maker == first.source and again.script == first.script
    assert rules.maker_words(again) == "Made by orders.sql, line 3 · read again as the project opened"


def test_the_names_a_query_reads() -> None:
    plain, connections = rules.names_in(
        "WITH t AS (SELECT * FROM orders) SELECT * FROM t JOIN [Warehouse].dbo_customers c ON 1=1"
        " WHERE note = 'FROM secret'"
    )
    assert plain == ["orders"]
    assert connections == [("Warehouse", "dbo_customers")]
    assert rules.names_in("this is not SQL (")[0] == []


def test_the_guard_never_watches_the_history() -> None:
    from swissarmybench.domain import project_guard

    assert not project_guard.guarded(".sab/queries/20261129T140207123Z-abc123.json")
    assert project_guard.guarded("scripts/orders.sql")


def test_the_screen_names_a_tables_staleness_and_the_history_tab_in_words_only() -> None:
    from swissarmybench.domain import screen

    said = screen.clean(
        {
            "page": "tables",
            "table": {
                "name": "north",
                "query": {"maker": "Made by north.sql, line 2", "lines": ["Ran 3 days ago"], "stale": True},
                "stale": ["north"],
            },
            "queries": {"tab": "history", "filters": ["made"], "entries": 12, "rows": [[1, "Acme"]]},
        }
    )
    assert said["table"]["query"] == {
        "maker": "Made by north.sql, line 2",
        "lines": ["Ran 3 days ago"],
        "stale": True,
    }
    assert said["queries"] == {"tab": "history", "filters": ["made"], "entries": 12}  # no place for a value


def test_a_diffs_count_in_git_words() -> None:
    assert rules.diff_counts("a\nb\nc", "a\nB\nc\nd\ne")["words"] == "3 lines added, 1 removed"
    assert rules.diff_counts("a", "a\nb") == {"added": 1, "removed": 0, "words": "1 line added"}
    assert rules.diff_counts("a\nb", "a")["words"] == "1 line removed"
    assert rules.diff_counts("same", "same")["words"] == "No changes"
