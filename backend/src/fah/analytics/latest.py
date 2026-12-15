"""`sku_latest`: the newest row per sku of a stream with its comparison prices and sales
rates (spec 02 section 2, P06), so the market table never scans history.

`refresh_stream` replaces a stream's rows from its newest processed snapshot. The
pipeline calls it after storing a stream's newest snapshot; replay and `import-dev`
call `refresh_all`. Reads nothing after the snapshot's `ts`.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime

import psycopg

log = logging.getLogger(__name__)

# A comparison row must lie within this many minutes of `ts - 24 h` (or `- 7 d`).
NEAREST_MINUTES = 90
RATE_WINDOW_DAYS = 7

_REFRESH_SQL = """
INSERT INTO sku_latest (house_id, sku_id, kind, ts, snapshot_id, min_price, mkt_price,
    median_price, qty, n_auctions, qty_5pct, qty_10pct, qty_25pct, mkt_24h_ago, mkt_7d_ago,
    covered_hours, sold_per_day, gold_per_day, avg_sale_price, sell_through)
SELECT h.house_id, h.sku_id, %(kind)s, h.ts, h.snapshot_id, h.min_price, h.mkt_price,
       h.median_price, h.qty, h.n_auctions, h.qty_5pct, h.qty_10pct, h.qty_25pct,
       d1.mkt_price, d7.mkt_price,
       r.covered_hours, r.sold_per_day, r.gold_per_day, r.avg_sale_price, r.sell_through
FROM sku_hour h
LEFT JOIN LATERAL (
    SELECT x.mkt_price FROM sku_hour x
    WHERE x.house_id = h.house_id AND x.sku_id = h.sku_id AND x.mkt_price IS NOT NULL
      AND x.ts BETWEEN h.ts - interval '1 day' - make_interval(mins => %(near)s)
                   AND h.ts - interval '1 day' + make_interval(mins => %(near)s)
    ORDER BY abs(extract(epoch FROM x.ts - (h.ts - interval '1 day'))), x.ts
    LIMIT 1
) d1 ON true
LEFT JOIN LATERAL (
    SELECT x.mkt_price FROM sku_hour x
    WHERE x.house_id = h.house_id AND x.sku_id = h.sku_id AND x.mkt_price IS NOT NULL
      AND x.ts BETWEEN h.ts - interval '7 days' - make_interval(mins => %(near)s)
                   AND h.ts - interval '7 days' + make_interval(mins => %(near)s)
    ORDER BY abs(extract(epoch FROM x.ts - (h.ts - interval '7 days'))), x.ts
    LIMIT 1
) d7 ON true
LEFT JOIN rates r ON r.sku_id = h.sku_id
WHERE h.house_id = %(house)s AND h.ts = %(ts)s AND h.snapshot_id = %(snapshot_id)s
  AND h.qty > 0
"""


def newest_snapshot(conn: psycopg.Connection, house: int, kind: str) -> tuple[int, datetime] | None:
    row = conn.execute(
        "SELECT snapshot_id, ts FROM snapshot WHERE house_id = %s AND kind = %s"
        " AND processed_at IS NOT NULL ORDER BY ts DESC LIMIT 1",
        (house, kind),
    ).fetchone()
    return (int(row[0]), row[1]) if row else None


def refresh_stream(conn: psycopg.Connection, house: int, kind: str) -> int:
    """Replace the stream's `sku_latest` rows from its newest snapshot, in one
    transaction. Returns the number of rows written."""
    newest = newest_snapshot(conn, house, kind)
    t0 = time.perf_counter()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM sku_latest WHERE house_id = %s AND kind = %s", (house, kind))
        if newest is None:
            return 0
        snapshot_id, ts = newest
        cur.execute(
            "CREATE TEMP TABLE rates ON COMMIT DROP AS"
            " SELECT * FROM sales_rates(%s, %s, %s) WHERE kind = %s",
            (house, ts, RATE_WINDOW_DAYS, kind),
        )
        cur.execute("CREATE INDEX ON rates (sku_id)")
        cur.execute(
            _REFRESH_SQL,
            {
                "house": house,
                "kind": kind,
                "ts": ts,
                "snapshot_id": snapshot_id,
                "near": NEAREST_MINUTES,
            },
        )
        n = cur.rowcount
    log.debug("sku_latest %s/%s: %d rows in %.2f s", house, kind, n, time.perf_counter() - t0)
    return n


def refresh_all(conn: psycopg.Connection) -> dict[str, int]:
    """Every stream that has a processed snapshot."""
    out: dict[str, int] = {}
    streams = conn.execute("SELECT DISTINCT house_id, kind FROM snapshot ORDER BY 1, 2").fetchall()
    for house, kind in streams:
        out[f"{house}/{kind}"] = refresh_stream(conn, int(house), str(kind))
    return out
