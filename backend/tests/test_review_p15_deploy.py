"""Regression tests for the deploy and operations findings of the P15 review (area J of
docs/plan/review-P15-session3.md): a failed live restore, a new server, the day files
after a live restore of an older dump, the restore test, `deploy/restore.sh`."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from collections import namedtuple
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from psycopg import conninfo, sql

from fah import cli
from fah.analytics import rollup
from fah.blizzard.client import RESPONSE_DEADLINE_SECONDS, BlizzardClient, BlizzardError
from fah.collector import archive, maintenance
from fah.config import Secret, Settings
from fah.db import backup
from fah.db.migrate import migrate
from fah.metadata import wowhead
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


# ---------------------------------------------------------------- to check: a cut day file


@pytest.mark.db
def test_a_day_file_cut_short_ends_the_restore_with_its_name(live: Live) -> None:
    """A day file cut short (a copy that broke off) is not an error for the zstd stream
    reader: it hands back what it could decode and then just ends. The restore loaded the
    rows it got, and only the count check noticed, without naming a file."""
    dump = _seeded(live)
    day_file = live.root / "hourly" / "sku_hour-2031-02-15.csv.zst"
    whole = day_file.read_bytes()
    scratch = f"{live.name}_copy"
    try:
        for keep in (len(whole) // 2, 10, 0):
            day_file.write_bytes(whole[:keep])
            with pytest.raises(
                backup.BackupError, match=r"sku_hour-2031-02-15\.csv\.zst cannot be loaded.*cut"
            ):
                backup.restore(live.settings, dump, scratch, replace=True)
        day_file.write_bytes(whole)
        assert backup.restore(live.settings, dump, scratch, replace=True)["ok"]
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


# ---------------------------------------------------------------- j-5


@pytest.mark.db
def test_j5_a_new_database_does_not_back_up_over_the_backups_of_another(live: Live) -> None:
    """ "Disaster, new VPS" as it was written: bootstrap starts the stack, the off-site
    backups are copied in, then the restore. In between, the worker's first cycle wrote a
    backup of the new, nearly empty database: the rotation removed the newest real dump
    (same UTC day), and `latest` then named the empty one."""
    dump = _seeded(live)  # the old server; data/backups/ is the copy brought to the new one
    before = _folder(live.root)
    admin_url = conninfo.make_conninfo(live.url, dbname="postgres")
    _recreate(admin_url, live.name)  # the new server's database

    now = BACKUP_AT + timedelta(hours=2)
    with live.connect() as conn:
        migrate(conn)  # the worker's start
        seed(conn, now, 1, SKUS)  # its first poll
        assert backup.backup_due(conn, now, maintenance.daily_slot(now))
        with pytest.raises(backup.BackupError, match="backups of another database"):
            backup.run_backup(conn, live.settings, now)
    assert _folder(live.root) == before and dump.exists()

    # After the restore the database is the one the backups are of.
    assert backup.restore(live.settings, dump, live.name, replace=True)["ok"]
    with live.connect() as conn:
        detail = backup.run_backup(conn, live.settings, now)
    assert detail["counts"]["snapshot"] == 3 * 24 + 4
    assert not dump.exists()  # the same UTC day: the new dump of the same database replaces it


@pytest.mark.db
def test_j5_side_files_without_the_set_up_time_decide_nothing(live: Live) -> None:
    """Backups written before this check have no `born`: they are not taken for
    another database's."""
    dump = _seeded(live)
    side = dump.with_suffix(".json")
    side.write_text(side.read_text().replace('"born"', '"was_born"'))
    with live.connect() as conn:
        backup.run_backup(conn, live.settings, BACKUP_AT + timedelta(days=1))


# ---------------------------------------------------------------- j-4


def _exists(live: Live, name: str) -> bool:
    with live.connect() as conn:
        row = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
    return row is not None


def _fah_restore(live: Live, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    """`fah restore latest ...` with the settings of the `live` database."""
    monkeypatch.setattr(cli, "load_settings", lambda: live.settings)
    return cli.main(["restore", "latest", *args])


@pytest.mark.db
def test_j4_a_test_restore_that_fails_drops_its_copy(
    live: Live, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """`restore.sh test` ends with `--drop-after`, which ran only after a restore that
    returned. When a day file could not be loaded the copy stayed, as large as the live
    database and on the same disk, and nothing said so."""
    _seeded(live)
    (live.root / "hourly" / "sku_hour-2031-02-15.csv.zst").write_bytes(b"not a zstd frame" * 10)
    scratch = f"{live.name}_copy"
    try:
        code = _fah_restore(
            live, monkeypatch, "--into", scratch, "--replace", "--migrate", "--drop-after"
        )
        err = capsys.readouterr().err
        assert code == 1 and "restore failed: day file sku_hour-2031-02-15.csv.zst" in err
        assert not _exists(live, scratch)
        assert f"database {scratch} dropped again" in err
    finally:
        backup.drop_database(live.settings, scratch)


@pytest.mark.db
def test_j4_drop_after_leaves_a_database_the_command_did_not_make(
    live: Live, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    _seeded(live)
    scratch = f"{live.name}_copy"
    _recreate(conninfo.make_conninfo(live.url, dbname="postgres"), scratch)
    try:
        # Without --replace the restore refuses an existing target: it is not ours to drop.
        assert _fah_restore(live, monkeypatch, "--into", scratch, "--drop-after") == 1
        assert "exists (use --replace" in capsys.readouterr().err
        assert _exists(live, scratch)
    finally:
        backup.drop_database(live.settings, scratch)


@pytest.mark.parametrize(
    ("used_gb", "copy_gb", "fits"),
    [
        (41.6, 8.0, True),  # 49.6 of 62 GB: exactly 80%
        (41.6, 9.0, False),  # 50.6 of 62 GB: 81.6%
        (20.0, 20.0, True),  # 64.5%
        (41.6, 24.0, False),  # more than the disk holds
    ],
)
def test_j4_a_copy_fits_while_the_disk_stays_at_80_percent_or_less(
    used_gb: float, copy_gb: float, fits: bool
) -> None:
    """The worked examples of spec 10 section 4: a 62 GB disk, the limit of the `disk`
    alert."""
    gb = 10**9
    assert backup.copy_fits(int(used_gb * gb), 62 * gb, int(copy_gb * gb)) is fits


@pytest.mark.db
def test_j4_a_test_restore_is_refused_when_its_copy_does_not_fit_on_the_disk(
    live: Live, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """The test restore builds a second copy of the database inside the live
    PostgreSQL. By STATUS's projection the copy stops fitting on the 62 GB disk in
    February 2027; from then on every test filled the disk the live database writes to."""
    _seeded(live)
    with live.connect() as conn:
        size = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]  # type: ignore[index]
    usage = namedtuple("usage", "total used free")
    scratch = f"{live.name}_copy"
    try:
        # 79% used, and the copy takes it past 80%.
        total = size * 50
        monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(total, total * 79 // 100, 0))
        code = _fah_restore(live, monkeypatch, "--into", scratch, "--replace", "--drop-after")
        err = capsys.readouterr().err
        assert code == 1 and "not enough free disk for a copy" in err and "80%" in err
        assert not _exists(live, scratch)
        # A live restore replaces the database: no copy, no check.
        backup.check_room_for_copy(live.settings, live.name, replace=True)
        # Asked for by hand, or with room: the restore runs.
        assert (
            _fah_restore(
                live, monkeypatch, "--into", scratch, "--replace", "--drop-after", "--no-disk-check"
            )
            == 0
        )
        monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(total, total * 50 // 100, 0))
        assert _fah_restore(live, monkeypatch, "--into", scratch, "--replace", "--drop-after") == 0
        assert not _exists(live, scratch)
    finally:
        backup.drop_database(live.settings, scratch)


# ---------------------------------------------------------------- bootstrap.sh

# Every system command `deploy/bootstrap.sh` calls, as one stand-in that logs its
# arguments. `ufw` keeps its rules in a file and prints them in ufw's own format.
_STUB = r"""#!/usr/bin/env bash
name="$(basename "$0")"
echo "$name $*" >> "$STUB_LOG"
case "$name $*" in
  "id -u") echo 0 ;;
  "id -u fah") echo 995 ;;
  "id -g fah") echo 994 ;;
  "id fah") [ -e "$STUB_STATE/user" ] || exit 1 ;;
  "useradd "*) touch "$STUB_STATE/user" ;;
  "swapon "*) echo "/swapfile file 2G 0B -2" ;;
  "dpkg --print-architecture") echo amd64 ;;
  "tailscale ip -4") echo 100.64.0.7 ;;
  "git clone "*) mkdir -p "$3/.git" "$3/deploy"
     cp "$REPO/deploy/env.example" "$REPO"/deploy/docker-compose*.yml "$3/deploy/" ;;
  "ssh-keygen "*) for last; do :; done
     echo key > "$last"; echo "ssh-ed25519 AAAA test" > "$last.pub" ;;
  "ufw "*)
     f="$STUB_STATE/ufw"; [ -f "$f" ] || echo "Status: inactive" > "$f"
     case "$*" in
       status*) cat "$f" ;;
       "--force enable") sed -i 's/^Status: .*/Status: active/' "$f" ;;
       "allow 22/tcp"|"allow 80/tcp"|"allow 443/tcp"|"allow 80,443/tcp")
          grep -q "^$2 " "$f" || printf '%-26s ALLOW       Anywhere\n' "$2" >> "$f" ;;
       "delete allow "*) sed -i "\#^$3 #d" "$f" ;;
     esac ;;
esac
exit 0
"""
_STUBBED = [
    "apt-get", "systemctl", "curl", "dpkg", "tailscale", "ufw", "docker", "git", "swapon",
    "fallocate", "mkswap", "useradd", "id", "chown", "ssh-keygen",
]  # fmt: skip


@dataclass
class Server:
    """A fake root for `deploy/bootstrap.sh`: the real script with its absolute system
    paths moved under `fake`, and every system command a logging stand-in."""

    tmp: Path
    fake: Path
    app: Path
    log: Path
    env: dict[str, str]

    def run(self, stdin: str = "", **extra: str) -> str:
        self.log.write_text("")
        proc = subprocess.run(  # noqa: S603
            ["bash", str(self.tmp / "bootstrap.sh")],  # noqa: S607
            input=stdin,
            env={**self.env, **extra},
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout + proc.stderr

    def calls(self, prefix: str) -> list[str]:
        """The logged commands that start with `prefix` (`docker compose version`, the
        script's test for an installed Compose, apart)."""
        lines = self.log.read_text().splitlines()
        return [c for c in lines if c.startswith(prefix) and c != "docker compose version"]

    def ufw(self, *rules: str) -> None:
        """An active firewall with these rules, as the first run and the user left it."""
        lines = ["Status: active", "", "To                         Action      From"]
        lines += [f"{r:<26} ALLOW       Anywhere" for r in rules]
        (self.fake / "state" / "ufw").write_text("\n".join(lines) + "\n")


@pytest.fixture
def server(tmp_path: Path) -> Server:
    fake = tmp_path / "fake"
    for d in ("etc/apt/apt.conf.d", "etc/docker", "root/.ssh", "usr/share/keyrings", "state"):
        (fake / d).mkdir(parents=True)
    (fake / "etc" / "os-release").write_text("ID=debian\nVERSION_CODENAME=trixie\n")
    (fake / "etc" / "fstab").write_text("")
    script = (REPO / "deploy" / "bootstrap.sh").read_text()
    for path in ("/etc/", "/usr/share/keyrings", "/swapfile", "/root/.ssh"):
        script = script.replace(path, f"{fake}{path}")
    (tmp_path / "bootstrap.sh").write_text(script)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in _STUBBED:
        (bin_dir / name).write_text(_STUB)
        (bin_dir / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_LOG": str(tmp_path / "calls.log"),
        "STUB_STATE": str(fake / "state"),
        "REPO": str(REPO),
        "APP_DIR": str(fake / "opt" / "fah"),
    }
    for name in ("START", "ENV_FROM", "LOCKDOWN", "TS_AUTHKEY", "REPO_URL", "CADDY_PORT"):
        env.pop(name, None)
    return Server(tmp_path, fake, fake / "opt" / "fah", tmp_path / "calls.log", env)


@needs_bash
def test_bootstrap_first_run_as_before(server: Server) -> None:
    """The harness itself: a first run asks its three questions, writes `.env` and
    starts the stack."""
    out = server.run("yes\nmy-client-id\nmy-client-secret\n")
    env = (server.app / "deploy" / ".env").read_text()
    assert "BLIZZARD_CLIENT_ID=my-client-id" in env and "FAH_UID=995" in env
    assert server.calls("docker compose")[-2:] == [
        "docker compose -f deploy/docker-compose.yml up -d --build",
        "docker compose -f deploy/docker-compose.yml ps",
    ]
    assert server.calls("ufw delete") and not server.calls("ufw allow 22")
    assert "Update later with:" in out


@needs_bash
def test_j5_bootstrap_for_a_restore_starts_nothing_and_takes_the_saved_env(
    server: Server,
) -> None:
    """A new server after a disaster: the stack must not run before the restore, and the
    saved `.env` goes in without the script asking for the Blizzard credentials."""
    saved = server.tmp / "fah.env"
    saved.write_text(
        "BLIZZARD_CLIENT_ID=abc\nPOSTGRES_PASSWORD=0123abcd\nFAH_UID=1001\nFAH_GID=1002\n"
        "PUBLIC_DOMAIN=fah.example.eu\nRAW_RETENTION_DAYS=30\n"
    )
    out = server.run("yes\n", START="no", ENV_FROM=str(saved))
    assert server.calls("docker compose") == []
    assert (server.app / "deploy" / ".env").read_text() == (
        "BLIZZARD_CLIENT_ID=abc\nPOSTGRES_PASSWORD=0123abcd\n"
        "PUBLIC_DOMAIN=fah.example.eu\nRAW_RETENTION_DAYS=30\nFAH_UID=995\nFAH_GID=994\n"
    )
    assert "Nothing was started" in out and "bash deploy/restore.sh live" in out
    assert "up -d db" in out

    # A second run without START=no starts the stack and leaves the file alone.
    before = (server.app / "deploy" / ".env").read_text()
    server.run("")
    assert (server.app / "deploy" / ".env").read_text() == before
    assert any(" up -d --build" in c for c in server.calls("docker compose"))


BOTH_FILES = "docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml"


def _to_public_mode(server: Server) -> None:
    """What `deploy/README.md` has the user do to serve a public domain (steps 3 and 4)."""
    env = server.app / "deploy" / ".env"
    env.write_text(env.read_text().replace("PUBLIC_DOMAIN=", "PUBLIC_DOMAIN=fah.example.eu"))
    assert "PUBLIC_DOMAIN=fah.example.eu\n" in env.read_text()


@needs_bash
def test_j1_a_second_bootstrap_run_keeps_a_public_server_public(server: Server) -> None:
    """The README offers a second run (to make the deploy key). On the server as it is
    today, in public-domain mode, that run turned `tailscale serve` on again and ran
    `up` with the main compose file alone: Caddy lost ports 80 and 443 and the public
    address stopped answering. The closing text printed the one-file update command."""
    server.run("yes\nmy-client-id\nmy-client-secret\n")
    _to_public_mode(server)
    server.ufw("80,443/tcp")
    before = (server.app / "deploy" / ".env").read_text()

    out = server.run("")

    assert server.calls("docker compose") == [f"{BOTH_FILES} up -d --build", f"{BOTH_FILES} ps"]
    assert server.calls("tailscale serve") == []
    assert f"git pull && {BOTH_FILES} up -d --build" in out
    assert "docker compose -f deploy/docker-compose.yml up" not in out
    assert "https://fah.example.eu" in out
    assert (server.app / "deploy" / ".env").read_text() == before
    assert server.calls("ufw allow 22") == [] and server.calls("ufw delete") == []


@needs_bash
def test_j6_a_second_bootstrap_run_never_opens_ssh_that_was_closed(server: Server) -> None:
    """Public SSH closed in the first run, the web ports opened as two rules (`ufw allow
    80/tcp`, `ufw allow 443/tcp`): the second run took those for "a port is still open",
    asked whether to close public SSH, and on any answer but `yes` ran `ufw allow
    22/tcp`: SSH open to the internet, on a server whose owner knew it closed."""
    server.run("yes\nmy-client-id\nmy-client-secret\n")
    _to_public_mode(server)
    server.ufw("80/tcp", "443/tcp")

    out = server.run("\n")  # Enter

    assert "Public SSH is about to be closed" not in out
    assert server.calls("ufw allow 22") == [] and server.calls("ufw delete") == []
    assert "22/tcp" not in (server.fake / "state" / "ufw").read_text()


@needs_bash
def test_j6_the_question_about_public_ssh_is_still_asked_while_port_22_is_open(
    server: Server,
) -> None:
    # A first run: the firewall is off. Any answer but yes keeps SSH reachable.
    out = server.run("no\nmy-client-id\nmy-client-secret\n")
    assert "Public SSH is about to be closed" in out and "port 22 stays open" in out
    assert server.calls("ufw allow 22") == ["ufw allow 22/tcp"]
    # A later run finds the rule and asks again; LOCKDOWN=yes closes port 22 and
    # leaves the web ports alone.
    server.ufw("22/tcp", "80,443/tcp")
    out = server.run("", LOCKDOWN="yes")
    assert server.calls("ufw delete") == ["ufw delete allow 22/tcp"]
    rules = (server.fake / "state" / "ufw").read_text()
    assert "22/tcp" not in rules and "80,443/tcp" in rules


# ---------------------------------------------------------------- Q13 (session 3, item 8)

_ORPHANS = (
    "SELECT count(*) FROM sku_hour h WHERE NOT EXISTS"
    " (SELECT 1 FROM snapshot s WHERE s.snapshot_id = h.snapshot_id)"
)


def _two_dumps(live: Live) -> tuple[Path, Path]:
    """Dump A of 16 February 2031 (the history of `_seeded`), then two more days with a
    third sku and dump B of the 18th."""
    dump_a = _seeded(live)
    with live.connect() as conn:
        seed(conn, datetime(2031, 2, 18, 3, 3, tzinfo=UTC), 48, [*SKUS, SkuSpec(3, 60, 7.0)])
        rollup.rollup_range(conn, date(2031, 2, 15), date(2031, 2, 18))
        backup.run_backup(conn, live.settings, datetime(2031, 2, 18, 4, 0, tzinfo=UTC))
    dump_b = backup.latest_dump(live.settings)
    assert dump_b != dump_a and dump_a.exists()
    return dump_a, dump_b


def _test_restore(live: Live, dump: Path) -> dict[str, object]:
    """A restore into a scratch database, as `restore.sh test` does; the result with
    the number of hourly rows without a snapshot."""
    scratch = f"{live.name}_copy"
    try:
        result = backup.restore(live.settings, dump, scratch, replace=True)
        with psycopg.connect(conninfo.make_conninfo(live.url, dbname=scratch)) as other:
            row = other.execute(_ORPHANS).fetchone()
        return {**result, "orphans": row[0] if row else None}
    finally:
        backup.drop_database(live.settings, scratch)


@pytest.mark.db
def test_q13_a_live_restore_of_an_older_dump_moves_the_later_day_files_aside(
    live: Live,
) -> None:
    """After a live restore of dump A the files of the days after it stayed in the
    folder. The next backup kept the finished ones (17 February), and every later
    restore loaded them: `restore check FAILED`, hourly rows of snapshots that do not
    exist, daily rows of a day the database never had."""
    dump_a, dump_b = _two_dumps(live)
    before = _folder(live.root)

    result = backup.restore(live.settings, dump_a, live.name, replace=True)
    assert result["ok"]
    aside = live.root / str(result["set_aside_dir"])
    assert aside.name.startswith("replaced-") and aside.is_dir()
    after = _folder(live.root)
    # Nothing was deleted: every file is where it was or in the folder, byte for byte.
    here = {name for name in before if (live.root / name).exists()}
    moved = {str(p.relative_to(aside)) for p in aside.rglob("*") if p.is_file()}
    assert here | moved == set(before)
    assert all(after[f"{aside.name}/{name}"] == before[name] for name in moved)
    # Moved: the days after the dump's last snapshot (16 February 03:03 UTC).
    # And the dump made after the restored one, with its counts: the next backup's
    # rotation would otherwise remove it when it falls on the same UTC day.
    assert {name for name in before if name not in here} == {
        "hourly/sku_hour-2031-02-17.csv.zst",
        "hourly/sku_hour-2031-02-18.part.csv.zst",
        "daily/sku_day-2031-02-17.csv.zst",
        "daily/sku_day-2031-02-18.part.csv.zst",
        "db/fah-20310218T040000Z.dump",
        "db/fah-20310218T040000Z.json",
    }
    # Copied, and written again from the restored database: the dump's last days, whose
    # files held the later hours of the state that was replaced.
    assert moved - {name for name in before if name not in here} == {
        "hourly/sku_hour-2031-02-16.csv.zst",
        "daily/sku_day-2031-02-15.csv.zst",
        "daily/sku_day-2031-02-16.csv.zst",
    }
    assert (
        after["hourly/sku_hour-2031-02-16.csv.zst"] != before["hourly/sku_hour-2031-02-16.csv.zst"]
    )

    # Four new hours on the 19th (the archive brought nothing back), the next backup,
    # and a test restore of it.
    with live.connect() as conn:
        seed(conn, datetime(2031, 2, 19, 3, 3, tzinfo=UTC), 4, SKUS)
        rollup.rollup_range(conn, date(2031, 2, 18), date(2031, 2, 19))
        backup.run_backup(conn, live.settings, datetime(2031, 2, 19, 4, 0, tzinfo=UTC))
    dump_c = backup.latest_dump(live.settings)
    result = _test_restore(live, dump_c)
    assert result["ok"], result["counts"]
    assert result["orphans"] == 0

    # The way back to B: the files moved back, B restores as it did before.
    assert not dump_b.exists()
    for path in (p for p in aside.rglob("*") if p.is_file()):
        shutil.copy2(path, live.root / path.relative_to(aside))
    assert dump_b.exists()
    result = _test_restore(live, dump_b)
    assert result["ok"], result["counts"]


@pytest.mark.db
def test_q13_the_backup_after_the_restore_does_not_rotate_the_newer_dump_away(
    live: Live,
) -> None:
    """Dump B of this morning, a live restore of A a few hours later, and the worker's
    backup right after it: one dump is kept per UTC day, the newest, so B would go, and
    with it the way back to the state that was replaced."""
    dump_a, dump_b = _two_dumps(live)
    content = dump_b.read_bytes()
    result = backup.restore(live.settings, dump_a, live.name, replace=True)
    kept = live.root / str(result["set_aside_dir"]) / "db" / dump_b.name
    with live.connect() as conn:
        detail = backup.run_backup(conn, live.settings, datetime(2031, 2, 18, 10, 3, tzinfo=UTC))
    assert detail["dumps_removed"] == []
    assert kept.read_bytes() == content and kept.with_suffix(".json").exists()
    assert backup.latest_dump(live.settings).name == "fah-20310218T100300Z.dump"


@pytest.mark.db
def test_q13_a_test_restore_and_the_newest_dump_move_nothing(live: Live) -> None:
    dump_a, dump_b = _two_dumps(live)
    before = _folder(live.root)
    assert _test_restore(live, dump_a)["set_aside_dir"] is None  # not the live database
    result = backup.restore(live.settings, dump_b, live.name, replace=True)  # the newest
    assert result["ok"] and result["set_aside_files"] == 0
    assert _folder(live.root) == before
    assert not list(live.root.glob("replaced-*"))


@pytest.mark.db
def test_q13_a_day_recovered_after_its_file_was_written_is_written_again(live: Live) -> None:
    """After a restore the poller works through the archive, three snapshots a stream
    and poll, so the first backups run while days are still coming back. A finished day
    was written once and then only while among the last three days: a day recovered
    later kept the file of the first backup, and the restore of that backup failed."""
    _seeded(live)
    with live.connect() as conn:
        # Eight days later the newest three days are written again anyway, the 16th is not.
        later = datetime(2031, 2, 24, 4, 0, tzinfo=UTC)
        seed(conn, datetime(2031, 2, 24, 3, 3, tzinfo=UTC), 4, SKUS)
        backup.run_backup(conn, live.settings, later)
        conn.execute("UPDATE job_run SET started_at = %s WHERE job = 'backup'", (later,))
        day_file = live.root / "hourly" / "sku_hour-2031-02-16.csv.zst"
        first = day_file.read_bytes()

        # Recovery now brings back the rest of the 16th: processed after that backup.
        seed(conn, datetime(2031, 2, 16, 23, 3, tzinfo=UTC), 20, SKUS)
        conn.execute(
            "UPDATE snapshot SET processed_at = %s WHERE ts > %s AND ts < '2031-02-17'",
            (later + timedelta(hours=2), LAST),
        )
        rollup.rollup_range(conn, date(2031, 2, 16), date(2031, 2, 17))
        detail = backup.run_backup(conn, live.settings, later + timedelta(days=1))
    assert "2031-02-16" in detail["hourly_written"]
    assert day_file.read_bytes() != first
    # Days nothing was processed for are not written again.
    assert "2031-02-14" not in detail["hourly_written"]
    result = _test_restore(live, backup.latest_dump(live.settings))
    assert result["ok"], result["counts"]


# ---------------------------------------------------------------- the raw archive prune

NOW = datetime(2026, 12, 19, 4, 0, tzinfo=UTC)  # the 05:00 maintenance, Paris time


def _bodies(root: Path, house: int, days_ago: list[float]) -> dict[float, Path]:
    return {
        d: archive.write_raw_json(root, house, "commodities", NOW - timedelta(days=d), b"{}")
        for d in days_ago
    }


def test_the_prune_keeps_a_body_that_was_not_processed_yet(tmp_path: Path) -> None:
    """Raw bodies went after three days by their date alone. While the recovery works
    off a backlog (three snapshots a stream and poll, and none while it fails), new
    bodies are only archived: the 05:00 prune deleted bodies no snapshot row and no
    normalized file existed for."""
    # Stream 111: the newest processed snapshot is six and a half days old.
    waiting = _bodies(tmp_path, 111, [7.0, 6.0, 5.0, 4.0, 2.0, 20.0])
    newest = {(111, "commodities"): NOW - timedelta(days=6.5)}
    # Stream 114 has no processed snapshot at all; stream 117 is up to date.
    never = _bodies(tmp_path, 114, [5.0, 15.0])
    done = _bodies(tmp_path, 117, [5.0, 1.0])
    newest[(117, "commodities")] = NOW - timedelta(days=1)

    result = archive.prune(tmp_path, "json", 3, NOW, newest)

    left = {d for d, p in waiting.items() if p.exists()}
    assert left == {6.0, 5.0, 4.0, 2.0}  # 7 days: processed; 20 days: past the limit
    assert {d for d, p in never.items() if p.exists()} == {5.0}  # 15 days: past the limit
    assert {d for d, p in done.items() if p.exists()} == {1.0}
    assert result == {"files": 4, "dirs": 4, "waiting": 4}


def test_the_disk_stays_bounded_while_nothing_is_processed(tmp_path: Path) -> None:
    """A server that stays broken must not fill its disk: an unprocessed file goes
    when it is older than `UNPROCESSED_KEEP_DAYS`, whatever the backlog."""
    assert archive.UNPROCESSED_KEEP_DAYS == 14
    files = _bodies(tmp_path, 111, [float(d) for d in range(40)])
    archive.prune(tmp_path, "json", 3, NOW, {})
    assert {d for d, p in files.items() if p.exists()} == {float(d) for d in range(15)}
    # A retention longer than the limit is the limit: normalized files kept 30 days.
    for d in range(40):
        path = archive.snapshot_path(tmp_path, "norm", 111, "commodities", NOW - timedelta(days=d))
        path.parent.mkdir(parents=True)
        path.write_bytes(b"x")
    archive.prune(tmp_path, "norm", 30, NOW, {})
    assert len(archive.list_snapshots(tmp_path, "norm", 111, "commodities")) == 31


@pytest.mark.db
def test_the_daily_maintenance_leaves_the_backlog_of_a_stream_in_the_archive(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    migrate(db)
    settings = Settings(data_dir=tmp_path)
    root = archive.archive_root(tmp_path)
    seed(db, NOW - timedelta(days=6.5), 4, SKUS)  # house 111, processed until then
    waiting = _bodies(root, 111, [7.0, 6.0, 5.0, 4.0])
    detail = maintenance.run_daily(db, settings, NOW)
    assert {d for d, p in waiting.items() if p.exists()} == {6.0, 5.0, 4.0}
    assert detail["prune_json"] == {"files": 1, "dirs": 1}
    assert detail["prune_waiting"] == {"json": 3, "norm": 0}


# ---------------------------------------------------------------- total deadlines


def _trickle(clock: list[float], step: float) -> Callable[[], Iterator[bytes]]:
    """A body that sends one byte every `step` seconds of `clock`, 600 times."""

    def body() -> Iterator[bytes]:
        for _ in range(600):
            clock[0] += step
            yield b" "
        yield b"{}"

    return body


def test_a_trickling_token_response_is_cut_off() -> None:
    """The auction request got a deadline for the whole response in session 3; the token
    request before it had only the read timeout, the longest silence between two pieces.
    A token endpoint that sent a byte every 100 s held the poll cycle as long as it
    liked."""
    clock = [0.0]
    body = _trickle(clock, 100.0)

    def handler(request: httpx.Request) -> httpx.Response:
        assert "token" in str(request.url)
        assert request.headers["Authorization"].startswith("Basic ")
        return httpx.Response(200, content=body())

    client = BlizzardClient(
        "id",
        Secret("not-a-secret"),
        transport=httpx.MockTransport(handler),
        clock=lambda: clock[0],
        sleep=lambda s: None,
    )
    with pytest.raises(BlizzardError, match="token: ReadTimeout after 4 tries"):
        client.get("/data/wow/ruleset/2/auctions/111", "dynamic-forever")
    assert clock[0] == 4 * 200.0 and RESPONSE_DEADLINE_SECONDS == 120.0


def test_a_trickling_tooltip_response_is_cut_off() -> None:
    """The Wowhead client's 20 s are per read as well: a tooltip that arrived a byte
    every 15 s held the metadata run, and with it the worker's cycle."""
    clock = [0.0]
    body = _trickle(clock, 15.0)
    http = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body()))
    )
    client = wowhead.WowheadClient(http, clock=lambda: clock[0], sleep=lambda s: None)
    with pytest.raises(wowhead.WowheadError, match="item 19019: ReadTimeout"):
        client.tooltip(19019)
    # three tries (two retries), each cut off at the first piece after 20 s (its second)
    assert wowhead.RESPONSE_DEADLINE_S == 20.0
    assert client.calls == 3 and clock[0] == 3 * 30.0


def test_a_tooltip_in_time_is_read_as_before() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["bonus"] == "1:2"
        assert request.headers["User-Agent"] == wowhead.USER_AGENT
        return httpx.Response(200, json={"name": "Thunderfury"})

    client = wowhead.WowheadClient(
        httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None
    )
    assert client.tooltip(19019, bonus="1:2") == {"name": "Thunderfury"}


# ---------------------------------------------------------------- the operations guide

GUIDE = REPO / "docs" / "operations.md"


def _section(number: int) -> str:
    text = GUIDE.read_text()
    start = text.index(f"\n## {number}. ")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _password_in_address(password: str) -> dict[str, Any]:
    """What libpq makes of `DATABASE_URL` as `deploy/docker-compose.yml` builds it."""
    info = conninfo.conninfo_to_dict(f"postgresql://fah:{password}@db:5432/fah")
    return {k: info.get(k) for k in ("password", "host", "port")}


def test_j2_the_guide_rotates_the_database_password_to_one_that_fits_in_an_address() -> None:
    """Section 6 gave `'new one'` as the new password. Compose pastes
    `POSTGRES_PASSWORD` into `DATABASE_URL` as it is, so worker and api refuse to start
    with it, after `ALTER USER` has already changed the real password."""
    with pytest.raises(psycopg.ProgrammingError, match="unexpected spaces"):
        _password_in_address("new one")
    assert _password_in_address("p@ss:w/rd") == {"password": "p", "host": "ss", "port": "w"}
    assert _password_in_address("pa%41word")["password"] == "paAword"
    made = "0123456789abcdef" * 3  # the shape of `openssl rand -hex 24`
    assert _password_in_address(made) == {"password": made, "host": "db", "port": "5432"}

    secrets = _section(6)
    assert "'new one'" not in secrets
    assert "NEW=$(openssl rand -hex 24)" in secrets and "letters and digits only" in secrets
    # What bootstrap.sh generates is of the same shape.
    assert 'PG_PASS="$(openssl rand -hex 24)"' in (REPO / "deploy" / "bootstrap.sh").read_text()


def test_j7_the_guide_says_that_only_the_worker_runs_the_migrations() -> None:
    """Section 2 said "when the `api` and `worker` start". The api migrates nothing
    (`fah.api.app` never calls `migrate`), and compose lets it start as soon as the
    worker's container has started."""
    update = " ".join(_section(2).split())
    assert "when the `api` and `worker` start" not in update
    assert "when the `worker` starts" in update and "The `api` does not run them" in update
    api = (REPO / "backend" / "src" / "fah" / "api" / "app.py").read_text()
    assert "migrate(" not in api
    worker_py = (REPO / "backend" / "src" / "fah" / "worker.py").read_text()
    assert "applied = migrate(conn)" in worker_py


def test_the_guide_has_a_row_for_a_worker_that_is_not_running() -> None:
    """`fah status` runs inside the worker's container: for a worker that is stopped or
    restarting, one of the causes the row names, the check itself failed."""
    row = next(x for x in _section(5).splitlines() if x.startswith("| `collector_stale`"))
    assert row.index("$DC ps") < row.index("fah status")
    assert "$DC restart worker" in row
