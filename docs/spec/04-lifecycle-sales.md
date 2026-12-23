# Spec 04 — Listing lifecycle and inferred sales

The API has no sales data. Sales are inferred by comparing each snapshot of a stream with
the one before it. The result is an estimate with known biases (section 8); the UI always
labels it "estimated".

Pure functions in `fah.pipeline.lifecycle`: `transition(state_frame, snapshot_frame, prev_ts,
ts, commodity=...) -> (new_state_frame, flows_frame, diagnostics)`. The pipeline stores the
diagnostics of each transition in `snapshot.lifecycle` (JSONB); section 5 aggregates them.

## 1. Parameters (config, with defaults)

| Name | Default | Meaning |
|---|---|---|
| `BUCKET_MIN` | SHORT 0-30, MEDIUM 30-120, LONG 120-720, VERY_LONG 720-1440 | remaining minutes `[lo, hi)` per `time_left` value |
| `DURATIONS_MIN` | 120, 480, 1440 | auction lengths offered |
| `EPS_MIN` | 10 | tolerance for snapshot times in the `expirable` rule (section 4) |
| `PRICE_GUARD` | 3.0 | a vanished listing priced above 3 x market price is never a sale |
| `ITEM_TOL` | 0.05 | price tolerance for non-commodities in the cheapest-first rule |
| `COMMODITY_TOL` | 0 | price tolerance for commodities in the same rule (added after check C1; D2 decides if it ever changes) |

In code (`LifecycleParams`) the price factors are basis points (`PRICE_GUARD` 30,000,
`ITEM_TOL` 500, `COMMODITY_TOL` 0) so every comparison is an integer one.

Bucket bounds and durations are `ASSUMED` (FACTS D1, C2). P04 runs diagnostic D1 on real
data first and changes these values, and FACTS.md, if the data says otherwise.

## 2. State per live auction

`data/state/{house}_{kind}.parquet`, one row per auction present in the latest snapshot:
`auction_id, sku_id, unit_price, qty, time_left, first_seen_ts, censored, exp_lo, exp_hi,
qty_first`.

- `censored` is true for auctions already present in the first snapshot the tool ever
  processed for that stream (their posting time is unknown), and for auctions first seen
  when the state was rebuilt (state file missing, or after a gap over 180 minutes).
- The snapshot time of the state is stored in the Parquet key-value metadata (`fah_ts`).
  A file that is missing, unreadable, or not from the stream's previous processed
  snapshot is not used: the transition is treated as a first snapshot (no flows, all
  censored). The file is replaced atomically after the database commit.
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
   count it in the `qty_increase` diagnostic and treat it as unchanged. A survivor whose
   price or sku differs from the state's is impossible by FACTS too: it is taken at its
   new values and counted in `price_changed` or `sku_changed`.
2. **New.** Auctions in `C` and not in `P` add their `qty` to `new_qty`.
3. **Vanished.** For an auction `L` in `P` and not in `C`:
   - `expirable` = `L.exp_lo <= ts1 - EPS`: the auction can have run out only if its
     earliest possible end lies at least `EPS` before the snapshot at which it is gone.
     `exp_lo` is counted from the last snapshot without the auction, and the auction was
     posted after that snapshot, so it ends after `exp_lo`; gone at a snapshot taken at
     `exp_lo` it was bought or cancelled. `EPS` absorbs the jitter of snapshot times, on
     the side of "not expired". Examples: expiry bounds [18:00, 19:00], gone at the 15:00
     snapshot: not expirable. Bounds [15:00, 16:00], gone at 15:00: not expirable; gone
     at 16:00: expirable. Bounds [14:50, 16:00], gone at 15:00: expirable (exactly `EPS`);
     bounds [14:51, 16:00]: not expirable.

     Until 2026-12-18 the rule was not (`L.exp_lo > ts1 + EPS`), which made "bounds
     [15:00, 16:00], gone at 15:00" expirable. A 2-hour auction then had no snapshot at
     which a full sale could be counted, and every auction lost one (P15 review, finding
     B-1; changed with the user's agreement, `PIPELINE_VERSION` 3).
   - `plausible_sale` requires all of:
     a. `L.unit_price` is not NULL (bid-only auctions are never counted as sales);
     b. `L.unit_price <= PRICE_GUARD * mkt_price` of the sku in `P`;
     c. no cheaper survivor: `s_min` is NULL, or `L.unit_price <= s_min * (1 + tol)` with
        `tol = 0` for commodities and `ITEM_TOL` for non-commodities. Compare in integers.
        For commodities also: no survivor at `L.unit_price` that was first seen later
        than `L` (equal `first_seen_ts` does not count: the order is unknown).
     d. not a re-post: if `L` was the only listing of its sku with a `unit_price` in `P`,
        no auction of the sku that is new in `C` has a `unit_price <= L.unit_price`.
   - Class:

     | expirable | plausible_sale | class |
     |---|---|---|
     | no | yes | `sold_likely` |
     | no | no | `cancelled` |
     | yes | yes | `ambiguous` |
     | yes | no | `expired` |

Rule c is the cheapest-first rule: buyers take the cheapest units of identical goods
first (forced for commodities, rational for single items), so a listing cannot have sold
while a cheaper identical one sat untouched for the whole interval. Among commodity
listings at one price the game sells the most recently posted first (FACTS, in-game
check C4; on the 12-hour sample, of 2,196 partial fills with another listing at their
price none left a newer one whole and 489 left an older one whole), so a listing cannot
have sold while one posted after it still has units at its price. Added on 2026-12-18
with the user's agreement (P15 review, finding B-9). Known limit: in the 12 hours after a
pause of the snapshots over 75 minutes (the weekly reset) 2.6% of the partial fills with
another listing at their price break that order, against 0.03% otherwise (FACTS, check 11
of 2026-12-23), so rule c calls a few real sales of those hours cancelled or expired. The
rule has no special case for them.

Rule d is the re-post rule. For the only listing of a sku the market price of rule b is
its own price, so rule b cannot fire, and there is no survivor for rule c: a seller who
cancels such a listing was counted as a sale at whatever price was asked. When a new
listing of the sku stands at or below that price in the same snapshot, the seller cut
the price or listed it again (auction addons cancel and re-post in one step); a buyer
who re-lists, or another seller answering an empty market, asks more. The rule holds for
both kinds; bid-only auctions do not make a listing less alone. Measured on the VPS,
2026-12-15 to 2026-12-18: 129,260 of 1,439,193 single-item units counted as sold were
lone listings (9.0%; 5.6% of the value), and 8,151 of them (117,491 of 7,710,300 g,
1.5% of the value, at about three times the average price) were followed by such a
listing. Among them one sword "sold" four times in two days at 3,500 to 8,701 g. Added
on 2026-12-18 with the user's agreement (P15 review, finding B-10; `PIPELINE_VERSION`
4). The counter `lone_reposts` of `snapshot.lifecycle` counts the listings the rule
moved. A lone listing that is cancelled and not listed again within the hour is still
counted as sold (section 8).

Flows per sku for this transition:

- `sold_certain_qty`; `sold_qty = sold_certain + sold_likely`;
  `sold_value = sum(unit_price * qty)` over both; `ambiguous_qty`; `cancelled_qty`;
  `expired_qty`; `new_qty`; `gap_minutes = ts1 - ts0` in whole minutes, rounded half up
  (59 min 58 s is 60; 180 min 30 s is 181).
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

### Worked example (equal prices, commodity)

Two listings at 100 with 10 units each, neither expirable; in C one of them is gone and
the other still has its 10 units.

| Gone | Survivor | Class of the vanished listing |
|---|---|---|
| first seen 08:00 | first seen 10:00 | `cancelled` 10 (the newer one would have sold first) |
| first seen 10:00 | first seen 08:00 | `sold_likely` 10 |
| first seen 08:00 | first seen 08:00 | `sold_likely` 10 (order unknown) |
| the first row, non-commodity | | `sold_likely` (a buyer picks the auction) |

With the first row's vanished listing expirable, it is `expired`.

### Worked example (short auctions, snapshots on the hour)

| Auction | Observations | Bounds | Gone at | Class |
|---|---|---|---|---|
| 2 h | absent 10:00; MEDIUM at 11:00 | [12:00, 13:00] | 12:00 | `sold_likely` (not expirable) |
| 2 h | the same; SHORT at 12:00 | [12:00, 12:30] | 13:00 | `ambiguous` (expirable, sale plausible) |
| 8 h | absent 10:00; LONG at 11:00 to 16:00; MEDIUM at 17:00 | [18:00, 19:00] | 18:00 | `sold_likely` |
| 8 h | the same; SHORT at 18:00 | [18:00, 18:30] | 19:00 | `ambiguous` |

Each is the only listing of its sku at a plausible price.

### Worked example (non-commodity)

P: H at 1,000, I at 1,040, J at 1,500, K at 1,080; none expirable. C: only I.
`s_min` = 1,040, limit = 1,040 x 1.05 = 1,092. H: `sold_likely`. K: `sold_likely`
(1,080 <= 1,092). J: `cancelled` (1,500 > 1,092).

### Worked example (a lone listing, rule d)

P holds one listing of the sku, at 9,000, not expirable. It is gone in C.

| New listings of the sku in C | Class of the vanished listing |
|---|---|
| none | `sold_likely` |
| one at 8,500 | `cancelled` (re-posted at a lower price) |
| one at 9,000 | `cancelled` (re-posted at the same price) |
| one at 9,001 | `sold_likely` |
| one at 9,500 and one at 8,999 | `cancelled` (the cheapest new one counts) |
| a new listing of another sku at 100 | `sold_likely` |

With a second listing of the sku at 9,200 in P that is still in C, rule d does not
apply and the first listing gone with a new one at 8,500 is `sold_likely` (rule c:
9,000 <= 9,200 x 1.05). With the lone listing expirable, the re-posted rows are
`expired`. The same table holds for a commodity that is one listing.

## 5. Diagnostics (written to `diagnostic` daily, shown on the System page)

- **D1** distribution of first-seen `time_left` for non-censored auctions with
  `gap <= 75 min`; share with no feasible duration among them (expect under 1%); histogram
  of observed lifetime (`last_seen - first_seen`, whole hours) for non-censored auctions
  classified `expired`, and the share of it within the two hours below an offered
  duration.
- **D2** share of partial fills where a strictly cheaper survivor kept its full quantity
  (expect under 1%). Also, among the partial fills that had another survivor at their
  price, the share where one first seen later kept its full quantity (expect none: it
  checks the equal-price half of rule c; not part of the gate).
- **D3** item ids present in both streams of a house (expect none).
- **D4** snapshot gaps per stream; share of transitions with `gap > 75 min`.
- Class shares per day and stream, and `qty_increase`, `bounds_reset`, `price_changed`,
  `sku_changed`, `qty_gt1_auctions`.

`fah diagnostics [--days 3] [--json]` prints the report; the daily maintenance job writes
`D1`, `D2`, `D4` and `lifecycle` rows per stream for the last day and a `lifecycle_gate` row
for the last three days.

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
- SQL: `sales_rates(house, as_of, window_days DEFAULT 7, sku DEFAULT NULL)` returns one row
  per sku with rows in the window: `sku_id, kind, covered_hours, sold_qty, sold_value,
  sold_per_day, gold_per_day, avg_sale_price, sell_through`. "Since the first row" means
  the transitions after the sku's first `sku_hour` row of the house (that row's own
  transition cannot hold a sale of the sku).

As built: 0004 defined the function; 0005 (P06) replaced it with the same results but
looks each sku's first `sku_hour` row up once per sku instead of once per transition
row (18 s to 5 s for 45,000 skus over 7 days). The market table reads the rates from
`sku_latest` (spec 02 section 2), refreshed once per house per poll.

Example: 7-day window, 160 transitions of 60 minutes with flows (the window's other 8
hours are transitions without flows):
`covered_hours` = 160. The sku had rows in 90 of those hours, `sold_qty` summing to 400
and `sold_value` to 41,000. `sold_per_day` = 400 / 160 x 24 = 60.0, `gold_per_day` =
6,150.0, `avg_sale_price` = 102.5, stored 103.

## 7. Replay

`fah replay --house H --kind K --from TS --to TS` (or `--all` for every house and kind and
the whole archive) reads the normalized archive in time order for the stream's processed
snapshots and rewrites the flow columns of `sku_hour` (and the price metrics when
`--metrics` is given; otherwise the stored ones are kept), stamping `pipeline_version` and
`snapshot.lifecycle`.

A snapshot is rewritten only when the replay holds the state before it:

- A range starting at `--from` is preceded by a warm-up: the snapshots of the 30 hours
  before it are read to rebuild the state and are not rewritten. No auction lives longer
  than 24 hours, so that state equals the one of an unbroken history, and a ranged replay
  gives the same rows as a full one.
- A snapshot the replay has no state for (the first one that still has a normalized file
  once retention has deleted older ones, or the one after a missing file) only seeds the
  state, all auctions censored, and keeps its stored rows and its `pipeline_version`.
  The flows of the following day are then computed from censored auctions (more
  `ambiguous`, fewer sales than live processing found).
- The stream's very first snapshot has no flows by definition and is rewritten as such.

A snapshot whose normalized file is gone is skipped. When the last snapshot rewritten is
the stream's newest, the state file is rewritten. The live pipeline
pauses for that stream while a replay runs (a PostgreSQL advisory lock per stream; the
waiting snapshots stay in the archive and the next poll's recovery processes them).
Afterwards `sku_day` is recomputed for the days touched. Any
change to this spec's rules bumps `PIPELINE_VERSION` and is followed by a replay.

## 8. Known biases (state them in the UI help text)

- Auctions posted and bought inside one interval are never seen: sales are undercounted,
  most for fast-moving cheap commodities.
- A seller who cancels the cheapest listing is counted as a sale. So is a cancelled
  listing that was the only one of its sku, whatever its price, unless a new listing of
  the sku at or below its price follows in the same snapshot (rule d): the price guard
  (rule b) compares it with a market price that is its own (P15 review, finding B-10).
  The value of such sales (`gold_per_day`, the tier's gold threshold) is therefore less
  sure than their count.
- `ambiguous` quantities are excluded from `sold_qty`; a real sale in an auction's last
  hour (from `EPS` after its earliest possible end) is therefore missed.
- An auction that runs out within `EPS` of its earliest possible end, at a plausible
  price, is counted as sold. That needs a posting in the first seconds after a snapshot
  (5 of about 2,985 simulated expiries).
- Thin markets (a few listings) have noisy estimates; tiers (spec 06) account for this.
- P10 compares inferred sales with the user's own recorded sales to measure the bias.
