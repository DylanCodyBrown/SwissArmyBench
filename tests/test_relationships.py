"""Relationship models: parse, merge, the ERD text, the routes and the shared library."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from starlette.testclient import TestClient

from swissarmybench.domain.relationships import (
    Candidate,
    is_identifier,
    merge,
    mermaid_erd,
    parse_model,
    suggest,
)
from tests.conftest import AGENT, AUTH, grid_id, push

MODEL: dict[str, Any] = {
    "name": "shop",
    "description": "Orders and customers",
    "tables": {"orders": {"primary_key": ["order_id"]}, "customers": {"primary_key": "customer_id"}},
    "relationships": [
        {"from": "orders", "from_columns": ["cust"], "to": "customers", "to_columns": ["customer_id"]}
    ],
}


def test_a_model_parses_merges_and_answers_the_join() -> None:
    model = parse_model(MODEL)
    assert model.keys == {"orders": ("order_id",), "customers": ("customer_id",)}
    assert model.between("orders", "customers") == [("cust", "customer_id")]
    assert model.between("customers", "orders") == [("customer_id", "cust")]  # either way round
    assert model.between("orders", "orders") == [("order_id", "order_id")]  # two copies: the key
    later = parse_model({"name": "fix", "tables": {"orders": {"primary_key": ["order_id", "line"]}}})
    merged = merge(model, later)
    assert merged.keys["orders"] == ("order_id", "line") and len(merged.relationships) == 1


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        ({"tables": {"bad name!": {}}}, "dataset name"),
        (
            {"relationships": [{"from": "a", "from_columns": ["x", "y"], "to": "b", "to_columns": ["x"]}]},
            "as many",
        ),
        (
            {
                "relationships": [
                    {"from": "a", "from_columns": "x", "to": "b", "to_columns": "x", "kind": "lots"}
                ]
            },
            "kind",
        ),
    ],
)
def test_a_bad_model_says_why(bad: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        parse_model(bad)


def test_the_erd_marks_keys_and_joins() -> None:
    text = mermaid_erd(parse_model(MODEL), {"orders": [("order_id", "BIGINT"), ("cust", "VARCHAR")]})
    assert text.startswith("erDiagram")
    assert "bigint order_id PK" in text and "varchar cust FK" in text
    assert 'orders }o--|| customers : ""' in text  # crow's feet, no column names on the line
    noted = parse_model(
        MODEL | {"relationships": [MODEL["relationships"][0] | {"note": 'two "rows" orphaned'}]}
    )
    assert "orders }o--|| customers : \"two 'rows' orphaned\"" in mermaid_erd(noted, {})


def test_the_erd_marks_fk_only_on_the_referring_side() -> None:
    # The referenced key is PK only (never PK,FK); the many side's column is FK.
    model = parse_model(
        {
            "tables": {"customers": {}, "orders": {"primary_key": ["order_id"]}, "lines": {}},
            "relationships": [
                {
                    "from": "orders",
                    "from_columns": ["cust_key"],
                    "to": "customers",
                    "to_columns": ["cust_key"],
                },
                {
                    "from": "orders",
                    "from_columns": ["order_id"],
                    "to": "lines",
                    "to_columns": ["order_id"],
                    "kind": "one-to-many",
                },
            ],
        }
    )
    text = mermaid_erd(model, {})
    assert "key cust_key PK" in text.split("customers {")[1].split("}")[0]
    assert "PK,FK" not in text
    orders = text.split("orders {")[1].split("}")[0]
    assert "key order_id PK" in orders and "key cust_key FK" in orders
    assert "key order_id FK" in text.split("lines {")[1].split("}")[0]
    # A declared key that also refers elsewhere (a 1:1 extension table) is both.
    ext = parse_model(
        {
            "tables": {"customers": {"primary_key": ["id"]}, "profiles": {"primary_key": ["id"]}},
            "relationships": [
                {
                    "from": "profiles",
                    "from_columns": ["id"],
                    "to": "customers",
                    "to_columns": ["id"],
                    "kind": "one-to-one",
                }
            ],
        }
    )
    text = mermaid_erd(ext, {})
    assert "key id PK,FK" in text.split("profiles {")[1] and "key id PK\n" in text.split("customers {")[1]


def test_the_routes_merge_replace_and_draw(client: TestClient) -> None:
    grid_id(push(client, "orders", pa.table({"order_id": [1, 2], "cust": ["a", "b"]})))
    # An agent may set relationships: keys and joins are metadata, not cell values.
    set_ = client.post("/relationships", json={"model": MODEL}, headers=AGENT)
    assert set_.status_code == 200 and set_.json()["tables"]["orders"]["primary_key"] == ["order_id"]
    bad = client.post("/relationships", json={"model": {"tables": {"x y": {}}}}, headers=AUTH)
    assert bad.status_code == 400
    erd = client.get("/relationships/erd", headers=AUTH).json()
    assert erd["tables"] == ["orders"] and "order_id PK" in erd["mermaid"]  # open tables only
    assert erd["mermaid"].startswith("erDiagram")
    cleared = client.post("/relationships", json={"model": {"name": "empty"}, "replace": True}, headers=AUTH)
    assert cleared.json()["relationships"] == []


def test_the_package_ships_no_models(client: TestClient) -> None:
    # The team's models no longer ship in the package: models come from a person's own folder
    # (next test), and later from relationship autodetection.
    library = client.get("/relationships/library", headers=AUTH).json()
    assert library["problems"] == []
    assert client.post("/relationships/library/nope", headers=AUTH).status_code == 404


def test_a_personal_library_folder_adds_models(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "team_models"
    folder.mkdir()
    (folder / "shop.json").write_text(json.dumps(MODEL), encoding="utf-8")
    (folder / "broken.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("SWISSARMYBENCH_MODELS", str(folder))
    library = client.get("/relationships/library", headers=AUTH).json()
    assert "shop" in [m["name"] for m in library["models"]]
    assert any("broken.json" in p for p in library["problems"])


def test_a_star_schema_draws_with_its_hub_in_the_middle() -> None:
    """Every other spoke is written from the hub's side (ends swapped), so half rank above it."""
    spokes = [
        {"from": f"fact_{n}", "from_columns": ["k"], "to": "hub", "to_columns": ["k"], "kind": "many-to-one"}
        for n in range(4)
    ]
    text = mermaid_erd(
        parse_model({"name": "star", "tables": {"hub": {"primary_key": ["k"]}}, "relationships": spokes}), {}
    )
    lines = [line.strip() for line in text.splitlines() if "--" in line]
    assert lines == [
        'fact_0 }o--|| hub : ""',
        'hub ||--o{ fact_1 : ""',
        'fact_2 }o--|| hub : ""',
        'hub ||--o{ fact_3 : ""',
    ]


# ===== finding 23 (the owner, 2026-11-29: "All four") =====


def test_a_join_on_a_date_a_plain_number_or_free_text_is_only_offered() -> None:
    def made_up(column: str, family: str, to_table: str = "customers") -> Candidate:
        return Candidate("top", (column,), to_table, (column,), 10, 10, 10, True, True, 0, (family, family))

    found = {s.relationship.from_columns[0]: s for s in suggest(
        [made_up("customer_id", "integer"), made_up("joined", "date"), made_up("name", "text"),
         made_up("visits", "integer", "people"), made_up("product", "text", "products"),
         made_up("customer", "integer")]
    )}  # fmt: skip
    assert found["customer_id"].held == ""
    assert found["joined"].held.startswith("joined is a date")
    assert "free text" in found["name"].held and "a number" in found["visits"].held
    assert "free text" in found["product"].held and found["customer"].held == ""
    assert found["joined"].to_json()["held"] and found["customer_id"].to_json()["held"] is None
    # Identifier columns first: the held ones come after, and never take the active path.
    order = [
        s.relationship.from_columns[0]
        for s in suggest([made_up("joined", "date"), made_up("customer_id", "integer")])
    ]
    assert order == ["customer_id", "joined"]
    pair = suggest([made_up("joined", "date"), made_up("customer_id", "integer")])
    assert next(s for s in pair if s.held).relationship.active is False


def test_the_erd_shows_every_column_keys_first() -> None:
    columns = {
        "orders": [("note", "VARCHAR"), ("order_id", "BIGINT"), ("cust", "VARCHAR"), ("amount", "DOUBLE")]
    }
    box = mermaid_erd(parse_model(MODEL), columns).split("orders {")[1].split("}")[0].split("\n")
    names = [line.split()[1] for line in box if line.strip()]
    assert names == ["order_id", "cust", "note", "amount"]
    wide = {"orders": [("order_id", "BIGINT")] + [(f"c{i}", "INTEGER") for i in range(40)]}
    assert "and 17_more" in mermaid_erd(parse_model(MODEL), wide)


def test_find_relationships_holds_the_date_and_the_name_on_the_sample_store(client: TestClient) -> None:
    assert client.post("/samples/store", json={}, headers=AUTH).status_code == 200
    made = "SELECT c.customer_id, c.name, c.joined FROM customers c ORDER BY customer_id LIMIT 10"
    assert client.post("/datasets/top_customers/query", json={"sql": made}, headers=AUTH).status_code == 200
    answer = client.post("/relationships/find", json={}, headers=AUTH).json()
    assert answer["keys"]["customers"] == ["customer_id"]  # never the held join's date or name
    found = answer["suggestions"]
    by = {(s["from"], s["from_columns"][0], s["to"]): s for s in found}
    assert by[("orders", "customer_id", "customers")]["held"] is None
    assert by[("top_customers", "joined", "customers")]["held"]
    assert by[("top_customers", "name", "customers")]["held"]
    assert [s["held"] is None for s in found] == sorted([s["held"] is None for s in found], reverse=True)


# ===== an identifier: the one rule (moved here from the analyses, 2027-01-01) =====


@pytest.mark.parametrize(
    "name",
    ["id", "ID", "order_id", "orderId", "OrderID", "customer key", "row_uuid", "Guid", "account-id"],
)
def test_a_column_named_like_an_identifier_is_one(name: str) -> None:
    assert is_identifier(name, "BIGINT") and is_identifier(name, "VARCHAR")


@pytest.mark.parametrize("name", ["invoice_number", "account_no", "zip_code", "Phone Number", "store_nr"])
def test_a_number_column_named_like_a_code_is_an_identifier(name: str) -> None:
    assert is_identifier(name, "INTEGER")
    assert not is_identifier(name, "VARCHAR")  # as text it is a label: its values decide


@pytest.mark.parametrize(
    "name", ["paid", "valid", "idea", "keyboard", "monkey", "width", "amount", "grid", "number_of_units"]
)
def test_a_name_that_only_holds_the_letters_is_not_an_identifier(name: str) -> None:
    assert not is_identifier(name, "BIGINT")


def test_every_row_different_makes_whole_numbers_and_text_identifiers_but_not_measures() -> None:
    assert is_identifier("ticket", "BIGINT", filled=500, distinct=500)
    assert is_identifier("email", "VARCHAR", filled=500, distinct=500)
    assert not is_identifier("ticket", "BIGINT", filled=500, distinct=499)
    assert not is_identifier("price", "DOUBLE", filled=500, distinct=500)  # a measure may never repeat
    assert not is_identifier("price", "DECIMAL(10,2)", filled=500, distinct=500)
    assert not is_identifier("day", "DATE", filled=500, distinct=500)
    assert not is_identifier("units", "INTEGER", filled=12, distinct=12)  # too few rows to tell
