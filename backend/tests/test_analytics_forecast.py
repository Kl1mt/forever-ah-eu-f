"""Spec 06 section 5: trend example, walk-forward = live forecast, leak tests, residual
quantiles and the cache."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from fah.analytics import forecast as fc
from fah.analytics import seasonality as seas
from fah.analytics import stats
from fah.analytics.series import HourGrid, build_grid, day_start, realm_bins, slot_of, slot_time
from tests.analytics_util import Row, hours_frame, rollup, series_hours

CUR = date(2026, 12, 20)
AS_OF = day_start(CUR) + timedelta(hours=15, minutes=10)
SLOTS = 40 * 24


@pytest.mark.parametrize(
    ("h", "expected"),
    [(6, -0.0060), (24, -0.0240), (72, -0.0586), (168, -0.0948), (30, -0.0288)],
)
def test_trend_example(h: int, expected: float) -> None:
    assert -0.03 * fc.trend_factor(h) == pytest.approx(expected, abs=5e-5)


def test_damped_b() -> None:
    nan = math.nan
    b = fc.damped_b(np.array([0.01, nan, nan, -0.2]), np.array([0.5, 0.03, nan, nan]))
    np.testing.assert_allclose(b, [0.01, 0.03, 0.0, -0.05])


def _series(
    days: int, seed: int, sku: int, drift: float = -0.01, amp: float = 0.08, gaps: bool = True
) -> list[Row]:
    rng = np.random.default_rng(seed)
    last = slot_of(AS_OF)
    slots = np.arange(last - days * 24 + 1, last + 1)
    _, hod, _ = realm_bins(slots)
    t = np.arange(len(slots)) / 24
    y = (
        math.log(2e6)
        + drift * t
        + amp * np.sin(2 * np.pi * hod / 24)
        + rng.normal(0, 0.02, len(slots))
    )
    if gaps:
        y[rng.random(len(slots)) < 0.1] = np.nan  # missed or unlisted hours
    return series_hours(sku, slot_time(int(slots[0])), y)


def _setup(
    rows: list[Row], as_of: datetime = AS_OF
) -> tuple[pl.DataFrame, HourGrid, pl.DataFrame, seas.Seasonality]:
    hours = hours_frame(rows)
    skus = np.array(sorted({r[0] for r in rows}))
    grid = build_grid(hours, skus, as_of, SLOTS)
    daily = stats.daily_medians(hours, rollup(hours), as_of)
    covered, n_days = seas.covered_mask(grid, daily)
    prof = seas.seasonality(grid, covered, n_days, 0.05)
    return hours, grid, daily, prof


def test_walk_forward_matches_live_forecast() -> None:
    rows = _series(30, 1, 1) + _series(12, 2, 2, drift=0.02) + _series(4, 3, 3)
    _hours, grid, daily, prof = _setup(rows)
    tr = stats.trend(daily, AS_OF).sort("sku_id")
    # live: slopes from the daily frames
    b = fc.damped_b(
        tr["slope_14d"].fill_null(np.nan).to_numpy(), tr["slope_7d"].fill_null(np.nan).to_numpy()
    )
    live = fc.point_forecast(grid, prof.effect, b)
    # walk-forward at the last column, same profile
    last = grid.mkt.shape[1] - 1
    s7, s14 = fc.slopes_by_slot(grid, np.array([last]))
    np.testing.assert_allclose(s7[:, 0], tr["slope_7d"].fill_null(np.nan).to_numpy())
    np.testing.assert_allclose(s14[:, 0], tr["slope_14d"].fill_null(np.nan).to_numpy())
    wf = fc.walk_forward(grid, [fc.Segment(last, last + 1, prof.effect)])
    for i, sku in enumerate(grid.sku_ids):
        got = wf.filter(pl.col("sku_id") == int(sku)).sort("h")["yhat"].to_numpy()
        if np.isnan(live[i]).all():
            assert len(got) == 0
        else:
            np.testing.assert_allclose(got, live[i])
            assert wf.filter(pl.col("sku_id") == int(sku))["r"].null_count() == 4


def test_walk_forward_reads_nothing_after_issue_slot() -> None:
    rows = _series(30, 4, 1) + _series(15, 5, 2, drift=0.03)
    hours, grid, _daily, prof = _setup(rows)
    t_n = grid.mkt.shape[1]
    full = fc.walk_forward(grid, [fc.Segment(t_n - 200, t_n, prof.effect)])
    for back in (0, 37, 150):
        u_col = t_n - 1 - back
        u_slot = grid.first_slot + u_col
        cut = build_grid(
            hours, grid.sku_ids, slot_time(u_slot) + timedelta(minutes=30), SLOTS - back
        )
        assert cut.first_slot == grid.first_slot
        part = fc.walk_forward(cut, [fc.Segment(u_col, u_col + 1, prof.effect)])
        a = full.filter(pl.col("u") == u_slot).select("sku_id", "h", "yhat", "ynaive")
        b = part.select("sku_id", "h", "yhat", "ynaive")
        assert a.height > 0
        # the full run drops targets that turned out unpriced; the rest are identical
        both = a.join(b, on=["sku_id", "h"], suffix="_cut")
        assert both.height == a.height
        assert (both["yhat"] == both["yhat_cut"]).all()
        assert (both["ynaive"] == both["ynaive_cut"]).all()


def test_live_forecast_leak() -> None:
    rows = _series(20, 6, 1)
    later = series_hours(1, AS_OF + timedelta(hours=1), np.full(30, math.log(9e9)))
    _, g1, _, p1 = _setup(rows)
    _, g2, _, p2 = _setup(rows + later)
    b = np.array([0.01])
    np.testing.assert_array_equal(
        fc.point_forecast(g1, p1.effect, b), fc.point_forecast(g2, p2.effect, b)
    )


def test_level_needs_12_points() -> None:
    last = slot_of(AS_OF)
    ys = np.full(24, math.log(1000.0))
    ys[:13] = np.nan  # 11 priced slots in the last 24
    rows = series_hours(1, slot_time(last - 23), ys)
    hours = hours_frame(rows)
    grid = build_grid(hours, np.array([1]), AS_OF, 48)
    out = fc.point_forecast(grid, np.full((1, 168), np.nan), np.zeros(1))
    assert np.isnan(out).all()
    ys[12] = math.log(1000.0)
    grid = build_grid(
        hours_frame(series_hours(1, slot_time(last - 23), ys)), np.array([1]), AS_OF, 48
    )
    out = fc.point_forecast(grid, np.full((1, 168), np.nan), np.zeros(1))
    np.testing.assert_allclose(out[0], math.log(1000.0))


def test_resolve_cache() -> None:
    rows = _series(3, 7, 1, gaps=False)
    hours = hours_frame(rows)
    grid = build_grid(hours, np.array([1]), AS_OF, 72)
    last = grid.last_slot
    y = grid.y[0]
    cache = pl.DataFrame(
        {
            "sku_id": [1, 1, 1, 1],
            "h": [6, 6, 24, 6],
            "u": [last - 6, last - 2, last - 24, last - 40 * 24],
            "yhat": [1.0, 2.0, 3.0, 4.0],
            "ynaive": [0.5, 0.5, 0.5, 0.5],
            "r": [None, None, None, 0.1],
            "rn": [None, None, None, 0.1],
        },
        schema=fc.RESIDUAL_SCHEMA,
    )
    out = fc.resolve(cache, grid)
    assert out.height == 3  # the 40-day-old row is pruned
    r = out.filter((pl.col("h") == 6) & (pl.col("u") == last - 6)).row(0, named=True)
    assert r["r"] == pytest.approx(y[-1] - 1.0)
    assert r["rn"] == pytest.approx(y[-1] - 0.5)
    assert out.filter(pl.col("u") == last - 2)["r"][0] is None  # still pending
    # a target slot without a price drops the row
    grid.mkt[0, -1] = np.nan
    assert fc.resolve(cache, grid).height == 1  # both targets were the last slot


def _res(sku: int, h: int, n: int, scale: float, seed: int) -> pl.DataFrame:
    r = np.random.default_rng(seed).normal(0, scale, n)
    return pl.DataFrame(
        {"sku_id": sku, "h": h, "u": np.arange(n), "yhat": 0.0, "ynaive": 0.0, "r": r, "rn": 2 * r},
        schema=fc.RESIDUAL_SCHEMA,
    )


def test_residual_quantiles_own_pooled_none() -> None:
    cache = pl.concat(
        [
            _res(1, 6, 60, 0.1, 1),  # own
            _res(2, 6, 59, 0.1, 2),  # pooled: group 1 has 60 + 59 + 100 = 219
            _res(3, 6, 100, 0.1, 3),
            _res(4, 6, 59, 0.1, 4),  # group 2: 59 + 140 = 199 -> none
            _res(5, 6, 140, 0.0, 5).with_columns(pl.lit(None, pl.Float32).alias("r")),
        ]
    )
    groups = pl.DataFrame({"sku_id": [1, 2, 3, 4, 5], "grp": ["a", "a", "a", "b", "b"]})
    q = fc.residual_quantiles(cache, groups).filter(pl.col("h") == 6).sort("sku_id")
    assert q["source"].to_list() == ["own", "pooled", "own", None, None]
    own1 = cache.filter(pl.col("sku_id") == 1)["r"].to_numpy()
    assert q["q10"][0] == pytest.approx(np.percentile(own1, 10))
    assert q["n"][1] == 219
    assert q.filter(pl.col("sku_id") == 1)["q90"][0] > 0
    # other horizons have no residuals at all
    assert (
        fc.residual_quantiles(cache, groups).filter(pl.col("h") == 24)["source"].null_count() == 5
    )


def test_band_and_calibration_factor() -> None:
    q = {"q10": -0.2, "q25": -0.1, "q50": 0.0, "q75": 0.1, "q90": 0.2}
    b = fc.band(math.log(10_000), q)
    assert b == {
        "p10": round(10_000 * math.exp(-0.2)),
        "p25": 9048,
        "p50": 10_000,
        "p75": 11052,
        "p90": 12214,
    }
    wide = fc.band(math.log(10_000), q, factor=1.5)
    assert wide["p50"] == 10_000 and wide["p90"] == round(10_000 * math.exp(0.3))


# --- P15, area K: limits of spec 06 section 5 that no test pinned.


def _level_forecast(ys: np.ndarray) -> np.ndarray:
    """The forecast of one sku whose last `len(ys)` hourly prices are `exp(ys)`, with no
    profile and no trend: the level at every horizon, or NaN."""
    rows = series_hours(1, slot_time(slot_of(AS_OF) - len(ys) + 1), ys)
    grid = build_grid(hours_frame(rows), np.array([1]), AS_OF, 48)
    out: np.ndarray = fc.point_forecast(grid, np.full((1, 168), np.nan), np.zeros(1))[0]
    return out


def test_level_reads_the_last_24_hours() -> None:
    """Spec 06 section 5: "`l` = median over the last 24 h ... Needs at least 12 points
    in those 24 hours"; section 7: the 24 slots ending with the slot of `as_of`. (P15:
    the suite passed with 30 hours.) Six prices 24 to 29 hours back count for nothing;
    the price exactly 23 hours back is the twelfth."""
    ys = np.full(30, np.nan)
    ys[:6] = math.log(5000.0)  # 29 to 24 hours back
    ys[-11:] = math.log(1000.0)  # 11 priced slots in the last 24
    assert np.isnan(_level_forecast(ys)).all()
    ys[6] = math.log(1000.0)  # 23 hours back
    np.testing.assert_allclose(_level_forecast(ys), math.log(1000.0))


@pytest.mark.parametrize(("n4", "source"), [(22, None), (23, "pooled")])
def test_pooled_quantiles_need_200_residuals(n4: int, source: str | None) -> None:
    """Spec 06 section 5: "With fewer than 60 residuals for this sku and horizon, use
    residuals pooled over all skus of the same house, tier and item class; with fewer
    than 200 pooled, the forecast for that horizon is NULL." (P15: the older test's
    second group has 59 residuals, not the 199 its comment says; the suite passed with
    199.) Four skus of one group: 59 + 59 + 59 + 22 = 199, then 200."""
    cache = pl.concat([_res(s, 6, 59, 0.1, s) for s in (1, 2, 3)] + [_res(4, 6, n4, 0.1, 4)])
    groups = pl.DataFrame({"sku_id": [1, 2, 3, 4], "grp": ["a"] * 4})
    q = fc.residual_quantiles(cache, groups).filter(pl.col("h") == 6)
    assert q["source"].to_list() == [source] * 4
    assert q["n"].to_list() == [200 if source else None] * 4
    if source:
        pooled = cache["r"].to_numpy()
        assert q["q90"].to_list() == pytest.approx([np.percentile(pooled, 90)] * 4)


def test_resolve_keeps_the_issue_slots_of_the_last_28_days() -> None:
    """Spec 06 section 7: "issue slots of the last 28 days": the 672 hourly slots
    ending with the last one. (P15: the test pruned a 40-day-old row only; the suite
    passed with 35 days.)"""
    rows = _series(3, 7, 1, gaps=False)
    grid = build_grid(hours_frame(rows), np.array([1]), AS_OF, 72)
    last = grid.last_slot
    cache = pl.DataFrame(
        {
            "sku_id": [1, 1, 1],
            "h": [6, 6, 6],
            "u": [last - 672, last - 671, last - 7],
            "yhat": [1.0, 2.0, 3.0],
            "ynaive": [0.5, 0.5, 0.5],
            "r": [0.1, 0.2, 0.3],
            "rn": [0.1, 0.2, 0.3],
        },
        schema=fc.RESIDUAL_SCHEMA,
    )
    out = fc.resolve(cache, grid).sort("u")
    assert out["u"].to_list() == [last - 671, last - 7]
    assert out["r"].to_list() == pytest.approx([0.2, 0.3])
