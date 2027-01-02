"""The built-in starter pack (docs/ideas.md, the starter pack, 2026-11-15): every starter reads, is in its
family, and fills; snippets' placeholders and how a value is written where it stands; the pack in the
app (read-only, Copy as your own, a snippet's form and its filled text) and for the agent."""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from starlette.testclient import TestClient

from swissarmybench.domain import snippets
from swissarmybench.domain.blades import FAMILIES, STARTERS, parse_blade, read_blade, write_blade
from swissarmybench.domain.snippets import SnippetError, fill, placeholders
from tests.conftest import AUTH, push

FOLDER = Path(__file__).resolve().parents[1] / "src" / "swissarmybench" / "starters"
# The base's starters: one pack, as the app lists it (Streamlit's went with it, 2026-12-03).
FILES = sorted(FOLDER.glob("*.blade.py"), key=lambda p: p.name)

# What a starter's placeholders are filled with in these tests: the made-up `orders` table's columns,
# the same names the Streamlit run tests make (tests/test_starters_streamlit.py).
VALUES: dict[str, str] = {
    "table": "orders",
    "column": "region",
    "measure": "Total Sales",
    "date table": "Date",
    "date column": "Date",
    "date period column": "Year",
    "date year column": "Year",
    "date month column": "Month",
    "group table": "Customer",
    "group column": "Region",
    "value column": "amount",
    "flag column": "shipped",
    "category column": "region",
    "number column": "amount",
    "search column": "product",
    "lines table": "lines",
}


def blades() -> list[dict[str, Any]]:
    return [read_blade(p.read_text(encoding="utf-8")) | {"file": p.name} for p in FILES]


def filled(blade: dict[str, Any]) -> str:
    return fill(blade["code"], blade["language"], VALUES)


# ===== the pack =====


def test_every_starter_reads_and_is_in_one_of_the_families_in_order() -> None:
    found = blades()
    assert len(found) == 63  # the HTML, Markdown and DAX snippets went (2027-01-01)
    counts = Counter(b["family"] for b in found)
    assert counts == {
        "Power BI": 13,
        "Dataverse": 2,
        "SharePoint": 5,
        "Excel": 3,
        "Files": 3,
        "Write": 37,
    }
    assert set(counts) == set(FAMILIES)
    names = [b["name"].casefold() for b in found]
    assert len(set(names)) == len(names)
    for blade in found:
        assert blade["description"] and len(blade["description"]) <= 90, blade["name"]
        parse_blade(blade)  # every save check passes
        here = next(f for f in FILES if f.name == blade["file"])
        assert write_blade(parse_blade(blade).to_json()) == here.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "path", [p for p in FILES if 'kind = "other"' in p.read_text(encoding="utf-8")], ids=lambda p: p.name
)
def test_a_python_starter_makes_one_function_and_its_settings_are_found(path: Path) -> None:
    blade = parse_blade(read_blade(path.read_text(encoding="utf-8")))
    tree = ast.parse(blade.code)
    functions = [s.name for s in tree.body if isinstance(s, ast.FunctionDef) and not s.name.startswith("_")]
    assert functions == [blade.variable], "the one public function is the blade's variable"
    if blade.family == "Power BI":
        from swissarmybench.domain.blades import detect_settings

        assert [(s.key, s.value) for s in detect_settings(blade.code)] == [("WORKSPACE", "Finance")]
    if blade.family == "Dataverse":
        from swissarmybench.domain.blades import detect_settings

        assert [(s.key, s.value) for s in detect_settings(blade.code)] == [("ENVIRONMENT", "Sales CRM")]


# ===== snippets: placeholders, and writing a value where it stands =====


def test_placeholders_are_read_from_their_names() -> None:
    found = placeholders(
        "'<<date table>>'[<<date year column: Year>>] <<measure>> <<name: by_{column}>> <<column>> "
        "<<label>> <<count: 10>> <<title>>"
    )
    assert [(p.name, p.kind, p.default, p.follows) for p in found] == [
        ("date table", "table", "", ""),
        ("date year column", "column", "Year", "date table"),
        ("measure", "measure", "", ""),
        ("name", "name", "by_{column}", "column"),
        ("column", "column", "", ""),
        ("label", "text", "", "column"),
        ("count", "number", "10", ""),
        ("title", "text", "", ""),
    ]
    assert found[1].label == "Date year column"


def test_defaults_names_and_labels_follow_the_column() -> None:
    text = "<<name: by_{column}>> = <<table>>['<<column>>']  # <<label>> <<plain name>>"
    assert snippets.resolved(text, "streamlit", {"table": "orders", "column": "order_date"}) == {
        "table": "orders",
        "column": "order_date",
        "label": "Order date",
        "plain name": "order_date",
        "name": "by_order_date",
    }
    with pytest.raises(SnippetError, match="Fill in Table"):
        fill(text, "streamlit", {"column": "x"})


def test_dax_doubles_the_quote_that_closes_each_place() -> None:
    text = """-- <<measure>> of '<<table>>'
EVALUATE ROW ( "<<measure>>", [<<measure>>], "n", <<count: 3>>, "t", COUNTROWS ( '<<table>>' ) )"""
    out = fill(text, "dax", {"measure": 'Say "hi" [x]', "table": "O'Brien"})
    assert (
        out
        == """-- Say "hi" [x] of 'O'Brien'
EVALUATE ROW ( "Say ""hi"" [x]", [Say "hi" [x]]], "n", 3, "t", COUNTROWS ( 'O''Brien' ) )"""
    )
    with pytest.raises(SnippetError, match="Count is a number"):
        fill(text, "dax", {"measure": "m", "table": "t", "count": "3; DROP"})


def test_python_takes_names_bare_and_text_inside_strings() -> None:
    text = 'x = <<table>>["<<column>>"]  # <<column>>\ny = f"<<label: {a}>>: {x}"\nz = \'<<label>>\''
    out = fill(text, "streamlit", {"table": "orders", "column": 'a"b\\c', "label": "It's {1}"})
    assert out == 'x = orders["a\\"b\\\\c"]  # a"b\\c\ny = f"It\\\'s {{1}}: {x}"\nz = \'It\\\'s {1}\''
    ast.parse(out)
    with pytest.raises(SnippetError, match="is a Python name or a number here"):
        fill(text, "streamlit", {"table": "orders; import os", "column": "c"})
    with pytest.raises(SnippetError, match="is a Python name"):
        fill(text, "streamlit", {"table": "class", "column": "c"})


def test_html_escapes_markup_and_takes_only_a_name_in_an_html_cells_braces() -> None:
    text = '<p title="<<label>>"><<label>></p>{{ <<table>> }}'
    assert fill(text, "html", {"label": '<b>"x"</b>', "table": "orders"}) == (
        '<p title="&lt;b&gt;&quot;x&quot;&lt;/b&gt;">&lt;b&gt;&quot;x&quot;&lt;/b&gt;</p>{{ orders }}'
    )
    with pytest.raises(SnippetError, match="is a Python name"):
        fill(text, "html", {"label": "x", "table": "orders }}<script>"})


def test_markdown_escapes_the_marks_that_format_and_takes_code_as_typed() -> None:
    text = "# <<title>>\n\n**{{ <<total name>> }}** in `<<column>>`"
    # A value reads as typed, but for the marks that would format, link, fill a name or become markup.
    values = {"title": "Made-up *sales*, 2026-01-31 [draft] <b>", "total name": "total", "column": "c"}
    out = fill(text, "markdown", values)
    assert out.startswith("# Made-up \\*sales\\*, 2026-01-31 \\[draft\\] &lt;b&gt;\n\n**{{ total }}**")
    # Inside a code span the value goes as it is (an underscore is not escaped there); no backtick.
    filled = fill(text, "markdown", {"title": "T", "total name": "total", "column": "order_date"})
    assert filled.endswith("in `order_date`")
    with pytest.raises(SnippetError, match="cannot hold a backtick"):
        fill(text, "markdown", {"title": "T", "total name": "total", "column": "a`b"})
    # Inside a Markdown cell's braces only a name, as in an HTML cell's; a typed value cannot make one.
    with pytest.raises(SnippetError, match="is a Python name"):
        fill(text, "markdown", {"title": "T", "total name": "x }} {{ y", "column": "c"})
    assert "{{" not in fill("<<title>>", "markdown", {"title": "{{ secret }}"})


def test_a_broken_placeholder_or_a_line_break_is_refused() -> None:
    with pytest.raises(SnippetError, match="Line 2: a placeholder is <<name>>"):
        snippets.check("ok\n<<Not Lowercase>>", "dax")
    with pytest.raises(SnippetError, match="is one line"):
        fill("<<title>>", "html", {"title": "a\nb"})
    with pytest.raises(SnippetError, match="language is one of"):
        snippets.check("x", "sql")


# ===== the pack in the app =====


def test_the_pack_is_listed_by_family_and_kept_apart_from_your_blades(client: TestClient) -> None:
    listed = client.get("/blades/starters", headers=AUTH).json()
    assert listed["pack"] == STARTERS
    families = [f["family"] for f in listed["families"]]
    assert families[: len(FAMILIES)] == list(FAMILIES)
    assert families[len(FAMILIES) :] == []  # Power Apps' went with it (2026-12-03)
    first = listed["families"][0]["blades"][0]
    assert first["source"] == "starter" and first["pack"] == STARTERS
    assert not {"DAX", "HTML", "Markdown"} & set(families)  # the app-page snippets went (2027-01-01)
    assert client.get("/blades", headers=AUTH).json()["blades"] == []  # your own list stays yours
    gone = client.get("/blades/DAX%20year%20to%20date", headers=AUTH)
    assert gone.status_code == 400 and "went with the app-page starters" in gone.text


def test_a_starter_is_read_only_and_copies_as_your_own(client: TestClient) -> None:
    name = "Excel%20make%20a%20workbook"
    starter = client.get(f"/blades/{name}", headers=AUTH).json()
    changed = client.put(f"/blades/{name}", json=starter | {"description": "mine"}, headers=AUTH)
    assert changed.status_code == 400 and "starter (read-only): Copy as your own" in changed.text
    assert "comes with the app" in client.delete(f"/blades/{name}", headers=AUTH).text
    copied = client.post(f"/blades/{name}/copy", headers=AUTH).json()
    assert copied["name"] == "Excel make a workbook copy" and copied["source"] == "saved"
    again = client.post(f"/blades/{name}/copy", headers=AUTH).json()
    assert again["name"] == "Excel make a workbook copy 2"
    named = client.post(f"/blades/{name}/copy", json={"name": "My sheets"}, headers=AUTH).json()
    assert named["name"] == "My sheets"
    mine = client.get("/blades/My%20sheets", headers=AUTH).json()
    assert (
        mine["code"] == starter["code"] and mine["family"] == "Excel" and mine["variable"] == "make_workbook"
    )
    edited = client.put("/blades/My%20sheets", json=mine | {"description": "mine"}, headers=AUTH)
    assert edited.status_code == 200
    assert {b["name"] for b in client.get("/blades", headers=AUTH).json()["blades"]} == {
        "Excel make a workbook copy",
        "Excel make a workbook copy 2",
        "My sheets",
    }
    taken = client.post(f"/blades/{name}/copy", json={"name": "My sheets"}, headers=AUTH)
    assert taken.status_code == 400 and "already exists" in taken.text


def test_a_snippet_gives_its_form_and_its_filled_text(client: TestClient) -> None:
    pushed = push(client, "orders", pa.table({"region": ["North", "South"], "amount": [1.5, 2.0]}))
    assert pushed.status_code == 200, pushed.text
    form = client.get("/blades/SQLite%20write/snippet", headers=AUTH).json()
    assert form["language"] == "python"
    refused = client.post("/blades/SQLite%20write/snippet", json={"values": {}}, headers=AUTH)
    assert refused.status_code == 400 and "Fill in Connection" in refused.text
    assert "nothing to run" in client.post("/blades/SQLite%20write/test", headers=AUTH).text
