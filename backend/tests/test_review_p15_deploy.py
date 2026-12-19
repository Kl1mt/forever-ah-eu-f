"""Regression tests for the deploy and operations findings of the P15 review (area J of
docs/plan/review-P15-session3.md): a failed live restore, a new server, the day files
after a live restore of an older dump, the restore test, `deploy/restore.sh`."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg import conninfo, sql

from fah.analytics import rollup
from fah.collector import maintenance
from fah.config import Secret, Settings
from fah.db import backup
from fah.db.migrate import migrate
from tests.conftest import require_db_url
from tests.synth_house import SkuSpec, seed

REPO = Path(__file__).resolve().parents[2]
needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


@dataclass
class Live:
    """A database of its own that stands for the live one: `settings` names it, so a
    restore into `name` is a live restore."""

    name: str
    url: str
    settings: Settings
    root: Path  # the backup folder

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self.url, autocommit=True)


def _recreate(admin_url: str, name: str, *, create: bool = True) -> None:
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
        if create:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture
def live(tmp_path: Path) -> Iterator[Live]:
    db_url = require_db_url()
    name = f"{conninfo.conninfo_to_dict(db_url)['dbname']}_live"
    admin_url = conninfo.make_conninfo(db_url, dbname="postgres")
    _recreate(admin_url, name)
    url = conninfo.make_conninfo(db_url, dbname=name)
    settings = Settings(database_url=Secret(url), data_dir=tmp_path, hourly_retention_days=60)
    try:
        yield Live(name, url, settings, tmp_path / "backups")
    finally:
        _recreate(admin_url, name, create=False)


SKUS = [SkuSpec(1, 60, 1000.0, sold_per_hour=2), SkuSpec(2, 60, 50.0)]
# The last snapshot of the seeded history and the time of its backup.
LAST = datetime(2031, 2, 16, 3, 3, tzinfo=UTC)
BACKUP_AT = datetime(2031, 2, 16, 4, 0, tzinfo=UTC)


def _seeded(live: Live, hours: int = 3 * 24 + 4) -> Path:
    """Three days of hourly snapshots up to `LAST`, rolled up, and a backup of them.
    Returns the dump."""
    with live.connect() as conn:
        migrate(conn)
        seed(conn, LAST, hours, SKUS)
        rollup.rollup_range(conn, date(2031, 2, 12), date(2031, 2, 16))
        backup.run_backup(conn, live.settings, BACKUP_AT)
    return backup.latest_dump(live.settings)


def _folder(root: Path) -> dict[str, bytes]:
    """Every file of the backup folder with its content, the restore's own note apart."""
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.name != backup.RESTORE_MARK
    }


# ---------------------------------------------------------------- j-3


@pytest.mark.db
def test_j3_no_backup_of_a_database_whose_live_restore_failed(live: Live) -> None:
    """`restore.sh live` starts the worker again after a failed restore. Its first cycle
    found a backup due and wrote one of the half-restored database: the day files of the
    last three days were replaced by what it held, and the rotation removed the dump of
    the same UTC day, the one that had been restored from."""
    dump = _seeded(live)
    day_file = live.root / "hourly" / "sku_hour-2031-02-15.csv.zst"
    good = day_file.read_bytes()
    day_file.write_bytes(b"not a zstd frame" * 10)
    before = _folder(live.root)

    with pytest.raises(backup.BackupError, match=r"sku_hour-2031-02-15\.csv\.zst"):
        backup.restore(live.settings, dump, live.name, replace=True)

    # The restarted worker, two hours after the backup that was restored.
    now = BACKUP_AT + timedelta(hours=2)
    with live.connect() as conn:
        migrate(conn)
        assert backup.backup_due(conn, now, maintenance.daily_slot(now))
        with pytest.raises(backup.BackupError, match="did not end with 'restore OK'"):
            backup.run_backup(conn, live.settings, now)
        row = conn.execute(
            "SELECT status, error FROM job_run WHERE job = 'backup' ORDER BY job_run_id DESC"
        ).fetchone()
    assert row is not None and row[0] == "failed" and backup.RESTORE_MARK in row[1]
    assert _folder(live.root) == before  # nothing replaced, the dump still there
    assert dump.exists()

    # With the day file from the off-site copy the restore is good, and backups go on.
    day_file.write_bytes(good)
    assert backup.restore(live.settings, dump, live.name, replace=True)["ok"]
    assert not (live.root / backup.RESTORE_MARK).exists()
    with live.connect() as conn:
        detail = backup.run_backup(conn, live.settings, now)
    assert detail["counts"]["snapshot"] == 3 * 24 + 4


@pytest.mark.db
def test_j3_a_live_restore_with_a_count_mismatch_holds_the_backup_until_the_user_decides(
    live: Live,
) -> None:
    dump = _seeded(live)
    (live.root / "hourly" / "sku_hour-2031-02-15.csv.zst").unlink()
    result = backup.restore(live.settings, dump, live.name, replace=True)
    assert not result["ok"] and result["backup_held"]
    now = BACKUP_AT + timedelta(hours=2)
    with live.connect() as conn:
        with pytest.raises(backup.BackupError, match="did not end with 'restore OK'"):
            backup.run_backup(conn, live.settings, now)
        assert dump.exists()
        # "The database is right as it is": the user deletes the note.
        (live.root / backup.RESTORE_MARK).unlink()
        assert backup.run_backup(conn, live.settings, now)["dump"].endswith(".dump")


@pytest.mark.db
def test_j3_a_test_restore_never_holds_the_backup(live: Live) -> None:
    dump = _seeded(live)
    (live.root / "hourly" / "sku_hour-2031-02-15.csv.zst").unlink()
    scratch = f"{live.name}_copy"
    try:
        result = backup.restore(live.settings, dump, scratch, replace=True)
        assert not result["ok"] and not result["backup_held"]
        assert not (live.root / backup.RESTORE_MARK).exists()
    finally:
        backup.drop_database(live.settings, scratch)


# ---------------------------------------------------------------- restore.sh (j-3, j-8)


def _restore_sh_layout(tmp_path: Path, run: str) -> tuple[Path, dict[str, str]]:
    """A copy of the layout `deploy/restore.sh` runs in, with a stand-in `docker` that
    logs its arguments and does `run` (shell) for `docker compose ... run`."""
    (tmp_path / "deploy").mkdir()
    shutil.copy(REPO / "deploy" / "restore.sh", tmp_path / "deploy" / "restore.sh")
    dumps = tmp_path / "data" / "backups" / "db"
    dumps.mkdir(parents=True)
    (dumps / "fah-20310220T040000Z.dump").write_bytes(b"")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    calls.write_text("")
    stub = bin_dir / "docker"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$*" >> "{calls}"\n'
        f'case " $* " in *" run "*) {run} ;; esac\n'
        "exit 0\n"
    )
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    return calls, env


@needs_bash
def test_j3_restore_sh_says_that_the_backup_is_held(tmp_path: Path) -> None:
    mark = tmp_path / "data" / "backups" / backup.RESTORE_MARK
    calls, env = _restore_sh_layout(tmp_path, f'echo "{{}}" > "{mark}"; exit 1')
    proc = subprocess.run(  # noqa: S603
        ["bash", str(tmp_path / "deploy" / "restore.sh"), "live", "fah-20310220T040000Z.dump"],  # noqa: S607
        input="restore\n",
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    out = proc.stdout + proc.stderr
    assert proc.returncode == 1
    assert "restore FAILED" in out and "the worker writes no backup" in out
    assert f"rm data/backups/{backup.RESTORE_MARK}" in out
    assert calls.read_text().splitlines()[-1].endswith("up -d")


@needs_bash
def test_j8_restore_sh_cut_off_by_a_signal_does_not_say_restored(tmp_path: Path) -> None:
    """Ctrl-C, or a lost terminal, while the restore runs: the shell is ended by the
    signal, and inside its exit trap `$?` was 0, so the script printed `restored`."""
    calls, env = _restore_sh_layout(tmp_path, "sleep 20")
    proc = subprocess.Popen(  # noqa: S603
        ["bash", str(tmp_path / "deploy" / "restore.sh"), "live", "fah-20310220T040000Z.dump"],  # noqa: S607
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
        start_new_session=True,
    )
    assert proc.stdin is not None
    proc.stdin.write("restore\n")
    proc.stdin.flush()
    deadline = time.monotonic() + 10
    while " run " not in calls.read_text() and time.monotonic() < deadline:
        time.sleep(0.05)
    os.killpg(proc.pid, signal.SIGINT)  # what a terminal sends on Ctrl-C
    out, _ = proc.communicate(timeout=30)
    assert "restored; check:" not in out
    assert "restore FAILED" in out
    assert proc.returncode != 0
    assert calls.read_text().splitlines()[-1].endswith("up -d")
