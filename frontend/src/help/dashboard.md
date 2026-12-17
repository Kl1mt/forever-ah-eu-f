# Dashboard and the daily plan

What the Dashboard shows, and how to read a plan.

## What is on the Dashboard

- **Getting started** and **Price history**: the setup steps still open, and how many days
  of history the tool has with what each length unlocks. See
  [getting started](/help/getting-started#history).
- **Collector**: when the newest snapshot arrived and when the next is due. The age badge
  turns amber when the data is {{app_fresh_minutes}} minutes old or more.
- **Daily plan**: what to buy, craft and sell today on your home house, within your budget.
- **Data health**: the newest snapshot of each house.
- **Profit and net worth**: realized profit today and over 7 and 30 days, and your net
  worth (gold plus what your goods would sell for now). See [Inventory](/help/inventory).
- **Recent alerts**: the newest of your alerts. See [Alerts](/help/alerts).

## The daily plan {#plan}

The plan needs a budget (in [Settings](/settings)). It takes the best plans by
[score](/help/glossary#score) until the budget is used: each item once, no item class over
{{class_share}} of the budget. A plan that does not fit is cut to the quantity that fits
and marked "resized". The totals show the budget, the gold the plan ties up, and the
expected and [conservative profit](/help/glossary#conservative-profit).

- **Buy**: item, quantity, the price to buy at or below, the cost, the expected and the
  conservative profit. "In N other plans" means other users have the same deal in their
  plan today: you compete with them for the same units. "Copy shopping list" copies
  `item; quantity; max price` lines.
- **Craft**: crafts, reagents, the price to list the product at, and the profits.
- **Sell**: the goods you hold (from your logged trades) with the advice for each. "Sold"
  opens the trade form filled with the advised price.

"I bought this" on a plan opens the trade form filled with the plan's quantity, cost and
house, so your inventory follows. Plans are refreshed after every hourly snapshot.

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
