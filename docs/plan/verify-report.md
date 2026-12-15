# Verify report

Written by `fah verify` on 2026-12-15 12:04:02 UTC against `https://eu.api.blizzard.com`.
Re-run with `cd backend && uv run fah verify`. Do not edit by hand.

## 1. Ruleset index

`GET /data/wow/ruleset/index` -> HTTP 200

Top-level keys: `['_links', 'rulesets']`. Ruleset keys: `['id', 'key']`.

The index carries no names; they come from `/data/wow/ruleset/{id}`.

| id | name (from /ruleset/{id}) | status |
|---|---|---|
| 1 | PvP | UP |
| 15 | Roleplay PvP | UP |
| 3 | Roleplay | UP |
| 2 | Normal | UP |

## 2. House index

Top-level keys: `['_links', 'auctions']`; house keys: `['id', 'key', 'name']`.

| path | status | houses | ids and names |
|---|---|---|---|
| `/data/wow/ruleset/2/auctions/` | 200 | 15 | 110 Alliance Auction House, 111 Alliance Auction House, 112 Alliance Auction House, 113 Horde Auction House, 114 Horde Auction House, 115 Horde Auction House, 116 Blackwater Auction House, 117 Blackwater Auction House, 118 Blackwater Auction House, 119 Alliance Auction House, 120 Horde Auction House, 121 Blackwater Auction House, 123 Alliance Auction House, 124 Horde Auction House, 125 Blackwater Auction House |
| `/data/wow/ruleset/2/auctions/index` | 200 | 15 | 110 Alliance Auction House, 111 Alliance Auction House, 112 Alliance Auction House, 113 Horde Auction House, 114 Horde Auction House, 115 Horde Auction House, 116 Blackwater Auction House, 117 Blackwater Auction House, 118 Blackwater Auction House, 119 Alliance Auction House, 120 Horde Auction House, 121 Blackwater Auction House, 123 Alliance Auction House, 124 Horde Auction House, 125 Blackwater Auction House |
| `/data/wow/ruleset/2/auctions` | 404 | 0 |  |

## 3. Snapshots

| house | kind | status | rows | body (decoded) | on the wire | time | Last-Modified | top-level keys |
|---|---|---|---|---|---|---|---|---|
| 111 | auctions | 200 | 167303 | 17.13 MB | ? | 0.6 s | 2026-12-15 12:03:39 UTC | `['_links', 'auctions', 'commodities', 'id', 'name', 'ruleset']` |
| 111 | commodities | 200 | 118304 | 10.32 MB | ? | 0.3 s | 2026-12-15 12:03:39 UTC | `['_links', 'auctions']` |
| 114 | auctions | 200 | 159758 | 16.13 MB | ? | 0.6 s | 2026-12-15 12:03:38 UTC | `['_links', 'auctions', 'commodities', 'id', 'name', 'ruleset']` |
| 114 | commodities | 200 | 106713 | 9.31 MB | ? | 0.4 s | 2026-12-15 12:03:38 UTC | `['_links', 'auctions']` |
| 117 | auctions | 200 | 18076 | 1.76 MB | ? | 0.2 s | 2026-12-15 12:03:28 UTC | `['_links', 'auctions', 'commodities', 'id', 'name', 'ruleset']` |
| 117 | commodities | 200 | 23887 | 2.08 MB | ? | 0.2 s | 2026-12-15 12:03:28 UTC | `['_links', 'auctions']` |

Distinct Last-Modified values across streams: 3: 2026-12-15 12:03:28 UTC, 2026-12-15 12:03:38 UTC, 2026-12-15 12:03:39 UTC.

### If-Modified-Since

Same stream requested again with `If-Modified-Since` = its `Last-Modified`, and with one hour earlier.

| house | kind | IMS = Last-Modified | IMS = LM - 1 h | Last-Modified |
|---|---|---|---|---|
| 111 | auctions | 304 (0 B) | 200 (17.13 MB) | 2026-12-15 12:03:39 UTC |
| 111 | commodities | 304 (0 B) | 200 (10.32 MB) | 2026-12-15 12:03:39 UTC |
| 114 | auctions | 304 (0 B) | 200 (16.13 MB) | 2026-12-15 12:03:38 UTC |
| 114 | commodities | 304 (0 B) | 200 (9.31 MB) | 2026-12-15 12:03:38 UTC |
| 117 | auctions | 304 (0 B) | 200 (1.76 MB) | 2026-12-15 12:03:28 UTC |
| 117 | commodities | 304 (0 B) | 200 (2.08 MB) | 2026-12-15 12:03:28 UTC |

### Row shape

| house | kind | row keys (share of rows) | item keys (share of rows) | time_left | max quantity | rows with quantity != 1 | distinct items | auction ids unique |
|---|---|---|---|---|---|---|---|---|
| 111 | auctions | bid (0.4%), buyout (100.0%), id (100.0%), item (100.0%), quantity (100.0%), time_left (100.0%) | bonus_lists (31.1%), context (29.4%), id (100.0%), modifiers (20.4%) | SHORT 3.7%, MEDIUM 14.2%, LONG 67.4%, VERY_LONG 14.6% | 1 | 0 | 6037 | True |
| 111 | commodities | id (100.0%), item (100.0%), quantity (100.0%), time_left (100.0%), unit_price (100.0%) | id (100.0%) | SHORT 4.1%, MEDIUM 14.9%, LONG 66.3%, VERY_LONG 14.6% | 10000 | 80077 | 1427 | True |
| 114 | auctions | bid (1.0%), buyout (100.0%), id (100.0%), item (100.0%), quantity (100.0%), time_left (100.0%) | bonus_lists (26.6%), context (27.1%), id (100.0%), modifiers (19.7%) | SHORT 3.6%, MEDIUM 13.0%, LONG 68.0%, VERY_LONG 15.4% | 1 | 0 | 5908 | True |
| 114 | commodities | id (100.0%), item (100.0%), quantity (100.0%), time_left (100.0%), unit_price (100.0%) | id (100.0%) | SHORT 3.3%, MEDIUM 15.7%, LONG 66.2%, VERY_LONG 14.9% | 10000 | 73483 | 1412 | True |
| 117 | auctions | bid (0.2%), buyout (100.0%), id (100.0%), item (100.0%), quantity (100.0%), time_left (100.0%) | bonus_lists (17.7%), context (24.9%), id (100.0%), modifiers (14.9%) | SHORT 4.4%, MEDIUM 13.3%, LONG 67.1%, VERY_LONG 15.2% | 1 | 0 | 3604 | True |
| 117 | commodities | id (100.0%), item (100.0%), quantity (100.0%), time_left (100.0%), unit_price (100.0%) | id (100.0%) | SHORT 3.2%, MEDIUM 13.0%, LONG 67.9%, VERY_LONG 15.9% | 10000 | 15457 | 1198 | True |

### Items in both streams

| house | item ids in both | first 20 |
|---|---|---|
| 111 | 0 |  |
| 114 | 0 |  |
| 117 | 0 |  |

## 4. Ruleset id in the path

| ruleset id | house | status | rows | Last-Modified |
|---|---|---|---|---|
| 1 | 111 | 200 | 167303 | 2026-12-15 12:03:39 UTC |
| 2 | 111 | 200 | 167303 | 2026-12-15 12:03:39 UTC |

## 5. Static item endpoint

11 of 20 sampled item ids found.

| item id | status | name | sell_price | purchase_price |
|---|---|---|---|---|
| 2730 | 200 | Green Hills of Stranglethorn - Page 6 | 375 | 1500 |
| 3010 | 200 | Fine Sand | 101 | 405 |
| 4816 | 200 | Legionnaire's Leggings | 1503 | 7518 |
| 7537 | 404 |  |  |  |
| 10112 | 404 |  |  |  |
| 12809 | 200 | Guardian Stone | 10000 | 40000 |
| 13037 | 404 |  |  |  |
| 14131 | 404 |  |  |  |
| 14214 | 404 |  |  |  |
| 14368 | 200 | Mystic's Shoulder Pads | 346 | 1730 |
| 14754 | 404 |  |  |  |
| 14960 | 404 |  |  |  |
| 15248 | 404 |  |  |  |
| 18256 | 200 | Imbued Vial | 1500 | 30000 |
| 249866 | 200 | Royal Tea | 1 | 1 |
| 250368 | 200 | Recipe: Cleric's Elixir | 0 | 0 |
| 264101 | 200 | Craftsman's Writ: Big Voodoo Robe | 1 | 5 |
| 273131 | 200 | Bottled Screams | 5000 | 20000 |
| 279981 | 200 | Basic Campfire Kit | 0 | 5000 |
| 284262 | 404 |  |  |  |

Keys on found items (count of items): `_links` (11), `appearances` (2), `description` (3), `id` (11), `inventory_type` (11), `is_equippable` (11), `is_stackable` (11), `item_class` (11), `item_subclass` (11), `level` (11), `max_count` (11), `media` (11), `name` (11), `preview_item` (11), `purchase_price` (11), `purchase_quantity` (11), `quality` (11), `required_level` (11), `sell_price` (11)

## 6. Professions and recipes

`GET /data/wow/profession/index` -> HTTP 200

Index keys `['_links', 'professions']`; entry keys `['id', 'key', 'name']`.

| id | name |
|---|---|
| 197 | Tailoring |
| 185 | Cooking |
| 165 | Leatherworking |
| 393 | Skinning |
| 333 | Enchanting |
| 186 | Mining |
| 164 | Blacksmithing |
| 202 | Engineering |
| 356 | Fishing |
| 171 | Alchemy |
| 182 | Herbalism |
| 129 | First Aid |
| 2933 | Test Profession [DNT] |

Profession 164 Blacksmithing: keys `['_links', 'description', 'id', 'media', 'name', 'skill_tiers', 'type']`; skill tiers: 2938 Blacksmithing

Skill tier 2938: keys `['_links', 'categories', 'id', 'maximum_skill_level', 'minimum_skill_level', 'name']`, 33 categories, 507 recipes.

| recipe | name | keys | reagents | crafted_item |
|---|---|---|---|---|
| 1631 | Rough Sharpening Stone | `['_links', 'crafted_item', 'crafted_quantity', 'id', 'media', 'name', 'reagents']` | 1 | yes |
| 1636 | Coarse Sharpening Stone | `['_links', 'crafted_item', 'crafted_quantity', 'id', 'media', 'name', 'reagents']` | 1 | yes |
| 1644 | Heavy Sharpening Stone | `['_links', 'crafted_item', 'crafted_quantity', 'id', 'media', 'name', 'reagents']` | 1 | yes |

## 7. Fixtures written

`auctions_111.json`, `commodities_111.json`, `house_index.json`, `item_2730.json`, `item_3010.json`, `item_7537_404.json`, `profession_164.json`, `profession_index.json`, `recipe_1631.json`, `recipe_1636.json`, `recipe_1644.json`, `ruleset_index.json`, `skill_tier_164_2938.json`
