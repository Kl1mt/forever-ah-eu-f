"""Replay (spec 04 section 7): recompute the lifecycle flows of processed snapshots
from the normalized archive, in time order, and rewrite their `sku_hour` rows.

The stream's advisory lock is held for the whole replay, so the live pipeline pauses
for that stream (its new snapshots wait in the archive and are processed by the next
poll's recovery). Without `metrics` the stored price metrics of each row are kept;
with it they are recomputed from the archive too.

A snapshot is rewritten only when the replay holds the state before it. A range is
therefore preceded by a warm-up over the snapshots of the `WARMUP` before it, which
only rebuild the state, and a snapshot the replay has no state for (the first one that
still has a normalized file after retention, or the one after a missing file) only
seeds the state and keeps its stored rows. The stream's very first snapshot is the one
exception: it has no flows by definition and is rewritten as such.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
from psycopg.types.json import Jsonb

from fah.collector import archive
from fah.pipeline import run
from fah.pipeline import state as state_files
from fah.pipeline.metrics import METRIC_COLUMNS
from fah.pipeline.normalize import SchemaDriftError

log = logging.getLogger(__name__)

# No auction lives longer than 24 hours (spec 04 section 1), so a state built from the
# snapshots of the last 30 hours equals the state of an unbroken history: nothing in it
# was already listed at the warm-up's first snapshot. The six hours of margin cover a
# weekly maintenance gap on either side.
WARMUP = timedelta(hours=30)


@dataclass
class ReplayResult:
    house: int
    kind: str
    n_snapshots: int = 0  # rewritten
    n_seeded: int = 0  # read only to rebuild the state; their stored rows are kept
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
            "n_seeded": self.n_seeded,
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
    the whole archive). Snapshots of the `WARMUP` before `start` rebuild the state and
    are not rewritten; neither is a snapshot the replay has no state for, unless it is
    the stream's first."""
    result = ReplayResult(house=house, kind=kind)
    root = archive.archive_root(data_dir)
    t0 = time.perf_counter()
    conn.execute("SELECT pg_advisory_lock(%s, %s)", run.stream_lock_key(house, kind))
    try:
        warm_from = None if start is None else start - WARMUP
        snaps = conn.execute(
            "SELECT snapshot_id, ts FROM snapshot WHERE house_id = %s AND kind = %s"
            " AND (%s::timestamptz IS NULL OR ts >= %s)"
            " AND (%s::timestamptz IS NULL OR ts <= %s) ORDER BY ts",
            (house, kind, warm_from, warm_from, end, end),
        ).fetchall()
        oldest = conn.execute(
            "SELECT min(ts) FROM snapshot WHERE house_id = %s AND kind = %s", (house, kind)
        ).fetchone()
        first_ever = oldest[0] if oldest else None
        newest = run.last_processed(conn, house, kind)
        state: pl.DataFrame | None = None
        prev_ts: datetime | None = None
        last_rewritten: datetime | None = None
        days: set[str] = set()
        for snapshot_id, ts in snaps:
            in_range = start is None or ts >= start
            path = archive.snapshot_path(root, "norm", house, kind, ts)
            if not path.is_file():
                if in_range:
                    log.warning("replay %s/%s: %s has no normalized file; skipped", house, kind, ts)
                    result.n_missing += 1
                state, prev_ts = None, None
                continue
            try:
                frame = run.read_norm(path)
            except SchemaDriftError as exc:
                # Never seen. With the file moved away the replay treats the snapshot
                # as missing and goes on.
                raise SchemaDriftError(
                    f"replay {house}/{kind} {ts.isoformat()}: {path}: {exc}"
                ) from exc
            mapping, _, _ = run.assign_skus(conn, frame, ts)
            fresh = state is None
            tr = run.lifecycle_step(state, frame, mapping, prev_ts, ts, kind)
            state, prev_ts = tr.state, ts
            if not in_range or (fresh and ts != first_ever):
                # Only seeds the state: its stored flows came from a state that this
                # replay cannot rebuild (B-8 of the P15 review).
                if in_range:
                    log.warning(
                        "replay %s/%s: %s only seeds the state; its rows are kept",
                        house, kind, ts,
                    )  # fmt: skip
                result.n_seeded += 1
                continue
            if metrics:
                listed, _ = run.compute(frame, mapping)
            else:
                listed = _stored_metrics(conn, house, ts, snapshot_id)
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
            last_rewritten = ts
            result.n_snapshots += 1
            result.n_rows += rows.height
            result.first_ts = result.first_ts or ts
            result.last_ts = ts
            days.add(ts.date().isoformat())
        # The state file is replaced only by a state that the replay carried up to the
        # newest snapshot through a rewritten one (not by one seeded from it alone).
        if state is not None and newest is not None and last_rewritten == newest[0]:
            state_files.write_state(state_files.state_path(data_dir, house, kind), state, newest[0])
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
