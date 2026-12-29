# Spec 08 — Recipes and crafting profit

## 1. Loading recipes (`fah.metadata.recipes`)

Source: Blizzard `static-forever` (spec 01). Walk `profession/index`, each profession,
each of its skill tiers, each category's recipe list, then `recipe/{id}`. About 2,500
calls at 10 per second; run at first deploy and weekly. Store the raw JSON. A profession
or skill tier that is listed but not found (404) fails the load: nothing is stored, the
recipes of the last load stay and the job is tried again at the next daily slot. A recipe
that is listed but not found is skipped.

For each recipe:

- `crafted_item_id`: `crafted_item.id`; else the home faction's
  `alliance_crafted_item` / `horde_crafted_item`; else the single item whose English name
  equals the recipe name exactly; else unresolved (`status='no_product'`).
- `yield_min`, `yield_max`: from `crafted_quantity` (`value`, or `minimum` and `maximum`);
  default 1. The expected yield is their mean. A yield with a mean of 0 or less, or a
  negative minimum, cannot be used (the calculation divides by the expected yield): the
  recipe is kept with `status='no_product'` and not calculated.
- Reagents: `reagents[].reagent.id` and `quantity`.
- A recipe with no reagents or no product is kept with a status and excluded from
  calculations. `status`: `ok` (calculated), `no_product`, `service` (no product and the
  name starts with `Enchant ` or `Tinker: `: enchants and tinkers have no tradable
  product by nature, out of scope), `no_reagents`, `excluded` (override). `product_by`
  records how the product was found (`api`, `faction`, `name`, `override`).
- A reagent listed with `quantity` 0 is not counted as a cost; the recipe carries the flag
  `zero_qty_reagent`. 30 Forever tailoring recipes list Greater Astral or Nether Essence
  so; Wowhead's spell tooltips for them (e.g. Pristine Gown, spell 1257406) list no
  essence at all (checked in P09). Their products bind on pickup, so they never sell.
- Professions whose name contains `[DNT]` (the test profession 2933) are skipped.

Products and reagents missing from `item` are queued for metadata (status `pending`).
The worker refreshes the recipes weekly, after the daily job (`job_run` name `recipes`);
`fah recipes load` does it by hand.

`backend/src/fah/metadata/recipe_overrides.yaml` can set, per recipe id: `crafted_item_id`,
`yield`, `cooldown_s`, `exclude`. Overrides win and are marked `source='override'`. A
`yield` that cannot be used (as above) is an error in the file and fails the load.

**Coverage report** (P09 acceptance): per profession, the number of recipes, the share
with a product, the share whose product and all reagents have item metadata, and the list
of unresolved recipes whose name matches an item traded in the last 7 days (these matter
and get overrides first). If Blizzard's coverage of a profession is under 80%, tell the
user before going further: the fallback would be reading recipes from Wowhead spell
tooltips (`https://nether.wowhead.com/forever/tooltip/spell/{id}`, to be explored in P09).

Cooldowns (transmutes and similar) are not in the API. `cooldown_s` comes from overrides,
read from Wowhead's Forever spell tooltips (`<!--cooldownText-->`; the spell id is found
through the recipe item's tooltip, which links the spell). Forever's cooldowns differ from
Classic's: P09 recorded 14 (transmutes 1 hour, 23 hours or 47 hours, Elemental Fire 10
minutes, Mooncloth 95 hours); the UI marks cooldown recipes and shows profit
per cooldown.

## 2. Cost of reagents

`acquire(item, n, house)` returns the cheapest way to get `n` units and its cost:

| Source | Cost | Available when |
|---|---|---|
| `ah` | `buy_cost(book, n)` (spec 03) | the book holds at least `n` units |
| `vendor` | `n * vendor_item.price` | the item is in `vendor_item` |
| `craft` | cost of `ceil(n / yield)` crafts of a recipe producing it | setting `allow_subcraft` is on, the user has the profession, depth <= 3, the item is not already being resolved higher up (cycle guard), and for a recipe with a cooldown: setting `cooldowns_ready` is on and `ceil(n / yield) <= cooldown_cap` |

Take the cheapest available source for the whole `n` (sources are not mixed in version 1);
on equal cost vendor before auction house before craft. None available: the recipe is
`complete = false` for that quantity.

Depth: the reagents of the recipe being evaluated are at depth 1; the reagents of a
sub-craft at depth `d` are at depth `d + 1`. An item at depth 4 cannot be crafted. The
recipe's own product counts as being resolved (a reagent is never made from the product).
"The user has the profession" means the profession is one of the user's professions **on the
house of the calculation**: the union of the professions of the characters in the setting
`characters` (spec 09) that are entered for this house or for Blackwater, the highest skill
each; with none there, no sub-crafts. Goods do not cross the factions by mail, so what an
alchemist on the Horde makes does not reach the Alliance's house; Blackwater takes both, so a
character entered for it counts everywhere, and with Blackwater as the home house all count
(28 December 2026; until then every character counted on every house). Two alchemists, 111 and
114: `able` is 1 on 111, 1 on 114 and 2 on Blackwater. The same characters count everywhere a
craft asks who can make it: `c` in `cooldown_cap` below, section 2b, section 4 with "who is
waiting" (an Arcanite made on 114 holds nobody on 111), "I crafted this" (the house of the
craft) and `fah backtest --user` (its home house). A user whose characters are all on the
other faction counts as one without professions. Each `acquire` walks its book from the cheapest unit, so a reagent
needed both directly and inside a sub-craft is costed twice from the bottom of the book
(slightly optimistic; version 1). A sub-craft also needs a character able to craft it
(section 2b).

**Cooldowns** (the user's choice, 2026-12-16). A recipe with `cooldown_s` can be crafted
`cooldown_cap = max(1, c) * (1 + floor(HORIZON_DAYS * 86,400 / cooldown_s))` times in the
horizon, `c` = the number of the user's characters able to craft it (section 2b), assuming the
cooldown is ready now. As a sub-craft it is used only when the user says the cooldowns are
up (`cooldowns_ready`, default off: such reagents are bought) and only for at most
`cooldown_cap` crafts; a need above the cap buys the reagent. The recipe's own quantity
walk (section 3) stops after `cooldown_cap` crafts, stop reason `cooldown`.

| Recipe | cooldown | c | cap (2-day horizon) |
|---|---|---|---|
| Mooncloth | 342,000 s (3.958 days) | 1 | 1 |
| Mooncloth | 342,000 s | 2 | 2 |
| Transmute: Arcanite | 169,200 s (1.958 days) | 1 | 1 + 1 = 2 |
| Elemental transmute | 82,800 s (23 h) | 1 | 1 + 2 = 3 |
| Transmute: Iron to Gold | 3,600 s | 1 | 1 + 48 = 49 |

Example: Mooncloth from 2 Felcloth (vendor 3 here), book 100 a unit, cooldowns up, one
tailor: 1 Mooncloth is crafted for 6 (options ah 100, craft 6); 2 Mooncloth need 2 crafts,
above the cap of 1, so both are bought for 200. With the worked example of section 3 and a
cap of 2, the walk stops at `best_qty` 2, `profit_total` 418, stop `cooldown`.

This cap is for the Crafting page (`best_qty`) and for sub-crafts. What the tool advises is
cut to the crafts that can be made now (section 4, "Crafts with a cooldown").

**Shared cooldown** (2026-12-24). Arcanite, Legionite and the eight essence transmutes share
one cooldown (FACTS.md, section 1, reported by players): `cooldown_group: transmute` in
`recipe_overrides.yaml`, read at run time (`recipes.cooldown_groups`), not stored in
`recipe`. Each recipe is still calculated alone, with the cooldown ready now, and carries the
flag `shared_cooldown`; the daily plan takes one craft of a group (spec 07 section 6), and
the backtest counts a craft of one against all (spec 11). Not handled: two transmutes of the
group as sub-crafts of one recipe (`cooldowns_ready` on).

The item's own vendor list price is never used unless the item is in `vendor_item`
(spec 01 section 6).

## 2b. Required skill (the user asked for it, 2026-12-16)

The recipe documents carry no skill. The recipe *item* that teaches a recipe does: Blizzard's
`GET /data/wow/item/{id}` has `preview_item.requirements.skill` `{profession {id}, level}`
("Requires Tailoring (230)" on Pattern: Mooncloth, 14526; fixture `item_14526.json`), stored
as `item.skill_profession_id` and `item.skill_level`. `fah recipes load` finds every
recipe item through `GET /data/wow/search/item?item_class.id=9`, which returns at most 1,000
results in one page (`resultCountCapped`) and omits `preview_item`, so it is paged by id
(`id=(last,]`, `orderby=id`; 1,972 items on 2026-12-16) and the items named
`<Prefix>: <recipe name>` are queued for the metadata job. View `recipe_skill`: a recipe's
`required_skill` is the lowest `skill_level` of the class-9 items whose name after the
first `": "` is the recipe's name and whose `skill_profession_id` is the recipe's
profession.

**Names are compared by their letters and digits**, not by punctuation or case (28 December
2026): Blizzard writes "Transmute: Arcanite" (recipe 9840) and "Recipe: Transmute Arcanite"
(item 12958, Alchemy 275). SQL `plain_name` and `taught_name` (migration 0024), the same rule in
Python (`fah.metadata.recipes`), used wherever a recipe item meets its recipe: the search above,
`recipe_skill`, the payback and `teaches` (section 5). Checked with all names on that day: 1,773
of the 1,972 items match exactly and 1,791 by this rule. The 18 more are the 13 transmutes,
Mildly-Irradiated Rejuvenation Potion, Dimensional Transporter: Mt. Hyjal and three Enchant Off
Hand formulas, each with its own recipe; no two recipes share such a name.

| Item | Recipe | same |
|---|---|---|
| Recipe: Transmute Arcanite | Transmute: Arcanite | yes |
| Schematic: Dimensional Transporter: Mt. Hyjal | Dimensional Transporter - Mt. Hyjal | yes |
| Recipe: Arcanite | Transmute: Arcanite | no |

Only `fah recipes load` looks for these items; the weekly refresh of the worker loads the
recipes alone. A rule that finds more items needs that command once, and the metadata job then
fetches them within its next runs.

Recipes taught by a trainer, and recipe items only Wowhead knows, have no
required skill (unknown).

A character is **able** to craft a recipe when it has the recipe's profession and its
skill is at least `required_skill`. An unknown skill on either side (none entered, or no
recipe item) counts as able, so missing data never hides a recipe. `able(recipe)` = the
number of such characters.

| required | skills of the characters with the profession | able |
|---|---|---|
| 230 | 300, 200 | 1 |
| 230 | 230 | 1 (equal is enough) |
| 230 | 200, 225 | 0 |
| 230 | not entered, 200 | 1 |
| unknown | 150, 1 | 2 |
| 230 | (none has the profession) | 0 |

Uses: a sub-craft (section 2) only through a recipe with `able >= 1`; `c` in
`cooldown_cap` is `able` (Mooncloth, 230, tailors at 300 and 200: cap 1, not 2); an
opportunity (section 4) needs `able >= 1` when characters are set (reject reason
`skill too low`); the recipe table's "I can craft" filter (section 5) keeps recipes with
`able >= 1`, and rows show the required skill, flagged when no character reaches it.

## 3. Profit of a recipe on a house

For `k` crafts: reagent `r` with per-craft quantity `a_r` needs `k * a_r` units.

- `cost(k) = sum_r acquire(r, k * a_r).cost`.
- Product units `u(k) = floor(k * expected_yield)` (a batch is planned on whole units;
  a fractional yield is rounded down).
- Sell price `s = min(s_fair, min_price - UNDERCUT)` when the product is listed, else
  `s_fair` (spec 07 section 2 for `s_fair`; needs the product's `fv`).
- `revenue(k) = net_revenue` of the sale plan for `u(k)` units at `s` (spec 05; the plan
  and its duration are chosen again for every `k`), with `ahead` = units in the product's
  book priced below `s`.
- `profit(k) = revenue(k) - cost(k)`; `profit(0) = 0`.

The arithmetic conventions of spec 07 section 1 apply (half-up rounding, guarded floors).

Outputs stored in `craft_calc`:

- `cost_one = cost(1)`, `revenue_one = proceeds(s) * expected_yield` rounded half up,
  `profit_one = revenue_one - cost_one`. This is the headline per-craft figure: the
  long-run average of one craft, before deposit risk. With a fractional yield it differs
  from `profit(1)` on purpose.
- `best_qty` = the largest `k` such that every craft up to `k` adds profit
  (`profit(j) > profit(j - 1)` for all `1 <= j <= k`), `cost(k)` is complete, and
  `u(k) <= max(1, floor(MARKET_SHARE * sold_per_day * HORIZON_DAYS))`. 0 when the first
  craft loses money. Search `k` upwards from 1 and stop at the first failure.
- `profit_total = profit(best_qty)`; `profit_per_day = profit_total / HORIZON_DAYS`.
- `details`: per reagent the source, unit cost at `best_qty` and quantity; the product's
  price, `fv`, `sold_per_day`; flags.

Eligibility for a number at all: the product has `fv` and `sold_per_day >= 1`. Otherwise
the row shows cost only, flagged `no_market`.

### Worked example (faction house, yield 1)

Reagents: 3 x R1 (book 100x5, 120x10), 1 x R2 (vendor, 50). Product: book 600x2, 650x10,
`s_fair` 640, `sold_per_day` 30, `vendor_sell` 40.

`s = min(640, 600 - 1) = 599`; `ahead` = 0 (nothing is listed below 599). Cap =
floor(0.2 x 30 x 2) = 12 units.

| k | R1 units, cost | cost(k) | best duration, deposit, loss | revenue(k) | profit(k) | added by this craft |
|---|---|---|---|---|---|---|
| 1 | 3, 300 | 350 | 120, 2, 0.07 | proceeds(599) = 570, less loss: 570 | 220 | 220 |
| 2 | 6, 620 | 720 | 120, 4, 0.93 | proceeds(1,198) = 1,139: 1,138 | 418 | 198 |
| 3 | 9, 980 | 1,130 | 480, 24, 0.49 | proceeds(1,797) = 1,708: 1,708 | 578 | 160 |
| 4 | 12, 1,340 | 1,540 | 480, 32, 1.18 | proceeds(2,396) = 2,277: 2,276 | 736 | 158 |
| 5 | 15, 1,700 | 1,950 | 480, 40, 2.99 | proceeds(2,995) = 2,846: 2,843 | 893 | 157 |
| 6 | 18 needed, 15 listed | incomplete | | | | |

Every craft up to 5 adds profit and the sixth cannot be supplied: `best_qty` = 5 (reagents
run out before the cap of 12). For `k` = 5: `days_to_sell` 0.125; totals (deposit loss
plus hold cost) 13.12, 8.35, 17.73 for 120, 480, 1440 minutes; the 480 posting wins with
`q` 0.9305. `revenue(5)` = 2,846 - 2.99 = 2,843. `profit_total` = 893. `cost_one` = 350,
`revenue_one` = 570, `profit_one` = 220. `profit_per_day` = 446.5, stored 447. (For
`k` = 3, `q` is clipped at 0.98.)

## 3a. Estimate at today's lowest listing

Section 3 needs the product's fair value and sales rate, so a recipe whose product has too
little history shows cost only (`no_market`). For every recipe, the job also stores a
per-craft estimate at the product's lowest listing on the house, `details.today` (the user
asked for it on 2026-12-16, while the history was still too short):

- `price = max(1, min_price - UNDERCUT)`;
- `revenue_one = proceeds(price) * expected_yield`, rounded half up;
- `profit_one = revenue_one - cost_one` (null when the reagents are incomplete);
- null when the product is not listed on the house.

It uses no history: no fair value check, no deposit loss, no quantity, no opportunity. The
UI shows it only on request (the Crafting page's "Prices from: today's lowest listing",
`/api/crafting?basis=today`) and on the recipe page, always labelled "not a
recommendation".

Worked examples (faction house, cut 5% floored, `UNDERCUT` 1):

| Case | Product book | Yield | cost_one | price | proceeds | revenue_one | profit_one |
|---|---|---|---|---|---|---|---|
| Section 3 example | 600x2, 650x10 | 1 | 350 | 599 | 599 - 29 = 570 | 570 | 220 |
| Range yield 1 to 4 | 1,000x1 | 2.5 | 1,500 | 999 | 999 - 49 = 950 | 2,375 | 875 |
| Reagents incomplete | 1,000x1 | 1 | none | 999 | 950 | 950 | null |
| Not listed | empty | 1 | 350 | | | | (no estimate) |

## 4. Crafting opportunities

For each recipe with `best_qty >= 1`, `profit_total >= MIN_PROFIT` and
`profit_total / cost(best_qty) >= MIN_ROI`, write an
`opportunity` with `strategy='craft'`, `recipe_id`, `qty = best_qty`,
`buy_cost = cost(best_qty)`, `sell_price = s`, `exp_profit = profit_total`.

`cons_profit = revenue_c - cost_c` for the same `best_qty`:

- `revenue_c` = `net_revenue` of the sale plan for `u(best_qty)` units at
  `s_c = min(s_cons, min_price - UNDERCUT)` (`s_cons` alone when the product is not
  listed), `ahead` = units priced below `s_c`. `STALE_FILL` is not applied: the user
  crafts what they managed to buy, and the risk is the price paid, covered next.
- `cost_c = cost(best_qty) + 5%` of the part of that cost paid on the auction house, at
  any sub-craft depth, rounded half up (books move before the user buys). Vendor
  purchases cost what they cost.

Emit only when `cons_profit > 0` as well, the product passes the flip eligibility rules
of spec 07 section 2 (tier allowed by the risk profile, fair value, at least 5 days seen,
not a falling knife), and, when the user's professions (above) are not empty, the recipe's
profession is in it and a character is able to craft it (section 2b).

Several users (P09B). The calculation depends on the user's characters and sourcing
switches, not on the risk profile, so the job runs once per **crafting owner** on each
home house in use: every enabled user with professions whose home house it is, and owner
0, the shared run for users without professions (no professions: no sub-crafts, every
recipe listed). Owners with identical characters and switches share one evaluation. The
job writes `craft_calc` and craft opportunities keyed by the owner (`user_id`), with the
most permissive profile (tiers A to C, `MIN_ROI` 0.08); `details.tier` holds the
product's tier. The API keeps a craft opportunity for a user when the tier is allowed by
the user's profile, `exp_profit >= MIN_PROFIT` and `exp_profit / buy_cost >= MIN_ROI`
(from the integers): the same rule as above, so the result equals a calculation with the
user's profile. The track-record factor of that profile (spec 07 section 3) is applied
there too, and a tier it switched off is dropped (P16). Saving characters, sourcing switches or the home house recalculates that
user's owner at once; the next full run of the house drops rows of owners no longer
calculated there. Only one run at a time writes a house's rows, and it reads the owners
and their settings again when it writes: an owner whose settings changed while the run
calculated keeps the rows of the save's own run. A house that is no enabled user's home
house any more has no next full run: the worker's next cycle drops its `craft_calc` rows
and ends its craft opportunities.
With no calculable recipe (none loaded yet, or a refresh left none) the worker calculates
nothing and ends the house's craft opportunities.
`max_buy_price` of a craft opportunity is the highest limit price of
its shopping list; `details` carries the shopping list. Confidence as in spec 07 section 3 using the
product's statistics, times 0.9 for each reagent sourced from the auction house whose
book holds less than twice the needed quantity. Score as in spec 07, with
`days_to_sell` of the base sale plan.

**Crafts with a cooldown (2026-12-26).** The stored `qty` counts what fits in the horizon
(section 2), and nobody can make that at once: a user with two alchemists read "Craft 4 ×
Transmute: Arcanite". So the API cuts the craft for the daily plan, Flips, alerts and the
recipe page's recommendation to one per character able to make it, `max(1, c)`
(`personal.castable`; `details.characters` holds `c`). Everything goes in proportion: units
down, each reagent and its cost up, `buy_cost` their sum, profits down, deposit up; return,
days to sell, confidence and score stay. The rules above (`MIN_PROFIT`, `MIN_ROI`) are
checked before the cut, on the horizon's profit. The characters that still wait are taken off
(below); the backtest does the same with the crafts it made (spec 11).

| Recipe | cooldown | c | stored `qty` | advised |
|---|---|---|---|---|
| Transmute: Arcanite | 169,200 s | 2 | 4 | 2 |
| Transmute: Arcanite | 169,200 s | 1 | 2 | 1 |
| Transmute: Arcanite | 169,200 s | 0 (none entered) | 2 | 1 |
| Transmute: Iron to Gold | 3,600 s | 1 | 49 | 1 |
| a recipe without a cooldown | - | 2 | 5 | 5 |

Example: 4 crafts, 12 units, 8 reagents for 402, expected 1,000, conservative 602, two
characters: 2 crafts, 6 units, 4 reagents for 201, expected 500, conservative 301.

**Who is waiting (2026-12-26, `strategy/cooldowns.py`).** Two sources, read when a plan is
asked for:

- **The ledger:** the crafts (a `batch` with its `craft_in` and `craft_out` rows, whether from
  "I crafted this", a CSV or the addon's import). The ledger does not say who crafted, so each
  craft holds one character.
- **The addon's `cast` records** (spec 12), booked or not, of characters that the user takes in.
  They name the character, so each holds one character, until the last end of its casts.

A trade has no recipe, and the addon's `ability` is not proven to be the API's id (FACTS.md A18).
So a craft is known by its product and its reagents: a recipe with `cooldown_s` that makes this
product, with every reagent used among its own. A Gold Bar smelted from ore is no Transmute:
Iron to Gold. The number of crafts is the units of the reagent that says most, over the units of
one craft, rounded up (the import takes off what came back).

A craft holds its cooldown (the group, or the recipe alone) for its own length: Earth to Water
blocks Arcanite for 23 hours. A booked cast is in both sources, so neither the sum counts nor
(28 December 2026) the source with more characters waiting, but the recorded casts plus the
logged crafts that no recorded cast explains. One cast explains one logged craft of the same
recipe, the nearest in time first, if its time is at most an hour before the cast (a time is
typed) and less than one cooldown after it (written down later). Two alchemists, Arcanite at 0 h,
Earth to Water at 10 h:

| Logged | seen by the addon | at | wait until | "Craft n ×" |
|---|---|---|---|---|
| - | - | 1 h | - | 2 |
| Arcanite | - | 1 h | 47 h | 1 |
| Arcanite, Water | - | 11 h | 33 h, 47 h | none |
| Arcanite, Water | - | 33 h | 47 h | 1 |
| Arcanite, Water | - | 47 h | - | 2 |
| Arcanite | Arcanite by A | 1 h | 47 h | 1 |
| Arcanite | Arcanite by A, Water by B | 11 h | 33 h, 47 h | none |
| Water | Arcanite by A | 11 h | 33 h, 47 h | none |

The last row is why: the addon records only one of the two, and the other's craft was written
down by hand. The larger source has one waiting, and the plan said that one could craft.

`ready_at` is when one more character can craft: the first end when somebody is free already, and
with more crafts logged than characters (one alchemist writes down five evenings at once) the
surplus ends first. With the two crafts above at 11 h: 33 h for two alchemists, 47 h for one.

**What the market takes (28 December 2026).** The stored `qty` is also what sells within the
horizon, whoever makes it. The cut took a logged craft off the characters only, so with three
alchemists and a market for one craft in two days the plan said "Craft 1" to each of them in
turn. The crafts of the same recipe made within the last `HORIZON_DAYS` (both sources, each craft
once) now come off the stored quantity:

`advised = min(max(1, c) - waiting, qty - made)`, none when it is not above 0.

| stored `qty` | c | waiting | made in two days | advised |
|---|---|---|---|---|
| 1 | 3 | 0 | 0 | 1 |
| 1 | 3 | 1 | 1 | none |
| 1 | 3 | 1 | 0 (another transmute) | 1 |
| 4 | 2 | 0 | 2 (47 hours ago) | 2 |
| 5 | 3 | 0 | 3 | 2 |

One more follows when enough of them are older than the horizon: with `qty` 1 and one craft made
at 0 h, at 48 h. The plan (`full`) and the recipe's page (`cooldown.full_until`) say so. Recipes
without a cooldown are not cut (the daily plan takes off what was made since its prices, spec 07
section 6), and the backtest does not count this (spec 11 section 2).

A craft for which nobody is ready leaves the plan, Flips, alerts and the recommendation of the
recipe's page; the plan and that page say until when and who knows it (`by`: `ledger`, `addon`,
`both`). The Crafting page still calculates with the
cooldown ready. Known limits: a cast that is neither logged nor recorded is not known; a craft
written down late counts from the time in the log; sub-crafts through cooldown recipes (section
2, `cooldowns_ready`) follow the user's switch only.

Example continued with `s_cons` 615: `s_c` = min(615, 599) = 599, so `revenue_c` = 2,843.
Auction-house part of the cost = 1,700, 5% = 85, `cost_c` = 2,035. `cons_profit` = 808.
(`profit_total` 893 is under the default `MIN_PROFIT`, so this recipe is listed in the
recipe table but writes no opportunity; the return of 893 / 1,950 = 0.458 would pass.)

## 5. Views the UI needs

- **Recipe table** per house: recipe, profession (with the required skill, section 2b),
  product, cost, sells for, profit per craft, best quantity, total profit, sold per day,
  flags. Filters: profession, "I can craft" (`mine`: recipes a character is able to craft,
  section 2b), profitable only, minimum sold per day, search.
- **Recipe detail**: reagent table (source, unit cost, quantity, total; the make-or-buy
  comparison for craftable reagents), product chart link, the cost curve for 1 to
  `best_qty` crafts, and a shopping list (reagent, quantity, limit price = the highest
  book price used). Since 28 December 2026 the list is for the crafts the page recommends (the
  opportunity's own, cut to the cooldown as in the plan), else for `best_qty`, and its heading
  names the number.
- **Used in**: on an item page, the recipes that consume the item and those that make it.
- **Recipe item payback**: when an item of class Recipe named `<Prefix>: <recipe name>`
  (compared as in section 2b) is listed, show its lowest price and `price / profit_one` crafts to pay it back (rounded
  up; prefixes Recipe, Plans, Pattern, Schematic, Formula, Manual).

`craft_calc.details` (what the UI reads): `product` (item, sku, price `s`, `fv`, tier,
`sold_per_day`, units at `best_qty`), `reagents` (per reagent: source, quantity, cost,
unit cost = cost / quantity in whole copper, rounded half up: 1,700 for 15 units is 113,
1,705 for 2 is 853 (P15, h2-12: it was written as a float, 113.33333333333333); limit
price, `options` = cost per available source for the make-or-buy
comparison, sub-craft tree), `shopping` (leaf purchases merged per item and source),
`sale` (duration, `q`, days to sell, deposit), `curve` (`[k, cost, revenue, profit]` for
k = 1 up to the first failing step, at most 100 points), `stop` (why the walk ended:
`incomplete`, `market_share`, `unprofitable`, `no_added_profit`, `no_market`, `cooldown`,
`max_crafts`: the walk's safety bound of 1,000 crafts was reached with every craft still
adding profit), `flags`
(`no_market`, `incomplete`, `deposit_unknown`, `cooldown`, `shared_cooldown`,
`zero_qty_reagent`, `cap_below_one_craft`, `vendor_sold`), `today` (section 3a). With `best_qty` 0 the reagents and shopping list are those of one
craft.
