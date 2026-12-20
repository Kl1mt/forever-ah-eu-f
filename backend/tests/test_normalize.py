from __future__ import annotations

from typing import Any

import orjson
import pytest

from fah.pipeline.normalize import NORM_SCHEMA, SchemaDriftError, bonus_key, normalize
from tests.conftest import FIXTURES


def _auc(**kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": 1,
        "item": {"id": 100},
        "buyout": 500,
        "quantity": 1,
        "time_left": "LONG",
    }
    row.update(kw)
    return row


def _com(**kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": 1,
        "item": {"id": 200},
        "quantity": 20,
        "unit_price": 40,
        "time_left": "SHORT",
    }
    row.update(kw)
    return row


def test_fixture_auctions() -> None:
    body = (FIXTURES / "auctions_111.json").read_bytes()
    frame, stats = normalize(body, "auctions")
    assert frame.schema == NORM_SCHEMA
    assert stats.n_raw == 300 and frame.height == 300
    assert stats.duplicate_ids == 0
    assert stats.unknown_keys == {}
    assert frame["unit_price"].null_count() == 0
    assert set(frame["time_left"].unique()) <= {0, 1, 2, 3}
    first = frame.filter(frame["auction_id"] == 628081321).row(0, named=True)
    assert first["bonus_key"] == "12735"
    assert orjson.loads(first["extra"]) == {
        "context": 1,
        "modifiers": [{"type": 28, "value": 4550}],
    }
    # sorted by item, bonus key, price
    assert frame.equals(
        frame.sort(["item_id", "bonus_key", "unit_price", "auction_id"], nulls_last=True)
    )


def test_fixture_commodities() -> None:
    body = (FIXTURES / "commodities_111.json").read_bytes()
    frame, stats = normalize(body, "commodities")
    assert frame.height == 300 and stats.unknown_keys == {}
    assert (frame["bonus_key"] == "").all()
    assert frame["bid"].null_count() == 300
    row = frame.filter(frame["auction_id"] == 628081759).row(0, named=True)
    assert (row["item_id"], row["qty"], row["unit_price"], row["time_left"]) == (11176, 6, 2235, 0)
    assert row["extra"] is None


def test_no_buyout_and_bid_only() -> None:
    rows = [
        _auc(id=1, buyout=0, bid=300),  # buyout 0 means none
        _auc(id=2, bid=250, buyout=None),  # bid only
        _auc(id=3, buyout=None),  # neither: dropped
        _auc(id=4, buyout=0),  # neither (0 buyout, no bid): dropped
    ]
    for r in rows:
        if r["buyout"] is None:
            del r["buyout"]
    frame, stats = normalize({"auctions": rows}, "auctions")
    assert frame["auction_id"].to_list() == [1, 2]
    assert frame["unit_price"].to_list() == [None, None]
    assert frame["bid"].to_list() == [300, 250]
    assert stats.dropped_no_price == 2


def test_bonus_lists_sorted() -> None:
    assert bonus_key([12722, 101]) == "101.12722"
    assert bonus_key([]) == ""
    assert bonus_key(None) == ""
    frame, _ = normalize(
        {"auctions": [_auc(item={"id": 5, "bonus_lists": [9, 3, 70]})]}, "auctions"
    )
    assert frame["bonus_key"].to_list() == ["3.9.70"]


def test_qty_gt1_auction() -> None:
    frame, stats = normalize({"auctions": [_auc(quantity=3, buyout=1000)]}, "auctions")
    assert frame["unit_price"].to_list() == [333]  # floor
    assert stats.qty_gt1_auctions == 1


def test_unknown_keys_kept_in_extra() -> None:
    row = _com(new_field="x", item={"id": 200, "shiny": True, "bonus_lists": [1]})
    frame, stats = normalize({"auctions": [row]}, "commodities")
    assert stats.unknown_keys == {"new_field": 1, "item.shiny": 1, "item.bonus_lists": 1}
    assert orjson.loads(frame["extra"][0]) == {
        "item.bonus_lists": [1],
        "item.shiny": True,
        "new_field": "x",
    }
    assert frame["bonus_key"][0] == ""


@pytest.mark.parametrize(
    ("payload", "kind", "match"),
    [
        ({"auctions": [_auc(time_left="FOREVER")]}, "auctions", "time_left"),
        ({"auctions": [_com(unit_price=-1)]}, "commodities", "negative"),
        ({"auctions": [_auc(bid=-5)]}, "auctions", "negative"),
        ({"auctions": [_com(unit_price=None)]}, "commodities", "integer"),
        ({"auctions": [{"id": 1, "item": {"id": 2}, "quantity": 1}]}, "commodities", "required"),
        ({"auctions": [_auc(item={"name": "x"})]}, "auctions", "item"),
        ({"results": []}, "auctions", "auctions"),
        ({"auctions": {}}, "auctions", "auctions"),
        ({"auctions": [_auc(quantity=0)]}, "auctions", "quantity"),
    ],
)
def test_drift(payload: dict[str, Any], kind: Any, match: str) -> None:
    with pytest.raises(SchemaDriftError, match=match):
        normalize(payload, kind)


@pytest.mark.parametrize(
    ("kind", "key"),
    [
        *[("auctions", k) for k in ("id", "item", "quantity", "time_left")],
        *[("commodities", k) for k in ("id", "item", "quantity", "time_left", "unit_price")],
    ],
)
def test_every_required_key_is_required(kind: Any, key: str) -> None:
    """Spec 01 section 4: "Each row has the required keys for its kind." (P15, area A:
    the tests and the drift drill removed `unit_price` only.) A row without one of them
    is drift, and the error names the key."""
    row = _auc() if kind == "auctions" else _com()
    normalize({"auctions": [row]}, kind)  # complete: accepted
    del row[key]
    with pytest.raises(SchemaDriftError, match=f"required key '{key}'"):
        normalize({"auctions": [row]}, kind)


def test_buyout_and_bid_are_optional_on_an_auction() -> None:
    """Spec 03 section 1: `unit_price` is NULL without a buyout, `bid` is the bid; a row
    with neither is dropped and counted (not drift)."""
    rows = [_auc(id=1), _auc(id=2, buyout=None, bid=7), _auc(id=3, buyout=None)]
    for r in rows[1:]:
        del r["buyout"]
    frame, stats = normalize({"auctions": rows}, "auctions")
    got = frame.sort("auction_id").select("auction_id", "unit_price", "bid").rows()
    assert got == [(1, 500, None), (2, None, 7)]
    assert stats.dropped_no_price == 1


@pytest.mark.parametrize("kind", ["auctions", "commodities"])
def test_time_left_codes(kind: Any) -> None:
    """Spec 03 section 1: `time_left` is 0 SHORT, 1 MEDIUM, 2 LONG, 3 VERY_LONG. (The
    recorded fixtures hold SHORT only.)"""
    names = ["SHORT", "MEDIUM", "LONG", "VERY_LONG"]
    make = _auc if kind == "auctions" else _com
    rows = [make(id=i + 1, time_left=name) for i, name in enumerate(names)]
    frame, _ = normalize({"auctions": rows}, kind)
    assert frame.sort("auction_id")["time_left"].to_list() == [0, 1, 2, 3]


def test_empty_list() -> None:
    frame, _ = normalize({"auctions": []}, "auctions")
    assert frame.height == 0 and frame.schema == NORM_SCHEMA
    frame, _ = normalize({"auctions": []}, "auctions", prev_n_rows=0)
    assert frame.height == 0
    with pytest.raises(SchemaDriftError, match="empty"):
        normalize({"auctions": []}, "auctions", prev_n_rows=1200)


def test_bonus_key_examples_of_the_spec() -> None:
    """Spec 03 section 1: the `bonus_lists` integers "sorted ascending and joined with
    `.` (for example `12722`, or `101.12722`); empty string when absent". (P15, area K:
    the one-number example had no test.)"""
    assert bonus_key([12722]) == "12722"
    assert bonus_key([12722, 101]) == "101.12722"
    frame, _ = normalize({"auctions": [_auc(item={"id": 5, "bonus_lists": [12722]})]}, "auctions")
    assert frame["bonus_key"].to_list() == ["12722"]
    frame, _ = normalize({"auctions": [_auc(item={"id": 5})]}, "auctions")
    assert frame["bonus_key"].to_list() == [""]
