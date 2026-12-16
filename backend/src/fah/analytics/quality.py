"""Forecast skill and calibration (spec 06 section 5), weekly per house and tier.

Evaluated on the residual cache: forecasts whose target hour fell in the last 7 days,
with the residual quantiles that were available when each was issued (residuals whose
target precedes the window start minus the horizon, own or pooled by the usual rule).
Since the forecast quantile is `yhat + q` and the outcome `yhat + r`, the pinball loss
needs only the residuals. The naive forecast is scored the same way with its own
residuals `rn`.

- `skill`: model loss at least 3% below the naive loss (and at least 100 forecasts).
- `coverage`: share of outcomes inside the 10-90 band. Outside 70% to 90%, `factor`
  scales the quantiles around the median so that 80% would have been covered (clipped
  to 0.5 to 3); the live forecasts apply it. Otherwise `factor` is 1.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl

from fah.analytics import forecast as fc

EVAL_HOURS = 7 * 24
MIN_EVAL = 100
SKILL_GAIN = 0.03
COVER_LO, COVER_HI, COVER_TARGET = 0.70, 0.90, 0.80
FACTOR_MIN, FACTOR_MAX = 0.5, 3.0


def _pinball(err: pl.Expr, tau: float) -> pl.Expr:
    """Loss of quantile forecast `q` for outcome `y`, with `err = y - q`."""
    return pl.max_horizontal(tau * err, (tau - 1) * err)


def _scored(rows: pl.DataFrame, q: pl.DataFrame, col: str) -> pl.DataFrame:
    df = rows.join(
        q.filter(pl.col("source").is_not_null()).with_columns(pl.col("h").cast(pl.Int16)),
        on=["sku_id", "h"],
    )
    loss = pl.sum_horizontal(
        [_pinball(pl.col(col) - pl.col(f"q{k}"), k / 100) for k in fc.QUANTILES]
    )
    return df.with_columns((loss / len(fc.QUANTILES)).alias("loss"))


def evaluate(
    cache: pl.DataFrame, groups: pl.DataFrame, tiers: pl.DataFrame, as_of_slot: int
) -> dict[str, Any]:
    """`groups`: `sku_id, grp`; `tiers`: `sku_id, tier`. Returns `{"tiers": {tier:
    {h: {...}}}}`."""
    res = cache.filter(pl.col("r").is_not_null())
    target = pl.col("u").cast(pl.Int64) + pl.col("h")
    start = as_of_slot - EVAL_HOURS
    tiers = tiers.with_columns(pl.col("sku_id").cast(pl.Int32))
    out: dict[str, Any] = {}
    for h in fc.HORIZONS:
        ev = res.filter((pl.col("h") == h) & (target > start) & (target <= as_of_slot))
        train = res.filter((pl.col("h") == h) & (target <= start - h))
        qm = fc.residual_quantiles(train, groups, "r").filter(pl.col("h") == h)
        qn = fc.residual_quantiles(train, groups, "rn").filter(pl.col("h") == h)
        m = _scored(ev.select("sku_id", "h", "u", "r"), qm, "r")
        n = _scored(ev.select("sku_id", "h", "u", "rn"), qn, "rn")
        both = (
            m.select("sku_id", "u", "r", "q10", "q50", "q90", pl.col("loss").alias("lm"))
            .join(n.select("sku_id", "u", pl.col("loss").alias("ln")), on=["sku_id", "u"])
            .join(tiers, on="sku_id")
        )
        for (tier,), g in both.group_by("tier"):
            cnt = g.height
            lm, ln = float(g["lm"].mean() or 0), float(g["ln"].mean() or 0)  # type: ignore[arg-type]
            inside = (g["r"] >= g["q10"]) & (g["r"] <= g["q90"])
            cov = float(inside.mean() or 0)  # type: ignore[arg-type]
            entry: dict[str, Any] = {
                "n": cnt,
                "model_loss": lm,
                "naive_loss": ln,
                "coverage": cov,
                "factor": 1.0,
                "skill": False,
            }
            if cnt >= MIN_EVAL:
                entry["skill"] = ln > 0 and lm <= (1 - SKILL_GAIN) * ln
                if not COVER_LO <= cov <= COVER_HI:
                    entry["factor"] = calibration_factor(
                        g["r"].to_numpy(),
                        g["q10"].to_numpy(),
                        g["q50"].to_numpy(),
                        g["q90"].to_numpy(),
                    )
            out.setdefault(str(tier), {})[str(h)] = entry
    return {"tiers": out, "as_of_slot": as_of_slot}


def calibration_factor(r: np.ndarray, q10: np.ndarray, q50: np.ndarray, q90: np.ndarray) -> float:
    """The scale of the band around its median that would have covered 80%."""
    up = np.maximum(q90 - q50, 1e-9)
    down = np.maximum(q50 - q10, 1e-9)
    dev = np.where(r >= q50, (r - q50) / up, (q50 - r) / down)
    return float(np.clip(np.quantile(dev, COVER_TARGET), FACTOR_MIN, FACTOR_MAX))


def acceptable(result: dict[str, Any]) -> bool:
    """Every tier and horizon with enough forecasts is calibrated within 70% to 90%."""
    return all(
        COVER_LO <= e["coverage"] <= COVER_HI
        for hs in result.get("tiers", {}).values()
        for e in hs.values()
        if e["n"] >= MIN_EVAL
    )
