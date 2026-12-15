"""Process one stream snapshot (spec 03 section 5, steps 1 to 3 and 5; flows are P04).

This is the database layer around the pure functions in `normalize` and `metrics`.
A snapshot is recorded exactly once per `PIPELINE_VERSION`: the `snapshot` row, its
`sku_hour` rows, the stream's `book_level` rows and `item.is_commodity` are written in
one transaction, so a failure leaves nothing and the next poll retries from the archive.
"""

from __future__ import annotations

import logging
import resource
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import psycopg

from fah.collector import archive
from fah.db.jobs import record_diagnostic
from fah.pipeline.metrics import METRIC_COLUMNS, book_levels, sku_metrics
from fah.pipeline.normalize import Kind, NormalizeStats, SchemaDriftError, normalize

log = logging.getLogger(__name__)

PIPELINE_VERSION = 1

_KEYS = ["item_id", "bonus_key"]


@dataclass
class SnapshotResult:
    house: int
    kind: str
    ts: datetime
    status: str  # processed | already_done | drift
    snapshot_id: int | None = None
    n_rows: int = 0
    n_skus: int = 0
    n_levels: int = 0
    new_skus: int = 0
    new_items: int = 0
    conflicts: int = 0  # sku_hour rows skipped because the other stream had the sku
    timings: dict[str, float] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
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
            "error": self.error,
        }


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
        cur.execute(
            "INSERT INTO sku (item_id, bonus_key, first_seen)"
            " SELECT item_id, bonus_key, %s FROM tmp_keys ON CONFLICT DO NOTHING",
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
    metrics: pl.DataFrame,
    levels: pl.DataFrame,
    item_ids: list[int],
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
            " norm_path, processed_at, pipeline_version)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now(), %s) RETURNING snapshot_id",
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
            ),
        )
        snapshot_id = int(cur.fetchone()[0])  # type: ignore[index]

        cols = ", ".join(METRIC_COLUMNS)
        cur.execute(
            "CREATE TEMP TABLE tmp_metrics (sku_id INT, min_price BIGINT, mkt_price BIGINT,"
            " median_price BIGINT, qty INT, n_auctions INT, n_bid_only INT, qty_5pct INT,"
            " qty_10pct INT, qty_25pct INT) ON COMMIT DROP"
        )
        _copy_frame(cur, "tmp_metrics", metrics)
        insert_hour = (  # constant column list, no user input
            f"INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, {cols})"  # noqa: S608
            f" SELECT %s, sku_id, %s, %s, {cols} FROM tmp_metrics ON CONFLICT DO NOTHING"
        )
        cur.execute(insert_hour, (house, ts, snapshot_id))
        conflicts = metrics.height - cur.rowcount

        if newest is None or ts >= newest[0]:
            cur.execute("DELETE FROM book_level WHERE house_id = %s AND kind = %s", (house, kind))
            cur.execute(
                "CREATE TEMP TABLE tmp_levels (sku_id INT, unit_price BIGINT, qty BIGINT,"
                " n_auctions INT) ON COMMIT DROP"
            )
            _copy_frame(cur, "tmp_levels", levels)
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
) -> SnapshotResult:
    """Steps 2 (sku ids) to 5 for an already normalized frame."""
    t0 = time.perf_counter()
    mapping, result.new_skus, result.new_items = assign_skus(conn, frame, ts)
    t1 = time.perf_counter()
    metrics, levels = compute(frame, mapping)
    t2 = time.perf_counter()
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
        metrics=metrics,
        levels=levels,
        item_ids=item_ids,
    )
    t3 = time.perf_counter()
    result.timings.update(skus=t1 - t0, metrics=t2 - t1, store=t3 - t2)
    result.n_rows, result.n_skus, result.n_levels = frame.height, metrics.height, levels.height
    result.snapshot_id = snapshot_id
    result.status = "processed" if snapshot_id is not None else "already_done"
    if result.conflicts:
        log.warning(
            "%d skus of %s/%s at %s were already recorded by the other stream",
            result.conflicts, house, kind, ts,
        )  # fmt: skip
    return result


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
    if write_raw:
        archive.write_raw_json(root, house, kind, ts, body)
    t1 = time.perf_counter()
    prev = last_processed(conn, house, kind, before=ts)
    try:
        frame, stats = normalize(body, kind, prev_n_rows=prev[1] if prev else None)
    except SchemaDriftError as exc:
        result.status, result.error = "drift", str(exc)
        record_diagnostic(
            conn,
            "schema_drift",
            {"kind": kind, "ts": ts.astimezone(UTC).isoformat(), "error": str(exc)},
            house_id=house,
            ok=False,
        )
        log.error("schema drift in %s/%s at %s: %s", house, kind, ts, exc)
        return result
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
    )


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


def recover(conn: psycopg.Connection, root: Path, house: int, kind: Kind) -> list[SnapshotResult]:
    """Process archived snapshots newer than the stream's last processed one, oldest
    first: from the normalized file when it exists, else from the raw body (unless that
    body was already found to drift). This is how a crash between archive and commit
    is recovered."""
    last = last_processed(conn, house, kind)
    after = last[0] if last else None
    results: list[SnapshotResult] = []
    norms = {s.ts: s for s in archive.list_snapshots(root, "norm", house, kind, after=after)}
    raws = {s.ts: s for s in archive.list_snapshots(root, "json", house, kind, after=after)}
    for ts in sorted(norms.keys() | raws.keys()):
        raw = raws.get(ts)
        fetched_at = (
            datetime.fromtimestamp(raw.path.stat().st_mtime, UTC) if raw is not None else None
        )
        if ts in norms:
            log.info("recovering %s/%s %s from the normalized archive", house, kind, ts)
            result = SnapshotResult(house=house, kind=kind, ts=ts, status="processed")
            results.append(
                process_frame(
                    conn,
                    house=house,
                    kind=kind,
                    ts=ts,
                    frame=archive.read_norm(norms[ts].path),
                    fetched_at=fetched_at,
                    n_bytes=archive.raw_json_size(raw.path) if raw else None,
                    norm_path=norms[ts].path,
                    result=result,
                )
            )
        elif raw is not None and not drift_recorded(conn, house, kind, ts):
            log.info("recovering %s/%s %s from the raw archive", house, kind, ts)
            results.append(
                ingest(
                    conn,
                    root,
                    house=house,
                    kind=kind,
                    ts=ts,
                    body=archive.read_raw_json(raw.path),
                    fetched_at=fetched_at,
                    write_raw=False,
                )
            )
    return results
