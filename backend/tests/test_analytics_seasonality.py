"""Spec 06 section 4: synthetic cycle, flat series, kinds, windows and leak test."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fah.analytics import seasonality as seas
from fah.analytics import stats
from fah.analytics.series import build_grid, day_start, realm_bins, slot_of, slot_time
from tests.analytics_util import Row, hours_frame, rollup, series_hours

CUT = 0.05
CUR = date(2026, 12, 20)
AS_OF = day_start(CUR + timedelta(days=1)) - timedelta(minutes=50)  # 23:10 realm time
GRID_SLOTS = (30 + 8) * 24


def _profile(rows: list[Row], as_of: datetime = AS_OF) -> seas.Seasonality:
    hours = hours_frame(rows)
    daily = stats.daily_medians(hours, rollup(hours), as_of)
    skus = np.array(sorted({r[0] for r in rows}))
    grid = build_grid(hours, skus, as_of, GRID_SLOTS)
    covered, n_days = seas.covered_mask(grid, daily)
    return seas.seasonality(grid, covered, n_days, CUT)


def _synthetic(days: int, amp: float, seed: int, sku: int = 1) -> list[Row]:
    rng = np.random.default_rng(seed)
    last = slot_of(AS_OF)
    slots = np.arange(last - days * 24 + 1, last + 1)
    _, hod, _ = realm_bins(slots)
    y = math.log(1000) + amp * np.sin(2 * np.pi * hod / 24) + rng.normal(0, 0.01, len(slots))
    # prices large enough that rounding to copper does not blur 0.01 noise
    y = y + math.log(1000)
    return series_hours(sku, slot_time(int(slots[0])), y)


def _hod_dist(a: int, b: int) -> int:
    d = abs(a - b) % 24
    return min(d, 24 - d)


def test_synthetic_daily_cycle_28_days() -> None:
    p = _profile(_synthetic(28, 0.10, seed=7))
    assert p.kind == ["weekly"]
    assert 0.17 <= p.amp[0] <= 0.21
    assert _hod_dist(int(p.buy[0]) % 24, 17) <= 2
    assert _hod_dist(int(p.sell[0]) % 24, 5) <= 2
    assert p.consistency[0] > 0.9
    assert seas.tradable(p.amp[0], p.consistency[0], CUT)
    assert abs(p.effect[0].sum()) < 1e-9
    assert p.profile().height == 168


def test_flat_noisy_series() -> None:
    p = _profile(_synthetic(28, 0.0, seed=11))
    assert p.amp[0] < 0.03
    assert not seas.tradable(p.amp[0], p.consistency[0], CUT)


@pytest.mark.parametrize(
    ("days", "kind"), [(9, None), (10, "daily"), (20, "daily"), (21, "weekly")]
)
def test_kind_by_covered_days(days: int, kind: str | None) -> None:
    p = _profile(_synthetic(days, 0.10, seed=3))
    assert p.kind == [kind]
    if kind is None:
        assert p.profile().height == 0
        assert p.summary()["seas_amp"][0] is None
    if kind == "daily":
        assert 0 <= p.buy[0] < 24 and 0 <= p.sell[0] < 24
        assert _hod_dist(int(p.buy[0]), 17) <= 2
        # daily effects repeat every 24 hours
        assert np.allclose(p.effect[0][:24], p.effect[0][24:48])


def test_windows_rules() -> None:
    # effect with a single trough at 10 and a peak at 11: the sell window must start
    # at least 3 hours after the buy window, so the peak right after does not count
    eff = np.zeros((1, 24))
    eff[0, 10:13] = -1.0
    eff[0, 13] = 5.0
    eff[0, 20] = 0.5
    buy, sell, amp = seas._windows(eff, 24)
    assert buy[0] == 10
    assert sell[0] == 13  # buy + 3 is allowed
    # ties in w go to the earliest start after the buy window
    flat = np.zeros((1, 24))
    flat[0, 0:3] = -1
    b3, s3, _ = seas._windows(flat, 24)
    assert (b3[0], s3[0]) == (0, 3)
    # the sell window must end before the next buy window: start buy + L - 3 at most
    late = np.zeros((1, 24))
    late[0, 0:3] = -1
    late[0, 22] = 9.0  # window 22 would overlap the next buy window
    _, s4, _ = seas._windows(late, 24)
    assert s4[0] == 20  # w[20] = 3, the best start in 3..21
    assert amp[0] == pytest.approx((5.0 + 0 + 0) / 3 - (-1.0))


def test_threshold() -> None:
    assert seas.cut_threshold(0.05) == pytest.approx(0.0513, abs=1e-4)


def test_leak_seasonality() -> None:
    rows = _synthetic(25, 0.08, seed=5) + _synthetic(12, 0.05, seed=6, sku=2)
    later = series_hours(1, AS_OF + timedelta(hours=1), np.full(48, math.log(5e6))) + series_hours(
        2, AS_OF + timedelta(hours=1), np.full(48, math.log(10.0))
    )
    a = _profile(rows)
    hours = hours_frame(rows + later)
    daily = stats.daily_medians(hours, rollup(hours), AS_OF)
    grid = build_grid(hours, np.array([1, 2]), AS_OF, GRID_SLOTS)
    covered, n_days = seas.covered_mask(grid, daily)
    b = seas.seasonality(grid, covered, n_days, CUT)
    assert a.kind == b.kind
    np.testing.assert_array_equal(a.effect, b.effect)
    np.testing.assert_array_equal(a.consistency, b.consistency)
    assert pl.DataFrame(a.summary()).equals(b.summary())


# --- P15 area K: rules whose constants no test pinned ------------------------------------

YFn = Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]


def _series(days_back: int, y_fn: YFn, sku: int = 1) -> list[Row]:
    """Hourly rows from 00:00 of the day `days_back` days before CUR up to AS_OF.
    `y_fn(how, hod, back)` gives the log price of each slot (`back`: days before CUR);
    NaN leaves the hour unpriced."""
    last = slot_of(AS_OF)
    slots = np.arange(last - days_back * 24 - 23, last + 1)
    how, hod, day = realm_bins(slots)
    return series_hours(sku, slot_time(int(slots[0])), y_fn(how, hod, day[-1] - day))


def _wave(hod: np.ndarray) -> np.ndarray:
    return math.log(1e6) + 0.10 * np.sin(2 * np.pi * hod / 24)


def test_weekly_effect_shrinks_a_bin_towards_its_hour_of_day_with_k_2() -> None:
    """Section 4 step 5: `effect[k] = (n_k * e_how[k] + K * e_hod[hod(k)]) / (n_k + K)`
    with `K = 2`, an empty bin takes `e_hod`, then the mean of the 168 values comes off.
    (P15: the suite passed with K = 50.) Four weeks at one price, 0.2 higher on the four
    Saturdays at 20:00: `e_how` = 0.2 with `n` = 4, `e_hod[20]` = 0 (4 of 28 values), so
    the bin gets 4 x 0.2 / 6 = 0.1333 before centring."""
    sat_20, wed_03 = 5 * 24 + 20, 2 * 24 + 3

    def y(how: np.ndarray, hod: np.ndarray, back: np.ndarray) -> np.ndarray:
        out = np.full(len(how), math.log(1e6))
        out[how == sat_20] += 0.2
        out[how == wed_03] = np.nan  # never priced: an empty bin
        return out

    p = _profile(_series(27, y))
    assert p.kind == ["weekly"]
    assert (p.n[0][sat_20], p.n[0][wed_03], p.n[0][0]) == (4, 0, 4)
    raw = 4 * 0.2 / (4 + 2)
    mean = raw / 168  # every other bin is 0 before centring
    assert p.effect[0][sat_20] == pytest.approx(raw - mean, abs=1e-6)
    assert p.effect[0][wed_03] == pytest.approx(-mean, abs=1e-6)  # e_hod[3] = 0
    assert p.effect[0][sat_20 - 24] == pytest.approx(-mean, abs=1e-6)  # Friday 20:00


@pytest.mark.parametrize(("old_day", "n_days", "kind"), [(29, 10, "daily"), (30, 9, None)])
def test_covered_days_are_counted_over_the_last_30_days(
    old_day: int, n_days: int, kind: str | None
) -> None:
    """Section 4 step 4: "count the covered days in the last 30 days", the 30 calendar
    days ending with the current day. (P15: the suite passed with 37.) Nine covered days
    and a tenth one 29 days back give a daily profile; 30 days back it does not count,
    even when the caller has loaded more than 30 days."""

    def y(how: np.ndarray, hod: np.ndarray, back: np.ndarray) -> np.ndarray:
        out = _wave(hod)
        out[(back > 8) & (back != old_day)] = np.nan
        return out

    hours = hours_frame(_series(36, y))
    daily = stats.daily_medians(hours, rollup(hours), AS_OF, window_days=38)
    assert daily.filter(pl.col("covered")).height == 10
    grid = build_grid(hours, np.array([1]), AS_OF, GRID_SLOTS)
    covered, counts = seas.covered_mask(grid, daily)
    assert counts.tolist() == [n_days]
    assert seas.seasonality(grid, covered, counts, CUT).kind == [kind]


def test_consistency_reads_the_cycles_of_the_last_30_days_only() -> None:
    """Section 4 step 7: "for each complete past cycle in the last 30 days". (P15: the
    suite passed with 37.) Twelve recent days with a clean daily cycle; the days 31 to 36
    back carry the cycle upside down and must not be read: 11 of 11 cycles pass. Read
    too, they would add 5 failing cycles."""

    def y(how: np.ndarray, hod: np.ndarray, back: np.ndarray) -> np.ndarray:
        out = _wave(hod)
        out[back >= 31] = 2 * math.log(1e6) - out[back >= 31]
        out[(back >= 12) & (back <= 30)] = np.nan
        return out

    p = _profile(_series(36, y))
    assert p.kind == ["daily"]
    assert (int(p.buy[0]), int(p.sell[0])) == (17, 5)  # around the trough and the peak
    assert p.consistency[0] == 1.0


def test_consistency_needs_three_cycles() -> None:
    """Section 4 step 7: "A cycle with no priced snapshot in either window is skipped.
    Needs at least 3 cycles, else NULL." (P15: the suite passed with 1.) Four days, buy
    window at 02:00, sell window at 10:00 priced 10% higher (ln 1.1 = 0.0953 > 0.0513)."""
    thr = seas.cut_threshold(CUT)
    hod = np.arange(96) % 24
    lo, hi = math.log(1000), math.log(1100)
    y = np.full(96, lo)
    for d in range(4):
        y[d * 24 + 10 : d * 24 + 13] = hi

    def cons(y: np.ndarray, first_col: int = 0) -> float:
        return seas._consistency(y, hod[: len(y)], first_col, 2, 10, 24, thr)

    assert cons(y) == 1.0  # 4 cycles
    assert cons(y[:72]) == 1.0  # 3 cycles
    assert math.isnan(cons(y[:48]))  # 2 cycles
    assert math.isnan(cons(y, first_col=48))  # 2 cycles begin in the window
    gap = y.copy()
    gap[2:5] = np.nan  # the first buy window
    gap[34:37] = np.nan  # the second sell window
    assert math.isnan(cons(gap))  # two cycles skipped, two left
    weak = y.copy()
    weak[82:85] = math.log(1050)  # the fourth sell window: +0.0488, under the cut
    assert cons(weak) == 0.75


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        ([0, 1, 2, 4, 6, 8, 10, 12, 14, 16], None),  # 2 cycles: day 2 -> 1 and 1 -> 0
        ([0, 1, 2, 3, 5, 7, 9, 11, 13, 15], 1.0),  # 3 cycles
    ],
)
def test_two_cycles_give_no_consistency(days: list[int], expected: float | None) -> None:
    """The same rule through the profile: ten covered days (a daily profile, buy in the
    evening, sell the next morning). Only a day followed by a covered day makes a cycle."""

    def y(how: np.ndarray, hod: np.ndarray, back: np.ndarray) -> np.ndarray:
        out = _wave(hod)
        out[~np.isin(back, days)] = np.nan
        return out

    p = _profile(_series(16, y))
    assert p.kind == ["daily"]
    assert p.summary()["seas_consistency"][0] == expected
    assert seas.tradable(p.amp[0], p.summary()["seas_consistency"][0], CUT) is (expected == 1.0)


@pytest.mark.parametrize(
    ("over", "consistency", "expected"),
    [
        (0.051, 0.7, True),
        (0.051, 0.69, False),
        (0.051, 1.0, True),
        (0.049, 1.0, False),
        (0.0, 1.0, False),
    ],
)
def test_tradable_limits(over: float, consistency: float, expected: bool) -> None:
    """Spec 06 section 4: "A cycle is tradable when `seas_amp > -ln(1 - cut) + 0.05`
    and `seas_consistency >= 0.7`." (P15: the suite passed with 0.5 for the
    consistency.) `over` is the amplitude above `-ln(1 - cut)`, on a faction house (5%)
    and on Blackwater (15%)."""
    for cut in (0.05, 0.15):
        assert seas.tradable(-math.log(1 - cut) + over, consistency, cut) is expected
    assert not seas.tradable(None, consistency, 0.05)
    assert not seas.tradable(0.5, None, 0.05)


def test_detrend_level_is_centred_and_trailing_for_the_latest_84_hours() -> None:
    """Spec 06 section 4, step 1: "`M_t` = median of `y` over the 168 hours centred on
    `t` (trailing 168 hours where the future half is missing, that is for the latest 84
    hours)". (P15: the suite passed with a window of 144 hours, with a half of 72 and
    with 85 trailing hours.) On the ramp `y_t = t` the centred median (t-84 to t+83) is
    `t - 0.5` and the trailing one (t-167 to t) is `t - 83.5`."""
    y = np.arange(400, dtype=float)[None, :]
    last = 399
    cols = np.array([200, last - 84, last - 83, last])
    got = seas.detrend_level(y, cols)[0]
    assert got.tolist() == [199.5, last - 84 - 0.5, last - 83 - 83.5, last - 83.5]
    # a missed hour is left out of the median, it does not move the window
    y[0, 190:200] = np.nan
    assert seas.detrend_level(y, np.array([200]))[0, 0] == pytest.approx(
        float(np.median([*range(116, 190), *range(200, 284)]))
    )
