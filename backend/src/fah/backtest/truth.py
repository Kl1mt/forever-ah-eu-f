"""The sales estimate against the sales users logged themselves (spec 11 section 6): the
only ground truth there is. For every sale of the ledger, what the inferred flows of that
item and house say about the hours before it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import psycopg

MIN_SALES = 30  # logged sales before a share is shown
PRICE_TOL = 0.10  # an inferred sale at a price this close to the user's own counts
# A sale is logged when the mail is opened, which is an hour after it at the earliest and
# often much later, so the interval of the logged time alone would miss most of them.
WINDOW = timedelta(hours=24)
MIN_SNAPSHOTS = 12  # processed snapshots in the window, else its flows say too little
LOOKBACK = timedelta(days=60)  # hourly rows are kept at least 68 days (`HOURLY_RETENTION_DAYS`)
EPS = 1e-9

VERDICTS = ("match", "too_dear", "too_cheap", "not_sold", "nothing")


@dataclass(frozen=True, slots=True)
class Flow:
    """The flows of one item in one interval between two snapshots; `ts` is its end."""

    ts: datetime
    sold: int
    value: int  # copper of the sold units
    other: int  # units that expired, were cancelled or are ambiguous


@dataclass(frozen=True, slots=True)
class Sale:
    ts: datetime  # as logged
    qty: int
    total: int  # copper before the cut


def verdict(sale: Sale, flows: Sequence[Flow]) -> str:
    """What the flows of the window say. `match`: units sold at a compatible price.
    `too_dear`, `too_cheap`: sales, the nearest of them at a higher or lower price.
    `not_sold`: units left the house and none counts as sold. `nothing`: none left it."""
    sales = [f for f in flows if f.sold > 0]
    if not sales:
        return "not_sold" if any(f.other > 0 for f in flows) else "nothing"
    # how far the average inferred price of an interval is from the user's, as a share
    off = [f.value * sale.qty / (sale.total * f.sold) - 1 for f in sales]
    nearest = min(off, key=abs)
    if abs(nearest) <= PRICE_TOL + EPS:
        return "match"
    return "too_dear" if nearest > 0 else "too_cheap"


def summarize(rows: Sequence[tuple[Sale, Sequence[Flow]]]) -> dict[str, Any]:
    """The shares over all logged sales, and the direction of the miss: `low` when the
    tool saw fewer units sold than the user alone sold. With fewer than `MIN_SALES`
    sales only their number is given."""
    n = len(rows)
    if n < MIN_SALES:
        return {"n": n, "needed": MIN_SALES, "enough": False}
    count = dict.fromkeys(VERDICTS, 0)
    low = 0
    for sale, flows in rows:
        count[verdict(sale, flows)] += 1
        low += sum(f.sold for f in flows) < sale.qty
    return {
        "n": n,
        "needed": MIN_SALES,
        "enough": True,
        "matched": count["match"] / n,
        "verdicts": count,
        "low": low / n,
    }


def load(conn: psycopg.Connection) -> list[tuple[Sale, list[Flow]]]:
    """Every user's auction sales of the last 60 days with the flows of the 24 hours up to
    the end of the interval they were logged in. Left out: sales whose window holds fewer
    than `MIN_SNAPSHOTS` snapshots, sales logged after the newest one, and sales at 0. What
    a user sold of an item at one price on one realm day is one sale: the import of the addon
    writes one for every letter, and each of these alone is few units."""
    sales = conn.execute(
        "SELECT t.ts, t.qty, t.total, t.house_id, t.sku_id, n.ts FROM ("
        "   SELECT min(trade_id) AS trade_id, max(ts) AS ts, sum(qty) AS qty,"
        "   sum(total) AS total, house_id, sku_id FROM trade"
        "   WHERE side = 'sell' AND total > 0"
        "   GROUP BY user_id, house_id, sku_id, total / qty,"
        "   (ts AT TIME ZONE 'Europe/Paris')::date) t"
        " JOIN LATERAL (SELECT min(s.ts) AS ts FROM snapshot s WHERE s.house_id = t.house_id"
        "   AND s.flows_done AND s.ts >= t.ts) n ON n.ts IS NOT NULL"
        " WHERE t.ts > (SELECT max(ts) FROM snapshot WHERE flows_done) - %s"
        " AND (SELECT count(DISTINCT date_trunc('hour', s.ts)) FROM snapshot s"
        "   WHERE s.house_id = t.house_id AND s.flows_done AND s.ts > t.ts - %s"
        "   AND s.ts <= t.ts) >= %s"
        " ORDER BY t.trade_id",
        (LOOKBACK, WINDOW, MIN_SNAPSHOTS),
    ).fetchall()
    out = []
    for ts, qty, total, house, sku, until in sales:
        flows = conn.execute(
            "SELECT ts, coalesce(sold_qty, 0), coalesce(sold_value, 0), coalesce(expired_qty, 0)"
            " + coalesce(cancelled_qty, 0) + coalesce(ambiguous_qty, 0) FROM sku_hour"
            " WHERE house_id = %s AND sku_id = %s AND ts > %s AND ts <= %s ORDER BY ts",
            # the two streams of a house are seconds apart
            (house, sku, ts - WINDOW, until + timedelta(minutes=10)),
        ).fetchall()
        # NUMERIC, because the sums of one user's file can be above BIGINT and would stop them all
        sale = Sale(ts, int(qty), int(total))
        out.append((sale, [Flow(f[0], f[1], f[2], f[3]) for f in flows]))
    return out


def check(conn: psycopg.Connection) -> dict[str, Any]:
    return summarize(load(conn))
