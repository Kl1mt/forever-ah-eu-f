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

from fah.db.jobs import job

log = logging.getLogger(__name__)

# A comparison row must lie within this many minutes of `ts - 24 h` (or `- 7 d`).
NEAREST_MINUTES = 90
RATE_WINDOW_DAYS = 7

_REFRESH_SQL = """
INSERT INTO sku_latest (house_id, sku_id, kind, ts, snapshot_id, min_price, mkt_price,
    median_price, qty, n_auctions, qty_5pct, qty_10pct, qty_25pct, mkt_24h_ago, mkt_7d_ago,
    covered_hours, sold_per_day, gold_per_day, avg_sale_price, sell_through, rates_as_of)
SELECT h.house_id, h.sku_id, %(kind)s, h.ts, h.snapshot_id, h.min_price, h.mkt_price,
       h.median_price, h.qty, h.n_auctions, h.qty_5pct, h.qty_10pct, h.qty_25pct,
       d1.mkt_price, d7.mkt_price,
       o.covered_hours, o.sold_per_day, o.gold_per_day, o.avg_sale_price, o.sell_through,
       o.rates_as_of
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
LEFT JOIN old_rates o ON o.sku_id = h.sku_id
WHERE h.house_id = %(house)s AND h.ts = %(ts)s AND h.snapshot_id = %(snapshot_id)s
  AND h.qty > 0
ON CONFLICT (house_id, sku_id) DO NOTHING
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
    transaction, keeping each sku's previous sales rates. Returns rows written.

    Kept rates are as of the row they were computed for at the latest (`least`): a
    house's rates run with the time of its newest snapshot, which is also the time of
    the other stream's snapshot when that one is processed a poll cycle later, and its
    rows would otherwise look up to date to `rates_due` (P15)."""
    newest = newest_snapshot(conn, house, kind)
    t0 = time.perf_counter()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "CREATE TEMP TABLE old_rates ON COMMIT DROP AS"
            " SELECT sku_id, covered_hours, sold_per_day, gold_per_day, avg_sale_price,"
            " sell_through, least(rates_as_of, ts) AS rates_as_of"
            " FROM sku_latest WHERE house_id = %s AND kind = %s",
            (house, kind),
        )
        cur.execute("CREATE INDEX ON old_rates (sku_id)")
        cur.execute("DELETE FROM sku_latest WHERE house_id = %s AND kind = %s", (house, kind))
        if newest is None:
            return 0
        snapshot_id, ts = newest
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


def house_as_of(conn: psycopg.Connection, house: int) -> datetime | None:
    row = conn.execute(
        "SELECT max(ts) FROM snapshot WHERE house_id = %s AND processed_at IS NOT NULL",
        (house,),
    ).fetchone()
    return row[0] if row else None


def rates_due(conn: psycopg.Connection, house: int) -> bool:
    """True when the house has a snapshot newer than its rates (or rows without rates):
    after every stream refresh, see `refresh_stream`."""
    as_of = house_as_of(conn, house)
    if as_of is None:
        return False
    row = conn.execute(
        "SELECT count(*) FILTER (WHERE rates_as_of IS NULL OR rates_as_of < %s)"
        " FROM sku_latest WHERE house_id = %s",
        (as_of, house),
    ).fetchone()
    return bool(row and row[0])


def refresh_rates(conn: psycopg.Connection, house: int) -> int:
    """Sales rates (spec 04 section 6, 7-day window) as of the house's newest snapshot
    into every `sku_latest` row of the house. One `sales_rates` call per house: it scans
    the house's last seven days of `sku_hour`. Returns rows updated."""
    as_of = house_as_of(conn, house)
    if as_of is None:
        return 0
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "CREATE TEMP TABLE rates ON COMMIT DROP AS SELECT * FROM sales_rates(%s, %s, %s)",
            (house, as_of, RATE_WINDOW_DAYS),
        )
        cur.execute("CREATE INDEX ON rates (sku_id)")
        cur.execute(
            "UPDATE sku_latest l SET covered_hours = r.covered_hours,"
            " sold_per_day = r.sold_per_day, gold_per_day = r.gold_per_day,"
            " avg_sale_price = r.avg_sale_price, sell_through = r.sell_through,"
            " rates_as_of = %s FROM rates r WHERE l.house_id = %s AND r.sku_id = l.sku_id",
            (as_of, house),
        )
        n = cur.rowcount
        # A listed sku always has a row in the window; this only guards odd states.
        cur.execute(
            "UPDATE sku_latest SET covered_hours = NULL, sold_per_day = NULL,"
            " gold_per_day = NULL, avg_sale_price = NULL, sell_through = NULL,"
            " rates_as_of = %s WHERE house_id = %s"
            " AND (rates_as_of IS NULL OR rates_as_of < %s)",
            (as_of, house, as_of),
        )
    return n


def run_rates(conn: psycopg.Connection, houses: tuple[int, ...]) -> dict[str, int]:
    """The worker step after each poll: refresh the rates of houses with new snapshots,
    recorded as job `rates`. Returns rows per refreshed house."""
    due = [h for h in houses if rates_due(conn, h)]
    if not due:
        return {}
    out: dict[str, int] = {}
    with job(conn, "rates") as jr:
        for house in due:
            t0 = time.perf_counter()
            out[str(house)] = refresh_rates(conn, house)
            out[f"{house}_ms"] = round((time.perf_counter() - t0) * 1000)
        jr.detail = out
    return out


def refresh_all(conn: psycopg.Connection) -> dict[str, int]:
    """Every stream that has a processed snapshot, then every house's rates."""
    out: dict[str, int] = {}
    streams = conn.execute("SELECT DISTINCT house_id, kind FROM snapshot ORDER BY 1, 2").fetchall()
    for house, kind in streams:
        out[f"{house}/{kind}"] = refresh_stream(conn, int(house), str(kind))
    for house in sorted({int(h) for h, _ in streams}):
        refresh_rates(conn, house)
    return out
