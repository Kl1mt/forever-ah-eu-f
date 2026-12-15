# Spec 08 — Recipes and crafting profit

## 1. Loading recipes (`fah.metadata.recipes`)

Source: Blizzard `static-forever` (spec 01). Walk `profession/index`, each profession,
each of its skill tiers, each category's recipe list, then `recipe/{id}`. About 2,500
calls at 10 per second; run at first deploy and weekly. Store the raw JSON.

For each recipe:

- `crafted_item_id`: `crafted_item.id`; else the home faction's
  `alliance_crafted_item` / `horde_crafted_item`; else the single item whose English name
  equals the recipe name exactly; else unresolved (`status='no_product'`).
- `yield_min`, `yield_max`: from `crafted_quantity` (`value`, or `minimum` and `maximum`);
  default 1. The expected yield is their mean.
- Reagents: `reagents[].reagent.id` and `quantity`.
- A recipe with no reagents or no product is kept with a status and excluded from
  calculations.

`backend/src/fah/metadata/recipe_overrides.yaml` can set, per recipe id: `crafted_item_id`,
`yield`, `cooldown_s`, `exclude`. Overrides win and are marked `source='override'`.

**Coverage report** (P09 acceptance): per profession, the number of recipes, the share
with a product, the share whose product and all reagents have item metadata, and the list
of unresolved recipes whose name matches an item traded in the last 7 days (these matter
and get overrides first). If Blizzard's coverage of a profession is under 80%, tell the
user before going further: the fallback would be reading recipes from Wowhead spell
tooltips (`https://nether.wowhead.com/forever/tooltip/spell/{id}`, to be explored in P09).

Cooldowns (transmutes and similar) are not in the API. Fill `cooldown_s` through
overrides for recipes the user asks about; the UI marks cooldown recipes and shows profit
per cooldown.

## 2. Cost of reagents

`acquire(item, n, house)` returns the cheapest way to get `n` units and its cost:

| Source | Cost | Available when |
|---|---|---|
| `ah` | `buy_cost(book, n)` (spec 03) | the book holds at least `n` units |
| `vendor` | `n * vendor_item.price` | the item is in `vendor_item` |
| `craft` | cost of `ceil(n / yield)` crafts of a recipe producing it | setting `allow_subcraft` is on, the user has the profession, depth <= 3, and the item is not already being resolved higher up (cycle guard) |

Take the cheapest available source for the whole `n` (sources are not mixed in version 1).
None available: the recipe is `complete = false` for that quantity.

The item's own vendor list price is never used unless the item is in `vendor_item`
(spec 01 section 6).

## 3. Profit of a recipe on a house

For `k` crafts: reagent `r` with per-craft quantity `a_r` needs `k * a_r` units.

- `cost(k) = sum_r acquire(r, k * a_r).cost`.
- Product units `u = floor(k * expected_yield)`.
- Sell price `s = min(s_fair, min_price - UNDERCUT)` when the product is listed, else
  `s_fair` (spec 07 section 2 for `s_fair`; needs the product's `fv`).
- `revenue(k) = net_revenue` of the sale plan for `u` units at `s` (spec 05), with
  `ahead` = units below `s`.
- `profit(k) = revenue(k) - cost(k)`.

Outputs stored in `craft_calc`:

- `cost_one`, `revenue_one = proceeds(s)` x expected yield, `profit_one = revenue_one -
  cost_one` (the headline per-craft figure, before deposit risk).
- `best_qty` = the largest `k` such that every craft up to `k` adds profit
  (`profit(j) > profit(j - 1)` for all `j <= k`), `cost(k)` is complete, and
  `u <= max(1, floor(MARKET_SHARE * sold_per_day * HORIZON_DAYS))`. 0 when the first
  craft loses money.
- `profit_total = profit(best_qty)`; `profit_per_day = profit_total / HORIZON_DAYS`.
- `details`: per reagent the source, unit cost at `best_qty` and quantity; the product's
  price, `fv`, `sold_per_day`; flags.

Eligibility for a number at all: the product has `fv` and `sold_per_day >= 1`. Otherwise
the row shows cost only, flagged `no_market`.

### Worked example (faction house, yield 1)

Reagents: 3 x R1 (book 100x5, 120x10), 1 x R2 (vendor, 50). Product: book 600x2, 650x10,
`s_fair` 640, `sold_per_day` 30, `vendor_sell` 40.

| k | R1 units, cost | cost(k) | cost of this craft | proceeds 570 minus it |
|---|---|---|---|---|
| 1 | 3, 300 | 350 | 350 | 220 |
| 2 | 6, 620 | 720 | 370 | 200 |
| 3 | 9, 980 | 1,130 | 410 | 160 |
| 4 | 12, 1,340 | 1,540 | 410 | 160 |
| 5 | 15, 1,700 | 1,950 | 410 | 160 |
| 6 | 18 needed, 15 listed | incomplete | | |

`s = min(640, 600 - 1) = 599`, proceeds 570. Cap = floor(0.2 x 30 x 2) = 12. `best_qty`
= 5 (reagents run out). Sale plan for 5 units, `ahead` 0: `days_to_sell` 0.125; totals
(deposit loss plus hold cost) 13.12, 8.35, 17.73 for 120, 480, 1440 minutes; the 480
posting wins with `q` 0.9305, deposit 40, expected loss 2.99. `revenue(5)` = 2,850 - 2.99
= 2,847. `profit_total` = 897. `profit_one` = 220. `profit_per_day` = 448.5, stored 449.

## 4. Crafting opportunities

For each recipe with `best_qty >= 1` and `profit_total >= MIN_PROFIT`, write an
`opportunity` with `strategy='craft'`, `recipe_id`, `qty = best_qty`,
`buy_cost = cost(best_qty)`, `sell_price = s`, `exp_profit = profit_total`.

`cons_profit`: sell at `min(s_cons, min_price - UNDERCUT)` and reagents costing 5% more
(books move before the user buys). Confidence as in spec 07 section 3 using the product's
statistics, times 0.9 for each reagent sourced from the auction house whose book holds
less than twice the needed quantity. Score as in spec 07.

## 5. Views the UI needs

- **Recipe table** per house: recipe, profession, product, cost, sells for, profit per
  craft, best quantity, total profit, sold per day, flags. Filters: profession, "my
  professions" (setting `professions`), profitable only, minimum sold per day, search.
- **Recipe detail**: reagent table (source, unit cost, quantity, total; the make-or-buy
  comparison for craftable reagents), product chart link, the cost curve for 1 to
  `best_qty` crafts, and a shopping list (reagent, quantity, limit price = the highest
  book price used).
- **Used in**: on an item page, the recipes that consume the item and those that make it.
- **Recipe item payback**: when an item of class Recipe named `<Prefix>: <recipe name>` is
  listed, show its lowest price and `price / profit_one` crafts to pay it back.
