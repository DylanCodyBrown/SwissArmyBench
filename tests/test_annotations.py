"""Annotations, saved and shared (domain/annotations.py): the anchor placed again after edits, a note whose
text is gone, the files byte-stable, and who may resolve and delete. Made-up text only."""

from __future__ import annotations

import pytest

from swissarmybench.domain import annotations as rules
from swissarmybench.domain.collaboration import Person

PLAN = "# Month-end plan\n\nCheck the totals for the north region.\n\n- [ ] Tie out the ledger\n- [x] Load\n"
AVERY = Person("Avery Lin", "avery-lin")
SAM = Person("Sam Ortiz", "sam-ortiz")


def _note(text: str = PLAN, quote: str = "totals for the north", who: Person = AVERY) -> rules.Note:
    start = text.index(quote)
    return rules.Note(
        "a1b2c3d4", "docs/plan.md", rules.anchor_at(text, start, start + len(quote)), "Which totals?", who,
        "2026-12-02T10:15:00.000000Z",
    )  # fmt: skip


def test_the_anchor_keeps_the_text_and_a_little_around_it() -> None:
    anchor = _note().anchor
    assert anchor.text == "totals for the north"
    assert anchor.before.endswith("Check the ")
    assert anchor.after.startswith(" region.")
    assert (anchor.line, anchor.end) == (3, 3)


def test_the_note_is_placed_again_after_lines_are_added_above_it() -> None:
    note = _note()
    edited = "# Month-end plan\n\nA new first line.\nAnother.\n\nCheck the totals for the north region.\n"
    placed = rules.place(note.anchor, edited)
    assert placed is not None
    assert (placed.line, placed.column) == (6, 11)
    assert edited[placed.start : placed.stop] == "totals for the north"


def test_the_text_around_it_picks_the_right_one_of_two() -> None:
    text = "Sales: totals for the north are late.\n\nCheck the totals for the north region.\n"
    start = text.rindex("totals for the north")
    anchor = rules.anchor_at(text, start, start + 20)
    moved = "Intro.\n" + text
    placed = rules.place(anchor, moved)
    assert placed is not None and placed.line == 4


def test_the_line_only_breaks_a_tie() -> None:
    text = "x = 1\nx = 1\nx = 1\n"
    anchor = rules.Anchor("x = 1", "", "", 3, 3)
    placed = rules.place(anchor, "y\nx = 1\nx = 1\nx = 1\n")
    assert placed is not None and placed.line in (3, 4)
    assert rules.place(rules.Anchor("x = 1", "", "", 1, 1), text).line == 1  # type: ignore[union-attr]


def test_a_note_whose_text_is_gone_is_said_not_dropped() -> None:
    note = _note()
    assert rules.place(note.anchor, "# Month-end plan\n\nEverything was rewritten.\n") is None
    listed = rules.listed(rules.Annotation(note, note.words), None, AVERY)
    assert listed["gone"] is True
    assert listed["words"] == "Which totals?"
    assert listed["line"] == 3


def test_a_selection_in_the_rendered_markdown_anchors_on_its_source() -> None:
    text = "Intro.\n\nThe **north** region is `late` this month.\n"
    anchor = rules.from_rendered(text, 3, 3, "north region is late")
    assert anchor.text == "north** region is `late"
    assert anchor.line == 3


def test_a_rendered_selection_across_list_items_and_links() -> None:
    text = "- [ ] Tie out the ledger\n- [x] Load [orders](data/orders.csv) today\n"
    assert rules.from_rendered(text, 1, 2, "ledger\nLoad orders").text.startswith("ledger")
    whole = rules.from_rendered(text, 1, 2, "something not there")
    assert whole.text == text.rstrip()


def test_nothing_selected_takes_the_line() -> None:
    anchor = rules.anchor_in(PLAN, 3, 5, 3, 5)
    assert anchor.text == "Check the totals for the north region."


def test_the_files_are_byte_stable() -> None:
    note = _note()
    text = rules.note_text(note)
    again = rules.parse_note(text)
    assert rules.note_text(again) == text
    assert note.file == "20261202T101500.000000Z-avery-lin-a1b2c3d4.toml"
    event = rules.Event("e1e2e3e4", note.id, "resolve", SAM, "2026-12-02T11:00:00.000000Z")
    assert rules.event_text(rules.parse_event(rules.event_text(event))) == rules.event_text(event)
    assert event.file.startswith("_events/20261202T110000")


def test_a_note_folded_with_its_events_in_order() -> None:
    note = _note()
    events = [
        rules.Event("e2", note.id, "resolve", SAM, "2026-12-02T11:00:00Z"),
        rules.Event("e1", note.id, "edit", AVERY, "2026-12-02T10:30:00Z", "Which totals, please?"),
        rules.Event("e3", note.id, "sent", AVERY, "2026-12-02T12:00:00Z"),
    ]
    folded = rules.fold([note], events)[note.id]
    assert (folded.words, folded.status, folded.resolved_by) == (
        "Which totals, please?",
        "resolved",
        "Sam Ortiz",
    )
    assert folded.sent == "2026-12-02T12:00:00Z"
    gone = rules.fold([note], [rules.Event("e4", note.id, "delete", AVERY, "2026-12-02T13:00:00Z")])
    assert gone[note.id].deleted


def test_the_agent_may_not_resolve_and_deletes_only_its_own() -> None:
    with pytest.raises(rules.AnnotationError):
        rules.may_resolve("agent")
    rules.may_resolve("user")
    agent = rules.agent_person("Claude Opus 5.5")
    persons = rules.Annotation(_note(), "x")
    with pytest.raises(rules.AnnotationError):
        rules.may_delete(persons, "agent", AVERY, agent)
    with pytest.raises(rules.AnnotationError, match="author"):
        rules.may_delete(persons, "user", SAM, agent)
    rules.may_delete(persons, "user", AVERY, agent)
    agents = rules.Annotation(_note(who=agent), "x")
    rules.may_delete(agents, "agent", AVERY, agent)
    rules.may_delete(agents, "user", SAM, agent)  # a person may delete an agent's note
    with pytest.raises(rules.AnnotationError):
        rules.may_delete(agents, "agent", AVERY, rules.agent_person("Another model"))
    with pytest.raises(rules.AnnotationError):
        rules.may_edit(persons, "agent", AVERY)


def test_the_agents_name_is_one_line_of_plain_text() -> None:
    assert rules.agent_name("Claude Opus 5.5") == "Claude Opus 5.5"
    assert rules.agent_name(None) is None
    for wrong in ("<b>Claude</b>", "x" * 61, "two\nlines", "[link](x)"):
        with pytest.raises(rules.AnnotationError):
            rules.agent_name(wrong)
        assert rules.agent_name(wrong, strict=False) is None
    person = rules.agent_person("Claude Opus 5.5")
    assert person.agent and person.name == "Claude Opus 5.5"
    assert rules.agent_person(None).name == "The agent"
