"""Backups and restore (spec 10 section 4).

The daily `backup` job writes into `data/backups/`:

- `db/fah-<UTC stamp>.dump`: `pg_dump` custom format (zstd) of everything except the
  rows of `book_level` (replaced hourly) and `sku_hour` (below). Rotated: the 7 newest
  plus the newest of each of the 4 ISO weeks before them (`rotate`).
- `db/fah-<UTC stamp>.json`: row counts of the key tables, taken in the same database
  snapshot as the dump and the hourly files, so a restore can be checked exactly.
- `hourly/sku_hour-<UTC day>.csv.zst`: one file per UTC day of `sku_hour` (CSV with a
  header, zstd). A finished day is written once and re-written while it is among the
  last `REEXPORT_DAYS` days; the current day is `...<day>.part.csv.zst`, replaced each
  run. A file is deleted only when its day is older than the hourly retention plus a
  month (the partition is certainly dropped by then), never because the table is empty.

Restore (`restore`): create the target database, `pg_restore` the dump, load every
hourly file, compare the row counts with the dump's side file.
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import orjson
import psycopg
import zstandard
from psycopg import conninfo, sql

from fah.config import Settings
from fah.db.jobs import job
from fah.db.migrate import migrate

log = logging.getLogger(__name__)

KEEP_DAILY = 7
KEEP_WEEKLY = 4
REEXPORT_DAYS = 3
RETRY_AFTER = timedelta(hours=1)
ZSTD_LEVEL = 6
# Data left out of the dump: book_level is the latest book only (rebuilt by the next
# snapshot), sku_hour rows go to the per-day files. Their table definitions stay in.
EXCLUDE_DATA = ("book_level", "sku_hour*")
KEY_TABLES = (
    "snapshot",
    "sku_hour",
    "sku_day",
    "item",
    "sku",
    "bonus_suffix",
    "recipe",
    "recipe_reagent",
    "app_user",
    "user_setting",
    "character",
    "watchlist",
    "trade",
    "trade_advice",
    "wallet_log",
    "alert_rule",
    "alert_event",
    "feedback",
    "schema_migrations",
)
_DUMP_RE = re.compile(r"^fah-(\d{8}T\d{6}Z)\.dump$")
_HOURLY_RE = re.compile(r"^sku_hour-(\d{4}-\d{2}-\d{2})(\.part)?\.csv\.zst$")


class BackupError(RuntimeError):
    pass


# ---------------------------------------------------------------- pure rules


def rotate(stamps: list[datetime]) -> set[datetime]:
    """Dumps to keep: the `KEEP_DAILY` newest (one per UTC day, the newest of that
    day), then the newest of each of the next `KEEP_WEEKLY` ISO weeks. Count-based, so
    a pause in backups never deletes the old ones."""
    by_day: dict[date, datetime] = {}
    for s in stamps:
        d = s.astimezone(UTC).date()
        if d not in by_day or s > by_day[d]:
            by_day[d] = s
    days = sorted(by_day, reverse=True)
    keep = {by_day[d] for d in days[:KEEP_DAILY]}
    weeks: dict[tuple[int, int], datetime] = {}
    for d in days[KEEP_DAILY:]:
        wk = d.isocalendar()[:2]
        if wk not in weeks:
            if len(weeks) == KEEP_WEEKLY:
                break
            weeks[wk] = by_day[d]
    return keep | set(weeks.values())


@dataclass(frozen=True)
class HourlyPlan:
    write_full: list[date]  # finished days to (re)write
    write_part: date | None  # the current day, partial
    delete: list[str]  # file names


def hourly_plan(
    data_days: list[date],
    files: list[str],
    today: date,
    retention_days: int,
    *,
    rewrite_from: date | None = None,
) -> HourlyPlan:
    """Which day files to write and delete. `data_days`: UTC days that may hold
    `sku_hour` rows; `files`: names in the hourly folder; `today`: the UTC day."""
    full: set[date] = set()
    part: set[date] = set()
    for f in files:
        m = _HOURLY_RE.match(f)
        if m:
            (part if m.group(2) else full).add(date.fromisoformat(m.group(1)))
    drop_before = today - timedelta(days=retention_days + 31)
    fresh_from = today - timedelta(days=REEXPORT_DAYS)
    if rewrite_from is not None:
        fresh_from = min(fresh_from, rewrite_from)
    write_full = sorted(
        d for d in set(data_days) if drop_before <= d < today and (d not in full or d >= fresh_from)
    )
    write_part = today if today in data_days else None
    delete = []
    for f in sorted(files):
        m = _HOURLY_RE.match(f)
        if not m:
            continue
        d = date.fromisoformat(m.group(1))
        if d < drop_before:
            delete.append(f)
        elif m.group(2) and (d != today or d in write_full):
            delete.append(f)  # a finished day's partial file
    return HourlyPlan(write_full, write_part, delete)


def stamp_name(at: datetime) -> str:
    return "fah-" + at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def parse_stamp(name: str) -> datetime | None:
    m = _DUMP_RE.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


# ---------------------------------------------------------------- outer layer


def backup_root(settings: Settings) -> Path:
    return settings.data_dir / "backups"


def pg_env(url: str) -> dict[str, str]:
    """libpq environment for the client tools: the password never appears in an
    argument list (visible to `ps`) or a log line."""
    params = conninfo.conninfo_to_dict(url)
    env = dict(os.environ)
    names = {
        "host": "PGHOST",
        "port": "PGPORT",
        "user": "PGUSER",
        "password": "PGPASSWORD",
        "dbname": "PGDATABASE",
        "sslmode": "PGSSLMODE",
    }
    for key, var in names.items():
        if params.get(key):
            env[var] = str(params[key])
    return env


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise BackupError(f"{name} not found: install the PostgreSQL client (postgresql-client-17)")
    return path


def _run(args: list[str], env: dict[str, str]) -> None:
    # Arguments are built here from fixed options and our own paths, never user text.
    proc = subprocess.run(args, env=env, capture_output=True, text=True, check=False)  # noqa: S603
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip()[-1500:]
        raise BackupError(f"{Path(args[0]).name} exited {proc.returncode}: {tail}")


def backup_due(conn: psycopg.Connection, now: datetime, slot: datetime) -> bool:
    """True when no backup succeeded since `slot` and none was tried in the last hour
    (a failing dump is retried hourly, not every cycle)."""
    row = conn.execute(
        "SELECT bool_or(status = 'ok' AND started_at >= %s), max(started_at)"
        " FROM job_run WHERE job = 'backup' AND started_at >= %s",
        (slot, now - timedelta(days=2)),
    ).fetchone()
    done, last = row or (None, None)
    if done:
        return False
    return last is None or now - last >= RETRY_AFTER


def row_counts(conn: psycopg.Connection) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in KEY_TABLES:
        if conn.execute("SELECT to_regclass(%s)", (t,)).fetchone()[0] is None:  # type: ignore[index]
            continue
        n = conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(t))).fetchone()
        out[t] = int(n[0]) if n else 0
    return out


def _data_days(conn: psycopg.Connection) -> list[date]:
    """UTC days of processed snapshots inside the existing sku_hour partitions."""
    from fah.analytics.rollup import partition_bounds

    bounds = partition_bounds(conn)
    if not bounds:
        return []
    lo = min(b[1] for b in bounds)
    rows = conn.execute(
        "SELECT DISTINCT (ts AT TIME ZONE 'UTC')::date FROM snapshot WHERE ts >= %s", (lo,)
    ).fetchall()
    return sorted(r[0] for r in rows)


def _export_day(conn: psycopg.Connection, day: date, path: Path) -> int:
    lo = datetime.combine(day, time(0), UTC)
    query = sql.SQL(
        "COPY (SELECT * FROM sku_hour WHERE ts >= {} AND ts < {}) TO STDOUT (FORMAT csv, HEADER)"
    ).format(sql.Literal(lo), sql.Literal(lo + timedelta(days=1)))
    tmp = path.with_name(path.name + ".tmp")
    n = 0
    with open(tmp, "wb") as fh:
        writer = zstandard.ZstdCompressor(level=ZSTD_LEVEL).stream_writer(fh, closefd=False)
        with conn.cursor().copy(query) as copy:
            for chunk in copy:
                writer.write(chunk)
                n += bytes(chunk).count(b"\n")
        writer.flush(zstandard.FLUSH_FRAME)
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)
    return max(n - 1, 0)


def run_backup(
    conn: psycopg.Connection,
    settings: Settings,
    now: datetime | None = None,
    *,
    rewrite_from: date | None = None,
) -> dict[str, Any]:
    """The daily `backup` job (logged to `job_run`)."""
    now = now or datetime.now(UTC)
    root = backup_root(settings)
    db_dir, hourly_dir = root / "db", root / "hourly"
    db_dir.mkdir(parents=True, exist_ok=True)
    hourly_dir.mkdir(parents=True, exist_ok=True)
    pg_dump = _tool("pg_dump")
    url = settings.database_url.get()
    with job(conn, "backup") as jr:
        name = stamp_name(now)
        dump = db_dir / f"{name}.dump"
        tmp = db_dir / f"{name}.dump.tmp"
        # One snapshot for the dump, the counts and the hourly files.
        with psycopg.connect(url, autocommit=True) as snap:
            snap.execute("BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            snap_id = str(snap.execute("SELECT pg_export_snapshot()").fetchone()[0])  # type: ignore[index]
            args = [pg_dump, "--format=custom", "--compress=zstd:3", f"--snapshot={snap_id}"]
            args += [f"--exclude-table-data={t}" for t in EXCLUDE_DATA]
            try:
                _run([*args, f"--file={tmp}"], pg_env(url))
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
            tmp.replace(dump)
            counts = row_counts(snap)
            plan = hourly_plan(
                _data_days(snap),
                [p.name for p in hourly_dir.iterdir()],
                now.astimezone(UTC).date(),
                settings.hourly_retention_days,
                rewrite_from=rewrite_from,
            )
            written: dict[str, int] = {}
            for d in plan.write_full:
                written[d.isoformat()] = _export_day(
                    snap, d, hourly_dir / f"sku_hour-{d.isoformat()}.csv.zst"
                )
            if plan.write_part is not None:
                d = plan.write_part
                written[f"{d.isoformat()} (part)"] = _export_day(
                    snap, d, hourly_dir / f"sku_hour-{d.isoformat()}.part.csv.zst"
                )
            snap.execute("COMMIT")
        side = {"created_at": now.isoformat(), "counts": counts, "excluded_data": EXCLUDE_DATA}
        (db_dir / f"{name}.json").write_bytes(orjson.dumps(side, option=orjson.OPT_INDENT_2))
        for f in plan.delete:
            (hourly_dir / f).unlink(missing_ok=True)
        stamps = [s for p in db_dir.iterdir() if (s := parse_stamp(p.name))]
        keep = rotate(stamps)
        removed = []
        for s in sorted(set(stamps) - keep):
            for ext in (".dump", ".json"):
                (db_dir / f"{stamp_name(s)}{ext}").unlink(missing_ok=True)
            removed.append(stamp_name(s))
        jr.detail = {
            "dump": dump.name,
            "dump_bytes": dump.stat().st_size,
            "counts": counts,
            "hourly_written": written,
            "hourly_deleted": plan.delete,
            "dumps_removed": removed,
            "dumps_kept": len(keep),
            "backups_bytes": sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
        }
    log.info("backup %s written (%d bytes)", dump.name, jr.detail["dump_bytes"])
    return jr.detail


# ---------------------------------------------------------------- restore


def latest_dump(settings: Settings) -> Path:
    db_dir = backup_root(settings) / "db"
    dumps = sorted(p for p in db_dir.glob("fah-*.dump") if parse_stamp(p.name))
    if not dumps:
        raise BackupError(f"no dump in {db_dir}")
    return dumps[-1]


def hourly_files(folder: Path) -> list[Path]:
    """One file per day: the full file where there is one, else the partial one."""
    best: dict[str, Path] = {}
    for p in sorted(folder.glob("sku_hour-*.csv.zst")):
        m = _HOURLY_RE.match(p.name)
        if m and (m.group(1) not in best or not m.group(2)):
            best[m.group(1)] = p
    return [best[d] for d in sorted(best)]


def _load_day(conn: psycopg.Connection, path: Path) -> int:
    with open(path, "rb") as fh:
        reader = io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(fh))
        header = reader.readline().decode().strip()
        if not header:
            return 0
        day = date.fromisoformat(_HOURLY_RE.match(path.name).group(1))  # type: ignore[union-attr]
        conn.execute(
            "SELECT ensure_sku_hour_partition(%s)", (datetime.combine(day, time(12), UTC),)
        )
        cols = sql.SQL(", ").join(sql.Identifier(c) for c in header.split(","))
        n = 0
        with conn.cursor().copy(
            sql.SQL("COPY sku_hour ({}) FROM STDIN (FORMAT csv)").format(cols)
        ) as copy:
            while chunk := reader.read(1 << 20):
                copy.write(chunk)
                n += chunk.count(b"\n")
    return n


def restore(
    settings: Settings,
    dump: Path,
    into: str,
    *,
    hourly_dir: Path | None = None,
    replace: bool = False,
    apply_migrations: bool = False,
) -> dict[str, Any]:
    """Restore `dump` and the hourly files into database `into` and compare the row
    counts with the dump's side file. `replace` drops an existing `into` first;
    `apply_migrations` then applies this code's pending migrations to it."""
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", into):
        raise BackupError(f"bad database name {into!r}")
    url = settings.database_url.get()
    admin_url = conninfo.make_conninfo(url, dbname="postgres")
    target_url = conninfo.make_conninfo(url, dbname=into)
    with psycopg.connect(admin_url, autocommit=True) as admin:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (into,)).fetchone()
        if exists and not replace:
            raise BackupError(f"database {into} exists (use --replace to drop it first)")
        if exists:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(into)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(into)))
    started = datetime.now(UTC)
    _run(
        [
            _tool("pg_restore"),
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "--jobs=2",
            f"--dbname={into}",
            str(dump),
        ],
        pg_env(target_url),
    )
    loaded: dict[str, int] = {}
    folder = hourly_dir if hourly_dir is not None else backup_root(settings) / "hourly"
    with psycopg.connect(target_url, autocommit=True) as conn:
        for path in hourly_files(folder) if folder.is_dir() else []:
            loaded[path.name] = _load_day(conn, path)
        conn.execute("ANALYZE")
        counts = row_counts(conn)
        # The upgrade test (P13 task 7): this code's migrations on a copy of production.
        migrated = migrate(conn) if apply_migrations else []
    side_path = dump.with_suffix(".json")
    expected: dict[str, int] = {}
    if side_path.exists():
        expected = orjson.loads(side_path.read_bytes()).get("counts", {})
    check = {
        t: {"expected": expected.get(t), "restored": counts.get(t)}
        for t in sorted(set(expected) | set(counts))
    }
    return {
        "dump": str(dump),
        "into": into,
        "seconds": round((datetime.now(UTC) - started).total_seconds(), 1),
        "hourly_files": len(loaded),
        "hourly_rows": sum(loaded.values()),
        "counts": check,
        "migrated": migrated,
        "ok": bool(expected) and all(v["expected"] == v["restored"] for v in check.values()),
    }


def drop_database(settings: Settings, name: str) -> None:
    url = settings.database_url.get()
    if name == conninfo.conninfo_to_dict(url).get("dbname"):
        raise BackupError("refusing to drop the configured database")
    with psycopg.connect(conninfo.make_conninfo(url, dbname="postgres"), autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
