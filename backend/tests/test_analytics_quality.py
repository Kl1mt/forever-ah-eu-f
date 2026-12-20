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


@pytest.mark.parametrize(("n_eval", "enough"), [(99, False), (100, True)])
def test_skill_and_factor_need_100_forecasts(n_eval: int, enough: bool) -> None:
    """Spec 06 section 7: `skill` when the model's loss is at least 3% below the naive
    loss "with at least 100 forecasts"; a band is judged (and a factor set) from the same
    number. (P15: the suite passed with 1.) One sku, horizon 6: plenty of older
    residuals for the quantiles, `n_eval` forecasts with a target in the last 7 days,
    the model twice as sharp as the naive forecast, both twice as wide as before."""
    h = 6
    rng = np.random.default_rng(5)
    start = A - quality.EVAL_HOURS
    u_train = np.arange(A - 28 * 24, start - 2 * h + 1)  # targets up to start - h
    u_eval = np.arange(A - h - n_eval + 1, A - h + 1)  # the last n_eval targets
    u = np.concatenate([u_train, u_eval])
    scale = np.where(u > start, 2.0, 1.0)
    cache = pl.DataFrame(
        {
            "sku_id": 1,
            "h": h,
            "u": u,
            "yhat": 0.0,
            "ynaive": 0.0,
            "r": rng.normal(0, 0.05, len(u)) * scale,
            "rn": rng.normal(0, 0.10, len(u)) * scale,
        },
        schema=fc.RESIDUAL_SCHEMA,
    )
    res = quality.evaluate(cache, GROUPS.head(1), TIERS.head(1), A)
    e = res["tiers"]["A"]["6"]
    assert e["n"] == n_eval
    assert e["model_loss"] < 0.7 * e["naive_loss"] and e["coverage"] < 0.7
    assert e["skill"] is enough
    assert (e["factor"] != 1.0) is enough
    assert quality.acceptable(res) is not enough  # too few forecasts: nothing to judge


# --- P15, area K: exact cases (no random numbers) for the limits of spec 06 section 7.

H6 = 6
WINDOW_START = A - 168  # "forecasts whose target hour is in the last 7 days"


def _exact(
    train: np.ndarray, r: np.ndarray, rn: np.ndarray, between: float | None = None
) -> pl.DataFrame:
    """One sku at horizon 6 with chosen residuals. `train` (the model's and the naive
    forecast's alike) belongs to forecasts whose target hour is at or before the window
    start minus the horizon, the newest of them exactly there; `r` and `rn` belong to
    the newest forecasts, the last one with the as-of slot as its target. `between`
    fills the six target hours up to the window start (neither scored nor read for the
    quantiles)."""
    u_train = np.arange(len(train)) + (WINDOW_START - 2 * H6 - len(train) + 1)
    u_eval = np.arange(len(r)) + (A - H6 - len(r) + 1)
    u = [u_train, u_eval]
    rs, rns = [train, r], [train, rn]
    if between is not None:
        u.append(np.arange(WINDOW_START - 2 * H6 + 1, WINDOW_START - H6 + 1))
        rs.append(np.full(H6, between))
        rns.append(np.full(H6, between))
    return pl.DataFrame(
        {
            "sku_id": 1,
            "h": H6,
            "u": np.concatenate(u),
            "yhat": 0.0,
            "ynaive": 0.0,
            "r": np.concatenate(rs),
            "rn": np.concatenate(rns),
        },
        schema=fc.RESIDUAL_SCHEMA,
    )


def _entry(cache: pl.DataFrame) -> tuple[dict[str, float], bool]:
    res = quality.evaluate(cache, GROUPS.head(1), TIERS.head(1), A)
    return res["tiers"]["A"]["6"], quality.acceptable(res)


@pytest.mark.parametrize(("model", "skill"), [(0.969, True), (0.971, False)])
def test_skill_needs_a_loss_3_percent_below_the_naive_loss(model: float, skill: bool) -> None:
    """Spec 06 section 7: "Pinball loss averaged over the five quantiles; `skill` when
    the model's loss is at least 3% below the naive loss". (P15: the suite passed with
    30%.) With every quantile at 0 the loss of a residual `r` is `|r| / 2`: the mean of
    the five levels 0.1, 0.25, 0.5, 0.75 and 0.9. Naive residuals of 1, the model's 3.1%
    and 2.9% smaller."""
    e, _ = _entry(_exact(np.zeros(200), np.full(100, model), np.ones(100)))
    assert e["naive_loss"] == pytest.approx(0.5)
    assert e["model_loss"] == pytest.approx(model / 2)
    assert e["skill"] is skill


def test_forecasts_are_scored_over_the_last_7_days() -> None:
    """Spec 06 section 7: "scored on forecasts whose target hour is in the last 7
    days": the 168 target hours ending with the as-of slot. (P15: the test of the count
    read the constant it checks; the suite passed with 9 days.) The six forecasts just
    before the window carry a residual of 99 and count nowhere: not in the score, and
    not in the quantiles, which come from the older residuals alone."""
    e, ok = _entry(_exact(np.linspace(-1, 1, 201), np.zeros(168), np.zeros(168), between=99.0))
    assert e["n"] == 168
    # the quantiles are -0.8, -0.5, 0, 0.5 and 0.8: (0.08 + 0.125 + 0 + 0.125 + 0.08) / 5
    assert e["model_loss"] == pytest.approx(0.082, abs=1e-6)
    assert (e["coverage"], e["factor"], ok) == (1.0, 0.5, False)


@pytest.mark.parametrize(
    ("inside", "factor"), [(69, 3.0), (70, 1.0), (80, 1.0), (90, 1.0), (91, 0.5)]
)
def test_a_band_is_corrected_outside_70_to_90_percent(inside: int, factor: float) -> None:
    """Spec 06 section 7: "`coverage` of the 10-90 band; outside 70% to 90%, `factor` =
    the 80th percentile of `|r - q50|` over the band's half-width on that side (clipped
    to 0.5 to 3)". (P15: the suite passed with 60% and with 95%, and with a lower clip of
    0.8.) The band is -0.8 to 0.8 around 0; of 100 forecasts `inside` hit the median
    and the rest miss by 4, five half-widths. 69 inside: the 80th percentile is a miss,
    clipped to 3; 91 inside: it is 0, clipped to 0.5."""
    r = np.concatenate([np.zeros(inside), np.full(100 - inside, 4.0)])
    e, ok = _entry(_exact(np.linspace(-1, 1, 201), r, r))
    assert e["coverage"] == inside / 100
    assert e["factor"] == factor
    assert ok is (factor == 1.0)
