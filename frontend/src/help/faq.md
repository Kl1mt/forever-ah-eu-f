# Questions and answers

Common surprises, and why they happen.

## Why is my list empty? {#empty}

- **Not enough history yet.** Most plans need [fair value](/help/glossary#fair-value),
  which needs {{fv_min_days}} days of data on the item. See
  [below](#history).
- **No budget.** The daily plan needs a budget in [Settings](/settings).
- **Your risk profile.** Conservative trades tier {{tiers_conservative}} only and wants a
  {{roi_conservative}} return; few items pass on a quiet day. Balanced and aggressive
  show more, at more risk.
- **Filters.** Flips and Crafting keep their filters in the address; reset them.
- **Cooldowns.** A craft whose [cooldown is running](/help/crafting#cooldowns), or of which the
  market takes no more for now, leaves the plan and Flips until it can be made again. The page
  says which one and until when.
- **Crafting**: "I can craft" needs your characters and professions in Settings, on the auction
  house you look at or on Blackwater.

## Why does the game show another price? {#other-price}

- The data is up to an hour old: the snapshot is taken once an hour, and players trade in
  between. Check the age badge.
- The tool shows the [market price](/help/glossary#market-price), which ignores the odd
  cheap bait listing and walls of overpriced units; the game shows every listing.
- Make sure you look at the same house: {{house_111}}, {{house_114}} and {{house_117}} each
  have their own prices.

This is why every recommendation is a limit order: buy only at or below the price, and
fewer units if fewer are there.

## Why does it say "not enough history"? {#history}

A statistic built on too little data would mislead, so the tool shows "not enough history"
instead. Per item: sales per day need {{tier_min_hours}} hours of observation, volatility
{{vol_min_points}} hourly prices, fair value {{fv_min_days}} covered days (a covered day has
{{covered_min}} hourly prices), price patterns {{min_daily_days}} days for a daily one and
{{min_weekly_days}} for a weekly one. An item listed only now and then takes longer than
the house as a whole. The Dashboard's "Price history" card shows how far the house is.

## Why is "est." next to a number? {#estimated}

The game does not report sales; the tool infers them from listings that disappear. See
[estimated sales](/help/glossary#estimated).

## How do I type a gold amount? {#typing-gold}

As a number of gold, `12.5` for 12 gold 50 silver, or with the units, `12g 50s`. Decimals
take a point. A comma only groups thousands: `1,500` is 1,500 gold. An amount with a
decimal comma, such as `12,5`, is not accepted: the field asks you to use a point, and
nothing is saved until you do.

## Does the tool trade for me? {#automation}

No. It only reads the auction data and advises. You do every trade yourself, and log it so
your inventory and profit are right. The [in-game addon](/help/addon) (in trial) saves you
the logging: it writes down what you did, and never buys, posts or cancels anything.

## Who sees my data? {#privacy}

Your settings, characters, trades and plans are yours. The admin can view them read-only
to help. Other users see none of it, except that a plan can say "in N other plans" without
naming anyone. Your Discord messages go to a channel of your own, not to one that other
users read.

## Something is wrong {#problem}

[Report a problem](/help/report): the admin reads it in the admin panel.
