# P07 — Statistics, seasonality, forecast

**Goal.** For every item: fair value, volatility, trend, liquidity tier, the hour-by-
weekday price cycle with its best buy and sell windows, and a forecast with error bands
that knows when it has no skill.

**Prerequisites.** P06 merged. Ideally seven or more days of collected data; refresh the
dev dataset first (the user runs `deploy/publish-dev-data.sh`). With less data, build and
test on synthetic series, deploy, and note in STATUS.md that the real-data acceptance
checks are pending until the date they become possible.

**Read.** `docs/spec/06-analytics.md`, `docs/spec/04-lifecycle-sales.md` (section 6),
`docs/spec/02-data-model.md` (section 3), `docs/spec/09-app.md` (P07 rows).

## Tasks

1. **Pure functions** in `fah.analytics`, each with `as_of` and a sufficiency result:
   fair value and volatility; trend (Theil-Sen); liquidity and tier; seasonality;
   forecast. Every worked example and synthetic test of spec 06 is a unit test.
2. **Leak test** for each function: appending rows after `as_of` must not change the
   output.
3. **Batch runner**: computes all skus of a house from frames loaded once (not a query
   per sku); writes `sku_stats` and `seasonal_profile`; follows the running order of
   spec 06 section 6. Vectorize; measure. Target: the hourly run for one house under
   two minutes on two cores, the daily seasonality and full residual run under fifteen.
4. **Residual cache** for the forecast (spec 06 section 5, last paragraph); document the
   storage chosen in spec 02.
5. **Skill and calibration** jobs (weekly, and on demand via `fah model-quality`): pinball
   loss against the naive forecast and band coverage per house and tier into
   `diagnostic`.
6. **Endpoints**: seasonality and forecast; add fair value, z, tier and regime to the
   market table and sku detail.
7. **Item page**: fair value line and band (`fv`, `fv_cons`) on the price chart; z, tier
   and regime chips in the header; a 7 by 24 heat map of the seasonal effect in percent
   with the buy and sell windows outlined and the consistency shown, labelled "daily
   pattern" or "weekly pattern" by `seas_kind`; forecast fan (p10 to p90, p25 to p75,
   median) drawn after the last price, or the plain "no forecast skill for this item
   yet" note with the naive band.
8. **Market page**: columns fair value, z, tier; presets "cheap against fair value"
   (z under -1.5, tier A or B) and "strong weekly cycle".
9. **Validation on real data** (when enough exists): list the twenty tier A commodities
   with the largest tradable cycle and look at their charts for plausibility (evening
   and raid-day peaks for consumables). Record the calibration numbers.

## Acceptance criteria

- All spec 06 examples and synthetic tests pass; leak tests pass.
- Run-time targets are met on the dev dataset in the session and reported for the VPS.
- No statistic is shown for a sku that fails its sufficiency rule (test with a sku that
  has two days of data).
- Forecast band coverage on real data is between 70% and 90% for tier A, or the
  deviation and the correction applied are recorded.
- Screenshots in `docs/plan/screens/P07/` of an item with a weekly cycle, one with a
  daily cycle only, and one without enough history.

## Out of scope

Using the statistics to recommend trades (P08).

## Deploy

Standard update commands, then `docker compose exec worker fah stats --all` for the
first full computation.

## Hand-off

Run times, coverage and skill numbers, the tier thresholds if changed, which acceptance
checks are waiting for more data and from which date.
