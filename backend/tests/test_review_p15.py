"""Regression tests for defects found by the P15 review (docs/plan/review-P15.md)."""

from __future__ import annotations

from datetime import UTC, datetime

import polars as pl
import psycopg
import pytest

from fah.analytics.latest import refresh_all
from fah.db.migrate import migrate
from fah.pipeline.lifecycle import FLOW_COLUMNS
from fah.pipeline.metrics import METRIC_COLUMNS
from fah.pipeline.run import ROW_COLUMNS, merge_rows


def test_merge_rows_of_a_stream_that_stays_empty() -> None:
    """A stream with no listing in two snapshots running has an empty flows frame;
    `merge_rows` raised ValueError and the poller's recovery then blocked the stream."""
    metrics = pl.DataFrame(schema={"sku_id": pl.Int32, **dict.fromkeys(METRIC_COLUMNS, pl.Int64)})
    flows = pl.DataFrame(schema={"sku_id": pl.Int32, **dict.fromkeys(FLOW_COLUMNS, pl.Int64)})
    rows = merge_rows(metrics, flows)
    assert rows.height == 0
    assert rows.columns == ["sku_id", *ROW_COLUMNS]


@pytest.mark.db
def test_sku_latest_when_a_sku_is_in_both_streams(db: psycopg.Connection) -> None:
    """Spec 02 section 2: a sku in both streams of a house is skipped for the second
    stream. Without ON CONFLICT the second stream's refresh failed on the primary key
    and its market rows froze."""
    migrate(db)
    streams = (("auctions", datetime(2026, 12, 15, 12, 3, tzinfo=UTC), (1,)),
               ("commodities", datetime(2026, 12, 15, 12, 5, tzinfo=UTC), (1, 2)))  # fmt: skip
    for kind, ts, skus in streams:
        sid = db.execute(
            "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, %s, %s, now())"
            " RETURNING snapshot_id",
            (kind, ts),
        ).fetchone()[0]  # type: ignore[index]
        db.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
        for sku in skus:
            db.execute(
                "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
                " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct)"
                " VALUES (111, %s, %s, %s, 100, 100, 100, 5, 1, 0, 5, 5, 5)",
                (sku, ts, sid),
            )
    refresh_all(db)
    rows = db.execute("SELECT sku_id, kind FROM sku_latest ORDER BY 1").fetchall()
    assert rows == [(1, "auctions"), (2, "commodities")]
