"""`job_run` and `diagnostic` rows."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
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
