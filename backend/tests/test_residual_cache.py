"""The residual cache in parts (spec 02 section 3, spec 06 section 5): the take-over of the
single file, runs killed halfway, and the same numbers as from the whole table."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import psycopg
import pytest
from polars.testing import assert_frame_equal

from fah.analytics import forecast as fc
from fah.analytics import quality, rollup, stats_job
from fah.db.migrate import migrate
from tests.synth_house import SkuSpec, seed

END = datetime(2026, 12, 22, 12, 3, tzinfo=UTC)
A = 500_000  # as-of slot
KEY = ["sku_id", "h", "u"]
SKUS = [5, 99, 100, 250, 3199, 3205, 9999]  # parts 0, 0, 1, 2, 31, 0, 3


def _table(hours: int = 20 * 24) -> pl.DataFrame:
    """Shuffled, as the old file was in no order; sku 9999 has too few rows of its own."""
    rng = np.random.default_rng(3)
    frames = []
    for sku in SKUS:
        for h in fc.HORIZONS:
            u = np.arange(A - (30 if sku == 9999 else hours), A + 1)
            r = np.where(u + h <= A, rng.normal(0, 0.1, len(u)), np.nan)
            frames.append(
                pl.DataFrame(
                    {"sku_id": sku, "h": h, "u": u, "yhat": 9.0, "ynaive": 9.0, "r": r, "rn": r * 2}
                )
                .with_columns(pl.col("r", "rn").fill_nan(None))
                .cast(pl.Schema(fc.RESIDUAL_SCHEMA))
            )
    return pl.concat(frames).sample(fraction=1.0, shuffle=True, seed=1)


def _old_file(state: Path, cache: pl.DataFrame) -> Path:
    p = state / "forecast" / "111.parquet"
    p.parent.mkdir(parents=True, exist_ok=True)
    cache.write_parquet(p, compression="zstd")
    return p


def test_part_of() -> None:
    want = [0, 0, 1, 2, 31, 0, 3]
    assert [stats_job.part_of(s) for s in SKUS] == want
    assert stats_job.part_of(np.array(SKUS)).tolist() == want
    df = pl.DataFrame({"sku_id": SKUS}, schema={"sku_id": pl.Int32})
    assert df.select(stats_job.part_of(pl.col("sku_id"))).to_series().to_list() == want


def test_the_single_file_is_taken_over(tmp_path: Path) -> None:
    cache = _table()
    old = _old_file(tmp_path, cache)
    old.with_suffix(".tmp").write_bytes(b"half a file")
    stats_job.take_over_cache(tmp_path, 111)
    assert not old.exists() and not old.with_suffix(".tmp").exists()
    assert sorted(p.name for p in (tmp_path / "forecast" / "111").iterdir()) == [
        f"{k:02d}.parquet" for k in (0, 1, 2, 3, 31)
    ]
    assert_frame_equal(stats_job.load_cache(tmp_path, 111).sort(KEY), cache.sort(KEY))


def test_a_take_over_killed_halfway_starts_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = _table()
    old = _old_file(tmp_path, cache)
    real = stats_job.save_part

    def killed(state: Path, house: int, part: int, rows: pl.DataFrame) -> None:
        if part == 2:
            raise RuntimeError("killed")
        real(state, house, part, rows)

    with monkeypatch.context() as m:
        m.setattr(stats_job, "save_part", killed)
        with pytest.raises(RuntimeError):
            stats_job.take_over_cache(tmp_path, 111)
    assert old.exists()  # nothing is lost
    assert_frame_equal(stats_job.load_cache(tmp_path, 111).sort(KEY), cache.sort(KEY))
    assert not old.exists()


def test_quality_and_quantiles_from_the_parts_are_those_of_the_whole_table(tmp_path: Path) -> None:
    cache = _table()
    for k in range(stats_job.PARTS):
        rows = cache.filter(stats_job.part_of(pl.col("sku_id")) == k)
        stats_job.save_part(tmp_path, 111, k, rows)
    parts = stats_job.cache_rows(tmp_path, 111)
    groups = pl.DataFrame({"sku_id": SKUS, "grp": [1, 1, 2, 2, 1, 1, 1]})
    tiers = pl.DataFrame({"sku_id": SKUS, "tier": ["A", "B", "A", "B", "A", "B", "A"]})
    for col in ("r", "rn"):
        want = (
            cache.filter(pl.col(col).is_not_null())
            .join(groups.with_columns(pl.col("sku_id").cast(pl.Int32)), on="sku_id")
            .group_by("grp", "h")
            .agg(pl.len().alias("n_pool"), *fc._q_exprs(col))
        )
        got = fc.pooled_quantiles(parts, groups, col)
        assert want.height == 8
        assert_frame_equal(
            got.sort("grp", "h"), want.sort("grp", "h"), check_exact=True, check_dtypes=False
        )
    source = fc.residual_quantiles(cache, groups).filter(pl.col("sku_id") == 9999)["source"]
    assert source.to_list() == ["pooled"] * 4
    whole = quality.evaluate(cache, groups, tiers, A)
    split = quality.evaluate(parts, groups, tiers, A)
    assert set(whole["tiers"]) == {"A", "B"} and whole["tiers"]["A"]["6"]["n"] > 300
    for tier, hs in whole["tiers"].items():
        for h, e in hs.items():
            assert split["tiers"][tier][h] == pytest.approx(e, rel=1e-9)


def test_pooled_quantiles_when_a_frame_lacks_groups_or_residuals() -> None:
    def part(sku: int, r: list[float | None]) -> pl.DataFrame:
        cols = {"sku_id": sku, "h": 6, "u": range(len(r)), "yhat": 1.0, "ynaive": 1.0}
        return pl.DataFrame({**cols, "r": r, "rn": r}).cast(pl.Schema(fc.RESIDUAL_SCHEMA))

    # sku 2 has only pending rows, sku 9 is in no group, group 1 is in one frame only
    frames = [
        part(1, [0.1, None, 0.3]),
        part(2, [None, None]),
        part(3, [0.5]),
        part(4, [0.7, 0.9]),
        part(9, [5.0]),
    ]
    groups = pl.DataFrame({"sku_id": [1, 2, 3, 4], "grp": [7, 7, 7, 1]})
    got = fc.pooled_quantiles(
        lambda h, cols: [f.filter(pl.col("h") == h).select(cols) for f in frames], groups
    )
    assert got.select("grp", "h", "n_pool").rows() == [(1, 6, 2), (7, 6, 3)]
    assert got["q10"].to_list() == pytest.approx([0.72, 0.14])
    assert got["q50"].to_list() == pytest.approx([0.8, 0.3])


def _stats(db: psycopg.Connection) -> list[Any]:
    return db.execute(
        "SELECT sku_id, as_of, fv, vol, slope_7d, tier, forecast, flags FROM sku_stats"
        " ORDER BY sku_id"
    ).fetchall()


@pytest.mark.db
def test_a_run_killed_halfway_is_made_good_by_the_next(
    db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Some parts are then of this hour and some of the hour before."""
    migrate(db)
    skus = [SkuSpec(s, 12, 40_000 + s, sold_per_hour=2) for s in SKUS]
    seed(db, END, 12 * 24, skus)
    rollup.rollup_range(db, (END - timedelta(days=13)).date(), END.date(), pad_days=1)
    stats_job.run_house(db, 111, tmp_path / "a", full="all")
    seed(db, END + timedelta(hours=1), 1, skus[1:], seed=9)  # sku 5 has left
    shutil.copytree(tmp_path / "a", tmp_path / "b")
    real = stats_job.save_part

    def killed(state: Path, house: int, part: int, rows: pl.DataFrame) -> None:
        if part == 2:
            raise RuntimeError("killed")
        real(state, house, part, rows)

    for full in ("none", "all"):
        with monkeypatch.context() as m:
            m.setattr(stats_job, "save_part", killed)
            with pytest.raises(RuntimeError, match="killed"):
                stats_job.run_house(db, 111, tmp_path / "b", full=full)
        stats_job.run_house(db, 111, tmp_path / "b", full=full)
        after_kill = _stats(db)
        stats_job.run_house(db, 111, tmp_path / "a", full=full)
        assert len(after_kill) == 6 and after_kill == _stats(db)
        a, b = (stats_job.load_cache(tmp_path / x, 111).sort(KEY) for x in ("a", "b"))
        assert_frame_equal(a, b, check_exact=True)
        assert a.filter(pl.col("sku_id") == 5).height > 0  # its residuals stay for 28 days


@pytest.mark.db
def test_read_frame_in_pieces(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stats_job, "COPY_PIECE", 100)
    sql = "SELECT i, CASE WHEN i %% 7 > 0 THEN i * 1000000 END FROM generate_series(1, %s) i"
    schema = {"i": pl.Int32, "v": pl.Int64}
    df = stats_job.read_frame(db, sql, (1000,), schema)
    assert df["i"].to_list() == list(range(1, 1001)) and dict(df.schema) == schema
    assert df["v"].to_list() == [i * 1_000_000 if i % 7 else None for i in range(1, 1001)]
    assert stats_job.read_frame(db, sql, (0,), schema).height == 0
