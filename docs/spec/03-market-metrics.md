# Spec 03 — Normalizing snapshots and market metrics

Pure functions over polars frames in `fah.pipeline`. No database access inside them.

## 1. Normalized listing rows

One row per auction, both kinds in the same shape:

| Column | Type | Auctions stream | Commodities stream |
|---|---|---|---|
| `auction_id` | i64 | `id` | `id` |
| `item_id` | i32 | `item.id` | `item.id` |
| `bonus_key` | str | see below | `''` |
| `qty` | i32 | `quantity` (expected 1) | `quantity` |
| `unit_price` | i64, nullable | `buyout / quantity`, NULL if no buyout or buyout 0 | `unit_price` |
| `bid` | i64, nullable | `bid` | NULL |
| `time_left` | u8 | 0 SHORT, 1 MEDIUM, 2 LONG, 3 VERY_LONG | same |
| `extra` | str, nullable | JSON of unknown keys, `modifiers`, `context` | same |

- `bonus_key`: the `item.bonus_lists` integers sorted ascending and joined with `.`
  (for example `12722`, or `101.12722`); empty string when absent. `modifiers` and
  `context` do not enter the key in version 1; they are kept in `extra` and counted in a
  diagnostic so we notice if they distinguish items that trade at different prices.
- If an auctions row ever has `quantity > 1`, `unit_price = buyout // quantity` and the
  event is counted in the `qty_gt1_auctions` diagnostic (FACTS says it does not happen).
- A row with neither buyout nor bid is dropped and counted.
- A price of 0 is no price (P15, finding A-13; never seen up to 2026-12-18): a commodity
  row with `unit_price` 0 is dropped and counted like a row without a price, and an
  auctions row whose `buyout // quantity` is 0 has no `unit_price` (it is kept only for
  its bid). A stored price is always at least 1 copper.
- `sku_id` is assigned after normalization by looking up or creating `(item_id, bonus_key)`.
  Only missing pairs are inserted: a known one that ran into `ON CONFLICT` would use up a
  number of the 32-bit serial at every snapshot.

## 2. Price levels (the order book)

For a sku in one snapshot, the **book** is the list of price levels
`(unit_price, qty, n_auctions)` over rows with a non-NULL `unit_price`, sorted by price
ascending. Rows without a buyout are bid-only: they are counted in `n_bid_only` and take
no part in any price metric. `book_level` (spec 02) stores exactly these levels.

## 3. Metrics per sku per snapshot

Let the book have levels `(p_i, q_i)`, `N = sum q_i`.

- `min_price` = `p_1`.
- `qty` = `N`. `n_auctions` = number of buyout rows.
- `median_price` = the smallest `p_k` whose cumulative quantity reaches `(N + 1) // 2`.
- `qty_Xpct` for X in 5, 10, 25 = units priced at or below `min_price * (100 + X) / 100`
  (integer comparison `p * 100 <= min_price * (100 + X)`).
- `mkt_price` = the market price, defined next.

### Market price

The price the item realistically trades at now: an average over the cheap end of the
book that ignores bait listings and overpriced tails.

1. `n15 = ceil(0.15 * N)`, `n30 = ceil(0.30 * N)`.
2. Walk the levels from the cheapest, keeping a running count `c` of units taken and the
   price `prev` of the last level taken. For each level `(p, q)`:
   - if `c >= n30`: stop;
   - if `c >= n15` and `p > 1.2 * prev`: stop;
   - otherwise take `min(q, n30 - c)` units at price `p`.
3. Over the taken units compute the mean `m` and the population standard deviation `s`.
4. Drop taken units with `|p - m| > 1.5 * s`. (With `s = 0` nothing is dropped.)
5. `mkt_price` = mean of the remaining units, rounded half up to a whole copper.

Use integer or decimal arithmetic for the comparison in step 2 (`p * 10 > prev * 12`).

Worked examples (each is a unit test; levels are `price x quantity`):

| Book | n15 / n30 | Taken | m, s | Dropped | mkt | median | qty_5 / 10 / 25 |
|---|---|---|---|---|---|---|---|
| 100x2, 105x3, 110x5, 200x10 | 3 / 6 | 100x2, 105x3, 110x1 | 104.1667, 3.4359 | 110 | **103** | 110 | 5 / 10 / 10 |
| 10x1, 50x4, 52x15 | 3 / 6 | 10x1, 50x4, 52x1 | 43.6667, 15.0739 | 10 | **50** | 52 | 1 / 1 / 1 |
| 777x1 | 1 / 1 | 777x1 | 777, 0 | none | **777** | 777 | 1 / 1 / 1 |
| 100x1, 300x1 | 1 / 1 | 100x1 | 100, 0 | none | **100** | 100 | 1 / 1 / 1 |
| 100x20, 150x80 | 15 / 30 | 100x20 (stops: 150 > 120) | 100, 0 | none | **100** | 150 | 20 / 20 / 20 |
| 100x5, 101x5, 150x90 | 15 / 30 | 100x5, 101x5, 150x20 | 133.5, 23.3363 | none | **134** | 150 | 10 / 10 / 10 |
| 95x20, 96x40, 99x100, 120x300, 500x5 | 70 / 140 | 95x20, 96x40, 99x80 | 97.5714, 1.6782 | 95 | **98** | 120 | 160 / 160 / 160 |

The second example shows a bait listing being ignored; the fifth shows the walk stopping
at a price wall; the sixth shows that the first 15% of units are always taken.

## 4. Cost to buy (book walk)

`buy_cost(book, n)` = total cost of the cheapest `n` units, and the highest unit price
paid. When the book holds fewer than `n` units it returns `complete = False` with the
units and cost of the whole book. `buy_up_to(book, limit)` = units and total cost of all
units priced at or below `limit`; it has no notion of incomplete and returns 0 units
when nothing qualifies. These are used by every strategy and by the shopping and
crafting pages.

Example: book 100x2, 105x3, 110x5. `buy_cost(4)` = 2x100 + 2x105 = 410, highest price 105.
`buy_up_to(105)` = 5 units, 515. `buy_cost(11)` = incomplete (10 units, 1,065).

## 5. Pipeline order for one snapshot

1. Write the raw archive (spec 01).
2. Normalize; validate (spec 01, "Drift"); assign `sku_id`s; queue unknown item ids.
3. Compute book levels and the metrics above.
4. P04 and later: lifecycle diff against the stream's state file, giving flows (spec 04).
5. In one database transaction: insert the `snapshot` row, insert `sku_hour` rows,
   replace this stream's `book_level` rows, mark `item.is_commodity`.
6. Write the new state file (rename into place) only after the transaction commits.
7. Later phases hook in here: refresh statistics, opportunities, alerts.

A snapshot is processed exactly once per `pipeline_version`. If step 5 fails, nothing is
recorded and the next poll retries from the archive: the normalized file when it exists
and can be read, else the raw body (spec 01 section 3).

## 6. Daily rollup (`sku_day`)

A day is a calendar day in `Europe/Paris`. For each house, sku and day with at least one
`sku_hour` row: `open_mkt` and `close_mkt` are the first and last `mkt_price` of the day;
`low_mkt`, `high_mkt` and `median_mkt` are the min, max and median of `mkt_price` (for an
even count, the mean of the two middle values rounded half up);
`low_min` is the lowest `min_price` and `close_min` (P10) the last non-NULL `min_price`; `avg_qty` the mean `qty`; flow columns are sums;
`n_snapshots` counts rows with a non-NULL price. The job recomputes yesterday and today
every hour (idempotent upsert) and any day touched by a replay. It also recomputes every
older day that had a snapshot processed since its own last successful run (P15: after an
outage the collector works through archived snapshots of earlier days); a `fah rollup`
run by hand does not count as such a run, and before its first successful run it does
not look back.

A day is **covered** when `n_snapshots >= 12`. Statistics use covered days only.

`fah rollup --from DAY [--to DAY]` recomputes a range. A recompute replaces the range's
rows (a row whose hours are gone is deleted), except on days that started before the
oldest remaining `sku_hour` partition once retention has dropped one: those are
incomplete in `sku_hour` and are only filled when they have no rows. Hourly retention
drops a partition only when every (house, realm day) it holds has `sku_day` rows, and
oldest first only: a partition that may not be dropped keeps every newer one too (P15;
otherwise a hole would open behind it that the rule above does not protect). The drop
waits at most 10 s for its lock on `sku_hour` (P15); without it the partition stays for
the next daily run, like a refused one.

Before the retention the daily maintenance rolls up, from their hours, every (house,
realm day) of the partitions due to go that has no `sku_day` row (P15: one missed day
held back every drop until `fah rollup` was run by hand). This step only inserts the
rows of such a house-day: a house-day that has rows is never recomputed or deleted by
it, whatever is left of its hours. The guard itself is unchanged and still tests for
rows, not for a complete day. What the retention did is stored each day as the
diagnostic `hourly_retention` (`ok` is false when a partition was refused); the System
page marks it "check", and the built-in alert `retention_refused` (spec 10 section 5)
tells the admins.
