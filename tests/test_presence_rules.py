"""Who is here (domain/presence.py): the file's name and text, freshness (90 s), the stale ones, who saved a
file, the words. Made-up names only."""

from __future__ import annotations

from swissarmybench.domain import presence as rules


def test_the_file_and_its_freshness() -> None:
    assert rules.file_name("Sam Lee", "LAPTOP 7") == "Sam-Lee-LAPTOP-7.json"
    text = rules.record(
        "Sam", "LAPTOP-7", 1000.0, "scripts", "orders.sql", [("orders.sql", 990.0), ("old.py", 800.0)]
    )
    here = rules.read(text)
    assert here is not None and here.saved == (("orders.sql", 990.0),)
    found = {
        "Sam-LAPTOP-7.json": here,
        "me-desk.json": here,
        "Ana-pc.json": rules.read(rules.record("Ana", "pc", 900.0, "", "", [])),
        "bad.json": None,
    }
    assert [h.name for h in rules.fresh(found, "me-desk.json", 1080.0)] == ["Sam"]  # Ana is 180 s old
    assert rules.fresh(found, "me-desk.json", 1091.0) == []
    assert rules.stale(found, 1601.0) == ["Ana-pc.json", "Sam-LAPTOP-7.json", "bad.json", "me-desk.json"]
    assert rules.stale(found, 1000.0) == ["bad.json"]


def test_who_saved_and_the_words() -> None:
    sam = rules.Here("Sam", "a", 1000.0, "scripts", "scripts/orders.sql", (("scripts/orders.sql", 995.0),))
    ana = rules.Here("Ana", "b", 1000.0, "home")
    assert rules.saved_by([sam, ana], "scripts/orders.sql", 1000.0) == "Sam"
    assert rules.saved_by([sam], "scripts/orders.sql", 1200.0) is None
    assert rules.words([]) is None
    assert rules.words([sam]) == "Sam is in this project: orders.sql"
    assert rules.words([sam, ana]) == "Sam and Ana are in this project"
    assert rules.words([sam, ana, rules.Here("Kit", "c", 1.0), rules.Here("Lou", "d", 1.0)]) == (
        "Sam, Ana and 2 others are in this project"
    )
    assert (
        rules.inside("C:\\Projects\\Close\\scripts\\orders.sql", "c:\\projects\\close")
        == "scripts/orders.sql"
    )
    assert rules.inside("/elsewhere/notes.md", "/p") == "notes.md"
