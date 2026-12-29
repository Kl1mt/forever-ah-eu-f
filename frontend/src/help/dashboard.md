# Dashboard and the daily plan

What the Dashboard shows, and how to read a plan.

## What is on the Dashboard

- **Today's plan**, at the top: the date, your home house and how old its data is, then
  the expected profit of the plan, the capital used against your budget (the cost of the
  stock you hold plus what the plan still buys, reagents included), the
  [conservative profit](/help/glossary#conservative-profit) and how many actions are still
  to do. The age badge turns amber when the data is {{app_fresh_minutes}} minutes old or
  more.
- **Getting started** and **Price history**, while they apply: the setup steps still open,
  and how many days of history the tool has with what each length unlocks. See
  [getting started](/help/getting-started#history).
- **Buy, Craft, Sell**: the plan as rows of actions (see below).
- **Profit and net worth**: realized profit today and over 7 and 30 days, and your net
  worth (gold plus what your goods would sell for now) with its line. Goods that are not
  listed now have no price and count at what you paid; "of which … at cost" under the
  number says how much of it that is. See [Inventory](/help/inventory).
- **Recent alerts**: the newest of your alerts. See [Alerts](/help/alerts).
- **System**, at the bottom: whether the collector runs and how many data streams are
  fresh. "Streams" lists the newest snapshot of each house.

## The daily plan {#plan}

The plan needs a budget (in [Settings](/settings)). It takes the best plans by
[score](/help/glossary#score) until the budget is used: each item once, no item class over
{{class_share}} of the budget. A flip that does not fit is cut to the quantity that fits
and marked "resized". A craft that does not fit is left out, or cut to the number that the
goods you hold make. Of the [big transmutes](/help/crafting#transmutes), which share one
cooldown, it takes the one that earns most per hour of it. A craft with a cooldown is planned
once for each character who can make it, less those who
[still wait](/help/crafting#cooldowns) after a craft, and no more often than buyers take.

The budget is the gold you are willing to have tied up at one time, so **the stock you
hold counts**: the plan spends the budget less what your open positions in
[Inventory](/inventory) cost. With a budget of 2,000 g and 1,500 g in stock, the plan
buys for at most 500 g; when the stock alone reaches the budget, there is nothing new
to buy until you sell or raise the budget. Only to finish a craft that you have begun it may
buy a little more (below). Selling frees the gold again. A row you have just bought and
logged is not counted a second time, and it stays in the list until the next snapshot. It gets
smaller, or leaves, when the row and what you now hold of the item are together more than your
risk profile allows for one item. The plan keeps the gold for what you have not bought of it yet.

**Goods for a craft count once, too.** What you hold for a craft of the plan is part of your
stock, so the craft takes from the budget only what you still have to buy, and its shopping
list says how much that is. When two crafts of the plan need the same reagent, each unit that you
hold counts for only one of them, and the other one still asks for the rest. That can be the one
you bought it for. It costs you nothing more: together they ask for exactly what is still missing.

The plan stays the same while you work through the list at its prices. When you pay more or less,
or the next snapshot brings new prices, it can change:

- The more of its goods you hold, the earlier a craft comes: it counts with what it earns on the
  gold that you still have to spend for it. A new one can still come before a craft that you have
  only just begun. Of two big transmutes the one whose reagents you hold stays, unless the other
  earns more, by more than the auction house would take from you for selling them.
- To finish a craft the plan may go up to {{finish_share}} beyond your budget, once you hold the
  goods for half of its cost or more.
- When that is not enough, the craft is cut to the number that your goods make.
- A craft can still leave the plan: it may no longer be worth it, a better one may take its place,
  or there is no room for the rest, in the budget or in the {{class_share}} of it that one item
  class may hold, and your goods make none of it, or so few that they would earn less than
  {{min_profit}}. Its goods are then for sale.

**A craft that you made and logged** leaves the list until the next snapshot, one with a cooldown
until a character is ready again. When you made only a part of it, its row says how many are left.
The other rows stay, also when you make and log the reagents one by one. When another craft of the
plan takes what you made of a row, that craft needs fewer reagents, and the row asks for as many
again, unless it has a cooldown.

**What you made of a row** is for sale until the next snapshot, except what another craft of the
plan takes. From then on it counts like all goods that you hold: it can bring a craft into the
plan, and a craft keeps what it needs of it.

**What you bought to resell** is there to be sold and brings no new craft into the plan. From the
next snapshot on, a craft that is in the plan anyway uses it instead of buying more, and one that
waits for its cooldown keeps what it needs of it. The plan knows such goods by the strategy of the
purchase. Choose one when you log them by hand, and [link](/help/addon#list) them to their plan when
you book them with the import. Without a strategy they count as goods for your crafts.

Each row is one action, said as a sentence: what to buy, at or below which price, and what
to list it at. Beside it are the item's price over the last 7 days (a red line ends lower
than it began), the cost, the expected and the conservative profit, and the
[confidence](/help/glossary#confidence). In a narrower window they stand below the sentence.
On a phone and in a small window the row keeps the price line and the profit; click it to
see the cost and the confidence.

- **Buy**: "In N other plans" means other users have the same deal in their plan today:
  you compete with them for the same units.
- **Craft**: the crafts, the reagents to buy and the price to list the product at. The cost counts
  all of the reagents, also those that you hold: open the row to see what you still have to buy.
- **Sell**: the goods you hold (from your logged trades) with the advice for each. The ten
  that should earn the most come first; "Show all" opens the rest. Reagents that a craft of the
  plan needs, or one that waits for its cooldown, are not offered for sale: a line below the list
  says what is kept for which craft.

Click a row for the whole plan and the reasons behind it. Tick a row when you have done
it: the trade form opens, filled with the plan's quantity, price and house. Once you save it the
row is ticked, or a craft leaves the list, so your inventory follows. "To do" counts the buys, the
crafts and at most ten sales a day.
Ticks are kept in this browser and start again each day. A tick on a buy is for that
one offer: when a later snapshot makes the plan offer the same item again, the new row
is open, and the buy you ticked still counts as done. A craft without a cooldown keeps its tick for
the day, also when a later snapshot plans more of it; one with a cooldown that is in the plan is
always still to do. "Copy shopping list" copies
`item; quantity; max price` lines for everything to buy, without the reagents you hold, and
"Copy for TSM" the same as a search for the addon TradeSkillMaster
([in trial](/help/flips#tsm), only the admin sees this button). A buy that you ticked is still among them
until the next snapshot.
Plans are refreshed after every hourly snapshot.

## Reading a plan: an example {#reading-a-plan}

From the snapshot of {{house_111}} at 00:03 UTC on 16 December 2026 (the development
data set), a vendor flip:

> Buy up to **39 Runecloth** at or below **3s 99c** each, then sell them to a vendor for
> **4s** each. Cost 86s 97c, expected profit 69s 3c, conservative profit 41s 41c.

How to act on it in the game:

1. Search the auction house for Runecloth. Buy units priced **3s 99c or less**, cheapest
   first, up to 39. If only 20 are left at that price, buy 20; never pay more than 3s 99c.
2. The expected profit counts every unit listed when the snapshot was taken. Players buy
   too, so the conservative profit assumes the cheapest units are gone and you get only
   the dearest {{stale_fill}}: that is still a profit, so the plan is shown.
3. Log the purchase with "I bought this", then sell to a vendor and log the vendor sale.

A plan that resells on the auction house adds *list at Y for D hours*: list at that price
for that duration. Y is a little under the listings that sell before yours, and D the
duration with the smallest expected cost of lost deposits and waiting (see
[how recommendations work](/help/how-recommendations-work)).
