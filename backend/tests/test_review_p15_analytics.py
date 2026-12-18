"""P15 review, area E (statistics, seasonality, forecast): one test per finding of
`docs/plan/review-P15.md`. Each failed before its fix for the reason the finding names."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from fah.analytics import latest, rollup, stats_job
from fah.db.migrate import migrate
from tests.synth_house import SkuSpec, seed

END = datetime(2026, 12, 22, 12, 3, tzinfo=UTC)
HOUR = timedelta(hours=1)
COMM = [SkuSpec(1, 20, 80_000, sold_per_hour=1), SkuSpec(3, 20, 3_000, sold_per_hour=1)]
AUCT = [SkuSpec(2, 20, 2_000_000, sold_per_hour=1), SkuSpec(4, 20, 9_000, sold_per_hour=1)]


def _split_house(db: psycopg.Connection) -> None:
    """A house whose two streams both end an hour before `END`."""
    migrate(db)
    seed(db, END - HOUR, 20 * 24, COMM, kind="commodities")
    seed(db, END - HOUR, 20 * 24, AUCT, kind="auctions", seed=2)


# ---------------------------------------------------------------- E-1


@pytest.mark.db
def test_statistics_are_due_again_when_the_second_stream_arrives(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    """E-1. A house's two streams carry the same snapshot time. When the second was
    processed a poll cycle after the first, the statistics had already run for that
    time and were "not due", so its skus kept the previous hour's numbers."""
    _split_house(db)
    rollup.rollup_range(db, (END - timedelta(days=21)).date(), END.date(), pad_days=1)
    stats_job.run_stats(db, (111,), tmp_path, seasonal=False, full="all")
    assert not stats_job.stats_due(db, 111)

    seed(db, END, 1, COMM, kind="commodities", seed=5)  # fetched and processed first
    assert stats_job.stats_due(db, 111)
    stats_job.run_stats(db, (111,), tmp_path, seasonal=False, full="none")
    assert not stats_job.stats_due(db, 111)

    seed(db, END, 1, AUCT, kind="auctions", seed=6)  # the other stream, 29 s later
    assert stats_job.stats_due(db, 111)
    stats_job.run_stats(db, (111,), tmp_path, seasonal=False, full="none")
    assert not stats_job.stats_due(db, 111)
    assert db.execute("SELECT count(*) FROM job_run WHERE job = 'stats'").fetchone() == (3,)
    naive = db.execute(  # the auction sku is priced at the newest time: a band from it
        "SELECT forecast->'naive' IS NOT NULL FROM sku_stats WHERE house_id = 111 AND sku_id = 2"
    ).fetchone()
    assert naive == (True,)


@pytest.mark.db
def test_rates_are_due_again_when_the_second_stream_arrives(db: psycopg.Connection) -> None:
    """E-1, the same for the sales rates of `sku_latest`: the late stream's rows kept
    rates computed before its snapshot, marked as of the house's newest time."""
    _split_house(db)
    latest.refresh_all(db)
    assert not latest.rates_due(db, 111)

    seed(db, END, 1, COMM, kind="commodities", seed=5)
    latest.refresh_stream(db, 111, "commodities")
    assert latest.run_rates(db, (111,))
    assert not latest.rates_due(db, 111)

    seed(db, END, 1, AUCT, kind="auctions", seed=6)
    latest.refresh_stream(db, 111, "auctions")
    assert latest.rates_due(db, 111)
    assert latest.run_rates(db, (111,))
    got = db.execute(
        "SELECT l.sold_per_day = r.sold_per_day, l.covered_hours = r.covered_hours,"
        " l.rates_as_of FROM sku_latest l JOIN sales_rates(111, %s, 7) r USING (sku_id)"
        " WHERE l.house_id = 111 ORDER BY l.sku_id",
        (END,),
    ).fetchall()
    assert got == [(True, True, END)] * 4
    assert not latest.rates_due(db, 111)
