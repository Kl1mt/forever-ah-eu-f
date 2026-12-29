# How recommendations work

Fees, plans, confidence and limits in plain words.

## Every recommendation is a limit order

A plan says *buy up to N units at or below X* and *list at Y for D hours*. It never points
at one auction: the market data is up to an hour old when you read it, so some cheap units
will be gone and new ones may have appeared. Buy only what is listed at or below the
price, and fewer units if fewer are there.

## Fees

- **Cut.** The auction house keeps {{cut_111}} of a sale on {{house_111}} and
  {{house_114}} and {{cut_117}} on {{house_117}}. Every profit figure is after the cut.
  See [cut](/help/glossary#cut).
- **Break-even.** The lowest price whose proceeds after the cut give back what you paid.
  On the Item page the order book marks it for the cheapest unit.
- **Deposit.** Listing costs a deposit of {{deposit_2h}}, {{deposit_8h}} or
  {{deposit_24h}} of the vendor price for 2, 8 or 24 hours ({{deposit_mult_117}} times
  that on {{house_117}}). You get it back when the auction sells and lose it when it
  expires. When an item has no known vendor price the deposit is unknown, the plan says so
  and its confidence drops.
- **Duration.** The plan picks the listing time with the smallest expected cost: deposits
  lost on listings that expire, plus the cost of having gold tied up while you wait
  ({{hold_rate}} of the listed value a day).

## How a plan is built

- **Fair value** is what the item usually sells for over the last {{fv_days}} days. A
  falling price is assumed to keep falling for the {{horizon_days}} days it takes to
  resell, so the sell price is lowered for a falling item. When the middle price of
  the last 24 hours or the market price now is under the fair value, the plan resells at
  the lowest of them: after a spike or a fall the fair value stays high for days.
- **Buy limit.** The highest price at which reselling at fair value still returns your
  profile's minimum return after the cut: {{roi_conservative}} on conservative,
  {{roi_balanced}} on balanced, {{roi_aggressive}} on aggressive.
- **Quantity.** All units listed at or below the limit, but never more than
  {{market_share}} of what the market sells in {{horizon_days}} days, and never more than
  your profile's share of the budget in one item ({{position_conservative}},
  {{position_balanced}} or {{position_aggressive}}).
- **Time to sell.** From the units listed below your price, which sell first, and the
  estimated sales per day, with a margin for players undercutting you. Plans that need
  more than {{max_days_to_sell}} days are dropped.
- **Conservative profit.** What is left if the cheapest units are gone before you buy (you
  get only the dearest {{stale_fill}}) and you sell at the low end of the usual range. A
  plan is shown only if this stays above zero, the expected profit is at least
  {{min_profit}} ({{vendor_min_profit}} for vendor flips) and the return meets the
  minimum. One exception: for a craft with a cooldown the minimum profit counts what your
  characters can make in {{horizon_days}} days. The plan names what they can make now, so its
  profit can be lower.
- **Strategies.** A *dip buy* buys below fair value on your house. A *cross-house* trade
  buys on one house and sells on another (only if you [trade on
  Blackwater](/help/flips#blackwater); you need a character on both sides). A *vendor
  flip* buys below what a vendor pays. A *cycle trade* buys in the cheap hours of a daily
  or weekly price pattern and sells in the dear hours.
- **Daily plan.** On the Dashboard the best plans by score are taken until the budget is
  used, each item once and no item class over {{class_share}} of the budget. A flip that
  does not fit is recalculated with the quantity that fits. Of the budget a craft takes only
  what you [still have to buy](/help/dashboard#plan) for it. So it comes the earlier, the more of
  its goods you hold, and to finish it the plan may go a little beyond the budget. One that does
  not fit is left out, or cut to the number that the goods you hold make. Of the
  [big transmutes](/help/crafting#transmutes) only the one that earns most per hour of cooldown
  is taken.

## What confidence means {#confidence}

Confidence runs from 0 to 1 and multiplies these factors:

- history: full after {{history_full_days}} days of data on the item;
- liquidity tier: A {{tier_factor_a}}, B {{tier_factor_b}}, C {{tier_factor_c}} (tier D is
  never traded);
- sales certainty: how many of the counted sales were seen for certain rather than
  inferred;
- price stability: lower for items whose price jumps around;
- an unknown deposit: {{unknown_deposit}};
- the [track record](/help/model#track-record) of the strategy and tier in the backtest:
  1 until a backtest over {{backtest_min_days}} days counts, then 0.5 to 1.2.

The result never exceeds 1.

The **score** that sorts the lists is the conservative profit per gold invested per day,
times confidence. Your risk profile sets which [tiers](/help/glossary#tier) are allowed:

- Tier A: at least {{tier_a_gold}} and {{tier_a_sold}} units sold a day;
- Tier B: at least {{tier_b_gold}} and {{tier_b_sold}} units sold a day;
- Tier C: at least {{tier_c_sold}} unit sold a day;
- Tier D: rarely sold, or sales unknown.

Conservative trades tier {{tiers_conservative}}, balanced {{tiers_balanced}}, aggressive
{{tiers_aggressive}}. Change it in [Settings](/settings).

## What the tool cannot do

- It sees the market up to an hour late. Obvious bargains are taken by players scanning in
  game. The edge here is statistical: dips that recover, price cycles, crafting spreads and
  sizing, not sniping.
- Sales are estimates made from listings that disappear between snapshots. Expected profit
  is a model output; the backtest on the [Model page](/model) and your own trade
  ledger measure how right it is.
- It assumes your trades are small against the market, which is why a plan never buys
  more than {{market_share}} of {{horizon_days}} days of sales.
- It only reads and advises. It never does anything in the game for you. Start with the
  conservative profile and small amounts until the [backtest](/help/model) covers
  {{backtest_min_days}} days.
