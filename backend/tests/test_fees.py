import math
import random

import pytest

from fah.strategy.fees import (
    break_even,
    cut,
    deposit,
    flip_profit,
    proceeds,
    round_half_up,
    sale_odds,
    sale_plan,
    sell_probability,
    vendor_profit,
)

FACTION, BW = 500, 1500


@pytest.mark.parametrize(
    ("total", "faction_cut", "faction_net", "bw_cut", "bw_net"),
    [
        (100_000, 5_000, 95_000, 15_000, 85_000),
        (6_713, 335, 6_378, 1_006, 5_707),
        (1_251, 62, 1_189, 187, 1_064),
        (183, 9, 174, 27, 156),
        (10, 0, 10, 1, 9),
    ],
)
def test_cut_table(
    total: int, faction_cut: int, faction_net: int, bw_cut: int, bw_net: int
) -> None:
    assert cut(total, FACTION) == faction_cut
    assert proceeds(total, FACTION) == faction_net
    assert cut(total, BW) == bw_cut
    assert proceeds(total, BW) == bw_net


@pytest.mark.parametrize(
    ("cost", "faction", "bw"),
    [
        (1, 1, 1),
        (19, 19, 22),
        (10_000, 10_526, 11_764),
        (100_000, 105_263, 117_646),
        (500_000, 526_315, 588_235),
    ],
)
def test_break_even_table(cost: int, faction: int, bw: int) -> None:
    assert break_even(cost, FACTION) == faction
    assert break_even(cost, BW) == bw


@pytest.mark.parametrize("cut_bps", [FACTION, BW])
def test_break_even_property(cut_bps: int) -> None:
    rng = random.Random(8)
    costs = [rng.randint(1, 10**9) for _ in range(3000)] + list(range(1, 400))
    for c in costs:
        s = break_even(c, cut_bps)
        assert proceeds(s, cut_bps) >= c
        assert proceeds(s - 1, cut_bps) < c


@pytest.mark.parametrize(
    ("vendor_sell", "qty", "duration", "mult", "expected"),
    [
        (875, 1, 480, 1, 175),
        (10_000, 1, 120, 1, 500),
        (10_000, 1, 1440, 1, 6_000),
        (10_000, 1, 1440, 5, 30_000),
        (225, 20, 1440, 1, 2_700),
        (225, 20, 480, 1, 900),
        (1, 20, 120, 1, 1),
        (0, 5, 1440, 1, 1),
    ],
)
def test_deposit_table(vendor_sell: int, qty: int, duration: int, mult: int, expected: int) -> None:
    assert deposit(vendor_sell, qty, duration, mult) == expected


def test_deposit_never_below_one_and_unknown_stays_unknown() -> None:
    rng = random.Random(5)
    for _ in range(2000):
        d = deposit(rng.randint(0, 50), rng.randint(1, 5), rng.choice([120, 480, 1440]), 1)
        assert d is not None
        assert d >= 1
    for dur in (120, 480, 1440):
        assert deposit(None, 20, dur, 1) is None
        assert deposit(None, 20, dur, 5) is None


def test_sell_probability_example() -> None:
    odds = sale_odds(40, 20, 100)
    assert odds is not None
    assert odds.tau_days == pytest.approx(0.5)
    assert odds.days_to_sell == pytest.approx(0.75)
    assert sell_probability(odds, 1440) == pytest.approx(0.7364, abs=5e-5)
    assert sell_probability(odds, 480) == pytest.approx(0.3588, abs=5e-5)
    assert sell_probability(odds, 120) == pytest.approx(0.1052, abs=5e-5)


def test_sell_probability_unknown_rate_and_clip() -> None:
    assert sale_odds(10, 1, None) is None
    assert sale_odds(10, 1, 0) is None
    fast = sale_odds(0, 1, 1_000_000)
    slow = sale_odds(100_000, 1, 0.01)
    assert fast is not None and slow is not None
    assert sell_probability(fast, 1440) == 0.98
    assert sell_probability(slow, 120) == 0.02


def test_sale_plan_example() -> None:
    plan = sale_plan(
        20, 1_000, cut_bps=FACTION, deposit_mult=1, vendor_sell=225, ahead=40, rate=100
    )
    assert plan is not None
    rows = {o.duration: o for o in plan.options}
    expected = {
        1440: (2_700, 966.47, 1.3580, 135.80, 1_102.27),
        480: (900, 1_608.22, 0.9290, 92.90, 1_701.12),
        120: (225, 1_914.58, 0.7924, 79.24, 1_993.83),
    }
    for d, (dep, loss, days, hold, total) in expected.items():
        o = rows[d]
        assert o.deposit == dep
        assert round(o.deposit_loss, 2) == loss
        assert round(o.expected_days, 4) == days
        assert round(o.hold_cost, 2) == hold
        assert round(o.total, 2) == total
    assert plan.duration == 1440
    assert plan.net_revenue == 18_034
    assert plan.days_to_sell == pytest.approx(0.75)
    assert not plan.deposit_unknown


def test_sale_plan_on_blackwater_pays_five_deposits_and_the_15_percent_cut() -> None:
    """P15 D1-3: the suite passed with the deposit multiplier ignored in `sale_plan`. The
    example of section 5 on Blackwater: the same `q`, every deposit five times the faction
    one (section 3), the cut 15% (section 1)."""
    plan = sale_plan(20, 1_000, cut_bps=BW, deposit_mult=5, vendor_sell=225, ahead=40, rate=100)
    assert plan is not None
    assert {o.duration: o.deposit for o in plan.options} == {
        1440: 13_500,  # 5 x 2,700
        480: 4_500,  # 5 x 900
        120: 1_125,  # 5 x 225
    }
    assert plan.duration == 1440 and plan.deposit == 13_500
    assert round(plan.deposit_loss, 2) == 4_832.36  # 13,500 x (1 - q) / q, q = 0.7364
    assert plan.net_revenue == 12_168  # proceeds(20,000) = 17,000, less 4,832.36


def test_sale_plan_uses_the_competition_it_is_given() -> None:
    """P15 D1-3: the suite passed with `competition` dropped inside `sale_plan` (only the
    advisor's test noticed). The example of section 4 with COMPETITION 3.0: `tau_days`
    stays 0.5, `days_to_sell` = 1.5, `q(1440)` = 1 - exp(-0.6667) = 0.4866."""
    plan = sale_plan(
        20,
        1_000,
        cut_bps=FACTION,
        deposit_mult=1,
        vendor_sell=225,
        ahead=40,
        rate=100,
        competition=3.0,
    )
    assert plan is not None
    assert plan.days_to_sell == pytest.approx(1.5)
    assert plan.duration == 1440 and plan.q == pytest.approx(0.4866, abs=5e-5)
    assert round(plan.deposit_loss, 2) == 2_848.90  # 2,700 x 0.5134 / 0.4866
    assert plan.net_revenue == 16_151  # 19,000 - 2,848.90
    odds = sale_odds(40, 20, 100, 3.0)
    assert odds is not None and odds.tau_days == pytest.approx(0.5)
    assert sell_probability(odds, 480) == pytest.approx(0.1993, abs=5e-5)


def test_sale_plan_unknown_deposit_uses_1440_and_no_loss() -> None:
    plan = sale_plan(
        20, 1_000, cut_bps=FACTION, deposit_mult=1, vendor_sell=None, ahead=40, rate=100
    )
    assert plan is not None
    assert plan.duration == 1440
    assert plan.deposit is None
    assert plan.deposit_unknown
    assert plan.deposit_loss == 0
    assert plan.net_revenue == 19_000


def test_sale_plan_unknown_rate() -> None:
    assert (
        sale_plan(5, 100, cut_bps=FACTION, deposit_mult=1, vendor_sell=10, ahead=0, rate=None)
        is None
    )


def test_sale_plan_tie_takes_longer() -> None:
    # Saturated q (0.98) on every duration with a zero hold rate and deposit 1 everywhere:
    # equal totals, so the longest duration wins.
    plan = sale_plan(
        1,
        10,
        cut_bps=FACTION,
        deposit_mult=1,
        vendor_sell=0,
        ahead=0,
        rate=10**9,
        hold_rate=0.0,
    )
    assert plan is not None
    assert {o.total for o in plan.options} == {plan.options[0].total}
    assert plan.duration == 1440


def test_round_half_up_and_profit() -> None:
    assert round_half_up(2.5) == 3
    assert round_half_up(18_033.53) == 18_034
    assert round_half_up(-0.5) == 0
    profit, roi = flip_profit(22_432, 16_500)
    assert profit == 5_932
    assert roi == pytest.approx(0.3595, abs=5e-5)
    assert vendor_profit(225, 150) == 75
    assert vendor_profit(None, 150) is None
    assert math.isclose(flip_profit(0, 0)[1], 0.0)
