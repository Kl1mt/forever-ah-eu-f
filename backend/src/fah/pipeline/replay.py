"""Replay (spec 04 section 7): recompute the lifecycle flows of processed snapshots
from the normalized archive, in time order, and rewrite their `sku_hour` rows.

The stream's advisory lock is held for the whole replay, so the live pipeline pauses
for that stream (its new snapshots wait in the archive and are processed by the next
poll's recovery). Without `metrics` the stored price metrics of each row are kept;
with it they are recomputed from the archive too.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
from psycopg.types.json import Jsonb

from fah.collector import archive
from fah.pipeline import run
from fah.pipeline import state as state_files
from fah.pipeline.metrics import METRIC_COLUMNS

log = logging.getLogger(__name__)


@dataclass
class ReplayResult:
    house: int
    kind: str
    n_snapshots: int = 0
    n_missing: int = 0  # processed snapshots whose normalized file is gone
    n_rows: int = 0
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    state_written: bool = False
    seconds: float = 0.0
    days: list[str] = field(default_factory=list)  # UTC dates touched, for the rollup

    def as_detail(self) -> dict[str, Any]:
        return {
            "stream": f"{self.house}/{self.kind}",
            "n_snapshots": self.n_snapshots,
            "n_missing": self.n_missing,
            "n_rows": self.n_rows,
            "first_ts": self.first_ts.isoformat() if self.first_ts else None,
            "last_ts": self.last_ts.isoformat() if self.last_ts else None,
            "state_written": self.state_written,
            "seconds": round(self.seconds, 1),
        }


def _stored_metrics(
    conn: psycopg.Connection, house: int, ts: datetime, snapshot_id: int
) -> pl.DataFrame:
    """The listed skus' metric columns as stored (rows that only carry flows are left
    out; `merge_rows` rebuilds those)."""
    cols = ", ".join(METRIC_COLUMNS)
    query = (  # constant column list
        f"SELECT sku_id, {cols} FROM sku_hour"  # noqa: S608
        " WHERE house_id = %s AND ts = %s AND snapshot_id = %s"
        " AND (n_auctions > 0 OR n_bid_only > 0) ORDER BY sku_id"
    )
    rows = conn.execute(query, (house, ts, snapshot_id)).fetchall()
    schema: dict[str, Any] = {"sku_id": pl.Int32, **dict.fromkeys(METRIC_COLUMNS, pl.Int64)}
    return pl.DataFrame(rows, schema=schema, orient="row")


def _rewrite(
    conn: psycopg.Connection,
    *,
    house: int,
    ts: datetime,
    snapshot_id: int,
    rows: pl.DataFrame,
    lifecycle: dict[str, Any],
    flows_done: bool,
) -> None:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "DELETE FROM sku_hour WHERE house_id = %s AND ts = %s AND snapshot_id = %s",
            (house, ts, snapshot_id),
        )
        run.insert_hour_rows(cur, house, ts, snapshot_id, rows)
        cur.execute(
            "UPDATE snapshot SET pipeline_version = %s, flows_done = %s, lifecycle = %s,"
            " processed_at = now() WHERE snapshot_id = %s",
            (run.PIPELINE_VERSION, flows_done, Jsonb(lifecycle), snapshot_id),
        )


def replay_stream(
    conn: psycopg.Connection,
    data_dir: Path,
    house: int,
    kind: str,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    metrics: bool = False,
) -> ReplayResult:
    """Replay the stream's processed snapshots with `start <= ts <= end` (open ends:
    the whole archive). The first one in range is a fresh start: censored, no flows."""
    result = ReplayResult(house=house, kind=kind)
    root = archive.archive_root(data_dir)
    t0 = time.perf_counter()
    conn.execute("SELECT pg_advisory_lock(%s, %s)", run.stream_lock_key(house, kind))
    try:
        snaps = conn.execute(
            "SELECT snapshot_id, ts FROM snapshot WHERE house_id = %s AND kind = %s"
            " AND (%s::timestamptz IS NULL OR ts >= %s)"
            " AND (%s::timestamptz IS NULL OR ts <= %s) ORDER BY ts",
            (house, kind, start, start, end, end),
        ).fetchall()
        newest = run.last_processed(conn, house, kind)
        state: pl.DataFrame | None = None
        prev_ts: datetime | None = None
        days: set[str] = set()
        for snapshot_id, ts in snaps:
            path = archive.snapshot_path(root, "norm", house, kind, ts)
            if not path.is_file():
                log.warning("replay %s/%s: %s has no normalized file; skipped", house, kind, ts)
                result.n_missing += 1
                state, prev_ts = None, None
                continue
            frame = archive.read_norm(path)
            mapping, _, _ = run.assign_skus(conn, frame, ts)
            if metrics:
                listed, _ = run.compute(frame, mapping)
            else:
                listed = _stored_metrics(conn, house, ts, snapshot_id)
            tr = run.lifecycle_step(state, frame, mapping, prev_ts, ts, kind)
            tr.diagnostics["state"] = "replay"
            rows = run.merge_rows(listed, tr.flows)
            _rewrite(
                conn,
                house=house,
                ts=ts,
                snapshot_id=int(snapshot_id),
                rows=rows,
                lifecycle=tr.diagnostics,
                flows_done=tr.flows is not None,
            )
            state, prev_ts = tr.state, ts
            result.n_snapshots += 1
            result.n_rows += rows.height
            result.first_ts = result.first_ts or ts
            result.last_ts = ts
            days.add(ts.date().isoformat())
        if state is not None and newest is not None and prev_ts == newest[0]:
            state_files.write_state(state_files.state_path(data_dir, house, kind), state, prev_ts)
            result.state_written = True
        result.days = sorted(days)
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s, %s)", run.stream_lock_key(house, kind))
    result.seconds = time.perf_counter() - t0
    log.info(
        "replayed %s/%s: %d snapshots, %d rows, %.1f s",
        house, kind, result.n_snapshots, result.n_rows, result.seconds,
    )  # fmt: skip
    return result
