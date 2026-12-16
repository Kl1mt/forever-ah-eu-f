"""Frame builders for the P07 analytics tests."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
import polars as pl

from fah.analytics.series import day_start

Row = tuple[int, datetime, int | None]

HOURS_SCHEMA: dict[str, Any] = {
    "sku_id": pl.Int64,
    "ts": pl.Datetime("us", "UTC"),
    "mkt_price": pl.Int64,
    "qty": pl.Int64,
}
DAYS_SCHEMA: dict[str, Any] = {
    "sku_id": pl.Int64,
    "day": pl.Date,
    "median_mkt": pl.Int64,
    "n_snapshots": pl.Int64,
}


def hours_frame(rows: Iterable[Row], qty: int = 10) -> pl.DataFrame:
    data = [(s, t, p, qty) for s, t, p in rows]
    return pl.DataFrame(data, schema=HOURS_SCHEMA, orient="row")


def days_frame(rows: Iterable[tuple[int, date, int | None, int]]) -> pl.DataFrame:
    return pl.DataFrame(list(rows), schema=DAYS_SCHEMA, orient="row")


def day_hours(sku: int, day: date, prices: Sequence[int | None], minute: int = 3) -> list[Row]:
    """One row per hour from 00:mm realm time of `day`."""
    start = day_start(day) + timedelta(minutes=minute)
    return [(sku, start + timedelta(hours=i), p) for i, p in enumerate(prices)]


def series_hours(sku: int, start: datetime, logs: np.ndarray, minute: int = 3) -> list[Row]:
    """Hourly rows from `start` (an hour boundary, UTC) with mkt = round(exp(y))."""
    t0 = start.replace(minute=minute, second=0, microsecond=0)
    return [
        (sku, t0 + timedelta(hours=i), round(float(np.exp(y))))
        for i, y in enumerate(logs)
        if not np.isnan(y)
    ]


def rollup(hours: pl.DataFrame) -> pl.DataFrame:
    """`sku_day` rows as the real rollup computes them (median half up, priced count)."""
    return (
        hours.filter(pl.col("mkt_price").is_not_null())
        .with_columns(day=pl.col("ts").dt.convert_time_zone("Europe/Paris").dt.date())
        .group_by("sku_id", "day")
        .agg(
            ((pl.col("mkt_price").median() + 0.5).floor().cast(pl.Int64)).alias("median_mkt"),
            pl.len().cast(pl.Int64).alias("n_snapshots"),
        )
        .select(list(DAYS_SCHEMA))
        .cast(pl.Schema(DAYS_SCHEMA))
        .sort("sku_id", "day")
    )


def utc(y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=UTC)
