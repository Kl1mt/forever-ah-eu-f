"""P09B task 4: per-user selection and sizing of the stored candidates (spec 07 section 6b).

Generation stores each profile's opportunities without a budget; the API sizes them to
the user's budget. These tests check, on the spec 07 worked example, that a candidate
sized for a user equals what generation with the user's own settings would have emitted,
for every profile and several budgets.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from fah.strategy import personal
from fah.strategy.planner import House, Reject, SellStats
from fah.strategy.settings import PROFILES, StrategySettings
from fah.strategy.strategies import Opportunity, dip

A = House(111, 500, 1)
BOOK = [(600, 10), (700, 15), (900, 40), (1000, 200)]  # spec 07 section 2 example
STATS_B = SellStats(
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
STATS_A = replace(STATS_B, tier="A")
MIN_PROFIT = 5_000  # the example's emission variant (spec 07 section 2)


def _settings(profile: str, budget: int | None) -> StrategySettings:
    return StrategySettings.for_profile(profile, min_profit=MIN_PROFIT, budget=budget)


def _dip(
    stats: SellStats, s: StrategySettings, book: list[tuple[int, int]] = BOOK, **kw: int
) -> Opportunity | None:
    r = dip(5, book, stats, A, 225, s, **kw)
    return None if isinstance(r, Reject) else r


def _via_candidate(
    stats: SellStats, profile: str, budget: int | None, book: list[tuple[int, int]] = BOOK
) -> Opportunity | None:
    """What the API shows: the stored candidate (no budget) sized to the user's budget."""
    cand = _dip(stats, _settings(profile, None), book)
    if cand is None:
        return None

    def replan(o: Opportunity, cap: int | None, s: StrategySettings) -> Opportunity | None:
        kw = {} if cap is None else {"max_cost": cap}
        return _dip(stats, s, book, **kw)

    return personal.size(cand, _settings(profile, budget), replan)


BUDGETS = (None, 50_000, 60_000, 82_500, 100_000, 165_000, 1_000_000)


@pytest.mark.parametrize("profile", list(PROFILES))
@pytest.mark.parametrize("stats", [STATS_A, STATS_B], ids=["tier A", "tier B"])
def test_sized_candidate_equals_generation_with_the_users_settings(
    profile: str, stats: SellStats
) -> None:
    for budget in BUDGETS:
        assert _via_candidate(stats, profile, budget) == _dip(stats, _settings(profile, budget)), (
            profile,
            budget,
        )


def test_example_numbers_per_profile() -> None:
    """The example per profile: tier B is not allowed to conservative; balanced emits the
    example's 25 units; a budget whose position cap binds re-plans to fewer units."""
    assert _via_candidate(STATS_B, "conservative", None) is None
    bal = _via_candidate(STATS_B, "balanced", None)
    assert bal is not None and (bal.qty, bal.buy_cost, bal.exp_profit) == (25, 16_500, 5_932)
    # balanced, 50,000 budget: cap 20% = 10,000 -> 10 x 600 + 5 x 700 = 9,500 for 15 units;
    # the smaller plan's profit is under MIN_PROFIT 5,000, so nothing is emitted
    assert _via_candidate(STATS_B, "balanced", 50_000) is None
    # aggressive, 50,000: cap 35% = 17,500 -> all 25 units fit
    agg = _via_candidate(STATS_B, "aggressive", 50_000)
    assert agg is not None and agg.qty == 25
    # conservative (tier A stats), 165,000: cap 10% = 16,500 -> exactly the 25 units
    con = _via_candidate(STATS_A, "conservative", 165_000)
    assert con is not None and (con.qty, con.buy_cost) == (25, 16_500)
    con = _via_candidate(STATS_A, "conservative", 160_000)  # cap 16,000: 24 units
    assert con is not None and (con.qty, con.buy_cost) == (24, 15_800)


def test_why_one_permissive_run_is_not_enough() -> None:
    """The gap recorded in STATUS (P09B): the limit price depends on MIN_ROI, so the
    aggressive candidate buys units a balanced user must not, and filtering it by ROI
    cannot give the balanced plan. Generation therefore runs once per profile."""
    gap = [(600, 10), (700, 15), (850, 40), (1000, 200)]
    agg = _dip(STATS_A, _settings("aggressive", None), gap)
    bal = _dip(STATS_A, _settings("balanced", None), gap)
    assert agg is not None and bal is not None
    assert agg.max_buy_price == 879 and agg.qty == 40  # 950 x 10000 // 10800; n_cap 40
    assert bal.max_buy_price == 826 and bal.qty == 25  # 950 x 10000 // 11500
    assert agg.roi >= 0.15  # it would pass the balanced filter, with the wrong quantity
    assert _via_candidate(STATS_A, "balanced", None, gap) == bal


def test_position_cap_and_unsized_strategies() -> None:
    assert personal.position_cap(_settings("balanced", None)) is None
    assert personal.position_cap(_settings("conservative", 3_000_000)) == 300_000
    assert personal.position_cap(_settings("balanced", 30)) == 6  # 0.2 x 30 on the float
    o = Opportunity("vendor", 111, 111, 5, 99, 224, 99_000, 225, 1_000, 600, 0.01, 0, 1, 1)
    never = lambda *_: pytest.fail("vendor flips have no position cap")  # noqa: E731
    assert personal.size(o, _settings("conservative", 10_000), never) is o
    c = replace(o, strategy="craft")
    assert personal.size(c, _settings("conservative", 10_000), never) is c


def test_craft_filter_per_profile() -> None:
    o = Opportunity("craft", 111, 111, 5, 5, 120, 10_000, 599, 2_000, 1_500, 0.2, 1, 1, 1)
    con, bal, agg = (StrategySettings.for_profile(p) for p in PROFILES)
    assert personal.craft_for(o, "A", replace(bal, min_profit=2_000)) is not None
    assert personal.craft_for(o, "A", bal) is None  # 2,000 under MIN_PROFIT 10,000
    assert personal.craft_for(o, "A", replace(con, min_profit=2_000)) is None  # 0.20 < 0.25
    assert personal.craft_for(o, "C", replace(bal, min_profit=2_000)) is None  # tier C
    assert personal.craft_for(o, "C", replace(agg, min_profit=2_000)) is not None
    assert personal.craft_for(o, None, replace(agg, min_profit=2_000)) is None
    # exactly at MIN_ROI from the integers (the stored REAL could round either way)
    edge = replace(o, exp_profit=2_500, roi=0.2499999)
    assert personal.craft_for(edge, "A", replace(con, min_profit=2_000)) is not None


def test_count_others() -> None:
    k1 = ("dip", 111, 111, 1, None)
    k2 = ("craft", 111, 111, 7, 99)
    assert personal.count_others([{k1}, {k1, k2}, set()]) == {k1: 2, k2: 1}
    assert personal.count_others([]) == {}


def test_size_subtracts_the_position_cost() -> None:
    """P10: the room is the position cap minus the cost basis held in the sku."""
    s = StrategySettings.for_profile("conservative", budget=300_000)  # cap 30,000
    o = Opportunity("dip", 111, 111, 1, 30, 700, 20_000, 1000, 5_000, 2_000, 0.25, 1, 1, 1)
    seen: list[int | None] = []

    def rp(x: Opportunity, cap: int | None, _: StrategySettings) -> Opportunity | None:
        seen.append(cap)
        return replace(x, buy_cost=cap or 0)

    assert personal.size(o, s, rp, 5_000) is o  # 20,000 fits in 25,000
    assert personal.size(o, s, rp, 15_000) is not None and seen == [15_000]
    assert personal.size(o, s, rp, 30_000) is None  # no room left
    v = replace(o, strategy="vendor")
    assert personal.size(v, s, rp, 30_000) is v  # vendor flips have no cap


def test_take_removes_units_from_the_cheap_end() -> None:
    book = [(600, 30), (700, 30), (1000, 200)]
    assert personal.take(book, 10) == [(600, 20), (700, 30), (1000, 200)]
    assert personal.take(book, 30) == [(700, 30), (1000, 200)]
    assert personal.take(book, 45) == [(700, 15), (1000, 200)]
    assert personal.take(book, 999) == []


def _craft(qty: int, cooldown_s: int | None, characters: int | None) -> Opportunity:
    """Spec 08 section 4: `qty` crafts of 3 units each, from 2 reagents each for 402 in all."""
    leg = {"item_id": 7, "qty": 2 * qty, "cost": 402, "limit": 60, "source": "ah"}
    details = {"cooldown_s": cooldown_s, "characters": characters, "units": 3 * qty}
    return Opportunity(
        "craft", 111, 111, 5, qty, 60, 402, 3000, 1000, 602, 2.5, 1.0, 0.5, 1.0,
        {**details, "deposit": 41, "shopping": [leg]},
    )  # fmt: skip


@pytest.mark.parametrize(
    ("cooldown_s", "characters", "stored", "advised"),
    [
        (169_200, 2, 4, 2),  # Transmute: Arcanite, two alchemists
        (169_200, 1, 2, 1),
        (169_200, 0, 2, 1),  # no character entered
        (169_200, None, 4, 1),  # a row from before `characters` was stored
        (3_600, 1, 49, 1),  # Transmute: Iron to Gold
        (169_200, 3, 2, 2),  # the market takes fewer than they can make
        (None, 2, 5, 5),  # no cooldown
    ],
)
def test_advice_is_one_craft_per_character_with_a_cooldown(
    cooldown_s: int | None, characters: int | None, stored: int, advised: int
) -> None:
    r = personal.castable(_craft(stored, cooldown_s, characters))
    assert r is not None and (r.qty, r.details["units"]) == (advised, 3 * advised)


def test_a_cut_craft_keeps_its_proportions() -> None:
    o = _craft(4, 169_200, 2)
    r = personal.castable(o)
    assert r is not None
    assert (r.qty, r.details["units"], r.buy_cost) == (2, 6, 201)
    assert (r.exp_profit, r.cons_profit, r.details["deposit"]) == (500, 301, 21)
    assert [(s["qty"], s["cost"], s["limit"]) for s in r.details["shopping"]] == [(4, 201, 60)]
    assert (r.roi, r.score, r.sell_price) == (o.roi, o.score, o.sell_price)
    assert o.details["shopping"][0]["qty"] == 8  # the stored row is not touched
    assert personal.castable(o, waiting=2) is None


@pytest.mark.parametrize(
    ("stored", "characters", "waiting", "made", "advised"),
    [
        (1, 3, 0, 0, 1),  # the market takes one in two days: one of three alchemists
        (1, 3, 1, 1, 0),  # it was made: none, though two could
        (1, 3, 1, 0, 1),  # what the other made was another transmute
        (4, 2, 0, 2, 2),  # Arcanite, made by both 47 hours ago: two again
        (3, 1, 0, 2, 1),  # an essence, the third within 48 hours
        (3, 1, 0, 3, 0),
        (5, 3, 0, 3, 2),  # the market takes five, three are made
        (2, 1, 0, 9, 0),  # more was made than advised
    ],
)
def test_no_more_crafts_than_the_market_takes(
    stored: int, characters: int, waiting: int, made: int, advised: int
) -> None:
    """Spec 08 section 4: the stored quantity is what sells in two days, whoever makes it."""
    r = personal.castable(_craft(stored, 169_200, characters), waiting, made)
    assert (r.qty if r else 0) == advised


def test_without_a_cooldown_the_crafts_made_do_not_count() -> None:
    o = _craft(5, None, 3)
    assert personal.castable(o, made=4) is o
