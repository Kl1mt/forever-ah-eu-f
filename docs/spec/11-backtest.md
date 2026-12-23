# Spec 11 — Backtesting and calibration

The backtest answers one question: had the user followed the tool's advice over the
recorded history, what would have happened? It sets the track-record factor in the
confidence score, tunes a small number of parameters and is shown on the Model page.

`fah.backtest`. It reuses the production strategy and analytics functions unchanged,
called with `as_of`. If a function needs data it could not have had at `as_of`, that is a
bug in the function.

## 1. Data

- Books: the normalized raw archive (spec 01), so the window is at most
  `RAW_RETENTION_DAYS`. P16 may raise the retention if disk allows.
- Statistics: recomputed as of each decision time from `sku_hour` and `sku_day`
  (cache per day; statistics change slowly). Flows come from `sku_hour`.
- Universe: skus that were tier A or B at any time in the window, to bound the run time.

## 2. Simulation

Clock: the snapshot times of the home house's commodity stream. Start with `budget`
copper and no positions. At each snapshot `t`:

1. **Fills of open sell postings.** For each posting (sku, units `m`, price `s`, posted
   at `t0`, duration `D`): the market's inferred sold quantity of that sku in
   `(t_prev, t]` is `v`. Units ahead of ours are the book units at `t_prev` priced below
   `s`. Our fill = `min(m, max(0, v - ahead_units) * FILL_SHARE)` with `FILL_SHARE` 1.0 for
   commodities and 0.5 for other items, rounded down. Credit `proceeds(fill * s)`; return
   the deposit share. A posting past `t0 + D` expires: its deposit is lost and the
   remainder is re-posted by the sell advisor's rule as of `t` (which may choose a new
   price).
2. **Decisions.** Generate opportunities as of `t` with the production code. The allocator
   picks buys within the cash available.
3. **Buy fills.** The user acts late. For each chosen buy, the fill is evaluated against
   the book of the **next** snapshot: units still priced at or below `max_buy_price`
   there, up to the planned quantity, at those prices. (This is the honest version of
   `STALE_FILL`; the backtest measures what share survives and P16 sets `STALE_FILL` from
   it.) Nothing fills if the next snapshot is more than 120 minutes later.
4. **Posting.** Bought units are posted at the planned sell price at the planned time
   (next snapshot for flips, the sell window for cycle trades), paying the deposit.
5. Crafting opportunities: reagents fill as in step 3; if every reagent filled, the
   product is posted as in step 4; partial reagent fills are held and valued at cost.

End of window: open positions are valued at liquidation (spec 09) and reported
separately from realized profit.

**As built (P16, 2026-12-23)**, `fah.backtest`: `sim` (this section, pure), `decide` (the
production generator, sizing, allocator and sell advisor), `market` (the recorded books,
sales and statistics), `metrics` (section 3), `runner` (`fah backtest`).

- Order at a snapshot: sales and expiries, buy fills, postings, new decisions. A flip
  bought at `t` is posted at `t`; its first sales are those of `(t, t_next]`.
- **Bought units leave the book.** The recorded book goes on showing a listing we bought
  until somebody bought it in history; without a correction the same cheap listing would
  be bought again at every snapshot. Units bought are taken off the book at their price
  for as long as history shows units at that price. Demand is not reduced: the recorded
  buyer still buys. Example (`test_the_same_listing_is_not_bought_twice`): 14 units under
  the limit in five snapshots and an order of 10 at each: 10 are bought, then 4, then none.
- Two orders on one book share its units. Two of our postings of one item and house: the
  dearer (then newer) one waits for the other as well.
- A posting that ends inside a longer interval gets the part of the sales up to its end
  (`floor(v * part)`). Example: posted for 2 hours, 5 hours until the next snapshot, 10
  sold: 4 count. Snapshots may come five minutes early or late.
- Deposit: paid at posting, returned in proportion to the units sold, the rest lost at the
  expiry; an unknown vendor price counts as 0. When the cash does not cover it, fewer units
  are posted and the rest wait.
- The budget is the setting; the plan counts the stock held, and gold lost, against it.
- A vendor flip is sold at the snapshot it was bought. A craft without all reagents is
  held at cost until the end (`unmade`). Crafts are planned with every recipe, as for a
  user without professions, on the home house; with `--user` only those the user's
  characters have the profession and skill for. The tool does not know which recipes a
  character has learned, so all of those count as known.
- **Cooldowns.** The craft plan counts the crafts that fit the horizon with the cooldown
  ready now (spec 08 section 2). Asked again every hour it would make them every hour, so
  the backtest cuts a plan to the cooldowns that are up: one craft per able character, less
  the crafts of the recipe made within the last `cooldown_s`; quantities in proportion.
  Example (`test_a_craft_is_cut_to_the_cooldowns_that_are_up`): 23 hours, 2 characters, a
  plan of 4 crafts: 2; with one made 20 hours ago: 1; with another an hour ago: none.
  Recipes do not share a cooldown, as in spec 08. A cooldown reagent is never made as a
  sub-craft (`cooldowns_ready` is off).
- The streams of one hour are seconds apart; a step holds every snapshot up to 10 minutes
  after the clock, as the live jobs do.
- **Statistics:** fair value, volatility, trend, tier, sales rate and cycles once per realm
  day, at its first snapshot. The price now (`z`) and the last 24 hours' level at every
  snapshot, since spec 07 section 2 step 1 rests on them. Compared with the live job at
  four snapshots on two houses (dev dataset): every value equal, except that the live job
  has no level for 1 to 7 of about 380 items a house (it stores none without a forecast).
- No forecast is replayed, so the sell advisor's option `peak` never appears.
- A buy decided or a unit sold in the 12 hours after a pause of the snapshots over 75
  minutes is marked (`after_pause`): the sales inferred there are doubtful (`FACTS.md`).
- `--certain`: our postings sell only from the sales the lifecycle calls certain. The
  advice is unchanged. It is a lower bound for how much of a result rests on estimates.

Hand-computed run: `test_five_trades_end_with_the_cash_computed_by_hand` (budget 1,000,000;
+6,450, +5,880, +1,000, +5,200, -1,450; cash at the end 1,017,080).

Assumptions, stated on the Model page: our trades do not move the market; the inferred
sales are real sales; in-game time to act is one snapshot interval.

## 3. Metrics

Per run and per (strategy, tier): number of trades, capital deployed, realized profit,
return on deployed capital, profit per 1,000 gold-days, share of trades that made money
(hit rate), median days to exit, share of buys that filled, share of postings that
expired, worst running loss. Also the calibration of predictions: predicted
`days_to_sell` against realized, predicted `q` against realized sell rate (ten buckets),
`exp_profit` and `cons_profit` against realized profit.

As built: return is realized profit over the cost of the units sold; hit rate and days to
exit are over closed trades, so the open ones are counted next to them (`open`), and
their days are unknown and long. The fill share is the mean over orders of units filled
over units planned. Predictions are scaled to the quantity bought. Predicted `q` is
compared with the share of the first posting that sold. Every number is given for the
parts `all`, `tune`, `test`, `pause` (`after_pause`) and `steady` (the others). The split
falls on midnight UTC. Liquidation values use the last book; the deposit of a posting
still up is not in them.

The universe follows section 1, so tier C results come only from items that were tier A
or B at some time in the window; read them with that in mind.

**Blackwater.** The backtest replays the estimated sales, so it cannot show whether items
really sell there at the planned prices. Every place that shows Blackwater results says so.

## 4. Splits and tuning

- Walk-forward only. The first 60% of the window's days is for tuning, the last 40% for
  the reported result. With under 21 days in the window, report results as "preliminary"
  and tune nothing.
- Tune only: `COMPETITION` (grid 1.0, 1.5, 2.0, 3.0), `STALE_FILL` (set from the measured
  fill share), `MIN_ROI` per risk profile (three values around the default), `ITEM_TOL`
  is not tuned here.
- A parameter changes only when the improvement holds on the test part too. Record every
  change in STATUS.md with the before and after numbers.

## 5. Track-record factor

For each (strategy, tier): `hit` = hit rate on the test part, with at least 30 trades;
factor = `clip(hit / 0.6, 0.5, 1.2)`; 1.0 when there are fewer than 30 trades. Stored as
a setting and used in spec 07 section 3. A strategy and tier whose realized return on the
test part is negative is switched off in the default settings, and the Model page says so.

## 6. Checking the sales estimate against reality

When the ledger holds at least 30 of the user's own sales with times: for each, look up
whether the tool's flows show a sale of that sku in the same interval at a compatible
price. Report the share matched and the direction of the miss. This is the only ground
truth available; show it on the Model page with the sample size.

## 7. Tests

A synthetic market built in code (two skus, 14 days, a known daily cycle, known sales)
on which the expected fills and profit of a scripted strategy can be computed by hand:

- a buy that is gone by the next snapshot does not fill;
- a sell posting priced above the units ahead fills only after the market has sold
  through them;
- an expired posting loses its deposit and is re-posted;
- an `as_of` leak test: appending future rows to the input must not change any decision
  made before them.
