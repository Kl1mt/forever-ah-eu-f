"""Ledger endpoints (P10 task 2): trades, CSV, positions, profit, net worth, wallet."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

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

    # bob sees nothing of it; the admin can read bob's ledger, bob cannot read the admin's
    assert _get(b, "/api/trades")["total"] == 0
    assert _get(b, "/api/trades?user=1", 403)
    _post(b, "/api/trades", _trade("buy", 2, 50))
    assert _get(a, "/api/positions?user=2")["items"][0]["qty"] == 2
    assert b.delete(f"/api/trades/{sale}").status_code == 404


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
