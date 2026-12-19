"""Spec 03 section 6: daily rollup `sku_day`, and the hourly retention guard."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah.analytics import rollup
from fah.db.jobs import job
from fah.db.migrate import migrate

pytestmark = pytest.mark.db


def _hour(conn: psycopg.Connection, ts: datetime, mkt: int | None, qty: int, sold: Any) -> None:
    conn.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
    conn.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
        " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct,"
        " sold_qty, sold_value, expired_qty, cancelled_qty, new_qty)"
        " VALUES (111, 1, %s, 1, %s, %s, %s, %s, 1, 0, 0, 0, 0, %s, %s, %s, %s, %s)",
        (
            ts,
            None if mkt is None else mkt - 1,
            mkt,
            mkt,
            qty,
            sold,
            None if sold is None else sold * 100,
            None if sold is None else 1,
            None if sold is None else 2,
            None if sold is None else 3,
        ),
    )


def utc(d: int, h: int) -> datetime:
    return datetime(2026, 12, d, h, 3, tzinfo=UTC)


def _days(conn: psycopg.Connection) -> list[tuple[Any, ...]]:
    return conn.execute("SELECT * FROM sku_day ORDER BY 1, 2, 3").fetchall()


def test_rollup_day_in_realm_time(db: psycopg.Connection) -> None:
    migrate(db)
    _hour(db, utc(14, 22), 90, 5, None)  # 23:03 Paris on the 14th
    _hour(db, utc(14, 23), 100, 10, None)  # 00:03 Paris on the 15th: first of the day
    _hour(db, utc(15, 10), 103, 20, 4)
    _hour(db, utc(15, 12), None, 0, 5)  # sold out: no price
    _hour(db, utc(15, 15), 104, 31, 0)
    _hour(db, utc(15, 22), 110, 41, 1)  # 23:03 Paris: last of the 15th
    _hour(db, utc(15, 23), 200, 7, 2)  # the 16th in Paris

    n = rollup.rollup_range(db, date(2026, 12, 14), date(2026, 12, 16))
    assert n == 3
    rows = {r[2]: r for r in _days(db)}
    d15 = rows[date(2026, 12, 15)]
    # open, close, low, high, median (103, 104 -> 103.5 -> 104), low_min, avg_qty
    assert d15[3:10] == (100, 110, 100, 110, 104, 99, 20)
    # sold_qty, sold_value, expired, cancelled, new, n_snapshots (4 priced rows of 5),
    # close_min (P10: the last snapshot's lowest price)
    assert d15[10:] == (10, 1000, 4, 8, 12, 4, 109)
    assert rows[date(2026, 12, 14)][3:5] == (90, 90)
    assert rows[date(2026, 12, 14)][10] is None  # no flows yet
    assert rows[date(2026, 12, 16)][7] == 200

    before = _days(db)
    rollup.rollup_range(db, date(2026, 12, 14), date(2026, 12, 16))
    assert _days(db) == before  # a rerun changes nothing

    # a row that disappears from sku_hour disappears from sku_day on the next run
    db.execute("DELETE FROM sku_hour WHERE ts = %s", (utc(15, 23),))
    rollup.rollup_range(db, date(2026, 12, 15), date(2026, 12, 16))
    assert date(2026, 12, 16) not in {r[2] for r in _days(db)}


@pytest.mark.parametrize(
    ("day", "first", "hours"),
    [
        (date(2026, 10, 25), datetime(2026, 10, 24, 22, 3, tzinfo=UTC), 25),  # clocks go back
        (date(2027, 3, 28), datetime(2027, 3, 27, 23, 3, tzinfo=UTC), 23),  # clocks go forward
    ],
)
def test_rollup_on_a_clock_change_day(
    db: psycopg.Connection, day: date, first: datetime, hours: int
) -> None:
    """Spec 03 section 6: "A day is a calendar day in `Europe/Paris`." (P15, area B: no
    test of a rollup on a clock-change day.) Such a day has 25 or 23 hourly rows, from
    00:03 to 23:03 on the realm's clock; the rows an hour before and after belong to the
    neighbouring days."""
    migrate(db)
    _hour(db, first - timedelta(hours=1), 50, 1, 7)  # 23:03 the evening before
    for i in range(hours):
        _hour(db, first + timedelta(hours=i), 100 + i, 10, 1)
    _hour(db, first + timedelta(hours=hours), 500, 1, 9)  # 00:03 the next day
    assert rollup.rollup_range(db, day, day) == 1  # the day alone: its own 25 or 23 hours
    alone = _days(db)
    assert rollup.rollup_range(db, day - timedelta(days=1), day + timedelta(days=1)) == 3
    rows = {r[2]: r for r in _days(db)}
    assert [rows[day]] == alone
    last = 100 + hours - 1
    # open, close, low, high, median (of 100 .. last), low_min, avg_qty
    assert rows[day][3:10] == (100, last, 100, last, (100 + last) // 2, 99, 10)
    # sold_qty, sold_value, expired, cancelled, new, n_snapshots, close_min
    assert rows[day][10:] == (hours, hours * 100, hours, 2 * hours, 3 * hours, hours, last - 1)
    assert (rows[day - timedelta(days=1)][3], rows[day - timedelta(days=1)][10]) == (50, 7)
    assert (rows[day + timedelta(days=1)][3], rows[day + timedelta(days=1)][10]) == (500, 9)


def test_retention_drops_only_rolled_up_partitions(db: psycopg.Connection) -> None:
    migrate(db)
    old = datetime(2026, 8, 10, 12, 3, tzinfo=UTC)
    _hour(db, old, 100, 1, 1)
    db.execute("INSERT INTO snapshot (house_id, kind, ts) VALUES (111, 'auctions', %s)", (old,))
    _hour(db, datetime(2026, 12, 15, 12, 3, tzinfo=UTC), 100, 1, 1)
    now = datetime(2026, 12, 15, 13, tzinfo=UTC)

    res = rollup.apply_hourly_retention(db, 60, now)
    assert res["dropped"] == [] and res["refused"] == {"sku_hour_20260810": ["111/2026-08-10"]}

    rollup.rollup_range(db, date(2026, 8, 10), date(2026, 8, 10))
    res = rollup.apply_hourly_retention(db, 60, now)
    assert res["dropped"] == ["sku_hour_20260810"]
    assert db.execute("SELECT to_regclass('sku_hour_20260810')").fetchone() == (None,)
    # the stored day survives a later rollup over it (its hours are gone)
    rollup.rollup_range(db, date(2026, 8, 1), date(2026, 8, 31))
    assert db.execute("SELECT count(*) FROM sku_day WHERE day = '2026-08-10'").fetchone() == (1,)
    # recent days are still recomputed
    db.execute("UPDATE sku_hour SET mkt_price = 300")
    rollup.rollup_range(db, date(2026, 12, 15), date(2026, 12, 15))
    assert db.execute("SELECT close_mkt FROM sku_day WHERE day = '2026-12-15'").fetchone() == (300,)


def test_retention_job_on_week_pieces(db: psycopg.Connection, tmp_path: Path) -> None:
    """P13 task 4: the daily maintenance on a scratch database drops the week pieces
    wholly older than the retention (and no more), and prunes the normalized archive."""
    from dataclasses import replace

    import polars as pl

    from fah.collector import archive, maintenance
    from fah.config import Settings

    migrate(db)
    start = datetime(2031, 1, 5, 12, 3, tzinfo=UTC)  # a Sunday; 1 January is a Wednesday
    hours = [start + timedelta(hours=12 * k) for k in range(2 * 55)]  # to 1 March
    for ts in hours:
        _hour(db, ts, 100, 1, 1)
    rollup.rollup_range(db, date(2031, 1, 5), date(2031, 3, 1))
    root = archive.archive_root(tmp_path)
    frame = pl.DataFrame({"x": [1]})
    for ts in (hours[0], hours[-1]):
        archive.atomic_write(
            archive.snapshot_path(root, "norm", 111, "auctions", ts),
            lambda p: frame.write_parquet(p),
        )
    now = datetime(2031, 3, 2, 4, 30, tzinfo=UTC)
    settings = replace(
        Settings(), data_dir=tmp_path, hourly_retention_days=30, raw_retention_days=10
    )
    detail = maintenance.run_daily(db, settings, now)

    cutoff = now - timedelta(days=30)  # 30 January 04:30
    dropped = detail["hourly_retention"]["dropped"]
    # pieces from Monday to Monday (the first from the 1st); the one holding the cutoff
    # (27 January on) stays. sku_hour_202612 is the migration's empty current month.
    assert [d for d in dropped if d.startswith("sku_hour_2031")] == [
        "sku_hour_20310101",
        "sku_hour_20310106",
        "sku_hour_20310113",
        "sku_hour_20310120",
    ]
    oldest = db.execute("SELECT min(ts) FROM sku_hour").fetchone()[0]  # type: ignore[index]
    assert oldest >= datetime(2031, 1, 27, tzinfo=UTC)  # the piece holding the cutoff stays
    assert cutoff - oldest < timedelta(days=7)  # at most a week past the retention
    days = db.execute("SELECT count(DISTINCT day) FROM sku_day").fetchone()[0]  # type: ignore[index]
    assert days == 56  # the daily rows of dropped hours stay
    assert detail["prune_norm"]["files"] == 1
    assert [s.ts for s in archive.list_snapshots(root, "norm", 111, "auctions")] == [hours[-1]]


def _processed(conn: psycopg.Connection, ts: datetime) -> None:
    conn.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'commodities', %s, now())",
        (ts,),
    )


def test_hourly_rollup_covers_days_recovered_from_the_archive(db: psycopg.Connection) -> None:
    """P15: after an outage the poller's recovery processes archived snapshots of days
    older than yesterday. The hourly job must roll those days up too, or `sku_day`
    keeps a partial day (or none) that hourly retention later makes permanent."""
    migrate(db)
    for h in (5, 6, 7):  # the 14th, processed live
        _processed(db, utc(14, h))
        _hour(db, utc(14, h), 100, 10, 1)
    assert rollup.run_rollup(db, now=utc(14, 8)) == 1
    assert [(r[2], r[15]) for r in _days(db)] == [(date(2026, 12, 14), 3)]

    # Processing stops; three days later recovery works through the archive.
    for d, h in ((14, 12), (14, 13), (15, 9), (15, 10), (16, 9), (17, 9)):
        _processed(db, utc(d, h))
        _hour(db, utc(d, h), 300, 10, 2)
    rollup.run_rollup(db, now=utc(17, 10))
    got = {r[2]: (r[4], r[10], r[15]) for r in _days(db)}  # close_mkt, sold_qty, n_snapshots
    assert got == {
        date(2026, 12, 14): (300, 7, 5),
        date(2026, 12, 15): (300, 4, 2),
        date(2026, 12, 16): (300, 2, 1),
        date(2026, 12, 17): (300, 2, 1),
    }

    # The next hourly run is back to yesterday and today: nothing older was processed.
    db.execute("DELETE FROM sku_day WHERE day = %s", (date(2026, 12, 14),))
    rollup.run_rollup(db, now=utc(17, 11))
    assert date(2026, 12, 14) not in {r[2] for r in _days(db)}


def test_first_hourly_rollup_does_not_reach_back(db: psycopg.Connection) -> None:
    migrate(db)
    _processed(db, utc(10, 5))
    _hour(db, utc(10, 5), 100, 10, 1)
    rollup.run_rollup(db, now=utc(17, 10))  # no earlier run: yesterday and today only
    assert _days(db) == []


def test_retention_never_drops_a_piece_behind_a_refused_one(db: psycopg.Connection) -> None:
    """P15: dropping a newer piece while an older one is kept left a hole that
    `_protected_days` does not guard; a later rollup deleted that week's `sku_day`."""
    migrate(db)
    older = datetime(2026, 8, 10, 12, 3, tzinfo=UTC)  # piece sku_hour_20260810
    newer = datetime(2026, 8, 18, 12, 3, tzinfo=UTC)  # piece sku_hour_20260817
    for ts in (older, newer):
        _hour(db, ts, 100, 1, 1)
    rollup.rollup_range(db, date(2026, 8, 18), date(2026, 8, 18))  # only the newer one
    res = rollup.apply_hourly_retention(db, 60, datetime(2026, 12, 15, 13, tzinfo=UTC))
    assert res["dropped"] == [] and list(res["refused"]) == ["sku_hour_20260810"]
    assert db.execute("SELECT to_regclass('sku_hour_20260817')").fetchone() != (None,)


def test_a_manual_rollup_does_not_hide_a_recovered_day(db: psycopg.Connection) -> None:
    """P15: `fah rollup` logs under the same job name. The hourly job's look-back must
    start at its own last run, or a ranged rollup run by hand in between hides the day."""
    migrate(db)
    _processed(db, utc(14, 5))
    _hour(db, utc(14, 5), 100, 10, 1)
    rollup.run_rollup(db, now=utc(14, 8))
    _processed(db, utc(14, 12))  # processed late, by recovery
    _hour(db, utc(14, 12), 300, 10, 2)
    with job(db, "rollup") as jr:  # what `fah rollup --from 2026-12-01 --to 2026-12-05` logs
        jr.detail = {"rows": 0, "from": "2026-12-01", "to": "2026-12-05"}
    rollup.run_rollup(db, now=utc(17, 10))
    assert [(r[2], r[10], r[15]) for r in _days(db)] == [(date(2026, 12, 14), 3, 2)]
