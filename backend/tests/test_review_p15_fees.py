"""Regression tests for the fee defects of the P15 review (area D1: the sell advisor's
use of the fees, and the cut of an edited sale)."""

from __future__ import annotations

from typing import Any

import pytest

from fah.strategy import advisor
from fah.strategy.planner import House, SellStats
from fah.strategy.settings import StrategySettings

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
