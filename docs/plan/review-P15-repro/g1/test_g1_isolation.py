"""G1 review: every ledger read and write is bound to the session user. All pass
(checked and right).

cd wt/backend && uv run pytest tests/test_g1_isolation.py -q
"""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_users import two  # noqa: F401

Two = tuple[TestClient, TestClient, psycopg.Connection]
pytestmark = pytest.mark.db
GETS = ("/api/trades", "/api/trades/export", "/api/positions", "/api/pnl", "/api/networth",
        "/api/wallet", "/api/advice-scores")  # fmt: skip


def _trade(side: str, qty: int, unit: int, **kw: Any) -> dict[str, Any]:
    return {"side": side, "qty": qty, "unit_price": unit, "house_id": 111, "sku_id": 1,
            "ts": kw.pop("ts", "2026-12-10T12:00:00Z"), **kw}  # fmt: skip


def test_bob_cannot_read_edit_delete_or_import_into_the_admins_ledger(two: Two) -> None:  # noqa: F811
    a, b, db = two
    tid = a.post("/api/trades", json=_trade("buy", 10, 100, note="admin's")).json()["trade_ids"][0]
    a.put("/api/wallet", json={"copper": 777})
    before = db.execute("SELECT * FROM trade ORDER BY trade_id").fetchall()

    # reads: another user's ledger is admin only, on every GET
    for u in GETS:
        r = b.get(f"{u}?user=1")
        assert r.status_code == 403 and r.json() == {"error": "admin only"}, (u, r.text)
        own = b.get(u)
        assert own.status_code == 200 and "admin's" not in own.text and "777" not in own.text, u

    # writes: the admin's trade does not exist for bob, with or without ?user=1
    for suffix in ("", "?user=1"):
        assert b.put(f"/api/trades/{tid}{suffix}", json=_trade("buy", 1, 1)).status_code == 404
        assert b.delete(f"/api/trades/{tid}{suffix}").status_code == 404
    assert db.execute("SELECT * FROM trade ORDER BY trade_id").fetchall() == before

    # bob cannot sell the admin's stock, and his writes land in his own ledger only
    r = b.post("/api/trades?user=1", json=_trade("sell", 1, 150, ts="2026-12-11T12:00:00Z"))
    assert r.status_code == 400 and "only 0 are held" in r.json()["error"]
    assert b.post("/api/trades?user=1", json=_trade("buy", 3, 50)).status_code == 201
    csv = "ts,house_id,sku_id,side,qty,unit_price\n2026-12-10T12:00:00Z,111,1,buy,2,60\n"
    assert b.post("/api/trades/import?user=1", content=csv.encode()).status_code == 200
    assert b.put("/api/wallet?user=1", json={"copper": 5}).status_code == 200
    owners = db.execute("SELECT user_id, count(*), sum(qty) FROM trade GROUP BY 1 ORDER BY 1").fetchall()
    assert owners == [(1, 1, 10), (2, 2, 5)]
    assert db.execute("SELECT user_id, copper FROM wallet_log ORDER BY 1").fetchall() == [(1, 777), (2, 5)]
    assert a.get("/api/positions").json()["items"][0]["qty"] == 10
    assert a.get("/api/wallet").json()["set"]["copper"] == 777

    # the admin reads bob's ledger on every GET, and cannot write into it
    for u in GETS:
        assert a.get(f"{u}?user=2").status_code == 200, u
    bob_tid = db.execute("SELECT min(trade_id) FROM trade WHERE user_id = 2").fetchone()
    assert bob_tid is not None
    assert a.delete(f"/api/trades/{bob_tid[0]}?user=2").status_code == 404
    assert a.put(f"/api/trades/{bob_tid[0]}?user=2", json=_trade("buy", 1, 1)).status_code == 404
    assert a.post("/api/trades?user=2", json=_trade("buy", 1, 1)).status_code == 201
    assert db.execute("SELECT count(*) FROM trade WHERE user_id = 2").fetchone() == (2,)


def test_a_craft_touches_only_the_own_stock_and_a_delete_only_the_own_batch(two: Two) -> None:  # noqa: F811
    a, b, db = two
    db.execute("INSERT INTO profession (profession_id, name) VALUES (165, 'Leatherworking')")
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, status, source) VALUES (900, 165, 'Thing', 4, 1, 1, 'ok', 'blizzard')"
    )
    db.execute("INSERT INTO recipe_reagent VALUES (900, 2, 3)")
    a.post("/api/trades", json=_trade("buy", 6, 100, sku_id=2, ts="2026-12-10T09:00:00Z"))
    # bob holds no reagent: the admin's stock is not used
    r = b.post("/api/trades/craft", json={"recipe_id": 900, "crafts": 1})
    assert r.status_code == 400 and "need 3, hold 0" in r.json()["error"]
    got = a.post("/api/trades/craft", json={"recipe_id": 900, "crafts": 1}).json()
    assert b.delete(f"/api/trades/{got['trade_ids'][-1]}").status_code == 404
    assert db.execute("SELECT count(*) FROM trade WHERE batch = %s", (got["batch"],)).fetchone() == (2,)


def test_a_sale_without_cut_takes_the_cut_of_its_house(two: Two) -> None:  # noqa: F811
    """Spec 05 section 1: 5% on a faction house, 15% on Blackwater, on the sale total."""
    a, _, db = two
    assert dict(db.execute("SELECT house_id, cut_bps FROM house").fetchall())[117] == 1500
    for house, cut in ((111, 335), (117, 1006)):
        a.post("/api/trades", json=_trade("buy", 7, 100, house_id=house, ts="2026-12-10T09:00:00Z"))
        a.post("/api/trades", json=_trade("sell", 7, None, total=6713, house_id=house))  # type: ignore[arg-type]
        t = a.get(f"/api/trades?house={house}&side=sell").json()["items"][0]
        assert (t["cut"], t["realized"], t["cut_computed"]) == (cut, 6713 - cut - 700, True)
