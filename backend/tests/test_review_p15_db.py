"""Regression tests for the database findings of the P15 review (area C of
docs/plan/review-P15.md): backup and restore, hourly retention, migrations."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import conninfo

from fah.analytics import rollup
from fah.config import Secret, Settings
from fah.db import backup
from fah.db.migrate import migrate
from tests.synth_house import SkuSpec, seed

REPO = Path(__file__).resolve().parents[2]


def _scratch(db_url: str) -> str:
    """A scratch database name of this test database alone (two test runs on one
    server use different test databases)."""
    return f"{conninfo.conninfo_to_dict(db_url)['dbname']}_p15_restore"


def _one(conn: psycopg.Connection, query: str) -> object:
    row = conn.execute(query).fetchone()
    assert row is not None
    return row[0]


def _mismatch(result: dict[str, Any]) -> dict[str, Any]:
    return {t: c for t, c in result["counts"].items() if c["expected"] != c["restored"]}


# ---------------------------------------------------------------- C-4


@pytest.mark.db
def test_restore_skips_hourly_files_older_than_the_oldest_piece(
    db: psycopg.Connection, db_url: str, tmp_path: Path
) -> None:
    """Hourly files stay 8 days past the retention, the pieces do not: from the first
    retention drop on, restore loaded files of dropped pieces, so `sku_hour` came out
    larger than the backup said and every restore reported FAILED."""
    migrate(db)
    # Hourly snapshots from Monday 6 January 2031 00:03 to 20 February 03:03.
    end = datetime(2031, 2, 20, 3, 3, tzinfo=UTC)
    seed(db, end, 45 * 24 + 4, [SkuSpec(1, 60, 1000.0, sold_per_hour=2)])
    rollup.rollup_range(db, date(2031, 1, 5), date(2031, 2, 20))
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path, hourly_retention_days=30)
    now = datetime(2031, 2, 20, 4, 0, tzinfo=UTC)
    backup.run_backup(db, settings, now)

    # The daily maintenance drops the pieces wholly older than 21 January 04:00 ...
    res = rollup.apply_hourly_retention(db, 30, now)
    assert {"sku_hour_20310106", "sku_hour_20310113"} <= set(res["dropped"])
    assert _one(db, "SELECT min(ts) FROM sku_hour") == datetime(2031, 1, 20, 0, 3, tzinfo=UTC)
    # ... and the next backup keeps the files from 13 January on (20 February less 38 days).
    backup.run_backup(db, settings, now + timedelta(minutes=5))
    hourly = sorted(p.name for p in (tmp_path / "backups" / "hourly").iterdir())
    assert hourly[0] == "sku_hour-2031-01-13.csv.zst"

    n_hour = _one(db, "SELECT count(*) FROM sku_hour")
    scratch = _scratch(db_url)
    try:
        result = backup.restore(settings, backup.latest_dump(settings), scratch, replace=True)
        assert result["ok"], _mismatch(result)
        assert result["hourly_rows"] == n_hour
        assert result["hourly_files"] == 32  # 20 January to 20 February
        assert result["hourly_skipped"] == 7  # 13 to 19 January: a dropped piece
        with psycopg.connect(conninfo.make_conninfo(db_url, dbname=scratch)) as other:
            # the dropped piece is not made again
            assert _one(other, "SELECT to_regclass('sku_hour_20310113')") is None
            assert _one(other, "SELECT min(ts) FROM sku_hour") == _one(
                db, "SELECT min(ts) FROM sku_hour"
            )
            # sku_day keeps the days whose hours are gone
            assert _one(other, "SELECT min(day) FROM sku_day") == date(2031, 1, 6)
    finally:
        backup.drop_database(settings, scratch)


# ---------------------------------------------------------------- C-3

_MD5_HOUR = "SELECT md5(string_agg(t::text, '|' ORDER BY house_id, sku_id, ts)) FROM sku_hour t"
_MD5_DAY = "SELECT md5(string_agg(t::text, '|' ORDER BY house_id, sku_id, day)) FROM sku_day t"
_ORPHANS = (
    "SELECT count(*) FROM sku_hour h WHERE NOT EXISTS"
    " (SELECT 1 FROM snapshot s WHERE s.snapshot_id = h.snapshot_id)"
)


@pytest.mark.db
def test_restoring_an_older_dump_loads_nothing_newer_than_it(
    db: psycopg.Connection, db_url: str, tmp_path: Path
) -> None:
    """The day files are rewritten by every backup. Restoring a dump that is not the
    newest loaded all of them: `sku_hour` and `sku_day` ran past the dump's `snapshot`
    table, with snapshot ids the restored sequence hands out again."""
    migrate(db)
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path, hourly_retention_days=30)
    skus = [SkuSpec(1, 60, 1000.0, sold_per_hour=2), SkuSpec(2, 60, 50.0)]
    # Hourly snapshots from 10 February 2031 00:03 to the 16th 03:03, then the first dump.
    last_a = datetime(2031, 2, 16, 3, 3, tzinfo=UTC)
    seed(db, last_a, 6 * 24 + 4, skus)
    rollup.rollup_range(db, date(2031, 2, 9), date(2031, 2, 16))
    backup.run_backup(db, settings, datetime(2031, 2, 16, 4, 0, tzinfo=UTC))
    dump_a = backup.latest_dump(settings)
    then = (_one(db, _MD5_HOUR), _one(db, _MD5_DAY), _one(db, "SELECT count(*) FROM sku_day"))

    # Two more days, with a sku first seen after the first dump, and the second dump.
    seed(db, datetime(2031, 2, 18, 3, 3, tzinfo=UTC), 48, [*skus, SkuSpec(3, 60, 7.0)])
    rollup.rollup_range(db, date(2031, 2, 15), date(2031, 2, 18))
    # A value no rollup would write: the newest dump's restore must bring it back as it is.
    db.execute("UPDATE sku_day SET close_mkt = 1 WHERE day = '2031-02-18' AND sku_id = 1")
    backup.run_backup(db, settings, datetime(2031, 2, 18, 4, 0, tzinfo=UTC))
    assert backup.latest_dump(settings) != dump_a

    scratch = _scratch(db_url)
    try:
        result = backup.restore(settings, dump_a, scratch, replace=True)
        with psycopg.connect(conninfo.make_conninfo(db_url, dbname=scratch)) as other:
            assert _one(other, "SELECT max(ts) FROM snapshot") == last_a
            assert _one(other, "SELECT max(ts) FROM sku_hour") == last_a
            assert _one(other, _ORPHANS) == 0
            # realm days after the dump's last snapshot are not loaded, and the last two
            # days hold what their hours up to that snapshot give: the state of the dump
            assert _one(other, "SELECT max(day) FROM sku_day") == date(2031, 2, 16)
            assert _one(other, "SELECT count(*) FROM sku_day WHERE sku_id = 3") == 0
            now = (
                _one(other, _MD5_HOUR),
                _one(other, _MD5_DAY),
                _one(other, "SELECT count(*) FROM sku_day"),
            )
            assert now == then
        assert result["ok"], _mismatch(result)
        assert result["after_dump_files"] == 4  # hourly 17 and 18, daily 17 and 18 February
        assert result["after_dump_rows"] == 20 * 3  # the 16th from 04:03 on, three skus

        # The newest dump: every file, no row cut, no rollup.
        result = backup.restore(settings, backup.latest_dump(settings), scratch, replace=True)
        assert result["ok"], _mismatch(result)
        assert (result["after_dump_files"], result["after_dump_rows"]) == (0, 0)
        with psycopg.connect(conninfo.make_conninfo(db_url, dbname=scratch)) as other:
            assert _one(other, _MD5_HOUR) == _one(db, _MD5_HOUR)
            assert _one(other, _MD5_DAY) == _one(db, _MD5_DAY)
    finally:
        backup.drop_database(settings, scratch)


# ---------------------------------------------------------------- C-5


@pytest.mark.db
def test_a_backup_that_fails_after_the_dump_leaves_the_last_good_one_as_latest(
    db: psycopg.Connection, db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dump was renamed into place before the day files and the side file were
    written: a failure in between left a dump without counts as `latest`."""
    migrate(db)
    seed(db, datetime(2031, 2, 16, 3, 3, tzinfo=UTC), 30, [SkuSpec(1, 60, 1000.0)])
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path)
    now = datetime(2031, 2, 16, 4, 0, tzinfo=UTC)
    backup.run_backup(db, settings, now)
    good = backup.latest_dump(settings)

    def full_disk(*args: object) -> dict[str, int]:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup, "_write_days", full_disk)
    with pytest.raises(OSError, match="No space left"):
        backup.run_backup(db, settings, now + timedelta(days=1))
    db_dir = tmp_path / "backups" / "db"
    assert sorted(p.name for p in db_dir.iterdir()) == [good.name, good.with_suffix(".json").name]
    assert backup.latest_dump(settings) == good
    rows = db.execute("SELECT status FROM job_run WHERE job = 'backup' ORDER BY 1").fetchall()
    assert rows == [("failed",), ("ok",)]


# ---------------------------------------------------------------- C-9


@pytest.mark.db
def test_restore_reads_the_whole_dump_before_it_drops_the_target(
    db: psycopg.Connection, db_url: str, tmp_path: Path
) -> None:
    """`--replace` dropped the target first: a dump cut short left an empty database."""
    migrate(db)
    seed(db, datetime(2031, 2, 16, 3, 3, tzinfo=UTC), 30, [SkuSpec(1, 60, 1000.0)])
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path)
    backup.run_backup(db, settings, datetime(2031, 2, 16, 4, 0, tzinfo=UTC))
    dump = backup.latest_dump(settings)
    scratch = _scratch(db_url)
    scratch_url = conninfo.make_conninfo(db_url, dbname=scratch)
    try:
        assert backup.restore(settings, dump, scratch, replace=True)["ok"]
        with psycopg.connect(scratch_url, autocommit=True) as other:
            other.execute("CREATE TABLE still_here (x INT)")
        # Cut in the data behind the table of contents: `pg_restore --list` still reads it.
        dump.write_bytes(dump.read_bytes()[:-100])
        with pytest.raises(backup.BackupError, match="pg_restore exited"):
            backup.restore(settings, dump, scratch, replace=True)
        with psycopg.connect(scratch_url) as other:
            assert _one(other, "SELECT to_regclass('still_here')") == "still_here"
            assert _one(other, "SELECT count(*) FROM snapshot") == 30
        # a dump that is not there creates nothing either
        with pytest.raises(backup.BackupError, match="pg_restore exited"):
            backup.restore(settings, tmp_path / "none.dump", f"{scratch}_2")
        made = db.execute("SELECT 1 FROM pg_database WHERE datname = %s", (f"{scratch}_2",))
        assert made.fetchone() is None
    finally:
        backup.drop_database(settings, scratch)
        backup.drop_database(settings, f"{scratch}_2")


def _run_restore_sh(tmp_path: Path, restore_exit: int) -> tuple[int, str, list[str]]:
    """Run `deploy/restore.sh live` in a copy of the layout with a stand-in `docker`
    that logs its arguments and exits `restore_exit` for `docker compose ... run`."""
    (tmp_path / "deploy").mkdir()
    shutil.copy(REPO / "deploy" / "restore.sh", tmp_path / "deploy" / "restore.sh")
    dumps = tmp_path / "data" / "backups" / "db"
    dumps.mkdir(parents=True)
    (dumps / "fah-20310220T040000Z.dump").write_bytes(b"")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    stub = bin_dir / "docker"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$*" >> "{calls}"\n'
        f'case " $* " in *" run "*) exit {restore_exit} ;; esac\n'
        "exit 0\n"
    )
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    proc = subprocess.run(  # noqa: S603
        ["bash", str(tmp_path / "deploy" / "restore.sh"), "live", "fah-20310220T040000Z.dump"],  # noqa: S607
        input="restore\n",
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout + proc.stderr, calls.read_text().splitlines()


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_restore_sh_starts_the_services_again_after_a_failed_restore(tmp_path: Path) -> None:
    """`set -e` ended the script at the failed restore: worker and api stayed stopped."""
    code, out, calls = _run_restore_sh(tmp_path, restore_exit=1)
    assert [c.split("docker-compose.yml ")[1].split(" ")[0] for c in calls] == ["stop", "run", "up"]
    assert calls[-1].endswith("up -d")
    assert code == 1
    assert "FAILED" in out and "restored; check:" not in out


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_restore_sh_after_a_good_restore(tmp_path: Path) -> None:
    code, out, calls = _run_restore_sh(tmp_path, restore_exit=0)
    assert [c.split("docker-compose.yml ")[1].split(" ")[0] for c in calls] == ["stop", "run", "up"]
    assert "fah restore /data/backups/db/fah-20310220T040000Z.dump --into fah --replace" in calls[1]
    assert code == 0
    assert "restored; check:" in out and "FAILED" not in out


# ---------------------------------------------------------------- C-7


class _Spy:
    """Passes `execute` through and keeps the statements."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self.conn = conn
        self.statements: list[Any] = []

    def execute(self, query: Any, params: Any = None) -> Any:
        self.statements.append(query)
        return self.conn.execute(query, params)


def _rows_read(plan: dict[str, Any], table: str) -> int:
    """Rows the plan's scans read from `table` (`EXPLAIN (ANALYZE, FORMAT JSON)`)."""
    own = 0
    if plan.get("Relation Name") == table:
        per_loop = plan["Actual Rows"] + plan.get("Rows Removed by Filter", 0)
        own = int(per_loop * plan["Actual Loops"])
    return own + sum(_rows_read(child, table) for child in plan.get("Plans", []))


@pytest.mark.db
def test_the_retention_guard_does_not_read_all_of_sku_day(db: psycopg.Connection) -> None:
    """The guard looked `sku_day` up for every hourly row of the piece; at production
    size the planner hashed all of `sku_day` for it (0.9 s at 6 M rows, growing for ever)."""
    migrate(db)
    db.execute("SELECT ensure_sku_hour_partition('2026-08-10 12:03+00')")
    db.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, qty, n_auctions, n_bid_only,"
        " qty_5pct, qty_10pct, qty_25pct)"
        " SELECT h, s, timestamptz '2026-08-10 00:03+00' + make_interval(hours => t), 1,"
        " 1, 1, 0, 0, 0, 0"
        " FROM unnest(ARRAY[111, 114]) h, generate_series(1, 20) s, generate_series(0, 167) t"
    )
    # 300 days of sku_day, 1,000 rows a day; house 114 lacks 12 August
    db.execute(
        "INSERT INTO sku_day (house_id, sku_id, day, n_snapshots)"
        " SELECT h, s, date '2026-01-01' + d, 1"
        " FROM unnest(ARRAY[111, 114]) h, generate_series(1, 500) s, generate_series(0, 299) d"
        " WHERE NOT (h = 114 AND date '2026-01-01' + d = date '2026-08-12')"
    )
    db.execute("ANALYZE")
    spy = _Spy(db)
    missing = rollup.missing_rollup_days(spy, "sku_hour_20260810")  # type: ignore[arg-type]
    assert missing == [(114, date(2026, 8, 12))]
    (query,) = spy.statements
    plan = db.execute(psycopg.sql.SQL("EXPLAIN (ANALYZE, FORMAT JSON) ") + query).fetchone()
    assert plan is not None
    # 2 houses x 8 realm days in the piece: one index probe each, not 299,500 rows
    assert _rows_read(plan[0][0]["Plan"], "sku_day") <= 16


# ---------------------------------------------------------------- C-11


@pytest.mark.db
def test_retention_does_not_wait_without_limit_for_the_lock_to_drop_a_piece(
    db: psycopg.Connection, db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`DROP TABLE` of a piece needs an exclusive lock on `sku_hour`. Behind a session
    that keeps a transaction open it waited for ever, and every reader behind it."""
    migrate(db)
    db.execute("SELECT ensure_sku_hour_partition('2026-08-10 12:03+00')")
    db.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, qty, n_auctions, n_bid_only,"
        " qty_5pct, qty_10pct, qty_25pct)"
        " VALUES (111, 1, '2026-08-10 12:03+00', 1, 1, 1, 0, 0, 0, 0)"
    )
    rollup.rollup_range(db, date(2026, 8, 10), date(2026, 8, 10))
    now = datetime(2026, 12, 15, 13, tzinfo=UTC)
    monkeypatch.setattr(rollup, "DROP_LOCK_TIMEOUT", "300ms", raising=False)
    results: list[dict[str, Any]] = []
    with psycopg.connect(db_url) as reader:  # a transaction that stays open
        reader.execute("SELECT count(*) FROM sku_hour")
        run = threading.Thread(
            target=lambda: results.append(rollup.apply_hourly_retention(db, 60, now))
        )
        run.start()
        run.join(10)
        waited = run.is_alive()
        reader.rollback()
        run.join(30)
    assert not waited
    assert results[0]["dropped"] == []
    assert results[0]["refused"] == {"sku_hour_20260810": ["no lock within 300ms"]}
    # the piece is still there and goes with the next run
    assert rollup.apply_hourly_retention(db, 60, now)["dropped"] == ["sku_hour_20260810"]


# ---------------------------------------------------------------- to check: day files


@pytest.mark.db
def test_a_day_file_that_cannot_be_read_ends_the_restore_with_its_name(
    db: psycopg.Connection, db_url: str, tmp_path: Path
) -> None:
    """A damaged day file ended `fah restore` in a traceback of the zstd library."""
    migrate(db)
    seed(db, datetime(2031, 2, 16, 3, 3, tzinfo=UTC), 30, [SkuSpec(1, 60, 1000.0)])
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path)
    backup.run_backup(db, settings, datetime(2031, 2, 16, 4, 0, tzinfo=UTC))
    bad = tmp_path / "backups" / "hourly" / "sku_hour-2031-02-15.csv.zst"
    bad.write_bytes(b"not a zstd frame" * 10)
    scratch = _scratch(db_url)
    try:
        with pytest.raises(backup.BackupError, match=r"sku_hour-2031-02-15\.csv\.zst"):
            backup.restore(settings, backup.latest_dump(settings), scratch, replace=True)
    finally:
        backup.drop_database(settings, scratch)


@pytest.mark.db
def test_backup_removes_the_unfinished_files_of_a_run_that_was_killed(
    db: psycopg.Connection, db_url: str, tmp_path: Path
) -> None:
    """A run killed on the way (out of memory, a reboot) leaves `fah-<stamp>.dump.tmp`,
    and every run has its own stamp, so nothing ever removed it; the `.part` file of
    a day that ended since is not written again either."""
    migrate(db)
    settings = Settings(database_url=Secret(db_url), data_dir=tmp_path)
    db_dir, hourly = tmp_path / "backups" / "db", tmp_path / "backups" / "hourly"
    for folder in (db_dir, hourly):
        folder.mkdir(parents=True)
    old = [
        db_dir / "fah-20310214T040000Z.dump.tmp",
        hourly / "sku_hour-2031-02-14.part.csv.zst.tmp",
    ]
    fresh = db_dir / "fah-20310216T035500Z.dump.tmp"  # another run, at work now
    for path in (*old, fresh):
        path.write_bytes(b"x")
    two_days_ago = datetime.now(UTC).timestamp() - 2 * 86400
    for path in old:
        os.utime(path, (two_days_ago, two_days_ago))
    backup.run_backup(db, settings, datetime(2031, 2, 16, 4, 0, tzinfo=UTC))
    assert [path.exists() for path in old] == [False, False]
    assert fresh.exists()
