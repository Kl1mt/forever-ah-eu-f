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

End of window: open positions are valued at what they would fetch if sold at once and
reported separately from realized profit: `proceeds(units * p)`, `p` the lower of the
lowest listing less 1 copper and the fair value, both on the sell house. At cost when the
item is not listed. The lowest listing alone (the liquidation value of spec 09) is wrong
when the normal listings have just been bought out: on 2026-12-23 the lowest listing of
Crystal Vial went from 689 to 10,000 copper for an hour and doubled the value of the whole
simulated account. Example (`test_unsold_stock_is_worth_at_most_its_fair_value`): 100 units
bought at 500, cut 5%, fair value 700: listed at 501: 100 x 500 less 5% = 47,500; listed at
10,000: 100 x 700 less 5% = 66,500; no fair value and listed at 10,000: 949,905; not listed:
50,000, the cost.

**As built (P16, 2026-12-23)**, `fah.backtest`: `sim` (this section, pure), `decide` (the
production generator, sizing, allocator and sell advisor), `market` (the recorded books,
sales and statistics), `metrics` (section 3), `runner` (`fah backtest`), `tune` (section 4,
`fah tune`), `track` (section 5, `fah track-record`), `truth` (section 6).

- **Simulator version.** A run stores `params.simulator`. When a defect of the simulator
  made its numbers wrong, `track.SIM_VERSION` goes up: runs of an older version stay in
  the table and are neither shown, listed nor used (the API counts them as `outdated`).
  Runs without the key are version 1 (cooldowns ignored, stock valued at the lowest
  listing however dear); 2 has both fixed; 3 no longer sells Blinding Powder to a vendor
  (spec 01 section 6); 4 lets the big transmutes share one
  cooldown, plans no resale over a vendor's price and judges the plans that never sold (what
  is listed again after an expiry follows the sell advisor, which does not know that price).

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
  characters on that house have the profession and skill for (spec 08 section 2). The tool does not know which recipes a
  character has learned, so all of those count as known.
- **Cooldowns.** The craft plan counts the crafts that fit the horizon with the cooldown
  ready now (spec 08 section 2). The advice is cut to one craft per able character, less those
  who wait after a craft the user logged (spec 08 section 4). Asked again every hour the user would make them every hour, so the backtest
  cuts by the same function to the cooldowns that are up: one craft per able character, less
  the crafts of the recipe made within the last `cooldown_s`; quantities in proportion.
  Example (`test_a_craft_is_cut_to_the_cooldowns_that_are_up`): 23 hours, 2 characters, a
  plan of 4 crafts: 2; with one made 20 hours ago: 1; with another an hour ago: none.
  The transmutes of one group share a cooldown (spec 08 section 2): each made holds one
  character for all of them, for its own length. A cooldown reagent is never made as a
  sub-craft (`cooldowns_ready` is off).
  One difference from the advice since 28 December 2026: the plan also takes the crafts of the
  last two days off the quantity the market takes (spec 08 section 4, `castable(..., made)`).
  The simulation calls the same function without them, so its runs stay comparable
  (`SIM_VERSION` 4). It can make a craft more often than the plan would advise where the market
  takes fewer than the user's characters can make.
  A second one since the same day: in the plan the goods held for a craft count once for the
  budget, and the more of a craft is held, the earlier it comes (spec 07 section 6). The simulation
  counts them as stock and the craft in full, so after a craft of which only a part of the reagents
  was filled it can leave out one that the plan would take.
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
- **Without trades on Blackwater unless `--blackwater` is given** (also on `fah tune`), as
  the setting `trade_blackwater` (spec 07 section 4) is off by default. The run stores it as
  `params.blackwater`; a run without that key had them. `--strategies route` alone needs the
  flag, since every route goes over Blackwater.
- The backtest never uses the stored track record (section 5): every factor is 1.0 and
  nothing is switched off. Otherwise a strategy switched off once would have no trades to
  come back with.

Hand-computed run: `test_five_trades_end_with_the_cash_computed_by_hand` (budget 1,000,000;
+6,450, +5,880, +1,000, +5,200, -1,450; cash at the end 1,017,080).

Assumptions, stated on the Model page: our trades do not move the market; the inferred
sales are real sales; in-game time to act is one snapshot interval.

## 3. Metrics

Per run and per (strategy, tier): number of trades, capital deployed, realized profit,
return on deployed capital, profit per 1,000 gold-days, share of trades that made money
(hit rate, of the closed and the overdue trades), median days to exit, share of buys that filled, share of postings that
expired, worst running loss. Also the calibration of predictions: predicted
`days_to_sell` against realized, predicted `q` against realized sell rate (ten buckets),
`exp_profit` and `cons_profit` against realized profit.

**Overdue** (2026-12-24; the user left the rule to the session). A trade with units left at
the end of the run is overdue, and counts as one that made no money, when it was for sale for more than
`max(2 days, 2 * predicted days_to_sell)` and what sold has not paid for the whole purchase.
The time runs from the purchase, or from the hour it waited for to sell, also when its first
listing has expired (`test_a_trade_that_waited_is_late_only_after_its_time_for_sale`: bought
at hour 1, for sale from hour 30, two days allowed: late after hour 78). A craft that lacks
a reagent (`unmade`) is not judged. Hit rate = hits / (closed + overdue). On the first VPS
run 1 of 48 crafts of one item had sold and the hit rate was 100%. Examples
(`test_a_plan_unsold_long_after_its_date_made_no_money`; the run ends on day 10): predicted
0.75 days, bought on day 8: not overdue, on day 7.9: overdue; predicted 1.5 days, bought on
day 7: not, on day 6.9: overdue; bought for 1,900 and half sold for 2,000 less 5%: not. One
winner and 3 overdue trades: 25%. A little too kind: of the trades of the last two days
the fast ones are counted and the slow ones not yet.

As built: return is realized profit over the cost of the units sold; days to exit are over
closed trades, so the open ones are counted next to them (`open`, of these `overdue`), and
their days are unknown and long. The fill share is the mean over orders of units filled
over units planned. Predictions are scaled to the quantity bought. Predicted `q` is
compared with the share of the first posting that sold. Every number is given for the
parts `all`, `tune`, `test`, `pause` (`after_pause`) and `steady` (the others). The split
falls on midnight UTC. Liquidation values use the last book; the deposit of a posting
still up is not in them.

`calibration.duration` gives both predictions once more per planned length of the first
listing (2, 8, 24, 48 hours): first listings, mean predicted `q` and mean share sold,
trades closed and open, median days predicted and realized. It is the measurement the
sale-chance and competition questions of the P15 review wait for (STATUS.md, S1).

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

As built: `fah tune [--profile] [--home] [--budget]` prints the tables and the choice; it
changes nothing. A change is made by hand, in the code and in specs 05 and 07.

- What is compared is the **gain** of a part: realized profit plus what the unsold stock
  would fetch less its cost. Realized profit alone would favour a setting that leaves the
  bad trades unsold.
- First pass: the default and every grid value, one setting changed at a time. The value
  with the largest gain on the tuning part is the candidate; it is kept only when it beats
  the default on the test part too, with at least 30 closed trades in both parts of both
  runs. The default wins a tie. The best value of the test part is never looked at.
  Examples (gain on tuning and test part, default 1.5 at 100 and 100;
  `test_a_setting_changes_only_when_better_on_both_parts`): 2.0 at 120 and 110: change;
  2.0 at 120 and 100: no change; 1.0 at 90 and 300: not a candidate; 120 and 110 with 29
  closed trades: no change.
- `STALE_FILL` is the mean share of an order that filled on the tuning part, over at least
  30 orders of dip, route and cycle trades, rounded to 0.01. Vendor flips are left out and
  printed apart: every player can see that profit, and far fewer units are left. Example
  (`test_the_measured_fill_share`): 30 route orders at 0.9, 10 dip orders at 0.5, 500
  vendor orders at 0.04: 0.80.
- Second pass: all candidates together, against the default on both parts.
- Grid of `MIN_ROI`: conservative 0.20, 0.25, 0.30; balanced 0.10, 0.15, 0.20; aggressive
  0.05, 0.08, 0.12.
- Crafts are left out: they are planned once for all runs with the default settings, so a
  changed value would not reach them.
- Limit of the method: the test part starts with the gold and stock the same setting left
  at the end of the tuning part, so the two parts are not independent.

## 5. Track-record factor

For each (strategy, tier): `hit` = hit rate on the test part, with at least 30 trades
(closed or overdue, section 3);
factor = `clip(hit / 0.6, 0.5, 1.2)`; 1.0 when there are fewer than 30 trades. Stored as
a setting and used in spec 07 section 3. A strategy and tier whose realized return on the
test part is negative is switched off in the default settings, and the Model page says so.

As built:

- The factors are kept **per home house and risk profile** as well: a run stands for one
  of each, and the same strategy trades different items at a different minimum return in
  another profile. Setting `track_record`: home house, profile, then `run_id`, `days`,
  `applied_at` and `factors` with key `strategy:tier` (`closed`, `overdue`, `hits`, `roi`,
  `factor`, `off`). No entry: 1.0.
- `fah track-record [--home]` prints what the newest standard run of each profile would
  set; `--apply` stores it, `--clear` removes everything. Storing is a decision of the
  admin, never automatic. `--blackwater` takes the runs that trade there instead; the plans
  of a home house are shared by its users, and so is this record, so use it when somebody
  trades there: only those runs have a record for routes. A run is **standard** when it has all five strategies, no changed
  setting, every inferred sale and the current simulator version. A preliminary run (under
  21 days) sets nothing.
- Switched off needs the same 30 trades: a loss over three trades says nothing.
- Vendor flips have no tier and no selling risk: no factor.
- `confidence` is at most 1.0 after the factor.
- Crafts are stored once for all profiles (spec 08 section 4), so their factor is applied
  when they are read for a user, and the filters on confidence come after it.
- Examples (`test_factors_from_the_test_part`): 30% of 40 trades made money and the return
  is negative: 0.5, off; 29 trades: 1.0, on; 75% made money: 0.75 / 0.6 = 1.25, cut to 1.2.
  `test_unsold_plans_count_against_a_strategy`: 30 of 40 closed trades made money: 1.2; with
  60 overdue ones beside them 30 of 100: 0.5; 1 of 1 closed and 47 overdue: 0.5.
- An opportunity and a plan row carry `track` (closed, hits, open, overdue, days, preliminary,
  `enough`) from the newest standard run, also a preliminary one, as information. It is the
  run with or without Blackwater, as the user's setting says; the Model page chooses alike.

## 6. Checking the sales estimate against reality

When the ledger holds at least 30 of the user's own sales with times: for each, look up
whether the tool's flows show a sale of that sku in the same interval at a compatible
price. Report the share matched and the direction of the miss. This is the only ground
truth available; show it on the Model page with the sample size.

As built (`truth.check`, computed at every request):

- All users' auction sales of the last 60 days count together; 30 of one user would take
  months. Only the number is shown until there are 30.
- What a user sold of an item in one house at one price on one realm day counts as one sale,
  with the time of the last (P18). The addon's import writes one for every letter: a posting
  that sold in 40 letters would fill the 30 alone, and each letter for itself is so few units
  that the tool always seems to have seen them.
- **The window is the 24 hours before the logged time, not one interval.** A sale is logged
  when the mail is opened: about an hour after it (`FACTS.md`, sale proceeds) or much
  later. A sale whose window has fewer than 12 processed
  snapshots is left out.
- Compatible price: an interval whose mean inferred sale price is within 10% of the user's.
- Per sale one verdict: `match`; `too_dear` or `too_cheap` (sales were inferred, the
  nearest price is above or below); `not_sold` (units left the house, none counted as
  sold); `nothing` (none left). `low`: the share of sales where the tool saw fewer units
  sold in the whole window than the user alone sold.
- Examples (`test_verdicts`; 10 units sold at 1,000): inferred 3 at 1,100: match; at 1,101:
  too dear; at 899: too cheap; 3 at 500 and 3 at 1,300: too dear, the nearer one.

## 7. Tests

A synthetic market built in code (two skus, 14 days, a known daily cycle, known sales)
on which the expected fills and profit of a scripted strategy can be computed by hand:

- a buy that is gone by the next snapshot does not fill;
- a sell posting priced above the units ahead fills only after the market has sold
  through them;
- an expired posting loses its deposit and is re-posted;
- an `as_of` leak test: appending future rows to the input must not change any decision
  made before them.

## 8. The Model page

Content and endpoints: spec 09, "As built in P16". It shows the newest standard run of the
chosen profile for the user's home house; any other stored run can be picked.
