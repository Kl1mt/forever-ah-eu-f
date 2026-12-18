"""Every recorded fixture parses and has the shape FACTS.md section 2 describes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import orjson
import pytest

from fah.verify import stream_stats
from tests.conftest import FIXTURES

TIME_LEFT = {"SHORT", "MEDIUM", "LONG", "VERY_LONG"}


def load(name: str) -> dict[str, Any]:
    data = orjson.loads((FIXTURES / name).read_bytes())
    assert isinstance(data, dict)
    return data


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.name)
def test_fixture_parses_and_is_small(path: Path) -> None:
    assert path.stat().st_size < 200_000
    assert isinstance(orjson.loads(path.read_bytes()), dict)


def test_expected_fixtures_present() -> None:
    names = {p.name for p in FIXTURES.glob("*.json")}
    for required in (
        "auctions_111.json",
        "commodities_111.json",
        "ruleset_index.json",
        "house_index.json",
        "profession_index.json",
    ):
        assert required in names
    # 3 from P01, item_3041 from P03, item_14526 (a recipe item's skill) from P09
    assert sum(n.startswith("item_") for n in names) == 5
    assert "search_item_class9.json" in names
    # P03: a commodity, a weapon, all three coins, no sell price, a recipe, a 404, a suffix;
    # P15: a set piece (16680)
    assert sum(n.startswith("wowhead_") for n in names) == 8
    assert any(n.startswith("item_") and n.endswith("_404.json") for n in names)
    assert any(n.startswith("skill_tier_") for n in names)
    assert sum(n.startswith("recipe_") for n in names) == 3


def test_auctions_rows() -> None:
    rows = load("auctions_111.json")["auctions"]
    assert len(rows) == 300
    for r in rows:
        assert {"id", "item", "quantity", "time_left", "buyout"} <= r.keys()
        assert r["quantity"] == 1
        assert r["time_left"] in TIME_LEFT
        assert set(r) <= {"id", "item", "quantity", "time_left", "buyout", "bid"}
        assert set(r["item"]) <= {"id", "bonus_lists", "modifiers", "context"}


def test_commodity_rows() -> None:
    rows = load("commodities_111.json")["auctions"]
    assert len(rows) == 300
    for r in rows:
        assert set(r) == {"id", "item", "quantity", "time_left", "unit_price"}
        assert set(r["item"]) == {"id"}
        assert r["quantity"] >= 1 and r["unit_price"] >= 1
    s = stream_stats("commodities", rows)
    assert s.distinct_auction_ids == 300


def test_indexes() -> None:
    rulesets = {r["id"] for r in load("ruleset_index.json")["rulesets"]}
    assert {1, 2, 3, 15} <= rulesets
    houses = {h["id"] for h in load("house_index.json")["auctions"]}
    assert {111, 114, 117} <= houses


def test_item_and_recipe_shapes() -> None:
    for path in FIXTURES.glob("item_*.json"):
        data = orjson.loads(path.read_bytes())
        if path.name.endswith("_404.json"):
            assert data["status"] == 404
            continue
        assert {
            "id",
            "name",
            "sell_price",
            "purchase_price",
            "purchase_quantity",
            "is_stackable",
            "item_class",
            "item_subclass",
            "quality",
        } <= data.keys()
    for path in FIXTURES.glob("recipe_*.json"):
        data = orjson.loads(path.read_bytes())
        assert {"id", "name", "reagents", "crafted_item", "crafted_quantity"} <= data.keys()
