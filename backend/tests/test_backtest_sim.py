"""Spec 11 section 7: the simulator on scripted books and sales, computed by hand."""

from __future__ import annotations

import pickle
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest

from fah.backtest.decide import Advisor
from fah.backtest.metrics import overdue
from fah.backtest.sim import (
    Leg,
    Order,
    Prediction,
    Relist,
    SimConfig,
    SimState,
    Simulator,
    StepView,
    Trade,
)
from fah.strategy.planner import Book, House
from fah.strategy.strategies import Opportunity

T0 = datetime(2026, 12, 20, 10, 2, 30, tzinfo=UTC)
A, BW = 111, 117
HOUSES = {A: House(A, 500, 1), BW: House(BW, 1500, 5)}
PRED = Prediction(buy_cost=1, exp_profit=1, cons_profit=1, days_to_sell=1.0, q=0.5)


def at(h: float) -> datetime:
    return T0 + timedelta(hours=h)


def order(
    sku: int,
    qty: int,
    limit: int,
    price: int,
    duration: int = 1440,
    strategy: str = "dip",
    sell_house: int = A,
    post_at: datetime | None = None,
    to_vendor: bool = False,
) -> Order:
    return Order(
        strategy=strategy,
        tier="A",
        sell_house=sell_house,
        sku=sku,
        qty=qty,
        sell_price=price,
        duration=duration,
        legs=(Leg(A, sku, qty, limit),),
        predicted=PRED,
        post_at=post_at,
        to_vendor=to_vendor,
    )


def view(
    h: float, books: Mapping[int, Mapping[int, Book]], sold: Mapping[tuple[int, int], int]
) -> StepView:
    return StepView(ts=at(h), books=books, sold=sold)


def sim(
    script: Mapping[datetime, list[Order]],
    *,
    budget: int = 1_000_000,
    vendor: Mapping[int, int | None] | None = None,
    commodity: frozenset[int] = frozenset({1}),
    relist: Relist | None = None,
) -> Simulator:
    return Simulator(
        SimConfig(budget, HOUSES, vendor or {1: 100}, commodity),
        lambda v, _s: script.get(v.ts, []),
        lambda _v, _t: relist,
    )


def _fair(value: int | None, _house: int, _sku: int) -> int | None:
    return value


def only(s: Simulator) -> Trade:
    trades = s.state.open + s.state.closed
    assert len(trades) == 1
    return trades[0]


def test_a_buy_gone_by_the_next_snapshot_does_not_fill() -> None:
    s = sim({at(0): [order(1, 10, 1000, 1500)]})
    s.step(view(0, {A: {1: [(900, 10)]}}, {}))
    s.step(view(1, {A: {1: [(1100, 10)]}}, {}))
    assert s.state.cash == 1_000_000 and not s.state.open and not s.state.closed
    stat = next(iter(s.state.orders.values()))
    assert (stat.orders, stat.filled_orders, stat.planned_units, stat.filled_units) == (1, 0, 10, 0)


def test_a_buy_does_not_fill_more_than_two_hours_later() -> None:
    book = {A: {1: [(900, 10)]}}
    for gap, units in ((2.0, 10), (2.1, 0)):
        s = sim({at(0): [order(1, 10, 1000, 1500)]})
        s.step(view(0, book, {}))
        s.step(view(gap, book, {}))
        assert next(iter(s.state.orders.values())).filled_units == units
        assert not any(t.after_pause for t in s.state.open)  # decided before the pause


def test_a_posting_sells_only_after_the_units_ahead_of_it() -> None:
    s = sim({at(0): [order(1, 10, 1000, 1500)]})
    book = {A: {1: [(900, 10), (1400, 30), (1500, 5)]}}
    s.step(view(0, book, {}))
    s.step(view(1, book, {}))  # bought; 30 units are listed below 1,500
    after = {A: {1: [(1400, 30), (1500, 5)]}}
    s.step(view(2, after, {(A, 1): 30}))
    assert only(s).left == 10  # the market sold exactly the units ahead
    s.step(view(3, after, {(A, 1): 34}))
    assert only(s).left == 6
    s.step(view(4, after, {(A, 1): 100}))
    assert only(s).left == 0


def test_an_expired_posting_loses_its_deposit_and_is_posted_again() -> None:
    s = sim({at(0): [order(1, 10, 1000, 1500, 120)]}, relist=Relist(1300, 480))
    book = {A: {1: [(900, 10)]}}
    s.step(view(0, book, {}))
    s.step(view(1, book, {}))
    # 100 x 10 x 5% = 50 deposit
    assert s.state.cash == 1_000_000 - 9_000 - 50
    s.step(view(2, {A: {}}, {}))
    assert only(s).n_expired == 0
    s.step(view(3, {A: {}}, {}))  # two hours after the posting
    t = only(s)
    assert (t.n_expired, t.deposit_lost, t.first_sold) == (1, 50, 0)
    assert t.posting is not None and (t.posting.price, t.posting.deposit) == (1300, 200)
    assert s.state.cash == 1_000_000 - 9_000 - 50 - 200


def test_a_posting_that_ends_inside_a_pause_gets_its_part_of_the_sales() -> None:
    s = sim({at(0): [order(1, 10, 1000, 1500, 120)]}, relist=Relist(1300, 480))
    s.step(view(0, {A: {1: [(900, 10)]}}, {}))
    s.step(view(1, {A: {1: [(900, 10)]}}, {}))
    s.step(view(6, {A: {}}, {(A, 1): 10}))  # up for 2 of the 5 hours: 4 of the 10 sales
    t = only(s)
    assert (t.left, t.first_sold, t.after_pause) == (6, 4, True)


def test_a_trade_that_waited_is_late_only_after_its_time_for_sale() -> None:
    """Spec 11 section 3, "Overdue": the time runs from the hour a cycle trade waited for,
    also when its first listing has expired. Bought at hour 1, for sale from hour 30: with
    two days allowed it is late after hour 78, not after hour 49."""
    waits = order(1, 10, 1000, 1500, 480, "cycle", post_at=at(30))
    s = sim({at(0): [waits]}, relist=Relist(1300, 480))
    book = {A: {1: [(900, 10)]}}
    for h in range(80):
        s.step(view(h, book, {}))
    t = only(s)
    assert t.opened == at(1) and t.n_expired >= 5
    assert not overdue(t, at(78)) and overdue(t, at(78.1))


def test_the_same_listing_is_not_bought_twice() -> None:
    script = {at(h): [order(1, 10, 1000, 1500)] for h in range(4)}
    book = {A: {1: [(800, 4), (900, 10), (2000, 5)]}}
    s = sim(script)
    for h in range(5):
        s.step(view(h, book, {}))
    # 14 units at or below the limit in every snapshot: 10, then 4, then nothing
    assert sorted(t.qty for t in s.state.open) == [4, 10]
    s = sim(script)
    for h in range(3):
        s.step(view(h, book, {}))
    # the 800s are sold in history and new ones appear: they can be bought again
    s.step(view(3, {A: {1: [(900, 10)]}}, {}))
    s.step(view(4, book, {}))
    assert sorted(t.qty for t in s.state.open) == [4, 4, 10]


def test_two_orders_on_one_book_do_not_share_units() -> None:
    s = sim({at(0): [order(1, 3, 1000, 1500), order(1, 3, 1000, 1500, strategy="cycle")]})
    book = {A: {1: [(800, 4)]}}
    s.step(view(0, book, {}))
    s.step(view(1, book, {}))
    assert [(t.qty, t.cost) for t in s.state.open] == [(3, 2400), (1, 800)]


def test_a_craft_is_made_only_when_every_reagent_filled() -> None:
    def craft() -> Order:
        return Order(
            strategy="craft",
            tier="A",
            sell_house=A,
            sku=1,
            qty=5,
            sell_price=3000,
            duration=1440,
            legs=(Leg(A, 7, 10, 100), Leg(A, 8, 5, 200)),
            predicted=PRED,
            craft=True,
            fixed_cost=50,
        )

    for eights, made in ((5, True), (4, False)):
        s = sim({at(0): [craft()]})
        s.step(view(0, {A: {}}, {}))
        s.step(view(1, {A: {7: [(100, 10)], 8: [(150, eights)]}}, {}))
        t = only(s)
        assert t.unmade is not made
        assert t.cost == 1000 + 150 * eights + (50 if made else 0)
        assert (t.posting is not None) is made
        if not made:  # held at cost
            assert s.state.equity[-1][2] == t.cost


def test_a_craft_made_is_remembered_for_its_cooldown() -> None:
    o = replace(
        order(1, 1, 100, 3000), strategy="craft", craft=True, crafts=1, cooldown="recipe 9",
        cooldown_s=2 * 3600,
    )  # fmt: skip
    s = sim({at(0): [o], at(3): [o]})
    for h in range(5):  # the second order finds no reagent, so nothing is made
        s.step(view(h, {A: {1: [(100, 1)]} if h < 3 else {}}, {}))
    assert s.state.on_cooldown("recipe 9", at(2)) == 1  # made at hour 1
    assert s.state.on_cooldown("recipe 9", at(3)) == 0  # a full cooldown later
    assert s.state.on_cooldown("recipe 8", at(2)) == 0


def test_unsold_stock_is_worth_at_most_its_fair_value() -> None:
    """100 units bought at 500, posted at 5,000 and unsold. Sold at once they would fetch
    the lowest listing less a copper, 5% cut; but not 9,999 each because everything
    cheaper was just bought out: the fair value is 700."""
    s = sim({at(0): [order(1, 100, 500, 5_000)]})
    s.step(view(0, {A: {1: [(500, 100), (800, 10)]}}, {}))
    s.step(view(1, {A: {1: [(500, 100), (800, 10)]}}, {}))
    t = only(s)
    for book, fair, worth in (
        ([(501, 5)], 700, 47_500),  # 100 x 500
        ([(10_000, 5)], 700, 66_500),  # 100 x 700
        ([(10_000, 5)], None, 949_905),  # no fair value known: 100 x 9,999
        ([], 700, 50_000),  # not listed: at cost
    ):
        v = replace(view(2, {A: {1: book}}, {}), fair=partial(_fair, fair))
        assert s.liquidation(v, t) == worth


def test_a_craft_is_cut_to_the_cooldowns_that_are_up() -> None:
    o = Opportunity(
        strategy="craft", buy_house=A, sell_house=A, sku_id=1, qty=4, max_buy_price=0,
        buy_cost=402, sell_price=3000, exp_profit=1000, cons_profit=602, roi=2.5,
        days_to_sell=1.0, confidence=0.5, score=1.0,
        details={
            "recipe_id": 9, "cooldown_s": 23 * 3600, "characters": 2, "units": 12,
            "shopping": [{"item_id": 7, "qty": 8, "cost": 402, "limit": 60, "source": "ah"}],
        },
    )  # fmt: skip
    state = SimState(cash=1000)
    [r] = Advisor.ready([o], at(30), state)  # two characters: two of the four crafts
    assert (r.qty, r.details["units"], r.buy_cost) == (2, 6, 201)
    assert (r.exp_profit, r.cons_profit, r.details["shopping"][0]["qty"]) == (500, 301, 4)
    state.waiting["recipe 9"] = [(at(10 + 23), 1)]
    [r] = Advisor.ready([o], at(30), state)  # one of them is used up
    assert (r.qty, r.details["units"]) == (1, 3)
    state.waiting["recipe 9"].append((at(29 + 23), 1))
    assert Advisor.ready([o], at(30), state) == []
    [r] = Advisor.ready([o], at(33), state)  # 23 hours after the first
    assert r.qty == 1
    free = replace(o, details={**o.details, "cooldown_s": None})
    assert Advisor.ready([free], at(30), state) == [free]
    # a transmute of 47 hours at hour 10 holds one character for every transmute
    shared = replace(o, details={**o.details, "cooldown_group": "transmute"})
    state.waiting["transmute"] = [(at(10 + 47), 1)]
    assert [r.qty for r in Advisor.ready([shared], at(56), state)] == [1]
    assert [r.qty for r in Advisor.ready([shared], at(57), state)] == [2]


def _five_trades() -> tuple[Simulator, list[StepView]]:
    script = {
        at(0): [
            order(1, 10, 1000, 1500),
            order(2, 3, 5000, 8000, 120),
            order(3, 10, 499, 500, strategy="vendor", to_vendor=True),
            order(4, 20, 300, 600, 480, strategy="route", sell_house=BW),
            order(5, 100, 100, 90, strategy="cycle", post_at=at(1.5)),
        ]
    }
    s = sim(
        script,
        vendor={1: 100, 2: 200, 3: 500, 4: 50, 5: None},
        commodity=frozenset({1, 4, 5}),
        relist=Relist(7000, 480),
    )
    first = {
        A: {
            1: [(600, 4), (900, 10), (2000, 9)],
            2: [(5000, 3)],
            3: [(400, 10)],
            4: [(250, 20)],
            5: [(100, 100)],
        },
        BW: {4: [(550, 5)]},
    }
    later = {A: {1: [(900, 4), (2000, 9)]}, BW: {}}
    views = [
        view(0, first, {}),
        view(1, first, {(A, 1): 500, (A, 2): 500}),  # before anything was posted
        view(2, later, {(A, 1): 9, (A, 2): 1, (BW, 4): 20}),
        view(3, later, {(A, 1): 20, (A, 2): 2, (A, 5): 50, (BW, 4): 3}),
        view(4, later, {(A, 2): 10, (A, 5): 100, (BW, 4): 5}),
    ]
    return s, views


def test_five_trades_end_with_the_cash_computed_by_hand() -> None:
    """1. Dip, commodity: 4 x 600 + 6 x 900 = 7,800; deposit 100 x 10 x 60% = 600. Four 900s
       stay ahead. Sold 9: 5 are ours, 7,500 - 375 + 300 back. Sold 20: the other 5. +6,450.
    2. Dip, no commodity (half of the sales): 3 x 5,000; deposit 200 x 3 x 5% = 30. Sold 1:
       none. Sold 2: one for 8,000 - 400, 10 back; it expires, 20 lost. Two again at 7,000
       (deposit 80): 14,000 - 700 + 80. 22,000 - 1,100 - 20 - 15,000 = +5,880.
    3. Vendor: 10 x 400, sold for 10 x 500. +1,000.
    4. Route: 20 x 250; deposit 50 x 20 x 20% x 5 = 1,000; 5 units ahead on Blackwater.
       15, 3 and 2 units at 600 less 15%: 12,000 - 1,800 - 5,000 = +5,200.
    5. Cycle, posted from the third snapshot on, no known deposit: 100 x 100, sold in two
       halves at 90: 9,000 - 450 - 10,000 = -1,450."""
    s, views = _five_trades()
    for v in views:
        s.step(v)
    assert not s.state.open
    profit = {t.sku: t.profit for t in s.state.closed}
    assert profit == {1: 6_450, 2: 5_880, 3: 1_000, 4: 5_200, 5: -1_450}
    assert s.state.cash == 1_000_000 + 17_080
    assert s.state.equity[-1] == (at(4), 1_017_080, 0)
    two = next(t for t in s.state.closed if t.sku == 2)
    assert (two.first_sold, two.first_qty, two.n_postings, two.n_expired) == (1, 3, 2, 1)
    # held 1 h with 7,800 and 1 h with half of it left
    one = next(t for t in s.state.closed if t.sku == 1)
    assert one.copper_days == pytest.approx((7_800 + 3_900) / 24)


def test_a_stopped_run_continues_from_its_saved_state() -> None:
    s, views = _five_trades()
    for v in views[:3]:
        s.step(v)
    saved: SimState = pickle.loads(pickle.dumps(s.state))  # noqa: S301
    again = Simulator(s.config, lambda _v, _s: [], s.reprice, saved)
    for v in views[3:]:
        again.step(v)
    assert again.state.cash == 1_017_080
