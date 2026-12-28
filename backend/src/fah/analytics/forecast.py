"""Forecast of `mkt_price` with residual quantiles (spec 06 section 5).

The live forecast and the walk-forward that produces its residuals use the same
arithmetic on an `HourGrid`:

- level `l_u` = median of `y_t - effect[how(t)]` over the 24 slots ending with `u`
  (at least 12 priced);
- `b_u` = first of `slope_14d`, `slope_7d`, 0 as of `u`, clipped to +-0.05;
- `yhat_u(h) = l_u + b_u * trend_factor(h) + effect[how(u + h)]`.

A forecast is only issued at a slot where the sku is priced (the live job runs for skus
in the latest snapshot), so the model and the naive forecast `y_u` share their slots.

Residual cache rows (`RESIDUAL_SCHEMA`): one per sku, horizon and issue slot `u`, with
the model's and the naive forecast and, once slot `u + h` has passed, the residuals `r`
and `rn` (NULL while pending). A target slot without a price gives no residual.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import polars as pl
from numpy.lib.stride_tricks import sliding_window_view

from fah.analytics.series import HourGrid, half_up, nanmedian, realm_bins

HORIZONS = (6, 24, 72, 168)
PHI = 0.8
B_CLIP = 0.05
LEVEL_HOURS = 24
LEVEL_MIN = 12
QUANTILES = (10, 25, 50, 75, 90)
OWN_MIN = 60
POOL_MIN = 200
KEEP_DAYS = 28  # residuals kept per sku: issue slots of the last 28 days
SLOPE_DAYS = 14

# Compact types: the cache holds up to 67 million rows for a large house (28 days x 24
# hours x 4 horizons x 25,000 skus with a forecast); float32 keeps log prices to about
# 1e-6. So the job never holds the whole table, only parts of it (`stats_job`).
RESIDUAL_SCHEMA = {
    "sku_id": pl.Int32,
    "h": pl.Int16,
    "u": pl.Int32,  # issue slot (hours since the epoch, UTC)
    "yhat": pl.Float32,
    "ynaive": pl.Float32,
    "r": pl.Float32,
    "rn": pl.Float32,
}
_SCHEMA = pl.Schema(RESIDUAL_SCHEMA)

# The cache rows of one horizon with the columns asked for, in one frame after the other;
# all rows of a sku are in the same frame.
Rows = Callable[[int, Sequence[str]], Iterable[pl.DataFrame]]


def frame_rows(cache: pl.DataFrame) -> Rows:
    """`Rows` of a cache held in one frame."""
    return lambda h, cols: [cache.filter(pl.col("h") == h).select(cols)]


def trend_factor(h: int) -> float:
    """`PHI^1 + ... + PHI^f + (m - f) * PHI^(f+1)` with `m = h / 24`, `f = floor(m)`."""
    m = h / 24
    f = math.floor(m)
    return sum(PHI**k for k in range(1, f + 1)) + (m - f) * PHI ** (f + 1)


def damped_b(slope_14d: np.ndarray, slope_7d: np.ndarray) -> np.ndarray:
    b = np.where(~np.isnan(slope_14d), slope_14d, np.where(~np.isnan(slope_7d), slope_7d, 0.0))
    return np.clip(b, -B_CLIP, B_CLIP)


def _effect_at(effect: np.ndarray, how: np.ndarray) -> np.ndarray:
    """`effect[:, how]` with NaN (no profile) read as 0."""
    out: np.ndarray = np.nan_to_num(effect, nan=0.0)[:, how]
    return out


def levels(y: np.ndarray, eff_t: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """`l_u` for the columns `cols`; NaN with fewer than 12 priced slots."""
    z = y - eff_t
    pad = np.concatenate([np.full((z.shape[0], LEVEL_HOURS - 1), np.nan), z], axis=1)
    win = sliding_window_view(pad, LEVEL_HOURS, axis=1)[:, cols, :]  # [u-23, u]
    med = nanmedian(win)
    cnt = np.count_nonzero(~np.isnan(win), axis=-1)
    return np.where(cnt >= LEVEL_MIN, med, np.nan)


def current_level(grid: HourGrid, effect: np.ndarray) -> np.ndarray:
    """`l` at the grid's last slot (S,); NaN where the level is insufficient or the sku is
    not priced in the last slot. Cycle trades (spec 07 section 4) price from it."""
    y = grid.y
    last = y.shape[1] - 1
    lvl: np.ndarray = levels(y, _effect_at(effect, grid.how), np.array([last]))[:, 0]
    lvl[np.isnan(y[:, last])] = np.nan
    return lvl


def point_forecast(
    grid: HourGrid, effect: np.ndarray, b: np.ndarray, horizons: Sequence[int] = HORIZONS
) -> np.ndarray:
    """`yhat` (S, len(horizons)) issued at the grid's last slot; NaN rows where the level
    is insufficient or the sku is not priced in the last slot."""
    y = grid.y
    last = y.shape[1] - 1
    lvl = levels(y, _effect_at(effect, grid.how), np.array([last]))[:, 0]
    t_how, _, _ = realm_bins(np.array([grid.last_slot + h for h in horizons]))
    tf = np.array([trend_factor(h) for h in horizons])
    out: np.ndarray = lvl[:, None] + b[:, None] * tf[None, :] + _effect_at(effect, t_how)
    out[np.isnan(y[:, last])] = np.nan
    return out


def slopes_by_slot(grid: HourGrid, cols: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`slope_7d` and `slope_14d` as of each column in `cols` (S, C): covered days of the
    7 or 14 days ending with the column's realm day; that day counts with the median of
    its priced slots up to the column once it has 12 of them."""
    mkt = grid.mkt
    day0 = int(grid.day[0])
    pos = grid.day - day0
    n_days = int(pos[-1]) + 1
    full = np.full((mkt.shape[0], n_days), np.nan)
    for p in range(n_days):
        sel = mkt[:, pos == p]
        med = nanmedian(sel)
        n = np.count_nonzero(~np.isnan(sel), axis=1)
        full[:, p] = np.where(n >= 12, np.log(np.floor(med + 0.5)), np.nan)
    part = np.full((mkt.shape[0], len(cols)), np.nan)
    first_col = np.searchsorted(pos, pos)  # first column of each column's day
    for i, c in enumerate(cols):
        sel = mkt[:, first_col[c] : c + 1]
        med = nanmedian(sel)
        n = np.count_nonzero(~np.isnan(sel), axis=1)
        part[:, i] = np.where(n >= 12, np.log(np.floor(med + 0.5)), np.nan)
    back = SLOPE_DAYS - 1
    full_pad = np.concatenate([np.full((mkt.shape[0], back), np.nan), full], axis=1)
    idx = pos[cols][:, None] + np.arange(back)[None, :]  # days p-13 .. p-1
    m = np.concatenate([full_pad[:, idx], part[:, :, None]], axis=2)  # (S, C, 14)
    out = []
    for w, need in ((7, 5), (14, 10)):
        sub = m[:, :, SLOPE_DAYS - w :]
        ii, jj = np.triu_indices(w, 1)
        slopes = (sub[:, :, jj] - sub[:, :, ii]) / (jj - ii)
        n = np.count_nonzero(~np.isnan(sub), axis=2)
        out.append(np.where(n >= need, nanmedian(slopes), np.nan))
    return out[0], out[1]


@dataclass
class Segment:
    """Issue columns `[start, stop)` forecast with `effect` (S, 168): the profile known
    at the start of the segment."""

    start: int
    stop: int
    effect: np.ndarray


def walk_forward(
    grid: HourGrid, segments: Sequence[Segment], horizons: Sequence[int] = HORIZONS
) -> pl.DataFrame:
    """Forecasts issued at every priced column of the segments, as residual cache rows.
    Targets past the grid stay pending (`r` NULL); targets without a price are dropped."""
    y = grid.y
    s_n, t_n = y.shape
    ext_how, _, _ = realm_bins(np.arange(grid.first_slot, grid.last_slot + max(horizons) + 1))
    tf = np.array([trend_factor(h) for h in horizons])
    frames = []
    for seg in segments:
        cols = np.arange(seg.start, seg.stop)
        if not len(cols):
            continue
        s7, s14 = slopes_by_slot(grid, cols)
        b = damped_b(s14, s7)
        lvl = levels(y, _effect_at(seg.effect, grid.how), cols)
        y_u = y[:, cols]
        for hi, h in enumerate(horizons):
            yhat = lvl + b * tf[hi] + _effect_at(seg.effect, ext_how[cols + h])
            tgt_col = cols + h
            inside = tgt_col < t_n
            y_t = np.full((s_n, len(cols)), np.nan)
            y_t[:, inside] = y[:, tgt_col[inside]]
            ok = ~np.isnan(yhat) & ~np.isnan(y_u) & (~inside[None, :] | ~np.isnan(y_t))
            rows, cc = np.nonzero(ok)
            frames.append(
                pl.DataFrame(
                    {
                        "sku_id": grid.sku_ids[rows].astype(np.int64),
                        "h": np.full(len(rows), h, dtype=np.int64),
                        "u": (grid.first_slot + cols[cc]).astype(np.int64),
                        "yhat": yhat[rows, cc],
                        "ynaive": y_u[rows, cc],
                        "r": y_t[rows, cc] - yhat[rows, cc],
                        "rn": y_t[rows, cc] - y_u[rows, cc],
                    }
                )
                .with_columns(pl.col("r", "rn").fill_nan(None))
                .cast(_SCHEMA)
            )
    if not frames:
        return pl.DataFrame(schema=RESIDUAL_SCHEMA)
    return pl.concat(frames)


def pending_rows(
    grid: HourGrid, yhat: np.ndarray, horizons: Sequence[int] = HORIZONS
) -> pl.DataFrame:
    """Cache rows for the forecasts issued now (the grid's last slot)."""
    y_now = grid.y[:, -1]
    frames = []
    for hi, h in enumerate(horizons):
        ok = ~np.isnan(yhat[:, hi])
        frames.append(
            pl.DataFrame(
                {
                    "sku_id": grid.sku_ids[ok].astype(np.int64),
                    "h": np.full(int(ok.sum()), h, dtype=np.int64),
                    "u": np.full(int(ok.sum()), grid.last_slot, dtype=np.int64),
                    "yhat": yhat[ok, hi],
                    "ynaive": y_now[ok],
                    "r": pl.Series([None] * int(ok.sum()), dtype=pl.Float64),
                    "rn": pl.Series([None] * int(ok.sum()), dtype=pl.Float64),
                },
            ).cast(_SCHEMA)
        )
    return pl.concat(frames)


def resolve(cache: pl.DataFrame, grid: HourGrid) -> pl.DataFrame:
    """Fill the residuals of pending rows whose target slot is in the grid; drop those
    whose target slot passed without a price, and rows issued more than 28 days ago."""
    last = grid.last_slot
    rows, cols = np.nonzero(~np.isnan(grid.mkt))
    prices = pl.DataFrame(
        {
            "sku_id": grid.sku_ids[rows].astype(np.int32),
            "t": (grid.first_slot + cols).astype(np.int64),
            "yt": grid.y[rows, cols],
        }
    )
    target = pl.col("u").cast(pl.Int64) + pl.col("h")
    due = pl.col("r").is_null() & (target <= last)
    done = (
        cache.filter(due)
        .with_columns(t=target)
        .join(prices, on=["sku_id", "t"])
        .with_columns(r=pl.col("yt") - pl.col("yhat"), rn=pl.col("yt") - pl.col("ynaive"))
        .select(list(RESIDUAL_SCHEMA))
        .cast(_SCHEMA)
    )
    kept = cache.filter(~due & (pl.col("u") > last - KEEP_DAYS * 24))
    return pl.concat([kept, done])


def _q_exprs(col: str) -> list[pl.Expr]:
    return [pl.col(col).quantile(q / 100, interpolation="linear").alias(f"q{q}") for q in QUANTILES]


def own_quantiles(cache: pl.DataFrame, col: str = "r") -> pl.DataFrame:
    """`sku_id, h, n_own, q10..q90` of the residuals `col`, per sku and horizon."""
    return (
        cache.select("sku_id", "h", col)
        .filter(pl.col(col).is_not_null())
        .group_by("sku_id", "h")
        .agg(pl.len().alias("n_own"), *_q_exprs(col))
    )


def pooled_quantiles(
    rows: Rows, groups: pl.DataFrame, col: str = "r", horizons: Sequence[int] = HORIZONS
) -> pl.DataFrame:
    """`grp, h, n_pool, q10..q90` of the residuals `col`, per group and horizon. The
    percentiles need every residual of a group at once, so this holds one horizon at a
    time, only the residuals, and works group by group (`group_by` would need three times
    the memory). Each frame of `rows` is split by group once: a filter per frame and group
    took half of a small house's hourly run."""
    groups = groups.with_columns(pl.col("sku_id").cast(pl.Int32))
    out = []
    for h in horizons:
        by_group: dict[int, list[pl.DataFrame]] = {}
        for f in rows(h, ("sku_id", col)):
            part = f.filter(pl.col(col).is_not_null()).join(groups, on="sku_id").select("grp", col)
            for (g,), r in part.partition_by("grp", as_dict=True, include_key=False).items():
                by_group.setdefault(g, []).append(r)
        for g in sorted(by_group):
            out.append(
                pl.concat(by_group.pop(g)).select(
                    pl.lit(g, groups.schema["grp"]).alias("grp"),
                    pl.lit(h, pl.Int16).alias("h"),
                    pl.len().alias("n_pool"),
                    *_q_exprs(col),
                )
            )
    if out:
        return pl.concat(out)
    qs = {f"q{q}": pl.Float32 for q in QUANTILES}
    return pl.DataFrame(
        schema={"grp": groups.schema["grp"], "h": pl.Int16, "n_pool": pl.get_index_type(), **qs}
    )


def choose_quantiles(
    own: pl.DataFrame,
    pooled: pl.DataFrame,
    groups: pl.DataFrame,
    horizons: Sequence[int] = HORIZONS,
) -> pl.DataFrame:
    """The rule of `residual_quantiles` on the frames of `own_quantiles` and
    `pooled_quantiles`."""
    groups = groups.with_columns(pl.col("sku_id").cast(pl.Int32))
    hs = pl.DataFrame({"h": list(horizons)}, schema={"h": pl.Int16})
    base = groups.join(hs, how="cross")
    qn = [f"q{q}" for q in QUANTILES]
    df = base.join(own, on=["sku_id", "h"], how="left").join(
        pooled, on=["grp", "h"], how="left", suffix="_p"
    )
    use_own = pl.col("n_own").fill_null(0) >= OWN_MIN
    use_pool = ~use_own & (pl.col("n_pool").fill_null(0) >= POOL_MIN)
    return df.select(
        "sku_id",
        "h",
        pl.when(use_own).then(pl.lit("own")).when(use_pool).then(pl.lit("pooled")).alias("source"),
        pl.when(use_own).then(pl.col("n_own")).when(use_pool).then(pl.col("n_pool")).alias("n"),
        *[
            pl.when(use_own).then(pl.col(q)).when(use_pool).then(pl.col(f"{q}_p")).alias(q)
            for q in qn
        ],
    )


def residual_quantiles(cache: pl.DataFrame, groups: pl.DataFrame, col: str = "r") -> pl.DataFrame:
    """Per sku and horizon: the 10th to 90th percentile of its residuals (`col`), from
    its own sample with at least 60, else pooled over its group (`groups`: `sku_id,
    grp`) with at least 200, else none. Returns `sku_id, h, source, n, q10..q90` for the
    skus of `groups`."""
    return choose_quantiles(
        own_quantiles(cache, col), pooled_quantiles(frame_rows(cache), groups, col), groups
    )


def band(center: float, q: Mapping[str, float], factor: float = 1.0) -> dict[str, int]:
    """`exp(center + r_q)` in copper, the quantiles scaled around the median by
    `factor` (the calibration correction; 1 = none)."""
    m = q["q50"]
    return {f"p{k}": half_up(math.exp(center + m + factor * (q[f"q{k}"] - m))) for k in QUANTILES}
