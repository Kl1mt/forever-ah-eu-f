"""Spec 11 sections 3 to 5: the report's numbers, by hand."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from fah.backtest import metrics
from fah.backtest.sim import OrderStat, Prediction, SimState, Trade

T0 = datetime(2026, 12, 20, tzinfo=UTC)


def trade(
    day: float,
    qty: int,
    cost: int,
    gross: int,
    days: float | None,
    *,
    left: int = 0,
    q: float = 0.75,
    first: int | None = None,
    pause: bool = False,
    tier: str = "A",
    duration: int = 1440,
) -> Trade:
    """Decided on day `day`, sold for `gross` less 5%, closed `days` later (None: open)."""
    opened = T0 + timedelta(days=day)
    return Trade(
        strategy="dip",
        tier=tier,
        buy_house=111,
        sell_house=111,
        sku=1,
        decided=opened,
        opened=opened,
        planned_qty=2 * qty,
        qty=qty,
        cost=cost,
        predicted=Prediction(2 * cost, 2_000, 1_000, 0.75, q, duration),
        price=1,
        duration=1440,
        left=left,
        gross=gross,
        cut=gross // 20,
        n_postings=1,
        first_qty=qty,
        first_sold=first,
        copper_days=float(cost) * (days or 1),
        after_pause=pause,
        closed=None if days is None else opened + timedelta(days=days),
    )


def test_track_factor() -> None:
    """clip(hit / 0.6, 0.5, 1.2) with at least 30 trades, else 1."""
    assert metrics.track_factor(29, 29) == 1.0
    assert metrics.track_factor(18, 30) == pytest.approx(1.0)
    assert metrics.track_factor(27, 60) == pytest.approx(0.75)
    assert metrics.track_factor(3, 30) == 0.5
    assert metrics.track_factor(30, 30) == 1.2


def test_a_plan_unsold_long_after_its_date_made_no_money() -> None:
    """The examples of spec 11 section 3: predicted 0.75 days, so judged after two days;
    predicted 1.5 days: after three. 2,000 less 5% came in for half of a purchase."""
    end = T0 + timedelta(days=10)

    def late(day: float, cost: int = 5_000, **kw: Any) -> bool:
        t = trade(day, 10, cost, 2_000, None, left=5)
        for k, v in kw.items():
            setattr(t, k, v)
        return metrics.overdue(t, end)

    assert not late(8) and late(7.9)
    slow = replace(trade(0, 1, 1, 1, 1).predicted, days_to_sell=1.5)
    assert not late(7, predicted=slow) and late(6.9, predicted=slow)
    assert not late(5, post_at=T0 + timedelta(days=9))  # waited for its hour to sell
    assert not late(5, cost=1_900)  # what sold has paid for all of it
    assert not late(5, unmade=True) and not late(5, closed=end)

    trades = [trade(0, 10, 1_000, 2_000, 1), trade(9, 10, 5_000, 0, None, left=10)]
    trades += [trade(d, 10, 5_000, 0, None, left=10) for d in (1, 2, 3)]
    m = metrics.summary(trades, [], lambda _t: 0, end)
    assert (m["closed"], m["open"], m["overdue"], m["hits"]) == (1, 4, 3, 1)
    assert m["hit_rate"] == pytest.approx(0.25)


def _state() -> SimState:
    # +900 on day 1, -550 on day 3, -335 on day 3.5, +1,850 on day 9, and one half sold
    closed = [
        trade(0, 10, 1_000, 2_000, 1, first=10),
        trade(1, 10, 1_500, 1_000, 2, first=5, pause=True),
        trade(2, 10, 1_000, 700, 1.5, first=0, q=0.15),
        trade(8, 10, 1_000, 3_000, 1, first=10, tier="B"),
    ]
    half = [trade(9, 10, 2_000, 2_000, None, left=5)]
    s = SimState(cash=100_000, closed=closed, open=half)
    s.orders[("dip", "A", "", T0)] = OrderStat(4, 3, 100, 30, 1.5)
    s.orders[("dip", "A", "pause", T0 + timedelta(days=1))] = OrderStat(1, 1, 20, 10, 0.5)
    s.orders[("dip", "B", "", T0 + timedelta(days=8))] = OrderStat(1, 1, 20, 10, 0.5)
    return s


def test_the_report_by_hand() -> None:
    m = metrics.report(
        _state(), start=T0, end=T0 + timedelta(days=10), budget=100_000, value=lambda _t: 700
    )
    assert m["preliminary"] is True and m["days"] == 10
    assert m["split"] == (T0 + timedelta(days=6)).isoformat()
    a = m["parts"]["all"]["total"]
    # the half: 2,000 - 100 - 1,000 = +900 realized, 1,000 of cost left worth 700
    assert a["profit"] == 900 - 550 - 335 + 1_850 + 900
    assert (a["trades"], a["closed"], a["open"], a["hits"]) == (5, 4, 1, 2)
    assert a["roi"] == pytest.approx(2_765 / 5_500)
    # 1,000 + 3,000 + 1,500 + 1,000 + 2,000 copper-days
    assert a["profit_per_1000g_day"] == round(2_765 * 10_000_000 / 8_500)
    assert a["median_days"] == pytest.approx(1.25)
    assert a["worst_loss"] == -885
    assert (a["open_cost"], a["open_value"], a["unrealized"]) == (1_000, 700, -300)
    assert a["orders_filled"] == pytest.approx(5 / 6) and a["fill_share"] == pytest.approx(2.5 / 6)
    assert a["units_filled"] == pytest.approx(50 / 140)
    parts = m["parts"]
    assert parts["tune"]["total"]["profit"] == 15 and parts["test"]["total"]["profit"] == 2_750
    assert parts["pause"]["total"]["trades"] == 1 and parts["pause"]["total"]["orders"] == 1
    assert [(g["tier"], g["trades"]) for g in parts["test"]["groups"]] == [("A", 1), ("B", 1)]


def test_calibration_by_hand() -> None:
    c = metrics.calibration(_state().closed + _state().open)
    low, high = c["q"]
    assert (low["bucket"], low["n"], low["realized"]) == (1, 1, 0.0)
    assert (high["bucket"], high["n"]) == (7, 3)  # the posting that is still up is left out
    assert high["realized"] == pytest.approx((1 + 0.5 + 1) / 3)
    [d] = c["days"]
    assert (d["from"], d["to"], d["n"], d["open"]) == (0.5, 1.0, 4, 1)
    assert d["realized"] == pytest.approx(1.25)
    [per] = c["duration"]  # the same figures for the one planned length, 24 hours
    assert (per["minutes"], per["n"], per["closed"], per["open"]) == (1440, 4, 4, 1)
    assert per["realized_q"] == pytest.approx((0.0 + 1 + 0.5 + 1) / 4)
    assert per["realized_days"] == pytest.approx(1.25)
    # half of the planned units were bought: half of each prediction
    assert c["profit"] == {"n": 4, "expected": 4_000, "conservative": 2_000, "realized": 1_865}


def test_calibration_splits_by_the_planned_length() -> None:
    short = trade(0, 10, 1_000, 2_000, 0.5, first=10, q=0.4, duration=720)
    long = trade(0, 10, 1_000, 2_000, 3.0, first=0, q=0.8, duration=2880)
    a, b = metrics.calibration([long, short])["duration"]
    assert (a["minutes"], a["predicted_q"], a["realized_q"], a["realized_days"]) == (
        720,
        0.4,
        1.0,
        0.5,
    )
    assert (b["minutes"], b["predicted_q"], b["realized_q"], b["realized_days"]) == (
        2880,
        0.8,
        0.0,
        3.0,
    )


def test_an_empty_run_has_a_report() -> None:
    m = metrics.report(
        SimState(cash=5), start=T0, end=T0 + timedelta(days=21), budget=5, value=lambda _t: 0
    )
    assert m["preliminary"] is False
    assert m["parts"]["all"]["total"]["hit_rate"] is None and m["calibration"]["q"] == []
