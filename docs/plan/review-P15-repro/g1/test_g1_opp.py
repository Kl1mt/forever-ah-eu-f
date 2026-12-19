"""G1 review: the opportunity link of a trade (open questions (a) and (b)).

Run from the worktree: cd wt/backend && uv run pytest tests/test_g1_opp.py -q
(the file is linked into wt/backend/tests).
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


def _dip(db: psycopg.Connection) -> tuple[int, int, int]:
    row = db.execute(
        "SELECT opp_id, qty, buy_cost FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1]), int(row[2])


def _bobs_dip(b: TestClient) -> dict[str, Any] | None:
    rows = b.get("/api/opportunities?strategy=dip").json()["rows"]
    return {r["sku_id"]: r for r in rows}.get(1)


# ---- (b) no upper bound on the units logged against a deal ---------------------------


def test_b_typo_in_quantity_removes_the_deal_for_everyone(pair: Two) -> None:
    """The deal is 60 units (book 600x30, 700x30, 1000x200). The admin bought the 60 and
    types 1,050. Expected: bob's deal loses at most the deal's own 60 units; the 200
    units at 1000 that the plan never bought stay in his book."""
    a, b, db = pair
    opp_id, qty, cost = _dip(db)
    assert qty == 60
    r = a.post("/api/trades", json=_trade("buy", 1050, None, total=cost, opp_id=opp_id))
    assert r.status_code == 201, r.text
    taken = db.execute(
        "SELECT sum(t.qty) FROM trade t JOIN trade_advice ad USING (trade_id)"
        " WHERE ad.opp_id = %s",
        (opp_id,),
    ).fetchone()
    assert taken is not None and taken[0] == 1050
    # What the book loses for bob: 1,050 units of a book of 260 -> nothing is left of it.
    from fah.api.opportunities import taken_by_others

    snap = db.execute("SELECT snapshot_ts FROM opportunity WHERE opp_id = %s", (opp_id,)).fetchone()
    assert snap is not None
    got = taken_by_others(db, 2, {snap[0]})
    assert got == {(111, 1, snap[0]): 60}, got  # FAILS: 1050


def test_b_same_through_an_edit(pair: Two) -> None:
    """One unit logged, then the quantity edited to ten million: accepted, and counted."""
    a, b, db = pair
    opp_id, qty, _ = _dip(db)
    tid = a.post("/api/trades", json=_trade("buy", 1, 600, opp_id=opp_id)).json()["trade_ids"][0]
    dip = _bobs_dip(b)
    assert dip is not None and dip["taken"] == 1
    r = a.put(f"/api/trades/{tid}", json=_trade("buy", 10_000_000, 1, opp_id=opp_id))
    assert r.status_code == 200, r.text
    assert _bobs_dip(b) is not None  # FAILS: the deal is gone for bob


# ---- (a) the X-1 hole in the other writers --------------------------------------------


def test_a_edit_cannot_link_another_deal(pair: Two) -> None:
    """A plain trade edited to carry the deal's id is not counted (no trade_advice row),
    and a linked trade edited to another item or house is not counted either."""
    a, b, db = pair
    opp_id, qty, _ = _dip(db)
    tid = a.post("/api/trades", json=_trade("buy", 500, 600)).json()["trade_ids"][0]
    r = a.put(f"/api/trades/{tid}", json=_trade("buy", 500, 600, opp_id=opp_id))
    assert r.status_code == 200, r.text
    dip = _bobs_dip(b)
    assert dip is not None and dip["qty"] == qty and "taken" not in dip


def test_a_csv_import_cannot_link_a_deal(pair: Two) -> None:
    a, b, db = pair
    opp_id, qty, _ = _dip(db)
    text = (
        "ts,house_id,sku_id,side,qty,unit_price,opp_id\n"
        f"2026-12-10T12:00:00Z,111,1,buy,500,600,{opp_id}\n"
    )
    r = a.post("/api/trades/import", content=text.encode())
    assert r.status_code == 200 and r.json()["imported"] == 1, r.text
    dip = _bobs_dip(b)
    assert dip is not None and dip["qty"] == qty and "taken" not in dip


def test_a_craft_cannot_link_a_deal(pair: Two) -> None:
    a, b, db = pair
    opp_id, qty, _ = _dip(db)
    db.execute("INSERT INTO profession (profession_id, name) VALUES (165, 'Leatherworking')")
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, status, source) VALUES (900, 165, 'Thing', 1, 1, 1, 'ok', 'blizzard')"
    )
    db.execute("INSERT INTO recipe_reagent VALUES (900, 3, 1)")
    db.execute("INSERT INTO vendor_item (item_id, price) VALUES (3, 50)")
    r = a.post("/api/trades/craft", json={"recipe_id": 900, "crafts": 500, "opp_id": opp_id})
    assert r.status_code == 201, r.text
    dip = _bobs_dip(b)
    assert dip is not None and dip["qty"] == qty and "taken" not in dip


# ---- what the unchecked ids do to the user's own advice scores ------------------------


def test_edit_accepts_an_opportunity_id_that_does_not_exist(pair: Two) -> None:
    """POST refuses an unknown opportunity (400); PUT, the craft form and the CSV import
    store any number. Expected: the same 400."""
    a, _, db = pair
    assert a.post("/api/trades", json=_trade("buy", 1, 1, opp_id=10**9)).status_code == 400
    tid = a.post("/api/trades", json=_trade("buy", 5, 600)).json()["trade_ids"][0]
    r = a.put(f"/api/trades/{tid}", json=_trade("buy", 5, 600, opp_id=10**9))
    assert r.status_code == 400, r.text  # FAILS: 200


def test_edit_moves_a_linked_buy_to_another_opportunity_and_the_score_empties(pair: Two) -> None:
    """A buy logged with "I bought this" keeps its prediction in trade_advice. The edit
    form sends opp_id back; when the stored id changes (or is dropped by a client that
    does not send it), the score row stays with bought 0, sold 0 and is never done."""
    a, _, db = pair
    opp_id, qty, cost = _dip(db)
    tid = a.post("/api/trades", json=_trade("buy", qty, None, total=cost, opp_id=opp_id)).json()[
        "trade_ids"
    ][0]
    # an edit of the note by a client that does not repeat opp_id (PUT replaces the row)
    r = a.put(f"/api/trades/{tid}", json=_trade("buy", qty, None, total=cost, note="x"))
    assert r.status_code == 200
    a.post("/api/trades", json=_trade("sell", qty, 10**6, ts="2026-12-12T12:00:00Z"))
    (row,) = a.get("/api/advice-scores").json()["items"]
    assert (row["bought"], row["sold"], row["done"]) == (qty, qty, True), row  # FAILS
