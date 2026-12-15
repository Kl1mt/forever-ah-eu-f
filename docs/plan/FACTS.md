# Facts about the game, the API and the data

Everything the design depends on, with how sure we are. Collected 2026-12-15.

Status tags:

- `MEASURED` — observed directly during planning on 2026-12-15.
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
| Cut on a sale: 5% on Alliance and Horde houses, 15% on Blackwater, rounded down to the copper, taken only when the item sells. Confirmed on 63,704 recorded sales. | COMMUNITY |
| Deposit: a share of (vendor sell price x quantity), rounded down, minimum 1 copper. Faction houses: 5%, 20% or 60%. Blackwater: 25%, 100% or 300%. Returned on sale (pro rata on partial sale), lost on expiry or cancel. Confirmed on 61,048 postings. | COMMUNITY |
| The three deposit rates belong to auction lengths 2 h, 8 h and 24 h, in that order. | ASSUMED — in-game check C2 |
| Sale proceeds arrive by mail after about an hour. | COMMUNITY |
| Stackable goods are "commodities": listed with a unit price, bought by quantity, cheapest units first. Other items are listed one per auction. | ASSUMED — in-game check C1, diagnostic D2 |
| Roughly 4 in 10 auctions sell; Trade Goods sell best, Recipes worst. EU trade peaks around 22:00 UTC. | COMMUNITY |
| EU weekly reset is Wednesday morning. | ASSUMED — in-game check C5 |

## 2. Blizzard API

Blizzard does not document the Forever endpoints. They were mapped by the community and
have changed before. Treat schema drift as a normal event (see spec 01, "Drift").

| Fact | Status |
|---|---|
| API host `https://eu.api.blizzard.com`. Without a token every path answers 404; with a bad token 401. | MEASURED |
| Token: `POST https://oauth.battle.net/token`, HTTP basic auth with client id and secret, body `grant_type=client_credentials`. Bad credentials answer 401. Token lifetime 24 h. | MEASURED (endpoint), COMMUNITY (lifetime) |
| Both hosts are reachable from Claude cloud sessions. | MEASURED |
| Namespaces: `dynamic-forever-eu` (auctions, rulesets), `static-forever-eu` (items, professions, recipes), `profile-forever-eu`. | COMMUNITY |
| `GET /data/wow/ruleset/index` lists rulesets. EU ids: 1 PvP, 2 Normal, 3 RP, 15 RP-PvP. | COMMUNITY |
| `GET /data/wow/ruleset/{id}/auctions/` (trailing slash needed; one client library uses `/auctions/index`) lists auction houses. Every ruleset id returns the same 15 houses; the ruleset id in the path filters nothing. | COMMUNITY |
| `GET /data/wow/ruleset/{id}/auctions/{house}` returns every non-commodity auction of the house. | COMMUNITY |
| `GET /data/wow/ruleset/{id}/auctions/{house}/commodities` returns every commodity auction. | COMMUNITY |
| Auction row: `{"id", "item": {"id", "bonus_lists"?, "modifiers"?, "context"?}, "buyout"?, "bid"?, "quantity", "time_left"}`. `quantity` is always 1, so `buyout` is a unit price. `bid` is present only when someone has bid. | COMMUNITY |
| Commodity row: `{"id", "item": {"id"}, "quantity", "unit_price", "time_left"}`. | COMMUNITY |
| `time_left` is one of `SHORT`, `MEDIUM`, `LONG`, `VERY_LONG`. Observed share: 5%, 16%, 63%, 16%. | COMMUNITY |
| Bucket meaning: SHORT under 30 min, MEDIUM 30 min to 2 h, LONG 2 h to 12 h, VERY_LONG over 12 h. | ASSUMED — diagnostic D1 |
| An auction keeps its `id` for its whole life and its price never changes. A commodity auction whose quantity drops was partly bought. | COMMUNITY |
| There is no seller name in the data. | COMMUNITY |
| Snapshots are rebuilt once an hour per house, all houses within seconds of each other. The minute within the hour has been seen at :19 (2026-11-14) and :03 (2026-12-15), so it is not fixed. | COMMUNITY / MEASURED |
| `Last-Modified` gives the snapshot time. `If-Modified-Since` is honoured (304, empty body). `Cache-Control: max-age=86400` on the response is misleading. | COMMUNITY |
| Size: a large house is about 13 MB of auctions plus about 10 MB of commodities (140,000 auctions, 125,000 commodity rows). | COMMUNITY |
| Rate limit: 36,000 requests per hour and 100 per second per client. | COMMUNITY (general Battle.net limit) |
| Static item endpoint `GET /data/wow/item/{id}` knows only about half of the items on the auction house (52% of old ids, 83% of new Forever ids). `purchase_price` is a list price present on every item whether or not a vendor sells it. | COMMUNITY |
| Profession data: `/data/wow/profession/index`, `/profession/{id}`, `/profession/{id}/skill-tier/{tier}`, `/data/wow/recipe/{id}` (reagents, crafted item, crafted quantity). Coverage of Forever recipes and of `crafted_item` is unknown. | COMMUNITY — P09 measures coverage |
| Gear with a random suffix carries it as one bonus id, e.g. `"bonus_lists": [12722]`. | COMMUNITY |

## 3. Auction houses

| House | Faction | Ruleset | Status |
|---|---|---|---|
| 110 / 113 / 116 | Alliance / Horde / Blackwater | PvP | COMMUNITY (113 measured, others by position) |
| **111 / 114 / 117** | **Alliance / Horde / Blackwater** | **Normal** | COMMUNITY (114 measured, 111 and 117 by position) — in-game check C3 |
| 112 / 115 / 118 | — | unused (empty) | MEASURED (empty on 2026-12-15) |
| 119 / 120 / 121 | Alliance / Horde / Blackwater | RP (reported) | COMMUNITY |
| 123 / 124 / 125 | Alliance / Horde / Blackwater | RP-PvP (reported) | COMMUNITY |

The tool collects **111, 114 and 117**. On 2026-12-15 houses 111 and 114 each had about
7,300 to 7,500 distinct items listed and house 117 about 4,700.

## 4. Wowhead (item metadata fallback)

| Fact | Status |
|---|---|
| `GET https://nether.wowhead.com/forever/tooltip/item/{id}` returns JSON `{"name", "quality" (0-5), "icon", "tooltip" (HTML), "spells"}` with HTTP 200 and CORS open. Checked for ids 248821, 3041, 13468. | MEASURED |
| The tooltip HTML holds the vendor sell price in `<div class="whtt-sellprice">` as `moneygold`, `moneysilver`, `moneycopper` spans, and `Max Stack: N` in `whtt-maxstack`. Item 3041 reads 37s 69c, matching Blizzard's 3,769 copper. | MEASURED |
| Icon images: `https://wow.zamimg.com/images/wow/icons/medium/{icon}.jpg` (HTTP 200). | MEASURED |
| `www.wowhead.com` pages are blocked for scripts (403). Only the tooltip host is used. | MEASURED |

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
- Launch facts: <https://foreverbriefing.com/guides/what-is-wow-forever>, <https://theforeverera.com/en/launch/>
- Blizzard developer portal (create the API client here): <https://develop.battle.net/access/clients>
