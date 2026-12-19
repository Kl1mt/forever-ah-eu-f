"""Spec 04 section 6: sales rates, with the worked example."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from fah.db.migrate import migrate

pytestmark = pytest.mark.db

T = datetime(2026, 12, 22, 12, 3, tzinfo=UTC)


def _snapshots(conn: psycopg.Connection, flows: list[bool], kind: str = "commodities") -> list[int]:
    """One snapshot per hour ending at T; `flows[i]` for the i-th (oldest first)."""
    ids = []
    n = len(flows)
    for i, f in enumerate(flows):
        ts = T - timedelta(hours=n - 1 - i)
        conn.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
        row = conn.execute(
            "INSERT INTO snapshot (house_id, kind, ts, prev_ts, flows_done)"
            " VALUES (111, %s, %s, %s, %s) RETURNING snapshot_id",
            (kind, ts, ts - timedelta(hours=1), f),
        ).fetchone()
        assert row is not None
        ids.append(int(row[0]))
    return ids


def _row(
    conn: psycopg.Connection, sid: int, sku: int, sold: int, value: int, lost: int = 0
) -> None:
    conn.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, qty, n_auctions, n_bid_only,"
        " qty_5pct, qty_10pct, qty_25pct, sold_qty, sold_value, sold_certain_qty,"
        " ambiguous_qty, cancelled_qty, expired_qty, new_qty, gap_minutes)"
        " SELECT 111, %s, ts, %s, 1, 1, 0, 1, 1, 1, %s, %s, 0, 0, %s, 0, 0, 60"
        " FROM snapshot WHERE snapshot_id = %s",
        (sku, sid, sold, value, lost, sid),
    )


def _rates(conn: psycopg.Connection, sku: int, as_of: datetime = T) -> dict[str, Any]:
    cur = conn.execute("SELECT * FROM sales_rates(111, %s, 7, %s)", (as_of, sku))
    names = [d.name for d in cur.description or []]
    row = cur.fetchone()
    assert row is not None
    return dict(zip(names, row, strict=True))


def test_worked_example(db: psycopg.Connection) -> None:
    migrate(db)
    # 168 hours in the window; 8 transitions without flows, 160 with
    flows = [True] * 168
    for i in range(10, 18):
        flows[i] = False
    ids = _snapshots(db, [True, *flows])  # one more before the window: the sku's first row
    _row(db, ids[0], 1, 0, 0)
    with_flows = [sid for sid, f in zip(ids[1:], flows, strict=True) if f]
    # 90 hours with rows: 400 units for 41,000 copper, 100 units lost
    for k, sid in enumerate(with_flows[:90]):
        sold, value = (5, 512) if k < 40 else (4, 410)  # 400 units, 40,980 copper
        _row(db, sid, 1, sold, value + (20 if k == 0 else 0), lost=100 if k == 0 else 0)
    r = _rates(db, 1)
    assert r["covered_hours"] == 160.0
    assert (r["sold_qty"], r["sold_value"]) == (400, 41_000)
    assert r["sold_per_day"] == pytest.approx(60.0)
    assert r["gold_per_day"] == pytest.approx(6_150.0)
    assert r["avg_sale_price"] == 103  # 102.5 rounded half up
    assert r["sell_through"] == pytest.approx(400 / 500)


def test_young_sku_and_insufficient_coverage(db: psycopg.Connection) -> None:
    migrate(db)
    ids = _snapshots(db, [True] * 168)
    # first row 60 hours before T: 59 transitions after it, under 48? no: 59 >= 48
    for sid in ids[-60:]:
        _row(db, sid, 2, 1, 100)
    r = _rates(db, 2)
    assert r["covered_hours"] == 59.0
    assert r["sold_per_day"] == pytest.approx(60 / 59 * 24)
    # first row 40 hours before T: too little observed, no rates
    for sid in ids[-40:]:
        _row(db, sid, 3, 1, 100)
    r = _rates(db, 3)
    assert r["covered_hours"] == 39.0
    assert r["sold_per_day"] is None and r["avg_sale_price"] is None
    assert r["sell_through"] is None and r["sold_qty"] == 40
    # nothing after as_of is read
    r = _rates(db, 2, as_of=T - timedelta(hours=30))
    assert r["sold_qty"] == 30 and r["covered_hours"] == 29.0


def test_covered_hours_come_from_the_sku_s_own_stream(db: psycopg.Connection) -> None:
    """Section 6: `covered_hours` sums the transitions "of the sku's stream (`snapshot`
    rows of that house and kind)". (P15, area B: no test with two streams.) The
    commodities stream has 100 transitions with flows after the sku's first row, the
    auctions stream of the same house and hours only 50."""
    migrate(db)
    com = _snapshots(db, [True] * 101)
    auc = _snapshots(db, [True, *([True, False] * 50)], kind="auctions")
    _row(db, com[0], 1, 0, 0)
    _row(db, com[-1], 1, 10, 1_000)
    _row(db, auc[0], 2, 0, 0)
    _row(db, auc[-2], 2, 5, 500)
    r1, r2 = _rates(db, 1), _rates(db, 2)
    assert (r1["kind"], r1["covered_hours"]) == ("commodities", 100.0)
    assert (r2["kind"], r2["covered_hours"]) == ("auctions", 50.0)
    assert r1["sold_per_day"] == pytest.approx(10 / 100 * 24)
    assert r2["sold_per_day"] == pytest.approx(5 / 50 * 24)
    assert (r1["gold_per_day"], r2["gold_per_day"]) == (240.0, 240.0)
