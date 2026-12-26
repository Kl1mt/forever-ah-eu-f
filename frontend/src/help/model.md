# Model

How good the advice would have been so far, and how far its estimates can be trusted.

The [Model page](/model) replays the recorded market. A simulated player with a fixed
budget follows the daily plan at every snapshot, one hour late, and the page shows what
came of it. The admin starts these backtests on the server; the page shows the newest one
for your risk profile and home house. The buttons at the top change the profile, and the
list beside them opens an older or a special run.

**Preliminary** means that the run covers fewer than {{backtest_min_days}} days. Then the
numbers show that the machinery works, not what you would earn, and nothing on this page
changes a recommendation.

## The result {#result}

- **Realized profit**: what the sold units brought in, less the cut, lost deposits and
  their cost.
- **Unsold at the end**: what the stock left would fetch if it were sold at once. Compare it
  with what it cost: a run can show a fine realized profit and sit on a pile nobody buys.
- **Trades that made money**: of the finished trades and the ones that never sold in time.
  A trade counts as never sold when units are still left at the end of the run, after more
  than twice the planned time and more than two days, unless what did sell has already paid
  for all of it. The tables call these "late".
- **Listings that expired**: each one cost its deposit.

Most sales the tool counts are estimates. When a run exists that counts only the sales that
are certain, the card gives its result as well. Read that one as the floor: the estimated
sales that are real come on top.

The first days of a run have no trades, because the tool needs a few days of prices before
it recommends anything.

## Per strategy and tier {#per-strategy}

One row per strategy and [tier](/help/glossary#tier). The **reported part** is the last
{{backtest_test_share}} of the days. Settings are only ever tuned on the days before it, so
it is the honest part. "Without pauses" leaves out trades of the 12 hours after a gap in the
snapshots (for example the weekly maintenance), when the sales estimate is less certain.

"Still there" is the share of a planned purchase that was still listed an hour later. It is
low for vendor flips, because every player can see that profit.

Rows with fewer than {{backtest_min_trades}} finished or late trades say "too few" in place of the
share that made money. The return and the days to sell need {{backtest_min_trades}} finished ones.

The simulated player trades on Blackwater only if you do, see
[Trades on Blackwater](/help/flips#blackwater); the list of backtests also has the other
kind once the admin has run it.

Cross-house trades go through Blackwater. The simulation sells from the tool's own estimate
of what sells there, so it cannot show whether items really sell on Blackwater at these
prices. List a few to find out.

## Predicted against realized {#predicted-against-realized}

Each plan predicts a profit, a sale chance per listing and the days to sell. The charts put
the trades into groups by what was predicted and show what happened. Two bars of equal
height mean that the prediction was right; a realized bar shorter than the predicted one in the left
chart means that listings sold less often than promised. Pale bars stand for only a few
trades. Unsold trades are not in the days to sell, so the
real numbers are longer than shown.

## The track record {#track-record}

Once a backtest covers {{backtest_min_days}} days, the admin can let it count. Then every
strategy and tier with at least {{backtest_min_trades}} finished or late trades gets a factor on its
[confidence](/help/glossary#confidence): up to 1.2 when its trades often made money, down to
0.5 when they rarely did or often never sold. One that lost money in the reported part is switched off, and its
plans no longer appear.

An opened plan on [Flips](/flips) shows the record of its strategy and tier among the
reasons, for example "In the backtest: 64% of 212 such trades made money".

## The sales estimate {#the-sales-estimate}

Blizzard publishes no sales. The tool infers them from listings that disappear. The only
check is the sales you log on [Inventory](/inventory): for each one, did the tool see that
item sell within {{sales_check_price}} of your price in the day before? The answer appears
once all users together have logged {{sales_check_min}} auction sales. Those of one item at
one price on one day count as one. Enter the time of the sale if you log it later.

## The price forecast {#the-price-forecast}

The forecast on the Item page is a band that should hold 80% of the later prices. Once a
week the tool counts how many it held. Between 70% and 90% is fine; outside, the band is
widened or narrowed. "Skill" means that the forecast beat the simple guess that the price
stays as it is; without skill the Item page makes no statement about the direction.

## What the simulation assumes {#what-the-simulation-assumes}

The list at the bottom of the page. The most important one: the simulated player acts
every hour, day and night. Read the result as a sample of the advice, not as an income.
