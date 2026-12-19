"""Regression tests for the fee defects of the P15 review (area D1: the sell advisor's
use of the fees, and the cut of an edited sale)."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.strategy import advisor
from fah.strategy.planner import House, SellStats
from fah.strategy.settings import StrategySettings
from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]

FACTION = House(111, 500, 1)
STATS = SellStats(
    tier="A",
    fv=1000,
    fv_cons=961,
    vol=0.08,
    slope_7d=0.01,
    sold_per_day=100,
    days_seen=9,
    regime="stable",
)
BOOK = [(900, 10), (950, 20), (1100, 50)]  # 30 units below the fair price of 1,000


def _advise(**kw: Any) -> advisor.Advice:
    args: dict[str, Any] = {
        "qty": 10,
        "cost_basis": 7000,
        "avg_cost": 700,
        "house": FACTION,
        "book": BOOK,
        "stats": STATS,
        "vendor_sell": 225,
        "settings": StrategySettings(),
    }
    args.update(kw)
    return advisor.advise(**args)


def test_advisor_uses_the_competition_setting() -> None:
    """D1-2: the sell advisor left `competition` out of its sale plans, so it valued a
    listing with the default 1.5 whatever the setting said (the planner and the crafting
    calculator pass the setting)."""
    # 10 units at 1,000 behind 30: tau = (30 + 5) / 100 = 0.35 days.
    # COMPETITION 1.5: q(24 h) = 1 - exp(-1 / 0.525) = 0.8511; deposit 1,350;
    #   net = 9,500 - 1,350 * 0.1489 / 0.8511 = 9,264.
    # COMPETITION 3.0: q(24 h) = 1 - exp(-1 / 1.05) = 0.6142;
    #   net = 9,500 - 1,350 * 0.3858 / 0.6142 = 8,652.
    fair = {o.name: o for o in _advise().options}["fair"]
    assert (fair.price, fair.duration, fair.net) == (1000, 1440, 9_264)
    assert fair.q == pytest.approx(0.8511, abs=5e-5)
    slow = {o.name: o for o in _advise(settings=StrategySettings(competition=3.0)).options}["fair"]
    assert (slow.price, slow.duration, slow.net) == (1000, 1440, 8_652)
    assert slow.q == pytest.approx(0.6142, abs=5e-5)


def test_advisor_flags_an_unknown_deposit() -> None:
    """D1-4: with no vendor price the deposit is unknown and counted as 0 (spec 05
    section 3), but the sell advisor did not say so: the advice came with no flag."""
    a = _advise(vendor_sell=None)
    assert a.option is not None
    # 24 h (not optimised), nothing lost on the deposit: net = proceeds(10 x 1,000) = 9,500
    assert (a.option.name, a.option.duration, a.option.net) == ("fair", 1440, 9_500)
    assert a.flags == ("deposit_unknown",)
    assert "deposit_unknown" not in _advise().flags  # vendor price 225: the deposit is known
    # without statistics no sale plan is made, so there is no deposit estimate to flag
    assert _advise(stats=None, vendor_sell=None).flags == ("no_history",)


def test_advisor_on_blackwater_uses_its_deposit_and_cut() -> None:
    """D1-3: the suite passed with deposit multiplier 1 in the advisor's sale plans. The
    listing of the test above on Blackwater: q(24 h) = 0.8511 as there; deposit
    225 x 10 x 60% x 5 = 6,750; net = proceeds(10,000) at 15% = 8,500, less
    6,750 x 0.1489 / 0.8511 = 1,180.52."""
    fair = {o.name: o for o in _advise(house=House(117, 1500, 5)).options}["fair"]
    assert (fair.price, fair.duration, fair.net) == (1000, 1440, 7_319)


# -- the ledger API (D1-1) ---------------------------------------------------------------


def _log(c: TestClient, side: str, total: int, hour: int, **kw: Any) -> None:
    body = {"side": side, "house_id": 111, "sku_id": 1, "qty": 1, "total": total, **kw}
    r = c.post("/api/trades", json={**body, "ts": f"2026-12-10T{hour}:00:00Z"})
    assert r.status_code == 201, r.text


def _sales(c: TestClient) -> list[dict[str, Any]]:
    """The sales, oldest first."""
    items = c.get("/api/trades?side=sell").json()["items"]
    return sorted(items, key=lambda t: t["ts"])


def _edit(c: TestClient, t: dict[str, Any], **kw: Any) -> None:
    """A PUT as the edit form sends it: every field of the trade, the cut only when typed."""
    body = {k: t[k] for k in ("side", "house_id", "sku_id", "qty", "total", "ts")}
    r = c.put(f"/api/trades/{t['trade_id']}", json={**body, **kw})
    assert r.status_code == 200, r.text


@pytest.mark.db
def test_an_edited_sale_gets_its_cut_computed_again(two: Two) -> None:  # noqa: F811
    """D1-1: the edit form was prefilled with the stored cut and sent it back, so a sale
    of 100,000 (cut 5,000) edited to 200,000, or moved to Blackwater, kept the cut of
    5,000 and booked too much profit. The API now says whether a stored cut is the
    computed one (`cut_computed`); the form sends such a cut back empty and the update
    computes it from the new total and house. A cut the user typed is kept."""
    a, _, _ = two
    _log(a, "buy", 50_000, 10)
    _log(a, "buy", 50_000, 10, house_id=117)
    _log(a, "buy", 50_000, 10)
    _log(a, "sell", 100_000, 12)
    _log(a, "sell", 100_000, 13, cut=4_000)  # a cut the user typed
    computed, typed = _sales(a)
    assert (computed["cut"], computed["cut_computed"]) == (5_000, True)
    assert (typed["cut"], typed["cut_computed"]) == (4_000, False)

    _edit(a, computed, total=200_000)  # 5% of 200,000
    computed = _sales(a)[0]
    assert (computed["total"], computed["cut"], computed["realized"]) == (200_000, 10_000, 140_000)
    _edit(a, computed, house_id=117)  # Blackwater: 15% of 200,000
    computed = _sales(a)[0]
    assert (computed["house_id"], computed["cut"], computed["realized"]) == (117, 30_000, 120_000)
    assert computed["cut_computed"] is True

    _edit(a, typed, total=200_000, cut=typed["cut"])  # the form shows a typed cut and sends it
    typed = _sales(a)[1]
    assert (typed["total"], typed["cut"], typed["cut_computed"]) == (200_000, 4_000, False)


@pytest.mark.db
def test_blackwater_takes_15_percent_on_every_ledger_path(two: Two) -> None:  # noqa: F811
    """D1-3: the suite passed with the 5% cut on every house in the CSV import and in the
    value of the positions, and only the test of an edited sale saw it on a new sale.
    Spec 05 section 1: Blackwater keeps 15% (20,000 -> 3,000; 100,000 -> 15,000)."""
    a, b, db = two
    bw = {"house_id": 117, "sku_id": 6}
    # a sale typed into the form
    _log(a, "buy", 30_000, 10, qty=30, **bw)
    _log(a, "sell", 20_000, 12, qty=10, **bw)
    sale = _sales(a)[0]
    assert (sale["cut"], sale["cut_computed"], sale["realized"]) == (3_000, True, 7_000)
    # the same sale from a CSV file without a cut column value
    rows = [
        "ts,house_id,sku_id,side,qty,total",
        "2026-12-10T10:00:00Z,117,6,buy,30,30000",
        "2026-12-10T12:00:00Z,117,6,sell,10,100000",
    ]
    r = b.post("/api/trades/import", content="\n".join(rows).encode())
    assert r.status_code == 200 and r.json()["imported"] == 2, r.text
    sale = _sales(b)[0]
    assert (sale["cut"], sale["realized"]) == (15_000, 75_000)
    # the 20 units left, valued: lowest listing 2,001, fair value 3,000 (the seed)
    db.execute(
        "INSERT INTO sku_latest (house_id, sku_id, kind, ts, snapshot_id, qty, n_auctions,"
        " min_price, qty_5pct, qty_10pct, qty_25pct)"
        " VALUES (117, 6, 'auctions', now(), 1, 5, 1, 2001, 5, 5, 5)"
    )
    (pos,) = a.get("/api/positions").json()["items"]
    assert (pos["house_id"], pos["qty"], pos["cost_basis"]) == (117, 20, 20_000)
    assert pos["liquidation"] == 34_000  # proceeds(20 x 2,000) = 40,000 - 6,000
    assert pos["fair"] == 51_000  # proceeds(20 x 3,000) = 60,000 - 9,000
