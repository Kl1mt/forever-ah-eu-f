"""A synthetic house in the database for the P07 job tests and timing runs."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import psycopg

from fah.analytics.series import realm_bins, slot_of


@dataclass
class SkuSpec:
    sku_id: int
    days: float  # history length ending at the last snapshot
    price: float  # copper
    amp: float = 0.0  # daily sine amplitude (log units), peak 06:00 realm time
    drift: float = 0.0  # log units per day
    sold_per_hour: int = 0
    noise: float = 0.02
    p_missing: float = 0.0
    week: tuple[float, ...] = ()  # extra log offset per realm weekday (Monday first), evenings


def seed(
    conn: psycopg.Connection,
    end: datetime,
    n_hours: int,
    skus: list[SkuSpec],
    house_id: int = 111,
    kind: str = "commodities",
    seed: int = 1,
) -> None:
    """Hourly snapshots ending at `end` (all with flows), `sku_hour` rows for `skus`."""
    rng = np.random.default_rng(seed)
    times = [end - timedelta(hours=n_hours - 1 - i) for i in range(n_hours)]
    for t in {t.replace(day=1, hour=12, minute=0) for t in times}:
        conn.execute("SELECT ensure_sku_hour_partition(%s)", (t,))
    buf = io.StringIO()
    for t in times:
        buf.write(
            f"{house_id}\t{kind}\t{t.isoformat()}\t{(t - timedelta(hours=1)).isoformat()}"
            f"\t{t.isoformat()}\t2\tt\n"
        )
    with conn.cursor() as c:
        with c.copy(
            "COPY snapshot (house_id, kind, ts, prev_ts, processed_at,"
            " pipeline_version, flows_done) FROM STDIN"
        ) as cp:
            cp.write(buf.getvalue())
        rows = c.execute(
            "SELECT snapshot_id, ts FROM snapshot WHERE house_id = %s AND kind = %s ORDER BY ts",
            (house_id, kind),
        ).fetchall()
    sid = {r[1]: r[0] for r in rows}
    slots = np.array([slot_of(t) for t in times])
    how, hod, _ = realm_bins(slots)
    out = io.StringIO()
    for s in skus:
        n = min(n_hours, int(s.days * 24))
        idx = np.arange(n_hours - n, n_hours)
        tday = (idx - idx[0]) / 24
        y = (
            math.log(s.price)
            + s.drift * tday
            + s.amp * np.sin(2 * np.pi * hod[idx] / 24)
            + rng.normal(0, s.noise, n)
        )
        if s.week:
            evening = (hod[idx] >= 18) & (hod[idx] <= 23)
            y = y + np.array(s.week)[how[idx] // 24] * evening
        miss = rng.random(n) < s.p_missing
        for k, i in enumerate(idx):
            if miss[k]:
                continue
            p = round(math.exp(y[k]))
            sold = s.sold_per_hour
            out.write(
                f"{house_id}\t{s.sku_id}\t{times[i].isoformat()}\t{sid[times[i]]}\t{p}\t{p}\t{p}"
                f"\t100\t5\t0\t10\t20\t50\t{sold}\t{sold * p}\t{sold}\t0\t0\t0\t{sold}\t60\n"
            )
    with (
        conn.cursor() as c,
        c.copy(
            "COPY sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
            " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct,"
            " sold_qty, sold_value, sold_certain_qty, ambiguous_qty, cancelled_qty,"
            " expired_qty, new_qty, gap_minutes) FROM STDIN"
        ) as cp,
    ):
        cp.write(out.getvalue())
