"""Backups and restore (spec 10 section 4): rotation, hourly files, a full round trip."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from fah.analytics import rollup
from fah.config import Secret, Settings
from fah.db import backup
from fah.db.backup import HourlyPlan, day_plan, hourly_plan, rotate
from fah.db.migrate import migrate
from tests.synth_house import SkuSpec, seed


def at(d: date, h: int = 4) -> datetime:
    return datetime(d.year, d.month, d.day, h, tzinfo=UTC)


# ---------------------------------------------------------------- rotation


def test_rotation_keeps_seven_daily_and_four_weekly() -> None:
    # Daily dumps from Mon 2026-10-05 to Thu 2026-12-17 (74 days).
    start = date(2026, 10, 5)
    stamps = [at(start + timedelta(days=i)) for i in range(74)]
    keep = rotate(stamps)
    days = sorted(s.date() for s in keep)
    # The 7 newest: 11 to 17 December. Then the newest of each of the four ISO weeks
    # before: week 50 (7 to 13 Dec) has 10 Dec left, week 49 6 Dec, 48 29 Nov, 47 22 Nov.
    assert days == [
        date(2026, 11, 22),
        date(2026, 11, 29),
        date(2026, 12, 6),
        date(2026, 12, 10),
        *[date(2026, 12, d) for d in range(11, 18)],
    ]


def test_rotation_is_count_based_after_a_pause() -> None:
    # Backups stopped for three months: the first new one does not sweep the old ones.
    old = [at(date(2026, 9, d)) for d in range(1, 11)]
    keep = rotate([*old, at(date(2026, 12, 17))])
    # The 7 newest days (17 Dec, 10 to 5 Sep), then week 36 (31 Aug to 6 Sep) is the
    # only older week, its newest left is 4 Sep.
    assert sorted(s.date() for s in keep) == [
        *[date(2026, 9, d) for d in range(4, 11)],
        date(2026, 12, 17),
    ]


def test_rotation_newest_of_a_day_wins() -> None:
    a = datetime(2026, 12, 17, 4, tzinfo=UTC)
    b = datetime(2026, 12, 17, 9, tzinfo=UTC)
    assert rotate([a, b]) == {b}


# ---------------------------------------------------------------- hourly files


def test_hourly_plan_writes_missing_and_recent_days_once() -> None:
    today = date(2026, 12, 17)
    days = [date(2026, 12, d) for d in range(10, 18)]
    files = [f"sku_hour-2026-12-{d}.csv.zst" for d in range(10, 16)]
    files += ["sku_hour-2026-12-16.part.csv.zst", "notes.txt"]
    plan = hourly_plan(days, files, today, retention_days=60)
    # 10..13 exist and are older than 3 days: kept as they are; 14 and 15 rewritten
    # (last three days), 16 written in full, its partial file deleted; 17 partial.
    assert plan == HourlyPlan(
        write_full=[date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)],
        write_part=today,
        delete=["sku_hour-2026-12-16.part.csv.zst"],
    )


def test_hourly_plan_deletes_past_retention_plus_a_week_and_the_oldest_partition() -> None:
    today = date(2026, 12, 17)
    # retention 60 days: files before 2026-10-10 (60 + 8 days back) go ...
    files = ["sku_hour-2026-10-09.csv.zst", "sku_hour-2026-10-10.csv.zst"]
    plan = hourly_plan([], files, today, retention_days=60)
    assert plan.delete == ["sku_hour-2026-10-09.csv.zst"]
    # An empty database (no data days) writes nothing and deletes nothing else.
    assert plan.write_full == [] and plan.write_part is None
    # ... unless a partition still holds them (a monthly one from before week pieces)
    plan = hourly_plan([], files, today, 60, oldest_partition=date(2026, 10, 1))
    assert plan.delete == []


def test_daily_files_are_never_deleted() -> None:
    today = date(2027, 12, 17)
    files = ["sku_day-2026-12-15.csv.zst", "sku_day-2027-12-16.part.csv.zst"]
    files += ["sku_hour-2026-12-15.csv.zst"]  # another table's file is left alone
    plan = day_plan("sku_day", [date(2026, 12, 15), date(2027, 12, 16)], files, today, None)
    assert plan == HourlyPlan(
        write_full=[date(2027, 12, 16)],
        write_part=None,
        delete=["sku_day-2027-12-16.part.csv.zst"],
    )


def test_hourly_plan_rewrite_from() -> None:
    today = date(2026, 12, 17)
    days = [date(2026, 12, d) for d in range(10, 17)]
    files = [f"sku_hour-2026-12-{d}.csv.zst" for d in range(10, 17)]
    plan = hourly_plan(days, files, today, 60, rewrite_from=date(2026, 12, 12))
    assert plan.write_full == [date(2026, 12, d) for d in range(12, 17)]


def test_pg_env_keeps_the_password_out_of_arguments() -> None:
    env = backup.pg_env("postgresql://fah:s3cret@db:5432/fah")
    assert env["PGPASSWORD"] == "s3cret"
    assert (env["PGHOST"], env["PGPORT"], env["PGUSER"], env["PGDATABASE"]) == (
        "db",
        "5432",
        "fah",
        "fah",
    )


# ---------------------------------------------------------------- round trip


def _scratch(db_url: str) -> str:
    """The scratch database of this test database alone."""
    return f"{psycopg.conninfo.conninfo_to_dict(db_url)['dbname']}_restore_test"


def test_the_scratch_database_is_named_after_the_test_database() -> None:
    """Two test runs on one server (two working copies, each with its own test
    database) both restored into `fah_restore_test`: one dropped the other's copy."""
    a = _scratch("postgresql://postgres@127.0.0.1:54329/fah_fix_a")
    b = _scratch("postgresql://postgres@127.0.0.1:54329/fah_fix_b")
    assert a == "fah_fix_a_restore_test" and b != a


@pytest.mark.db
def test_backup_and_restore_round_trip(db: psycopg.Connection, db_url: str, tmp_path: Path) -> None:
    migrate(db)
    end = datetime(2026, 12, 17, 3, 3, tzinfo=UTC)
    seed(db, end, 60, [SkuSpec(1, 3, 1000.0, sold_per_hour=2), SkuSpec(2, 3, 50.0)])
    db.execute("INSERT INTO book_level VALUES (111, 'commodities', 1, 990, 5, 1)")
    db.execute(
        "INSERT INTO app_user (username, password_hash, is_admin) VALUES ('bob', 'x', false)"
    )
    db.execute(
        "INSERT INTO trade (user_id, ts, house_id, sku_id, side, qty, unit_price, total)"
        " VALUES (1, now(), 111, 1, 'buy', 1, 5, 5);"
        "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include, state)"
        " VALUES ('Player-1-0000000A', 1, 'Testalda Beispiel', 'Alliance', 111, true, '{}');"
        "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, payload)"
        " VALUES (1, 'AAAA0001-1-1', 'Player-1-0000000A', now(), 'letter', '{\"count\": 5}');"
        "INSERT INTO addon_trade (trade_id, user_id, record_id, booking)"
        " VALUES (1, 1, 'AAAA0001-1-1', 1)"
    )
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path, hourly_retention_days=60)
    now = datetime(2026, 12, 17, 4, 0, tzinfo=UTC)

    detail = backup.run_backup(db, settings, now)

    hourly = tmp_path / "backups" / "hourly"
    names = sorted(p.name for p in hourly.iterdir())
    assert names == [
        "sku_hour-2026-12-14.csv.zst",
        "sku_hour-2026-12-15.csv.zst",
        "sku_hour-2026-12-16.csv.zst",
        "sku_hour-2026-12-17.part.csv.zst",
    ]
    n_hour = db.execute("SELECT count(*) FROM sku_hour").fetchone()[0]  # type: ignore[index]
    assert sum(detail["hourly_written"].values()) == n_hour
    assert detail["counts"]["sku_hour"] == n_hour
    addon = ("addon_character", "addon_record", "addon_trade")  # P18
    assert [detail["counts"][t] for t in addon] == [1, 1, 1]
    # sku_day: realm days 14 to 17 December; 04:00 UTC is 05:00 on the 17th in Paris
    rollup.rollup_range(db, date(2026, 12, 14), date(2026, 12, 17))
    detail = backup.run_backup(db, settings, now + timedelta(minutes=5))
    daily = sorted(p.name for p in (tmp_path / "backups" / "daily").iterdir())
    assert daily == [
        "sku_day-2026-12-14.csv.zst",
        "sku_day-2026-12-15.csv.zst",
        "sku_day-2026-12-16.csv.zst",
        "sku_day-2026-12-17.part.csv.zst",
    ]
    n_day = db.execute("SELECT count(*) FROM sku_day").fetchone()[0]  # type: ignore[index]
    assert n_day > 0 and sum(detail["daily_written"].values()) == n_day
    status = db.execute("SELECT status FROM job_run WHERE job = 'backup'").fetchone()
    assert status == ("ok",)

    dump = backup.latest_dump(settings)
    scratch = _scratch(db_url)
    try:
        result = backup.restore(settings, dump, scratch, replace=True)
        assert result["ok"], result["counts"]
        assert result["hourly_rows"] == n_hour and result["daily_rows"] == n_day
        scratch_url = psycopg.conninfo.make_conninfo(db_url, dbname=scratch)
        q = "SELECT md5(string_agg(t::text, '|' ORDER BY house_id, sku_id, ts)) FROM sku_hour t"
        qd = "SELECT md5(string_agg(t::text, '|' ORDER BY house_id, sku_id, day)) FROM sku_day t"
        with psycopg.connect(scratch_url) as other:
            assert other.execute(q).fetchone() == db.execute(q).fetchone()
            assert other.execute(qd).fetchone() == db.execute(qd).fetchone()
            for t in addon:
                q = f"SELECT * FROM {t}"  # noqa: S608
                assert other.execute(q).fetchall() == db.execute(q).fetchall()
            # book_level keeps its table but not its rows
            assert other.execute("SELECT count(*) FROM book_level").fetchone() == (0,)
            assert other.execute(
                "SELECT username FROM app_user WHERE username = 'bob'"
            ).fetchone() == ("bob",)
            # the restored database is current: migrate applies nothing
            assert migrate(other) == []
        # an existing target is refused without replace
        with pytest.raises(backup.BackupError, match="exists"):
            backup.restore(settings, dump, scratch)
    finally:
        backup.drop_database(settings, scratch)


@pytest.mark.db
def test_backup_due_retries_hourly_after_a_failure(db: psycopg.Connection) -> None:
    migrate(db)
    slot = datetime(2026, 12, 17, 4, 0, tzinfo=UTC)
    assert backup.backup_due(db, slot + timedelta(minutes=5), slot)
    db.execute(
        "INSERT INTO job_run (job, started_at, status) VALUES ('backup', %s, 'failed')",
        (slot + timedelta(minutes=5),),
    )
    assert not backup.backup_due(db, slot + timedelta(minutes=30), slot)
    assert backup.backup_due(db, slot + timedelta(minutes=66), slot)
    db.execute(
        "INSERT INTO job_run (job, started_at, status) VALUES ('backup', %s, 'ok')",
        (slot + timedelta(minutes=70),),
    )
    assert not backup.backup_due(db, slot + timedelta(hours=5), slot)


@pytest.mark.db
def test_backup_failure_leaves_no_partial_file(
    db: psycopg.Connection, db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrate(db)
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path)
    monkeypatch.setattr(backup, "_tool", lambda name: "/bin/false")
    with pytest.raises(backup.BackupError, match="exited 1"):
        backup.run_backup(db, settings)
    assert list((tmp_path / "backups" / "db").iterdir()) == []
    row = db.execute("SELECT status, error FROM job_run WHERE job = 'backup'").fetchone()
    assert row is not None and row[0] == "failed" and "exited 1" in row[1]
