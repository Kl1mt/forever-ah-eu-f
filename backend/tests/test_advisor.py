"""Sell advisor (spec 07 section 5, P10 task 3)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from fah.strategy import advisor, fees
from fah.strategy.planner import House, SellStats
from fah.strategy.settings import StrategySettings

FACTION = House(111, 500, 1)
SET = StrategySettings()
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
BOOK = [(900, 10), (950, 20), (1100, 50)]


def run(**kw: Any) -> advisor.Advice:
    args: dict[str, Any] = {
        "qty": 10,
        "cost_basis": 7000,
        "avg_cost": 700,
        "house": FACTION,
        "book": BOOK,
        "stats": STATS,
        "vendor_sell": 225,
        "settings": SET,
    }
    args.update(kw)
    return advisor.advise(**args)


def by_name(a: advisor.Advice) -> dict[str, advisor.Option]:
    return {o.name: o for o in a.options}


def test_no_vendor_option_for_an_item_no_vendor_takes() -> None:
    a, b = run(), run(vendor_buys=False)
    assert set(by_name(a)) - set(by_name(b)) == {"vendor"}
    assert by_name(b)["now"] == by_name(a)["now"]  # the deposit still counts the price
    assert "deposit_unknown" not in b.flags


def test_now_and_fair_are_sale_plans_valued_net_of_holding() -> None:
    a = run()
    o = by_name(a)
    assert set(o) == {"now", "fair", "vendor"}  # no forecast: no peak
    now = o["now"]
    plan = fees.sale_plan(10, 899, cut_bps=500, deposit_mult=1, vendor_sell=225, ahead=0, rate=100)
    assert plan is not None
    assert (now.price, now.net, now.duration) == (899, plan.net_revenue, plan.duration)
    assert now.value == pytest.approx(plan.net_revenue - 0.005 * 10 * 899 * plan.expected_days)
    fair = o["fair"]
    assert fair.price == 1000  # slope above 0: no drift
    fplan = fees.sale_plan(
        10, 1000, cut_bps=500, deposit_mult=1, vendor_sell=225, ahead=30, rate=100
    )
    assert fplan is not None and fair.net == fplan.net_revenue
    assert a.option is not None and a.option.name == max(a.options, key=lambda x: x.value).name
    assert a.profit == a.option.net - 7000
    assert "below_cost" not in a.flags and a.reason.startswith("List 10 at")


def test_fair_only_above_the_now_price_and_drift_lowers_it() -> None:
    a = run(book=[(800, 5)], stats=replace(STATS, fv=780))
    assert "fair" not in by_name(a)
    falling = replace(STATS, slope_7d=-0.02)
    assert by_name(run(stats=falling))["fair"].price == fees.round_half_up(
        1000 * 0.9607894391523232
    )


def test_empty_book_lists_now_at_fair_value() -> None:
    a = run(book=[])
    assert by_name(a)["now"].price == 1000
    assert "fair" not in by_name(a)  # not above the now price


def test_peak_at_the_sell_window() -> None:
    fc = {"6": {"p25": 1050}, "24": {"p25": 1300}, "72": {"p25": 900}}
    a = run(forecast=fc, window_hours=10.0)
    peak = by_name(a)["peak"]
    assert (peak.price, peak.horizon) == (1300, 24)
    assert peak.wait_days == pytest.approx(10 / 24)
    assert peak.expected_days > peak.wait_days
    # a window past the last horizon: no peak
    assert "peak" not in by_name(run(forecast=fc, window_hours=200.0))


def test_peak_at_the_best_skilled_horizon() -> None:
    fc = {"6": {"p25": 1050}, "24": {"p25": 1300}, "72": {"p25": 1400}}
    a = run(forecast=fc, skill={"6": True, "24": False, "72": True})
    peak = by_name(a)["peak"]
    assert peak.horizon in (6, 72)  # 24 has no skill
    both = [
        advisor._listing(
            "peak", 10, p, sum(q for b, q in BOOK if b < p), STATS, FACTION, 225, SET, h / 24, h
        )
        for h, p in ((6, 1050), (72, 1400))
    ]
    assert peak.value == max(o.value for o in both if o)
    assert "peak" not in by_name(run(forecast=fc, skill={"6": False}))
    assert "peak" not in by_name(run(forecast=fc))  # no skill known


def test_vendor_wins_when_the_market_pays_less() -> None:
    a = run(book=[(200, 50)], stats=replace(STATS, fv=210), vendor_sell=225)
    assert a.option is not None and a.option.name == "vendor"
    assert (a.option.net, a.option.value) == (2250, 2250.0)
    assert a.reason.startswith("Vendor 10 at")


def test_ties_go_to_the_earlier_option() -> None:
    # no history: `now` is valued at its plain proceeds; a vendor paying exactly that ties
    a = run(stats=None, book=[(101, 1)], vendor_sell=95, cost_basis=0, avg_cost=0)
    o = by_name(a)
    assert o["now"].value == o["vendor"].value == 950
    assert a.option is not None and a.option.name == "now"


def test_falling_regime_sells_now_unless_another_is_10_percent_better() -> None:
    falling = replace(STATS, regime="falling", slope_7d=-0.05)
    a = run(stats=falling, book=[(990, 5)])
    o = by_name(a)
    assert "falling" in a.flags
    assert a.option is not None
    best = max(a.options, key=lambda x: x.value)
    if best.value <= 1.10 * o["now"].value:
        assert a.option.name == "now"
    # fair value near the book (s_fair 280 < now 299): `now` against `vendor`
    cheap = replace(falling, fv=310)
    # a vendor price far above the market beats `now` by more than 10%
    b = run(stats=cheap, book=[(300, 5)], vendor_sell=600)
    assert b.option is not None and b.option.name == "vendor"
    # a vendor price just above `now` (under 10%) does not
    now_v = by_name(run(stats=cheap, book=[(300, 5)], vendor_sell=1)).get("now")
    assert now_v is not None
    c = run(stats=cheap, book=[(300, 5)], vendor_sell=int(now_v.value / 10 * 1.05))
    assert c.option is not None and c.option.name == "now"
    # slope above -0.03: the rule does not apply
    d = run(
        stats=replace(cheap, slope_7d=-0.02),
        book=[(300, 5)],
        vendor_sell=int(now_v.value / 10 * 1.05),
    )
    assert d.option is not None and d.option.name == "vendor" and "falling" not in d.flags


def test_below_cost_flags_the_loss_and_the_fair_value_move() -> None:
    a = run(cost_basis=12_000, avg_cost=1200, fv_then=1250)
    assert "below_cost" in a.flags and a.option is not None
    assert a.loss == 12_000 - fees.proceeds(10 * a.option.price, 500)
    assert a.details["fv_move"] == pytest.approx(1000 / 1250 - 1)
    assert "below cost: loss" in a.reason and "-20% since you bought" in a.reason
    assert a.profit is not None and a.profit < 0


def test_no_statistics_shows_now_only() -> None:
    a = run(stats=None, vendor_sell=None)
    assert [o.name for o in a.options] == ["now"]
    assert a.flags == ("no_history",)
    assert a.option is not None and a.option.net == fees.proceeds(10 * 899, 500)
    assert "no price history" in a.reason
    # nothing listed either: no advice at all
    b = run(stats=None, vendor_sell=None, book=[])
    assert b.option is None and "no price" in b.reason


# -- P15 review, session 4 ---------------------------------------------------------------


def test_g1_15_no_sales_rate_does_not_promise_a_sale_in_zero_days() -> None:
    """An item with a fair value and enough covered hours in which nothing sold has
    `sold_per_day` 0 (tier D). `no_history` gives `now` without a sale plan (spec 07
    section 5), and the line then states no duration and no number of days."""
    for rate in (0.0, None):
        a = run(stats=replace(STATS, tier="D", sold_per_day=rate), vendor_sell=None)
        assert "no_history" in a.flags and a.option is not None and a.option.name == "now"
        assert a.option.q is None and a.option.duration is None
        assert a.reason == (
            "List 10 at 0.09 g: not enough sales history, net 0.85 g if it sells; profit 0.15 g"
        )
    # without a fair value the wording names the missing price history, as before
    b = run(stats=None, vendor_sell=None)
    assert b.reason.startswith("List 10 at 0.09 g: no price history, net 0.85 g if it sells")
    # with a sale plan the line still names the duration and the days
    assert " for 12 h: expected net " in run().reason or " h: expected net " in run().reason


def test_l_0_a_fractional_forecast_price_is_rounded_half_up() -> None:
    """`peak_candidates` cut a fraction of a copper off with `int(v)`. Money rounds half
    up (CLAUDE.md), and a price under half a copper is no price."""
    got = advisor.peak_candidates({"6": {"p25": 1234.5}}, {"6": True}, None)
    assert got == [(6, 1235, 6 / 24)]
    assert advisor.peak_candidates({"6": {"p25": 0.9}}, {"6": True}, None) == [(6, 1, 6 / 24)]
    assert advisor.peak_candidates({"6": {"p25": 0.4}}, {"6": True}, None) == []
    assert advisor.peak_candidates({"6": {"p25": 0.4}}, None, 3.0) == []
    assert advisor.peak_candidates({"6": {"p25": 1200}}, {"6": True}, None) == [(6, 1200, 0.25)]
