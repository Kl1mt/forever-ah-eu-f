"""G1 review: the sell advisor (spec 07 section 5).

cd wt/backend && uv run pytest tests/test_g1_advisor.py -q
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.strategy import advisor, fees
from fah.strategy.planner import House, SellStats
from fah.strategy.settings import StrategySettings

FACTION = House(111, 500, 1)
SET = StrategySettings()
STATS = SellStats(tier="A", fv=1000, fv_cons=961, vol=0.08, slope_7d=0.01, sold_per_day=100,
                  days_seen=9, regime="stable")  # fmt: skip
BOOK = [(900, 10), (950, 20), (1100, 50)]


def run(**kw: Any) -> advisor.Advice:
    args: dict[str, Any] = {"qty": 10, "cost_basis": 7000, "avg_cost": 700, "house": FACTION,
                            "book": BOOK, "stats": STATS, "vendor_sell": 225, "settings": SET}  # fmt: skip
    args.update(kw)
    return advisor.advise(**args)


def test_no_sales_rate_does_not_promise_a_sale_in_zero_days() -> None:
    """An item with a fair value and enough covered hours in which nothing sold:
    `sku_stats.sold_per_day` is 0 (`analytics/stats.py:230`), tier D. Spec 07 section 5:
    `no_history` covers "no sales rate": `now` is valued at `proceeds(n * price)`, no sale
    plan. Expected: the line does not state a duration or a number of days."""
    a = run(stats=replace(STATS, tier="D", sold_per_day=0.0), vendor_sell=None)
    assert "no_history" in a.flags and a.option is not None and a.option.name == "now"
    assert a.option.q is None and a.option.duration is None
    assert "0.0 d" not in a.reason and "24 h" not in a.reason, a.reason
    # FAILS: "List 10 at 0.09 g for 24 h: expected net 0.85 g in about 0.0 d; profit ..."


def test_ok_value_is_net_minus_holding_and_ties_go_to_the_earlier_option() -> None:
    a = run()
    o = {x.name: x for x in a.options}
    plan = fees.sale_plan(10, 899, cut_bps=500, deposit_mult=1, vendor_sell=225, ahead=0, rate=100,
                          hold_rate=SET.hold_rate, competition=SET.competition)  # fmt: skip
    assert plan is not None
    assert o["now"].net == plan.net_revenue
    assert o["now"].value == pytest.approx(plan.net_revenue - SET.hold_rate * 10 * 899 * plan.expected_days)
    assert o["vendor"].value == 10 * 225 and o["vendor"].net == 2250
    assert a.option is not None and a.profit == a.option.net - 7000
    # the advice is a limit order: a price and a quantity, never an auction
    assert a.reason.startswith(f"List 10 at ")


def test_ok_below_cost_is_never_hidden() -> None:
    a = run(cost_basis=20_000, avg_cost=2000)
    assert "below_cost" in a.flags and a.loss is not None and a.loss > 0
    assert a.profit is not None and a.profit < 0 and "below cost: loss" in a.reason
    # no statistics at all: `now` only (and the vendor), flagged
    b = run(stats=None)
    assert b.flags[0] == "no_history" and {o.name for o in b.options} == {"now", "vendor"}
    assert "no price history" in b.reason
    # nothing listed and no fair value: no price is invented
    c = run(stats=None, book=[], vendor_sell=None)
    assert c.option is None and c.profit is None


from tests.test_users import two  # noqa: E402, F401

Two = tuple[TestClient, TestClient, psycopg.Connection]


@pytest.mark.db
def test_positions_carry_the_time_of_the_prices(two: Two) -> None:  # noqa: F811
    """Spec 09 section 1: "Every response that depends on market data carries
    `snapshot_ts`." /api/positions gives lowest price, liquidation value and sell advice
    from the current book. Expected: the time of that book, per row or per house."""
    a, _, _ = two
    body = {"side": "buy", "qty": 5, "unit_price": 600, "house_id": 111, "sku_id": 1,
            "ts": "2026-12-10T12:00:00Z"}  # fmt: skip
    assert a.post("/api/trades", json=body).status_code == 201
    pos = a.get("/api/positions").json()
    row = pos["items"][0]
    assert row["advice"]["option"] is not None  # advice built from the current book
    keys = set(pos) | set(row)
    assert keys & {"snapshot_ts", "price_ts", "snapshots"}, sorted(keys)  # FAILS: none of them
