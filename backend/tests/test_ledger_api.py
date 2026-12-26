"""Ledger endpoints (P10 task 2): trades, CSV, positions, profit, net worth, wallet; what they
do with the trades of the addon's import (P18)."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.api import opportunities
from fah.api.ledger import advice_for
from fah.ledger import core, store
from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]
pytestmark = pytest.mark.db


@pytest.fixture
def pair(two: Two) -> Two:  # noqa: F811 - the imported fixture
    return two


def _post(c: TestClient, url: str, body: Any, status: int = 201) -> Any:
    r = c.post(url, json=body)
    assert r.status_code == status, r.text
    return r.json()


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, (url, r.text)
    return r.json()


def _trade(side: str, qty: int, unit: int | None = None, **kw: Any) -> dict[str, Any]:
    return {
        "side": side,
        "qty": qty,
        "unit_price": unit,
        "house_id": 111,
        "sku_id": 1,
        "ts": kw.pop("ts", "2026-12-10T12:00:00Z"),
        **kw,
    }


def test_trades_positions_and_profit(pair: Two) -> None:
    a, b, _ = pair
    _post(a, "/api/trades", _trade("buy", 10, 100, ts="2026-12-10T10:00:00Z", strategy="dip"))
    _post(a, "/api/trades", _trade("buy", 10, 120, ts="2026-12-10T11:00:00Z"))
    sale = _post(a, "/api/trades", _trade("sell", 15, 150))["trade_ids"][0]
    got = _get(a, "/api/trades")
    assert got["total"] == 3
    first = got["items"][0]
    assert (first["trade_id"], first["cut"], first["realized"]) == (sale, 112, 538)
    assert first["name"] == "Item 1"

    # selling more than held is refused and writes nothing
    r = a.post("/api/trades", json=_trade("sell", 6, 150, ts="2026-12-10T13:00:00Z"))
    assert r.status_code == 400 and "only 5 are held" in r.json()["error"]
    assert _get(a, "/api/trades")["total"] == 3

    pos = _get(a, "/api/positions")
    (p,) = pos["items"]
    assert (p["qty"], p["avg_cost"], p["cost_basis"]) == (5, 120, 600)
    adv = p["advice"]  # sku 1 has statistics and a book in the P08 seed
    assert adv["option"]["name"] in ("now", "fair", "peak", "vendor") and adv["reason"]
    assert {o["name"] for o in adv["options"]} >= {"now", "vendor"}
    with pytest.MonkeyPatch.context() as mp:  # an item no vendor takes (spec 01 section 6)
        mp.setattr("fah.api.ledger.VENDOR_REFUSES", {1: "Item 1"})
        (q,) = _get(a, "/api/positions")["items"]
    assert "vendor" not in {o["name"] for o in q["advice"]["options"]}
    assert "no_history" not in adv["flags"]
    assert pos["totals"]["cost_basis"] == 600

    pnl = _get(a, "/api/pnl?group=strategy&from=2026-12-01&to=2026-12-31")
    assert pnl["total"] == 538
    assert sum(r["profit"] for r in pnl["rows"]) == 538
    assert {r["key"] for r in pnl["rows"]} == {"dip", None}
    by_item = _get(a, "/api/pnl?group=item&from=2026-12-01&to=2026-12-31")
    assert by_item["rows"][0]["name"] == "Item 1"

    # deleting the first buy: the sale now spans the 120 lot and fails -> refused
    buy1 = got["items"][2]["trade_id"]
    r = a.delete(f"/api/trades/{buy1}")
    assert r.status_code == 400
    # editing the sale down to 10 units, then deleting the first buy recomputes profit
    edit = _trade("sell", 10, 150)
    assert a.put(f"/api/trades/{sale}", json=edit).status_code == 200
    assert a.delete(f"/api/trades/{buy1}").status_code == 200
    assert _get(a, "/api/pnl?from=2026-12-01&to=2026-12-31")["total"] == 1425 - 1200

    # a cancelled listing: its deposit is in the profit of the item, and named there
    _post(a, "/api/trades", _trade("deposit_lost", 1, total=3, ts="2026-12-10T14:00:00Z"))
    (row,) = _get(a, "/api/pnl?group=item&from=2026-12-01&to=2026-12-31")["rows"]
    assert (row["qty"], row["proceeds"], row["cost"]) == (10, 1425, 1203)
    assert (row["deposits_lost"], row["profit"]) == (3, 222)

    # bob sees nothing of it; the admin can read bob's ledger, bob cannot read the admin's
    assert _get(b, "/api/trades")["total"] == 0
    assert _get(b, "/api/trades?user=1", 403)
    _post(b, "/api/trades", _trade("buy", 2, 50))
    assert _get(a, "/api/positions?user=2")["items"][0]["qty"] == 2
    assert b.delete(f"/api/trades/{sale}").status_code == 404


@pytest.mark.parametrize(
    "view", ["trades", "positions", "pnl", "networth", "advice-scores", "opportunities"]
)
def test_one_ledger_is_in_memory_at_a_time(pair: Two, view: str) -> None:
    """The Dashboard asks for four views at once, the Inventory page for six, and each loads all
    trades. Those of a year would not fit into the memory of the API four times."""
    with ThreadPoolExecutor(1) as pool:
        with store._one:
            answer = pool.submit(_get, pair[0], f"/api/{view}")
            with pytest.raises(TimeoutError):
                answer.result(0.2)
        answer.result()


def test_form_validation(pair: Two) -> None:
    a, _, _ = pair
    for body, msg in [
        (_trade("steal", 1, 1), "side"),
        (_trade("buy", 0, 1), "quantity"),
        (_trade("buy", -1, 1), "positive"),
        (_trade("buy", 1, None), "unit price or a total"),
        (_trade("buy", 1, 1, house_id=999), "house_id"),
        (_trade("buy", 1, 1, sku_id=987654), "unknown sku"),
        (_trade("move", 1, 0), "destination"),
        (_trade("buy", 1, 1, ts="2099-01-01T00:00:00Z"), "future"),
        (_trade("buy", 1, 1, strategy="magic"), "strategy"),
    ]:
        r = a.post("/api/trades", json=body)
        assert r.status_code == 400 and msg in r.json()["error"], (body, r.text)
    # total given: unit price derived; item id instead of sku
    _post(a, "/api/trades", {**_trade("buy", 3, None, total=100), "sku_id": None, "item_id": 2})
    t = _get(a, "/api/trades")["items"][0]
    assert (t["sku_id"], t["unit_price"], t["total"]) == (2, 33, 100)


def test_csv_round_trip_and_dry_run(pair: Two) -> None:
    a, b, _db = pair
    _post(a, "/api/trades", _trade("buy", 10, 100, ts="2026-12-10T10:00:00Z", note='a, "q"'))
    _post(
        a,
        "/api/trades",
        _trade(
            "buy",
            5,
            None,
            total=999,
            ts="2026-12-10T10:30:00Z",
            house_id=117,
            sku_id=2,
            move_to=111,
        ),
    )
    _post(a, "/api/trades", _trade("sell", 4, 150, ts="2026-12-11T10:00:00Z", sku_id=2))
    _post(a, "/api/trades", _trade("deposit_lost", 1, None, total=33, ts="2026-12-11T11:00:00Z"))
    _post(a, "/api/trades", _trade("adjust", -2, 0, ts="2026-12-12T09:00:00.123456Z"))
    text = a.get("/api/trades/export").text
    assert text.splitlines()[0].startswith("ts,house_id,sku_id,item_id,item_name,side")
    assert len(text.splitlines()) == 7

    dry = b.post("/api/trades/import?dry_run=true", content=text.encode())
    assert dry.status_code == 200, dry.text
    assert (dry.json()["valid"], dry.json()["imported"]) == (6, 0)
    assert _get(b, "/api/trades")["total"] == 0
    r = b.post("/api/trades/import", content=text.encode())
    assert r.status_code == 200 and r.json()["imported"] == 6
    assert b.get("/api/trades/export").text == text

    # errors are reported per line and nothing is written
    bad = text.splitlines()[0] + "\n" + "2026-12-13T00:00:00Z,111,1,,,sell,999,1,,,,,,,,\n"
    bad += "nonsense,111,1,,,buy,1,1,,,,,,,,\n"
    r = b.post("/api/trades/import?dry_run=true", content=bad.encode())
    assert r.status_code == 400
    errs = r.json()["errors"]
    assert [e["line"] for e in errs] == [3]  # the ledger check waits for clean rows
    r = b.post(
        "/api/trades/import",
        content=bad.splitlines()[0].encode() + b"\n" + bad.splitlines()[1].encode(),
    )
    assert r.status_code == 400 and r.json()["errors"][0]["line"] == 2
    assert "held" in r.json()["errors"][0]["message"]
    assert _get(b, "/api/trades")["total"] == 6


def test_bought_from_an_opportunity_keeps_the_prediction(pair: Two) -> None:
    a, _, db = pair
    opp = db.execute(
        "SELECT opp_id, qty, buy_cost, exp_profit FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert opp is not None
    body = _trade("buy", opp[1], None, total=opp[2], opp_id=opp[0])
    tid = _post(a, "/api/trades", body)["trade_ids"][0]
    row = db.execute(
        "SELECT t.strategy, ad.opp_id, ad.qty, ad.buy_cost, ad.exp_profit FROM trade t"
        " JOIN trade_advice ad USING (trade_id) WHERE trade_id = %s",
        (tid,),
    ).fetchone()
    assert row == ("dip", opp[0], opp[1], opp[2], opp[3])
    r = a.post("/api/trades", json=_trade("buy", 1, 1, opp_id=10**9))
    assert r.status_code == 400
    # advice scoring: half sold, the prediction scaled to the units sold
    half = opp[1] // 2
    _post(a, "/api/trades", _trade("sell", half, 10**6, ts="2026-12-12T12:00:00Z"))
    sc = _get(a, "/api/advice-scores")
    (r0,) = sc["items"]
    assert (r0["opp_id"], r0["bought"], r0["sold"], r0["done"]) == (opp[0], opp[1], half, False)
    assert r0["pred_profit"] == (2 * opp[3] * half + opp[1]) // (2 * opp[1])
    assert sc["totals"]["realized"] == r0["realized"] and r0["name"]


def test_craft_writes_reagents_and_product(pair: Two) -> None:
    a, _, db = pair
    db.execute("INSERT INTO profession (profession_id, name) VALUES (165, 'Leatherworking')")
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, status, source) VALUES (900, 165, 'Thing', 4, 1, 1, 'ok', 'blizzard')"
    )
    db.execute("INSERT INTO recipe_reagent VALUES (900, 2, 3), (900, 3, 1)")
    db.execute("INSERT INTO vendor_item (item_id, price) VALUES (3, 50)")
    r = a.post("/api/trades/craft", json={"recipe_id": 900, "crafts": 2})
    assert r.status_code == 400 and "need 6, hold 0" in r.json()["error"]
    _post(a, "/api/trades", _trade("buy", 6, 100, sku_id=2, ts="2026-12-10T09:00:00Z"))
    got = _post(a, "/api/trades/craft", {"recipe_id": 900, "crafts": 2})
    assert len(got["trade_ids"]) == 4  # vendor buy of 2 thread, two craft_in, craft_out
    pos = {p["sku_id"]: p for p in _get(a, "/api/positions")["items"]}
    assert (pos[4]["qty"], pos[4]["cost_basis"]) == (2, 600 + 100)
    assert 2 not in pos and 3 not in pos
    craft_out = _get(a, "/api/trades?side=craft_out")["items"][0]
    assert craft_out["craft_cost"] == 700
    # deleting one row deletes the craft
    assert len(a.delete(f"/api/trades/{craft_out['trade_id']}").json()["deleted"]) == 3
    assert {p["sku_id"] for p in _get(a, "/api/positions")["items"]} == {2, 3}


def test_wallet_and_net_worth(pair: Two) -> None:
    a, _, db = pair
    assert _get(a, "/api/wallet")["estimated"] is None
    _post(a, "/api/trades", _trade("buy", 10, 100, ts="2026-12-10T10:00:00Z"))
    w = a.put("/api/wallet", json={"copper": 50_000}).json()
    assert w["set"]["copper"] == 50_000 and w["estimated"] == 50_000
    db.execute(
        "INSERT INTO sku_day (house_id, sku_id, day, close_min, n_snapshots)"
        " VALUES (111, 1, '2026-12-10', 200, 1)"
    )
    nw = _get(a, "/api/networth?from=2026-12-10&to=2026-12-11")
    p0, p1 = nw["points"]
    assert p0["positions"] == 1891  # proceeds(10 x 199) = 1,990 - 99
    assert p1["positions"] == 1891  # carried forward a day
    assert p0["wallet"] == 50_000  # the wallet entered later, nothing traded between
    pos = _get(a, "/api/positions")
    assert pos["wallet"]["estimated"] == 50_000
    assert a.put("/api/wallet", json={"copper": -1}).status_code == 400


def test_positions_count_against_the_cap_and_the_plan_lists_sells(pair: Two) -> None:
    """P10 task 4: bob (conservative, 30 g: 30,000 per sku) holds sku 1 for 6,000, so
    the dip has 24,000 of room: 30 x 600 + 8 x 700 = 23,600."""
    _, b, _ = pair
    assert (
        b.put("/api/settings", json={"budget": 300_000, "risk_profile": "conservative"}).status_code
        == 200
    )
    plan = _get(b, "/api/plan")
    assert {r["strategy"]: r["qty"] for r in plan["buys"]}["dip"] == 47
    assert plan["sells"] == []
    _post(b, "/api/trades", _trade("buy", 10, 600))
    plan = _get(b, "/api/plan")
    dip = {r["strategy"]: r for r in plan["buys"]}["dip"]
    assert (dip["qty"], dip["buy_cost"]) == (38, 23_600)
    (sell,) = plan["sells"]
    assert (sell["sku_id"], sell["qty"]) == (1, 10) and sell["advice"]["option"]["name"]
    listed = {r["strategy"]: r for r in _get(b, "/api/opportunities")["rows"]}
    assert listed["dip"]["qty"] == 38
    # holding the whole cap leaves no room: the dip is dropped
    _post(b, "/api/trades", _trade("buy", 40, 600))
    assert "dip" not in {r["strategy"] for r in _get(b, "/api/plan")["buys"]}


def test_units_others_bought_leave_the_book_for_everyone(pair: Two) -> None:
    """P09B decision (a): admin logs "I bought this" for part of a deal; bob's same deal
    is re-planned on the book without those units, and gone when admin took them all."""
    a, b, db = pair
    _ = _get(b, "/api/opportunities?strategy=dip")
    before = {r["sku_id"]: r for r in _["rows"]}
    opp = db.execute(
        "SELECT opp_id, qty, buy_cost FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert opp is not None and before[1]["qty"] == opp[1] == 60
    part = 10
    _post(a, "/api/trades", _trade("buy", part, 600, opp_id=opp[0]))
    mine = {r["sku_id"]: r for r in _get(a, "/api/opportunities?strategy=dip")["rows"]}
    assert mine[1]["qty"] == opp[1] and "taken" not in mine[1]  # own purchases: not taken
    after = {r["sku_id"]: r for r in _get(b, "/api/opportunities?strategy=dip")["rows"]}
    # the book was 30 at 600, 30 at 700: 10 of the cheapest are gone
    assert (after[1]["taken"], after[1]["qty"]) == (part, opp[1] - part)
    assert after[1]["buy_cost"] == opp[2] - part * 600
    rest = opp[1] - part + 1000
    _post(a, "/api/trades", _trade("buy", rest, 1, opp_id=opp[0]))
    gone = {r["sku_id"]: r for r in _get(b, "/api/opportunities?strategy=dip")["rows"]}
    assert 1 not in gone


def test_a_buy_logged_against_another_deal_does_not_touch_it(pair: Two) -> None:
    """X-1 of the P15 review. Units other users bought were matched by the trade's
    opportunity id alone: a buy of another item, or on another house, logged with the id
    of this deal took its units out of every other user's plan."""
    a, b, db = pair
    opp = db.execute(
        "SELECT opp_id, qty FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert opp is not None
    other = db.execute(
        "INSERT INTO sku (sku_id, item_id, bonus_key, first_seen)"
        " SELECT max(sku_id) + 1, 1, '77', now() FROM sku RETURNING sku_id"
    ).fetchone()
    assert other is not None

    def bobs_dip() -> dict[str, Any]:
        rows: list[dict[str, Any]] = _get(b, "/api/opportunities?strategy=dip")["rows"]
        return {r["sku_id"]: r for r in rows}[1]

    # the API refuses a buy that is not the deal's item on the deal's buy house
    wrong_sku = _trade("buy", 500, 600, opp_id=opp[0], sku_id=other[0])
    assert "opportunity" in _post(a, "/api/trades", wrong_sku, status=400)["error"]
    wrong_house = _trade("buy", 500, 600, opp_id=opp[0], house_id=117)
    assert "opportunity" in _post(a, "/api/trades", wrong_house, status=400)["error"]
    # and a trade that names the deal after an edit to another item is not counted
    tid = _post(a, "/api/trades", _trade("buy", 500, 600, opp_id=opp[0]))["trade_ids"][0]
    rows = _get(b, "/api/opportunities?strategy=dip")["rows"]
    assert 1 not in {r["sku_id"] for r in rows}  # a real buy of all of it: gone for bob
    r = a.put(f"/api/trades/{tid}", json=wrong_sku)
    assert r.status_code == 200, r.text
    dip = bobs_dip()
    assert dip["qty"] == opp[1] and "taken" not in dip


# -- P18: the trades of the addon's import, and its newest record ----------------------------

NOON = datetime(2026, 12, 10, 12, tzinfo=UTC)


def _imported(
    db: psycopg.Connection, side: str, qty: int, *records: str, user: int = 1, **kw: Any
) -> int:
    """Writes a trade as the import does, tied to these records of the addon."""
    row = {"ts": NOON, "house_id": 111, "sku_id": 1, "source": "addon", **kw}
    trade = core.Trade(0, side=side, qty=qty, unit_price=25, total=25 * qty, **row)
    (trade_id,) = store.change(db, user, add=[store.NewTrade(trade)])
    for record in records:
        db.execute(
            "INSERT INTO addon_trade (trade_id, user_id, record_id, booking)"
            " VALUES (%s, %s, %s, 1)",
            (trade_id, user, f"AAAA0001-1796900000-{record}"),
        )
    return trade_id


def _links(db: psycopg.Connection) -> list[tuple[int, str]]:
    rows = db.execute("SELECT trade_id, record_id FROM addon_trade ORDER BY trade_id, record_id")
    return [(trade_id, record.removeprefix("AAAA0001-1796900000-")) for trade_id, record in rows]


def test_a_trade_of_the_addon_that_is_edited_becomes_the_users_word(pair: Two) -> None:
    """Spec 13 section 3.8: with `form` no import makes it again. Its link stays: the record is
    booked."""
    a, _, db = pair
    after = {"addon": "form", "addon-fill": "form", "form": "form", "csv": "csv", "craft": "craft"}
    ids = {source: _imported(db, "buy", 10, "6", source=source) for source in after}
    for trade_id in ids.values():
        r = a.put(f"/api/trades/{trade_id}", json=_trade("buy", 9, 100))
        assert r.status_code == 200, r.text
    items = _get(a, "/api/trades")["items"]
    assert {t["trade_id"]: (t["source"], t["qty"]) for t in items} == {
        ids[source]: (now, 9) for source, now in after.items()
    }
    assert _links(db) == [(trade_id, "6") for trade_id in ids.values()]


def test_a_trade_of_the_addon_that_is_deleted_takes_its_links_along(pair: Two) -> None:
    a, _, db = pair
    gone = _imported(db, "buy", 10, "6", "7")
    stays = _imported(db, "buy", 5, "7")
    assert a.delete(f"/api/trades/{gone}").json() == {"deleted": [gone]}
    assert _links(db) == [(stays, "7")]


@pytest.fixture
def deleted(pair: Two) -> Callable[[int], list[int]]:
    """Deletes a trade of the admin, who holds 50 units on both houses; says what went with it."""
    a, _, db = pair
    for house in (111, 117):
        _imported(db, "buy", 50, house_id=house, ts=NOON - timedelta(hours=1))

    def delete(trade_id: int) -> list[int]:
        ids: list[int] = a.delete(f"/api/trades/{trade_id}").json()["deleted"]
        return ids

    return delete


def test_a_sale_to_a_merchant_out_of_two_houses_is_deleted_as_one(
    pair: Two, deleted: Callable[[int], list[int]]
) -> None:
    """Spec 13 section 3.7: 10 units sold with 6 held at home are two rows."""
    _, _, db = pair
    home = _imported(db, "vendor_sell", 6, "24-1", "30-1")
    away = _imported(db, "vendor_sell", 4, "24-1", "30-1", house_id=117)
    # What was bought back later (30-1) came from this sale and from the one before it.
    earlier = _imported(db, "vendor_sell", 3, "20-1", "30-1", ts=NOON - timedelta(minutes=1))
    _imported(db, "buy", 6, user=2, ts=NOON - timedelta(hours=1))
    bobs = _imported(db, "vendor_sell", 6, "24-1", "30-1", user=2)
    assert deleted(away) == [home, away]
    assert {trade_id for trade_id, _ in _links(db)} == {earlier, bobs}

    # Other rows that rest on one record are not one: a guess and the sale that needed it.
    guess = _imported(db, "adjust", 4, "33", source="addon-fill")
    _imported(db, "sell", 4, "33")
    assert deleted(guess) == [guess]


def test_a_row_of_such_a_sale_that_was_edited_stays_and_takes_the_other_along(
    pair: Two, deleted: Callable[[int], list[int]]
) -> None:
    """It is the user's word. But once it is gone, the next booking would make the whole sale
    again from the row that is left (spec 13 section 3.8)."""
    a, _, db = pair
    edited = _imported(db, "vendor_sell", 4, "24-1", house_id=117)
    body = _trade("vendor_sell", 3, 25, house_id=117, ts="2026-12-10T13:00:00Z")
    assert a.put(f"/api/trades/{edited}", json=body).status_code == 200
    home = _imported(db, "vendor_sell", 6, "24-1")
    assert deleted(home) == [home]
    # A line of buying back came since then: only the row of the addon rests on it.
    home = _imported(db, "vendor_sell", 5, "24-1", "30-1")
    assert deleted(edited) == [edited, home]


@pytest.fixture(params=["the Dashboard", "the import"])
def carried(pair: Two, request: pytest.FixtureRequest) -> tuple[int, int]:
    """Beside 20 older units 12 were bought and carried to Blackwater, where the plan sells them:
    the purchase and its move."""
    a, _, db = pair
    _imported(db, "buy", 20, ts=NOON - timedelta(hours=1))
    if request.param == "the import":
        return _imported(db, "buy", 12, "7"), _imported(db, "move", 12, "7", to_house=117)
    bought, move = _post(a, "/api/trades", _trade("buy", 12, 100, move_to=117))["trade_ids"]
    return bought, move


def _held(a: TestClient) -> dict[int, int]:
    return {p["house_id"]: p["qty"] for p in _get(a, "/api/positions")["items"]}


def test_a_purchase_is_deleted_with_the_move_that_was_logged_with_it(
    pair: Two, carried: tuple[int, int]
) -> None:
    """Spec 13 section 3.10. Left behind it would carry the older units away."""
    a, _, _ = pair
    bought, move = carried
    assert _held(a) == {111: 20, 117: 12}
    assert a.delete(f"/api/trades/{bought}").json() == {"deleted": [bought, move]}
    assert _held(a) == {111: 20}


def test_a_move_is_deleted_alone(pair: Two, carried: tuple[int, int]) -> None:
    a, _, _ = pair
    _, move = carried
    assert a.delete(f"/api/trades/{move}").json() == {"deleted": [move]}
    assert _held(a) == {111: 32}


def test_the_move_follows_the_purchase_that_is_edited(pair: Two, carried: tuple[int, int]) -> None:
    a, _, _ = pair
    bought, move = carried

    def edit(**new: Any) -> dict[int, tuple[str, str, int, str | None]]:
        body = _trade("buy", new.pop("qty", 14), 100, ts="2026-12-10T13:00:00Z", **new)
        assert a.put(f"/api/trades/{bought}", json=body).status_code == 200
        items = {t["trade_id"]: t for t in _get(a, "/api/trades")["items"]}
        return {
            i: (t["side"], t["ts"], t["qty"], t["strategy"])
            for i, t in items.items()
            if i in carried
        }

    at = "2026-12-10T13:00:00Z"
    assert edit(strategy="route") == {
        bought: ("buy", at, 14, "route"),
        move: ("move", at, 14, "route"),
    }
    assert _held(a) == {111: 20, 117: 14}
    sources = {t["trade_id"]: t["source"] for t in _get(a, "/api/trades")["items"]}
    assert sources[bought] == sources[move] == "form"
    # The item was another one.
    assert edit(sku_id=2) == {bought: ("buy", at, 14, None), move: ("move", at, 14, None)}
    # In truth it was bought where the goods are sold, so nothing had to be carried there.
    assert edit(house_id=117) == {bought: ("buy", at, 14, None)}
    assert _held(a) == {111: 20, 117: 14}


def test_a_purchase_whose_units_are_sold_there_cannot_lose_its_move(
    pair: Two, carried: tuple[int, int]
) -> None:
    a, _, _ = pair
    bought, _ = carried
    _post(a, "/api/trades", _trade("sell", 12, 150, house_id=117, ts="2026-12-10T14:00:00Z"))
    before = _get(a, "/api/trades")
    assert a.delete(f"/api/trades/{bought}").status_code == 400
    assert a.put(f"/api/trades/{bought}", json=_trade("buy", 11, 100)).status_code == 400
    assert _get(a, "/api/trades") == before


def test_each_plan_is_kept_as_the_user_saw_it(pair: Two, monkeypatch: pytest.MonkeyPatch) -> None:
    """`advice_for` of several plans (spec 13 section 3.10): bob's cap of 20,000 copper is enough
    for 32 of the 60 units of the dip and for 16 of the 20 of the route. One question is enough
    for all, because each replays the whole ledger, and none for a plan that is over."""
    _, b, db = pair
    settings = {"budget": 200_000, "risk_profile": "conservative", "trade_blackwater": True}
    assert b.put("/api/settings", json=settings).status_code == 200
    plans = {
        (strategy, profile): opp_id
        for opp_id, strategy, profile in db.execute(
            "SELECT opp_id, strategy, profile FROM opportunity"
        )
    }
    dip, route = plans["dip", "conservative"], plans["route", "conservative"]
    other = plans["dip", "balanced"]  # of another profile: as it is stored
    over = plans["route", "balanced"]
    db.execute("UPDATE opportunity SET active = false WHERE opp_id = %s", (over,))
    asked = []
    advice = opportunities.user_advice

    def user_advice(conn: psycopg.Connection, uid: int, skus: set[int]) -> opportunities.Advice:
        asked.append(skus)
        return advice(conn, uid, skus=skus)

    monkeypatch.setattr(opportunities, "user_advice", user_advice)
    found = advice_for(db, 2, [dip, route, over, other, 10**9])
    assert {i: (a["qty"], a["buy_cost"], a["exp_profit"]) for i, a in found.items()} == {
        dip: (32, 30 * 600 + 2 * 700, 10_912),
        other: (60, 39_000, 17_853),
        route: (16, 16 * 1_200, 21_540),
        over: (20, 24_000, 26_863),
    }
    assert asked == [{1, 6}]
    assert advice_for(db, 2, [other]).keys() == {other}
    assert advice_for(db, 2, [over]) == {over: found[over]}
    assert asked == [{1, 6}, {1}]


def test_the_newest_record_of_the_addon_is_named_to_its_user_alone(pair: Two) -> None:
    """Spec 13 section 6: `addon_ts`, booked or not."""
    a, b, db = pair
    bodies = "/api/positions", "/api/plan"
    assert [_get(b, url)["addon_ts"] for url in bodies] == [None, None]
    for user, hour in ((1, 20), (2, 21)):
        guid = f"Player-6112-0000000{user}"
        db.execute(
            "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include)"
            " VALUES (%s, %s, 'Testalda Beispiel', 'Alliance', 111, true)",
            (guid, user),
        )
        db.execute(
            "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, payload)"
            " VALUES (%s, 'AAAA0001-1796900000-6', %s, %s, 'buy', '{}')",
            (user, guid, datetime(2026, 12, 28, hour, 14, 2, tzinfo=UTC)),
        )
    assert {_get(b, url)["addon_ts"] for url in bodies} == {"2026-12-28T21:14:02Z"}
    assert {_get(a, url)["addon_ts"] for url in bodies} == {"2026-12-28T20:14:02Z"}
    # the admin's view of bob
    assert _get(a, "/api/positions?user=2")["addon_ts"] is None
    assert _get(a, "/api/admin/users/2")["plan"]["addon_ts"] is None
