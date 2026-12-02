"""Pinned documents' rules (domain/pins.py): the list kept, moved, following a rename, and a card's facts."""

from __future__ import annotations

import pytest

from swissarmybench.domain import pins as rules


def test_pins_are_markdown_files_once_in_order() -> None:
    assert rules.read(["docs/plan.md", "Docs/Plan.md", "../x.md", "data.csv", 3, "todo.md"]) == [
        "docs/plan.md",
        "todo.md",
    ]
    pinned = rules.pin(["docs/plan.md"], "todo.md")
    assert rules.pin(pinned, "TODO.md") == pinned
    with pytest.raises(rules.PinError, match="Markdown"):
        rules.pin(pinned, "notes.txt")
    with pytest.raises(rules.PinError):
        rules.pin(pinned, "/etc/plan.md")
    assert rules.unpin(pinned, "docs/plan.md") == ["todo.md"]


def test_move_left_right_and_to_a_place() -> None:
    pinned = ["a.md", "b.md", "c.md"]
    assert rules.move(pinned, "b.md", "left") == ["b.md", "a.md", "c.md"]
    assert rules.move(pinned, "b.md", "right") == ["a.md", "c.md", "b.md"]
    assert rules.move(pinned, "a.md", "left") == pinned
    assert rules.move(pinned, "c.md", 0) == ["c.md", "a.md", "b.md"]


def test_a_rename_takes_its_pin_and_a_folder_its_pins() -> None:
    pinned = ["docs/plan.md", "docs/model/context.md", "todo.md"]
    assert rules.renamed(pinned, "docs/plan.md", "docs/month.md")[0] == "docs/month.md"
    assert rules.renamed(pinned, "docs", "notes")[:2] == ["notes/plan.md", "notes/model/context.md"]
    assert rules.renamed(pinned, "todo.md", None) == pinned  # gone: its card says so


def test_a_cards_title_excerpt_and_tasks() -> None:
    text = "# Data model\n\nThe **orders** table joins [customers](c.md).\n\n- [x] Keys\n- [ ] Types\n"
    card = rules.card("docs/model.md", text, 2, 1.0, "Sam Ortiz")
    assert card["title"] == "Data model"
    assert card["excerpt"] == "The orders table joins customers.\nKeys\nTypes"
    assert card["tasks"] == {"done": 1, "all": 2, "words": "1 of 2 done"}
    assert (card["annotations"], card["by"]) == (2, "Sam Ortiz")
    assert rules.card("notes.md", "No heading here.\n", 0, None, None)["title"] == "notes.md"
    assert rules.card("gone.md", None, 0, None, None)["gone"]


def test_context_md_marks_a_pinned_doc_by_path_and_title_only() -> None:
    from swissarmybench.domain import context_md

    state = context_md.State(
        "0.0.48",
        project="shop",
        folder="/made/up/shop",
        documents=(
            context_md.DocumentFacts("doc", "docs/plan.md", "Month-end plan", pinned=True),
            context_md.DocumentFacts("doc", "README.md", "Shop"),
        ),
    )
    text = context_md.render(state, 60_000).text
    assert "`docs/plan.md`: doc, `Month-end plan`, pinned" in text
    assert "`README.md`: doc, `Shop`\n" in text
