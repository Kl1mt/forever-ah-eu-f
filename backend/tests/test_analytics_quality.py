"""P07 task 5: forecast skill (pinball loss against naive) and band calibration."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from fah.analytics import forecast as fc
from fah.analytics import quality

A = 500_000  # as-of slot


def _cache(model_scale: float, naive_scale: float, eval_mult: float = 1.0) -> pl.DataFrame:
    rng = np.random.default_rng(3)
    frames = []
    for sku in (1, 2, 3):
        for h in fc.HORIZONS:
            u = np.arange(A - 28 * 24, A - h + 1)
            late = (u + h) > A - quality.EVAL_HOURS
            scale = np.where(late, eval_mult, 1.0)
            frames.append(
                pl.DataFrame(
                    {
                        "sku_id": sku,
                        "h": h,
                        "u": u,
                        "yhat": 0.0,
                        "ynaive": 0.0,
                        "r": rng.normal(0, model_scale, len(u)) * scale,
                        "rn": rng.normal(0, naive_scale, len(u)) * scale,
                    },
                    schema=fc.RESIDUAL_SCHEMA,
                )
            )
    return pl.concat(frames)


GROUPS = pl.DataFrame({"sku_id": [1, 2, 3], "grp": [7, 7, 7]})
TIERS = pl.DataFrame({"sku_id": [1, 2, 3], "tier": ["A", "A", "A"]})


def test_pinball() -> None:
    df = pl.DataFrame({"e": [1.0, -1.0, 0.0]})
    got = df.select(quality._pinball(pl.col("e"), 0.9).alias("loss"))["loss"].to_list()
    assert got == pytest.approx([0.9, 0.1, 0.0])


def test_skill_and_good_calibration() -> None:
    res = quality.evaluate(_cache(0.05, 0.10), GROUPS, TIERS, A)
    e = res["tiers"]["A"]["6"]
    assert e["n"] == 3 * quality.EVAL_HOURS
    assert e["skill"] is True
    assert e["model_loss"] < 0.6 * e["naive_loss"]
    assert 0.7 <= e["coverage"] <= 0.9 and e["factor"] == 1.0
    assert quality.acceptable(res)
    assert set(res["tiers"]["A"]) == {"6", "24", "72", "168"}


def test_no_skill_when_model_is_no_better() -> None:
    res = quality.evaluate(_cache(0.10, 0.10), GROUPS, TIERS, A)
    assert res["tiers"]["A"]["24"]["skill"] is False


def test_band_too_narrow_gets_widened() -> None:
    res = quality.evaluate(_cache(0.05, 0.10, eval_mult=2.0), GROUPS, TIERS, A)
    e = res["tiers"]["A"]["6"]
    assert e["coverage"] < 0.7
    assert e["factor"] == pytest.approx(2.0, rel=0.15)
    assert not quality.acceptable(res)


def test_calibration_factor() -> None:
    q10, q50, q90 = np.full(1000, -1.0), np.zeros(1000), np.full(1000, 1.0)
    r = np.linspace(-3, 3, 1000)  # |dev| uniform on 0..3: 80% within 2.4
    assert quality.calibration_factor(r, q10, q50, q90) == pytest.approx(2.4, abs=0.01)
    assert quality.calibration_factor(r * 10, q10, q50, q90) == 3.0
