"""Process one stream snapshot (spec 03 section 5).

This is the database layer around the pure functions in `normalize`, `metrics` and
`lifecycle`.
A snapshot is recorded exactly once per `PIPELINE_VERSION`: the `snapshot` row, its
`sku_hour` rows, the stream's `book_level` rows and `item.is_commodity` are written in
one transaction, so a failure leaves nothing and the next poll retries from the archive.
The lifecycle state file is written only after that transaction commits (step 6).
"""

from __future__ import annotations

import logging
import resource
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import orjson
import polars as pl
import psycopg
import zstandard
from psycopg.types.json import Jsonb

from fah.analytics.latest import refresh_stream
from fah.collector import archive
from fah.db.jobs import record_diagnostic
from fah.pipeline import state as state_files
from fah.pipeline.lifecycle import (
    DEFAULT_PARAMS,
    FLOW_COLUMNS,
    LifecycleParams,
    gap_minutes,
    transition,
)
from fah.pipeline.metrics import METRIC_COLUMNS, book_levels, sku_metrics
from fah.pipeline.normalize import (
    KINDS,
    Kind,
    NormalizeStats,
    SchemaDriftError,
    normalize,
    resolve_repeated_ids,
)

log = logging.getLogger(__name__)

# 2: lifecycle flows (P04). 3: `expirable` is `exp_lo <= ts - EPS`, and at equal price
# the newest commodity listing sells first (P15, findings B-1 and B-9). 4: a lone
# listing followed by a new one at or below its price was re-posted (P15, B-10).
# Any change to spec 04's rules bumps this, then a replay.
PIPELINE_VERSION = 4

_KEYS = ["item_id", "bonus_key"]
ROW_COLUMNS: tuple[str, ...] = (*METRIC_COLUMNS, *FLOW_COLUMNS)
_LOCK_CLASS = 4040  # pg advisory lock namespace: one lock per stream (replay pauses live)


@dataclass
class SnapshotResult:
    house: int
    kind: str
    ts: datetime
    status: str  # processed | already_done | drift | paused | waiting (see `recover`)
    snapshot_id: int | None = None
    n_rows: int = 0
    n_skus: int = 0
    n_levels: int = 0
    new_skus: int = 0
    new_items: int = 0
    conflicts: int = 0  # sku_hour rows skipped because the other stream had the sku
    timings: dict[str, float] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    lifecycle: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def as_detail(self) -> dict[str, Any]:
        return {
            "house": self.house,
            "kind": self.kind,
            "ts": self.ts.isoformat(),
            "status": self.status,
            "snapshot_id": self.snapshot_id,
            "n_rows": self.n_rows,
            "n_skus": self.n_skus,
            "n_levels": self.n_levels,
            "new_skus": self.new_skus,
            "new_items": self.new_items,
            "conflicts": self.conflicts,
            "timings": {k: round(v, 3) for k, v in self.timings.items()},
            "peak_rss_mb": round(peak_rss_mb(), 1),
            "normalize": self.stats,
            "lifecycle": _lifecycle_summary(self.lifecycle),
            "error": self.error,
        }


def _lifecycle_summary(diag: dict[str, Any]) -> dict[str, Any]:
    keep = ("mode", "gap_minutes", "n_new", "n_vanished", "classes", "state")
    return {k: diag[k] for k in keep if k in diag}


def peak_rss_mb() -> float:
    """Peak resident memory of this process so far (Linux reports KiB)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


# -- queries ---------------------------------------------------------------------------


def processed_version(conn: psycopg.Connection, house: int, kind: str, ts: datetime) -> int | None:
    row = conn.execute(
        "SELECT pipeline_version FROM snapshot WHERE house_id = %s AND kind = %s AND ts = %s",
        (house, kind, ts),
    ).fetchone()
    return None if row is None else int(row[0] or 0)


def last_processed(
    conn: psycopg.Connection, house: int, kind: str, before: datetime | None = None
) -> tuple[datetime, int] | None:
    """`(ts, n_rows)` of the stream's newest processed snapshot (optionally before `before`)."""
    row = conn.execute(
        "SELECT ts, n_rows FROM snapshot WHERE house_id = %s AND kind = %s"
        " AND (%s::timestamptz IS NULL OR ts < %s) ORDER BY ts DESC LIMIT 1",
        (house, kind, before, before),
    ).fetchone()
    return None if row is None else (row[0], int(row[1] or 0))


def drift_recorded(conn: psycopg.Connection, house: int, kind: str, ts: datetime) -> bool:
    row = conn.execute(
        "SELECT 1 FROM diagnostic WHERE name = 'schema_drift' AND house_id = %s"
        " AND result->>'kind' = %s AND result->>'ts' = %s LIMIT 1",
        (house, kind, ts.astimezone(UTC).isoformat()),
    ).fetchone()
    return row is not None


# -- steps -----------------------------------------------------------------------------


def _copy_frame(cur: psycopg.Cursor[Any], table: str, frame: pl.DataFrame) -> None:
    cols = ", ".join(frame.columns)
    # Explicit NULL marker: in CSV an unquoted empty field would otherwise be NULL,
    # and the empty bonus key '' must stay an empty string.
    with cur.copy(f"COPY {table} ({cols}) FROM STDIN (FORMAT csv, NULL '\\N')") as cp:
        cp.write(frame.write_csv(include_header=False, null_value="\\N"))


def assign_skus(
    conn: psycopg.Connection, frame: pl.DataFrame, ts: datetime
) -> tuple[pl.DataFrame, int, int]:
    """Look up or create the sku of every `(item_id, bonus_key)` in `frame` and queue
    unknown item ids (an `item` row with status 'pending'). Idempotent; runs in its own
    short transaction. Returns `(item_id, bonus_key, sku_id)`, new skus, new items."""
    keys = frame.select(_KEYS).unique()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("CREATE TEMP TABLE tmp_keys (item_id INT, bonus_key TEXT) ON COMMIT DROP")
        _copy_frame(cur, "tmp_keys", keys)
        cur.execute(
            "INSERT INTO item (item_id, first_seen) SELECT DISTINCT item_id, %s FROM tmp_keys"
            " ON CONFLICT DO NOTHING",
            (ts,),
        )
        new_items = cur.rowcount
        # Only the missing keys: the 32-bit `sku_id` draws its number before the conflict is
        # seen, so a known key would use one up. The conflict clause is for a second writer.
        cur.execute(
            "INSERT INTO sku (item_id, bonus_key, first_seen)"
            " SELECT item_id, bonus_key, %s FROM tmp_keys k WHERE NOT EXISTS"
            " (SELECT 1 FROM sku s WHERE s.item_id = k.item_id AND s.bonus_key = k.bonus_key)"
            " ON CONFLICT DO NOTHING",
            (ts,),
        )
        new_skus = cur.rowcount
        cur.execute(
            "SELECT s.item_id, s.bonus_key, s.sku_id FROM sku s"
            " JOIN tmp_keys k USING (item_id, bonus_key)"
        )
        rows = cur.fetchall()
    mapping = pl.DataFrame(
        rows,
        schema={"item_id": pl.Int32, "bonus_key": pl.String, "sku_id": pl.Int32},
        orient="row",
    )
    return mapping, new_skus, new_items


def compute(frame: pl.DataFrame, mapping: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """`(sku_hour metrics, book levels)` keyed by `sku_id`. Pure."""
    metrics = (
        sku_metrics(frame, _KEYS)
        .join(mapping, on=_KEYS, how="inner")
        .select(["sku_id", *METRIC_COLUMNS])
    )
    levels = (
        book_levels(frame, _KEYS)
        .join(mapping, on=_KEYS, how="inner")
        .select("sku_id", "unit_price", "qty", "n_auctions")
    )
    return metrics, levels


def merge_rows(metrics: pl.DataFrame, flows: pl.DataFrame | None) -> pl.DataFrame:
    """`sku_hour` rows: every listed sku, plus skus that left the book with non-zero
    flows (`qty = 0`, NULL prices; spec 02 section 2). Flow columns are NULL when the
    transition has no flows."""
    if flows is None:
        return metrics.with_columns(
            [pl.lit(None, dtype=pl.Int64).alias(c) for c in FLOW_COLUMNS]
        ).select("sku_id", *ROW_COLUMNS)
    gone = flows.join(metrics.select("sku_id"), on="sku_id", how="anti").filter(
        (pl.col("sold_qty") > 0)
        | (pl.col("ambiguous_qty") > 0)
        | (pl.col("cancelled_qty") > 0)
        | (pl.col("expired_qty") > 0)
    )
    zero = ("qty", "n_auctions", "n_bid_only", "qty_5pct", "qty_10pct", "qty_25pct")
    gone_rows = gone.with_columns(
        *[
            pl.lit(None, dtype=pl.Int64).alias(c)
            for c in ("min_price", "mkt_price", "median_price")
        ],
        *[pl.lit(0, dtype=pl.Int64).alias(c) for c in zero],
    )
    listed = metrics.join(flows, on="sku_id", how="left")
    return (
        pl.concat(
            [listed.select("sku_id", *ROW_COLUMNS), gone_rows.select("sku_id", *ROW_COLUMNS)],
            how="vertical_relaxed",
        )
        # A stream with no listing in two snapshots running has no flow rows at all
        # (and nothing to fill); `max()` of an empty column is None.
        .with_columns(pl.col("gap_minutes").fill_null(pl.lit(flows["gap_minutes"].max())))
        .sort("sku_id")
    )


def insert_hour_rows(
    cur: psycopg.Cursor[Any], house: int, ts: datetime, snapshot_id: int, rows: pl.DataFrame
) -> int:
    """Insert `sku_hour` rows; returns how many were skipped as conflicts (the sku was
    already recorded at this hour by the other stream of the house)."""
    cols = ", ".join(ROW_COLUMNS)
    cur.execute(
        "CREATE TEMP TABLE tmp_rows (sku_id INT, min_price BIGINT, mkt_price BIGINT,"
        " median_price BIGINT, qty INT, n_auctions INT, n_bid_only INT, qty_5pct INT,"
        " qty_10pct INT, qty_25pct INT, sold_qty INT, sold_value BIGINT,"
        " sold_certain_qty INT, ambiguous_qty INT, cancelled_qty INT, expired_qty INT,"
        " new_qty INT, gap_minutes SMALLINT) ON COMMIT DROP"
    )
    _copy_frame(cur, "tmp_rows", rows.select("sku_id", *ROW_COLUMNS))
    insert = (  # constant column list, no user input
        f"INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, {cols})"  # noqa: S608
        f" SELECT %s, sku_id, %s, %s, {cols} FROM tmp_rows ON CONFLICT DO NOTHING"
    )
    cur.execute(insert, (house, ts, snapshot_id))
    conflicts = rows.height - cur.rowcount
    cur.execute("DROP TABLE tmp_rows")
    return conflicts


def store(
    conn: psycopg.Connection,
    *,
    house: int,
    kind: str,
    ts: datetime,
    fetched_at: datetime | None,
    n_rows: int,
    n_bytes: int | None,
    norm_path: str | None,
    rows: pl.DataFrame,
    levels: pl.DataFrame,
    item_ids: list[int],
    lifecycle: dict[str, Any] | None = None,
    flows_done: bool = False,
) -> tuple[int | None, int]:
    """Step 5 in one transaction. Returns `(snapshot_id, conflicts)`; `snapshot_id`
    is None when the snapshot was already recorded at this pipeline version."""
    prev = last_processed(conn, house, kind, before=ts)
    newest = last_processed(conn, house, kind)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT snapshot_id, pipeline_version FROM snapshot"
            " WHERE house_id = %s AND kind = %s AND ts = %s FOR UPDATE",
            (house, kind, ts),
        )
        existing = cur.fetchone()
        if existing is not None:
            if int(existing[1] or 0) >= PIPELINE_VERSION:
                return None, 0
            # Older pipeline version: replace its facts.
            cur.execute(
                "DELETE FROM sku_hour WHERE house_id = %s AND ts = %s AND snapshot_id = %s",
                (house, ts, existing[0]),
            )
            cur.execute("DELETE FROM snapshot WHERE snapshot_id = %s", (existing[0],))

        cur.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
        cur.execute(
            "INSERT INTO snapshot (house_id, kind, ts, prev_ts, fetched_at, n_rows, bytes,"
            " norm_path, processed_at, pipeline_version, flows_done, lifecycle)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now(), %s, %s, %s) RETURNING snapshot_id",
            (
                house,
                kind,
                ts,
                prev[0] if prev else None,
                fetched_at,
                n_rows,
                n_bytes,
                norm_path,
                PIPELINE_VERSION,
                flows_done,
                Jsonb(lifecycle) if lifecycle is not None else None,
            ),
        )
        snapshot_id = int(cur.fetchone()[0])  # type: ignore[index]

        conflicts = insert_hour_rows(cur, house, ts, snapshot_id, rows)

        if newest is None or ts >= newest[0]:
            cur.execute("DELETE FROM book_level WHERE house_id = %s AND kind = %s", (house, kind))
            cur.execute(
                "CREATE TEMP TABLE tmp_levels (sku_id INT, unit_price BIGINT, qty BIGINT,"
                " n_auctions INT) ON COMMIT DROP"
            )
            _copy_frame(cur, "tmp_levels", levels)
            if conflicts:
                # Skus the other stream lists at this hour: their book stays that stream's,
                # like their `sku_hour` row (spec 02 section 2). The key of `book_level` has
                # the price in it, so ON CONFLICT alone would keep levels at other prices.
                cur.execute(
                    "DELETE FROM tmp_levels l USING sku_hour h WHERE h.house_id = %s"
                    " AND h.ts = %s AND h.snapshot_id <> %s AND h.sku_id = l.sku_id"
                    " AND h.qty > 0",
                    (house, ts, snapshot_id),
                )
            cur.execute(
                "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
                " SELECT %s, %s, sku_id, unit_price, qty, n_auctions FROM tmp_levels"
                " ON CONFLICT DO NOTHING",
                (house, kind),
            )

        is_com = kind == "commodities"
        cur.execute(
            "UPDATE item SET is_commodity = %s"
            " WHERE item_id = ANY(%s) AND is_commodity IS DISTINCT FROM %s",
            (is_com, item_ids, is_com),
        )
    return snapshot_id, conflicts


def refresh_latest(conn: psycopg.Connection, house: int, kind: str) -> None:
    """Refresh the stream's `sku_latest` rows. The snapshot is committed by now, so a
    failure here is logged and leaves the market table one snapshot behind."""
    try:
        refresh_stream(conn, house, kind)
    except Exception:
        log.exception("sku_latest refresh of %s/%s failed", house, kind)


def stream_lock_key(house: int, kind: str) -> tuple[int, int]:
    return _LOCK_CLASS, house * 10 + KINDS.index(kind)


def try_lock_stream(conn: psycopg.Connection, house: int, kind: str) -> bool:
    """Session advisory lock on the stream; a replay holds it while it runs."""
    row = conn.execute("SELECT pg_try_advisory_lock(%s, %s)", stream_lock_key(house, kind))
    return bool(row.fetchone()[0])  # type: ignore[index]


def unlock_stream(conn: psycopg.Connection, house: int, kind: str) -> None:
    conn.execute("SELECT pg_advisory_unlock(%s, %s)", stream_lock_key(house, kind))


def load_state(
    data_dir: Path, house: int, kind: str, prev_ts: datetime | None
) -> tuple[pl.DataFrame | None, str]:
    """The state to diff against, and why: `first` (no earlier snapshot), `ok`, or
    `missing` / `stale` (the state file is absent or not from `prev_ts`: rebuilt as
    censored, no flows for this transition)."""
    if prev_ts is None:
        return None, "first"
    stored = state_files.read_state(state_files.state_path(data_dir, house, kind))
    if stored is None:
        return None, "missing"
    if stored.ts != prev_ts:
        return None, "stale"
    return stored.frame, "ok"


def lifecycle_step(
    state: pl.DataFrame | None,
    frame: pl.DataFrame,
    mapping: pl.DataFrame,
    prev_ts: datetime | None,
    ts: datetime,
    kind: str,
    params: LifecycleParams = DEFAULT_PARAMS,
) -> Any:
    """Step 4: the snapshot's rows with their sku, diffed against the state."""
    snap = frame.join(mapping, on=_KEYS, how="inner").select(
        "auction_id", "sku_id", "unit_price", "qty", "time_left"
    )
    return transition(
        state, snap, prev_ts if state is not None else None, ts,
        commodity=kind == "commodities", params=params,
    )  # fmt: skip


def process_frame(
    conn: psycopg.Connection,
    *,
    house: int,
    kind: str,
    ts: datetime,
    frame: pl.DataFrame,
    fetched_at: datetime | None,
    n_bytes: int | None,
    norm_path: Path | None,
    result: SnapshotResult,
    data_dir: Path,
) -> SnapshotResult:
    """Steps 2 (sku ids) to 6 for an already normalized frame. Skipped (`paused`) while
    a replay holds the stream; the archive keeps the snapshot for the next poll."""
    if (processed_version(conn, house, kind, ts) or 0) >= PIPELINE_VERSION:
        result.status = "already_done"
        return result
    if not try_lock_stream(conn, house, kind):
        result.status = "paused"
        log.info("%s/%s is being replayed; %s waits", house, kind, ts)
        return result
    try:
        t0 = time.perf_counter()
        mapping, result.new_skus, result.new_items = assign_skus(conn, frame, ts)
        t1 = time.perf_counter()
        metrics, levels = compute(frame, mapping)
        t2 = time.perf_counter()
        prev = last_processed(conn, house, kind, before=ts)
        newest = last_processed(conn, house, kind)
        prev_ts = prev[0] if prev else None
        state, state_status = load_state(data_dir, house, kind, prev_ts)
        if state_status in ("missing", "stale"):
            log.warning("state of %s/%s is %s; rebuilt as censored", house, kind, state_status)
        tr = lifecycle_step(state, frame, mapping, prev_ts, ts, kind)
        tr.diagnostics["state"] = state_status
        rows = merge_rows(metrics, tr.flows)
        t3 = time.perf_counter()
        item_ids = frame["item_id"].unique().to_list()
        snapshot_id, result.conflicts = store(
            conn,
            house=house,
            kind=kind,
            ts=ts,
            fetched_at=fetched_at,
            n_rows=frame.height,
            n_bytes=n_bytes,
            norm_path=str(norm_path) if norm_path else None,
            rows=rows,
            levels=levels,
            item_ids=item_ids,
            lifecycle=tr.diagnostics,
            flows_done=tr.flows is not None,
        )
        t4 = time.perf_counter()
        if snapshot_id is not None and (newest is None or ts >= newest[0]):
            state_files.write_state(state_files.state_path(data_dir, house, kind), tr.state, ts)
        t5 = time.perf_counter()
        if snapshot_id is not None and (newest is None or ts >= newest[0]):
            refresh_latest(conn, house, kind)
        t6 = time.perf_counter()
    finally:
        unlock_stream(conn, house, kind)
    result.timings.update(
        skus=t1 - t0,
        metrics=t2 - t1,
        lifecycle=t3 - t2,
        store=t4 - t3,
        state=t5 - t4,
        latest=t6 - t5,
    )
    result.n_rows, result.n_skus, result.n_levels = frame.height, metrics.height, levels.height
    result.snapshot_id = snapshot_id
    result.lifecycle = tr.diagnostics
    result.status = "processed" if snapshot_id is not None else "already_done"
    if result.conflicts:
        log.warning(
            "%d skus of %s/%s at %s were already recorded by the other stream",
            result.conflicts, house, kind, ts,
        )  # fmt: skip
    return result


class UnreadableBodyError(RuntimeError):
    """A 200 response whose body is not JSON; the snapshot is fetched again."""


def ingest(
    conn: psycopg.Connection,
    root: Path,
    *,
    house: int,
    kind: Kind,
    ts: datetime,
    body: bytes,
    fetched_at: datetime | None,
    write_raw: bool = True,
) -> SnapshotResult:
    """Full pipeline for a body fetched from the API (or re-read from the raw archive
    with `write_raw=False`). Schema drift is recorded and reported, not raised."""
    result = SnapshotResult(house=house, kind=kind, ts=ts, status="processed")
    if (processed_version(conn, house, kind, ts) or 0) >= PIPELINE_VERSION:
        result.status = "already_done"
        return result
    t0 = time.perf_counter()
    doc: Any = None
    try:
        doc = orjson.loads(body)
    except orjson.JSONDecodeError as exc:
        if write_raw:
            # A cut-off or garbled transfer (P13 drill): nothing is archived, so
            # If-Modified-Since stays put and the next poll fetches the snapshot again.
            raise UnreadableBodyError(f"body is not valid JSON ({len(body)} bytes): {exc}") from exc
    if write_raw:
        archive.write_raw_json(root, house, kind, ts, body)
    t1 = time.perf_counter()
    prev = last_processed(conn, house, kind, before=ts)
    try:
        if doc is None:
            # An archived body that cannot be read: recorded as drift, so recovery
            # skips it instead of failing on every poll.
            raise SchemaDriftError("archived body is not valid JSON")
        frame, stats = normalize(
            doc,
            kind,
            prev_n_rows=prev[1] if prev else None,
            prev_gap_min=gap_minutes(prev[0], ts) if prev else None,
            max_gap_min=DEFAULT_PARAMS.max_gap_min,
        )
    except SchemaDriftError as exc:
        return _record_drift(conn, result, str(exc))
    t2 = time.perf_counter()
    result.stats = stats.as_dict()
    _record_normalize_counters(conn, house, kind, ts, stats)
    norm_path = archive.write_norm(root, house, kind, ts, frame)
    t3 = time.perf_counter()
    result.timings.update(archive_json=t1 - t0, normalize=t2 - t1, archive_norm=t3 - t2)
    return process_frame(
        conn,
        house=house,
        kind=kind,
        ts=ts,
        frame=frame,
        fetched_at=fetched_at,
        n_bytes=len(body),
        norm_path=norm_path,
        result=result,
        data_dir=root.parent,
    )


def _record_drift(conn: psycopg.Connection, result: SnapshotResult, error: str) -> SnapshotResult:
    """The snapshot cannot be processed, now or later: a `schema_drift` diagnostic, which
    also makes recovery skip its archived body (`drift_recorded`)."""
    result.status, result.error = "drift", error
    record_diagnostic(
        conn,
        "schema_drift",
        {"kind": result.kind, "ts": result.ts.astimezone(UTC).isoformat(), "error": error},
        house_id=result.house,
        ok=False,
    )
    log.error("schema drift in %s/%s at %s: %s", result.house, result.kind, result.ts, error)
    return result


def read_norm(path: Path) -> pl.DataFrame:
    """A normalized file with one row per auction id: files written before P15 can hold
    an auction twice (spec 01 section 4)."""
    return resolve_repeated_ids(archive.read_norm(path))[0]


def _record_normalize_counters(
    conn: psycopg.Connection, house: int, kind: str, ts: datetime, stats: NormalizeStats
) -> None:
    """Counters the specs ask to watch (spec 03 section 1): only written when non-zero,
    so the table does not grow every hour."""
    flagged = {
        "qty_gt1_auctions": stats.qty_gt1_auctions,
        "duplicate_ids": stats.duplicate_ids,
        "unknown_keys": sum(stats.unknown_keys.values()),
    }
    if any(flagged.values()):
        record_diagnostic(
            conn,
            "normalize_counters",
            {"kind": kind, "ts": ts.astimezone(UTC).isoformat(), **stats.as_dict()},
            house_id=house,
            ok=False,
        )


Step = Callable[[], SnapshotResult]


def recover(
    conn: psycopg.Connection,
    root: Path,
    house: int,
    kind: Kind,
    limit: int | None = None,
    logged: Callable[[Step], SnapshotResult] = lambda step: step(),
) -> list[SnapshotResult]:
    """Process archived snapshots newer than the stream's last processed one, oldest
    first: from the normalized file when it exists and can be read, else from the raw
    body (unless that body was already found to drift; one that cannot be decoded is
    recorded as drift here). This is how a crash between archive and commit is
    recovered. With `limit`, at most that many are handled; when more are left, the
    list ends with a `waiting` result for the next one, which was not touched.
    `logged` runs the processing of one snapshot (the poller logs it as a `pipeline`
    job, like a body processed straight from the fetch)."""
    last = last_processed(conn, house, kind)
    after = last[0] if last else None
    results: list[SnapshotResult] = []
    norms = {s.ts: s for s in archive.list_snapshots(root, "norm", house, kind, after=after)}
    raws = {s.ts: s for s in archive.list_snapshots(root, "json", house, kind, after=after)}
    for ts in sorted(norms.keys() | raws.keys()):
        if limit is not None and len(results) >= limit:
            results.append(SnapshotResult(house=house, kind=kind, ts=ts, status="waiting"))
            break
        raw = raws.get(ts)
        fetched_at = (
            datetime.fromtimestamp(raw.path.stat().st_mtime, UTC) if raw is not None else None
        )
        frame: pl.DataFrame | None = None
        if ts in norms:
            try:
                frame = read_norm(norms[ts].path)
            except (pl.exceptions.PolarsError, OSError):
                if raw is None:
                    raise  # nothing to fall back on: the stream's error until it is removed
                log.exception(
                    "normalized file of %s/%s %s cannot be read; using the raw body",
                    house, kind, ts,
                )  # fmt: skip
        if frame is not None:
            log.info("recovering %s/%s %s from the normalized archive", house, kind, ts)
            step: Step = partial(
                process_frame,
                conn,
                house=house,
                kind=kind,
                ts=ts,
                frame=frame,
                fetched_at=fetched_at,
                n_bytes=archive.raw_json_size(raw.path) if raw else None,
                norm_path=norms[ts].path,
                result=SnapshotResult(house=house, kind=kind, ts=ts, status="processed"),
                data_dir=root.parent,
            )
        elif raw is not None and not drift_recorded(conn, house, kind, ts):
            log.info("recovering %s/%s %s from the raw archive", house, kind, ts)
            try:
                body = archive.read_raw_json(raw.path)
            except zstandard.ZstdError as exc:
                # A damaged file stays damaged: one lost snapshot, recorded once, instead
                # of a recovery that fails on every poll and holds the stream's later ones.
                lost = SnapshotResult(house=house, kind=kind, ts=ts, status="drift")
                step = partial(_record_drift, conn, lost, f"archived body cannot be decoded: {exc}")
            else:
                step = partial(
                    ingest,
                    conn,
                    root,
                    house=house,
                    kind=kind,
                    ts=ts,
                    body=body,
                    fetched_at=fetched_at,
                    write_raw=False,
                )
        else:
            continue
        results.append(logged(step))
        if results[-1].status == "paused":
            break  # a replay holds the stream; keep time order, retry next poll
    return results
