# P06 — Market and item pages

**Goal.** Browse the whole market and study any item: price history, estimated sales,
order book, the three houses side by side. Watchlist.

**Prerequisites.** P04 and P05 merged; the dev dataset is published (`git fetch origin
dev-data`, then `fah import-dev`).

**Read.** `docs/spec/09-app.md` (sections 1 and 2), `docs/spec/03-market-metrics.md`
(sections 2 to 4), `docs/spec/04-lifecycle-sales.md` (sections 6 and 8).

## Tasks

1. **Endpoints** (spec 09 table, P06 rows): item search (trigram on name, exact on id);
   market table with filters and server-side sort and paging; sku detail; history with
   `res=hour|day` and downsampling; book; the sku on all houses; watchlist.
   - The market table reads the latest `sku_hour` row per sku. Build a materialized
     "latest" table refreshed by the pipeline (`sku_latest`: house, sku, latest metrics,
     price 24 hours and 7 days ago, sold per day) so the page never scans history.
   - Change percentages compare `mkt_price` now with the row nearest to 24 hours and
     7 days earlier (within 90 minutes), NULL otherwise.
2. **Market page**: columns item, lowest, market price, quantity, change 24 h and 7 d,
   sold per day (estimated), days of supply; filters house, class and subclass, quality,
   name, minimum sold per day, commodity or gear; presets "liquid commodities", "my
   watchlist". The state of filters lives in the URL.
3. **Item page** (spec 09): header; price chart with market price, lowest price, and
   bars for sold and listed quantity on a second axis, ranges 24 h, 7 d, 30 d, all;
   order book as a depth chart and a table of the first 25 levels with cumulative
   quantity and cumulative cost; the three houses in a small comparison table with
   prices net of each house's cut; raw statistics panel (sales rates, sell-through);
   watch button. Leave marked slots for the P07 to P10 sections.
4. **Suffix variants**: an item with several skus shows a variant picker and an "all
   variants" table.
5. **Help texts**: the "estimated" marker opens a short explanation taken from spec 04
   section 8.
6. **Performance**: market table response under 300 ms and history under 200 ms on the
   dev dataset (measure with timing logs); add indexes if needed and record them in
   spec 02.
7. **Playwright** checks and screenshots for Market and Item (a commodity, a suffixed
   gear item, an item with almost no history) at both widths.

## Acceptance criteria

- API tests for every endpoint: filters, sort, paging limits, unknown ids, empty results.
- The numbers on an item page match a direct SQL query for three chosen skus (write the
  comparison as a test against the dev dataset).
- Screenshots in `docs/plan/screens/P06/` show charts with real data and no layout breaks
  at 390 px.
- An item with a single snapshot renders with "not enough history" placeholders, not
  errors.
- On the VPS the user opens three items they know and confirms the lowest price matches
  the game within the snapshot age.

## Out of scope

Fair value, heat map, forecast (P07); opportunities (P08).

## Deploy

Standard update commands.

## Hand-off

`sku_latest` definition, measured response times, any index added.
