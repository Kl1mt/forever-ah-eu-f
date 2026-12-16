"""Fair value, volatility, z, trend and liquidity tier (spec 06 sections 1 to 3).

Pure functions over polars frames, vectorized over all skus of a house:

- `hours`: `sku_hour` rows `sku_id, ts (UTC), mkt_price, qty`;
- `days`: `sku_day` rows `sku_id, day, median_mkt, n_snapshots`.

Every function takes `as_of` and reads nothing after it. `sku_day` rows are used for the
days before the current realm day only; the current day's median comes from the hourly
rows up to `as_of` (the stored row of the current day may hold later hours).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import polars as pl

from fah.analytics.series import (
    DAY_EPOCH,
    REALM_TZ_NAME,
    day_index,
    day_start,
    realm_day,
    to_utc,
)

EPOCH_OFFSET = (DAY_EPOCH - date(1970, 1, 1)).days  # polars dates count from 1970
COVERED_MIN = 12  # priced snapshots that make a covered day (spec 03)
FV_DAYS = 7
FV_MIN_DAYS = 3
VOL_MIN_POINTS = 48
VOL_FLOOR = 0.02
MAD_SCALE = 1.4826
SEEN_DAYS = 30
SLOPE_MIN = {7: 5, 14: 10}
REGIME_BAND = 0.02
NOW_MAX_AGE = timedelta(hours=2)  # `mkt_now` is the newest priced row this recent


@dataclass(frozen=True)
class TierThresholds:
    """Spec 06 section 3; settings with these defaults."""

    a_gold: float = 1_000_000
    a_sold: float = 20
    b_gold: float = 100_000
    b_sold: float = 5
    c_sold: float = 1
    min_covered_hours: float = 48


def _half_up_expr(e: pl.Expr) -> pl.Expr:
    return (e + 0.5).floor().cast(pl.Int64)


def with_realm_day(hours: pl.DataFrame) -> pl.DataFrame:
    return hours.with_columns(day=pl.col("ts").dt.convert_time_zone(REALM_TZ_NAME).dt.date())


def daily_medians(
    hours: pl.DataFrame, days: pl.DataFrame, as_of: datetime, window_days: int = SEEN_DAYS
) -> pl.DataFrame:
    """`D_d` per sku and realm day for the `window_days` days ending with the current
    day: `sku_id, day, day_idx, D, n, covered`. Past days from `days`, the current day
    from `hours` up to `as_of`."""
    as_of = to_utc(as_of)
    cur = realm_day(as_of)
    first = cur - timedelta(days=window_days - 1)
    past = days.filter(
        (pl.col("day") >= first) & (pl.col("day") < cur) & pl.col("median_mkt").is_not_null()
    ).select(
        pl.col("sku_id").cast(pl.Int64),
        "day",
        pl.col("median_mkt").cast(pl.Int64).alias("D"),
        pl.col("n_snapshots").cast(pl.Int64).alias("n"),
    )
    today = (
        hours.filter(
            (pl.col("ts") <= as_of)
            & (pl.col("ts") >= day_start(cur))
            & pl.col("mkt_price").is_not_null()
        )
        .group_by("sku_id")
        .agg(
            _half_up_expr(pl.col("mkt_price").median()).alias("D"),
            pl.len().cast(pl.Int64).alias("n"),
        )
        .select(pl.col("sku_id").cast(pl.Int64), pl.lit(cur).alias("day"), "D", "n")
    )
    out = pl.concat([past, today])
    return out.with_columns(
        day_idx=pl.col("day").cast(pl.Int64) - EPOCH_OFFSET,
        covered=pl.col("n") >= COVERED_MIN,
    ).sort("sku_id", "day")


def fair_value(hours: pl.DataFrame, daily: pl.DataFrame, as_of: datetime) -> pl.DataFrame:
    """`sku_id, fv, vol, fv_cons, z, mkt_now, days_seen` for every sku in `daily`
    (section 1). `daily` comes from `daily_medians` with at least 30 days."""
    as_of = to_utc(as_of)
    cur = realm_day(as_of)
    week = daily.filter(pl.col("covered") & (pl.col("day") > cur - timedelta(days=FV_DAYS)))
    fv = week.group_by("sku_id").agg(
        _half_up_expr(pl.col("D").median()).alias("fv_raw"), pl.len().alias("fv_days")
    )
    pts = (
        with_realm_day(hours.filter((pl.col("ts") <= as_of) & pl.col("mkt_price").is_not_null()))
        .with_columns(pl.col("sku_id").cast(pl.Int64))
        .join(week.select("sku_id", "day", "D"), on=["sku_id", "day"])
        .with_columns(r=(pl.col("mkt_price").cast(pl.Float64) / pl.col("D")).log())
    )
    vol = (
        pts.with_columns(dev=(pl.col("r") - pl.col("r").median().over("sku_id")).abs())
        .group_by("sku_id")
        .agg(
            (pl.col("dev").median() * MAD_SCALE).alias("vol_raw"),
            pl.len().alias("vol_n"),
        )
    )
    now = (
        hours.filter(
            (pl.col("ts") <= as_of)
            & (pl.col("ts") > as_of - NOW_MAX_AGE)
            & pl.col("mkt_price").is_not_null()
        )
        .sort("ts")
        .group_by("sku_id")
        .agg(pl.col("mkt_price").last().alias("mkt_now"))
        .with_columns(pl.col("sku_id").cast(pl.Int64))
    )
    seen = (
        daily.filter(pl.col("covered") & (pl.col("day") > cur - timedelta(days=SEEN_DAYS)))
        .group_by("sku_id")
        .agg(pl.len().cast(pl.Int64).alias("days_seen"))
    )
    out = (
        daily.select("sku_id")
        .unique()
        .join(fv, on="sku_id", how="left")
        .join(vol, on="sku_id", how="left")
        .join(now, on="sku_id", how="left")
        .join(seen, on="sku_id", how="left")
        .with_columns(
            fv=pl.when(pl.col("fv_days") >= FV_MIN_DAYS).then(pl.col("fv_raw")),
            vol=pl.when(pl.col("vol_n") >= VOL_MIN_POINTS).then(
                pl.max_horizontal(pl.col("vol_raw"), pl.lit(VOL_FLOOR))
            ),
            days_seen=pl.col("days_seen").fill_null(0),
        )
        .with_columns(
            fv_cons=_half_up_expr(pl.col("fv") * (-0.5 * pl.col("vol")).exp()),
            z=(pl.col("mkt_now").cast(pl.Float64) / pl.col("fv")).log() / pl.col("vol"),
        )
        .select("sku_id", "fv", "vol", "fv_cons", "z", "mkt_now", "days_seen")
        .sort("sku_id")
    )
    return out


def _theil_sen(daily: pl.DataFrame, cur_idx: int, w: int) -> pl.DataFrame:
    d = daily.filter(pl.col("covered") & (pl.col("day_idx") > cur_idx - w)).select(
        "sku_id", "day_idx", pl.col("D").cast(pl.Float64).log().alias("lnD")
    )
    n = d.group_by("sku_id").agg(pl.len().alias("n"))
    pairs = (
        d.join(d, on="sku_id", suffix="_j")
        .filter(pl.col("day_idx") < pl.col("day_idx_j"))
        .group_by("sku_id")
        .agg(
            ((pl.col("lnD_j") - pl.col("lnD")) / (pl.col("day_idx_j") - pl.col("day_idx")))
            .median()
            .alias("s")
        )
    )
    return n.join(pairs, on="sku_id", how="left").select(
        "sku_id",
        pl.when(pl.col("n") >= SLOPE_MIN[w]).then(pl.col("s")).alias(f"slope_{w}d"),
    )


def trend(daily: pl.DataFrame, as_of: datetime) -> pl.DataFrame:
    """`sku_id, slope_7d, slope_14d` (section 2), log units per day."""
    cur_idx = day_index(realm_day(to_utc(as_of)))
    base = daily.select("sku_id").unique()
    for w in (7, 14):
        base = base.join(_theil_sen(daily, cur_idx, w), on="sku_id", how="left")
    return base.sort("sku_id")


def regime(slope_7d: float | None) -> str | None:
    if slope_7d is None or math.isnan(slope_7d):
        return None
    if slope_7d < -REGIME_BAND:
        return "falling"
    if slope_7d > REGIME_BAND:
        return "rising"
    return "flat"


def liquidity(
    rates: pl.DataFrame, qty_now: pl.DataFrame, th: TierThresholds | None = None
) -> pl.DataFrame:
    """Tier and days of supply (section 3). `rates`: the columns of `sales_rates`
    (`sku_id, covered_hours, sold_per_day, gold_per_day, avg_sale_price,
    sell_through`); `qty_now`: `sku_id, qty`. Skus in `qty_now` without rates get tier
    D. `days_of_supply` is NULL when nothing sold."""
    th = th or TierThresholds()
    r = rates.with_columns(pl.col("sku_id").cast(pl.Int64))
    q = qty_now.with_columns(pl.col("sku_id").cast(pl.Int64))
    df = q.join(r, on="sku_id", how="left")
    ok = pl.col("covered_hours").fill_null(0) >= th.min_covered_hours
    spd = pl.col("sold_per_day")
    gpd = pl.col("gold_per_day")
    tier = (
        pl.when(~ok | spd.is_null())
        .then(pl.lit("D"))
        .when((gpd >= th.a_gold) & (spd >= th.a_sold))
        .then(pl.lit("A"))
        .when((gpd >= th.b_gold) & (spd >= th.b_sold))
        .then(pl.lit("B"))
        .when(spd >= th.c_sold)
        .then(pl.lit("C"))
        .otherwise(pl.lit("D"))
    )
    return df.select(
        "sku_id",
        pl.when(ok).then(spd).alias("sold_per_day"),
        pl.when(ok).then(gpd).alias("gold_per_day"),
        pl.when(ok).then(pl.col("sell_through")).alias("sell_through"),
        pl.when(ok).then(pl.col("avg_sale_price")).alias("avg_sale_price"),
        pl.when(ok & (spd > 0)).then(pl.col("qty") / spd).alias("days_of_supply"),
        tier.alias("tier"),
    ).sort("sku_id")


def fv_cons_value(fv: int, vol: float) -> int:
    """`fv * exp(-0.5 * vol)`, rounded half up (scalar form of the frame column)."""
    return math.floor(fv * math.exp(-0.5 * vol) + 0.5)


def z_value(mkt_now: int, fv: int, vol: float) -> float:
    return math.log(mkt_now / fv) / vol


def theil_sen(points: list[tuple[int, float]]) -> float:
    """Median of the pairwise slopes of `(day_idx, D)` (scalar reference form)."""
    s = sorted(
        (math.log(dj) - math.log(di)) / (j - i)
        for a, (i, di) in enumerate(points)
        for j, dj in points[a + 1 :]
    )
    m = len(s)
    return s[m // 2] if m % 2 else (s[m // 2 - 1] + s[m // 2]) / 2
