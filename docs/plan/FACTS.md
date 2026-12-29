# Facts about the game, the API and the data

Everything the design depends on, with how sure we are. Collected 2026-12-15.

Status tags:

- `MEASURED` — observed directly (during planning, or by `fah verify` in P01 on the date given;
  numbers in `docs/plan/verify-report.md`).
- `COMMUNITY` — measured and published by others; credible, not re-checked by us.
- `ASSUMED` — inferred. A named diagnostic or in-game check must confirm it before code
  relies on it. Update this file when it is confirmed or refuted.

Phase P01 re-measures every API fact with `fah verify` and updates this file.

## 1. The game

| Fact | Status |
|---|---|
| World of Warcraft: Forever launched 2026-11-04. Permanent level 1-60 game, separate from Classic and retail. First raids opened 2026-12-09. A Spring 2027 content update is announced. | COMMUNITY |
| No realms. A region has rulesets; each ruleset is a separate economy (no gold or item transfer between them). EU rulesets: Normal, PvP, RP, RP-PvP. Hardcore is planned. | COMMUNITY |
| Each ruleset has three auction houses: Alliance, Horde, Blackwater (neutral, cross-faction; auctioneers in Booty Bay, Gadgetzan, Everlook). All cities of a faction share one house. | COMMUNITY |
| Cut on a sale: 5% on Alliance and Horde houses, 15% on Blackwater, rounded down to the copper, taken only when the item sells. Confirmed on 63,704 recorded sales, and by the letters of 96 own sales (89 Alliance, 7 Blackwater). | COMMUNITY; own sales MEASURED 2026-12-29 (P18 C2) |
| Deposit: a share of (vendor sell price x quantity), rounded down, minimum 1 copper. Faction houses: 5%, 20% or 60%. Blackwater: 25%, 100% or 300%. Returned on sale (pro rata on partial sale), lost on expiry or cancel. Confirmed on 61,048 postings. | COMMUNITY |
| The sell tab offers exactly three auction lengths: 2 h, 8 h and 24 h. | MEASURED 2026-12-15 (in-game check C2, user) |
| Item quality in Forever is 0-5 (Poor to Legendary); Artifact (6) and Heirloom (7) are retail-only and no Forever item has them. | MEASURED 2026-12-16 (`item` table on the VPS: 0: 691, 1: 2,092, 2: 3,969, 3: 986, 4: 145; no 5, 6 or 7 yet) |
| No vendor takes Blinding Powder (item 5530), although Blizzard's data and Wowhead give it a sell price (Wowhead: 1s 25c). Switched off in the game after a bug and not back yet. Whether its auction deposit still follows that price: unknown. | MEASURED in the game by the user, told 2026-12-24 |
| The three deposit rates belong to auction lengths 2 h, 8 h and 24 h, in that order. | MEASURED 2026-12-16 (in-game check C2, user): Dragonbreath Chili, vendor price 3s, Alliance house: 2 h 15c (5%), 8 h 60c (20%), 24 h 1s 80c (60%) |
| Sale proceeds arrive by mail after about an hour. | COMMUNITY |
| Vendors sell Spinefin Halibut (several databases for Forever name fish vendors), Thunder Ale (one, 50c at innkeepers, which says its data is from Classic) and Cherry Grog (one). Not checked in game. Flash Powder: nothing found for Forever, so it is not listed as a vendor good. To settle it: look at a reagent vendor. | COMMUNITY (web search 2026-12-24; section 7) |
| On Blackwater players buy goods above the price at which vendors sell them. Hardly anything cheaper is listed there. On Alliance and Horde something cheaper nearly always is, and it sells first, so it rarely happens there. Why the buyers do not go to a vendor is not known. | MEASURED 2026-12-26 (dev dataset, 2026-12-15 to 2026-12-23, 192 snapshots; counted are the units by which a listing shrank between two snapshots, so partly bought). Two goods, Rune Thread at 50s and Crystal Vial at 5s by the API's list prices; that vendors sell both without limit is not checked in game. Blackwater: 642 Rune Thread in 92 snapshots, all at 50s or more, median 61s 16c; 3,044 Crystal Vials in 100 snapshots, all at 5s 55c or more, median 6s 95c; each had a listing under the vendor's price in 1 of the 192 snapshots. At the vendor's price or more on Alliance: 37 of 44,798 units (medians 43s 30c and 4s 63c), on Horde 1,680 of 40,167, all of them when no older listing below that price was left |
| Transmutes: Arcanite, Legionite (47 h) and the eight essence transmutes (23 h) share one cooldown; Iron to Gold and Mithril to Truesilver (1 h) are not part of it and each have their own. Guides contradict each other on the first half, and it may change with a patch. | Arcanite and the essence transmutes: MEASURED in the game by the user, told 2026-12-29. The rest: COMMUNITY (the user, 2026-12-24, from a search summary of player reports; the hourly ones also in section 7) |
| A transmute blocks the others of its group for its **own** length: after an essence transmute (23 h) Arcanite is ready in 23 hours, not 47. The code counts this way (spec 08 section 4). | MEASURED in the game by the user, told 2026-12-29 (check C14) |
| Every character has cooldowns of their own: two alchemists can each make an Arcanite on the same day. The code counts one cast per able character. | MEASURED in the game by the user, told 2026-12-29 (check C14) |
| Stackable goods are "commodities": listed with a unit price, bought by quantity. The buy window defaults to the cheapest price; a buyer may pick a higher price, but the purchase still fills from the cheapest units up to that price (all 20c units go before any 21c unit). So commodities are bought cheapest first. Other items are listed one per auction. | MEASURED 2026-12-15 (in-game check C1, user); diagnostic D2 confirms on data |
| Among commodity listings at the same unit price, the most recently posted sell first. | MEASURED 2026-12-15 (in-game check C4, user). Holds on the dev dataset (P15): of 2,196 partial fills with another listing of the sku at the same price left afterwards, 0 left a newer one whole, 489 an older one. **Not without exception on the VPS** (2026-12-18, 79 transitions a stream, pipeline version 4, `scripts/p15-checks.sql` check 7): 270 of 62,496 such fills left a newer one whole (0.43%; 111: 137 of 26,839, 114: 97 of 25,423, 117: 36 of 10,234). **Where the exceptions fall** (2026-12-19, check 10, 279 transitions of the three houses: 407 of 73,334 such fills, 0.55%): not evenly. 193 of the 407 are in ten snapshots: eight on Wednesday 2026-12-16 from 05:02 to 08:02 UTC, the hours after the weekly maintenance (45 of 352 fills in the first, 12.8%; the three snapshots that ended a pause over 135 minutes, which can only be that morning's 179-minute maintenance pause, had none), and two at 2026-12-19 00:02 UTC. By realm hour: 06 to 09 215 of 10,490 (2.05%), 01 to 03 83 of 9,188 (0.90%), 16 to 00 19 of 30,308 (0.06%). All 407 lie between snapshots at most 75 minutes apart; 0 of 1,391 in the six transitions across a longer pause. **They follow a pause of the snapshots** (2026-12-23, check 11, 573 transitions of the three houses, 152,080 such fills, 703 exceptions): in the 12 hours after a pause over 75 minutes 666 of 25,726 (2.59%), in all other snapshots 37 of 126,354 (0.03%). All three pauses so far show the same shape (the snapshot that ends the pause none, the next one the most, then falling for hours): 2026-12-16 (179 minutes, weekly reset) 10.7%, 8.0%, 3.9%, 3.7%, then 1.9% to 0.8% in hours 5 to 8; 2026-12-18 23:02 UTC (120 minutes) 4.3%, 2.9%, 1.8%, 1.1%; 2026-12-23 (132 minutes, weekly reset) 11.5%, 7.2%, 5.3%, 3.8%, 3.3%, down to 1.5% in hour 8. The reset of 2026-12-23 was predicted to repeat the shape before it happened. So the fact holds except in the hours after a pause. The reason (listings posted before a restart lose their order and disappear within the longest duration, 24 hours) fits the shape but is an inference; that a buyer's own listing is skipped can explain at most the 0.03%. The sales rule built on this fact (spec 04 section 4, rule c) is kept (user, 2026-12-19, Q18) |
| Roughly 4 in 10 auctions sell; Trade Goods sell best, Recipes worst. EU trade peaks around 22:00 UTC. | COMMUNITY |
| EU weekly reset (raid lockouts) is Wednesday 05:00 CET (04:00 UTC in winter). Auction addons work: the user runs TSM. | MEASURED 2026-12-15 (in-game check C5, user) |

## 2. Blizzard API

Blizzard does not document the Forever endpoints. They were mapped by the community and
have changed before. Treat schema drift as a normal event (see spec 01, "Drift").

| Fact | Status |
|---|---|
| API host `https://eu.api.blizzard.com`. Without a token every path answers 404; with a bad token 401. | MEASURED |
| Token: `POST https://oauth.battle.net/token`, HTTP basic auth with client id and secret, body `grant_type=client_credentials`. Bad credentials answer 401. Response keys `access_token`, `token_type`, `expires_in`, `sub`; `expires_in` is 86,399 s (24 h). | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Both hosts are reachable from Claude cloud sessions. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Namespaces: `dynamic-forever-eu` (auctions, rulesets) and `static-forever-eu` (items, professions, recipes) work. `profile-forever-eu` is not used and was not tested. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| `GET /data/wow/ruleset/index` lists rulesets by `id` and `key` only, no names. EU ids 1, 2, 3, 15. Names from `GET /data/wow/ruleset/{id}` (plain string, plus `status.type` `UP`): 1 PvP, 2 Normal, 3 Roleplay, 15 Roleplay PvP. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| `GET /data/wow/ruleset/{id}/auctions/` and `/auctions/index` both answer 200 with the same 15 houses (110 to 121, 123 to 125, each named "Alliance/Horde/Blackwater Auction House"); `/auctions` without the slash answers 404. The ruleset id in the path filters nothing: ids 1 and 2 return the same rows and `Last-Modified` for house 111. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| `GET /data/wow/ruleset/{id}/auctions/{house}` returns every non-commodity auction of the house. Top-level keys `_links`, `auctions`, `commodities` (a link), `id` (the house), `name` (all locales), `ruleset`. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| `GET /data/wow/ruleset/{id}/auctions/{house}/commodities` returns every commodity auction. Top-level keys `_links`, `auctions`. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Auction row: `{"id", "item": {"id", "bonus_lists"?, "modifiers"?, "context"?}, "buyout", "bid"?, "quantity", "time_left"}`. `quantity` is always 1 (0 exceptions in 345,000 rows), so `buyout` is a unit price. `buyout` was on 100% of rows; `bid` on 0.2% to 1%. On `item`: `bonus_lists` 18% to 31%, `modifiers` 15% to 20%, `context` 25% to 29%. Auction ids are unique within a snapshot. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Commodity row: exactly `{"id", "item": {"id"}, "quantity", "unit_price", "time_left"}`. Largest `quantity` on one row: 10,000 (in all three houses, probably a cap). No item id appeared in both streams of a house. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| `time_left` is one of `SHORT`, `MEDIUM`, `LONG`, `VERY_LONG`; no other value seen. Share across the six streams: SHORT 3% to 4%, MEDIUM 13% to 16%, LONG 66% to 68%, VERY_LONG 15% to 16%. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Bucket meaning: SHORT under 30 min, MEDIUM 30 min to 2 h, LONG 2 h to 12 h, VERY_LONG over 12 h. | MEASURED 2026-12-18 (diagnostic D1 on the VPS, 2.96 days, six streams: 0 of 8,615,501 new auctions without a feasible duration, none first seen `SHORT`; 96% of expired auctions lived to within two hours of 2, 8 or 24 h) |
| An auction keeps its `id` for its whole life and its price never changes. A commodity auction whose quantity drops was partly bought. | COMMUNITY |
| An auctions response can hold the same auction `id` twice. VPS archive 2026-12-15 to 2026-12-18: 5 of 231 house-auction snapshots, one id each, never the same id in the next snapshot; 0 of 231 commodity snapshots. All five auctions carry a `bid`. Four pairs are identical in every field read; one differs in `bid` only (440 and 540, no buyout). Reading (not measured): the auction is written twice when a bid arrives while Blizzard builds the snapshot. The 12-hour dev dataset has none. | MEASURED 2026-12-18 (P15, scan of the normalized archive on the VPS, output pasted by the user) |
| There is no seller name in the data (no such key on any row). | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Snapshots are rebuilt once an hour per house, all houses within seconds of each other: on 2026-12-15 at 11:03:28-38, 12:03:28-39, 13:03:28-40, 14:03:29-43 and 15:03:29-44 UTC (117 first, 111 or 114 last). Both streams of a house carry the same `Last-Modified`. Polling all six streams every 20 s from 13:51 to 15:51 UTC saw no change between the hourly rebuilds, and each new snapshot was downloadable 2 to 25 s after its `Last-Modified`. The minute within the hour has also been seen at :19 (2026-11-14), so it is not fixed; diagnostic D4 tracks it. | COMMUNITY (:19), MEASURED 2026-12-15 (P01 `verify-report.md`; P02 20-s poll) |
| Weekly maintenance pauses the rebuilds. On Wednesday 2026-12-16 the last snapshot before the gap was 01:03 UTC and the next 04:02 UTC in all six streams (02:03 and 03:03 never published; the worker polled throughout and got 304). Blizzard's maintenance page listed WoW Forever EU 16/12/2026 03:00 to 04:00 (time zone not shown on the page), so the gap was about one hour longer than the announced window. After the gap the minute moved from :03-:04 to :02:30. The pair of snapshots around a gap spans 3 h, not 1 h. | MEASURED 2026-12-16 (VPS `snapshot` and `job_run` tables) |
| `Last-Modified` gives the snapshot time. `If-Modified-Since` equal to it answers 304 with an empty body; one hour earlier answers 200 with the full body. (`Cache-Control: max-age=86400` on the response is misleading: community, not re-checked.) | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Size (decoded JSON, 12:03 snapshot): house 111 167,303 auctions in 17.1 MB plus 118,304 commodity rows in 10.3 MB; 114 159,758 in 16.1 MB plus 106,713 in 9.3 MB; 117 18,076 in 1.8 MB plus 23,887 in 2.1 MB. Each download took under 1 s from a cloud session. The response has no `Content-Length`, so the compressed size was not measured. | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Rate limit: 36,000 requests per hour and 100 per second per client. | COMMUNITY (general Battle.net limit) |
| Static item endpoint `GET /data/wow/item/{id}` found 10 of 20 and 11 of 20 item ids in two samples from house 111 (old and new Forever ids missing alike); a miss is 404 with an empty body. Keys on every found item: `id`, `name`, `quality`, `level`, `required_level`, `item_class`, `item_subclass`, `inventory_type`, `purchase_price`, `purchase_quantity`, `sell_price`, `is_stackable`, `is_equippable`, `max_count`, `media`, `preview_item`; sometimes `description`, `appearances`. `purchase_price` is present on every item whether or not a vendor sells it (community). | MEASURED 2026-12-15 (P01, `verify-report.md`) |
| Profession data: `/data/wow/profession/index` (12 professions plus `2933 Test Profession [DNT]`), `/profession/{id}`, `/profession/{id}/skill-tier/{tier}`, `/data/wow/recipe/{id}` all answer. Blacksmithing (164) has one skill tier, 2938, with 33 categories and 507 recipes. Recipes carry `reagents`, `crafted_item`, `crafted_quantity`. Coverage across all Forever recipes is unknown. | MEASURED 2026-12-15 (P01, `verify-report.md`); P09 measures coverage |
| A recipe item's `preview_item.requirements.skill` is `{profession {key, name, id}, level, display_string}`: Pattern: Mooncloth (14526) has profession 197 Tailoring, level 230, "Requires Tailoring (230)". Recipe documents have no skill. `GET /data/wow/search/item?item_class.id=9&_pageSize=1000&orderby=id` answers with `pageCount` 1 and `resultCountCapped` true and its results lack `preview_item`; paging by `id=(last,]` lists all 1,972 class-9 items (names `Pattern:` 831, `Plans:` 377, `Recipe:` 249, `Schematic:` 169, `Formula:` 169, others). | MEASURED 2026-12-16 (P09; fixtures `item_14526.json`, `search_item_class9.json`) |
| Gear with a random suffix carries it as one bonus id, e.g. `"bonus_lists": [12722]`. | COMMUNITY |

## 3. Auction houses

| House | Faction | Ruleset | Status |
|---|---|---|---|
| 110 / 113 / 116 | Alliance / Horde / Blackwater | PvP | faction MEASURED (house names); ruleset COMMUNITY |
| **111 / 114 / 117** | **Alliance / Horde / Blackwater** | **Normal** | faction MEASURED (house names, 2026-12-15); Alliance house of the user's Normal realm MEASURED by in-game check C3 (2026-12-15); 114/117 follow by the triple pattern |
| 112 / 115 / 118 | — | unused (empty) | MEASURED (empty on 2026-12-15) |
| 119 / 120 / 121 | Alliance / Horde / Blackwater | RP (reported) | faction MEASURED; ruleset COMMUNITY |
| 123 / 124 / 125 | Alliance / Horde / Blackwater | RP-PvP (reported) | faction MEASURED; ruleset COMMUNITY |

The tool collects **111, 114 and 117**. On 2026-12-15 houses 111 and 114 each had about
7,300 to 7,500 distinct items listed and house 117 about 4,700 (P01 measured 7,464, 7,320
and 4,802 at 12:03 UTC). The API names each house only by faction; nothing in it links a
house to a ruleset, so C3 stays the check for the mapping.

C3 result (2026-12-15, about 16:15 UTC (17:15 Berlin), the user's Alliance AH on the Normal realm, against
the 16:03 snapshot of every Alliance house; copper per unit):

| Item | In game | 110 | **111** | 119 | 123 |
|---|---|---|---|---|---|
| Linen Cloth 2589 | 19 | 18 | **10** (32 units) | 27 | 28 |
| Wool Cloth 2592 | 123 | 144 | **127** | 154 | 178 |
| Copper Ore 2770 | 124 | 188 | **133** | 70 | 112 |

Only 111 is close on all three. The 32 Linen units at 10c were likely bought in the 12
minutes between the snapshot and the check, and in-game Wool and Copper being a little
lower fits fresh undercuts.

Repeated right after the 17:03 UTC snapshot (with fast polling on the VPS): in game Linen
22, Wool 120, Copper 140; house 111 at 17:03:52 had exactly 22, 120 and 140 (114: 17, 188,
189; 117: 53, 310, 202). C3 passed.

## 4. Wowhead (item metadata fallback)

| Fact | Status |
|---|---|
| `GET https://nether.wowhead.com/forever/tooltip/item/{id}` returns JSON `{"name", "quality" (0-5), "icon", "tooltip" (HTML), "spells"}` with HTTP 200 and CORS open. Checked for ids 248821, 3041, 13468. | MEASURED |
| The tooltip HTML holds the vendor sell price in `<div class="whtt-sellprice">` as `moneygold`, `moneysilver`, `moneycopper` spans, and `Max Stack: N` in `whtt-maxstack`. Item 3041 reads 37s 69c, matching Blizzard's 3,769 copper. | MEASURED |
| Icon images: `https://wow.zamimg.com/images/wow/icons/medium/{icon}.jpg` (HTTP 200). | MEASURED |
| `www.wowhead.com` pages are blocked for scripts (403). Only the tooltip host is used. | MEASURED |
| The tooltip applies bonus ids with `?bonus=ID[:ID]`; the bold title then carries the suffix ("Watcher's Boots of Frost Protection" for `14176?bonus=12742`) while `name` stays the base name. The same bonus gives the same suffix on different items (12742 on 6560, 6564, 14176; 12735 "of Healing" on 6563, 7408). `?rand=` and `?bonusIds=` do nothing. | MEASURED 2026-12-15 (P03) |
| A tooltip shows the sell price only, never the vendor buy price. A recipe's tooltip carries a second `whtt-sellprice` div (the crafted item's) after its own. | MEASURED 2026-12-15 (P03) |
| Wowhead Forever spell tooltips (`/forever/tooltip/spell/{id}`) carry the cooldown and the reagents with counts. Blizzard recipe ids are not spell ids; a recipe item's tooltip links its spell. Forever cooldowns differ from Classic: Transmute: Iron to Gold and Mithril to Truesilver 1 hour, elemental transmutes 23 hours, Arcanite and Legionite 47 hours, Elemental Fire 10 minutes, Mooncloth 95 hours. The item pages on www.wowhead.com cannot be read for "Sold by" data from the session (the HTML fetch drops the listview), so vendor supply cannot be checked there. | MEASURED 2026-12-16 (P09) |
| Unknown ids answer HTTP 404 with `{"error": "Entity not found"}` (or `"ID is out of range"`). | MEASURED 2026-12-15 (P03) |
| Blizzard: `GET /data/wow/media/item/{id}` gives the icon as `render.worldofwarcraft.com/forever-eu/icons/56/{file_data_id}.jpg` (no icon name). `GET /data/wow/search/item?name.en_US=...` works on `static-forever` (fuzzy match, pages of up to 100, documents include prices). The item document has no stack size. `purchase_price` is for a bundle of `purchase_quantity` (Empty Vial 20 for 5); per unit it is about 4x `sell_price` on all 31 vendor entries, and `sell_price` equals Wowhead's on the ten checked. | MEASURED 2026-12-15 (P03) |

## 4b. The game client, seen by an addon (P18)

Collected 2026-12-24 for the addon (specs 12 and 13). On 2026-12-29 the first file of the addon
from the running game (four days, 1,607 records, three characters) settled most rows; what is
open names its check of section 5. `MEASURED (P18 C2)` means that file. One more status tag is used:

- `CLIENT` — read in Blizzard's own interface code for Forever, build 1.60.1.71619
  (mirror <https://github.com/Gethe/wow-ui-source>, branch `forever`). True for the code,
  not seen running.

`COMMUNITY` means here: measured in the running game by the author of an addon for Forever,
mostly <https://github.com/matejkadlec/forever-addons> (`docs/forever-api-notes.md`), and
<https://github.com/jlnunezfv/auction-forever>, <https://github.com/velibkolay/CraftWise>,
<https://github.com/jkc-be/goldbook>, <https://github.com/mooreatv/AuctionDB>,
<https://github.com/dookers-code/midas> (A12), <https://github.com/ericosg/wow-forever-addons>
(A7, A9, A20), <https://github.com/chsko/better-ah> (A22), <https://github.com/Tuhis/scry> (A18),
<https://github.com/TylerHampton/aux-forever> (A12, A24; `docs/tsm-research-4.15.md`,
`docs/forever-auction-house.md`).

| # | Fact | Status |
|---|---|---|
| A1 | The client is 1.60.1, interface number 16001; the test realm runs 1.60.2, number 16002. The auction house is the modern `C_AuctionHouse`. Addons may use hooks (`hooksecurefunc`), events and saved variables. | CLIENT; numbers COMMUNITY |
| A2 | Seven auction functions answer an addon only inside the player's own click or key press: `StartCommoditiesPurchase`, `PlaceBid`, `PostItem`, `PostCommodity`, `ConfirmPostItem`, `ConfirmPostCommodity`, `CancelAuction`. Watching them with a hook is allowed. That the hook also sees calls of other addons is ASSUMED (check C8): a copy of the function made before our hook escapes it. Reading is free, and so is asking for the own auctions (`QueryOwnedAuctions`). | CLIENT; COMMUNITY for the click |
| A3 | Buying a commodity: `StartCommoditiesPurchase(item, quantity)`, the server's quote `COMMODITY_PRICE_UPDATED(unit, total)`, `ConfirmCommoditiesPurchase(item, quantity)`, then `COMMODITY_PURCHASE_SUCCEEDED` (no content) or `COMMODITY_PURCHASE_FAILED`. The quoted unit price is the total divided by the units, rounded down; **the total is what is paid** (1,441 of 1,465 purchases matched one letter in units and total). From start to success 1.1 s in the middle and 4.2 s at most, when an addon confirms at once. A purchase started later takes the place of the one that waits. `COMMODITY_PURCHASED` and `ITEM_PURCHASED` are documented and never came in 30 purchases. A commodity purchase also sends `AUCTION_HOUSE_PURCHASE_COMPLETED` with the id 0; that `AUCTION_CANCELED` comes with the id 0 too is ASSUMED. In our file the totals of 13 purchases equal their letters; success came 0 to 3 s after the click. | CLIENT for the calls, COMMUNITY for the rest; totals MEASURED 2026-12-29 (P18 C2) |
| A4 | Buying one auction of a single item: `PlaceBid(auction id, amount)`; `AUCTION_HOUSE_PURCHASE_COMPLETED(auction id)` says it was bought. An amount below the buyout is a bid. 4 of 18 calls vanished without an answer and without cost. | CLIENT; COMMUNITY for the 4 of 18 |
| A5 | Posting: `PostCommodity(place in the bag, duration, quantity, unit price)` makes one auction; `PostItem(place, duration, quantity, bid, buyout)` makes one auction per unit, prices per unit. Duration 1, 2, 3 = 2, 8, 24 h. Some posts ask first (`AUCTION_HOUSE_POST_WARNING`) and are repeated with `ConfirmPost...`: still one post. The warning says that the auction would still be up at the weekly maintenance, is then returned early and loses its deposit. `AUCTION_HOUSE_AUCTION_CREATED(auction id)` follows for each auction; it comes once per auction of a post of several units (one post of 2 pieces: 2 ids). The event names only the id, not the post it belongs to, so quick posts can be mixed up. Closing the sell window breaks a series off. The event still comes when the player closes the window right after the click (one case). A `post_ok` never held more than the id (145 of 145): the client does not know the new auction yet, so no price of it is ever compared. | CLIENT; COMMUNITY; ids MEASURED 2026-12-29 (P18 C2) |
| A6 | Deposits on the faction houses fit spec 05 section 3 (5, 20, 60% of the vendor price, rounded down, at least 1 copper) on 1,732 posts with the gold really paid. **Goods that do not stack: every auction is rounded on its own**, so n auctions cost n times the deposit of one. Vendor price 413, 9 pieces, 8 h: 738 paid, not 743; vendor price 1, 7 pieces: 7, not 1. A minimum of 1 silver per post existed until 2026-11-18. Our own 141 posts of 2 h on Alliance fit too: 6 of them only when rounded down, 7 are the minimum of 1 copper. Blackwater: in neither sample (rates in section 1, check C10). | COMMUNITY; 2 h MEASURED 2026-12-29 (P18 C2) |
| A7 | `AUCTION_CANCELED(auction id)` also comes when an auction sells, when a part of it sells, or when it expires (832 of 983). Alone it does not mean "cancelled". **When the player cancels an auction, it comes with the number of the house (111) instead of the auction's id**, and so does the notification of A8, kind 1 (one case). A sale and an expiry name the auction. So the answer to a cancellation is known by the click before it. | COMMUNITY; the cancellation MEASURED 2026-12-29 (P18 C2) |
| A8 | `AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION(kind, text, auction id)` reports a sale (kind 4) or an expiry (5), with the id in 847 of 847 cases, without units or money. It can come late (one came a second after a /reload, for an auction sold before). It also reaches a player who is not at the auction house (23 sales and 14 expiries). Kind 1 is a cancellation [A7], kind 2 an auction that the player bought. It comes just before `AUCTION_CANCELED`. Some sales are never told: 12 of 145 auctions, most of them because the player was offline, about three while online. | CLIENT; COMMUNITY; MEASURED 2026-12-29 (P18 C2) |
| A9 | The list of own auctions: a running commodity auction shows the price of one unit and the units left; a sold row shows the total of that sale, one row per sale with the same auction id, and `timeLeftSeconds` until its money, which is there 3,600 s after the sale (within a second; the list can be two minutes old, and then the time is wrong by as much). No deposit in it. Buyout and highest bid are two fields, and either can be missing; the bid was missing in all 269 rows of our file (nobody had bid). Blizzard's window asks for the list only on its Auctions tab. Read while the window closes, it is empty: an empty list never means "nothing is up". | CLIENT; COMMUNITY; MEASURED 2026-12-29 (P18 C2) |
| A10 | **The auction id in the game is the API's `id`.** Of our 141 auctions of 2 h, 28 were in a snapshot after their post, all with the same item, price and units (4 with fewer units, partly sold), none with other goods. The rest was over too soon: by the game's notices 25 were still up at the next snapshot and 106 were not; of 10 the end is not known. One project found 200 of 323 ids of own posts in the API with the same item, suffix, quantity, price and time; 6 differed in quantity only, 117 were never in an hourly snapshot, none was in two houses. | MEASURED 2026-12-29 (P18 C2, `fah addon-check`); COMMUNITY |
| A11 | Auction letters: `GetInboxInvoiceInfo(i)` gives type (`seller`, `buyer`, `seller_temp_invoice` = not paid out yet), item name, other player, `bid` (the **total**), `buyout` (on commodities the number of units), deposit returned, `consignment` (= the cut) and as 11th value the units (if that is 0 or missing, the units inside the letter count). Money received = bid + deposit - cut. It can be read without opening the letter. The other player's name comes late or never. All 117 letters of our file fit. None was a `seller_temp_invoice`, although the mailbox was opened within the hour after 55 sales: for goods that stack the game does not seem to send it. | CLIENT; COMMUNITY; MEASURED 2026-12-29 (P18 C2) |
| A12 | A sale letter has no item id, link or auction id, only the item's name in the client's language, with the suffix. **Its sender is the auction house by name** ("Alliance Auction House" and "Blackwater Auction House" seen, 143 of 143 letters; Horde and German text unknown, check C13). `canReply` is false for a letter of the auction house, also for one without an invoice. Letters of expired, cancelled and bought auctions carry the item itself; one stack can come in several slots (24 = 10 + 10 + 4). **The subject of a returned stack ends with its units** ("Auction expired: Linen Cloth (20)"; the client's text is `AUCTION_MAIL_ITEM_STACK`). | CLIENT; COMMUNITY; sender and `canReply` MEASURED 2026-12-29 (P18 C2) |
| A13 | Times: a letter lives 30 days and tells the days left as a fraction. An expiry letter is dated at the auction's end (within 5 s in our file), a purchase letter in the second of the purchase. The money of a sale takes 3,600 s. **The letter of goods that stack is written when the player opens the mailbox**, for all that is paid out by then, and has that time: 95 of 95 had exactly 30 days left, up to 19 hours after the sale. (Others had measured "about an hour after the sale", some much later: they opened the mailbox then.) **The letter of goods that do not stack has the time of the sale** (one case). Some sale letters never come (Blizzard knows it). Open (check C7): whether a letter that is left in the box grows when more units sell. | MEASURED 2026-12-29 (P18 C2); the rest COMMUNITY |
| A14 | Letters and auctions are many to many: one sale letter can hold several auctions, one auction can sell in several letters, and a purchase of more than 16 stacks comes in several letters of the same second (340 = 4 x 80 + 20). A sale letter holds all units of one item, price and house that were paid out (55 = 11 x 5, 12 = 5 + 5 + 2). | COMMUNITY; MEASURED 2026-12-29 (P18 C2) |
| A15 | Known bug: the letter of a returned auction can carry the text of another one ("Auction won: other item"). The item inside is right. | COMMUNITY (Blizzard forum threads 2415051, 2429779) |
| A16 | The auction window does not name the house; the sender of its letters does [A12]. Hints at the window: the map (1434 Stranglethorn, 1446 Tanaris, 1452 Winterspring hold the neutral auctioneers), the auctioneer's number (neutral 15677, 9858, 15681, 8661; Alliance 8670, 8669) and its faction. What a neutral auctioneer's faction reads as: unknown (check C10). | CLIENT; numbers COMMUNITY |
| A17 | An item link holds the bonus ids: field 13 (the item id is field 1) is their number, the ids follow. That they are the numbers of the API's `bonus_lists` is ASSUMED, strongly supported (check C6; none of our auctions that a snapshot had was of goods with bonus ids). 3524 marks a preview link and is dropped. `itemSuffix` of an `ItemKey` is another number and cannot be converted. | COMMUNITY |
| A18 | Crafting: `TRADE_SKILL_CRAFT_BEGIN(recipe spell id)`, `UNIT_SPELLCAST_SUCCEEDED` for each finished craft, `TRADE_SKILL_ITEM_CRAFTED_RESULT` with item, link and units (without the recipe), and whether it was an enchantment (`isEnchant`) or the reward of a first craft (`firstCraftReward`). The recipe's schematic names the product and the reagents. The finished cast comes before the result, in the same second (4 of 4); the import takes either order. Putting a poison or an oil on a weapon sends a result with `isEnchant` and no cast (40 of 44); it is no craft. That `GetRecipeInfo(spell).skillLineAbilityID` is Blizzard's API recipe id is ASSUMED (one recipe compared: spell 7421 = recipe 4291). Check C11. | CLIENT; COMMUNITY; order MEASURED 2026-12-29 (P18 C2) |
| A19 | **The sell price in the game's item data is wrong for some items**: 2865 says 962 copper, vendors pay 577; 4390 says 500, they pay 125. For 7734 Blizzard's item API says 15,495, they pay 12,002. Wowhead's Forever tooltip has the paid price in all three cases (looked up 2026-12-24). Which price the deposit follows: unknown. Of 12 items sold to merchants while the addon was watching, all prices equal our item data. | COMMUNITY; the 12 MEASURED 2026-12-29 (P18 C2) |
| A20 | When the player quits, bags can read empty and gold 0 at the last event (`PLAYER_LOGOUT`); after /reload they are right. | COMMUNITY |
| A21 | Saved variables: `World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables/<Addon>.lua`, one file per game account, written at /reload, logout and exit, not in a crash. A file with 262,143 or more different values cannot be loaded and is then lost. Numbers are written with 16 digits, so a fraction can come back changed in the last one. An addon cannot write to the clipboard; the player can copy from a text box (16,384 characters tried). | COMMUNITY |
| A22 | The realm name is empty since 2026-11-20. The ruleset shows in `C_GameRules.IsGameRuleActive` (`Enum.GameRule.PvPRuleset`, `RPRuleset`, `HardcoreRuleset`; none on = Normal) and `GetCurrentGameModeRecordID()` (15 Normal, 14 PvP; the client's own numbers, not the ruleset ids of the API in section 2). A character's GUID is stable and readable. Our file: region EU, mode 15, none of the three on. | COMMUNITY; MEASURED 2026-12-29 (P18 C2) |
| A23 | The client can hide values from addons ("secret" values, for example a unit's GUID). A hidden value must not be compared or stored; `issecretvalue` tells. | CLIENT |
| A24 | TradeSkillMaster 4.15 runs on Forever and keeps sales and purchases in `TradeSkillMasterDB` (`r@Normal@internalData@csvSales`, `csvBuys`): item, units, price per unit (**sales: after the cut**), time (Unix, arrival of the letter), kind. No house, cut, deposit or craft; postings only as hints for 33 days (`auctionSaleHints`). Rows exist only for letters TSM saw being taken; equal rows within five minutes are merged. Columns: `itemString,stackSize,quantity,price,otherPlayer,player,time,source`; `quantity` is the total; items read `i:2589`, with a suffix `i:15110::1:12718`. | COMMUNITY |
| A25 | Blizzard's mailbox shows up to 100 letters and asks for a new list while more are waiting; some addon authors saw lists of 50. So a letter can be hidden behind newer ones. The days left go on with the clock while the mailbox is open, and a click on a letter does not lower them (tried by the user on 2026-12-26; other sources disagree, and the addon's rules are right in both cases). Whether the list survives a /reload, and whether its texts then load again: unknown (check C12). After the close the list reads empty, perhaps already when `MAIL_CLOSED` comes (seen by an addon author). `MAIL_INBOX_UPDATE` is documented as unique, so one can stand for two changes of the same moment. In the old game a letter had three days left once it was read, until patch 2.1.3; here it keeps its days [the same trial]. | CLIENT; COMMUNITY; days left MEASURED 2026-12-26 (P18) |
| A26 | The buyback list of a merchant holds the last 12 sales, the newest last, with item, units and the gold really paid, and stays from merchant to merchant; any place can be bought back. "Sell all junk" does not enter it. Right after the window opens it can read short, empty, or without link and price. | CLIENT; COMMUNITY |
| A27 | TSM's Shopping box takes `i:<item>/<limit>/x<units>`, entries joined with `;`. One price is the highest price of one unit, inclusive. An empty or unreadable entry refuses the whole text. Read in version 4.14.68; Forever runs 4.15. | ASSUMED (check C8) |
| A28 | `C_EncodingUtil.CompressString(text, Enum.CompressionMethod.Zlib)` compresses with zlib; without the second value it is raw Deflate. `C_EncodingUtil.EncodeBase64(text)` writes standard Base64. Both may return nothing. The server read all parts of our file. | CLIENT; MEASURED 2026-12-29 (P18 C2) |
| A29 | Cancelling an own auction can cost gold: `C_AuctionHouse.GetCancelCost(auction id)` names it, and Blizzard's window shows it before the player agrees. When it is more than 0 the code does not say. That it is a share of the bid, as in older versions of the game, is ASSUMED; 0 while nobody has bid was seen (one case). | CLIENT; MEASURED 2026-12-29 (P18 C2) |

## 5. In-game checks for the user (about ten minutes, once)

These settle the `ASSUMED` rows. P02 asks for C3; P04 asks for C1, C2, C4, C5.

- **C1 Commodity buying.** Buy a stackable item (for example 3 Linen Cloth). Does the
  window ask only for a quantity and show a total, taking the cheapest units
  automatically? Or do you pick a specific auction?
- **C2 Durations and deposits.** Open the sell tab with an item a vendor buys for a known
  price. Which durations are offered, and what deposit is shown for each?
- **C3 House mapping.** Right after the tool's first snapshot, compare the lowest price of
  three items on your Alliance auction house with what the tool shows for house 111.
- **C4 Equal prices.** When several commodity listings have the same unit price, does the
  game say which sells first (newest or oldest)? If the UI does not say, answer "unknown".
- **C5 Reset day and addon support.** Which weekday do raid lockouts reset? Do you use
  auction addons (Auctionator, TSM), and is the addon interface enabled in Forever?

For the addon (P18). The addon writes down what it sees, so most checks answer themselves when its
file is read. One evening of ordinary play is enough for C6, C8, C9, C11 and C12 (about an hour,
a few silver); C7 answers itself from later play, C10 when somebody trades on Blackwater, C13 only
if somebody plays with a German client.

- **C6 Ids and links.** At least ten minutes before the hourly snapshot, on the home house:
  post one stack of a commodity with an odd number and price, three equal pieces of
  something that does not stack, and one piece of gear with a suffix ("of the ..."). After
  the next snapshot cancel one of them and open its letter: is "Reply" grey? If not, the addon
  leaves out every letter of an expired, cancelled or outbid auction. Post one more piece and
  press Escape before the chat says that the auction is up: does `/fah` list it? Settles A5, A6,
  A10, A12, A17 and A29. Answered 2026-12-29 from the file and `fah addon-check` on the server, but
  for A17: it needs a piece of gear with a suffix that is still up at the next snapshot (:03).
- **C7 A sale while away.** Units of one stack sell in several steps, some while you stand far
  from the auction house, some while you are logged out (a friend can buy them). Open the
  mailbox for the first time some hours after the first sale and leave that letter in it while
  the rest sells: does a second letter come, or does the first hold more units? If it holds
  more, the larger letter must take the place of the smaller one (spec 12 section 6, spec 13
  section 3.4): as written, 8 and later 12 units would be booked as 20. Settles A8, A13, A14.
  Answered 2026-12-29 from the file, but for the letter that is left in the box.
- **C8 Other addons.** Buy, post and take letters with TSM (and Auctionator, if used). Do the
  last entries of `/fah` show them? Paste `i:2589/12s50c/x200;i:4306/1g20s/x100` into TSM's
  Shopping box: does it search for two items and show nothing above the limits? (This line can
  be tried before the addon exists.) Settles A2 and A27. Open: only the game's own window was used
  until 2026-12-29.
- **C9 Saving.** /reload, normal logout, Alt+F4: does the file's time change each time? Keep
  the file of that evening.
- **C10 Blackwater, only if you trade there.** Open the auction house at home and in Booty Bay;
  the addon notes the auctioneer, the map and the deposits by itself. Settles A16 and the Blackwater
  deposit. (The sender of A12 is known since 2026-12-29.)
- **C11 Crafting.** Craft three of a cheap recipe in one go, and one recipe that makes
  several pieces. Type /reload once in the middle of several crafts. If you can: enchant
  something you wear. Settles A18.
- **C12 Merchant and mailbox.** With the mailbox open and a letter in it type
  `/dump (select(7, GetInboxHeaderInfo(1)))` twice, ten seconds apart: the same number, or a
  smaller one? Click on the first letter without taking anything and type it once more: did the
  number drop? (This can be tried before the addon exists.) Sell three equal things and one grey thing one by one,
  repair, buy the second one back, close, open again. With sale letters lying in the box: open it,
  wait three minutes, /reload, open it and take one at once. The records show what is missing or
  double. At a merchant type `/dump C_Secrets.HasSecretRestrictions(),
  C_Secrets.ShouldUnitIdentityBeSecret("npc")`, then open the mailbox while his window is still
  open. Put something into the bank, close it and type `/dump C_Container.GetContainerItemInfo(6,
  1)`: does the game still answer? Settles A23, A25 and A26.
- **C13 German client, only if somebody uses one.** Open the mailbox with one sold and one
  expired letter. Settles the sender's text (A12).
- **C14 Transmutes (asked 2026-12-28).** Right after an essence transmute (such as Undeath to
  Water), look at Transmute: Arcanite in the spellbook: does it say 23 or 47 hours? And if you have
  a second alchemist: is theirs still ready? Answered 2026-12-29: 23 hours, and every character has
  cooldowns of their own.

## 6. Diagnostics the tool runs on its own data

- **D1 Time-left buckets and durations.** For auctions first seen within 75 minutes of the
  previous snapshot, the first `time_left` should be VERY_LONG, LONG or MEDIUM and almost
  never SHORT. Observed lifetimes of auctions that reach SHORT and then vanish should
  cluster at the offered durations. Spec 04 defines the report.
- **D2 Cheapest first.** Count commodity listings that were partly bought while a cheaper
  listing of the same item survived untouched. Expected share: under 1%. Spec 04.
- **D3 Commodity or not.** An item id should appear in only one of the two endpoints.
- **D4 Snapshot cadence.** Gaps between consecutive `Last-Modified` values per stream.

## 7. Sources

- wowfah guides and fee measurements: <https://wowfah.com/guides/wow-forever-auction-house-cut-and-deposit>,
  <https://wowfah.com/reports/wow-forever-auction-house-fees-measured>,
  <https://wowfah.com/guides/are-wow-forever-auction-houses-linked>,
  <https://wowfah.com/guides/wow-forever-auction-house-guide>
- Measured API notes: <https://github.com/jofri99/forever-ah-flip> (`docs/forever-api.md`)
- Endpoint table and house mapping: <https://github.com/Trenkost/wow-forever-dashboard>
- Typed endpoint list: npm `@blizzard-api/wow-forever` 0.4.0; <https://github.com/SideQuest-Guild/wow-forever-sdk>
- Vendor goods: <https://senseos.gg/wiki/wow-forever/items/8957/spinefin-halibut/>,
  <https://wow-forever.gg/db/items/8957-spinefin-halibut/>,
  <https://metabot.gg/en/wow-forever/items/thunder-ale>,
  <https://metaforge.app/wow-forever/database/consumables?page=3&quality=1> (Cherry Grog)
- Transmute cooldowns: <https://kami-labs.fr/en/wow-forever/temps-de-recharge-metiers-wow-forever/>,
  <https://www.magicgameworld.com/wow-forever-how-to-use-both-hourly-transmutes-from-225-to-240-alchemy/>
- Launch facts: <https://foreverbriefing.com/guides/what-is-wow-forever>, <https://theforeverera.com/en/launch/>
- Blizzard developer portal (create the API client here): <https://develop.battle.net/access/clients>
