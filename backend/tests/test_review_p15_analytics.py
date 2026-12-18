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


# ---------------------------------------------------------------- E-2, E-4

MONDAY = datetime(2026, 12, 21, 4, 3, tzinfo=UTC)  # Monday 05:03 realm time


@pytest.mark.db
def test_the_daily_runs_are_not_repeated_while_no_sku_has_a_profile(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    """E-2. The daily seasonal run was known as done by the rows it wrote. In a house's
    first days it writes none, so it ran again at every hourly run from 05:00, and the
    full residual recompute (on Mondays of every sku) ran with it every hour."""
    migrate(db)
    skus = [SkuSpec(i, 6, 50_000 + i, sold_per_hour=2) for i in range(1, 5)]  # 6 days old
    seed(db, MONDAY, 6 * 24, skus)
    rollup.rollup_range(db, (MONDAY - timedelta(days=7)).date(), MONDAY.date(), pad_days=1)
    first = stats_job.run_house(db, 111, tmp_path)
    assert first["seasonality"] == {"examined": 0, "weekly": 0, "daily": 0}
    assert first["full_residuals"]["skus"] == 4  # Monday: every sku
    assert db.execute("SELECT count(*) FROM seasonal_summary").fetchone() == (0,)
    for k in range(1, 4):  # 06:03, 07:03 and 08:03 realm time
        seed(db, MONDAY + k * HOUR, 1, skus, seed=10 + k)
        later = stats_job.run_house(db, 111, tmp_path)
        assert "seasonality" not in later and "full_residuals" not in later, (k, later)
    # the next day from 05:00 on: both again, the recompute for tiers A and B only
    seed(db, MONDAY + 24 * HOUR, 20, skus, seed=20)
    tuesday = stats_job.run_house(db, 111, tmp_path)
    assert "seasonality" in tuesday and "full_residuals" in tuesday


@pytest.mark.db
def test_a_recompute_that_failed_is_repeated_by_the_next_run(
    db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E-4. The seasonal rows are stored before the residual recompute starts. A run
    that died during the recompute was retried with "the seasonal run is done" and
    skipped the recompute: Monday's recompute of every sku was lost for a week."""
    migrate(db)
    skus = [SkuSpec(1, 40, 2_000_000, amp=0.10, sold_per_hour=2), SkuSpec(4, 40, 3_000, noise=0.01)]
    seed(db, MONDAY, 41 * 24, skus)
    rollup.rollup_range(db, (MONDAY - timedelta(days=42)).date(), MONDAY.date(), pad_days=1)

    def killed(*a: object, **k: object) -> None:
        raise RuntimeError("killed during the recompute (deploy, out of memory)")

    with monkeypatch.context() as m:
        m.setattr(stats_job, "full_residuals", killed)
        with pytest.raises(RuntimeError, match="killed"):
            stats_job.run_house(db, 111, tmp_path)
    assert stats_job.stats_due(db, 111)  # nothing stored: the same hour is run again
    retry = stats_job.run_house(db, 111, tmp_path)
    assert retry["full_residuals"]["skus"] == 2  # Monday: every sku
    assert "seasonality" not in retry  # that part had finished
    again = stats_job.run_house(db, 111, tmp_path)
    assert "seasonality" not in again and "full_residuals" not in again
