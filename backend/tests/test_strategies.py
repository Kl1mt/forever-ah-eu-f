import math
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from fah.strategy.planner import House, Reject, SellStats
from fah.strategy.settings import StrategySettings
from fah.strategy.strategies import (
    Opportunity,
    cycle,
    cycle_prices,
    dip,
    in_buy_window,
    next_window_start,
    realm_hour,
    route,
    sell_effect,
    vendor,
)

A = House(111, 500, 1)
BW = House(117, 1500, 5)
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
BAL = StrategySettings.for_profile("balanced")
VBOOK = [(150, 12), (200, 8), (224, 5), (230, 40)]


def test_vendor_example_not_emitted() -> None:
    assert vendor(1, VBOOK, A, 225, None, BAL) == Reject("profit under the minimum")


def test_vendor_example_emitted_with_lower_bar() -> None:
    o = vendor(1, VBOOK, A, 225, None, replace(BAL, vendor_min_profit=1_000))
    assert isinstance(o, Opportunity)
    assert (o.qty, o.buy_cost, o.exp_profit) == (25, 4_520, 1_105)
    assert o.max_buy_price == 224
    assert o.cons_profit == 663  # floor(0.6 x 1,105)
    assert o.days_to_sell == 0
    assert o.confidence == 1.0
    assert o.score == pytest.approx(663 / (4_520 * 0.25))


def test_vendor_suffixed_and_unknown() -> None:
    o = vendor(1, VBOOK, A, 225, "1:2", replace(BAL, vendor_min_profit=1_000))
    assert isinstance(o, Opportunity)
    assert o.confidence == 0.7
    assert o.details["flags"] == ["check_tooltip"]
    assert vendor(1, VBOOK, A, None, None, BAL) == Reject("no vendor price")
    assert vendor(1, VBOOK, A, 0, None, BAL) == Reject("no vendor price")
    assert vendor(1, [(300, 4)], A, 225, None, BAL) == Reject("nothing under the vendor price")


def test_vendor_max_cost() -> None:
    o = vendor(1, VBOOK, A, 225, None, replace(BAL, vendor_min_profit=100), max_cost=2_000)
    assert isinstance(o, Opportunity)
    assert (o.qty, o.buy_cost) == (13, 1_800 + 200)


def test_dip_emits_with_lower_min_profit() -> None:
    assert dip(5, BOOK, STATS, A, 225, BAL) == Reject("profit under the minimum")
    o = dip(5, BOOK, STATS, A, 225, replace(BAL, min_profit=5_000))
    assert isinstance(o, Opportunity)
    assert (o.strategy, o.buy_house, o.sell_house, o.qty, o.exp_profit) == (
        "dip",
        111,
        111,
        25,
        5_932,
    )


def test_route_uses_sell_house_fees_and_travel() -> None:
    stats = replace(STATS, fv=3_000, fv_cons=2_900)
    o = route(5, [(1_000, 30)], A, [(2_900, 3)], stats, BW, 225, BAL)
    assert isinstance(o, Opportunity)
    assert (o.buy_house, o.sell_house) == (111, 117)
    assert o.max_buy_price == 2_550 * 10000 // 11500  # proceeds(3,000) on Blackwater
    assert o.details["travel"] is True
    assert o.details["ahead"] == 3  # nothing removed: bought on another house


def test_realm_hours_and_windows() -> None:
    # Wednesday 2026-12-16 20:30 UTC = 21:30 Paris (CET): hour of week 2*24+21 = 69
    now = datetime(2026, 12, 16, 20, 30, tzinfo=UTC)
    assert realm_hour(now, "weekly") == 69
    assert realm_hour(now, "daily") == 21
    assert in_buy_window(now, "weekly", 67)  # 67, 68, 69 window
    assert in_buy_window(now, "weekly", 66)  # one hour after the window
    assert in_buy_window(now, "weekly", 70)  # one hour before
    assert not in_buy_window(now, "weekly", 65)
    assert not in_buy_window(now, "weekly", 71)
    assert in_buy_window(now, "daily", 22)
    # wrap: hour of day 0 with window starting at 23 (one hour after 23 is 0)
    midnight = datetime(2026, 12, 16, 23, 10, tzinfo=UTC)  # 00:10 Paris
    assert realm_hour(midnight, "daily") == 0
    assert in_buy_window(midnight, "daily", 23)
    assert in_buy_window(midnight, "daily", 1)  # one hour before a window at 1
    assert realm_hour(midnight, "weekly") == 72  # Thursday 00
    assert in_buy_window(midnight, "weekly", 71)
    assert not in_buy_window(midnight, "weekly", 167)


def test_next_window_start() -> None:
    now = datetime(2026, 12, 16, 20, 30, tzinfo=UTC)  # Wed 21:30 Paris
    assert next_window_start(now, "daily", 21) == datetime(2026, 12, 16, 20, tzinfo=UTC)
    assert next_window_start(now, "daily", 22) == datetime(2026, 12, 16, 21, tzinfo=UTC)
    assert next_window_start(now, "daily", 3) == datetime(2026, 12, 17, 2, tzinfo=UTC)
    # Sunday 20:00 Paris = hour of week 6*24+20 = 164
    assert next_window_start(now, "weekly", 164) == datetime(2026, 12, 20, 19, tzinfo=UTC)
    # across the spring DST change (2027-03-28 02:00 CET -> 03:00 CEST)
    sat = datetime(2027, 3, 27, 12, tzinfo=UTC)
    assert next_window_start(sat, "daily", 10) == datetime(2027, 3, 28, 8, tzinfo=UTC)


def test_cycle_prices_and_sell_effect() -> None:
    effect = [0.0] * 168
    effect[100], effect[101], effect[102] = 0.06, 0.09, 0.03
    assert sell_effect(effect, "weekly", 100) == pytest.approx(0.06)
    daily = [0.0] * 168
    daily[23], daily[0], daily[1] = 0.03, 0.06, 0.09
    assert sell_effect(daily, "daily", 23) == pytest.approx(0.06)
    lvl = math.log(1_000)
    assert cycle_prices(lvl, 0.06, 0.08) == (1_062, 1_020)  # 1061.84, 1020.20


def cycle_kw(**over: object) -> dict[str, object]:
    effect = [0.0] * 168
    for h in (68, 69, 70):
        effect[h] = 0.0
    for h in (100, 101, 102):
        effect[h] = 0.06
    kw: dict[str, object] = {
        "now": datetime(2026, 12, 16, 20, 30, tzinfo=UTC),  # hour of week 69
        "kind": "weekly",
        "tradable": True,
        "buy_start": 68,
        "sell_start": 100,
        "effect": effect,
        "level": math.log(1_000),
    }
    kw.update(over)
    return kw


def test_cycle_emits_in_window_with_cycle_prices() -> None:
    s = replace(BAL, min_profit=5_000)
    book = [(600, 10), (700, 15), (1_100, 200)]
    o = cycle(5, book, STATS, A, 225, s, **cycle_kw())  # type: ignore[arg-type]
    assert isinstance(o, Opportunity)
    assert (o.qty, o.buy_cost) == (25, 16_500)
    assert o.details["ahead"] == 0
    assert o.strategy == "cycle"
    assert o.sell_price == 1_062
    assert o.details["s_cons"] == 1_020
    assert o.details["sell_window"] == "2026-12-18T03:00:00+00:00"  # Fri 04:00 Paris
    assert o.max_buy_price == 1_009 * 10000 // 11500  # proceeds(1,062) = 1,009


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"tradable": False}, "no tradable cycle"),
        ({"kind": None}, "no tradable cycle"),
        ({"level": None}, "no forecast level"),
        ({"buy_start": 10}, "outside the buy window"),
    ],
)
def test_cycle_rejects(over: dict[str, object], reason: str) -> None:
    s = replace(BAL, min_profit=5_000)
    assert cycle(5, BOOK, STATS, A, 225, s, **cycle_kw(**over)) == Reject(reason)  # type: ignore[arg-type]
