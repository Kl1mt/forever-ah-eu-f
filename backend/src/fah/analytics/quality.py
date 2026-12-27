"""Forecast skill and calibration (spec 06 section 5), weekly per house and tier.

Evaluated on the residual cache: forecasts whose target hour fell in the last 7 days,
with the residual quantiles that were available when each was issued (residuals whose
target precedes the window start minus the horizon, own or pooled by the usual rule).
Since the forecast quantile is `yhat + q` and the outcome `yhat + r`, the pinball loss
needs only the residuals. The naive forecast is scored the same way with its own
residuals `rn`.

The cache is read one horizon at a time and part by part (`forecast.Rows`): a large
house's table does not fit into the worker's memory at once.

- `skill`: model loss at least 3% below the naive loss (and at least 100 forecasts).
- `coverage`: share of outcomes inside the 10-90 band. Outside 70% to 90%, `factor`
  scales the quantiles around the median so that 80% would have been covered (clipped
  to 0.5 to 3); the live forecasts apply it. Otherwise `factor` is 1.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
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


def _loss(col: str, suffix: str) -> pl.Expr:
    """Pinball loss of the outcome `col`, averaged over the quantiles `q10..q90` + suffix."""
    qs = fc.QUANTILES
    return pl.sum_horizontal(
        [_pinball(pl.col(col) - pl.col(f"q{k}{suffix}"), k / 100) for k in qs]
    ) / len(qs)


@dataclass
class _Score:
    """The sums of one tier and horizon over the parts of the cache."""

    n: int = 0
    model: float = 0.0
    naive: float = 0.0
    inside: int = 0
    dev: list[np.ndarray] = field(default_factory=list)


def evaluate(
    cache: pl.DataFrame | fc.Rows, groups: pl.DataFrame, tiers: pl.DataFrame, as_of_slot: int
) -> dict[str, Any]:
    """`cache`: the residual cache, whole or as `forecast.Rows`; `groups`: `sku_id, grp`;
    `tiers`: `sku_id, tier`. Returns `{"tiers": {tier: {h: {...}}}}`."""
    rows = fc.frame_rows(cache) if isinstance(cache, pl.DataFrame) else cache
    start = as_of_slot - EVAL_HOURS
    groups = groups.with_columns(pl.col("sku_id").cast(pl.Int32))
    tiers = tiers.with_columns(pl.col("sku_id").cast(pl.Int32))
    out: dict[str, Any] = {}
    for h in fc.HORIZONS:
        # a target is `u + h`: known before the window's forecasts were issued, or in it
        train = pl.col("r").is_not_null() & (pl.col("u") <= start - 2 * h)
        window = (
            pl.col("r").is_not_null() & (pl.col("u") > start - h) & (pl.col("u") <= as_of_slot - h)
        )

        def train_rows(
            h: int, cols: Sequence[str], train: pl.Expr = train
        ) -> Iterator[pl.DataFrame]:
            for f in rows(h, tuple({*cols, "u", "r"})):
                yield f.filter(train).select(cols)

        pool = {col: fc.pooled_quantiles(train_rows, groups, col, (h,)) for col in ("r", "rn")}
        scores: dict[str, _Score] = {}
        for f in rows(h, ("sku_id", "h", "u", "r", "rn")):
            ev = f.filter(window)
            here = groups.join(ev.select("sku_id").unique(), on="sku_id", how="semi")
            past = f.filter(train)
            qm, qn = (
                fc.choose_quantiles(fc.own_quantiles(past, col), pool[col], here, (h,))
                .filter(pl.col("source").is_not_null())
                .drop("h", "source", "n")
                for col in ("r", "rn")
            )
            both = (
                ev.filter(pl.col("rn").is_not_null())
                .join(qm, on="sku_id")
                .join(qn, on="sku_id", suffix="_n")
                .join(tiers, on="sku_id")
                .select("tier", "r", "q10", "q50", "q90", lm=_loss("r", ""), ln=_loss("rn", "_n"))
            )
            for (tier,), g in both.group_by("tier"):
                s = scores.setdefault(str(tier), _Score())
                s.n += g.height
                s.model += float(g["lm"].cast(pl.Float64).sum())
                s.naive += float(g["ln"].cast(pl.Float64).sum())
                s.inside += int(((g["r"] >= g["q10"]) & (g["r"] <= g["q90"])).sum())
                s.dev.append(_deviation(*(g[c].to_numpy() for c in ("r", "q10", "q50", "q90"))))
        for tier, s in scores.items():
            lm, ln, cov = s.model / s.n, s.naive / s.n, s.inside / s.n
            entry: dict[str, Any] = {
                "n": s.n,
                "model_loss": lm,
                "naive_loss": ln,
                "coverage": cov,
                "factor": 1.0,
                "skill": False,
            }
            if s.n >= MIN_EVAL:
                entry["skill"] = ln > 0 and lm <= (1 - SKILL_GAIN) * ln
                if not COVER_LO <= cov <= COVER_HI:
                    entry["factor"] = _factor(np.concatenate(s.dev))
            out.setdefault(tier, {})[str(h)] = entry
    return {"tiers": out, "as_of_slot": as_of_slot}


def _deviation(r: np.ndarray, q10: np.ndarray, q50: np.ndarray, q90: np.ndarray) -> np.ndarray:
    """Distance of each outcome from the median, in half-widths of the band on its side."""
    up = np.maximum(q90 - q50, 1e-9)
    down = np.maximum(q50 - q10, 1e-9)
    dev: np.ndarray = np.where(r >= q50, (r - q50) / up, (q50 - r) / down)
    return dev


def _factor(dev: np.ndarray) -> float:
    return float(np.clip(np.quantile(dev, COVER_TARGET), FACTOR_MIN, FACTOR_MAX))


def calibration_factor(r: np.ndarray, q10: np.ndarray, q50: np.ndarray, q90: np.ndarray) -> float:
    """The scale of the band around its median that would have covered 80%."""
    return _factor(_deviation(r, q10, q50, q90))


def acceptable(result: dict[str, Any]) -> bool:
    """Every tier and horizon with enough forecasts is calibrated within 70% to 90%."""
    return all(
        COVER_LO <= e["coverage"] <= COVER_HI
        for hs in result.get("tiers", {}).values()
        for e in hs.values()
        if e["n"] >= MIN_EVAL
    )
