"""H2: the chart's "All" range once hourly rows are older than the retention."""

from __future__ import annotations

from datetime import timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_api_market import T, _get, mapi  # noqa: F401

pytestmark = pytest.mark.db


def _days(db: psycopg.Connection, sku: int, n: int) -> None:
    db.execute(
        "INSERT INTO sku_day (house_id, sku_id, day, open_mkt, close_mkt, low_mkt, high_mkt,"
        " median_mkt, low_min, avg_qty, sold_qty, sold_value, expired_qty, cancelled_qty,"
        " new_qty, n_snapshots) SELECT 111, %s, %s::date - k, 100, 100, 90, 110, 100, 90, 5, 1,"
        " 100, 0, 0, 1, 24 FROM generate_series(0, %s) k",
        (sku, T.date(), n - 1),
    )


def test_all_range_shows_the_daily_history_before_the_hourly_rows(
    mapi: TestClient, db: psycopg.Connection
) -> None:
    """Sku 1 has 61 hourly rows (2.5 days) and 200 days in `sku_day` (kept for ever, spec
    02 section 7). The chart's "All" tab sends no `from`."""
    _days(db, 1, 200)
    body = _get(mapi, "/api/sku/1/history")
    first = body["points"][0]["ts"]
    assert first < (T - timedelta(days=100)).isoformat(), (body["res"], first, len(body["points"]))


def test_a_sku_with_daily_history_only_has_a_chart(mapi: TestClient, db: psycopg.Connection) -> None:
    """Sku 6 was listed months ago: its hourly rows are gone, 200 days are in `sku_day`."""
    _days(db, 6, 200)
    body = _get(mapi, "/api/sku/6/history")
    assert body["points"], body
