# Inventory and logging trades

Your goods, your profit, and when to sell.

The bar under the title jumps to a section (totals, positions, net worth, profit, advice, ledger). The "i" beside a card's title explains its numbers. On a phone each position and each trade is a card.

## Logging a trade {#log}

The tool cannot see your trades: log them, or the positions and profit are wrong. "Log
trade" (on this page and the Item page) takes the item, the type, the house, the quantity
and the price (each or in total; [how to type gold](/help/faq#typing-gold)). The cut is computed when left empty; the time is now when
left empty. When you edit a sale, the cut follows the new price and quantity unless you
typed your own cut. An edit keeps the trade's time unless you change it, and it keeps the
plan the trade was logged from. A purchase from a cross-house plan is logged together with the
move to the other house: when you edit or delete the purchase, the move follows. Types:

- **Buy**, **Sale**, **Vendor sale**;
- **Craft** (the product of a craft), **Lost deposit** (a listing that expired or was cancelled);
- **Move** (units carried to another house, at their cost), **Adjustment** (a correction).

The [in-game addon](/help/addon) writes your trades down for you while you play. "Get the addon"
above the positions downloads it.

"I bought this" and "I crafted this" on a plan, and "Sold" on a sell advice, fill the form
for you. "I bought this" starts with the plan's quantity and the plan's limit as the price
each: change them to what you bought and what you paid.

"Export" saves your trades as a CSV file, and "Import" opens the page that adds trades from
one: choose the file, "Check" it, then import it. A CSV file always adds its rows: importing
the same one twice doubles those trades. "Check" says how many rows of the file are already
in your ledger (same time, house, item, type, quantity and total). In the exported file a
note that starts with =, +, - or @ has an apostrophe in front, so that a spreadsheet does
not run it as a formula; the import takes it off again.

## Positions and profit

A position is what you hold of one item on one house: the quantity, the average cost and
the cost basis. Sales take the oldest units first. Realized profit is what a sale brought
after the [cut](/help/glossary#cut), minus what those units cost, minus lost deposits. The
tables under its chart name the lost deposits in a column of their own; "Profit" already
counts them. So a stone sold at a loss of 81c shows -84c when another listing of it was
cancelled and its deposit of 3c was lost.
Net worth is the gold you entered plus what your goods would bring if sold now; enter your
gold once, then buys and sales move it. An item that is not listed now, or has no fair
value yet, counts at what it cost. The totals then say "of which … at cost", and show no
number when it would be the cost alone. In the net worth chart a dashed line shows that
part.

## Sell advice {#advice}

The chips above the positions say how old each house's prices are; the values and the
advice are built on them. For each position the tool compares four options and advises
the one worth most:

- **Sell now**: just under today's lowest listing.
- **List at fair value**: the [fair value](/help/glossary#fair-value) adjusted for the
  trend, when that is above the "sell now" price.
- **Wait for the peak**: a cautious forecast price (the low quarter of the forecast band)
  at a later time.
- **Vendor it**: no cut, no waiting.

When the price is falling by more than {{advisor_falling_slope}} a day, it advises selling
now unless another option is worth more than {{advisor_falling_margin}} times as much. A
"deposit unknown" mark on an option means the item has no vendor price on record, so the
deposit could not be counted and the real value is a little lower. For an item with too
little sales history ("no history") the advice names a price and what it brings if it
sells, without a duration or a number of days. The
cards below compare past advice with what your sales brought.
