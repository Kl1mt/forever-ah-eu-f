"""Hour-by-weekday price cycle (spec 06 section 4), vectorized over the skus of a grid.

`seasonality(grid, covered, cut)` works on an `HourGrid` that ends with the slot of
`as_of` and starts at least 30 days + 168 hours earlier (the detrending window of the
oldest analysed hour). `covered` marks, per sku and slot, whether the slot's realm day is
a covered day. Only hours on covered days of the last 30 days enter the effects, so a sku
that stops being listed loses its profile instead of keeping a stale one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.lib.stride_tricks import sliding_window_view

from fah.analytics.series import HourGrid, nanmedian

WINDOW = 168
HALF = 84
SHRINK_K = 2.0
DAYS = 30
MIN_DAILY_DAYS = 10
MIN_WEEKLY_DAYS = 21
WIN = 3  # hours in a buy or sell window
MIN_CYCLES = 3
TRADABLE_MARGIN = 0.05
TRADABLE_CONSISTENCY = 0.7


def cut_threshold(cut: float) -> float:
    """`-ln(1 - cut)`: the log move a round trip needs to cover the house's cut."""
    return -math.log(1.0 - cut)


def tradable(amp: float | None, consistency: float | None, cut: float) -> bool:
    if amp is None or consistency is None or math.isnan(amp) or math.isnan(consistency):
        return False
    return amp > cut_threshold(cut) + TRADABLE_MARGIN and consistency >= TRADABLE_CONSISTENCY


@dataclass
class Seasonality:
    sku_ids: np.ndarray
    kind: list[str | None]
    effect: np.ndarray  # (S, 168), NaN rows where kind is None
    n: np.ndarray  # (S, 168) priced hours per hour-of-week bin
    amp: np.ndarray
    buy: np.ndarray  # int, -1 where none
    sell: np.ndarray
    consistency: np.ndarray  # NaN where fewer than 3 cycles

    def summary(self) -> pl.DataFrame:
        def opt(a: np.ndarray, i: int) -> float | None:
            return None if math.isnan(a[i]) else float(a[i])

        rows = [
            {
                "sku_id": int(s),
                "seas_kind": k,
                "seas_amp": opt(self.amp, i) if k else None,
                "seas_buy_how": int(self.buy[i]) if k else None,
                "seas_sell_how": int(self.sell[i]) if k else None,
                "seas_consistency": opt(self.consistency, i) if k else None,
            }
            for i, (s, k) in enumerate(zip(self.sku_ids, self.kind, strict=True))
        ]
        return pl.DataFrame(
            rows,
            schema={
                "sku_id": pl.Int64,
                "seas_kind": pl.Utf8,
                "seas_amp": pl.Float64,
                "seas_buy_how": pl.Int64,
                "seas_sell_how": pl.Int64,
                "seas_consistency": pl.Float64,
            },
        )

    def profile(self) -> pl.DataFrame:
        keep = np.array([k is not None for k in self.kind], dtype=bool)
        s = int(keep.sum())
        return pl.DataFrame(
            {
                "sku_id": np.repeat(self.sku_ids[keep].astype(np.int64), 168),
                "how": np.tile(np.arange(168, dtype=np.int64), s),
                "effect": self.effect[keep].reshape(-1),
                "n": self.n[keep].reshape(-1).astype(np.int64),
            }
        )


def detrend_level(y: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """`M_t` for the columns `cols` of `y` (S, T): the median over the 168 hours centred
    on t (t-84 .. t+83), trailing (t-167 .. t) for the latest 84 hours of the grid."""
    t_last = y.shape[1] - 1
    pad = np.concatenate([np.full((y.shape[0], WINDOW - 1), np.nan), y], axis=1)
    win = sliding_window_view(pad, WINDOW, axis=1)  # index i = original [i-167, i]
    start_idx = np.where(cols > t_last - HALF, cols, cols + HALF - 1)
    return nanmedian(win[:, start_idx, :])


def _windows(eff: np.ndarray, length: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Buy start, sell start and amplitude for each row of `eff` (S, length)."""
    w = (eff + np.roll(eff, -1, axis=1) + np.roll(eff, -2, axis=1)) / WIN
    buy = np.argmin(w, axis=1)
    offs = np.arange(WIN, length - WIN + 1)
    cand = (buy[:, None] + offs[None, :]) % length
    wc = np.take_along_axis(w, cand, axis=1)
    sell = cand[np.arange(len(buy)), np.argmax(wc, axis=1)]
    amp = w[np.arange(len(buy)), sell] - w[np.arange(len(buy)), buy]
    return buy, sell, amp


def _consistency(
    y: np.ndarray,
    bins: np.ndarray,
    first_col: int,
    buy: int,
    sell: int,
    length: int,
    thr: float,
) -> float:
    off = (sell - buy) % length
    t_last = y.shape[0] - 1
    starts = np.nonzero((bins == buy) & (np.arange(len(bins)) >= first_col))[0]
    starts = starts[starts + off + WIN - 1 <= t_last]
    if len(starts) == 0:
        return math.nan
    # A clock change inside a cycle (two days a year) shifts the hour of the week against
    # the elapsed hours: the slot an hour earlier or later then carries the sell hour.
    sells = starts + off
    for step in (-1, 1):
        near = np.clip(sells + step, 0, t_last - WIN + 1)
        sells = np.where((bins[sells] != sell) & (bins[near] == sell), near, sells)
    b = nanmedian(y[starts[:, None] + np.arange(WIN)[None, :]])
    s = nanmedian(y[sells[:, None] + np.arange(WIN)[None, :]])
    ok = ~np.isnan(b) & ~np.isnan(s)
    if ok.sum() < MIN_CYCLES:
        return math.nan
    return float(np.mean((s[ok] - b[ok]) > thr))


def seasonality(
    grid: HourGrid, covered: np.ndarray, covered_days: np.ndarray, cut: float
) -> Seasonality:
    """Profiles for every sku of `grid`. `covered` (S, T) is true on slots of covered
    days; `covered_days` (S,) counts the covered days in the last 30 days."""
    y = grid.y
    s_n, t_n = y.shape
    # the analysed hours: the realm days of the last 30 days, up to as_of
    last_day = grid.day[-1]
    cols = np.nonzero(grid.day > last_day - DAYS)[0]
    first_col = int(cols[0]) if len(cols) else t_n
    m = detrend_level(y, cols)
    d = y[:, cols] - m
    d[~covered[:, cols]] = np.nan
    hod, how = grid.hod[cols], grid.how[cols]
    e_hod = np.full((s_n, 24), np.nan)
    for h in range(24):
        sel = hod == h
        if sel.any():
            e_hod[:, h] = nanmedian(d[:, sel])
    e_how = np.full((s_n, 168), np.nan)
    n = np.zeros((s_n, 168), dtype=np.int64)
    for k in range(168):
        sel = how == k
        if sel.any():
            e_how[:, k] = nanmedian(d[:, sel])
            n[:, k] = np.count_nonzero(~np.isnan(d[:, sel]), axis=1)
    e_hod = np.nan_to_num(e_hod, nan=0.0)
    hod_of_how = np.arange(168) % 24
    base = e_hod[:, hod_of_how]
    weekly = (n * np.nan_to_num(e_how, nan=0.0) + SHRINK_K * base) / (n + SHRINK_K)
    is_weekly = covered_days >= MIN_WEEKLY_DAYS
    is_daily = (covered_days >= MIN_DAILY_DAYS) & ~is_weekly
    effect = np.where(is_weekly[:, None], weekly, base)
    effect = effect - effect.mean(axis=1, keepdims=True)
    kind: list[str | None] = [
        "weekly" if w else "daily" if dl else None
        for w, dl in zip(is_weekly, is_daily, strict=True)
    ]
    buy = np.full(s_n, -1, dtype=np.int64)
    sell = np.full(s_n, -1, dtype=np.int64)
    amp = np.full(s_n, np.nan)
    cons = np.full(s_n, np.nan)
    thr = cut_threshold(cut)
    for mask, length, bins in ((is_daily, 24, grid.hod), (is_weekly, 168, grid.how)):
        rows = np.nonzero(mask)[0]
        if not len(rows):
            continue
        b, s, a = _windows(effect[rows, :length], length)
        buy[rows], sell[rows], amp[rows] = b, s, a
        for r, bb, ss in zip(rows, b, s, strict=True):
            cons[r] = _consistency(y[r], bins, first_col, int(bb), int(ss), length, thr)
    none = ~(is_daily | is_weekly)
    effect[none] = np.nan
    return Seasonality(grid.sku_ids, kind, effect, n, amp, buy, sell, cons)


def covered_mask(grid: HourGrid, daily: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """`covered` (S, T) and `covered_days` (S,) from a `daily_medians` frame (30 days)."""
    pos = pl.DataFrame(
        {"sku_id": grid.sku_ids.astype(np.int64), "_row": np.arange(len(grid.sku_ids))}
    )
    cov = daily.filter(pl.col("covered")).join(pos, on="sku_id")
    s_n = len(grid.sku_ids)
    day0 = int(grid.day.min())
    n_days = int(grid.day.max()) - day0 + 1
    by_day = np.zeros((s_n, n_days), dtype=bool)
    di = cov["day_idx"].to_numpy() - day0
    ok = (di >= 0) & (di < n_days)
    by_day[cov["_row"].to_numpy()[ok], di[ok]] = True
    covered = by_day[:, grid.day - day0]
    last = int(grid.day.max())
    recent = cov.filter(pl.col("day_idx") > last - DAYS).group_by("_row").len()
    counts = np.zeros(s_n, dtype=np.int64)
    counts[recent["_row"].to_numpy()] = recent["len"].to_numpy()
    return covered, counts
