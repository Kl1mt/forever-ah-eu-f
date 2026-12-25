"""Backups and restore (spec 10 section 4).

The daily `backup` job writes into `data/backups/`:

- `db/fah-<UTC stamp>.dump`: `pg_dump` custom format (zstd) of everything except the
  rows of `book_level` (replaced hourly), `sku_hour` and `sku_day` (below). Rotated: the
  7 newest plus the newest of each of the 4 ISO weeks before them (`rotate`).
- `db/fah-<UTC stamp>.json`: row counts of the key tables, taken in the same database
  snapshot as the dump and the hourly files, so a restore can be checked exactly; and
  `born`, the time the database was set up (`check_same_database`).
- `hourly/sku_hour-<UTC day>.csv.zst`: one file per UTC day of `sku_hour` (CSV with a
  header, zstd). A finished day is written once and re-written while it is among the
  last `REEXPORT_DAYS` days, or when one of its snapshots was processed since the last
  successful backup (the poller's recovery works through archived snapshots of earlier
  days); the current day is `...<day>.part.csv.zst`, replaced each
  run. A file is deleted only when its day is older than the hourly retention plus
  `HOURLY_FILES_EXTRA_DAYS` and older than every `sku_hour` partition still in the
  database, never because the table is empty.
- `daily/sku_day-<realm day>.csv.zst`: one file per realm day of `sku_day`, written and
  re-written by the same rules (the current realm day is the `.part` file), never
  deleted (`sku_day` is kept forever). Out of the dump so that the dump stays small:
  `sku_day` grows by about 100,000 rows a day.

Restore (`restore`): create the target database, `pg_restore` the dump, load the daily
files and the hourly files from the oldest `sku_hour` partition of the dump on (older
hourly files hold rows that retention had already dropped), compare the row counts with
the dump's side file. A dump that is not the newest gets nothing after its last snapshot:
later files are left out, later hours deleted and its last two realm days rolled up again.

After a restore that replaces the configured (live) database with a dump that is not
the newest state, the day files left out and the dumps made after it belong to the state
that was replaced: they are moved to `replaced-<UTC stamp>/` in the backup folder, never
deleted (`_set_aside`).

A restore that replaces the configured (live) database writes `RESTORE_MARK` into the
backup folder before it drops anything and removes it when it ended with every count
right. While the file is there no backup is written (`run_backup` fails with a text
that says what to do): a backup of a half-restored database would replace the day files
of the last days and rotate away the dump that was restored from.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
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
# A snapshot whose processing began this long before a backup started may have been
# committed after that backup read the database.
REWRITE_SLACK = timedelta(hours=1)
ZSTD_LEVEL = 6
# Data left out of the dump: book_level is the latest book only (rebuilt by the next
# snapshot), sku_hour and sku_day rows go to the per-day files. Definitions stay in.
EXCLUDE_DATA = ("book_level", "sku_hour*", "sku_day")
# Hourly files are kept this long past the retention: the longest sku_hour partition
# (a week piece, spec 02 section 7) plus a day.
HOURLY_FILES_EXTRA_DAYS = 8
REALM_TZ = "Europe/Paris"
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
    "addon_character",
    "addon_record",
    "addon_trade",
    "alert_rule",
    "alert_event",
    "feedback",
    "schema_migrations",
)
_DUMP_RE = re.compile(r"^fah-(\d{8}T\d{6}Z)\.dump$")
_FILE_RE = re.compile(r"^(sku_hour|sku_day)-(\d{4}-\d{2}-\d{2})(\.part)?\.csv\.zst$")
# (table, folder): the tables written as one file per day
DAY_TABLES = (("sku_hour", "hourly"), ("sku_day", "daily"))
# In the backup folder from the drop of a live restore until that restore ended well.
RESTORE_MARK = "restore-unfinished.json"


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


def hourly_drop_before(today: date, retention_days: int, oldest_partition: date | None) -> date:
    """Hourly files of days before this are deleted: past the retention plus
    `HOURLY_FILES_EXTRA_DAYS`, and before the oldest partition still in the database
    (a monthly partition made before week pieces holds up to a month more)."""
    cut = today - timedelta(days=retention_days + HOURLY_FILES_EXTRA_DAYS)
    return cut if oldest_partition is None else min(cut, oldest_partition)


def day_plan(
    table: str,
    data_days: list[date],
    files: list[str],
    today: date,
    drop_before: date | None,
    *,
    rewrite_from: date | None = None,
) -> HourlyPlan:
    """Which day files of `table` to write and delete. `data_days`: days that may hold
    rows; `files`: names in the folder; `today`: the current (partial) day;
    `drop_before`: files of earlier days are deleted (None: never)."""
    full: set[date] = set()
    part: set[date] = set()
    ours: list[tuple[str, date, bool]] = []
    for f in sorted(files):
        m = _FILE_RE.match(f)
        if m and m.group(1) == table:
            d = date.fromisoformat(m.group(2))
            ours.append((f, d, bool(m.group(3))))
            (part if m.group(3) else full).add(d)
    lowest = drop_before or date.min
    fresh_from = today - timedelta(days=REEXPORT_DAYS)
    if rewrite_from is not None:
        fresh_from = min(fresh_from, rewrite_from)
    write_full = sorted(
        d for d in set(data_days) if lowest <= d < today and (d not in full or d >= fresh_from)
    )
    write_part = today if today in data_days else None
    delete = []
    for f, d, is_part in ours:
        if d < lowest:
            delete.append(f)
        elif is_part and (d != today or d in write_full):
            delete.append(f)  # a finished day's partial file
    return HourlyPlan(write_full, write_part, delete)


def hourly_plan(
    data_days: list[date],
    files: list[str],
    today: date,
    retention_days: int,
    *,
    rewrite_from: date | None = None,
    oldest_partition: date | None = None,
) -> HourlyPlan:
    """`day_plan` of `sku_hour` (UTC days)."""
    return day_plan(
        "sku_hour",
        data_days,
        files,
        today,
        hourly_drop_before(today, retention_days, oldest_partition),
        rewrite_from=rewrite_from,
    )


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


def is_live(settings: Settings, database: str) -> bool:
    """True when `database` is the configured one: the database the worker backs up."""
    return database == conninfo.conninfo_to_dict(settings.database_url.get()).get("dbname")


def check_not_held(root: Path) -> None:
    """Raise while a live restore has not ended well (`RESTORE_MARK`)."""
    mark = root / RESTORE_MARK
    if not mark.exists():
        return
    try:
        dump = str(orjson.loads(mark.read_bytes()).get("dump", "a dump"))
    except (OSError, orjson.JSONDecodeError, AttributeError):
        dump = "a dump"
    raise BackupError(
        f"no backup written: the live restore of {dump} did not end with 'restore OK',"
        " so the database may be incomplete. Run the restore again"
        " (bash deploy/restore.sh live DUMP). If the database is right as it is, delete"
        f" the file {RESTORE_MARK} in data/backups/ and the next backup is written."
    )


def database_born(conn: psycopg.Connection) -> str | None:
    """When this database was set up: the time its first migration was applied (UTC,
    ISO). A restored database keeps it; one made anew on another server has its own."""
    row = conn.execute("SELECT min(applied_at) FROM schema_migrations").fetchone()
    return None if row is None or row[0] is None else row[0].astimezone(UTC).isoformat()


def check_same_database(db_dir: Path, born: str | None) -> None:
    """Raise when the newest dump of the folder is of another database than this one:
    a new server whose stack was started before the restore. Its backup would rotate
    the copied dumps away and leave a nearly empty one as the newest (P15). Side files
    written before P15 session 4 carry no `born` and decide nothing."""
    for side in sorted(db_dir.glob("fah-*.json"), reverse=True):
        if parse_stamp(side.with_suffix(".dump").name) is None:
            continue
        try:
            other = orjson.loads(side.read_bytes()).get("born")
        except (OSError, orjson.JSONDecodeError, AttributeError):
            continue
        if other is None:
            continue
        if other != born:
            raise BackupError(
                "no backup written: data/backups/ holds the backups of another database"
                f" (set up {other}; this one was set up {born}). On a new server, restore"
                " first: bash deploy/restore.sh live DUMP. To start a new history"
                " instead, move data/backups/ away."
            )
        return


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


def _hourly_days(conn: psycopg.Connection) -> tuple[list[date], date | None]:
    """UTC days of processed snapshots inside the existing sku_hour partitions, and the
    first UTC day of the oldest partition."""
    from fah.analytics.rollup import partition_bounds

    bounds = partition_bounds(conn)
    if not bounds:
        return [], None
    lo = min(b[1] for b in bounds)
    rows = conn.execute(
        "SELECT DISTINCT (ts AT TIME ZONE 'UTC')::date FROM snapshot WHERE ts >= %s", (lo,)
    ).fetchall()
    return sorted(r[0] for r in rows), lo.astimezone(UTC).date()


def _realm_days(conn: psycopg.Connection) -> list[date]:
    """Realm days of all snapshots: the days `sku_day` can hold."""
    rows = conn.execute(
        "SELECT DISTINCT (ts AT TIME ZONE %s)::date FROM snapshot", (REALM_TZ,)
    ).fetchall()
    return sorted(r[0] for r in rows)


def _changed_from(conn: psycopg.Connection) -> datetime | None:
    """The oldest snapshot processed since the last successful backup started (less
    `REWRITE_SLACK`). The day files from the day before it on are written again: after
    an outage or a restore the poller's recovery fills days that already have a file,
    and a day older than `REEXPORT_DAYS` would keep the file written before (P15)."""
    row = conn.execute(
        "SELECT min(ts) FROM snapshot WHERE processed_at >="
        " (SELECT max(started_at) FROM job_run WHERE job = 'backup' AND status = 'ok') - %s",
        (REWRITE_SLACK,),
    ).fetchone()
    return None if row is None else row[0]


def _earlier(a: date | None, b: date | None) -> date | None:
    return b if a is None else a if b is None else min(a, b)


def _export_day(conn: psycopg.Connection, table: str, day: date, path: Path) -> int:
    if table == "sku_hour":
        lo = datetime.combine(day, time(0), UTC)
        query = sql.SQL(
            "COPY (SELECT * FROM sku_hour WHERE ts >= {} AND ts < {})"
            " TO STDOUT (FORMAT csv, HEADER)"
        ).format(sql.Literal(lo), sql.Literal(lo + timedelta(days=1)))
    else:  # sku_day, through its (house_id, day) index
        query = sql.SQL(
            "COPY (SELECT * FROM sku_day WHERE house_id IN"
            " (SELECT DISTINCT house_id FROM snapshot) AND day = {})"
            " TO STDOUT (FORMAT csv, HEADER)"
        ).format(sql.Literal(day))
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


def _write_days(
    conn: psycopg.Connection, table: str, folder: Path, plan: HourlyPlan
) -> dict[str, int]:
    written: dict[str, int] = {}
    for d in plan.write_full:
        written[d.isoformat()] = _export_day(conn, table, d, folder / f"{table}-{d}.csv.zst")
    if plan.write_part is not None:
        d = plan.write_part
        written[f"{d} (part)"] = _export_day(conn, table, d, folder / f"{table}-{d}.part.csv.zst")
    return written


def _sweep_tmp(folders: tuple[Path, ...]) -> None:
    """Remove the `.tmp` files of a run that was killed. A day old: no run still
    writes them. A dump's `.tmp` has its own stamp, so no later run replaces it."""
    cutoff = (datetime.now(UTC) - timedelta(days=1)).timestamp()
    for folder in folders:
        for path in folder.glob("*.tmp"):
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)


def run_backup(
    conn: psycopg.Connection,
    settings: Settings,
    now: datetime | None = None,
    *,
    rewrite_from: date | None = None,
) -> dict[str, Any]:
    """The daily `backup` job (logged to `job_run`)."""
    from fah.analytics.rollup import realm_day

    now = now or datetime.now(UTC)
    root = backup_root(settings)
    db_dir, hourly_dir, daily_dir = root / "db", root / "hourly", root / "daily"
    for folder in (db_dir, hourly_dir, daily_dir):
        folder.mkdir(parents=True, exist_ok=True)
    pg_dump = _tool("pg_dump")
    url = settings.database_url.get()
    with job(conn, "backup") as jr:
        check_not_held(root)
        born = database_born(conn)
        check_same_database(db_dir, born)
        _sweep_tmp((db_dir, hourly_dir, daily_dir))
        name = stamp_name(now)
        dump = db_dir / f"{name}.dump"
        tmp = db_dir / f"{name}.dump.tmp"
        side_path = db_dir / f"{name}.json"
        try:
            # One snapshot for the dump, the counts and the day files.
            with psycopg.connect(url, autocommit=True) as snap:
                snap.execute("BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                snap_id = str(snap.execute("SELECT pg_export_snapshot()").fetchone()[0])  # type: ignore[index]
                args = [pg_dump, "--format=custom", "--compress=zstd:3", f"--snapshot={snap_id}"]
                args += [f"--exclude-table-data={t}" for t in EXCLUDE_DATA]
                _run([*args, f"--file={tmp}"], pg_env(url))
                counts = row_counts(snap)
                hour_days, oldest = _hourly_days(snap)
                # The hour before a day's first snapshot can still change with it (its
                # flows), so the rewrite starts a day earlier.
                changed = _changed_from(snap)
                hour_from = day_from = rewrite_from
                if changed is not None:
                    one = timedelta(days=1)
                    hour_from = _earlier(rewrite_from, changed.astimezone(UTC).date() - one)
                    day_from = _earlier(rewrite_from, realm_day(changed) - one)
                plan = hourly_plan(
                    hour_days,
                    [p.name for p in hourly_dir.iterdir()],
                    now.astimezone(UTC).date(),
                    settings.hourly_retention_days,
                    rewrite_from=hour_from,
                    oldest_partition=oldest,
                )
                realm_today = snap.execute(
                    "SELECT (%s::timestamptz AT TIME ZONE %s)::date", (now, REALM_TZ)
                ).fetchone()[0]  # type: ignore[index]
                day_plan_ = day_plan(
                    "sku_day",
                    _realm_days(snap),
                    [p.name for p in daily_dir.iterdir()],
                    realm_today,
                    None,
                    rewrite_from=day_from,
                )
                written = _write_days(snap, "sku_hour", hourly_dir, plan)
                written_daily = _write_days(snap, "sku_day", daily_dir, day_plan_)
                snap.execute("COMMIT")
            side = {
                "created_at": now.isoformat(),
                "counts": counts,
                "excluded_data": EXCLUDE_DATA,
                "born": born,
            }
            side_path.write_bytes(orjson.dumps(side, option=orjson.OPT_INDENT_2))
            # The dump gets its name last: a dump in place has its day files and its
            # counts, so `latest` is never a backup that failed half way (P15).
            tmp.replace(dump)
        except BaseException:
            tmp.unlink(missing_ok=True)
            side_path.unlink(missing_ok=True)
            raise
        for f in plan.delete:
            (hourly_dir / f).unlink(missing_ok=True)
        for f in day_plan_.delete:
            (daily_dir / f).unlink(missing_ok=True)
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
            "daily_written": written_daily,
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


def day_files(folder: Path, table: str = "sku_hour") -> list[Path]:
    """One file per day of `table`: the full file where there is one, else the partial
    one."""
    best: dict[str, Path] = {}
    for p in sorted(folder.glob(f"{table}-*.csv.zst")):
        m = _FILE_RE.match(p.name)
        if m and m.group(1) == table and (m.group(2) not in best or not m.group(3)):
            best[m.group(2)] = p
    return [best[d] for d in sorted(best)]


def _file_day(path: Path) -> date:
    """The day in a day file's name."""
    return date.fromisoformat(_FILE_RE.match(path.name).group(2))  # type: ignore[union-attr]


def _day_pieces(path: Path) -> Iterator[bytes]:
    """The content of a day file, decompressed, in pieces. A file that ends before its
    zstd frame does raises at the end: the library's stream reader would hand back what
    it could decode and then stop like at the end of a whole file (P15), so a file cut
    short loaded with fewer rows and no error."""
    frame = zstandard.ZstdDecompressor().decompressobj()
    with open(path, "rb") as fh:
        while raw := fh.read(1 << 20):
            if out := frame.decompress(raw):
                yield out
    if not frame.eof:
        raise zstandard.ZstdError("the file is cut short (it ends inside its zstd frame)")


def _load_day(conn: psycopg.Connection, table: str, path: Path) -> int:
    pieces = _day_pieces(path)
    head = b""
    for piece in pieces:
        head += piece
        if b"\n" in head:
            break
    first, _, rest = head.partition(b"\n")
    header = first.decode().strip()
    if not header:
        return 0
    day = _file_day(path)
    if table == "sku_hour":
        conn.execute(
            "SELECT ensure_sku_hour_partition(%s)", (datetime.combine(day, time(12), UTC),)
        )
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in header.split(","))
    n = rest.count(b"\n")
    with conn.cursor().copy(
        sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv)").format(sql.Identifier(table), cols)
    ) as copy:
        copy.write(rest)
        for piece in pieces:
            copy.write(piece)
            n += piece.count(b"\n")
    return n


def _set_aside(
    conn: psycopg.Connection, base: Path, dump: Path, last: datetime | None, stamp: str
) -> int:
    """After a live restore of a dump that is not the newest state: the day files of
    days after the dump's last snapshot `last` are of the state that was replaced, and
    the files of its last days hold later hours too. The first are moved to
    `replaced-<stamp>/`; the others are copied there and written again from the restored
    database. Nothing is deleted: with the files moved back, a newer dump restores as
    before. Left in place, a later backup keeps the finished days it does not write
    again, and every later restore loads rows of snapshots the database never had (P15).
    The dumps made after `dump` go there too, each with its side file: they are of the
    replaced state as well, and the next backup's rotation keeps one dump per UTC day.
    Returns the number of files in the folder."""
    from fah.analytics.rollup import realm_day

    aside = base / f"replaced-{stamp}"
    # (first day that the restore changed, last day of the dump) per table
    span: dict[str, tuple[date, date]] = {}
    if last is not None:
        utc_day = last.astimezone(UTC).date()
        span = {
            "sku_hour": (utc_day, utc_day),
            "sku_day": (realm_day(last) - timedelta(days=1), realm_day(last)),
        }
    n = 0
    for table, sub in DAY_TABLES:
        folder = base / sub
        for path in sorted(folder.iterdir()) if folder.is_dir() else []:
            m = _FILE_RE.match(path.name)
            if not m or m.group(1) != table:
                continue
            day = date.fromisoformat(m.group(2))
            if table in span and day < span[table][0]:
                continue
            (aside / sub).mkdir(parents=True, exist_ok=True)
            if table not in span or day > span[table][1]:
                path.rename(aside / sub / path.name)
            else:
                shutil.copy2(path, aside / sub / path.name)
                _export_day(conn, table, day, path)
            n += 1
    restored = parse_stamp(dump.name)
    db_dir = base / "db"
    if restored is None or not db_dir.is_dir():
        return n
    for path in sorted(db_dir.iterdir()):
        made = parse_stamp(path.with_suffix(".dump").name)
        if path.suffix in (".dump", ".json") and made is not None and made > restored:
            (aside / "db").mkdir(parents=True, exist_ok=True)
            path.rename(aside / "db" / path.name)
            n += 1
    return n


def restore(
    settings: Settings,
    dump: Path,
    into: str,
    *,
    backups_dir: Path | None = None,
    replace: bool = False,
    apply_migrations: bool = False,
) -> dict[str, Any]:
    """Restore `dump` and the hourly files into database `into` and compare the row
    counts with the dump's side file. `replace` drops an existing `into` first;
    `apply_migrations` then applies this code's pending migrations to it."""
    from fah.analytics.rollup import partition_bounds, realm_day, rollup_range

    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", into):
        raise BackupError(f"bad database name {into!r}")
    url = settings.database_url.get()
    admin_url = conninfo.make_conninfo(url, dbname="postgres")
    target_url = conninfo.make_conninfo(url, dbname=into)
    pg_restore = _tool("pg_restore")
    live = is_live(settings, into)
    mark = backup_root(settings) / RESTORE_MARK
    with psycopg.connect(admin_url, autocommit=True) as admin:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (into,)).fetchone()
        if exists and not replace:
            raise BackupError(f"database {into} exists (use --replace to drop it first)")
        # Before anything is dropped the dump is read to its end, as a script written
        # nowhere. `--list` would read the table of contents only: a dump cut short
        # in its data passes that and fails after the target is gone (P15).
        _run([pg_restore, f"--file={os.devnull}", str(dump)], pg_env(target_url))
        if live:
            # From here until every count is right the live database is not one to
            # back up: an error, a kill or Ctrl-C leaves the file where it is (P15).
            try:
                mark.parent.mkdir(parents=True, exist_ok=True)
                mark.write_bytes(
                    orjson.dumps({"dump": dump.name, "started_at": datetime.now(UTC).isoformat()})
                )
            except OSError as exc:
                raise BackupError(f"cannot write {mark}: {exc}; nothing was changed") from exc
        if exists:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(into)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(into)))
    started = datetime.now(UTC)
    _run(
        [
            pg_restore,
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "--jobs=2",
            f"--dbname={into}",
            str(dump),
        ],
        pg_env(target_url),
    )
    loaded: dict[str, dict[str, int]] = {"sku_hour": {}, "sku_day": {}}
    skipped: list[str] = []
    newer: list[str] = []
    cut = aside = 0
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    base = backups_dir if backups_dir is not None else backup_root(settings)
    with psycopg.connect(target_url, autocommit=True) as conn:
        # Hourly files outlive their partition by up to `HOURLY_FILES_EXTRA_DAYS`: the
        # ones of days before the dump's oldest partition hold rows that retention had
        # dropped. Loading them would make the dropped pieces again and fail the count.
        bounds = partition_bounds(conn)
        oldest = bounds[0][1].astimezone(UTC).date() if bounds else None
        # The day files are those of the newest backup. Nothing after the dump's last
        # snapshot is loaded: an older dump would get market rows its `snapshot` table
        # does not know, under snapshot ids its sequence hands out again.
        last: datetime | None = conn.execute("SELECT max(ts) FROM snapshot").fetchone()[0]  # type: ignore[index]
        last_day = {
            "sku_hour": None if last is None else last.astimezone(UTC).date(),
            "sku_day": None if last is None else realm_day(last),
        }
        for table, sub in DAY_TABLES:
            folder = base / sub
            for path in day_files(folder, table) if folder.is_dir() else []:
                day, until = _file_day(path), last_day[table]
                if table == "sku_hour" and oldest is not None and day < oldest:
                    skipped.append(path.name)
                elif until is None or day > until:
                    newer.append(path.name)
                else:
                    try:
                        loaded[table][path.name] = _load_day(conn, table, path)
                    except (zstandard.ZstdError, psycopg.Error, OSError, ValueError) as exc:
                        raise BackupError(f"day file {path.name} cannot be loaded: {exc}") from exc
        if last is not None:
            cut = conn.execute("DELETE FROM sku_hour WHERE ts > %s", (last,)).rowcount
            if newer or cut:
                # The last two realm days came from files that hold later hours too.
                rollup_range(conn, realm_day(last) - timedelta(days=1), realm_day(last))
        if live and (newer or cut):
            try:
                aside = _set_aside(conn, base, dump, last, stamp)
            except OSError as exc:
                raise BackupError(
                    f"the day files of the replaced state could not be moved aside: {exc}"
                ) from exc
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
    ok = bool(expected) and all(v["expected"] == v["restored"] for v in check.values())
    if live and ok:
        mark.unlink(missing_ok=True)
    return {
        "dump": str(dump),
        "into": into,
        "seconds": round((datetime.now(UTC) - started).total_seconds(), 1),
        "hourly_files": len(loaded["sku_hour"]),
        "hourly_rows": sum(loaded["sku_hour"].values()),
        "hourly_skipped": len(skipped),
        "after_dump_files": len(newer),
        "after_dump_rows": cut,
        # files of the replaced state, moved or copied to this folder (live only)
        "set_aside_files": aside,
        "set_aside_dir": f"replaced-{stamp}" if aside else None,
        "daily_files": len(loaded["sku_day"]),
        "daily_rows": sum(loaded["sku_day"].values()),
        "counts": check,
        "migrated": migrated,
        "ok": ok,
        "backup_held": live and not ok,
    }


COPY_DISK_LIMIT_PCT = 80  # the limit of the `disk` alert (maintenance.DISK_WARN_PCT)


def copy_fits(used: int, total: int, need: int) -> bool:
    """True when a copy of `need` bytes leaves the disk (`used` of `total` bytes) at
    `COPY_DISK_LIMIT_PCT` or less."""
    return (used + need) * 100 <= COPY_DISK_LIMIT_PCT * total


def check_room_for_copy(settings: Settings, into: str, *, replace: bool) -> None:
    """Raise when a restore into `into` beside the live database would take the disk
    past `COPY_DISK_LIMIT_PCT`. A test restore builds a second copy of the database in
    the same PostgreSQL, so on the disk the live one writes to (P15). The copy is taken
    as large as the live database (it is a little smaller: no `book_level` rows, no
    bloat), less the target it replaces. A live restore drops the database first and is
    not checked; nor is anything when the sizes cannot be read."""
    if is_live(settings, into):
        return
    url = settings.database_url.get()
    live_name = conninfo.conninfo_to_dict(url).get("dbname")
    try:
        with psycopg.connect(conninfo.make_conninfo(url, dbname="postgres")) as admin:
            rows = admin.execute(
                "SELECT datname, pg_database_size(datname) FROM pg_database"
                " WHERE datname = ANY(%s)",
                ([live_name, into],),
            ).fetchall()
        disk = shutil.disk_usage(settings.data_dir)
    except (psycopg.Error, OSError):
        return
    sizes = {str(name): int(size) for name, size in rows}
    need = sizes.get(str(live_name), 0) - (sizes.get(into, 0) if replace else 0)
    if need <= 0 or disk.total <= 0 or copy_fits(disk.used, disk.total, need):
        return
    gb = 1e9
    raise BackupError(
        f"not enough free disk for a copy of the database: it needs about {need / gb:.1f} GB,"
        f" and the disk ({disk.used / gb:.1f} of {disk.total / gb:.1f} GB used) would be"
        f" {(disk.used + need) * 100 / disk.total:.0f}% full; the limit is"
        f" {COPY_DISK_LIMIT_PCT}%. Free space first, or run the test where the copy fits"
        " (docs/operations.md section 4). --no-disk-check runs it anyway."
    )


def database_exists(settings: Settings, name: str) -> bool:
    url = conninfo.make_conninfo(settings.database_url.get(), dbname="postgres")
    with psycopg.connect(url) as admin:
        row = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
    return row is not None


def drop_database(settings: Settings, name: str) -> None:
    url = settings.database_url.get()
    if name == conninfo.conninfo_to_dict(url).get("dbname"):
        raise BackupError("refusing to drop the configured database")
    with psycopg.connect(conninfo.make_conninfo(url, dbname="postgres"), autocommit=True) as admin:
        admin.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
