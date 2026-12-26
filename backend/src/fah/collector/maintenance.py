"""Daily maintenance (spec 10 section 5): partitions, archive and hourly retention,
rollup check, lifecycle diagnostics, vacuum, table sizes and disk use."""

from __future__ import annotations

import logging
import shutil
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from fah.addon import store as addon
from fah.analytics import diagnostics, rollup
from fah.analytics.rollup import apply_hourly_retention
from fah.collector import archive
from fah.config import Settings
from fah.db.jobs import close_abandoned, job, prune_logs, record_diagnostic
from fah.metadata.coverage import diagnostic_d3
from fah.strategy import generate

log = logging.getLogger(__name__)

REALM_TZ = ZoneInfo("Europe/Paris")
DAILY_AT = time(5, 0)
DISK_WARN_PCT = 80.0


def daily_slot(now: datetime) -> datetime:
    """The most recent 05:00 realm time at or before `now`."""
    local = now.astimezone(REALM_TZ)
    slot = datetime.combine(local.date(), DAILY_AT, REALM_TZ)
    if local < slot:
        slot = datetime.combine(local.date() - timedelta(days=1), DAILY_AT, REALM_TZ)
    return slot


def daily_due(conn: psycopg.Connection, now: datetime) -> bool:
    """True once today's 05:00 realm time has passed and no maintenance run started
    after it."""
    slot = daily_slot(now)
    row = conn.execute(
        "SELECT 1 FROM job_run WHERE job = 'maintenance' AND status = 'ok' AND started_at >= %s",
        (slot,),
    ).fetchone()
    return row is None


def ensure_partitions(conn: psycopg.Connection, now: datetime) -> list[str]:
    """The `sku_hour` partitions of the coming eight days (week pieces, spec 02
    section 7); the pipeline also creates its own when one is missing."""
    rows = conn.execute(
        "SELECT ensure_sku_hour_partitions(%s, %s)", (now, now + timedelta(days=8))
    ).fetchall()
    return [str(r[0]) for r in rows]


def table_sizes(conn: psycopg.Connection) -> dict[str, int]:
    """Bytes of every table with its indexes (a partitioned table with all its pieces),
    largest first, and of the whole database. From the catalogue: the list kept by hand
    had missed `opportunity` and every table added after P07 (P15)."""
    rows = conn.execute(
        "SELECT c.relname, coalesce((SELECT sum(pg_total_relation_size(t.relid))"
        " FROM pg_partition_tree(c.oid) t), pg_total_relation_size(c.oid)) AS bytes"
        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition"
        " ORDER BY bytes DESC, c.relname"
    ).fetchall()
    sizes = {str(t): int(n) for t, n in rows}
    row = conn.execute("SELECT pg_database_size(current_database())").fetchone()
    sizes["database"] = int(row[0]) if row else 0
    return sizes


def disk_use(path: Path) -> dict[str, Any]:
    path.mkdir(parents=True, exist_ok=True)
    du = shutil.disk_usage(path)
    return {
        "path": str(path),
        "total": du.total,
        "used": du.used,
        "free": du.free,
        "used_pct": round(100 * du.used / du.total, 1) if du.total else None,
    }


def newest_processed(conn: psycopg.Connection) -> dict[tuple[int, str], datetime]:
    """The newest processed snapshot of every stream, by `(house, kind)`."""
    rows = conn.execute("SELECT house_id, kind, max(ts) FROM snapshot GROUP BY 1, 2").fetchall()
    return {(int(h), str(k)): ts for h, k, ts in rows}


def run_daily(
    conn: psycopg.Connection, settings: Settings, now: datetime | None = None
) -> dict[str, Any]:
    """Run the daily maintenance job, logged to `job_run`."""
    now = now or datetime.now(UTC)
    root = archive.archive_root(settings.data_dir)
    with job(conn, "maintenance") as jr:
        detail: dict[str, Any] = {}
        detail["partitions"] = ensure_partitions(conn, now)
        detail["abandoned_jobs"] = close_abandoned(conn)
        # A file the pipeline has not processed yet waits for the recovery (P15).
        newest = newest_processed(conn)
        pruned = {
            "json": archive.prune(root, "json", archive.RAW_JSON_RETENTION_DAYS, now, newest),
            "norm": archive.prune(root, "norm", settings.raw_retention_days, now, newest),
        }
        detail["prune_waiting"] = {form: res.pop("waiting") for form, res in pruned.items()}
        detail["prune_json"], detail["prune_norm"] = pruned["json"], pruned["norm"]
        detail["rollup_filled"] = rollup.fill_missing_days(
            conn, settings.hourly_retention_days, now
        )
        kept = apply_hourly_retention(conn, settings.hourly_retention_days, now)
        detail["hourly_retention"] = kept
        # A refused piece keeps every newer one too: the System page marks the row.
        record_diagnostic(conn, "hourly_retention", kept, ok=not kept["refused"])
        detail["d3"] = diagnostic_d3(conn)["n_in_both"]
        detail["lifecycle"] = diagnostics.record_daily(conn, now)
        detail["opportunities_pruned"] = generate.prune(conn, now)
        detail["logs_pruned"] = prune_logs(conn, now)
        detail["addon_records_pruned"] = addon.forget_old(conn, now)
        for t in ("snapshot", "sku", "item", "book_level", "sku_day"):
            conn.execute(f"VACUUM (ANALYZE) {t}")
        conn.execute("ANALYZE sku_hour")
        sizes = table_sizes(conn)
        disk = disk_use(settings.data_dir)
        archive_sizes = {f: archive.dir_size(root / f) for f in ("json", "norm")}
        result = {"tables": sizes, "disk": disk, "archive": archive_sizes}
        ok = disk["used_pct"] is None or disk["used_pct"] < DISK_WARN_PCT
        record_diagnostic(conn, "sizes", result, ok=ok)
        detail.update(result)
        jr.detail = detail
    log.info("maintenance done: disk %s%% used", disk["used_pct"])
    return detail
