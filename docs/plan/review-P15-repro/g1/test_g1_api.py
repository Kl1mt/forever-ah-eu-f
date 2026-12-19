"""G1 review: the ledger endpoints. Each test states what is expected and fails today.

cd wt/backend && uv run pytest tests/test_g1_api.py -q
"""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_users import two  # noqa: F401

Two = tuple[TestClient, TestClient, psycopg.Connection]
pytestmark = pytest.mark.db


@pytest.fixture
def pair(two: Two) -> Two:  # noqa: F811
    return two


def _trade(side: str, qty: Any, unit: Any = None, **kw: Any) -> dict[str, Any]:
    return {
        "side": side,
        "qty": qty,
        "unit_price": unit,
        "house_id": 111,
        "sku_id": 1,
        "ts": kw.pop("ts", "2026-12-10T12:00:00Z"),
        **kw,
    }


def _soft(a: TestClient) -> TestClient:
    """The same session, but a server error comes back as its 500 answer."""
    return TestClient(
        a.app,
        base_url=str(a.base_url),
        headers=dict(a.headers),
        cookies=a.cookies,
        raise_server_exceptions=False,
    )


def test_move_as_the_form_sends_it(pair: Two) -> None:
    """`tradeBody` (frontend/src/lib/ledger.ts:49, `needsMoney`) sends no unit_price and
    no total for a move. Expected: the move is stored (201)."""
    a, _, _ = pair
    assert a.post("/api/trades", json=_trade("buy", 5, 600, house_id=117)).status_code == 201
    body = {"side": "move", "house_id": 117, "sku_id": 1, "qty": 5, "to_house": 111}
    r = a.post("/api/trades", json=body)
    assert r.status_code == 201, r.text  # FAILS: 400 "give a unit price or a total"


def test_edit_of_a_move_as_the_form_sends_it(pair: Two) -> None:
    """The move written by "I bought this" on a route (move_to) cannot be edited either."""
    a, _, _ = pair
    ids = a.post("/api/trades", json=_trade("buy", 5, 600, house_id=117, move_to=111)).json()[
        "trade_ids"
    ]
    body = {"side": "move", "house_id": 117, "sku_id": 1, "qty": 4, "to_house": 111,
            "ts": "2026-12-10T12:00:00.000Z"}  # fmt: skip
    r = a.put(f"/api/trades/{ids[1]}", json=body)
    assert r.status_code == 200, r.text  # FAILS: 400 "give a unit price or a total"


def test_total_of_unit_price_times_quantity_is_bounded(pair: Two) -> None:
    """`total` is checked against 10^15 only when it is typed. Expected: 400 for both."""
    a, _, db = pair
    c = _soft(a)
    r1 = c.post("/api/trades", json=_trade("buy", 9000, 10**15))  # total 9 x 10^18
    r2 = c.post("/api/trades", json=_trade("buy", 10**4, 10**15))  # total 10^19 > 2^63
    stored = db.execute("SELECT max(total) FROM trade").fetchone()
    assert (r1.status_code, r2.status_code, stored) == (400, 400, (None,)), (
        r1.status_code,
        r2.status_code,
        stored,
    )  # FAILS: (201, 500, (9000000000000000000,))


def test_three_such_trades_break_every_ledger_page(pair: Two) -> None:
    a, _, _ = pair
    c = _soft(a)
    for _i in range(3):
        assert c.post("/api/trades", json=_trade("buy", 9000, 10**15)).status_code == 201
    codes = {u: c.get(u).status_code for u in ("/api/positions", "/api/plan", "/api/trades")}
    assert set(codes.values()) == {200}, codes  # FAILS: positions and plan answer 500


@pytest.mark.parametrize(
    "body",
    [
        _trade("buy", 1, 1, ts="0001-01-01T00:00:00+01:00"),
        _trade("buy", 1, 1, ts="9999-12-31T23:59:59-01:00"),
        _trade("buy", 1, 1, note="a\x00b"),
    ],
    ids=["ts-before-year-1", "ts-after-year-9999", "note-with-NUL"],
)
def test_bad_input_is_a_400_not_a_500(pair: Two, body: dict[str, Any]) -> None:
    a, _, _ = pair
    r = _soft(a).post("/api/trades", json=body)
    assert r.status_code == 400, r.text  # FAILS: 500


@pytest.mark.parametrize("q", ["to=9999-12-31", "to=0001-01-01"])
def test_networth_range_is_a_400_not_a_500(pair: Two, q: str) -> None:
    a, _, _ = pair
    r = _soft(a).get(f"/api/networth?{q}")
    assert r.status_code in (200, 400), r.text  # FAILS: 500 OverflowError


def test_unit_price_and_total_that_disagree(pair: Two) -> None:
    """Both given, 10 units at 100 each and a total of 5. Expected: refused, or the unit
    price follows the total (the ledger computes with the total only)."""
    a, _, _ = pair
    r = a.post("/api/trades", json=_trade("buy", 10, 100, total=5))
    if r.status_code == 400:
        return
    t = a.get("/api/trades").json()["items"][0]
    assert (t["unit_price"], t["total"]) in ((100, 1000), (1, 5)), t  # FAILS: (100, 5)


def test_an_edit_that_drops_the_seconds_is_refused_or_reorders(pair: Two) -> None:
    """The edit form shows the time to the minute (`toLocalInput`) and sends it back, so
    an edit of anything moves the trade to second 0 of its minute. A buy at 12:00:10 and
    its sale at 12:00:40: editing the note of the buy works, editing the note of a second
    buy at 12:00:20 puts it before the first.
    Expected: an edit that does not touch the time keeps the order of the lots."""
    a, _, _ = pair
    b1 = a.post("/api/trades", json=_trade("buy", 10, 100, ts="2026-12-10T12:00:10Z")).json()
    b2 = a.post("/api/trades", json=_trade("buy", 10, 200, ts="2026-12-10T12:00:20Z")).json()
    a.post("/api/trades", json=_trade("sell", 10, 300, ts="2026-12-10T12:00:40Z"))
    before = a.get("/api/pnl?from=2026-12-01&to=2026-12-31").json()["total"]
    assert before == 2850 - 1000
    # what the form sends for "edit the note of the second buy": the time to the minute
    edit = _trade("buy", 10, None, total=2000, ts="2026-12-10T12:00:00.000Z", note="typo fixed")
    assert a.put(f"/api/trades/{b2['trade_ids'][0]}", json=edit).status_code == 200
    after = a.get("/api/pnl?from=2026-12-01&to=2026-12-31").json()["total"]
    assert after == before, (before, after)  # FAILS: 1850 -> 850
    assert b1


def test_a_sale_edited_in_the_minute_of_its_buy_is_refused(pair: Two) -> None:
    a, _, _ = pair
    a.post("/api/trades", json=_trade("buy", 10, 100, ts="2026-12-10T12:00:10Z"))
    s = a.post("/api/trades", json=_trade("sell", 10, 300, ts="2026-12-10T12:00:40Z")).json()
    edit = _trade("sell", 10, None, total=3000, ts="2026-12-10T12:00:00.000Z", note="x")
    r = a.put(f"/api/trades/{s['trade_ids'][0]}", json=edit)
    assert r.status_code == 200, r.text  # FAILS: 400 "... but only 0 are held then"


def test_a_craft_logged_from_a_craft_opportunity_is_scored(pair: Two) -> None:
    """The Recipe page sends the craft opportunity's id with "crafted k". Expected: the
    prediction is kept (trade_advice) and the craft shows in /api/advice-scores, as a buy
    logged with "I bought this" does."""
    a, _, db = pair
    db.execute("INSERT INTO profession (profession_id, name) VALUES (165, 'Leatherworking')")
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, status, source) VALUES (900, 165, 'Thing', 4, 1, 1, 'ok', 'blizzard')"
    )
    db.execute("INSERT INTO recipe_reagent VALUES (900, 3, 1)")
    db.execute("INSERT INTO vendor_item (item_id, price) VALUES (3, 50)")
    opp = db.execute(
        "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
        " sku_id, recipe_id, qty, max_buy_price, buy_cost, sell_price, exp_profit, cons_profit,"
        " roi, days_to_sell, confidence, score, user_id) VALUES (now(), now(), 'craft', 111,"
        " 111, 4, 900, 2, 50, 100, 500, 800, 600, 8, 1, 0.9, 1, 0) RETURNING opp_id"
    ).fetchone()
    assert opp is not None
    r = a.post("/api/trades/craft", json={"recipe_id": 900, "crafts": 2, "opp_id": opp[0]})
    assert r.status_code == 201, r.text
    assert a.post("/api/trades", json=_trade("sell", 2, 500, sku_id=4, ts=None)).status_code == 201
    kept = db.execute("SELECT count(*) FROM trade_advice").fetchone()
    scores = a.get("/api/advice-scores").json()["items"]
    assert kept == (1,) and len(scores) == 1, (kept, scores)  # FAILS: (0,), []


def test_csv_import_of_the_own_export_doubles_the_ledger(pair: Two) -> None:
    """Observation, not a failure of the spec ("import appends"): the same file twice."""
    a, _, _ = pair
    a.post("/api/trades", json=_trade("buy", 10, 100, ts="2026-12-10T10:00:00Z"))
    a.post("/api/trades", json=_trade("sell", 10, 150, ts="2026-12-10T11:00:00Z"))
    text = a.get("/api/trades/export").text
    r = a.post("/api/trades/import?dry_run=true", content=text.encode())
    assert r.status_code == 200 and r.json()["errors"] == []  # "2 rows are fine"
    assert a.post("/api/trades/import", content=text.encode()).status_code == 200
    total = a.get("/api/pnl?from=2026-12-01&to=2026-12-31").json()["total"]
    assert total == 2 * (1425 - 1000)  # the profit is counted twice, nothing warned
