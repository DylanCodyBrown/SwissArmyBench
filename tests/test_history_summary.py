"""The history's one summary algorithm (domain/history_summary.py; the owner, 2026-12-02: "That should be some
summary algorithm"): a fixed set of made-up changes gives exactly its title, summary and release notes; a huge
paste does not drown the rest; a word that is everywhere in the project is not chosen; two groups about the
same file and words never both; the order the changes come in changes nothing; the agent's purpose never
replaces the app's title."""

from __future__ import annotations

import random

from swissarmybench.domain import history as h
from swissarmybench.domain import history_summary as s
from swissarmybench.domain.collaboration import Person

AVERY = Person("Avery Lin", "avery-lin")
AGENT = h.agent_person("Claude Opus 5.5")


def edit(ident: str, minute: int, target: str, before: str, after: str, session: str = "s1") -> h.Change:
    diff, added, removed = h.unified(before, after, target)
    inside = h.sections(target, after, diff)
    words = h.file_words("edited", target, added, removed, inside=inside)
    return h.Change(ident, session, f"2026-12-02T10:{minute:02d}:00.000000Z", "file", target, words,
                    action="edited", diff=diff, added=added, removed=removed, sections=inside)  # fmt: skip


LOAD = "def load_orders(path):\n    rows = read(path)\n    return rows\n\ndef main():\n    pass\n"
LOAD_2 = LOAD.replace("    return rows", "    rows = [r for r in rows if r.amount > 0]\n    return rows")
TAX = "def tax(x):\n    vat_rate = 0.2\n    return x * vat_rate\n"
PLAN = "# Plan\n\n## Close\n\n- one\n"


def fixed() -> list[h.Change]:
    return [
        edit("c1", 1, "load.py", LOAD, LOAD_2),
        edit("c2", 3, "load.py", LOAD_2, LOAD_2.replace("def main():", "def main(argv):")),
        edit("c3", 5, "tax.py", TAX, TAX.replace("0.2", "0.21")),
        edit("c4", 7, "plan.md", PLAN, PLAN + "- reconcile ledger\n"),
        h.Change("c5", "s2", "2026-12-02T10:09:00.000000Z", "query", "orders",
                 h.query_words("orders", "orders.sql", 1204),
                 text="SELECT * FROM raw_orders WHERE amount > 0"),
    ]  # fmt: skip


SESSIONS = [
    h.Session("s1", AVERY, "desk-7", "2026-12-02T10:00:00.000000Z"),
    h.Session("s2", AGENT, "desk-7", "2026-12-02T10:08:00.000000Z", kind="agent", purpose="Load the orders"),
]


def test_a_fixed_set_gives_exactly_its_words() -> None:
    changes = fixed()
    assert s.title(changes, changes) == "orders, load.py, tax.py and 1 more file: raw_orders, amount, main"
    assert s.summary(changes, changes) == (
        "5 changes: the table orders made by a query, load_orders() and main() changed in load.py, tax() "
        "changed in tax.py and Close changed in plan.md."
    )
    assert s.release_notes(changes, SESSIONS, changes) == "\n".join([
        "- the table orders made by a query (raw_orders, amount), 1 change",
        "- load_orders() and main() changed in load.py (main, load_orders), 2 changes",
        "- tax() changed in tax.py (vat_rate), 1 change",
        "- Close changed in plan.md (Close, ledger), 1 change",
        "2 sessions, 5 changes by 1 person and Claude Opus 5.5",
    ])  # fmt: skip
    assert s.title(changes, changes, markdown=True).startswith("`orders`, `load.py`")


def test_the_order_changes_come_in_changes_nothing() -> None:
    changes = fixed()
    shuffled = list(changes)
    random.Random(7).shuffle(shuffled)  # noqa: S311 (a fixed order, not a secret)
    assert s.title(shuffled, list(reversed(changes))) == s.title(changes, changes)
    assert s.summary(shuffled, changes) == s.summary(changes, changes)
    assert s.release_notes(shuffled, SESSIONS, shuffled) == s.release_notes(changes, SESSIONS, changes)


def test_a_huge_paste_does_not_drown_the_rest() -> None:
    paste = "".join(f"row_{n} = {n}\n" for n in range(5000))
    changes = [edit("p1", 1, "dump.py", "", paste), *(edit(f"t{n}", 2 + n, "tax.py", TAX, TAX + f"# {n}\n")
                                                     for n in range(4))]  # fmt: skip
    groups = {g.name: g.weight for g in s.ready(changes, changes)}
    assert groups["tax.py"] > groups["dump.py"]  # four changes beat one capped paste
    assert s.title(changes, changes).startswith("tax.py")


def test_a_word_that_is_everywhere_is_not_chosen() -> None:
    project = [edit(f"x{n}", n, f"f{n}.py", "", f"customer_id = {n}\nthing_{n} = 1\n") for n in range(20)]
    mine = project[-1:]
    terms = s.ready(mine, project)[0].terms
    assert "customer_id" not in terms and "thing_19" in terms


def test_two_groups_about_the_same_words_do_not_both_take_a_place() -> None:
    a = s.Group(("file", "orders.sql"), weight=5.0, terms=["amount", "region"])
    b = s.Group(("file", "orders.sql#copy"), weight=4.9, terms=["amount", "region"])
    c = s.Group(("file", "plan.md"), weight=1.0, terms=["ledger"])
    b.key = ("file", "orders.sql")
    assert [g.weight for g in s.chosen([a, b, c], 2)] == [5.0, 1.0]


def test_the_agents_purpose_never_replaces_the_apps_title() -> None:
    agent = h.Session("s2", AGENT, "desk-7", "2026-12-02T10:08:00Z", kind="agent", purpose="Load the orders",
                      title="orders: raw_orders")  # fmt: skip
    assert h.session_words(agent) == "orders: raw_orders"
    row = h.session_row(agent, [], [])
    assert row["purpose"] == "Load the orders" and row["words"] == "orders: raw_orders"
    named = h.Session("s1", AVERY, "desk-7", "2026-12-02T10:00:00Z", name="Month end", title="load.py")
    assert h.session_words(named) == "Month end"
