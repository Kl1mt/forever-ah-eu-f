"""Ledger core (spec 09 section 3, P10 task 1)."""

from __future__ import annotations

import random
import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from fah.ledger import core
from fah.ledger.core import Anchor, LedgerError, Trade
from fah.strategy import fees

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
H = 111  # faction house, cut 5%
BW = 117  # Blackwater, cut 15%
CUT = {H: 500, BW: 1500}

_ids = iter(range(1, 10**6))


def tr(
    side: str,
    qty: int,
    unit: int,
    *,
    hours: float = 0,
    sku: int = 1,
    house: int = H,
    total: int | None = None,
    cut: int | None = None,
    **kw: object,
) -> Trade:
    tot = unit * abs(qty) if total is None else total
    if cut is None:
        cut = fees.cut(tot, CUT[house]) if side == "sell" else 0
    return Trade(
        trade_id=next(_ids),
        ts=T0 + timedelta(hours=hours),
        house_id=house,
        sku_id=sku,
        side=side,
        qty=qty,
        unit_price=unit,
        total=tot,
        cut=cut,
        **kw,  # type: ignore[arg-type]
    )


def test_spec09_example() -> None:
    trades = [tr("buy", 10, 100), tr("buy", 10, 120, hours=1), tr("sell", 15, 150, hours=2)]
    sale = trades[2]
    assert (sale.total, sale.cut, sale.total - sale.cut) == (2250, 112, 2138)
    led = core.replay(trades)
    assert sum(r.cost for r in led.realized) == 1600
    assert core.pnl_total(led.realized) == 538
    pos = led.positions[(H, 1)]
    assert (pos.qty, pos.cost_basis, pos.avg_cost) == (5, 600, 120)
    # the cut per unit would have given 2,145
    assert 15 * fees.proceeds(150, 500) == 2145


def test_selling_more_than_held_is_rejected() -> None:
    trades = [tr("buy", 5, 100), tr("sell", 6, 150, hours=1)]
    with pytest.raises(LedgerError) as e:
        core.validate(trades)
    assert e.value.trade_id == trades[1].trade_id
    assert "only 5 are held" in e.value.message


def test_sale_before_its_buy_is_rejected() -> None:
    with pytest.raises(LedgerError):
        core.validate([tr("buy", 5, 100, hours=2), tr("sell", 5, 150, hours=1)])


def test_sale_spanning_three_lots() -> None:
    trades = [
        tr("buy", 3, 100),
        tr("buy", 4, 110, hours=1, strategy="dip", opp_id=7),
        tr("buy", 5, 130, hours=2),
        tr("sell", 10, 200, hours=24),
    ]
    led = core.replay(trades)
    parts = led.realized
    assert [p.qty for p in parts] == [3, 4, 3]
    assert [p.cost for p in parts] == [300, 440, 390]
    # proceeds 2,000 - 100 = 1,900 split by quantity, adding up exactly
    assert [p.proceeds for p in parts] == [570, 760, 570]
    assert sum(p.proceeds for p in parts) == 1900
    assert core.pnl_total(parts) == 1900 - 1130
    assert parts[1].strategy == "dip" and parts[1].opp_id == 7
    assert parts[0].held_days == pytest.approx(1.0)
    pos = led.positions[(H, 1)]
    assert (pos.qty, pos.cost_basis) == (2, 260)


def test_partial_lot_cost_rounds_half_up_and_keeps_the_rest() -> None:
    led = core.replay([tr("buy", 3, 0, total=100), tr("sell", 1, 50, hours=1)])
    assert led.realized[0].cost == 33  # 100 / 3 = 33.3
    assert led.positions[(H, 1)].cost_basis == 67
    led = core.replay([tr("buy", 2, 0, total=101), tr("sell", 1, 50, hours=1)])
    assert led.realized[0].cost == 51  # 50.5 rounds half up


def test_crafting_consumes_reagents_and_creates_a_lot_at_cost() -> None:
    trades = [
        tr("buy", 10, 50, sku=11),  # reagent A
        tr("buy", 4, 200, sku=12, hours=1),  # reagent B
        tr("craft_in", 6, 0, sku=11, hours=2, batch=1),
        tr("craft_in", 2, 0, sku=12, hours=2, batch=1),
        tr("craft_out", 2, 0, sku=20, hours=2, batch=1),
        tr("sell", 2, 700, sku=20, hours=5),
    ]
    led = core.replay(trades)
    assert led.craft_cost[trades[4].trade_id] == 6 * 50 + 2 * 200
    assert led.positions[(H, 11)].qty == 4
    assert led.positions[(H, 12)].qty == 2
    sale = [r for r in led.realized if r.sku_id == 20]
    assert len(sale) == 1 and sale[0].cost == 700 and sale[0].strategy == "craft"
    assert sale[0].profit == 1400 - 70 - 700
    assert core.pnl_total(led.realized) == 630  # crafting itself books no profit


def test_craft_needs_its_reagents() -> None:
    with pytest.raises(LedgerError):
        core.validate([tr("craft_in", 1, 0, sku=11, batch=1)])
    with pytest.raises(LedgerError):
        core.validate([tr("craft_out", 1, 0, sku=20, batch=9)])
    with pytest.raises(LedgerError):  # craft_in without batch
        core.validate([tr("buy", 1, 10, sku=11), tr("craft_in", 1, 0, sku=11, hours=1)])


def test_craft_out_without_batch_uses_its_total() -> None:
    led = core.replay([tr("craft_out", 3, 0, sku=20, total=900)])
    assert led.positions[(H, 20)].cost_basis == 900


def test_vendor_sale_has_no_cut() -> None:
    led = core.replay([tr("buy", 20, 150), tr("vendor_sell", 20, 225, hours=1)])
    (r,) = led.realized
    assert (r.proceeds, r.cost, r.profit) == (4500, 3000, 1500)
    assert led.positions[(H, 1)].qty == 0
    assert sum(c for _, c in led.cash) == 1500
    with pytest.raises(LedgerError):
        core.validate([tr("buy", 1, 1), tr("vendor_sell", 1, 1, cut=1, hours=1)])


def test_adjustment_adds_and_removes() -> None:
    trades = [
        tr("adjust", 8, 90),  # holdings entered at their real cost
        tr("adjust", -3, 0, hours=1),  # three used up: written off at cost
        tr("sell", 5, 100, hours=2),
    ]
    led = core.replay(trades)
    assert led.cash == [(trades[2].ts, 475)]  # adjustments do not touch the wallet
    off = [r for r in led.realized if r.side == "adjust"]
    assert off[0].profit == -270
    assert core.pnl_total(led.realized) == -270 + 475 - 450
    with pytest.raises(LedgerError):
        core.validate([tr("adjust", -1, 0)])


def test_lost_deposit_is_charged_to_the_sku_and_day() -> None:
    led = core.replay([tr("deposit_lost", 1, 0, total=180, sku=5, strategy="dip")])
    (r,) = led.realized
    assert (r.sku_id, r.day, r.profit, r.strategy) == (5, date(2026, 12, 20), -180, "dip")
    assert led.cash == [(T0, -180)]


def test_the_profit_of_an_item_names_its_lost_deposits() -> None:
    """Spec 09 section 3: held at 560, sold at 504; another listing of it was cancelled."""
    led = core.validate(
        [
            tr("buy", 1, 560),
            tr("deposit_lost", 1, 0, total=3, hours=1),
            tr("sell", 1, 504, hours=2),
        ]
    )
    (sale,) = [r for r in led.realized if r.side == "sell"]
    assert (sale.proceeds, sale.profit) == (479, -81)
    for group in core.GROUPS:
        (row,) = core.pnl(led.realized, group)
        assert (row.qty, row.proceeds, row.cost, row.deposits_lost) == (1, 479, 563, 3)
        assert row.profit == -84
    assert core.pnl_total(led.realized) == -84


def test_move_carries_lots_at_cost() -> None:
    trades = [
        tr("buy", 10, 100, house=BW, strategy="route", opp_id=3),
        tr("move", 10, 0, house=BW, to_house=H, hours=1),
        tr("sell", 10, 150, hours=2),
    ]
    led = core.replay(trades)
    assert led.positions[(BW, 1)].qty == 0
    (r,) = led.realized
    assert (r.house_id, r.cost, r.proceeds, r.strategy, r.opp_id) == (H, 1000, 1425, "route", 3)
    with pytest.raises(LedgerError):
        core.validate([tr("buy", 1, 1), tr("move", 1, 0, to_house=H, hours=1)])


def test_a_purchase_knows_the_move_that_was_logged_with_it() -> None:
    route, away = tr("buy", 10, 100), tr("move", 10, 0, to_house=BW)
    twin, also = tr("buy", 10, 120), tr("move", 10, 0, to_house=BW)
    alone = tr("buy", 10, 130)  # one move belongs to one purchase
    others = [
        tr("move", 9, 0, to_house=BW),
        tr("move", 10, 0, house=BW, to_house=H),
        tr("move", 10, 0, to_house=BW, sku=2),
        tr("move", 10, 0, to_house=BW, hours=1),
        tr("sell", 10, 150),
    ]
    trades = [*others, also, away, alone, twin, route]
    assert core.carried(trades) == {route.trade_id: away, twin.trade_id: also}


@pytest.mark.parametrize("side", ["sell", "move"])
def test_thousands_of_lots_of_one_item_are_no_loop_inside_a_loop(side: str) -> None:
    """A booking of the addon's records can write thousands of purchases of one item in one second
    (P18). Every sale counted all of them, and every move sorted them."""
    n = 30_000
    house, to_house = (BW, H) if side == "move" else (H, None)
    trades = [tr("buy", 1, 100, house=on) for on in (H, BW) for _ in range(n)]
    trades += [tr(side, 1, 0, hours=1, house=house, to_house=to_house) for _ in range(n)]
    begin = time.process_time()
    led = core.validate(trades)
    assert time.process_time() - begin < 5  # a third of a second; it was 10 and 130
    held = {house: p.qty for (house, _), p in led.positions.items()}
    assert held == ({H: 2 * n, BW: 0} if side == "move" else {H: 0, BW: n})


def test_units_leave_the_stock_by_what_they_are_there_for() -> None:
    """Spec 07 section 6: two for a craft, ten to be sold again, and one that turned up. The replay
    books out the oldest first, for their cost. What crafts took after a time counts by itself."""
    stock = [tr("buy", 2, 100), tr("buy", 10, 90, hours=1, strategy="dip"), tr("adjust", 1, 0)]

    def left(*after: Trade, sku: int = 1, house: int = H) -> list[int]:
        def use(t: Trade) -> int:
            return 1 if t.strategy == "dip" else 0

        trades = [*after, *stock]
        held, used = core.stock_by_use(trades, use, 2, {H: stock[0].ts + timedelta(hours=1)})
        made = [t.qty for t in after if t.side == "craft_in"]
        assert used == ({(H, 1): [3, made[0] - 3]} if made else {})
        for late in ({}, {BW: stock[0].ts}, {H: stock[0].ts + timedelta(hours=2)}):
            assert core.stock_by_use(trades, use, 2, late) == (held, {})
        return held[house, sku]

    assert left() == [3, 10]
    assert left(tr("sell", 9, 120, hours=2)) == [3, 1]
    assert left(tr("sell", 11, 120, hours=2)) == [2, 0]
    assert left(tr("vendor_sell", 4, 1, hours=2)) == left(tr("adjust", -4, 0, hours=2)) == [3, 6]
    assert left(tr("craft_in", 4, 0, hours=2, batch=1)) == [0, 9]
    assert left(tr("craft_out", 5, 0, hours=2, batch=1)) == [8, 10]
    assert left(tr("deposit_lost", 1, 5, hours=2)) == [3, 10]
    # in the order of their time, and what is moved stays what it was
    sold = tr("sell", 1, 120, hours=0.5)
    assert left(sold) == [2, 10]
    away = tr("move", 11, 0, to_house=BW, hours=2)
    assert left(away) == [2, 0] and left(away, house=BW) == [1, 10]
    assert left(away, sku=2) == [0, 0]


def test_deleting_a_trade_recomputes_everything_after_it() -> None:
    a, b = tr("buy", 10, 100), tr("buy", 10, 120, hours=1)
    sale = tr("sell", 10, 150, hours=2)
    assert core.pnl_total(core.replay([a, b, sale]).realized) == 1425 - 1000
    # without the first buy the sale takes the 120 lot
    led = core.replay([b, sale])
    assert core.pnl_total(led.realized) == 1425 - 1200
    assert led.positions[(H, 1)].qty == 0
    # deleting the second buy leaves the first: a later sale of 15 would now be refused
    with pytest.raises(LedgerError):
        core.validate([a, tr("sell", 15, 150, hours=2)])


def test_craft_cost_follows_an_edited_reagent_buy() -> None:
    buy = tr("buy", 2, 100, sku=11)
    rest = [
        tr("craft_in", 2, 0, sku=11, hours=1, batch=4),
        tr("craft_out", 1, 0, sku=20, hours=1, batch=4),
    ]
    assert core.replay([buy, *rest]).positions[(H, 20)].cost_basis == 200
    cheaper = replace(buy, unit_price=80, total=160)
    assert core.replay([cheaper, *rest]).positions[(H, 20)].cost_basis == 160


def test_value_liquidation_and_fair() -> None:
    v = core.value(10, 1000, 1100, 500)
    assert v.liquidation == fees.proceeds(10 * 999, 500) == 9491
    assert v.fair == fees.proceeds(11000, 500) == 10450
    assert core.value(10, None, None, 500) == core.Value(None, None)


def test_wallet_follows_cash_flows_around_the_entries() -> None:
    cash = [(T0 + timedelta(hours=1), -1000), (T0 + timedelta(hours=5), 2000)]
    anchors = [Anchor(T0 + timedelta(hours=3), 50_000)]
    assert core.wallet_at(T0 + timedelta(hours=10), anchors, cash) == 52_000
    assert core.wallet_at(T0 + timedelta(hours=4), anchors, cash) == 50_000
    assert core.wallet_at(T0, anchors, cash) == 51_000  # before the entry: undo the buy
    assert core.wallet_at(T0, [], cash) is None


def test_net_worth_series() -> None:
    d0 = core.realm_day(T0)
    trades = [tr("buy", 10, 100), tr("sell", 5, 200, hours=24)]  # next day
    prices = {(d0, H, 1): 150}
    pts = core.net_worth_series(
        trades,
        [Anchor(T0 - timedelta(hours=1), 10_000)],
        lambda d, h, s: prices.get((d, h, s)),
        CUT,
        d0,
        d0 + timedelta(days=1),
    )
    assert [p.day for p in pts] == [d0, d0 + timedelta(days=1)]
    assert pts[0].wallet == 9000 and pts[0].positions == fees.proceeds(10 * 149, 500)
    # day 2 has no price: the 5 units left count at cost
    assert pts[1].wallet == 9000 + 950 and (pts[1].positions, pts[1].at_cost) == (500, 500)
    assert pts[1].total == 10_450


def test_net_worth_values_a_blackwater_position_at_15_percent() -> None:
    """P15 D1-3: the suite passed with the 5% cut on every house in `positions_value`.
    10 units held on Blackwater with the lowest listing at 2,001: proceeds(10 x 2,000) =
    20,000 - 3,000 = 17,000 (spec 05 section 1); on the faction house 19,000."""
    d0 = core.realm_day(T0)
    pts = core.net_worth_series(
        [tr("buy", 10, 100, house=BW), tr("buy", 10, 100)],
        [],
        lambda d, h, s: 2001,
        CUT,
        d0,
        d0,
    )
    assert (pts[0].positions, pts[0].at_cost) == (17_000 + 19_000, 0)
    led = core.replay([tr("buy", 10, 100, house=BW)])
    assert core.positions_value(led.open_positions(), lambda h, s: 2001, CUT) == (17_000, 0)


def test_outcomes_by_opportunity() -> None:
    trades = [
        tr("buy", 10, 100, opp_id=42, strategy="dip"),
        tr("sell", 4, 150, hours=24),
        tr("sell", 6, 150, hours=72),
        tr("deposit_lost", 1, 0, total=30, opp_id=42, hours=30),
    ]
    out = core.outcomes(core.replay(trades).realized)[42]
    assert out.qty_sold == 10
    assert out.profit == 570 + 855 - 1000 - 30
    assert out.days == pytest.approx((4 * 1 + 6 * 3) / 10)


def test_score_advice_scales_the_prediction_to_the_units_sold() -> None:
    trades = [
        tr("buy", 10, 100, opp_id=42, strategy="dip"),
        tr("sell", 4, 150, hours=48),
        tr("buy", 5, 100, opp_id=7, strategy="route"),
    ]
    led = core.replay(trades)
    preds = [
        core.Prediction(42, "dip", units=12, exp_profit=500, cons_profit=200, days_to_sell=1.5),
        core.Prediction(7, "route", units=5, exp_profit=300, cons_profit=100, days_to_sell=None),
    ]
    a, b = core.score_advice(preds, trades, led.realized)
    # 4 of 10 units sold: predicted 500 * 4 / 12 = 166.67 -> 167; realized 570 - 400
    assert (a.bought, a.sold, a.pred_profit, a.realized, a.done) == (10, 4, 167, 170, False)
    assert a.error == 3 and a.days == pytest.approx(2.0)
    # nothing sold yet: no realized side
    assert (b.bought, b.sold, b.pred_profit, b.realized) == (5, 0, 0, 0)
    assert b.days is None and not b.done


def test_score_advice_counts_the_units_of_a_craft() -> None:
    """Spec 09 section 3: 5 crafts of 5 units each, 12,267 expected. The plan counts crafts and
    the sales units: all 25 sold gave a prediction of 61,335."""
    trades = [
        tr("buy", 5, 100, sku=2),
        tr("craft_in", 5, 0, sku=2, batch=1, hours=1),
        tr("craft_out", 25, 0, sku=1, batch=1, opp_id=9, strategy="craft", hours=1),
        tr("sell", 10, 700, sku=1, hours=5),
    ]
    advised = core.Prediction(
        9, "craft", units=25, exp_profit=12_267, cons_profit=1, days_to_sell=1
    )
    [part] = core.score_advice([advised], trades, core.replay(trades).realized)
    assert (part.bought, part.sold, part.pred_profit) == (25, 10, 4_907)  # 4,906.8
    trades.append(tr("sell", 15, 700, sku=1, hours=6))
    [whole] = core.score_advice([advised], trades, core.replay(trades).realized)
    assert (whole.sold, whole.pred_profit, whole.done) == (25, 12_267, True)


def test_pnl_groups_reconcile_on_500_generated_trades() -> None:
    rnd = random.Random(10)
    held: dict[tuple[int, int], int] = {}
    trades: list[Trade] = []
    for i in range(500):
        h, sku = rnd.choice([H, BW]), rnd.randint(1, 12)
        q = held.get((h, sku), 0)
        hours = i * 3.3
        strat = rnd.choice(["dip", "route", "vendor", None])
        roll = rnd.random()
        if q == 0 or roll < 0.45:
            n = rnd.randint(1, 40)
            trades.append(
                tr("buy", n, rnd.randint(50, 5000), hours=hours, sku=sku, house=h, strategy=strat)
            )
            held[(h, sku)] = q + n
        elif roll < 0.85:
            n = rnd.randint(1, q)
            side = "sell" if roll < 0.75 else "vendor_sell"
            trades.append(tr(side, n, rnd.randint(50, 6000), hours=hours, sku=sku, house=h))
            held[(h, sku)] = q - n
        else:
            trades.append(
                tr(
                    "deposit_lost",
                    1,
                    0,
                    total=rnd.randint(1, 900),
                    hours=hours,
                    sku=sku,
                    house=h,
                    strategy=strat,
                )
            )
    led = core.validate(trades)
    days = sorted({r.day for r in led.realized})
    first, last = days[3], days[-4]
    total = core.pnl_total(led.realized, first, last)
    lost = [t for t in trades if t.side == "deposit_lost"]
    lost_in_range = sum(t.total for t in lost if first <= core.realm_day(t.ts) <= last)
    assert 0 < lost_in_range < sum(t.total for t in lost)
    for g in core.GROUPS:
        rows = core.pnl(led.realized, g, first, last)
        assert sum(r.profit for r in rows) == total
        assert sum(r.deposits_lost for r in rows) == lost_in_range
        assert all(r.profit == r.proceeds - r.cost for r in rows)
    assert sum(r.profit for r in core.pnl(led.realized, "item")) == core.pnl_total(led.realized)
    # cash and positions reconcile with profit: flows + cost left = realized profit
    flows = sum(c for _, c in led.cash)
    left = sum(p.cost_basis for p in led.open_positions())
    assert flows + left == core.pnl_total(led.realized)
