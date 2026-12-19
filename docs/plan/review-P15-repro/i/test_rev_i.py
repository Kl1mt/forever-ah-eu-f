"""Review P15 area i: what the API does with the bodies the browser's edit form sends.

The bodies are the ones recorded in `frontend/src/repro/edit-trade.test.tsx`: the form
sends no `opp_id` and a `ts` cut to the minute.
"""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]
pytestmark = pytest.mark.db


@pytest.fixture
def pair(two: Two) -> Two:  # noqa: F811
    return two


def _ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def test_i2_editing_a_bought_trade_drops_its_opportunity(pair: Two) -> None:
    a, _, db = pair
    opp = db.execute(
        "SELECT opp_id, qty, buy_cost FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert opp is not None
    ts = "2026-12-10T12:00:37.482913Z"
    body = {
        "side": "buy",
        "house_id": 111,
        "sku_id": 1,
        "qty": opp[1],
        "total": opp[2],
        "opp_id": opp[0],
        "ts": ts,
    }
    tid = _ok(a.post("/api/trades", json=body), 201)["trade_ids"][0]
    before = _ok(a.get("/api/advice-scores"))["items"][0]
    assert before["bought"] == opp[1] and before["sku_id"] == 1

    # The edit form's body (the user only adds a note): no opp_id, the time cut to the minute.
    edit = {
        "side": "buy",
        "house_id": 111,
        "sku_id": 1,
        "qty": opp[1],
        "total": opp[2],
        "ts": "2026-12-10T12:00:00.000Z",
        "strategy": "dip",
        "note": "bought in two visits",
    }
    _ok(a.put(f"/api/trades/{tid}", json=edit))
    stored = db.execute("SELECT opp_id FROM trade WHERE trade_id = %s", (tid,)).fetchone()
    after = _ok(a.get("/api/advice-scores"))["items"][0]
    # Expected: the link survives an edit that did not touch it.
    assert stored == (opp[0],), f"trade.opp_id is now {stored}"
    assert after["bought"] == opp[1], after


def test_i4_the_form_body_of_a_move_is_refused(pair: Two) -> None:
    """`tradeBody` sends no money for Type "Move" (the form hides the price field)."""
    a, _, _db = pair
    _ok(a.post("/api/trades", json={"side": "buy", "house_id": 111, "sku_id": 1, "qty": 5,
                                    "unit_price": 100, "ts": "2026-12-10T12:00:00Z"}), 201)
    # exactly what frontend/src/lib/ledger.ts builds for a move (see repro/move-form.test.ts)
    body = {"side": "move", "house_id": 111, "sku_id": 1, "qty": 5, "to_house": 114,
            "ts": "2026-12-10T13:00:00.000Z"}
    r = a.post("/api/trades", json=body)
    assert r.status_code == 201, r.text


def test_i3_saving_an_unchanged_sale_is_refused(pair: Two) -> None:
    """A buy and its sale logged inside one minute (a vendor flip: bought and sold at
    once); the sale is opened in the edit form and saved without a change."""
    a, _, _db = pair
    _ok(a.post("/api/trades", json={"side": "buy", "house_id": 111, "sku_id": 1, "qty": 5,
                                    "unit_price": 100, "ts": "2026-12-10T12:00:10Z"}), 201)
    sale = _ok(a.post("/api/trades", json={"side": "vendor_sell", "house_id": 111, "sku_id": 1,
                                           "qty": 5, "unit_price": 300,
                                           "ts": "2026-12-10T12:00:40Z"}), 201)["trade_ids"][0]
    # the edit form's body: the stored total, the time cut to the minute (12:00:40 -> 12:00:00)
    edit = {"side": "vendor_sell", "house_id": 111, "sku_id": 1, "qty": 5, "total": 1500,
            "ts": "2026-12-10T12:00:00.000Z"}
    r = a.put(f"/api/trades/{sale}", json=edit)
    assert r.status_code == 200, r.text


def test_i3_saving_an_unchanged_sale_changes_which_lot_it_sold(pair: Two) -> None:
    """Two buys and a sale inside one minute; the sale is opened and saved unchanged."""
    a, _, _db = pair

    def post(side: str, qty: int, unit: int, sec: str) -> int:
        body = {"side": side, "house_id": 111, "sku_id": 1, "qty": qty, "unit_price": unit,
                "ts": f"2026-12-10T12:00:{sec}Z"}
        return int(_ok(a.post("/api/trades", json=body), 201)["trade_ids"][0])

    post("buy", 5, 100, "10")
    sale = post("sell", 5, 300, "20")
    post("buy", 5, 200, "30")
    before = _ok(a.get("/api/pnl?from=2026-12-01&to=2026-12-31"))["total"]

    # The edit form on the *first buy*'s neighbour: the later buy, saved unchanged, moves
    # to 12:00:00 and becomes the oldest lot, so the sale now sells the 200-copper units.
    trades = _ok(a.get("/api/trades"))["items"]
    late_buy = next(t for t in trades if t["side"] == "buy" and t["unit_price"] == 200)
    edit = {"side": "buy", "house_id": 111, "sku_id": 1, "qty": 5, "total": 1000,
            "ts": "2026-12-10T12:00:00.000Z"}
    _ok(a.put(f"/api/trades/{late_buy['trade_id']}", json=edit))
    after = _ok(a.get("/api/pnl?from=2026-12-01&to=2026-12-31"))["total"]
    assert sale and after == before, (before, after)
