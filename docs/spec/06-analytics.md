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

Conventions:

- A **day** is a calendar day in `Europe/Paris`; the **current day** is the day of
  `as_of`. "The last `W` days" means the `W` calendar days ending with the current day.
  A window uses the covered days inside it and nothing older, so a sku that stops being
  listed loses its statistics instead of keeping stale ones.
- The **day index** of a day is its calendar day number (days since a fixed date), so a
  gap in coverage counts as elapsed time.
- A median of an even number of copper values is the mean of the two middle values,
  rounded half up (100, 104, 98, 103 gives 101.5, stored 102). Medians of logs and
  ratios stay floats.
- "First non-NULL of a, b, c" means exactly that: a value of 0 is a value.
- A stored `mkt_price` or `median_mkt` of 0 or less is no price (P15, finding E-6): the
  job reads it as NULL. Nothing stores one since P15 (spec 03: a price of 0 is no
  price); an older row would otherwise put `ln(0)` into `z`, the trend and the
  residuals and fail the house's run.

## 1. Fair value and volatility

- `fv` = median of `D_d` over the covered days in the last 7 days (the current day counts
  once it is covered). Needs at least 3 covered days.
- `vol` = 1.4826 x median(|r_t - median(r)|) where `r_t = y_t - ln(D_day(t))` over the
  hourly points of those same covered days (a robust standard deviation of hourly log
  deviation from the day's median). Needs at least 48 points. Floor at 0.02.
- `fv_cons` = `fv * exp(-0.5 * vol)`, rounded half up. The conservative resale price.
- `z = (y_now - ln(fv)) / vol`. Negative means cheap against the last week.
- `days_seen` = covered days in the last 30 days.

Example: `D` over seven covered days = 100, 104, 98, 102, 110, 101, 99. `fv` = 101.
With `vol` = 0.08: `fv_cons` = 101 x exp(-0.04) = 97.04, stored 97. With `mkt_now` = 85:
`z` = ln(85 / 101) / 0.08 = -2.156.

## 2. Trend

`slope_W` = Theil-Sen slope (median of the pairwise slopes
`(ln D_j - ln D_i) / (index_j - index_i)`, `i < j`) over the covered days in the last `W`
days, in log units per day, for `W` = 7 and 14. Needs at least 5 covered days for
`slope_7d`, 10 for `slope_14d`.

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

The thresholds are constants in the code (`stats.TierThresholds`); no setting changes
them (P15, E-9: this line said "settings", none was built). A sku with
`covered_hours < 48` is tier D.

## 4. Seasonality

People play in the evening and raid on fixed days, so prices cycle by hour and weekday.

1. **Detrend.** `d_t = y_t - M_t`, `M_t` = median of `y` over the 168 hours centred on `t`
   (trailing 168 hours where the future half is missing, that is for the latest 84 hours).
2. **Bins.** `how(t)` = hour of week in `Europe/Paris`, 0 = Monday 00:00 to 167 = Sunday
   23:00. `hod(t)` = hour of day.
3. **Raw effects.** `e_hod[h]` = median of `d_t` in hour-of-day `h`. `e_how[k]` = median
   of `d_t` in bin `k`, with count `n_k`. (Medians, so one spike does not make a pattern.
   Do not winsorize: the extremes are the signal.)
4. **Kind and sufficiency.** Count the covered days in the last 30 days. Fewer than 10:
   no profile (`seas_kind` NULL, no rows). 10 to 20: `seas_kind = 'daily'`, cycle length
   `L = 24`. 21 or more: `seas_kind = 'weekly'`, `L = 168`.
5. **Effect.** For `weekly`, shrink each bin towards its hour of day:
   `effect[k] = (n_k * e_how[k] + K * e_hod[hod(k)]) / (n_k + K)`, `K = 2` (an empty bin
   has `n_k = 0` and takes `e_hod`). For `daily`, `effect[k] = e_hod[hod(k)]`. In both
   cases then subtract the mean of the 168 values so they sum to zero, and store 168
   rows in `seasonal_profile`.
6. **Windows.** `w[k] = (effect[k] + effect[k+1] + effect[k+2]) / 3` is the mean effect
   of the 3-hour window that starts at hour `k`, indices taken modulo `L`.
   `seas_buy_how` = the `k` in `0..L-1` with the lowest `w`. `seas_sell_how` = the start
   `j` with the highest `w` among `j = buy + 3, ..., buy + L - 3` (modulo `L`): a window
   that begins after the buy window ends and ends before the next buy window begins.
   Ties go to the lowest `k`, and to the earliest `j` after the buy window.
   `seas_amp = w[seas_sell_how] - w[seas_buy_how]` (log units). For `weekly` the two
   values are hours of week; for `daily` they are hours of day (0 to 23) and the windows
   recur every day.
7. **Consistency.** For each complete past cycle (week, or day for `daily`) in the last
   30 days, compute the median of `y` over the sell window minus the median of `y` over
   the buy window that precedes it. `seas_consistency` = the share of cycles where that
   difference exceeds `-ln(1 - cut)` (0.0513 on a faction house). A cycle with no priced
   snapshot in either window is skipped. Needs at least 3 cycles, else NULL.

A cycle is **tradable** when `seas_amp > -ln(1 - cut) + 0.05` and
`seas_consistency >= 0.7`.

Tests: build a synthetic series `y_t = ln(1000) + 0.10 * sin(2 * pi * hod / 24) + noise`
over 28 days (noise: normal, standard deviation 0.01, fixed seed); the profile must
recover an amplitude between 0.17 and 0.21, a buy window whose start has an hour of day
within 2 hours of 17:00 and a sell window whose start is within 2 hours of 05:00 (the
windows centred on the trough at 18:00 and the peak at 06:00), and consistency above 0.9. A flat noisy series
must give an amplitude under 0.03 and not be tradable.

## 5. Forecast

A distribution of `mkt_price` at horizons `h` = 6, 24, 72, 168 hours.

- **Level.** `l = median over the last 24 h of (y_t - effect[how(t)])` (deseasonalized;
  `effect` is 0 when there is no profile). Needs at least 12 points in those 24 hours.
- **Trend.** `b` = the first non-NULL of `slope_14d`, `slope_7d`, 0, clipped to
  `[-0.05, 0.05]` per day, then damped with `PHI = 0.8`. With `m = h / 24` and
  `f = floor(m)`:
  `trend(h) = b * (PHI^1 + ... + PHI^f + (m - f) * PHI^(f+1))`
  (whole days in full, the partial day in proportion). Example with `b` = -0.03: `trend`
  = -0.0060, -0.0240, -0.0586, -0.0948 for `h` = 6, 24, 72, 168, and -0.0288 for
  `h` = 30.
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
schedule so the hourly job finishes within 5 minutes on the 2-core VPS. The sample is kept
in Parquet files, 32 parts per house (spec 02 section 3), because the table of a large house
does not fit into the worker's memory: see "Memory" in section 7.

## 6. Running order each hour

1. `sku_day` rollup for today and yesterday.
2. Liquidity and tier for every sku in the house.
3. Fair value, volatility, z, trend.
4. Seasonality (once a day at 05:00 realm time; hourly runs reuse the stored profile).
5. Forecast.
6. Write `sku_stats` (replace per house).

## 7. As built (P07)

Modules: `fah.analytics.series` (hour grid, medians), `stats` (sections 1 to 3),
`seasonality` (4), `forecast` (5), `quality` (skill and calibration), `stats_job` (the
runs; `fah stats`, `fah model-quality`). Decisions the sections above left open:

- **When a run is due.** A house's run is due when the newest processed snapshot of
  either of its streams is one the last run did not read. The last run's snapshot ids
  are in the `setting` row `stats_job:<house>` (key `snapshots`), written when the run
  has stored `sku_stats`. The two streams of a house carry the same snapshot time and
  can be processed a poll cycle apart: the second then gets a run of its own in the
  same hour slot, which replaces the forecasts issued at that slot.
- **Hour slots.** A snapshot belongs to the clock hour (UTC) it was published in; "the
  last 24 hours" are the 24 slots ending with the slot of `as_of`, a missed snapshot is
  an empty slot. If two snapshots fall in one hour, the later one wins.
- **`mkt_now`** (for `z`) is the newest priced row no older than 2 hours; else `z` is NULL.
- **`days_of_supply`** is NULL when `sold_per_day` is 0 or NULL.
- **Detrending window**: slots `t-84 .. t+83`; trailing `t-167 .. t` for the latest 84
  slots. Effects use only slots on covered days of the last 30 days; an hour of day with
  no point has `e_hod` = 0.
- **Consistency cycles**: every slot in the last 30 days whose hour (of day or week) is
  the buy start begins a cycle; its sell window starts `(sell - buy) mod L` hours later
  and must end by `as_of`. When the realm's clock changes inside a cycle (two days a
  year) that slot is an hour off the sell hour; the window then starts at the slot an
  hour earlier or later that carries the sell hour (P15, finding E-7), and where it is
  if neither does (the hour the clock skips). Both windows stay 3 elapsed hours long.
- **Forecast issue slots**: forecasts are issued only at slots where the sku is priced,
  for the model and the naive forecast alike. Residual quantiles are numpy's linear
  percentiles; the pooling group is (house, tier, item class), unknown class its own
  group.
- **`forecast` JSON**: `{"6": {"p10".."p90"}, "24": .., "72": .., "168": .., "naive":
  {"6": .., ...}}` (copper). A horizon is absent when its quantiles are insufficient;
  `naive` carries the naive band the UI shows where `flags.forecast_skill[h]` is false.
- **Walk-forward recompute**: issue slots of the last 28 days in four 7-day segments,
  each with the seasonal profile computed as of its first slot (the live forecast uses
  the daily profile). Nothing after the issue slot is read. Hourly runs resolve pending
  forecasts and append the new ones; the full recompute runs at the first run from 05:00
  realm time for tiers A and B, and for every sku on Mondays.
- **Once a day.** The daily seasonal run and the full recompute each store the `as_of`
  of their last finished run in the `setting` row `stats_job:<house>` (keys `seasonal`
  and `full`; the recompute once the residual cache is saved) and are due when that is
  older than 05:00 realm time of the current day (05:00 on the realm's clock; until P15
  it was 5 hours after the realm's midnight, 06:00 and 04:00 on the two clock-change
  days). So a seasonal run that finds no sku
  with enough history (a house's first days) still counts as done, and a run that
  fails during the recompute is followed by one that repeats the recompute alone.
  `fah stats --seasonal` forces the seasonal run only; the recompute follows its own
  mark (`--full ab|all` or `--all` forces it).
- **Skill and calibration** (`quality`, weekly per house, `diagnostic` name
  `forecast_quality`): scored on forecasts whose target hour is in the last 7 days, with
  quantiles from residuals whose target precedes the window start minus the horizon.
  Pinball loss averaged over the five quantiles; `skill` when the model's loss is at
  least 3% below the naive loss with at least 100 forecasts. `coverage` of the 10-90
  band; outside 70% to 90%, `factor` = the 80th percentile of `|r - q50|` over the band's
  half-width on that side (clipped to 0.5 to 3), applied around the median by the next
  live forecasts. Each week's factor is measured on the raw quantiles.
- **Memory.** Everything that needs only a sku's own history (fair value, trend, forecast,
  its cache rows, the recompute, its own quantiles) is computed for one of 32 parts of the
  house's skus after the other. The pooled quantiles need every residual of a group: they are
  read back one horizon and one of `r` and `rn` at a time, each part is split by group once,
  and the percentiles are taken group by group. The weekly quality run goes the same way.
  Measured in a process of its own, with 32,000 skus, 25,000 of them priced in every hour,
  and 28 days of history (67 million cache rows): hourly run 456 MiB, recompute of every sku
  608, quality 279, seasonal run 475; Monday's run, which does the seasonal run and the
  recompute in one call, 641. Before, 12.5 days of history already took 1,945, 2,482 and
  2,076 (hourly, recompute, quality). The worker holds about 270 more. A step that loads a
  whole house's hours, profiles or cache at once brings the problem back.
- **Loads.** The hourly run reads `sku_day` for 38 days and `sku_hour` for 8 days for skus
  with a covered day in the last six (the rest: 26 hours), all through COPY. Until P15
  it took two such days, the least a fair value needs; a sku with yesterday and today
  covered and 48 points then had `vol` NULL against section 1 (finding E-8). The daily
  runs read 38 or 68 days of `sku_hour` in chunks of 100 skus.
