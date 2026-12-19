"""G1 review: exploration of the inputs each ledger endpoint accepts (prints, no asserts).

cd wt/backend && uv run pytest tests/test_g1_probe.py -q -s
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


def show(label: str, r: Any) -> None:
    print(f"{label:58s} -> {r.status_code} {r.text[:150]}")


def test_probe_post(pair: Two) -> None:
    a, b, db = pair
    client = TestClient(a.app, base_url=str(a.base_url), headers=dict(a.headers), cookies=a.cookies, raise_server_exceptions=False)
    cases: list[tuple[str, dict[str, Any]]] = [
        ("move without money (what the form sends)", {"side": "move", "qty": 1, "house_id": 111, "to_house": 117, "sku_id": 1}),
        ("qty 2^31", _trade("buy", 2**31, 1)),
        ("qty 10^7 (max)", _trade("buy", 10**7, 1)),
        ("qty 1.5", _trade("buy", 1.5, 1)),
        ("qty '5'", _trade("buy", "5", 1)),
        ("qty true", _trade("buy", True, 1)),
        ("unit 10^15 x qty 10^7 (total 10^22)", _trade("buy", 10**7, 10**15)),
        ("unit 10^15 x qty 10^4 (total 10^19 > 2^63)", _trade("buy", 10**4, 10**15)),
        ("unit 10^15 x qty 9000 (total 9e18 < 2^63)", _trade("buy", 9000, 10**15)),
        ("total 2^63", _trade("buy", 1, None, total=2**63)),
        ("unit -1", _trade("buy", 1, -1)),
        ("unit 0 buy", _trade("buy", 1, 0)),
        ("unit and total disagree", _trade("buy", 10, 100, total=5)),
        ("sell cut > total", _trade("sell", 1, 100, cut=101)),
        ("buy with cut", _trade("buy", 1, 100, cut=5)),
        ("ts year 1 with +01:00", _trade("buy", 1, 1, ts="0001-01-01T00:00:00+01:00")),
        ("ts year 1", _trade("buy", 1, 1, ts="0001-01-01T00:00:00Z")),
        ("ts 9999 with -01:00", _trade("buy", 1, 1, ts="9999-12-31T23:59:59-01:00")),
        ("ts date only", _trade("buy", 1, 1, ts="2026-12-10")),
        ("ts number", _trade("buy", 1, 1, ts=5)),
        ("ts naive", _trade("buy", 1, 1, ts="2026-12-10T12:00:00")),
        ("note 501 chars", _trade("buy", 1, 1, note="x" * 501)),
        ("note with NUL", _trade("buy", 1, 1, note="a\x00b")),
        ("note list", _trade("buy", 1, 1, note=["a"])),
        ("strategy list", _trade("buy", 1, 1, strategy=["dip"])),
        ("side list", {**_trade("buy", 1, 1), "side": ["buy"]}),
        ("house '111'", _trade("buy", 1, 1, house_id="111")),
        ("sku 2^31", _trade("buy", 1, 1, sku_id=2**31)),
        ("item unknown", {**_trade("buy", 1, 1), "sku_id": None, "item_id": 999999}),
        ("opp 2^62 (max allowed)", _trade("buy", 1, 1, opp_id=2**62)),
        ("opp -1", _trade("buy", 1, 1, opp_id=-1)),
        ("move_to same house", _trade("buy", 1, 1, move_to=111)),
        ("adjust -5 with nothing held", _trade("adjust", -5, 0)),
        ("deposit_lost qty 0", _trade("deposit_lost", 0, None, total=5)),
        ("vendor_sell not held", _trade("vendor_sell", 1, 5)),
        ("craft_out by hand, no batch, total 0", _trade("craft_out", 1000, 0)),
        ("craft_in by hand", _trade("craft_in", 1, 0)),
    ]
    for label, body in cases:
        show(label, client.post("/api/trades", json=body))
    show("body not json", client.post("/api/trades", content=b"{"))
    show("body list", client.post("/api/trades", json=[1]))
    show("body NaN", client.post("/api/trades", content=b'{"side":"buy","qty":NaN,"unit_price":1,"house_id":111,"sku_id":1}'))
    show("big int body", client.post("/api/trades", content=b'{"side":"buy","qty":1,"unit_price":' + b"9" * 400 + b',"house_id":111,"sku_id":1}'))
    print("trades stored:", db.execute("SELECT count(*), max(total) FROM trade").fetchone())

    show("craft crafts 0", client.post("/api/trades/craft", json={"recipe_id": 1, "crafts": 0}))
    show("craft unknown recipe", client.post("/api/trades/craft", json={"recipe_id": 12345, "crafts": 1}))
    show("craft crafts 10001", client.post("/api/trades/craft", json={"recipe_id": 1, "crafts": 10001}))
    show("wallet 10^15+1", client.put("/api/wallet", json={"copper": 10**15 + 1}))
    show("wallet 1.5", client.put("/api/wallet", json={"copper": 1.5}))
    show("pnl group x", client.get("/api/pnl?group=x"))
    show("pnl from>to", client.get("/api/pnl?from=2026-12-10&to=2026-12-01"))
    show("pnl from year 1", client.get("/api/pnl?from=0001-01-01&to=9999-12-31"))
    show("networth year 1..9999", client.get("/api/networth?from=0001-01-01&to=9999-12-31"))
    show("networth to=0001-01-01", client.get("/api/networth?to=0001-01-01"))
    show("networth to=9999-12-31", client.get("/api/networth?to=9999-12-31"))
    show("trades limit 201", client.get("/api/trades?limit=201"))
    show("trades side x", client.get("/api/trades?side=x"))
    show("trades user=999", client.get("/api/trades?user=999"))
    show("positions user=999 (admin)", client.get("/api/positions?user=999"))
    show("put unknown trade", client.put("/api/trades/999999", json=_trade("buy", 1, 1)))
    show("put trade id 2^63", client.put(f"/api/trades/{2**63}", json=_trade("buy", 1, 1)))
    show("delete trade id 2^63", client.delete(f"/api/trades/{2**63}"))
    show("delete trade id 2^64", client.delete(f"/api/trades/{2**64}"))
