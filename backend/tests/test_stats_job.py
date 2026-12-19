"""P07 task 3: the statistics job on a synthetic house."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
import pytest

from fah.analytics import rollup, stats_job
from fah.db.migrate import migrate
from tests.synth_house import SkuSpec, seed

pytestmark = pytest.mark.db

END = datetime(2026, 12, 21, 4, 3, tzinfo=UTC)  # Monday 05:03 realm time


def _stats(db: psycopg.Connection) -> dict[int, dict[str, Any]]:
    cur = db.execute("SELECT * FROM sku_stats WHERE house_id = 111")
    names = [d.name for d in cur.description or []]
    return {r[1]: dict(zip(names, r, strict=True)) for r in cur.fetchall()}


def test_job_on_synthetic_house(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    skus = [
        SkuSpec(1, 40, 2_000_000, amp=0.10, sold_per_hour=2),  # tier A, weekly cycle
        SkuSpec(2, 2, 50_000, sold_per_hour=1),  # two days: no statistics
        SkuSpec(3, 14, 80_000, amp=0.05, drift=-0.01, sold_per_hour=1),  # daily cycle
        SkuSpec(4, 40, 3_000, noise=0.01, p_missing=0.1),  # flat, never sells
    ]
    seed(db, END, 41 * 24, skus)
    rollup.rollup_range(db, (END - timedelta(days=42)).date(), END.date(), pad_days=1)
    detail = stats_job.run_house(db, 111, tmp_path)  # 05:03 Monday: seasonality, full all
    assert detail["seasonality"]["weekly"] == 2
    assert detail["seasonality"]["daily"] == 1
    assert detail["full_residuals"]["skus"] == 4
    st = _stats(db)
    assert set(st) == {1, 2, 3, 4}
    a, two, d, flat = st[1], st[2], st[3], st[4]
    assert a["tier"] == "A" and a["seas_kind"] == "weekly"
    assert abs(a["fv"] - 2_000_000) / 2_000_000 < 0.03
    assert 0.17 <= a["seas_amp"] <= 0.21
    assert a["seas_consistency"] > 0.9
    assert set(a["forecast"]) == {"6", "24", "72", "168", "naive", "level"}
    assert abs(a["forecast"]["level"] - math.log(2_000_000)) < 0.25  # cycle trades price from it
    f6 = a["forecast"]["6"]
    assert f6["p10"] < f6["p25"] < f6["p50"] < f6["p75"] < f6["p90"]
    assert a["flags"]["insufficient"] == []
    assert a["flags"]["forecast_skill"] == {"6": False, "24": False, "72": False, "168": False}
    # two days of data: no statistic at all
    assert two["fv"] is None and two["vol"] is None and two["z"] is None
    assert two["slope_7d"] is None and two["seas_kind"] is None and two["tier"] == "D"
    assert {"fv", "vol", "z", "slope_7d", "slope_14d", "sold_per_day", "seasonality"} <= set(
        two["flags"]["insufficient"]
    )
    assert d["seas_kind"] == "daily" and 0 <= d["seas_buy_how"] < 24
    assert d["slope_7d"] == pytest.approx(-0.01, abs=0.01)
    assert flat["tier"] == "D" and flat["days_of_supply"] is None
    assert db.execute("SELECT count(*) FROM seasonal_profile WHERE house_id = 111").fetchone() == (
        3 * 168,
    )
    cache = pl.read_parquet(tmp_path / "forecast" / "111.parquet")
    assert cache.filter(pl.col("r").is_null()).height > 0  # pending forecasts
    n_resolved = cache["r"].count()

    # the next hour: pending forecasts of 6 hours ago resolve; nothing recomputed
    seed(db, END + timedelta(hours=1), 1, skus, seed=9)
    assert stats_job.stats_due(db, 111)
    d2 = stats_job.run_house(db, 111, tmp_path)
    assert "seasonality" not in d2 and "full_residuals" not in d2
    cache2 = pl.read_parquet(tmp_path / "forecast" / "111.parquet")
    assert cache2["r"].count() > n_resolved
    assert _stats(db)[1]["seas_kind"] == "weekly"  # carried from seasonal_summary
    assert not stats_job.stats_due(db, 111)

    # weekly skill and calibration, then the next run reads the factors and flags
    q = stats_job.run_quality(db, 111, tmp_path)
    assert set(q["tiers"]["A"]) == {"6", "24", "72", "168"}
    assert q["tiers"]["A"]["24"]["n"] > 0
    row = db.execute(
        "SELECT ok, result FROM diagnostic WHERE name = 'forecast_quality' AND house_id = 111"
    ).fetchone()
    assert row is not None and row[1]["tiers"]["A"]["6"]["n"] == q["tiers"]["A"]["6"]["n"]
    assert not stats_job.quality_due(db, 111)


def test_seasonality_counts_today_among_the_ten_covered_days(db: psycopg.Connection) -> None:
    """Spec 06 section 4, step 4: "Count the covered days in the last 30 days. Fewer
    than 10: no seasonality." The daily run picks its skus from the stored days and
    today is not stored yet: nine stored covered days and a covered today are ten.
    (P15, area K: the suite passed when the run asked for ten stored days.) Sku 1 has
    nine full days and today, sku 2 eight and today."""
    migrate(db)
    end = datetime(2026, 12, 21, 22, 3, tzinfo=UTC)  # 23:03 realm time: 24 snapshots today
    skus = [SkuSpec(1, 10, 2_000_000, amp=0.10), SkuSpec(2, 9, 2_000_000, amp=0.10)]
    seed(db, end, 11 * 24, skus)
    rollup.rollup_range(db, (end - timedelta(days=12)).date(), end.date(), pad_days=1)
    covered = db.execute(
        "SELECT sku_id, count(*) FROM sku_day WHERE house_id = 111 AND n_snapshots >= 12"
        " AND day < '2026-12-21' GROUP BY 1 ORDER BY 1"
    ).fetchall()
    assert covered == [(1, 9), (2, 8)]
    out = stats_job.run_seasonality(db, 111, end, 0.05)
    assert out == {"examined": 1, "weekly": 0, "daily": 1}
    rows = db.execute("SELECT sku_id, seas_kind FROM seasonal_summary WHERE house_id = 111")
    assert rows.fetchall() == [(1, "daily")]
