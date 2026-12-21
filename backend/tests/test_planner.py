import math
from dataclasses import replace

import pytest

from fah.strategy.planner import (
    FlipPlan,
    House,
    Reject,
    SellStats,
    confidence,
    largest_affordable,
    plan_flip,
    score,
)
from fah.strategy.settings import StrategySettings

FACTION = House(111, 500, 1)
BOOK = [(600, 10), (700, 15), (900, 40), (1000, 200)]
STATS = SellStats(
    tier="B",
    fv=1_000,
    fv_cons=961,
    vol=0.08,
    slope_7d=0.01,
    sold_per_day=100,
    days_seen=9,
    sold_qty_7d=100,
    sold_certain_qty_7d=70,
)
BALANCED = StrategySettings.for_profile("balanced")


def run(
    book: list[tuple[int, int]] = BOOK,
    stats: SellStats = STATS,
    settings: StrategySettings = BALANCED,
    **kw: object,
) -> FlipPlan | Reject:
    return plan_flip(
        book,
        book,
        stats,
        sell_house=FACTION,
        same_house=True,
        vendor_sell=kw.pop("vendor_sell", 225),  # type: ignore[arg-type]
        settings=settings,
        **kw,  # type: ignore[arg-type]
    )


def plan(**kw: object) -> FlipPlan:
    p = run(**kw)  # type: ignore[arg-type]
    assert isinstance(p, FlipPlan), p
    return p


def test_worked_example_every_step() -> None:
    p = plan()
    assert (p.sell_price, p.s_cons) == (1_000, 961)
    assert p.max_buy_price == 826
    assert p.qty == 25
    assert p.buy_cost == 16_500
    assert p.details["ahead"] == 40
    assert p.days_to_sell == pytest.approx(0.7875)
    assert p.sale.duration == 1440
    assert round(p.sale.q, 4) == 0.7191
    assert p.sale.deposit == 3_375
    assert round(p.sale.deposit_loss, 2) == 1_318.21
    assert p.sale.net_revenue == 22_432
    assert p.exp_profit == 5_932
    assert round(p.roi, 4) == 0.3595
    # conservative
    assert (p.n_cons, p.cost_cons) == (15, 10_500)
    c = p.cons_sale
    assert c.price == 961
    assert c.days_to_sell == pytest.approx(0.7125)
    assert round(c.q, 4) == 0.7543
    assert c.deposit == 2_025
    assert round(c.deposit_loss, 2) == 659.73
    assert c.net_revenue == 13_035
    assert p.cons_profit == 2_535
    # emission
    assert not p.emit
    assert p.fail == ("profit under the minimum",)
    q = plan(settings=replace(BALANCED, min_profit=5_000))
    assert q.emit
    # confidence and score (section 3)
    assert round(q.confidence, 4) == 0.4371
    assert round(q.score, 4) == 0.0853


def test_n_cap_from_market_share() -> None:
    # 0.2 x 30 x 2 = 12 must give 12, not 11 on a binary rounding error.
    p = plan(stats=replace(STATS, sold_per_day=30))
    assert p.qty == 12


def test_confidence_example_and_factors() -> None:
    assert round(confidence(9, "B", 100, 70, 0.08, True), 4) == 0.4371
    assert confidence(20, "A", 0, 0, 0.15, False) == pytest.approx(0.5 * 0.8 * 0.9)
    assert confidence(14, "C", 10, 10, 0.5, True) == pytest.approx(0.5 * 0.6)
    assert score(2_535, 16_500, 0.7875, 0.4371) == pytest.approx(0.0853, abs=5e-5)
    assert score(100, 1_000, 0.0, 1.0) == pytest.approx(0.4)  # days floored at 0.25


def test_budget_cap_binding() -> None:
    p = plan(settings=replace(BALANCED, budget=50_000))  # cap 10,000
    assert p.qty == 15
    assert p.buy_cost == 9_500


def test_existing_position_reduces_size() -> None:
    p = plan(settings=replace(BALANCED, budget=100_000), position_cost=10_000)
    assert p.qty == 15
    r = run(settings=replace(BALANCED, budget=100_000), position_cost=20_000)
    assert r == Reject("budget")


def test_max_cost_replan() -> None:
    assert plan(max_cost=6_000).qty == 10
    assert plan(max_cost=6_699).qty == 10
    assert plan(max_cost=6_700).qty == 11
    assert run(max_cost=599) == Reject("budget")


def test_largest_affordable() -> None:
    assert largest_affordable(BOOK, 25, 10**9) == 25
    assert largest_affordable(BOOK, 25, 0) == 0
    assert largest_affordable([(0, 5), (10, 5)], 8, 25) == 7


def test_falling_knife_excluded() -> None:
    assert run(stats=replace(STATS, slope_7d=-0.07)) == Reject("falling knife")
    # just above the threshold: drift lowers both prices
    p = plan(stats=replace(STATS, slope_7d=-0.05))
    assert p.sell_price == 905  # 1000 x exp(-0.1) = 904.84
    assert p.s_cons == 870  # 961 x exp(-0.1) = 869.55


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"tier": "C"}, "tier C not allowed"),
        ({"tier": "D"}, "tier D not allowed"),
        ({"fv": None}, "no fair value"),
        ({"vol": None}, "no fair value"),
        ({"days_seen": 4}, "fewer than 5 days seen"),
        ({"days_seen": None}, "fewer than 5 days seen"),
        ({"sold_per_day": None}, "no sales rate"),
        ({"slope_7d": None}, "falling knife"),
    ],
)
def test_eligibility_rules(change: dict[str, object], reason: str) -> None:
    assert run(stats=replace(STATS, **change)) == Reject(reason)  # type: ignore[arg-type]


def test_conservative_profile_needs_tier_a() -> None:
    cons = StrategySettings.for_profile("conservative")
    assert run(settings=cons) == Reject("tier B not allowed")
    assert isinstance(run(settings=cons, stats=replace(STATS, tier="A")), FlipPlan)


def test_zero_sales_rate_rejected() -> None:
    assert run(stats=replace(STATS, sold_per_day=0.0)) == Reject("no sales rate")


def test_days_to_sell_over_maximum() -> None:
    stats = replace(STATS, sold_per_day=1.0)
    book = [(600, 1), (900, 20)]
    assert run(book=book, stats=stats) == Reject("days to sell over the maximum")


def test_conservative_case_turning_negative() -> None:
    stats = replace(STATS, fv_cons=500, vol=0.3)
    p = plan(book=[(500, 20)], stats=stats, settings=replace(BALANCED, min_profit=1))
    assert p.exp_profit > 0
    assert p.cons_profit < 0
    assert not p.emit
    assert "conservative case loses" in p.fail


def test_empty_book() -> None:
    assert run(book=[]) == Reject("empty book")


def test_nothing_under_limit() -> None:
    assert run(book=[(900, 5)]) == Reject("nothing at or below the limit")


def test_recent_price_caps_the_resale_price() -> None:
    """Spec 07 section 2, "Worked example (the last 24 hours under the fair value)"."""
    base = plan()
    # at or above the fair value, or unknown: nothing changes
    for level in (math.log(1_100), math.log(1_000)):
        p = plan(stats=replace(STATS, level=level))
        assert (p.sell_price, p.s_cons, p.max_buy_price, p.qty) == (1_000, 961, 826, 25)
        assert "recent_price" not in p.flags
        assert p.exp_profit == base.exp_profit
    assert base.details["recent"] is None
    # 800 over the last 24 hours against a fair value of 1,000
    p = plan(stats=replace(STATS, level=math.log(800)))
    assert (p.sell_price, p.s_cons) == (800, 769)
    assert p.max_buy_price == 660
    assert (p.details["units"], p.qty, p.buy_cost) == (10, 10, 6_000)
    assert p.flags == ("recent_price",)
    assert (p.details["fv"], p.details["recent"]) == (1_000, 800)
    # the market now at z -1.5: 1,000 x exp(-0.12) = 886.92; the 24 hours at 950 do not bind
    p = plan(stats=replace(STATS, z=-1.5, level=math.log(950)))
    assert (p.sell_price, p.s_cons, p.max_buy_price) == (887, 852, 733)
    assert (p.qty, p.buy_cost, p.flags) == (25, 16_500, ("recent_price",))
    assert (p.details["recent"], p.details["now"]) == (950, 887)
    # a market above the fair value now changes nothing
    p = plan(stats=replace(STATS, z=1.0))
    assert (p.sell_price, p.max_buy_price, p.flags) == (1_000, 826, ())
    # 700: the limit is 578 and the cheapest unit costs 600
    assert run(stats=replace(STATS, level=math.log(700))) == Reject("nothing at or below the limit")


def test_single_unit_book() -> None:
    p = plan(book=[(600, 1)])
    assert p.qty == 1
    assert p.n_cons == 1
    assert p.cost_cons == 600
    assert p.details["ahead"] == 0


def test_cross_house_keeps_cheap_units_ahead() -> None:
    bw = House(117, 1500, 5)
    p = plan_flip(
        [(500, 5)],
        BOOK,
        replace(STATS, fv=2_000, fv_cons=1_900),
        sell_house=bw,
        same_house=False,
        vendor_sell=225,
        settings=BALANCED,
    )
    assert isinstance(p, FlipPlan)
    assert p.details["ahead"] == 265  # every unit of the sell book is below 2,000
    assert p.max_buy_price == 1_700 * 10000 // 11500


def test_a_sale_on_blackwater_pays_its_deposit_and_cut() -> None:
    """P15 D1-3: the suite passed with deposit multiplier 1 in both sale plans. The worked
    example sold on Blackwater (spec 05 section 8: the cut and the deposit multiplier of
    the house where the sale happens): limit 850 x 10000 // 11500 = 739, still 25 units
    for 16,500; deposits five times the example's 3,375 and 2,025."""
    p = plan_flip(
        BOOK,
        BOOK,
        STATS,
        sell_house=House(117, 1500, 5),
        same_house=True,
        vendor_sell=225,
        settings=BALANCED,
    )
    assert isinstance(p, FlipPlan)
    assert (p.max_buy_price, p.qty, p.buy_cost) == (739, 25, 16_500)
    assert (p.sale.duration, p.sale.deposit) == (1440, 16_875)
    assert round(p.sale.deposit_loss, 2) == 6_591.06  # 5 x 1,318.21 (the same q, 0.7191)
    assert p.sale.net_revenue == 14_659  # proceeds(25,000) = 21,250, less 6,591.06
    assert p.exp_profit == 14_659 - 16_500
    c = p.cons_sale
    assert (c.n, c.price, c.deposit) == (15, 961, 10_125)
    assert c.net_revenue == 8_954  # proceeds(14,415) = 12,253, less 3,298.63
    assert p.cons_profit == 8_954 - 10_500


def test_both_sale_plans_use_the_competition_setting() -> None:
    """P15 D1-3: the suite passed with `competition` not handed to the sale plans. The
    worked example with COMPETITION 3.0: the same `tau_days` (0.525 and 0.475), twice the
    days to sell (0.7875 and 0.7125 at the default 1.5)."""
    p = plan(settings=replace(BALANCED, competition=3.0))
    assert p.days_to_sell == pytest.approx(1.575)
    assert p.sale.q == pytest.approx(0.4700, abs=5e-5)  # 1 - exp(-1 / 1.575)
    assert p.sale.net_revenue == 19_944  # 23,750 - 3,375 x 0.5300 / 0.4700
    assert p.cons_sale.days_to_sell == pytest.approx(1.425)


def test_deposit_unknown_flag_and_confidence() -> None:
    p = plan(vendor_sell=None)
    assert "deposit_unknown" in p.flags
    assert p.sale.duration == 1440
    assert round(p.confidence, 4) == round(0.4371 / 1.0 * 0.9, 4)


def test_settings_from_rows() -> None:
    s = StrategySettings.from_rows(
        {"profile": "conservative", "budget": 3_000_000, "MIN_PROFIT": 5000}
    )
    assert s.min_roi == 0.25
    assert s.tiers == ("A",)
    assert s.max_position_pct == 0.10
    assert s.budget == 3_000_000
    assert s.min_profit == 5_000
    assert s.roi_bps == 2500
