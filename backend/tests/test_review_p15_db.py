"""Regression tests for the database findings of the P15 review (area C of
docs/plan/review-P15.md): backup and restore, hourly retention, migrations."""

from __future__ import annotations

import os
import shutil
import subprocess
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
