"""P15 review, area G1 (the ledger, the inventory, the sell advisor): one test per finding,
named after it. The reproductions of sessions 1 and 3, kept as regression tests."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]


@pytest.fixture
def pair(two: Two) -> Two:  # noqa: F811 - the imported fixture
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


def _dip(db: psycopg.Connection) -> tuple[int, int, int]:
    """The seed's dip deal on sku 1: (opp_id, qty, buy_cost)."""
    row = db.execute(
        "SELECT opp_id, qty, buy_cost FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1]), int(row[2])


# -- g1-2 = i-2, g1-9: an edit keeps the trade's link to its opportunity -------------------


@pytest.mark.db
def test_g1_2_an_edit_keeps_the_opportunity_of_the_trade(pair: Two) -> None:
    """The edit form sends no `opp_id` (`editInit`). The buy logged with "I bought this"
    keeps its link, so the deal is still scored after its note was edited."""
    a, _, db = pair
    opp_id, qty, cost = _dip(db)
    body = _trade("buy", qty, None, total=cost, opp_id=opp_id)
    tid = a.post("/api/trades", json=body).json()["trade_ids"][0]
    r = a.put(f"/api/trades/{tid}", json=_trade("buy", qty, None, total=cost, note="x"))
    assert r.status_code == 200, r.text
    assert db.execute("SELECT opp_id FROM trade WHERE trade_id = %s", (tid,)).fetchone() == (
        opp_id,
    )
    a.post("/api/trades", json=_trade("sell", qty, 10**6, ts="2026-12-12T12:00:00Z"))
    (row,) = a.get("/api/advice-scores").json()["items"]
    assert (row["bought"], row["sold"], row["done"]) == (qty, qty, True), row


@pytest.mark.db
def test_g1_9_an_edit_cannot_set_or_change_the_opportunity(pair: Two) -> None:
    """The body's `opp_id` is ignored by an edit: an id that does not exist is not stored
    on a plain trade, and a linked trade cannot be moved to another id."""
    a, _, db = pair
    opp_id, _, _ = _dip(db)
    plain = a.post("/api/trades", json=_trade("buy", 5, 600)).json()["trade_ids"][0]
    linked = a.post("/api/trades", json=_trade("buy", 5, 600, opp_id=opp_id)).json()["trade_ids"][0]
    for tid in (plain, linked):
        r = a.put(f"/api/trades/{tid}", json=_trade("buy", 5, 600, opp_id=10**9))
        assert r.status_code == 200, r.text
    got = dict(db.execute("SELECT trade_id, opp_id FROM trade").fetchall())
    assert got == {plain: None, linked: opp_id}


# -- g1-4 = i-3: an edit that names no time keeps the trade's time -------------------------


@pytest.mark.db
def test_g1_4_an_edit_without_a_time_keeps_the_trades_time(pair: Two) -> None:
    """The edit form shows the time to the minute. It now sends a time only when the user
    changed it, and a `PUT` without `ts` keeps the stored time, seconds included: the
    order of the lots and the profit of an earlier sale stay as they were."""
    a, _, db = pair
    a.post("/api/trades", json=_trade("buy", 10, 100, ts="2026-12-10T12:00:10Z"))
    b2 = a.post("/api/trades", json=_trade("buy", 10, 200, ts="2026-12-10T12:00:20Z")).json()
    s = a.post("/api/trades", json=_trade("sell", 10, 300, ts="2026-12-10T12:00:40Z")).json()
    before = a.get("/api/pnl?from=2026-12-01&to=2026-12-31").json()["total"]
    assert before == 2850 - 1000
    for ts in (None, ""):
        edit = _trade("buy", 10, None, total=2000, ts=ts, note="typo fixed")
        assert a.put(f"/api/trades/{b2['trade_ids'][0]}", json=edit).status_code == 200
    edit = _trade("sell", 10, None, total=3000, note="x")
    del edit["ts"]
    r = a.put(f"/api/trades/{s['trade_ids'][0]}", json=edit)
    assert r.status_code == 200, r.text  # was: 400 "... but only 0 are held then"
    assert a.get("/api/pnl?from=2026-12-01&to=2026-12-31").json()["total"] == before
    times = [f"{t:%H:%M:%S}" for (t,) in db.execute("SELECT ts FROM trade ORDER BY trade_id")]
    assert times == ["12:00:10", "12:00:20", "12:00:40"]
    # a time in the body still moves the trade
    edit = _trade("sell", 10, None, total=3000, ts="2026-12-11T09:30:00Z")
    assert a.put(f"/api/trades/{s['trade_ids'][0]}", json=edit).status_code == 200
    got = db.execute("SELECT ts FROM trade ORDER BY ts DESC LIMIT 1").fetchone()
    assert got is not None and f"{got[0]:%d %H:%M:%S}" == "11 09:30:00"


# -- g1-3 = i-4: the type "Move" can be saved ----------------------------------------------


def test_g1_3_a_move_needs_no_price() -> None:
    from fah.ledger import core

    assert core.complete_money("move", 5, None, None, None, 500) == (0, 0, 0)
    assert core.complete_money("craft_in", 5, None, None, None, 500) == (0, 0, 0)
    for side in ("buy", "sell", "vendor_sell", "craft_out", "deposit_lost", "adjust"):
        with pytest.raises(core.LedgerError, match="unit price or a total"):
            core.complete_money(side, 5, None, None, None, 500)


@pytest.mark.db
def test_g1_3_a_move_as_the_form_sends_it(pair: Two) -> None:
    """The form shows no price field for a move and sends neither `unit_price` nor
    `total` (`tradeBody`). The move is stored, and the move that "I bought this" writes
    for a route can be edited."""
    a, _, _ = pair
    assert a.post("/api/trades", json=_trade("buy", 5, 600, house_id=117)).status_code == 201
    body = {"side": "move", "house_id": 117, "sku_id": 1, "qty": 5, "to_house": 111}
    r = a.post("/api/trades", json=body)
    assert r.status_code == 201, r.text  # was: 400 "give a unit price or a total"
    ids = a.post("/api/trades", json=_trade("buy", 5, 600, house_id=117, move_to=111)).json()[
        "trade_ids"
    ]
    r = a.put(f"/api/trades/{ids[1]}", json={**body, "qty": 4})
    assert r.status_code == 200, r.text
    held = {(p["house_id"], p["qty"]) for p in a.get("/api/positions").json()["items"]}
    assert held == {(111, 9), (117, 1)}
