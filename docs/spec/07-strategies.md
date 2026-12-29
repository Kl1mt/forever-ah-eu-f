# Spec 07 — Strategies, opportunities and the daily plan

Pure functions in `fah.strategy`. Inputs: the current book of a sku (spec 03), its
`sku_stats` (spec 06), fee functions (spec 05), item metadata and settings. Output:
`opportunity` rows. Every opportunity is a limit order: a quantity, a highest price to
pay, a price to list at and a time to do it.

## 1. Settings

| Setting | conservative | balanced (default) | aggressive |
|---|---|---|---|
| `MIN_ROI` | 0.25 | 0.15 | 0.08 |
| tiers allowed | A | A, B | A, B, C |
| `MAX_POSITION_PCT` (share of budget per sku) | 0.10 | 0.20 | 0.35 |

Shared: `MIN_PROFIT` 10,000 (1 g) per opportunity of the kinds `dip`, `route`, `cycle`
and `craft`; `VENDOR_MIN_PROFIT` 2,000 for `vendor` (no selling risk, so a lower bar);
`MARKET_SHARE` 0.2; `HORIZON_DAYS` 2; `STALE_FILL` 0.6; `MAX_DAYS_TO_SELL` 7;
`FALLING_KNIFE` -0.06 per day; `UNDERCUT` 1 copper; `HOLD_RATE` 0.005 per day (spec 05);
`budget` in copper; `home_house` (default 111). All are rows in `setting`; since P09B the
user keys (`home_house`, `risk_profile`, `budget`, `trade_blackwater`) are per user (section 6b).

Arithmetic conventions for this spec and spec 08:

- "Rounded" always means half up to a whole copper (`floor(x + 0.5)`), never Python's
  `round()`, which rounds half to even.
- A floor of a float expression is `floor(x + 1e-9)`, so that 0.2 x 30 x 2 gives 12 and
  not 11 on a binary rounding error.
- A division of copper by `1 + MIN_ROI` is done in integers with
  `roi_bps = floor(MIN_ROI * 10000 + 0.5)`: `x * 10000 // (10000 + roi_bps)`.

## 2. The flip planner (used by dip buys and cross-house routes)

`plan_flip(buy_house, sell_house, sku)`; a dip buy has both houses equal.

Eligibility, all required, otherwise no opportunity:

- On the sell house: tier allowed, `fv` and `vol` not NULL, `days_seen >= 5`,
  `sold_per_day` not NULL, `slope_7d >= FALLING_KNIFE`.
- The buy house book is non-empty.

Steps:

1. `drift = exp(min(slope_7d, 0) * HORIZON_DAYS)` (a falling price is assumed to keep
   falling for the days it takes to resell). `s_fair = fair * drift` and
   `s_cons = cons * drift`, each rounded half up, both from the sell house.
   `fair` and `cons` (added 2026-12-21): `low` is the lowest of `fv`, `recent` and
   `now`, where `recent = exp(l)`, `l` the forecast level of the sell house (spec 06
   section 5: the median of the last 24 hours, NULL with fewer than 12 priced hours),
   and `now = fv * exp(z * vol)`, the market price `z` was computed from (spec 06
   section 1), each rounded half up and left out when its input is NULL. When
   `low < fv`: `fair = low`, `cons = low * exp(-0.5 * vol)` rounded half up, the plan
   carries the flag `recent_price`. Otherwise `fair = fv`, `cons = fv_cons`.
   `details.recent` and `details.now` hold the two prices (NULL when unknown).
   Reason: `fv` is a median of up to seven daily medians, so after a spike or a step
   down it stays above the price the item trades at for days, and every listing at the
   new normal price then passes as a dip. A dip is a listing under the market, not a
   market that has fallen. The rule can only remove a plan or lower its profit.
   Measured on the dev dataset of 2026-12-21 (400 skus a house, 6.5 days). A replay
   over 2026-12-19 and 20 (one signal a sku and day at the first hour the cheapest
   listing was at or below the limit; `fv` from the three or more covered days before;
   outcome: the median market price of the sell house over the next 24 hours, after
   the cut, against that listing's price) gave, for `fv` alone, then with `recent`,
   then with `recent` and `now`:

   | Plan | signals | still profitable | return at the median |
   |---|---|---|---|
   | dip on 111 | 362, 205, 69 | 52%, 65%, 97% | +1%, +9%, +26% |
   | dip on 114 | 363, 210, 58 | 51%, 62%, 98% | 0%, +8%, +29% |
   | route 111 to 117 | 282, 253, 236 | 88%, 92%, 97% | +30%, +34%, +36% |
   | route 117 to 111 | 124, 76, 68 | 56%, 86%, 100% | +5%, +22%, +27% |

   The replay (`scripts/flip-replay.py`) prices one listing, not the book's depth, and says nothing about whether
   the units sell in time. The generator itself, home 111 at 12:02 UTC on the 21st:
   balanced 4 dips and 24 routes with `fv` alone, 0 and 18 with the rule; aggressive 9
   and 56, then 1 and 48. P16 measures the rule again on 21 days.
2. `limit = proceeds(s_fair, sell_house) * 10000 // (10000 + roi_bps)` (the per-unit
   price at which a unit resold at `s_fair` still returns `MIN_ROI`).
3. `(units, _) = buy_up_to(buy_book, limit)`. No units: stop.
4. `n_cap = max(1, floor(MARKET_SHARE * sold_per_day * HORIZON_DAYS))`.
   `n = min(units, n_cap)`, then lowered to the largest `n` whose `buy_cost(buy_book, n)`
   is at most `MAX_POSITION_PCT * budget` minus the cost basis of the open positions in
   that sku on any house (ledger, spec 09; zero before P10). No such `n >= 1`: stop.
   `buy_cost = buy_cost(buy_book, n)` (the cheapest `n` units).
5. Sale plan (spec 05 sections 4 and 5) at `s_fair` on the sell house with
   `ahead` = units in the sell house book priced below `s_fair`, excluding the `n` bought
   when the houses are equal (cheap units the plan leaves behind stay ahead of us). This
   gives duration, `q`, `days_to_sell`, `net_revenue`.
   `days_to_sell > MAX_DAYS_TO_SELL`: stop.
6. `exp_profit = net_revenue - buy_cost`; `roi = exp_profit / buy_cost`.
7. Conservative case: `n_c = max(1, floor(STALE_FILL * n))`, `cost_c` = the cost of the
   **most expensive** `n_c` of the `n` units (the cheapest are gone first), sale plan for
   `n_c` units at `s_cons` with `ahead` = units in the sell house book priced below
   `s_cons`, excluding the same `n` units as in step 5 when the houses are equal (the ones
   we did not get were bought by someone else). `cons_profit = net_revenue_c - cost_c`.
8. Emit when `exp_profit >= MIN_PROFIT`, `roi >= MIN_ROI` and `cons_profit > 0`.

Fields: `qty = n`, `max_buy_price = limit`, `buy_cost`, `sell_price = s_fair`,
`exp_profit`, `cons_profit`, `roi`, `days_to_sell`, `confidence`, `score`, and `details`
with the duration, `q`, `s_cons`, `z`, `fv`, the regime label, the best sell window if a
cycle is tradable, and flags.

### Worked example (dip buy, faction house, balanced)

Book: 600x10, 700x15, 900x40, 1000x200. `fv` 1,000, `vol` 0.08, `slope_7d` +0.01,
`sold_per_day` 100, `vendor_sell` 225, no budget limit, no position.

| Step | Value |
|---|---|
| `fv_cons`, `drift` | 961, 1 |
| `s_fair`, `s_cons` | 1,000, 961 |
| `limit` | 950 x 10000 // 11500 = 826 |
| units at or below 826 | 25, costing 16,500 |
| `n_cap`, `n` | 40, 25 |
| `ahead` (units below 1,000 left) | 40 |
| `days_to_sell` | (40 + 12.5) / 100 x 1.5 = 0.7875 |
| best duration | 1440; `q` 0.7191; deposit 3,375; expected loss 1,318.21 |
| `net_revenue` | proceeds(25,000) - 1,318.21 = 23,750 - 1,318.21 = 22,432 |
| `exp_profit`, `roi` | 5,932, 0.3595 |
| conservative | `n_c` 15 at 700 = 10,500; sell at 961 (proceeds(14,415) = 13,695); `ahead` 40; `days_to_sell` 0.7125; `q` 0.7543; deposit 2,025; loss 659.73; net 13,035; `cons_profit` 2,535 |
| emitted? | `roi` and `cons_profit` pass, but `exp_profit` 5,932 is under `MIN_PROFIT` 10,000: **not emitted** with the defaults. With `MIN_PROFIT` 5,000 it is emitted. |

The test checks every row, then both emission outcomes. `q` and the losses must be
computed from the inputs, not from the rounded figures shown.

### Worked example (the last 24 hours or the market now under the fair value)

The same book and statistics, with the level `l` of the sell house (`z` NULL unless given):

| `recent = exp(l)` | `s_fair`, `s_cons` | `limit` | units at or below it | result |
|---|---|---|---|---|
| unknown, 1,000 or 1,100 | 1,000, 961 | 826 | 25 | the example above, no flag |
| 800 | 800, 769 (800 x exp(-0.04) = 768.63) | 760 x 10000 // 11500 = 660 | 10, costing 6,000 | planned with 10 units, flag `recent_price` |
| 950, and `z` -1.5 (`now` = 1,000 x exp(-0.12) = 886.92, so 887) | 887, 852 (887 x exp(-0.04) = 852.22) | proceeds(887) = 843; 843 x 10000 // 11500 = 733 | 25, costing 16,500 | planned with 25 units, flag `recent_price` |
| 700 | 700, 673 | 665 x 10000 // 11500 = 578 | 0 | no opportunity: nothing at or below the limit |

(`test_recent_price_caps_the_resale_price`.)

## 3. Confidence and score

`confidence` = product of:

| Factor | Value |
|---|---|
| history | `min(1, days_seen / 14)` |
| tier | A 1.0, B 0.8, C 0.5 |
| sales certainty | `0.5 + 0.5 * sold_certain_qty / sold_qty` over 7 days (0.5 when no sales) |
| stability | 1.0 if `vol <= 0.10`, 0.8 if `vol <= 0.20`, else 0.6 |
| deposit unknown | 0.9 if `vendor_sell` is NULL, else 1 |
| track record | hit-rate factor for (strategy, tier) of the user's home house and profile (spec 11 section 5), 0.5 to 1.2; 1.0 when nothing is stored |

The product is cut to 1.0. A strategy and tier that the track record switched off gives no
opportunity at all. Craft opportunities are shared by all profiles, so their factor is
applied to `confidence` and `score` when they are read for a user (P16).

`score = cons_profit / (buy_cost * max(days_to_sell, 0.25)) * confidence` — conservative
profit per copper invested per day, weighted by confidence. Lists sort by score.

Example continued (taking `MIN_PROFIT` 5,000 so that the opportunity exists):
`days_seen` 9, tier B, certain share 0.7, `vol` 0.08:
`confidence` = 0.6429 x 0.8 x 0.85 x 1.0 = 0.4371;
`score` = 2,535 / (16,500 x 0.7875) x 0.4371 = 0.0853.

## 4. Strategies

Nothing is resold at or over the price of vendors who sell it without limit (spec 01
section 6): no such `dip`, `route`, `cycle` or `craft`.

**Dip buy** (`dip`). `plan_flip(home, home, sku)` for every eligible sku.

**Cross-house** (`route`). `plan_flip(X, Y, sku)` for X, Y in {home house, Blackwater},
X != Y, for skus listed on X whose stats on Y are eligible. The UI notes the travel.
Routes involving the other faction's house are not generated (spec 05 section 8).

**Vendor flip** (`vendor`). For every sku with `vendor_sell` known and positive, except the
items no vendor takes (spec 01 section 6; the sell advice of section 5 has no `vendor`
option for them either):
`(units, cost) = buy_up_to(book, vendor_sell - 1)`; `exp_profit = units * vendor_sell -
cost`; `cons_profit = floor(STALE_FILL * exp_profit)`; `days_to_sell = 0`;
`confidence` = 1.0, or 0.7 when `bonus_key` is not empty (the vendor price of a suffixed
item can differ; the UI says "check the tooltip"). Emit when
`exp_profit >= VENDOR_MIN_PROFIT`.
`score = cons_profit / (cost * 0.25) * confidence`.
Example: book 150x12, 200x8, 224x5, 230x40 with `vendor_sell` 225: 25 units, cost 4,520,
`exp_profit` 1,105 (below the threshold: not emitted).

**Cycle trade** (`cycle`). When the sku's cycle is tradable (spec 06) and the current hour
lies in the buy window (the three window hours plus one hour either side; hour of week
for a `weekly` profile, hour of day for a `daily` one): run the flip planner with `s_fair`
replaced by `exp(l + w_sell)` and `s_cons` by `exp(l + w_sell - 0.5 * vol)`, each rounded
half up. `l` is the forecast level (spec 06 section 5; NULL: no cycle opportunity) and
`w_sell` the mean `effect` over the three hours of the sell window, the same smoothed
value that chose the window. `details` carries the sell window as a time.
As built (P15, h2-9): the buy window is checked again whenever a user's rows are read
(`Replanner.open_cycles`), with the clock of the request and the cycle the statistics
carry then. A cycle row is stored inside its window and stays active until the next
generation of its house, which is minutes away in normal running and hours when
snapshots stop; outside the window the row is left out for every user. Before, only a
row that was re-planned (sized to the position cap, cut to the budget, or with units
others bought) met the clock, so the same row ended for one user and stayed for
another. Example (`test_a_cycle_row_ends_for_every_user_when_its_buy_window_ends`): a
daily cycle whose window hours start at hour H, the row stored at H. A request at H + 3
shows it, at H + 4 and at H + 22 not, at H + 23 again (the hour before the window),
the same to a user without a budget and to a user whose row is sized.

**Crafting** (`craft`). Spec 08 writes these rows.

As built (P08): houses per strategy. Dip and cycle trades run on the home house. Vendor
flips run on the home house and on Blackwater (both open to the user's character).
This rule decides what a user is offered (P15, h2-8; the user's decision of 2026-12-19):
a dip or cycle trade on Blackwater is offered to the users whose home house is Blackwater
and to nobody else, although every character can use that house. There is no setting
for it. Section 6b step 2 applies the rule.
**Trades on Blackwater are a choice of the user** (setting `trade_blackwater`, off by
default; the user's decision of 2026-12-24). Off: no route and no vendor flip on
Blackwater is in the user's list, plan, alerts or daily plan message
(`generate.trade_houses`, applied in section 6b step 2). Generation still stores these rows
for every home house, so switching it on shows them at once, and Blackwater's prices are
collected and shown as before. Stock already held there keeps its sell advice. For a user
whose home house is Blackwater the setting means nothing and reads as off. Example
(`test_blackwater_is_left_out_until_the_user_trades_there`): home 111, off: the dip and the
vendor flip on 111; on: also the route 111 to 117 and the vendor flip on 117; home 117: the
vendor flip on 117 either way.
Routes run home -> Blackwater and Blackwater -> home. Nothing is generated on the other
faction's house. A plan that is not emitted is returned as a reason (`Reject`), counted
in the job's detail.

## 5. Sell advisor

For each open position (house, sku, `n` units, average cost) from the ledger (spec 09),
evaluate options and recommend the one with the highest value:

| Option | List price | Notes |
|---|---|---|
| `now` | `min_price - UNDERCUT` (or `fv` if the book is empty) | `ahead` = 0 |
| `fair` | `s_fair` as in section 2, if above the `now` price | `ahead` = units below it |
| `peak` | forecast `p25` at the sell window (tradable cycle) or at the best horizon with forecast skill | wait until then; only if such a forecast exists |
| `vendor` | `vendor_sell`, no cut | if known |

`value = net_revenue - HOLD_RATE * n * s * expected_days`, with `s` the option's list
price and `expected_days` that of its sale plan (spec 05 section 5, `(D / 1440) / q` of
the chosen duration) plus, for `peak`, the days to wait until the sell window. For
`vendor`: `value = n * vendor_sell`, no wait. Ties go to the earlier option in the table.
Rules on top:

- Regime `falling` with `slope_7d < -0.03`: recommend `now` unless another option's value
  exceeds 1.10 times the `now` value.
- When `proceeds(list price) < average cost`, add the flag `below_cost` with the loss, and
  say how far `fv` has moved since the purchase. Never hide a loss.
- No statistics for the sku: show `now` only, flagged `no_history`.

Output per position: option, list price, duration, expected net, expected profit against
cost, and a one-line reason built from the numbers.

As built (P10, `fah.strategy.advisor`, pure; `GET /api/positions` and the plan's sells):

- `now` with an empty book lists at `fv`; a price below 1 copper is raised to 1.
- `peak`: with a tradable cycle, `p25` of the first forecast horizon (6, 24, 72, 168 h)
  at or after the next sell window opens, waiting until the window; none when the window
  is more than 168 h away. Without one, every horizon whose tier has forecast skill
  (`sku_stats.flags.forecast_skill`) is tried, waiting the horizon, and the best value
  is the `peak` option. `ahead` is the current book below the price. A `p25` with a
  fraction of a copper is rounded half up; under half a copper there is no `peak`.
- `no_history` (no statistics, no `fv` or no sales rate): `now` is valued at
  `proceeds(n * price)`, no sale plan; the vendor option is still offered. The reason
  line then names no duration and no number of days ("List 10 at 0.09 g: not enough
  sales history, net 0.85 g if it sells"; "no price history" without `fv`).
- The `falling` flag is set whenever the rule applies, also when `now` wins anyway.
- `deposit_unknown` (spec 05 section 3) is set when the item has no vendor price and the
  listings are valued by a sale plan, which then counts the deposit as 0; not with
  `no_history`, where no sale plan is made.
- `below_cost` compares the chosen option's per-unit return (`proceeds(price)`, or the
  vendor price) with the average cost; the loss is the cost basis minus
  `proceeds(n * price)`. "How far `fv` has moved since the purchase" compares `fv` with the
  `sku_day.median_mkt` of the day the oldest lot was bought (the latest day before it if
  that day has none), since the fair value at purchase is not stored.
- Advice is given for skus of every tier, D included.
- For goods that vendors sell without limit (spec 01 section 6) the vendor's price is no
  ceiling: the advice can name a price above it (kept by the user, 2026-12-26). On
  Blackwater players pay more (FACTS.md section 1).

## 6. The daily plan (allocator)

Input: active opportunities, `budget`, open positions.

1. Keep the best-scoring opportunity per (sku, buy house); a sku is bought once.
2. Sort by `score` descending. Walk the list; take an opportunity when its `buy_cost` fits
   the remaining budget and its item class holds under 50% of the budget so far. When it
   does not fit, re-plan it with the quantity that fits and take it if it still meets
   section 2 step 8. A craft is not re-planned: of the budget it takes only what is still to be
   bought for it, it comes the earlier the more of its goods are there, and a craft that does not
   fit is made of the goods that are held ("The goods of a craft count once").
3. Output: the buy list (item, quantity, limit price, cost), the craft list, the sell list
   from the sell advisor, totals (capital used, expected profit, conservative profit).
   As built (P10): the sell list holds every open position with advice, the best
   expected profit against cost first; it does not depend on the budget. The Dashboard
   shows the first ten until "Show all", and its "To do" counts ten sales a day at most,
   less those ticked (P18: after an import every kind of goods in the bags is a position).
   Since 28 December 2026 without the units that its crafts need ("What the crafts keep").

As built (P08): "a sku is bought once" means across houses too: after step 1 the walk
skips a sku already taken, so the next-best house's opportunity for it can only be taken
when the first did not fit. The class rule reads "after taking it, the class holds at
most `floor(0.5 * budget)`"; the room for a re-plan is the smaller of the remaining
budget and the class's remaining room. Vendor flips count against the budget like any
buy. A budget of 0 (the Settings default) means "not set": no per-sku cap applies and
the plan asks for a budget.

**One craft per cooldown (2026-12-24).** Of the crafts that share a cooldown (spec 08 section
2) the plan holds one. They stand together in the walk at the place of their best score,
ordered by conservative profit per hour of cooldown times confidence,
`cons_profit * confidence / (crafts * cooldown)`: the cooldown is what is scarce, not the
gold. The first that fits is taken, the others are counted as "share a cooldown with a craft
in the plan". Flips and the Crafting page list them all. Example
(`test_one_craft_per_shared_cooldown`): Arcanite, 2 crafts, 47 h, 24 g, conservative 20 g,
confidence 0.8, score 0.3: 0.170 g an hour; Undeath to Water, 3 crafts, 23 h, 0.93 g,
conservative 9 g, confidence 0.9, score 3.0: 0.117 g an hour. With 100 g Arcanite is taken,
first in the plan; with 40 g it is over the half an item class may hold, and Water is taken.
Where step 1 keeps such a craft, it keeps the best other opportunity of the same product, too:
when Arcanite takes the cooldown, a dip of Essence of Water can still be in the plan
(`test_a_flip_follows_the_craft_that_loses_its_cooldown`).
How often the craft is made is another cut, before the walk: once per character able to make
it who does not wait for the cooldown after a logged craft, and no more often than the market
takes in the horizon, less what was made in it (spec 08 section 4).
Two known limits. It is one craft per group for all characters together: when the market takes
fewer than several alchemists can make, the others get nothing from the plan. And a dear
transmute with a low score stands in front with its group, where it can push better flips out
of a small budget: 0.2 to 1.5% less conservative profit over 4,000 random plans of real flips,
but not once in 780 plans for the recorded hours.

**The stock held counts (P15, decided by the user).** The budget is the gold tied up in
trades, so the walk starts with `budget - held`, where `held` is the cost basis of all
open positions of the user (every sku and house; `allocate(..., spent=held)`). The plan
ignored it before: with 15 g of a 20 g budget in stock it still planned 7.3 g of buys.
With `held >= budget` the plan has no buys and says so (a craft that is begun may still be
finished, below). One correction keeps the plan
steady while the user works through it: a purchase logged with "I bought this" from a
flip of the current snapshot (same match as "units other users bought", section 6b) is
in `held`, and the row it came from stays in the plan until the next snapshot shows the
smaller book. That row takes from the budget only its cost less what was paid from its
book (`paid`), so the purchase is not counted in both and the rows below it are not pushed
out. It counts for at most as many units of that sku as are there to be sold again, on whatever
house, or came from a flip of the current snapshot and went into crafts since: units that are
there for a craft do not. The position cap counts it at once (section 6b): when what is held
leaves too little room under it, a dip, route or cycle row gets smaller or leaves. The units that
the cap took off are not in the row any more, so they come off the credited ones first:
`paid` is the share of what was paid for `max(0, min(bought, there) - capped)` of the `bought`
units, with `capped` the units offered (after those that other users bought) less the units of the
sized row. With both rules for the same units the rest of the row cost nothing and other rows came
in for that gold: on the recorded market of 23 December a plan for 100 g named about 10 g too much
after half of a row was bought (29 December 2026). The class rule is unchanged: it counts the
plan's rows, not the stock. The totals carry `held`, `capital` (the cost of the plan's rows) and `used` (`held` plus what the rows take; over the budget only
when `held` alone is, for crafts that are begun, or for the vendors' goods of a log, both below).
Example (`test_the_stock_held_counts_against_the_budget`): budget 200,000, rows of 10,000,
24,000 and 39,000; with 150,000 in stock the first two are taken, `used` is 184,000, and the
third is left out: for the 16,000 that are left it would be 26 units for 15,600, whose profit
of 9,028 is under `MIN_PROFIT`. Example
(`test_a_purchase_logged_from_a_row_is_not_counted_twice`): 127,000 in stock, the three rows
use the budget to the copper; after the 24,000 row is bought and logged, `held` is 151,000,
the other two rows stay whole and `used` is still 200,000. The bought row now has 13 units, since
the cap took 7 off, and is credited with the other 13, so it takes nothing more. Example
(`test_the_rest_of_a_row_at_the_position_cap_costs_what_it_costs`): budget 110,000, so the cap is
22,000; 78,400 in stock, rows of 10,000 and 21,600 (18 of 20 units offered at 1,200). After 9 of
the 18 are bought, `held` is 89,200, the row has 9 units for 10,800 and is credited with none,
since the cap took 11 off; `used` stays 110,000 and no other row comes in. Example
(`test_a_row_that_the_position_cap_cut_in_part_is_credited_with_the_rest`): budget 150,000, the
cap is 30,000; 116,000 in stock, rows of 10,000 and 24,000 (all 20 units). After 10 of the 20 are
bought the cap leaves 15: 5 off, 5 credited, so the row of 18,000 takes 12,000, and `used` stays
150,000. For a craft the next paragraph does the same.

**The goods of a craft count once (28 December 2026, decided by the user).** Reagents that were
bought for a craft are in `held`, and until then the craft took its whole cost from the budget
once more. A plan that used more than half of the budget lost its own crafts while the user
bought their reagents, and then it offered these reagents for sale, below their cost. Now
(`allocate(..., goods=)`, `strategy/goods.py`):

- *A craft takes from the budget what is still to be bought for it* (`Goods.need`). That is read
  off its own shopping list with the stock of its house. Nothing is bought that is held, or that
  something held stands in for: with a bar in the bags the ore for it is not needed. Where the
  list buys a reagent ready made, raw goods stand in for as many units as the stock has
  everything for. A missing unit costs the average of its line, the sum per line rounded half up
  (of an item on two lines the cheaper one is bought first). `used` is `held` plus all this.
- *A unit counts for one craft.* Before the walk that makes the plan, another one hands out the
  goods: each craft that fits claims the units that its own list names. In the plan a craft gets at
  its turn what it claimed and what nobody did; what a craft claimed that is left out is free for
  those after it. So goods stay with the rows that they were bought for, and the rest helps where it
  can. When two rows name the same reagent, what is held counts for one of them, mostly the better
  one, also when it was bought for the other. That one asks for it again, and the sum is the same.
- *The more of a craft is there, the earlier it comes.* It stands in the walk by what it earns on
  the gold that is still to be spent for it, `score * buy_cost / to buy` (first of all when
  everything is there). Otherwise an hour later a new craft, or a flip of the same product, took the
  place of one whose goods had been bought. In the half that an item class may hold every craft counts
  with its whole cost, as before. On the page the rows keep the order of the plain score.
- *Whom the goods were bought for* is a guess that this `to buy` needs. The first guess is the crafts
  that the walk by the plain score takes within the budget and without goods that stand in for
  others: these are the rows of the plan while the prices stay. Crafts that fit only with the 5%
  below claim what is left after that. So what is bought for a row brings in no craft that had no
  room beside it. The second guess is what this walk takes with the 5% and with such goods, for a
  craft that has become dearer since its goods were bought, and the third one every craft that could
  use the goods. Each is corrected: when a craft of the plan got fewer goods than it was ranked with,
  or one that is not made was ranked with any, the plan is made again with what these have to buy,
  until every craft stands where the goods bring it that it gets. The plan of another guess is taken
  when its crafts use some goods that the first one leaves over, goods worth more in all (at the
  prices of their lists), and its conservative profit is not lower.
- *Of the crafts of one cooldown* the one that earns most per hour of it is still first. What the
  auction house would take if the goods held for a craft were sold instead counts as profit of this
  craft (`Goods.saved`), so a transmute gives way to another one only for more than that. The group
  stands at the place of its first craft or, if that is better, of the best plain score in it: goods
  for a craft that is not made bring nothing forward.
- *To finish a craft of which at least half is there the plan may go beyond the budget*, by 5% of it
  (`FINISH_SHARE`) for all such crafts together, less what `held` alone is over it. Half means
  `2 * to buy <= buy_cost`. The prices of the plan are not those that the user pays, and without
  this rule the last crafts dropped out with most of their goods bought. The plan never asks for
  goods beyond 105% of the budget (but for vendors' goods of a log, below).
- *A craft that does not fit is made of the goods that are held*, as often as those allow that no
  other craft claimed; a reagent that comes several at a time counts in whole batches. What is
  missing and sold by a vendor is bought, as far as the budget goes. The row is marked `replanned`
  when the number is smaller. The half of its item class does not stop it, because next to nothing is
  bought. It is left out below `MIN_PROFIT` (a craft with a cooldown is worth a single cast), and
  when vendors' goods are all that is held of it.
- *What is there for something else brings no craft into the plan*, and none forward: goods that were
  bought to be sold again (spec 09 section 3, "What the units are there for"), and the reagents of a
  craft that waits for its cooldown ("What the crafts keep"), as far as no craft of the plan claims
  them. Once the rows of the plan are chosen both go into its crafts, but only in place of what would
  have to be bought, and no craft gives up goods of its own for them. Until then a craft takes from
  the room what it lacks without them, so it is still there when the user has bought the other rows.
  The plan puts units from a flip of the current snapshot into no craft: its row stays and has been
  paid with them.
- *A craft that is logged changes nothing else until the next snapshot.* The plan is made as if the
  crafts since its prices had not been made yet (the time of the trade counts, not when it was
  logged): the goods that went into them count as there, and what was made of them does not
  (`Goods.crafted`). Then every row takes its goods from the stock as it really is, and what was made
  of a row comes off it (`Goods.settle`). So the other rows stay, and so does what is still to be
  bought for all of them, whether the reagents of a craft were made in one go with it or logged by
  themselves. For which of two rows a reagent was made the log does not say: one of them can ask
  again for goods that the other then no longer needs (about 1 in 500 logs on random plans). And a
  flip of a reagent can get larger again: the position cap counts what is held now, and what went
  into the craft is not.
  - *Which goods a row takes.* Each row keeps what its crafts have left of the units that the plan
    gave it. When some of these were made into a reagent, it takes the reagent first, as far as no
    row counts on it. Then it takes what nobody needs, and then the rest of what was made, until it
    lacks no more than in the plan. What a craft takes of the product of another row is to be made
    again for that row; the rest of it is there to be sold.
  - *What a craft with a cooldown made* cannot be made again for days. It goes into another craft of
    the plan in place of a purchase, and the plan then asks for less
    (`test_what_a_cooldown_made_is_not_bought_as_well`).
  - *Goods that went into something else* are gone, as goods are that were sold. When the rows
    together lack more of something than before and that costs more, the plan is made once more, of
    the stock as it is. What is finished of the rows of the first plan needs no more goods in the
    second one and is for sale; what else was made of an offer since its prices is no longer to do.
    So a miner who smelts all of the ore keeps the Arcanite, for which the bars are there, and has to
    buy ore for the row that needs it as ore. A craft that was made of goods that the plan had for
    another row takes nothing away: the other row lacks them now, and this one lacks so much less.
    The same holds for a reagent that was made of them.
    What vendors were paid with a log does not count while the first plan is made, because the row of
    its craft had the room for it. So after a craft that the plan does not have there is that much
    more room until the next snapshot or until the plan is made once more, also when its product is
    sold, and `used` can go beyond the 105%.
  - *How much of a row is done* is counted by the reagents of the logs as in spec 08 section 4, and
    by the units when another recipe made the product. What a lucky craft gives beyond the expected
    yield is there for the other crafts. With a cooldown only its own casts count, not what another
    recipe made of the same item. The row then says no more than can still be cast, and a cast that
    only the addon saw counts, too: a row for two of three alchemists, because the goods allow no
    more, stays when the third one casts something else. When the craft that took
    the cooldown is all done and a character is left who can make another craft of this cooldown, that
    craft follows, as often as it can still be made, with the room that the others leave. When nobody
    is left, the others are no longer counted as left out because of a craft in the plan.
- *The row says what is still to be bought*: `to_buy`, and `missing` on each line of its shopping
  list. The sentence of the opened row, the list, both copy buttons and the daily message name only
  that. The closed row shows what all of the reagents cost. With nothing of it held `to_buy` is
  `buy_cost`, and the lines have no `missing`.

So the plan keeps its rows and `used` while the user works through it, whatever part of the lists
is bought and whatever is made, as long as the prices of the plan hold (random plans:
`test_following_the_plan_does_not_change_it`, `test_a_craft_that_is_logged_changes_nothing_else`).
The few exceptions are below. Example (`tests/test_api_transmutes.py`): a budget of 600,000, 100,000
of it in four Essences of Water that no craft needs, and the plan "2 x Transmute: Arcanite" for
290,000, of 2 ore at 3,000 and 2 crystals at 142,000:

| Bought for it | `held` | To buy | `used` | Before |
|---|---|---|---|---|
| nothing | 100,000 | 290,000 | 390,000 | 390,000 |
| 2 crystals | 384,000 | 6,000 | 390,000 | 674,000: does not fit |
| 2 crystals, 2 ore | 390,000 | 0 | 390,000 | 680,000: does not fit |

Before, Undeath to Water took the cooldown in the second and third row, and the crystals were for
sale. When the crystals rise to 150,000 after that, Arcanite costs 306,000, over the half that an
item class may hold: it stays, nothing is left to buy. With only the crystals bought it leaves the
plan. Second example: a budget of 300,000 and 393,400 in stock (the essences, 2 crystals, 1 bar):
nothing is bought, and the plan makes one Arcanite instead of two.

Examples (`tests/test_goods.py`). What is begun: a budget of 10,000 with 6,900 of other stock has
room for bags (2,000, score 0.9) or for gloves (2,000 of cloth, score 0.5). With cloth for 900 in
stock 1,100 are still to be spent, 0.5 * 2,000 / 1,100 = 0.91: the gloves are planned. With cloth
for 880 it is 0.5 * 2,000 / 1,120 = 0.89: the bags are planned, and 8 of the 20 gloves are made of
the cloth.

The guesses: a budget of 20,000 with 17,100 of other stock. Boots of 62 leather for 3,100 (score 0.9)
have no room, bags of 40 leather and 40 cloth for 2,800 (score 0.5) are the plan. When the 40 leather
are bought, the boots would lack only 1,100 and fit with the 5% beyond the budget. The first guess
gives the leather to the bags, and the plan stays.

The last guess: a budget of 10,000, all the goods of 23 gloves (4,600 of the 5,000 that an item class
may hold, score 0.37), and a new flip of the same class for 460 (score 0.38). With the first guess
the flip takes the room, 8 pairs of shoulders (score 0.16) the goods that they share with the gloves,
and after 7 gloves of the rest cloth for 1,440 is unused. With the last one the gloves come first and
use everything: the plan is the 23 gloves.

The 5%: a budget of 20,000 and 60 boots of 2 leather at 50 each, 6,000 in all.

| Leather held | Other stock | To buy | Plan |
|---|---|---|---|
| 60 (3,000) | 15,000 | 3,000 | 60 boots, `used` 21,000 |
| 60 (3,000) | 15,001 | 3,000 | 30 boots of what is held |
| 59 (2,950) | 15,000 | 3,050 | 29 boots: less than half is there |
| 59 (2,950) | 14,000 | 3,050 | 60 boots, they fit the budget |

What was made: a budget of 2,000 with 1,140 of other stock, a row of 5 plates of 2 ore each, and 4
mails of a plate and a leather each. Ore costs 30, plates 90 and leather 50, and the list of the
mails names plates (`allow_subcraft` is off). The user has bought 8 ore and made 2 plates of 4 of
them. The row says 3 plates and lacks 2 ore, as before, the mails lack 4 plates and 4 leather, as
before, `used` is still 2,000, and the 2 plates are for sale. With 1,141 of other stock there are no
mails, before the log and after it.

What was made for another craft: 10 mails of a plate each and a row of 15 plates. A plate is made of
2 ore, which is cheaper than to buy it, so the list of the mails names ore. The budget is 2,000 with
500 of other stock. The user buys 20 ore, makes the 10 plates of the mails by themselves and logs
them. The plan is still 10 mails, now with these plates, and 15 plates, for which 30 ore are to be
bought. When the mails are logged, too, only the 15 plates are left.

What is to be made again: a row of 10 plates of 2 ore each, 4 mails of a plate each, and 28 ore. The
10 plates are made, and then the mails, of 4 of these plates. The row says 4 plates, and has the 8
ore that the plan had for the mails.

**What this does not do.** The rows stay as long as the prices of the plan hold. The user pays other
ones, and an hour later all of them are new. Trials with the recorded market of 23 December: five
crews (one alchemist and two alchemists with the balanced profile, and four characters with seven
professions in each of the three profiles) with budgets of 50 to 1,000 g. An evening buys its way
through the plan of one hour, a line or half of one at a time, and reads the plan again after each.
"With crafts" it also makes what is complete, all of it or a part, and logs it from its row. "An hour
later" buys a part of the reagents and reads the plan of the next hour. Lost is what goods that were
bought for the plan's crafts cost, less what their sale would bring, when the plan offers them for
sale (in an evening at the worst moment).

| Trial | Before | Now |
|---|---|---|
| 120 evenings at the prices of the plan | 427 g lost, 84% of the crafts stay | nothing, 100% |
| the same, everything 3% dearer | 661 g, 81% | 4 g, 96% |
| the same, 10% dearer | 1,245 g, 74% | 13 g, 93% |
| 180 evenings with crafts | 589 g, 60% of the crafts made | nothing, 98.5% |
| 480 plans an hour later, reagents for 21,202 g | 9,836 g of them for sale, 383 g lost | 808 g, 13 g |
| the same, 5% dearer (22,262 g) | 11,510 g, 935 g | 978 g, 60 g |

The missing 1.5% (of the crafts by their cost) are from 6 of the 180 evenings: two crafts of the plan
need the same reagent, the auction house has a unit less than both, and the trial makes no craft of
which something is missing. The last two lines count the goods of crafts that left the plan. At the
prices of the plan these are the goods of transmutes that gave way to a better one (two thirds of it
crystals that sell above their cost by then); with everything 5% dearer that is true of 755 of the
978 g. Goods for another 167 g (7 g lost; 5% dearer 175 g and 15 g) are for sale because the market
takes fewer of a craft than an hour before. And:

- A craft that no longer fits leaves the plan or is made of its goods. That is one of which less than
  half is there, one that still needs more than the 5%, and one whose whole cost is over the half
  that an item class may hold while something is still missing.
- A log changes `used` when the craft was made another way than the list says: of ore that the plan
  had for another row, while the list buys the bar. A small row can then come or go.
- When the user makes a craft that the plan had left out, of goods that it had for its rows, and buys
  these goods again, that craft counts as a row of the plan until the next snapshot, and another one
  can have to leave (87 of 840 random evenings in which somebody did just that).
- What was made of a reagent that has a row of its own counts for this row or for a craft that uses
  it. After the next purchase the row can say a few more or fewer than before, with the same `used`.
- While the plan is over the budget to finish a craft, buying for this craft can take out a row that
  is not begun: the craft then comes first and takes the room.
- The craft that follows on a cooldown can shrink or leave while its list is bought or made, mostly
  when it earns more than the one that is done. That needs two characters who can use the cooldown,
  and a first craft that not all of them can make (33 of 2,743 random evenings with up to five).
- After goods went into something else and the plan was made once more, a row that only this second
  plan has still takes room and goods for the crafts that are made of it, so another row can leave.
  And a reagent that is made by itself is for sale when the first plan had a row of it, also when the
  page no longer shows this row (together 32 of 3,322 steps on random plans). Both last until the
  next snapshot.
- Goods from earlier that several lists can use may go to another craft while the user buys, and rows
  with them (random plans with much of such stock: 1.0% of the looks). When they stood in for a
  purchase and do so no longer, the plan asks for a little more (14 of 400 random plans with such
  goods for sale, 0.2% of their gold).
- A line has one average price, so `used` can move by a little when the first units are cheaper,
  and a small row that had just fit can drop out (4 of 3,000 random evenings in which each list had
  prices of its own; 62 with goods from earlier). It also moves by a little when a craft was made of
  goods that the plan had for another row, because these units cost something else on that list.
- Reagents count for the position cap (section 6b), so buying or making them can make the row of a
  flip of the same item smaller, or take it out.
- Reagents that a recipe makes several at a time can leave units over. The list for the crafts that
  are left is a part of the whole list, rounded up: for the last batch it can be a few units short,
  or name a few that the crafts do not need, and the row then asks for them. So a log can change
  `used` a little (about 3 of 100 logs on random plans with many such recipes, mostly by less than
  half a percent) and, seldom, move another row by one craft.
- When two recipes make one reagent and the list names the goods of both, the plan cannot tell which
  of them the list means. The row can then ask for goods that the craft does not need.

**What the crafts keep (28 December 2026).** Units that a craft needs are not on the sell
list. Before, the plan said "Craft 2 x Transmute: Arcanite" and, once the user had bought the
reagents and logged them, offered them for sale below their cost. The claims on the stock, in
this order, a unit being kept once:

1. each craft of the plan: the goods that it was planned with;
2. each craft of the plan once more: raw goods for a part of what its list still lacks (an hour
   later it may name ore instead of bars); the crafts that the budget has no room for when the
   row is cut; and with a cooldown one for every character who can make it (at most the stored
   quantity), those who still wait included;
3. each craft that is left out only because its cooldown is running or the market takes no
   more of it for now (spec 08 section 4), of
   crafts that share a cooldown the one the plan would take, and none when one of them is in
   the plan: one for every character who can make it, at most the stored quantity.

The first part of claim 2 goes by what the list still lacks. For all else the claims 2 and 3 take the
reagents of the recipe from the stock on the house of the craft (an item with variants: the base
one). For the units of a reagent that are missing they take what the user's professions make them of,
by the recipes the calculation may use (spec 08 section 2), as far as that is held: ore while the
bars are missing. There the shopping list does not decide: it can name ore while the bars are in the
bags, and it changes from bars to ore and back with the hour's prices. The claims 2 and 3 leave alone
what is for sale until the next snapshot: units from a flip of the current one, and what was made of
a row of the plan since its prices. What is held beyond the claims stays on the sell list with the
smaller quantity and the cost of the units that leave first.
`GET /api/plan` answers `kept`: per house and item the units kept (`qty`) and held, and the crafts
they are for; the page names them under the sell list. Without a budget there is no plan and nothing
is kept, and the Inventory page still advises on everything.

Example (`tests/test_api_transmutes.py`), two alchemists, one of them a miner, plan "2 x
Transmute: Arcanite" (1 Thorium Bar and 1 Arcane Crystal each):

| Held | On the sell list | Kept |
|---|---|---|
| 2 bars, 2 crystals | nothing | 2 bars, 2 crystals |
| 7 bars, 1 crystal | 5 bars | 2 bars, 1 crystal |
| 6 ore | 4 ore | 2 ore |
| 6 ore, 1 bar | 5 ore | 1 bar, 1 ore |
| 3 bars, 5 crystals, both alchemists wait | 1 bar, 3 crystals | 2 bars, 2 crystals |


## 6b. Several users (P09B)

`setting` holds installation-wide strategy overrides; each user's `home_house`,
`risk_profile` and `budget` are in `user_setting` (spec 02 section 5). Market data is
shared, so generation runs once per house, not once per user:

1. **Generation** (section 7) runs for every home house in use (the home houses of the
   enabled users; the default 111 when there are none) and, for each, with each of the
   three risk profiles and **no budget**. Rows carry `profile`; a vendor flip does not
   depend on the profile and is stored once with `profile` NULL.
2. **Selection** (the API, per request): the user's rows are the active flips of the
   user's profile (and the vendor flips) whose buy and sell houses are both reachable from
   the user's home house (home, and Blackwater when the user trades there, section 4),
   plus the user's crafts (spec 08 section 4). Of these, a dip or cycle row is the user's
   only when it is on the user's home house (section 4). Dips and cycle trades on
   Blackwater are stored when some user's home is Blackwater (step 1); selecting by
   reachable houses alone showed them to every user, so what one user was offered depended
   on another account's home house (P15, h2-8). Routes and vendor flips on the reachable
   houses are the user's. Example
   (`test_a_dip_on_blackwater_is_for_users_whose_home_it_is`): the admin's home is 111,
   bob's is 117, both trade on Blackwater; the dip on 117 is in bob's list and not in the
   admin's, and the route 111 to 117 is in the admin's.
3. **Sizing**: a dip, route or cycle row whose `buy_cost` exceeds the user's room
   `floor(MAX_POSITION_PCT * budget)` minus the cost basis of the user's open positions in
   the sku on every house (P10; section 2 step 4) is re-planned with the user's settings
   and that room; no room left drops it. The allocator's re-plan uses the smaller of its
   own room and this one. Re-planning follows the allocator's re-plan path; a row whose
   re-plan is not emitted is dropped. Vendor
   flips and crafts have no position cap. Without a budget nothing is sized.
4. The allocator (section 6) runs on the sized rows with the user's budget.

A sized row equals what generation with the user's own settings (budget included) emits:
generation caps `n` at the largest count whose cost fits the cap, and when the uncapped
cost already fits, the cap does not change `n`. Tests: the section 2 example for every
profile and budgets from 50,000 to 1,000,000 (`tests/test_personal.py`).

The reverse does not hold (P15 review, finding D2-3): only plans that pass section 2
step 8 at their full size are stored, so a plan that fails it at full size and would
pass it at the size the user's cap allows is not offered. Example: book 500 x 30,
820 x 45, 1,000 x 200, `fv` 1,000, `vol` 0.30, tier A, 400 sold a day, balanced. Without
a budget: 75 units with `cons_profit` -133, not stored. With a budget of 75,000 (cap
15,000) generation would emit 30 units for 15,000 with `cons_profit` 5,674; the user is
shown nothing. A row is missing, never wrong. 25 of 60,000 random books in the review;
the rate on live books is not measured. Open for P17 (store such plans as hidden
candidates for sizing).

Why not one run with the most permissive profile, filtered per user (the first design):
the limit price `proceeds(s_fair) * 10000 // (10000 + roi_bps)` depends on `MIN_ROI`, so
the aggressive run buys units a stricter user must not. Example: book 600x10, 700x15,
850x40, 1000x200, the section 2 statistics at tier A: aggressive limit 879 gives 40 units
(the `n_cap`), balanced limit 826 gives 25. The aggressive row's return passes 0.15, but
with the wrong quantity, and no filter recovers the balanced plan.

**Units other users bought (P10).** Units another user logged with "I bought this" from
a flip of the current snapshot (`trade_advice` joined to its `opportunity`; any flip
strategy, matched by buy house, sku and `snapshot_ts`, since the units leave the same
book; only a buy whose own sku and house are the opportunity's counts, so a trade edited
to another item, or linked to another deal, takes nothing from this one) are taken off
the cheap end of that book (`personal.take`) before the user's row is
re-planned with the user's settings; the row carries `taken` (units) and is dropped when
the smaller book no longer gives an emitted plan. A row's `snapshot_ts` is the newest
processed snapshot of the house it buys on when the row was generated, not of the house
the run was for: the route 111 to 117 is written by the runs of both houses and buys from
111's book, so it carries 111's time like the dip on 111, and units logged against either
come off both (the houses' times differ by seconds; with the run's time the route kept
them; P15, D2-2). The re-planner takes off a book the units its rows report, summed per
book, and nothing logged against an older book. The user's own purchases count through
the position cap instead; the plan credits a row only with those that the cap has left in it
(`Advice.capped`, section 6, "The stock held counts"). Craft purchases are not tracked per reagent. The next snapshot
shows the real book and ends the adjustment. Example (`test_units_others_bought_leave_
the_book_for_everyone`): book 600x30, 700x30, 1000x200, balanced dip of 60 units; another
user logs 10: the row becomes 50 units, buy cost less 10 x 600; when they log all of
the cheap units, the row is gone.
Per user and deal at most the deal's stored quantity counts
(`min(the user's units logged on the opportunity, opportunity.qty)`, then summed per
book): the quantity of a trade has no upper bound, and one typo took more than the book
held from every other user (P15, g1-1; the user's decision of 2026-12-19). A user who
bought more than the deal bought the rest above its limit price, so nothing of the deal
is under-counted. Example (`test_units_logged_on_a_deal_count_up_to_the_deals_quantity`):
book 600x30, 700x30, 750x300, 1000x200, a balanced dip of 160 units for 114,000 (`n_cap`
160; 360 units lie under the limit of 826). Another user logs 1,050 units on it: 160
come off, and the row is 160 units at 750 for 120,000 with `taken` 160 (before: 1,050
came off, the book was empty and the row gone). A second user's 100 units on the same
deal count beside them: 260 for a third user.

**Counter of other plans.** Each row the API returns carries `others`: the number of
other **active** users whose current plan (section 6, after sizing) contains the same
deal, keyed by (strategy, buy house, sell house, sku, recipe). Active: enabled, seen in
the last 7 days (`app_user.last_seen_at`) and a budget set. No names are shown. Plans
of other users are cached in the API process until the active opportunities, that user's
settings or one of that user's trades change, at most 15 minutes.

## 7. When opportunities are generated

After every processed snapshot of a house: regenerate the opportunities whose buy or sell
house is that house, for every home house in use that reaches it and every risk profile
(section 6b). Mark the previous set inactive in the same transaction.

"Every processed snapshot" counts each stream. The two streams of a house (auctions,
commodities) carry the same snapshot time and can be processed in different poll cycles
(for example when one becomes downloadable later than the other, or one download
fails). A run records the newest processed
snapshot of each stream it saw (`job_run.detail.streams`) and the job is due when a
stream has a newer one than the last successful run saw, so generation runs after the
first stream and again after the second. Comparing the house's newest time alone left
the rows of the second stream on the previous hour's book for an hour (P15, D2-1). The
crafting job (spec 08) and the user alert rules (spec 09 section 4) follow the same rule.

The page shows, per house, the snapshot time and its age; an age of 75 minutes or more
is shown as stale. The time is the one the house's data is complete to: the older of its
two streams' newest processed snapshots (a stream that never had a snapshot is ignored).
With the newest of the two, one stream stuck for six hours read "5 minutes old" while
half the rows came from the six-hour-old book (P15, D2-1). `/api/opportunities`,
`/api/plan` and `/api/crafting` report this time.

## 8. What the tool cannot do

- It sees the market up to an hour late. Obvious bargains are taken by players scanning
  in game. The edge here is statistical: dips that revert, cycles, crafting spreads and
  sizing, not sniping.
- Sales are estimates (spec 04 section 8). Expected profit is a model output; the backtest
  (spec 11) and the user's ledger measure how right it is.
- It assumes the user's trades are small against the market. `MARKET_SHARE` enforces that.
