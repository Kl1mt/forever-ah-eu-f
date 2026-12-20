"""Spec 06 sections 1 to 3: worked examples, sufficiency rules and leak tests."""

from __future__ import annotations

import math
from datetime import date, timedelta

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from fah.analytics import stats
from fah.analytics.series import day_start
from tests.analytics_util import Row, day_hours, days_frame, hours_frame, rollup

CUR = date(2026, 12, 20)
AS_OF = day_start(CUR) + timedelta(hours=11, minutes=10)  # 12 hourly rows of CUR exist


def _example() -> tuple[pl.DataFrame, pl.DataFrame]:
    """Spec 06 section 1: D over seven covered days = 100, 104, 98, 102, 110, 101, 99.
    The first six are stored days, the seventh is the current day from 12 hourly rows."""
    ds = [100, 104, 98, 102, 110, 101]
    days = days_frame((1, CUR - timedelta(days=6 - i), d, 24) for i, d in enumerate(ds))
    hrs: list[Row] = []
    for i, d in enumerate(ds):
        day = CUR - timedelta(days=6 - i)
        hrs += day_hours(1, day, [d - 2, d + 2] * 12)
    hrs += day_hours(1, CUR, [99] * 11 + [85])  # median 99; mkt_now 85
    return hours_frame(hrs), days


def test_fair_value_example() -> None:
    hours, days = _example()
    daily = stats.daily_medians(hours, days, AS_OF)
    cur = daily.filter(pl.col("day") == CUR).row(0, named=True)
    assert (cur["D"], cur["n"], cur["covered"]) == (99, 12, True)
    fv = stats.fair_value(hours, daily, AS_OF).row(0, named=True)
    assert fv["fv"] == 101
    assert fv["mkt_now"] == 85
    assert fv["days_seen"] == 7
    # the formula on the example's numbers
    assert stats.fv_cons_value(101, 0.08) == 97
    assert stats.z_value(85, 101, 0.08) == pytest.approx(-2.156, abs=5e-4)
    # the frame applies the same formulas to its own vol
    assert fv["fv_cons"] == stats.fv_cons_value(101, fv["vol"])
    assert fv["z"] == pytest.approx(stats.z_value(85, 101, fv["vol"]))


def test_vol_is_robust_sd_of_log_deviation() -> None:
    # 4 covered past days of 24 rows at D * exp(+-a) (median 0, all |dev| = a)
    a = 0.05
    dm = 1_000_000
    hi, lo = round(dm * math.exp(a)), round(dm * math.exp(-a))
    hrs, dd = [], []
    for k in range(1, 5):
        day = CUR - timedelta(days=k)
        hrs += day_hours(1, day, [hi, lo] * 12)
        dd.append((1, day, dm, 24))
    out = stats.fair_value(
        hours_frame(hrs), stats.daily_medians(hours_frame(hrs), days_frame(dd), AS_OF), AS_OF
    ).row(0, named=True)
    assert out["vol"] == pytest.approx(1.4826 * a, rel=1e-4)
    assert out["fv"] == dm
    assert out["z"] is None  # no price in the last 2 hours


def test_vol_floor_and_minimum_points() -> None:
    flat = [(1, CUR - timedelta(days=k), 500, 24) for k in range(1, 4)]
    hrs = [r for k in range(1, 4) for r in day_hours(1, CUR - timedelta(days=k), [500] * 24)]
    h = hours_frame(hrs)
    out = stats.fair_value(h, stats.daily_medians(h, days_frame(flat), AS_OF), AS_OF)
    assert out["vol"][0] == 0.02
    # 47 points: no vol, so no fv_cons and no z, but fv stands
    h47 = h.head(47)
    out = stats.fair_value(h47, stats.daily_medians(h47, days_frame(flat), AS_OF), AS_OF)
    r = out.row(0, named=True)
    assert (r["fv"], r["vol"], r["fv_cons"], r["z"]) == (500, None, None, None)


def test_fv_needs_three_covered_days() -> None:
    # two covered days and one day with 11 snapshots (not covered)
    dd = [
        (1, CUR - timedelta(days=1), 100, 24),
        (1, CUR - timedelta(days=2), 100, 12),
        (1, CUR - timedelta(days=3), 100, 11),
    ]
    h = hours_frame([])
    out = stats.fair_value(h, stats.daily_medians(h, days_frame(dd), AS_OF), AS_OF)
    assert out.row(0, named=True)["fv"] is None
    assert out.row(0, named=True)["days_seen"] == 2


def test_current_day_median_rounds_half_up() -> None:
    h = hours_frame(day_hours(1, CUR, [100, 104, 98, 103]))
    d = stats.daily_medians(h, days_frame([]), AS_OF).row(0, named=True)
    assert (d["D"], d["n"], d["covered"]) == (102, 4, False)


def test_window_drops_days_older_than_seven() -> None:
    dd = [(1, CUR - timedelta(days=k), 100 + k, 24) for k in range(1, 10)]
    h = hours_frame([])
    out = stats.fair_value(h, stats.daily_medians(h, days_frame(dd), AS_OF), AS_OF)
    # covered days in the last 7: CUR-1 .. CUR-6 -> 101..106, median 103.5 -> 104
    assert out["fv"][0] == 104
    assert out["days_seen"][0] == 9


def test_days_seen_counts_the_last_30_days() -> None:
    """Section 1: `days_seen` = covered days in the last 30 days, the 30 calendar days
    ending with the current day. (P15: the suite passed with 60.)"""
    dd = [(1, CUR - timedelta(days=k), 100, 24) for k in (1, 29, 30, 45)]
    h = hours_frame([])
    daily = stats.daily_medians(h, days_frame(dd), AS_OF)
    assert daily["day"].to_list() == [CUR - timedelta(days=29), CUR - timedelta(days=1)]
    assert stats.fair_value(h, daily, AS_OF)["days_seen"][0] == 2
    # a caller that has loaded more days still counts 30
    wide = stats.daily_medians(h, days_frame(dd), AS_OF, window_days=60)
    assert wide.height == 4
    assert stats.fair_value(h, wide, AS_OF)["days_seen"][0] == 2


def test_mkt_now_is_no_older_than_two_hours() -> None:
    """Section 7: `mkt_now` (for `z`) is the newest priced row no older than 2 hours;
    else `z` is NULL. (P15: the suite passed with 9 hours.) The example's newest row is
    from 11:03, price 85."""
    hours, days = _example()
    for minutes, now in ((12 * 60 + 59, 85), (13 * 60 + 10, None)):
        as_of = day_start(CUR) + timedelta(minutes=minutes)
        fv = stats.fair_value(hours, stats.daily_medians(hours, days, as_of), as_of)
        r = fv.row(0, named=True)
        assert (r["fv"], r["mkt_now"]) == (101, now)
        assert (r["z"] is None) == (now is None)


def _trend_days(ds: list[int], sku: int = 1) -> pl.DataFrame:
    n = len(ds)
    return days_frame((sku, CUR - timedelta(days=n - i), d, 24) for i, d in enumerate(ds))


def test_trend_example() -> None:
    ds = [100, 98, 99, 95, 94, 92, 90]
    # the 7-day window ends with today: six stored days and today from hourly rows
    days = days_frame((1, CUR - timedelta(days=6 - i), d, 24) for i, d in enumerate(ds[:6]))
    h = hours_frame(day_hours(1, CUR, [90] * 12))
    out = stats.trend(stats.daily_medians(h, days, AS_OF), AS_OF).row(0, named=True)
    assert out["slope_7d"] == pytest.approx(-0.0171, abs=5e-5)
    assert out["slope_7d"] == pytest.approx(stats.theil_sen(list(enumerate(ds))))
    assert out["slope_14d"] is None  # 7 covered days, 10 needed
    assert stats.regime(out["slope_7d"]) == "flat"


def test_trend_sufficiency_and_gaps() -> None:
    # 4 covered days: no slope_7d; gaps count as elapsed days
    days = days_frame([(1, CUR - timedelta(days=k), 100 * (k + 1), 24) for k in (1, 2, 4, 6)])
    h = hours_frame([])
    out = stats.trend(stats.daily_medians(h, days, AS_OF), AS_OF).row(0, named=True)
    assert out["slope_7d"] is None
    days5 = days_frame([(1, CUR - timedelta(days=k), 100 * (k + 1), 24) for k in (1, 2, 4, 6, 13)])
    out = stats.trend(stats.daily_medians(h, days5, AS_OF), AS_OF).row(0, named=True)
    assert out["slope_7d"] is None  # day 13 is outside the 7-day window
    pts = [(-k, 100.0 * (k + 1)) for k in (6, 4, 2, 1)]
    ten = days_frame([(1, CUR - timedelta(days=k), 1000 - 7 * k, 24) for k in range(1, 11)])
    out = stats.trend(stats.daily_medians(h, ten, AS_OF), AS_OF).row(0, named=True)
    assert out["slope_14d"] == pytest.approx(
        stats.theil_sen([(-k, 1000.0 - 7 * k) for k in range(10, 0, -1)])
    )
    assert out["slope_7d"] == pytest.approx(
        stats.theil_sen([(-k, 1000.0 - 7 * k) for k in range(6, 0, -1)])
    )
    assert stats.theil_sen(pts) < 0


@pytest.mark.parametrize(
    ("s", "label"),
    [(-0.03, "falling"), (-0.02, "flat"), (0.0, "flat"), (0.021, "rising"), (None, None)],
)
def test_regime(s: float | None, label: str | None) -> None:
    assert stats.regime(s) == label


def test_liquidity_tiers() -> None:
    rates = pl.DataFrame(
        {
            "sku_id": [1, 2, 3, 4, 5, 6, 7, 8],
            "covered_hours": [160.0, 160, 160, 160, 160, 47, 160, 160],
            "sold_per_day": [20.0, 19.9, 5, 1, 0.9, 100, 0, 5],
            "gold_per_day": [1_000_000.0, 5e7, 100_000, 1e9, 1e9, 1e9, 0, 99_999],
            "avg_sale_price": [50_000, 1, 1, 1, 1, 1, None, 1],
            "sell_through": [0.5] * 8,
        }
    )
    qty = pl.DataFrame({"sku_id": [1, 2, 3, 4, 5, 6, 7, 8, 9], "qty": [40] * 9})
    out = stats.liquidity(rates, qty)
    assert out["tier"].to_list() == ["A", "B", "B", "C", "D", "D", "D", "C", "D"]
    assert out["days_of_supply"][0] == 2.0
    assert out["days_of_supply"][5] is None  # under 48 covered hours: all rates NULL
    assert out["sold_per_day"][5] is None
    assert out["days_of_supply"][6] is None  # nothing sold


def _leak_inputs() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    hrs = []
    for k in range(0, 16):
        day = CUR - timedelta(days=k)
        hrs += day_hours(1, day, [1000 + 3 * k + (i % 5) for i in range(24)])
        hrs += day_hours(2, day, [50 - (k % 3) + (i % 2) for i in range(20)])
    full = hours_frame(hrs)
    later = hours_frame(
        day_hours(1, CUR + timedelta(days=1), [9999] * 24)
        + day_hours(2, CUR + timedelta(days=1), [1] * 24)
    )
    h_cut = full.filter(pl.col("ts") <= AS_OF)
    days_known = rollup(h_cut).filter(pl.col("day") < CUR)
    # what the database would hold later: today's full row and tomorrow's
    days_later = rollup(pl.concat([full, later]))
    return h_cut, days_known, pl.concat([full, later]), days_later


def test_leak_fair_value_and_trend() -> None:
    h, d, h_more, d_more = _leak_inputs()
    a = stats.daily_medians(h, d, AS_OF)
    b = stats.daily_medians(h_more, d_more, AS_OF)
    assert_frame_equal(a, b)
    assert_frame_equal(stats.fair_value(h, a, AS_OF), stats.fair_value(h_more, b, AS_OF))
    assert_frame_equal(stats.trend(a, AS_OF), stats.trend(b, AS_OF))
    assert stats.fair_value(h, a, AS_OF)["fv"].null_count() == 0


@pytest.mark.parametrize(
    ("back", "has_slope"),
    [((1, 2, 3, 4, 5, 6, 7, 8, 13), False), ((1, 2, 3, 4, 5, 6, 7, 8, 9, 13), True)],
)
def test_slope_14d_needs_ten_covered_days(back: tuple[int, ...], has_slope: bool) -> None:
    """Spec 06 section 2: "Needs at least 5 covered days for `slope_7d`, 10 for
    `slope_14d`." (P15: the tests had 7 and 10 days; the suite passed with 9.) Nine
    covered days of the last 14, then ten; the oldest is 13 days back, the first day of
    the window."""
    days = days_frame([(1, CUR - timedelta(days=k), 1000 - 7 * k, 24) for k in back])
    out = stats.trend(stats.daily_medians(hours_frame([]), days, AS_OF), AS_OF).row(0, named=True)
    if has_slope:
        assert out["slope_14d"] == pytest.approx(
            stats.theil_sen([(-k, 1000.0 - 7 * k) for k in sorted(back, reverse=True)])
        )
    else:
        assert out["slope_14d"] is None
    assert out["slope_7d"] is not None  # six covered days in the last 7


@pytest.mark.parametrize(
    ("sold", "gold", "tier"),
    [
        (20.0, 1_000_000, "A"),
        (20.0, 999_999, "B"),
        (19.99, 1_000_000, "B"),
        (5.0, 100_000, "B"),
        (5.0, 99_999, "C"),
        (4.99, 100_000, "C"),
        (4.99, 5_000_000, "C"),
        (1.0, 1, "C"),
        (0.99, 5_000_000, "D"),
    ],
)
def test_tier_limits(sold: float, gold: int, tier: str) -> None:
    """Spec 06 section 3, each limit of the table from both sides: A from 1,000,000
    copper a day and 20 sold a day, B from 100,000 and 5, C from 1 sold a day. (P15:
    the suite passed with 900,000 for A and with 4 sold for B.)"""
    rates = pl.DataFrame(
        {
            "sku_id": [1],
            "covered_hours": [48.0],
            "sold_per_day": [sold],
            "gold_per_day": [float(gold)],
            "avg_sale_price": [1],
            "sell_through": [0.5],
        }
    )
    out = stats.liquidity(rates, pl.DataFrame({"sku_id": [1], "qty": [40]}))
    assert out["tier"].to_list() == [tier]


@pytest.mark.parametrize(
    ("s", "label"),
    [(-0.0201, "falling"), (-0.02, "flat"), (0.02, "flat"), (0.0201, "rising")],
)
def test_regime_band_is_strict_on_both_sides(s: float, label: str) -> None:
    """Spec 06 section 2: "`falling` if `slope_7d < -0.02`, `rising` if `> 0.02`, else
    `flat`". (P15: the rising side was tested at 0.021 only; the suite passed with
    `>=` and with 0.0205.)"""
    assert stats.regime(s) == label
