# Spec 06 — Statistics, seasonality and forecast

Pure functions in `fah.analytics`. Each takes the history of one (house, sku) as polars
frames (`sku_hour` rows and `sku_day` rows) plus an `as_of` time and returns values. No
function may read a row with `ts > as_of`. The hourly job calls them for every sku that
has a row in the latest snapshot and writes `sku_stats` and `seasonal_profile`.

The economy is weeks old and still deflating, and our own history starts on the day the
collector is deployed. So: robust statistics (medians, not means), few parameters, and a
sufficiency rule on every output. An output whose rule fails is NULL and its name is
added to `flags.insufficient`.

Notation: `mkt_t` = hourly `mkt_price`; `y_t = ln(mkt_t)`; a **covered day** has at least
12 priced snapshots (spec 03); `D_d` = `median_mkt` of covered day `d`.

## 1. Fair value and volatility

- `fv` = median of `D_d` over the 7 most recent covered days up to and including the
  current day (the current day counts once it is covered). Needs at least 3 covered days.
- `vol` = 1.4826 x median(|r_t - median(r)|) where `r_t = y_t - ln(D_day(t))` over the
  hourly points of those days (a robust standard deviation of hourly log deviation from
  the day's median). Needs at least 48 points. Floor at 0.02.
- `fv_cons` = `fv * exp(-0.5 * vol)`, rounded half up. The conservative resale price.
- `z = (y_now - ln(fv)) / vol`. Negative means cheap against the last week.
- `days_seen` = covered days in the last 30.

Example: `D` over seven covered days = 100, 104, 98, 102, 110, 101, 99. `fv` = 101.
With `vol` = 0.08: `fv_cons` = 101 x exp(-0.04) = 97.04, stored 97. With `mkt_now` = 85:
`z` = ln(85 / 101) / 0.08 = -2.156.

## 2. Trend

`slope_W` = Theil-Sen slope (median of pairwise slopes) of `ln(D_d)` against the day
index over the last `W` covered days, in log units per day, for `W` = 7 and 14. Needs at
least 5 covered days for `slope_7d`, 10 for `slope_14d`.

Example: `D` = 100, 98, 99, 95, 94, 92, 90 on consecutive days: `slope_7d` = -0.0171
(about -1.7% a day). (Test: compute the 21 pairwise slopes and take the median.)

Regime label for the UI: `falling` if `slope_7d < -0.02`, `rising` if `> 0.02`, else `flat`.

## 3. Liquidity

From spec 04 section 6 over 7 days: `sold_per_day`, `gold_per_day`, `avg_sale_price`,
`sell_through`. `days_of_supply = qty_now / sold_per_day`.

Tier (drives which strategies may use the sku):

| Tier | Rule |
|---|---|
| A | `gold_per_day >= 1,000,000` (100 g) and `sold_per_day >= 20` |
| B | `gold_per_day >= 100,000` (10 g) and `sold_per_day >= 5` |
| C | `sold_per_day >= 1` |
| D | anything else, or sales unknown |

Thresholds are settings. A sku with `covered_hours < 48` is tier D.

## 4. Seasonality

People play in the evening and raid on fixed days, so prices cycle by hour and weekday.

1. **Detrend.** `d_t = y_t - M_t`, `M_t` = median of `y` over the 168 hours centred on `t`
   (trailing 168 hours where the future half is missing, that is for the latest 84 hours).
2. **Bins.** `how(t)` = hour of week in `Europe/Paris`, 0 = Monday 00:00 to 167 = Sunday
   23:00. `hod(t)` = hour of day.
3. **Raw effects.** `e_hod[h]` = median of `d_t` in hour-of-day `h`. `e_how[k]` = median
   of `d_t` in bin `k`, with count `n_k`. (Medians, so one spike does not make a pattern.
   Do not winsorize: the extremes are the signal.)
4. **Shrinkage.** `effect[k] = (n_k * e_how[k] + K * e_hod[hod(k)]) / (n_k + K)`, `K = 2`.
   Then subtract the mean of `effect` so it sums to zero. Store 168 rows in
   `seasonal_profile`.
5. **Kind and sufficiency.** Fewer than 10 covered days: no profile (`seas_kind` NULL).
   10 to 20 covered days: use only `e_hod` (set `effect[k] = e_hod[hod(k)]`),
   `seas_kind = 'daily'`. 21 or more: full profile, `seas_kind = 'weekly'`.
6. **Windows.** Smooth `effect` with a centred 3-hour circular mean. `seas_buy_how` = the
   start of the 3-hour window with the lowest smoothed value, `seas_sell_how` = the start
   of the highest window that begins after the buy window (circularly, within 7 days;
   for `daily`, within 24 hours). `seas_amp` = smoothed high minus smoothed low (log units).
7. **Consistency.** For each complete past cycle (week, or day for `daily`), compute the
   realized `y` median in the sell window minus the `y` median in the preceding buy
   window. `seas_consistency` = the share of cycles where that difference exceeds
   `-ln(1 - cut)` (0.0513 on a faction house). Needs at least 3 cycles, else NULL.

A cycle is **tradable** when `seas_amp > -ln(1 - cut) + 0.05` and
`seas_consistency >= 0.7`.

Tests: build a synthetic series `y_t = ln(1000) + 0.10 * sin(2 * pi * hod / 24) + noise`
over 28 days; the profile must recover an amplitude between 0.17 and 0.21, a buy window
within 2 hours of 18:00 and a sell window within 2 hours of 06:00, and consistency above
0.9. A flat noisy series must give an amplitude under 0.03 and not be tradable.

## 5. Forecast

A distribution of `mkt_price` at horizons `h` = 6, 24, 72, 168 hours.

- **Level.** `l = median over the last 24 h of (y_t - effect[how(t)])` (deseasonalized;
  `effect` is 0 when there is no profile). Needs at least 12 points in those 24 hours.
- **Trend.** `b = clip(slope_14d or slope_7d or 0, -0.05, 0.05)` per day, damped:
  `trend(h) = b * sum_{i=1..ceil(h/24)} PHI^i`, `PHI = 0.8`, scaled by `(h/24) / ceil(h/24)`
  for the partial day. Example with `b` = -0.03: `trend` = -0.0060, -0.0240, -0.0586,
  -0.0948 for `h` = 6, 24, 72, 168.
- **Median forecast.** `yhat(h) = l + trend(h) + effect[how(as_of + h)]`.
- **Residual quantiles.** Run the same forecast at every past hour `u` for which
  `y_{u+h}` is known (walk-forward, using only data up to `u`). Residual
  `r = y_{u+h} - yhat_u(h)`. Take the 10th, 25th, 50th, 75th and 90th percentiles of the
  residuals. With fewer than 60 residuals for this sku and horizon, use residuals pooled
  over all skus of the same house, tier and item class; with fewer than 200 pooled, the
  forecast for that horizon is NULL.
- **Output.** `forecast = {"6": {"p10":..,"p25":..,"p50":..,"p75":..,"p90":..}, ...}` in
  copper: `exp(yhat + r_q)`, rounded half up.
- **Skill.** Per house and tier, weekly: pinball loss of this forecast against the naive
  forecast `yhat = y_now` with its own residual quantiles. `flags.forecast_skill[h]` is
  true when the model's loss is at least 3% lower. Where it is false, the UI shows the
  naive band and no directional statement, and strategies use `fv`, not the forecast.
- **Calibration.** Weekly coverage of the 10-90 band (target 80%, acceptable 70% to 90%)
  per tier, written to `diagnostic`. Outside the range: widen or narrow by the empirical
  factor and record it.

Walk-forward residuals are expensive. Cache per sku the residual sample in a compact
table or Parquet and add only the new hours each run; recompute fully once a day for
tiers A and B, and weekly for the rest. P07 measures the run time and adjusts this
schedule so the hourly job finishes within 5 minutes on the 2-core VPS.

## 6. Running order each hour

1. `sku_day` rollup for today and yesterday.
2. Liquidity and tier for every sku in the house.
3. Fair value, volatility, z, trend.
4. Seasonality (once a day at 05:00 realm time; hourly runs reuse the stored profile).
5. Forecast.
6. Write `sku_stats` (replace per house).
