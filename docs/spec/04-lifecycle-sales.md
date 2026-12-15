# Spec 04 — Listing lifecycle and inferred sales

The API has no sales data. Sales are inferred by comparing each snapshot of a stream with
the one before it. The result is an estimate with known biases (section 8); the UI always
labels it "estimated".

Pure functions in `fah.pipeline.lifecycle`: `(state_frame, snapshot_frame, prev_ts, ts) ->
(new_state_frame, flows_frame, diagnostics)`.

## 1. Parameters (config, with defaults)

| Name | Default | Meaning |
|---|---|---|
| `BUCKET_MIN` | SHORT 0-30, MEDIUM 30-120, LONG 120-720, VERY_LONG 720-1440 | remaining minutes `[lo, hi)` per `time_left` value |
| `DURATIONS_MIN` | 120, 480, 1440 | auction lengths offered |
| `EPS_MIN` | 10 | clock tolerance |
| `PRICE_GUARD` | 3.0 | a vanished listing priced above 3 x market price is never a sale |
| `ITEM_TOL` | 0.05 | price tolerance for non-commodities in the cheapest-first rule |

Bucket bounds and durations are `ASSUMED` (FACTS D1, C2). P04 runs diagnostic D1 on real
data first and changes these values, and FACTS.md, if the data says otherwise.

## 2. State per live auction

`data/state/{house}_{kind}.parquet`, one row per auction present in the latest snapshot:
`auction_id, sku_id, unit_price, qty, time_left, first_seen_ts, censored, exp_lo, exp_hi,
qty_first`.

- `censored` is true for auctions already present in the first snapshot the tool ever
  processed for that stream (their posting time is unknown).
- `[exp_lo, exp_hi]` bounds the moment the auction expires if nobody buys or cancels it.

## 3. Expiry bounds

On every observation of an auction at snapshot time `t` with bucket `[lo, hi)`:
`exp_lo = max(exp_lo, t + lo)`, `exp_hi = min(exp_hi, t + hi)`.

On the **first** observation of a non-censored auction (it was absent at `prev_ts`,
`gap = t - prev_ts`), also use the posting window. The auction was posted in
`(prev_ts, t]`, so its remaining time at `t` lies in `(D - gap, D]`. A duration `D` is
feasible when `lo < D < gap + hi` (strict on both sides: a posting in the very second of
the snapshot is ignored). For each feasible `D` the expiry lies in
`[max(prev_ts + D, t + lo), min(t + D, t + hi)]`. Take the hull over feasible durations.
If no duration is feasible, keep the bucket bounds and count the auction in D1 as an
anomaly.

If bounds ever cross (`exp_lo > exp_hi`), reset them to the current bucket bounds and
count a `bounds_reset` diagnostic.

Worked examples (snapshots on the hour):

| Case | Observations | Result |
|---|---|---|
| New, 8 h | absent 10:00; LONG at 11:00 | feasible D = 480 only; expiry in [18:00, 19:00] |
| New, 24 h | absent 10:00; VERY_LONG at 11:00 | D = 1440; expiry in [10:00, 11:00] next day |
| New, 2 h | absent 10:00; MEDIUM at 11:00 | D = 120; expiry in [12:00, 13:00] |
| New, anomaly | absent 10:00; SHORT at 11:00 | no feasible D; bounds [11:00, 11:30]; D1 anomaly |
| Censored | first snapshot 10:00 LONG; LONG at 11:00, 12:00, 13:00; MEDIUM at 14:00 | after 13:00: [15:00, 22:00]; after 14:00: [15:00, 16:00] |
| After a gap | absent 10:00; no snapshot at 11:00; LONG at 12:00 | gap 120: D = 480 only (480 < 840, 1440 not); expiry in [18:00, 20:00] |

## 4. Classifying what happened between two snapshots

`P` = state after the previous snapshot (time `ts0`), `C` = current snapshot (`ts1`).
Work per sku.

**Survivors** are auctions in both `P` and `C`. `s_min` = the lowest `unit_price` among
survivors of the sku (NULL if none).

1. **Partial fill.** A commodity survivor whose `qty` fell: the difference is
   `sold_certain` at its `unit_price`. A survivor whose `qty` rose is impossible by FACTS;
   count it in the `qty_increase` diagnostic and treat it as unchanged.
2. **New.** Auctions in `C` and not in `P` add their `qty` to `new_qty`.
3. **Vanished.** For an auction `L` in `P` and not in `C`:
   - `expirable` = not (`L.exp_lo > ts1 + EPS`). Example: expiry bounds [18:00, 19:00],
     gone at the 15:00 snapshot: not expirable. Bounds [15:00, 16:00], gone at 15:00:
     expirable.
   - `plausible_sale` requires all of:
     a. `L.unit_price` is not NULL (bid-only auctions are never counted as sales);
     b. `L.unit_price <= PRICE_GUARD * mkt_price` of the sku in `P`;
     c. no cheaper survivor: `s_min` is NULL, or `L.unit_price <= s_min * (1 + tol)` with
        `tol = 0` for commodities and `ITEM_TOL` for non-commodities. Compare in integers.
   - Class:

     | expirable | plausible_sale | class |
     |---|---|---|
     | no | yes | `sold_likely` |
     | no | no | `cancelled` |
     | yes | yes | `ambiguous` |
     | yes | no | `expired` |

Rule c is the cheapest-first rule: buyers take the cheapest units of identical goods
first (forced for commodities, rational for single items), so a listing cannot have sold
while a cheaper identical one sat untouched for the whole interval.

Flows per sku for this transition:

- `sold_certain_qty`; `sold_qty = sold_certain + sold_likely`;
  `sold_value = sum(unit_price * qty)` over both; `ambiguous_qty`; `cancelled_qty`;
  `expired_qty`; `new_qty`; `gap_minutes = ts1 - ts0`.
- The first snapshot of a stream has no flows (NULL), and so does a transition with
  `gap_minutes > 180` (too much is unobserved). After such a gap the state is rebuilt
  from `C`: auctions that were already in `P` keep their row and bounds (tightened by the
  new observation); auctions not in `P` are treated as on a first snapshot: `censored`,
  bucket bounds only, no posting window, and not counted in D1.

### Worked example (commodity, P at 12:00, C at 13:00, `mkt_price` in P = 101)

| Auction | Price | Qty in P | Expiry bounds | In C | Class |
|---|---|---|---|---|---|
| A | 100 | 10 | [20:00, 21:00] | gone | `sold_likely` 10 (not expirable, no cheaper survivor) |
| B | 105 | 20 | [19:00, 20:00] | qty 12 | `sold_certain` 8; survivor |
| C1 | 110 | 5 | [19:00, 20:00] | qty 5 | survivor, untouched |
| D | 120 | 7 | [22:00, 23:00] | gone | `cancelled` 7 (survivor B is cheaper) |
| E | 104 | 3 | [12:30, 13:05] | gone | `ambiguous` 3 (expirable, sale plausible) |
| F | 500 | 1 | [23:00, 23:30] | gone | `cancelled` 1 (500 > 3 x 101, and cheaper survivors) |
| G | 99 | — | new in C, qty 4 | present | `new_qty` 4 |

Result: `sold_certain_qty` 8, `sold_qty` 18, `sold_value` 8x105 + 10x100 = 1,840,
`ambiguous_qty` 3, `cancelled_qty` 8, `expired_qty` 0, `new_qty` 4.
(The market price 101 follows from spec 03 on the book 100x10, 104x3, 105x20, 110x5,
120x7, 500x1; that is a test too.)

### Worked example (non-commodity)

P: H at 1,000, I at 1,040, J at 1,500, K at 1,080; none expirable. C: only I.
`s_min` = 1,040, limit = 1,040 x 1.05 = 1,092. H: `sold_likely`. K: `sold_likely`
(1,080 <= 1,092). J: `cancelled` (1,500 > 1,092).

## 5. Diagnostics (written to `diagnostic` daily, shown on the System page)

- **D1** distribution of first-seen `time_left` for non-censored auctions with
  `gap <= 75 min`; share with no feasible duration (expect under 1%); histogram of observed
  lifetime (`last_seen - first_seen`) for auctions classified `expired`.
- **D2** share of partial fills where a strictly cheaper survivor kept its full quantity
  (expect under 1%).
- **D3** item ids present in both streams of a house (expect none).
- **D4** snapshot gaps per stream; share of transitions with `gap > 75 min`.
- Class shares per day and stream, and `qty_increase`, `bounds_reset`, `qty_gt1_auctions`.

**Gate.** If D1 anomalies exceed 5% or D2 exceeds 5% over three days of data, the
assumptions are wrong: stop, record the numbers in STATUS.md and ask the user. Do not tune
tolerances until the numbers look acceptable.

## 6. Sales rates

Derived values used everywhere else, per house and sku, as of time `t`, window `W` days
(default 7):

- `covered_hours` = sum of `gap_minutes` / 60 over the transitions **of the sku's stream**
  (`snapshot` rows of that house and kind, gap = `ts - prev_ts`) in the window that have
  flows, that is all but a first snapshot and gaps over 180 minutes. It measures how long the market was
  observed, not how long the sku was listed: an hour in which the sku had no row in
  `sku_hour` is an observed hour with zero sales and stays in the denominator. A sku
  whose first `sku_hour` row is younger than the window uses the transitions since that
  row.
- `sold_per_day = sum(sold_qty) / covered_hours * 24`.
- `gold_per_day = sum(sold_value) / covered_hours * 24` (a float, copper per day).
- `avg_sale_price = sum(sold_value) / sum(sold_qty)`, rounded half up (NULL when no
  sales).
- `sell_through = sold / (sold + expired + cancelled + ambiguous)` over quantities (NULL
  when the denominator is 0).
- With `covered_hours < 48` all four are NULL.

Example: 7-day window, 160 transitions of 60 minutes with flows (8 snapshots missed):
`covered_hours` = 160. The sku had rows in 90 of those hours, `sold_qty` summing to 400
and `sold_value` to 41,000. `sold_per_day` = 400 / 160 x 24 = 60.0, `gold_per_day` =
6,150.0, `avg_sale_price` = 102.5, stored 103.

## 7. Replay

`fah replay --house H --kind K --from TS --to TS` reads the normalized archive in time
order, rebuilds the state from the first snapshot in range and rewrites the flow columns
of `sku_hour` (and the price metrics when `--metrics` is given), stamping
`pipeline_version`. The live pipeline pauses for that stream while a replay runs. Any
change to this spec's rules bumps `PIPELINE_VERSION` and is followed by a replay.

## 8. Known biases (state them in the UI help text)

- Auctions posted and bought inside one interval are never seen: sales are undercounted,
  most for fast-moving cheap commodities.
- A seller who cancels the cheapest listing is counted as a sale.
- `ambiguous` quantities are excluded from `sold_qty`; a real sale in an auction's last
  hour is therefore missed.
- Thin markets (a few listings) have noisy estimates; tiers (spec 06) account for this.
- P10 compares inferred sales with the user's own recorded sales to measure the bias.
