"""Spec 06 section 4: synthetic cycle, flat series, kinds, windows and leak test."""

from __future__ import annotations

import math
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
