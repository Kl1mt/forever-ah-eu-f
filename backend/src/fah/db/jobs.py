"""`job_run` and `diagnostic` rows."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

log = logging.getLogger(__name__)


class JobRun:
    """Handle for a running job; set `detail` keys or `status` before it ends."""

    def __init__(self, job_run_id: int) -> None:
        self.id = job_run_id
        self.detail: dict[str, Any] = {}
        self.status = "ok"


@contextmanager
def job(conn: psycopg.Connection, name: str) -> Iterator[JobRun]:
    """Log one run of `name` to `job_run`. An exception marks it failed and propagates.
    `conn` must be in autocommit mode (each update is its own statement)."""
    row = conn.execute("INSERT INTO job_run (job) VALUES (%s) RETURNING job_run_id", (name,))
    run = JobRun(int(row.fetchone()[0]))  # type: ignore[index]
    try:
        yield run
    except BaseException as exc:
        try:
            if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                conn.rollback()
            conn.execute(
                "UPDATE job_run SET finished_at = now(), status = 'failed', detail = %s, "
                "error = %s WHERE job_run_id = %s",
                (Jsonb(run.detail), f"{type(exc).__name__}: {exc}"[:2000], run.id),
            )
        except psycopg.Error:
            log.exception("could not record the failure of job %s", name)
        raise
    conn.execute(
        "UPDATE job_run SET finished_at = now(), status = %s, detail = %s WHERE job_run_id = %s",
        (run.status, Jsonb(run.detail), run.id),
    )


ABANDONED_AFTER_HOURS = 2


def close_abandoned(conn: psycopg.Connection, hours: int = ABANDONED_AFTER_HOURS) -> int:
    """Mark runs that never recorded their end (the process was killed or lost its
    database connection) as failed, once they are `hours` old. No job runs that long
    (the Monday statistics recompute takes about 12 minutes)."""
    cur = conn.execute(
        "UPDATE job_run SET status = 'failed', finished_at = now(),"
        " error = 'abandoned: no end recorded (process stopped or lost the database)'"
        " WHERE status = 'running' AND started_at < now() - make_interval(hours => %s)",
        (hours,),
    )
    if cur.rowcount:
        log.warning("marked %d abandoned job runs as failed", cur.rowcount)
    return cur.rowcount


def record_diagnostic(
    conn: psycopg.Connection,
    name: str,
    result: dict[str, Any],
    *,
    house_id: int | None = None,
    ok: bool | None = None,
) -> None:
    conn.execute(
        "INSERT INTO diagnostic (name, house_id, ok, result) VALUES (%s, %s, %s, %s)",
        (name, house_id, ok, Jsonb(result)),
    )


# -- retention of the logs (spec 02 section 7) -------------------------------------------

LOG_RETENTION_DAYS = 90  # the user's decision of 2026-12-18 (review P15, C-8)


def _newer(table: str, ts: str, same: str, n: int = 1) -> str:
    """SQL: `n` rows of row `d`'s group are newer than `d`. Newest first with a limit,
    so it is a probe of the index on (group, time): without the order the planner read
    every newer row of the group for each row it tested. By time alone: of two rows
    with the same time both stay."""
    return (
        f"(SELECT count(*) FROM (SELECT FROM {table} n WHERE {same} AND n.{ts} > d.{ts}"  # noqa: S608
        f" ORDER BY n.{ts} DESC LIMIT {n}) newer) = {n}"
    )


# Each delete spares the rows a reader asks for whatever their age.
#
# `job_failed` reads the two newest finished runs of a job. The "is a run due" tests read
# their job's newest successful run: of a house (generation, crafting; a one-user run
# has `user` and does not count), of the hourly rollup (`fah rollup` has `from` and does
# not count), of the recipes load.
_TWO_FINISHED = _newer("job_run", "started_at", "n.job = d.job AND n.status IN ('ok', 'failed')", 2)
_AN_OK_RUN = _newer(
    "job_run",
    "started_at",
    "n.job = d.job AND n.status = 'ok'"
    " AND n.detail->>'house' IS NOT DISTINCT FROM d.detail->>'house'"
    " AND coalesce(n.detail ? 'user', false) = coalesce(d.detail ? 'user', false)"
    " AND coalesce(n.detail ? 'from', false) = coalesce(d.detail ? 'from', false)",
)
# The System page and the weekly model check read the newest row per name and house; the
# `schema_drift` alert reads the newest per stream of a house (`kind` in the result).
_A_DIAGNOSTIC = _newer(
    "diagnostic",
    "run_at",
    "n.name = d.name AND n.house_id IS NOT DISTINCT FROM d.house_id"
    " AND n.result->>'kind' IS NOT DISTINCT FROM d.result->>'kind'",
)
# The Alerts page shows the newest event of a rule as "Last fired"; the next digest of a
# user lists what the user's newest digest did not. An event that waited this long for
# Discord goes unsent.
_AN_EVENT_OF_THE_RULE = _newer("alert_event", "fired_at", "n.rule_id = d.rule_id")
_A_DIGEST = _newer("alert_event", "fired_at", "n.user_id = d.user_id AND n.kind = 'digest'")

_PRUNE_SQL: dict[str, str] = {
    "job_run": "DELETE FROM job_run d WHERE d.started_at < %(cutoff)s"  # noqa: S608
    f" AND (d.status NOT IN ('ok', 'failed') OR {_TWO_FINISHED})"
    f" AND (d.status <> 'ok' OR {_AN_OK_RUN})",
    "diagnostic": f"DELETE FROM diagnostic d WHERE d.run_at < %(cutoff)s AND {_A_DIAGNOSTIC}",  # noqa: S608
    "alert_event": "DELETE FROM alert_event d WHERE d.fired_at < %(cutoff)s"  # noqa: S608
    f" AND (d.rule_id IS NULL OR {_AN_EVENT_OF_THE_RULE})"
    f" AND (d.kind <> 'digest' OR {_A_DIGEST})",
}


def prune_logs(
    conn: psycopg.Connection, now: datetime, days: int = LOG_RETENTION_DAYS
) -> dict[str, int]:
    """Delete the rows of `job_run`, `diagnostic` and `alert_event` older than `days`,
    except those a reader needs (see `_PRUNE_SQL`). Returns the rows deleted per table."""
    cutoff = now - timedelta(days=days)
    return {t: conn.execute(q, {"cutoff": cutoff}).rowcount for t, q in _PRUNE_SQL.items()}
