# Market and the Item page

How to find items, and how to read the charts.

On a phone the table is a list of cards, one per row. "Filters" opens the filters in a sheet; the list beside "Columns" chooses the sort order, and "Columns" adds figures to the cards.

## Market

A table of every item listed on the chosen house. Filter by name, commodities or gear,
quality, class, [tier](/help/glossary#tier) and estimated sales per day; the quick buttons
pick common views (liquid commodities, items with a strong weekly cycle, your watchlist).
Columns include the [lowest](/help/glossary#lowest-price) and
[market price](/help/glossary#market-price), the quantity listed, the change over 24 hours
and 7 days, [sold per day](/help/glossary#estimated), days of supply,
[fair value](/help/glossary#fair-value), [z](/help/glossary#z) and the tier. A ∿ beside the
tier marks an item with a tradable price cycle. The small line in each row is the market
price over the last 7 days, in 4-hour steps; each line has its own scale, and a red line
ends lower than it began. A row with less than a day of prices shows a dash. Open a row
for its Item page. To find one item by name from anywhere, use the search at the top.

### Saved views {#views}

"Views" keeps sets of filters, sort order and columns under a name. Set the page up the
way you want, open "Views", type a name and save. Choosing a view puts its filters and
columns back; the bin deletes it. A page keeps up to {{max_views}} views, and they belong
to your account. The Flips page has its own.

## The Item page {#item-page}

- **Header**: the market price, its change over 24 hours and 7 days, the tier, z and
  [regime](/help/glossary#regime); beside them the lowest price, fair value, the
  conservative value, sold per day, the quantity listed, days of supply and the vendor
  price. "Watch" adds it to your watchlist; "Alert me" sets a price alert.
- **Price**: the market price (solid) and the lowest price (dashed), with the newest price
  named on the axis. The green line is fair value, with a band down to the conservative
  value. When a plan exists, dashed lines mark its buy limit (blue) and list price
  (orange). A dotted line is your average cost if you hold some; triangles are your own
  buys (pointing up) and sales (pointing down). Under the prices, bars show units sold
  per hour (estimated) and a thin line the units listed. A bar spreads its sales over the
  time since the snapshot before it, so the snapshot after the weekly maintenance, which
  holds about three hours of sales, is no taller than an ordinary hour; point at a bar
  for the count and the minutes. Choose 24 hours, 7 days, 30 days or all; drag or scroll
  to zoom. "All" is the whole history of the item: once it reaches back further than the
  hourly data that is kept, the chart shows one value per day and the bars are units
  sold per day. A day is a day of the realm (Paris time), whatever your own time zone.
- **Plan**: the current plans for this item.
- **Weekly pattern**: how far the price sits above or below its trend for each hour and
  weekday. The blue outline is the cheapest 3-hour window to buy, the orange one the
  dearest window to sell after it. A daily pattern needs {{min_daily_days}} days of
  history, a weekly one {{min_weekly_days}}.
- **Forecast**: the market price in 6 hours and in 1, 3 and 7 days, as a median with a
  50% and an 80% band. Where the model has not beaten "the price stays where it is" on
  this item, that simple band is shown instead.
- **Order book**: how many units are listed at each price. The chart marks the
  [break-even](/help/glossary#break-even) of the cheapest unit and, when a plan exists, its
  buy limit.
- **On all three houses**: the same item on {{house_111}}, {{house_114}} and
  {{house_117}}, net of each house's cut.
- **Statistics**: observed hours, sales and listings over 7 and 30 days, with the median
  price, the hourly volatility and the days covered.
- **My position**: what you hold of this item, the sell advice, your trades, and "Log
  trade".
- **Recipes**: what the item is used in and what makes it.
