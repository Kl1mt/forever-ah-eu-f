from __future__ import annotations

from collections import Counter
from pathlib import Path

import httpx
import orjson

from fah.blizzard.client import BlizzardClient
from fah.config import Secret
from fah.verify import (
    pick_name,
    sample_item_ids,
    stream_stats,
    time_left_shares,
    trim_snapshot,
)

LM = "Tue, 15 Dec 2026 10:03:12 GMT"

AUCTIONS = [
    {
        "id": 1,
        "item": {"id": 10, "bonus_lists": [5]},
        "buyout": 100,
        "quantity": 1,
        "time_left": "LONG",
    },
    {"id": 2, "item": {"id": 11}, "buyout": 200, "bid": 150, "quantity": 1, "time_left": "SHORT"},
    {"id": 3, "item": {"id": 20}, "buyout": 300, "quantity": 1, "time_left": "VERY_LONG"},
]
COMMODITIES = [
    {"id": 7, "item": {"id": 20}, "quantity": 20, "unit_price": 5, "time_left": "LONG"},
    {"id": 8, "item": {"id": 21}, "quantity": 3, "unit_price": 9, "time_left": "MEDIUM"},
]


def test_stream_stats() -> None:
    s = stream_stats("auctions", AUCTIONS)
    assert s.rows == 3
    assert s.row_keys["bid"] == 1
    assert s.share("buyout") == 1.0
    assert s.share("bonus_lists", on_item=True) == 1 / 3
    assert s.max_quantity == 1 and s.quantity_not_one == 0
    assert s.item_ids == {10, 11, 20}
    assert s.distinct_auction_ids == 3
    c = stream_stats("commodities", COMMODITIES)
    assert c.max_quantity == 20 and c.quantity_not_one == 2


def test_time_left_shares_order() -> None:
    shares = time_left_shares(Counter({"LONG": 3, "SHORT": 1}))
    assert list(shares) == ["SHORT", "LONG"]
    assert shares["LONG"] == 0.75


def test_helpers() -> None:
    assert pick_name({"de_DE": "Leinenstoff", "en_GB": "Linen Cloth"}) == "Linen Cloth"
    assert pick_name({"en_US": "A", "en_GB": "B"}) == "A"
    assert pick_name("x") == "x"
    assert sample_item_ids(range(100), 5) == sample_item_ids(range(100), 5)
    assert len(sample_item_ids(range(3), 5)) == 3
    assert len(trim_snapshot({"auctions": list(range(500)), "x": 1}, 300)["auctions"]) == 300


def fake_api(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.url.host == "oauth.battle.net":
        return httpx.Response(200, json={"access_token": "tok-abc", "expires_in": 86399})
    if request.headers.get("If-Modified-Since") == LM:
        return httpx.Response(304, headers={"Last-Modified": LM})
    lm = {"Last-Modified": LM}
    routes: dict[str, object] = {
        "/data/wow/ruleset/index": {"rulesets": [{"id": 2, "name": {"en_US": "Normal"}}]},
        "/data/wow/ruleset/2": {"id": 2, "name": "Normal", "status": {"type": "UP"}},
        "/data/wow/ruleset/2/auctions/": {"auctions": [{"id": 111, "name": {"en_US": "Alliance"}}]},
        "/data/wow/item/10": {"id": 10, "name": {"en_US": "Ten"}, "sell_price": 3},
        "/data/wow/item/20": {"id": 20, "name": {"en_US": "Twenty"}},
        "/data/wow/item/21": {"id": 21, "name": {"en_US": "TwentyOne"}},
        "/data/wow/profession/index": {"professions": [{"id": 164, "name": "Blacksmithing"}]},
        "/data/wow/profession/164": {"id": 164, "skill_tiers": [{"id": 2477, "name": "BS"}]},
        "/data/wow/profession/164/skill-tier/2477": {
            "categories": [{"name": "c", "recipes": [{"id": 1}, {"id": 2}, {"id": 3}]}]
        },
    }
    for rid in (1, 2, 3):
        routes[f"/data/wow/recipe/{rid}"] = {"id": rid, "name": "r", "reagents": [{}]}
    for rs in (1, 2):
        routes[f"/data/wow/ruleset/{rs}/auctions/111"] = {"auctions": AUCTIONS}
        routes[f"/data/wow/ruleset/{rs}/auctions/111/commodities"] = {"auctions": COMMODITIES}
    if path in routes:
        return httpx.Response(200, content=orjson.dumps(routes[path]), headers=lm)
    return httpx.Response(404)


def test_run_verify_end_to_end(tmp_path: Path) -> None:
    from fah.verify import run_verify

    client = BlizzardClient(
        "id", Secret("s3cret"), transport=httpx.MockTransport(fake_api), sleep=lambda s: None
    )
    report = tmp_path / "report.md"
    fixtures = tmp_path / "fx"
    text = run_verify(client, report, fixtures, houses=(111,))
    assert report.read_text() == text
    assert "| 111 | auctions | 200 | 3 |" in text
    assert "304 (0 B)" in text
    assert "| 2 | Normal | UP |" in text
    names = {p.name for p in fixtures.iterdir()}
    assert {
        "ruleset_index.json",
        "house_index.json",
        "auctions_111.json",
        "commodities_111.json",
        "profession_index.json",
        "profession_164.json",
        "skill_tier_164_2477.json",
        "recipe_1.json",
        "recipe_3.json",
        "item_11_404.json",
    } <= names
    assert sum(1 for n in names if n.startswith("item_")) == 3
    for p in fixtures.iterdir():
        assert "tok-abc" not in p.read_text()
        assert "s3cret" not in p.read_text()
