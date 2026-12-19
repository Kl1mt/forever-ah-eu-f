"""Daily rollup `sku_day` (spec 03 section 6) and the hourly retention guard.

A day is a calendar day in Europe/Paris. Recomputing a day replaces its rows, so a
rerun changes nothing. Once retention has dropped old partitions, days that started
before the oldest remaining partition are incomplete in `sku_hour`; they are only
filled when they have no rows yet, never recomputed.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from fah.db.jobs import job

log = logging.getLogger(__name__)

REALM_TZ = ZoneInfo("Europe/Paris")
ROLLUP_EVERY = timedelta(hours=1)
# Dropping a piece needs an exclusive lock on `sku_hour`; while the drop waits for it,
# every other statement on the table waits behind the drop.
DROP_LOCK_TIMEOUT = "10s"

_DAY_COLUMNS = (
    "open_mkt, close_mkt, low_mkt, high_mkt, median_mkt, low_min, avg_qty, sold_qty,"
    " sold_value, expired_qty, cancelled_qty, new_qty, n_snapshots, close_min"
)

# median of an even count: mean of the two middle values, rounded half up. The two
# values are integers below 2^52, so the double result of percentile_cont is exact.
_SET = ", ".join(f"{c} = EXCLUDED.{c}" for c in _DAY_COLUMNS.replace(" ", "").split(","))
_ROLLUP_SQL: tuple[str, ...] = (
    """CREATE TEMP TABLE tmp_day ON COMMIT DROP AS
SELECT house_id, sku_id, (ts AT TIME ZONE 'Europe/Paris')::date AS day,
       (array_agg(mkt_price ORDER BY ts) FILTER (WHERE mkt_price IS NOT NULL))[1] AS open_mkt,
       (array_agg(mkt_price ORDER BY ts DESC) FILTER (WHERE mkt_price IS NOT NULL))[1]
           AS close_mkt,
       min(mkt_price) AS low_mkt,
       max(mkt_price) AS high_mkt,
       floor(percentile_cont(0.5) WITHIN GROUP (ORDER BY mkt_price) + 0.5)::bigint
           AS median_mkt,
       min(min_price) AS low_min,
       round(avg(qty))::int AS avg_qty,
       sum(sold_qty)::int AS sold_qty,
       sum(sold_value)::bigint AS sold_value,
       sum(expired_qty)::int AS expired_qty,
       sum(cancelled_qty)::int AS cancelled_qty,
       sum(new_qty)::int AS new_qty,
       count(mkt_price)::smallint AS n_snapshots,
       (array_agg(min_price ORDER BY ts DESC) FILTER (WHERE min_price IS NOT NULL))[1]
           AS close_min
FROM sku_hour
WHERE ts >= %(lo)s AND ts < %(hi)s
GROUP BY 1, 2, 3""",
    "DELETE FROM tmp_day WHERE day < %(first)s OR day > %(last)s OR day = ANY(%(keep)s::date[])",
    # by house too: no index of sku_day leads with the day, (house_id, day) serves (P15)
    """DELETE FROM sku_day d
WHERE d.house_id = ANY(%(houses)s::int[])
  AND d.day BETWEEN %(first)s AND %(last)s AND NOT d.day = ANY(%(keep)s::date[])
  AND NOT EXISTS (SELECT 1 FROM tmp_day t
                  WHERE t.house_id = d.house_id AND t.sku_id = d.sku_id AND t.day = d.day)""",
    f"INSERT INTO sku_day (house_id, sku_id, day, {_DAY_COLUMNS})"  # noqa: S608
    f" SELECT house_id, sku_id, day, {_DAY_COLUMNS} FROM tmp_day"
    f" ON CONFLICT (house_id, sku_id, day) DO UPDATE SET {_SET}",
)
_FILL_SQL: tuple[str, ...] = (
    _ROLLUP_SQL[0],
    "DELETE FROM tmp_day WHERE house_id <> %(house)s OR day <> %(day)s",
    f"INSERT INTO sku_day (house_id, sku_id, day, {_DAY_COLUMNS})"  # noqa: S608
    f" SELECT house_id, sku_id, day, {_DAY_COLUMNS} FROM tmp_day ON CONFLICT DO NOTHING",
)


def day_start(day: date) -> datetime:
    """00:00 realm time of `day`, in UTC."""
    return datetime.combine(day, time(0), REALM_TZ).astimezone(UTC)


def realm_day(ts: datetime) -> date:
    return ts.astimezone(REALM_TZ).date()


def _protected_days(conn: psycopg.Connection, first: date, last: date) -> list[date]:
    """Days in range whose hours were partly dropped by retention and that already have
    rows. Data was dropped when the first snapshot is older than the oldest remaining
    partition; every day that starts before that partition's lower bound is then
    incomplete in `sku_hour`."""
    parts = partition_bounds(conn)
    row = conn.execute("SELECT min(ts) FROM snapshot").fetchone()
    if not parts or row is None or row[0] is None or row[0] >= parts[0][1]:
        return []
    watermark = realm_day(parts[0][1] - timedelta(microseconds=1))
    if first > watermark:
        return []
    rows = conn.execute(
        "SELECT DISTINCT day FROM sku_day WHERE day BETWEEN %s AND %s",
        (first, min(last, watermark)),
    ).fetchall()
    return [r[0] for r in rows]


def rollup_range(
    conn: psycopg.Connection, first: date | str, last: date | str, *, pad_days: int = 0
) -> int:
    """Recompute `sku_day` for realm days `first..last` (widened by `pad_days` on both
    sides: a UTC date touches two realm days). Returns the number of rows written."""
    d0 = date.fromisoformat(first) if isinstance(first, str) else first
    d1 = date.fromisoformat(last) if isinstance(last, str) else last
    d0, d1 = d0 - timedelta(days=pad_days), d1 + timedelta(days=pad_days)
    keep = _protected_days(conn, d0, d1)
    houses = [int(r[0]) for r in conn.execute("SELECT house_id FROM house").fetchall()]
    params: dict[str, Any] = {
        "lo": day_start(d0),
        "hi": day_start(d1 + timedelta(days=1)),
        "first": d0,
        "last": d1,
        "keep": keep,
        "houses": houses,
    }
    with conn.transaction(), conn.cursor() as cur:
        for stmt in _ROLLUP_SQL:
            cur.execute(stmt, params)
        cur.execute("SELECT count(*) FROM tmp_day")
        n = int(cur.fetchone()[0])  # type: ignore[index]
    return n


def rollup_recent(conn: psycopg.Connection, now: datetime | None = None) -> int:
    """The hourly job: yesterday and today (realm time), and any older day that had a
    snapshot processed since the last successful run. After an outage the poller's
    recovery works through archived snapshots of earlier days; without this their
    `sku_day` rows would stay partial or missing (P15)."""
    today = realm_day(now or datetime.now(UTC))
    first = today - timedelta(days=1)
    # No look-back before the first successful run: imports and replays roll up
    # their own days. Only this job's own runs count: `fah rollup` logs under the same
    # name with its range in `detail`.
    row = conn.execute(
        "SELECT min(ts) FROM snapshot WHERE processed_at >="
        " (SELECT max(started_at) FROM job_run WHERE job = 'rollup' AND status = 'ok'"
        "   AND NOT coalesce(detail ? 'from', false))"
    ).fetchone()
    if row is not None and row[0] is not None:
        first = min(first, realm_day(row[0]))
    return rollup_range(conn, first, today)


def rollup_due(conn: psycopg.Connection, now: datetime) -> bool:
    row = conn.execute(
        "SELECT max(started_at) FROM job_run WHERE job = 'rollup' AND status = 'ok'"
    ).fetchone()
    return row is None or row[0] is None or now - row[0] >= ROLLUP_EVERY


def run_rollup(conn: psycopg.Connection, now: datetime | None = None) -> int:
    with job(conn, "rollup") as jr:
        n = rollup_recent(conn, now)
        jr.detail = {"rows": n}
    return n


# -- retention guard --------------------------------------------------------------------


def partition_bounds(conn: psycopg.Connection) -> list[tuple[str, datetime, datetime]]:
    """`(name, lo, hi)` of every `sku_hour` partition, oldest first."""
    rows = conn.execute(
        "SELECT c.relname, pg_get_expr(c.relpartbound, c.oid) FROM pg_inherits i"
        " JOIN pg_class c ON c.oid = i.inhrelid WHERE i.inhparent = 'sku_hour'::regclass"
    ).fetchall()
    out = []
    for name, bound in rows:
        # FOR VALUES FROM ('2026-12-01 00:00:00+00') TO ('2027-01-01 00:00:00+00')
        parts = str(bound).split("'")
        lo = datetime.fromisoformat(parts[1]).astimezone(UTC)
        hi = datetime.fromisoformat(parts[3]).astimezone(UTC)
        out.append((str(name), lo, hi))
    return sorted(out, key=lambda b: b[1])


def missing_rollup_days(conn: psycopg.Connection, partition: str) -> list[tuple[int, date]]:
    """`(house, realm day)` pairs with hourly rows in `partition` and no `sku_day` row.
    The pairs of the piece first (a few dozen), then one index probe each: joining every
    hourly row made the planner hash all of `sku_day`, which grows for ever (P15)."""
    query = (  # partition name comes from pg_class, quoted as an identifier
        "SELECT p.house_id, p.day FROM (SELECT DISTINCT house_id,"
        " (ts AT TIME ZONE 'Europe/Paris')::date AS day FROM {}) p"
        " WHERE NOT EXISTS (SELECT 1 FROM sku_day d WHERE d.house_id = p.house_id"
        " AND d.day = p.day) ORDER BY 1, 2"
    )
    from psycopg import sql

    rows = conn.execute(sql.SQL(query).format(sql.Identifier(partition))).fetchall()
    return [(int(h), d) for h, d in rows]


def retention_cutoff(conn: psycopg.Connection, retention_days: int, now: datetime) -> datetime:
    """Hourly data is kept `retention_days` back from the newest processed snapshot, not
    from the clock: the statistics look back from that snapshot, and while nothing is
    collected (the worker down, a stream the API changed) no history may go, nor does
    `sku_hour` grow (P15). Never later than by the clock; by the clock when there is no
    processed snapshot."""
    row = conn.execute("SELECT max(ts) FROM snapshot WHERE processed_at IS NOT NULL").fetchone()
    newest = row[0] if row is not None and row[0] is not None else now
    return min(now, newest) - timedelta(days=retention_days)


def fill_missing_days(conn: psycopg.Connection, retention_days: int, now: datetime) -> list[str]:
    """Before the retention: roll up the (house, realm day) pairs that have hours and no
    `sku_day` row in the pieces due to go, so that one missed day does not hold back
    every drop until someone runs `fah rollup` (P15, C-6). It only inserts rows of such
    a pair; a row that exists is never changed or deleted, whatever is left of its
    hours (a restored database holds daily rows whose hours were never loaded)."""
    cutoff = retention_cutoff(conn, retention_days, now)
    filled: list[str] = []
    for name, _lo, hi in partition_bounds(conn):
        if hi > cutoff:
            continue
        for house, day in missing_rollup_days(conn, name):
            params = {
                "lo": day_start(day),
                "hi": day_start(day + timedelta(days=1)),
                "house": house,
                "day": day,
            }
            with conn.transaction(), conn.cursor() as cur:
                for stmt in _FILL_SQL:
                    cur.execute(stmt, params)
                if cur.rowcount:
                    filled.append(f"{house}/{day.isoformat()}")
    if filled:
        log.warning("rolled up %d house-days that had no sku_day rows: %s", len(filled), filled)
    return filled


def apply_hourly_retention(
    conn: psycopg.Connection, retention_days: int, now: datetime
) -> dict[str, Any]:
    """Drop `sku_hour` partitions wholly older than `retention_days` (counted from the
    newest processed snapshot, `retention_cutoff`), but only when every (house, day)
    they hold is present in `sku_day`."""
    from psycopg import sql

    cutoff = retention_cutoff(conn, retention_days, now)
    dropped: list[str] = []
    refused: dict[str, Any] = {}
    for name, _lo, hi in partition_bounds(conn):
        if hi > cutoff:
            continue
        missing = missing_rollup_days(conn, name)
        if missing:
            refused[name] = [f"{h}/{d.isoformat()}" for h, d in missing[:10]]
            log.warning("not dropping %s: %d house-days lack sku_day", name, len(missing))
            # Stop here: pieces are dropped oldest first only. `_protected_days` guards
            # the days before the oldest remaining piece, so a hole behind a kept piece
            # would let a later rollup delete that week's `sku_day` rows (P15).
            break
        try:
            with conn.transaction():
                conn.execute(
                    sql.SQL("SET LOCAL lock_timeout = {}").format(sql.Literal(DROP_LOCK_TIMEOUT))
                )
                conn.execute(sql.SQL("DROP TABLE {}").format(sql.Identifier(name)))
        except psycopg.errors.LockNotAvailable:
            # A session holds `sku_hour` (a dump, a transaction left open): the piece
            # stays for the next run, and no newer one goes before it (P15).
            refused[name] = [f"no lock within {DROP_LOCK_TIMEOUT}"]
            log.warning("not dropping %s: no lock within %s", name, DROP_LOCK_TIMEOUT)
            break
        dropped.append(name)
        log.info("dropped hourly partition %s (older than %d days)", name, retention_days)
    return {"dropped": dropped, "refused": refused, "cutoff": cutoff.isoformat()}
