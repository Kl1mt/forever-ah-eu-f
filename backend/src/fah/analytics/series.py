"""Shared helpers for the P07 statistics (spec 06): rounding, NaN-aware medians on numpy
arrays, realm days and the hourly grid.

The hourly grid puts one sku's `mkt_price` history on integer hour slots (hours since
the Unix epoch, UTC), so "the last 24 hours" and "168 hours centred on t" are fixed
column ranges. A snapshot belongs to the slot of the hour it was published in (the
snapshots arrive once an hour, a few minutes past it); a missed snapshot is a NaN slot.
If two snapshots ever fall in one clock hour, the later one wins.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

REALM_TZ = ZoneInfo("Europe/Paris")
REALM_TZ_NAME = "Europe/Paris"
DAY_EPOCH = date(2000, 1, 1)
HOUR = 3600


def half_up(x: float) -> int:
    """Round half up (spec conventions: 101.5 -> 102)."""
    return math.floor(x + 0.5)


def realm_day(ts: datetime) -> date:
    return ts.astimezone(REALM_TZ).date()


def day_start(day: date) -> datetime:
    """00:00 realm time of `day`, in UTC."""
    return datetime.combine(day, time(0), REALM_TZ).astimezone(UTC)


def day_index(day: date) -> int:
    """Calendar day number, so a gap in coverage counts as elapsed time."""
    return (day - DAY_EPOCH).days


def slot_of(ts: datetime) -> int:
    return int(ts.timestamp()) // HOUR


def slot_time(slot: int) -> datetime:
    return datetime.fromtimestamp(slot * HOUR, UTC)


def nanmedian(a: np.ndarray, axis: int = -1) -> np.ndarray:
    """Median along `axis` ignoring NaN (mean of the two middle values for an even
    count); NaN where a row has no value. Sorting puts NaN last, so this is a few
    vectorized steps rather than numpy's slow masked path."""
    a = np.moveaxis(np.asarray(a, dtype=np.float64), axis, -1)
    s = np.sort(a, axis=-1)
    n = np.count_nonzero(~np.isnan(a), axis=-1)
    lo = np.maximum((n - 1) // 2, 0)[..., None]
    hi = np.maximum(n // 2, 0)[..., None]
    med = (np.take_along_axis(s, lo, -1) + np.take_along_axis(s, hi, -1))[..., 0] / 2
    return np.where(n > 0, med, np.nan)


def realm_bins(slots: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hour of week (0 = Monday 00:00 realm time), hour of day and realm day index of
    each hour slot."""
    s = pl.Series("t", slots.astype(np.int64) * 1_000_000 * HOUR).cast(pl.Datetime("us", "UTC"))
    local = s.dt.convert_time_zone(REALM_TZ_NAME)
    hod = local.dt.hour().to_numpy().astype(np.int64)
    how = (local.dt.weekday().to_numpy().astype(np.int64) - 1) * 24 + hod
    days = local.dt.date().cast(pl.Int64).to_numpy() - (DAY_EPOCH - date(1970, 1, 1)).days
    return how, hod, days


@dataclass
class HourGrid:
    """`mkt_price` of S skus on T consecutive hour slots ending with the slot of
    `as_of`. `mkt` is copper as float (exact below 2^53), NaN where unpriced."""

    sku_ids: np.ndarray  # (S,)
    first_slot: int
    mkt: np.ndarray  # (S, T)
    how: np.ndarray  # (T,)
    hod: np.ndarray  # (T,)
    day: np.ndarray  # (T,) realm day index

    @property
    def y(self) -> np.ndarray:
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.log(self.mkt)

    @property
    def last_slot(self) -> int:
        return self.first_slot + int(self.mkt.shape[1]) - 1

    def take(self, rows: np.ndarray) -> HourGrid:
        return HourGrid(
            self.sku_ids[rows], self.first_slot, self.mkt[rows], self.how, self.hod, self.day
        )


def build_grid(hours: pl.DataFrame, sku_ids: np.ndarray, as_of: datetime, n_slots: int) -> HourGrid:
    """Grid of the `n_slots` hour slots ending with the slot of `as_of`, for `sku_ids`
    (rows in that order). Rows after `as_of` are ignored."""
    as_of = to_utc(as_of)  # a server zone such as 'Etc/UTC' would not compare with 'UTC'
    last = slot_of(as_of)
    first = last - n_slots + 1
    mkt = np.full((len(sku_ids), n_slots), np.nan)
    df = hours.filter(
        (pl.col("ts") <= as_of)
        & (pl.col("ts") >= slot_time(first))
        & pl.col("mkt_price").is_not_null()
    ).sort("ts")
    if df.height:
        pos = pl.DataFrame(
            {
                "sku_id": np.asarray(sku_ids, dtype=np.int64),
                "_row": np.arange(len(sku_ids), dtype=np.int64),
            }
        )
        df = df.with_columns(pl.col("sku_id").cast(pl.Int64)).join(
            pos, on="sku_id", maintain_order="left"
        )
        rows = df["_row"].to_numpy()
        slots = (df["ts"].dt.epoch("s").to_numpy() // HOUR - first).astype(np.int64)
        mkt[rows, slots] = df["mkt_price"].to_numpy().astype(np.float64)
    how, hod, day = realm_bins(np.arange(first, last + 1))
    return HourGrid(np.asarray(sku_ids), first, mkt, how, hod, day)


def to_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        raise ValueError("naive datetime: times must be timezone-aware (UTC)")
    return ts.astimezone(UTC)


__all__ = [
    "DAY_EPOCH",
    "HOUR",
    "REALM_TZ",
    "HourGrid",
    "build_grid",
    "day_index",
    "day_start",
    "half_up",
    "nanmedian",
    "realm_bins",
    "realm_day",
    "slot_of",
    "slot_time",
    "to_utc",
]
