# Spec 01 — Data sources

Facts and their certainty are in `docs/plan/FACTS.md`. This spec says how the code uses them.

## 1. Blizzard client (`fah.blizzard`)

- Config: `BLIZZARD_CLIENT_ID`, `BLIZZARD_CLIENT_SECRET`, `BLIZZARD_REGION=eu`.
- Token: `POST https://oauth.battle.net/token`, basic auth, form body
  `grant_type=client_credentials`. Cache the token in memory with its expiry; refresh when
  under 10 minutes remain or on a 401. An early refresh that fails does not fail the
  request: the cached token is used until it expires (P15). Never log the token or the
  secret.
- Requests: `GET https://{region}.api.blizzard.com{path}?namespace={ns}-{region}` with
  header `Authorization: Bearer <token>`. Do not send a `locale` parameter: the response
  then carries every locale and the code picks one (`en_GB`, the EU region's English,
  falling back to `en_US`; a document with neither has no name and is treated as one the
  parser rejects, section 5. P15: this line said `en_US` first "then any"; the code has
  read `en_GB` first since P02 and every stored name comes from it).
- One shared `httpx.Client` with HTTP/2 off, gzip on, timeouts 10 s connect and 120 s read.
  The read timeout is the longest silence between two pieces of a body; a whole response
  of a `GET` must also arrive within 120 s (P15: a server that trickled could hold a poll
  cycle without end; a download takes under 1 s). A response cut off there counts as a
  timeout and is retried like one. The token request has the same deadline (P15
  session 4).
- Retries: on connection errors, timeouts, 429, 500, 502, 503 and 504, up to 4 tries
  with waits of 2, 5 and 15 s between them; a `Retry-After` header replaces the wait, up
  to 300 s. A 404 with a valid token is a real "not found". The worker's waits end at
  once when it is told to stop.
- Every failure leaves the client as `BlizzardError` (P15): also a body that cannot be
  decoded (damaged gzip) and, from `ApiResponse.json()` and `get_json`, a 200 whose body
  is not JSON. These two are not retried inside the client.
- A global limiter keeps the client under 20 requests per second.

Endpoints used:

| Purpose | Path | Namespace |
|---|---|---|
| Rulesets | `/data/wow/ruleset/index` | dynamic-forever |
| Houses | `/data/wow/ruleset/2/auctions/` (try `/auctions/index` if 404) | dynamic-forever |
| Auctions | `/data/wow/ruleset/2/auctions/{house}` | dynamic-forever |
| Commodities | `/data/wow/ruleset/2/auctions/{house}/commodities` | dynamic-forever |
| Item | `/data/wow/item/{id}` | static-forever |
| Item media | `/data/wow/media/item/{id}` | static-forever |
| Professions | `/data/wow/profession/index`, `/profession/{id}`, `/profession/{id}/skill-tier/{tier}` | static-forever |
| Recipe | `/data/wow/recipe/{id}` | static-forever |

## 2. Streams and polling

A **stream** is one (house, kind) pair, kind being `auctions` or `commodities`. The tool
follows six streams: houses 111, 114, 117 times two kinds. Each stream has its own
`Last-Modified` and is processed on its own. `FAH_HOUSES` must name at least one house,
each once; the worker refuses at start a house that has no row in the `house` table
(P15).

Poller loop, for each stream (timing below):

0. Process the stream's archived backlog, oldest first (section 3), at most 3 snapshots
   a poll (P15); the rest waits for the following polls.
1. `GET` with `If-Modified-Since: <newest snapshot ts held for this stream>`, processed
   or archived.
2. `304`: nothing to do.
3. `200`: read `Last-Modified` as the snapshot time `ts`. If `ts` is not later than the
   newest one held, ignore the body. Otherwise hand the body to the pipeline (spec 03
   and 04). A body that is not valid JSON (a cut-off transfer) is not archived and
   nothing is recorded, so `If-Modified-Since` does not move and the next poll fetches
   the snapshot again (P13). The same holds for a `Last-Modified` more than 5 minutes
   ahead of the worker's clock (P15, finding A-9; never observed): stored, it would be
   sent as `If-Modified-Since` and hide every snapshot until the clock reached it. A
   snapshot can be fetched 2 to 25 s after its `Last-Modified`, so the 5 minutes only
   allow for a clock that is off; a time that far ahead still lies in the same hour and
   before the stream's next snapshot. The stream's error in the `poll` job names both
   times.
4. Any other status: log, count the failure, try again next cycle.

Snapshots of a stream are processed in time order, and the backlog is never read behind
the newest processed snapshot. So while step 0 cannot finish, because a replay holds the
stream, because recovery fails or because more than 3 snapshots wait, steps 1 to 3 still
run (Blizzard serves a snapshot for an hour only), but a new body is only archived as
raw JSON; a later poll processes it after the older ones (P15). The limit of 3 keeps a
cycle near the 3-minute interval when all six streams are behind (about 10 s a
snapshot on the big houses), so after a long outage or a restore no stream waits for
another's backlog; a stream still catches up at 60 snapshots an hour or more. A failing
recovery is the stream's error in the `poll`
job on every cycle until the archived snapshot it fails on is repaired or removed.

**Poll timing.** Blizzard rebuilds every house once an hour (FACTS.md, D4: at :03 on
2026-12-15, downloadable 2 to 25 s later), so a stream's next snapshot is expected at
`expected = newest ts + 1 h`. A cycle that started at `started` schedules the next one at
the earliest of:

- `started + 3 min` (the slow interval; it also catches a snapshot published off schedule),
- for each stream with a snapshot, `max(started + 20 s, expected − 60 s)`, if that is not
  later than `expected + 10 min`.

So the worker polls every 20 s from a minute before a snapshot is due until it arrives (or
10 minutes pass), and every 3 minutes otherwise. Worked examples (`newest` per stream,
UTC, `tests/test_poll_timing.py`):

| started | newest | next cycle | why |
|---|---|---|---|
| 14:10:00 | 14:03:29 | 14:13:00 | quiet part of the hour |
| 15:00:00 | 14:03:29 | 15:02:29 | window opens before the 3-min step |
| 14:02:29 | 13:03:29 | 14:02:49 | inside the window |
| 14:13:20 | 13:03:29 | 14:16:20 | 10 min late: window closed |
| 14:04:09 | 14:03:29 | 14:07:09 | snapshot arrived |
| 14:03:50 | 14:03:29, 13:03:43 | 14:04:10 | one stream still due |
| 14:03:50 | none, 09:03:29 | 14:06:50 | no snapshot / stuck stream |

A stream is `collector_stale` when its newest processed snapshot is 100 minutes old or
older, or when it has none (spec 10 alerts on each stream). Only the streams of the
configured houses count, and only processed snapshots: one that was fetched and waits
for the pipeline makes no stream fresh. Example: at 20:00:00 a stream whose newest
processed snapshot is of 18:20:00 is stale, one of 18:20:01 is not. The collector is
stale while any stream is. The alert rule, the poller (its job detail and the setting
`collector`), `GET /api/health` and `fah status` use this one rule
(`alerts.rules.stale_streams`) and name the stale streams. Blizzard serves only the latest snapshot, so an hour the
collector misses is lost for good; the pipeline records the gap and carries on.

## 3. Raw archive

Every accepted snapshot is written before any processing:

- `data/raw/json/{house}/{kind}/{YYYY-MM-DD}/{HHMMSS}.json.zst` — the untouched body.
  Kept 3 days (schema-drift debugging).
- `data/raw/norm/{house}/{kind}/{YYYY-MM-DD}/{HHMMSS}.parquet` — normalized rows
  (spec 03 section 1), zstd level 9, sorted by `item_id, bonus_key, unit_price`.
  Kept `RAW_RETENTION_DAYS` (default 14 since P13; measured in P02: 2.9 MB per hour, 70 MB per day
  for six streams). The raw JSON is zstd level 6, 5.6 MB per hour. Paths use the UTC date
  and time of `Last-Modified`.
- A file the pipeline has not processed yet stays past these periods (P15): a snapshot
  newer than its stream's newest processed one waits for the recovery below, which
  takes a few snapshots a poll and none while it fails, and a body that was only
  archived has no other copy. Such a file goes when its day is older than 14 days
  (`archive.UNPROCESSED_KEEP_DAYS`; with a longer `RAW_RETENTION_DAYS`, that), so a
  server that stays broken holds at most 14 days of raw bodies (159 MB a day on the
  VPS: 2.2 GB instead of 0.5 GB). The maintenance job's detail counts them under
  `prune_waiting`.

Files are written to a temporary name and renamed, so a crash never leaves a partial file.
A snapshot found in the archive but not in the database (a crash between archive and
commit, a failed database step, or a body that was only archived) is processed at the
start of the stream's next poll: from its normalized file when that exists (the raw body
is not read again), else from its raw body. A normalized file that cannot be read counts
as missing while the raw body is still there (P15): the body is normalized again and
the file rewritten; without a raw body the recovery fails (section 2) until the file is
removed. A raw body already recorded as
`schema_drift` is skipped; one that is no longer valid JSON, or whose file can no longer
be decoded (P15), is recorded as `schema_drift` once and then skipped: one lost snapshot
instead of a recovery that fails on every poll. Each snapshot processed from the archive
is logged as a `pipeline` job, like one processed straight from the fetch (P15; before,
it left no row). The newest archived time, not only the newest processed one, is sent
as `If-Modified-Since`.
The pipeline can be replayed from the normalized archive (`fah replay`, spec 04 section 7).

## 4. Drift

The normalizer validates every snapshot:

- Top-level key `auctions` exists and is a list (an empty or missing list on a house that
  had rows an hour before is an error, not an empty market: keep the body, skip processing,
  raise `schema_drift`). The same holds when the list has rows but none survives
  normalizing (P15: `buyout` is optional, so a renamed key would drop every row).
- A snapshot with fewer than half the rows of the stream's previous processed snapshot
  raises `schema_drift` when that snapshot is at most 180 minutes older (the longest gap
  over which flows are computed, spec 04 section 4): it is a cut-off answer, and every
  listing missing from it would be booked as sold, expired or cancelled. After a longer
  gap the low count is taken as real; no flows are computed across such a gap, so
  nothing is booked from it. Counted are the rows after normalizing, like `snapshot.n_rows`.
  Measured on the VPS (2026-12-15 to 2026-12-18, 77 transitions a stream): the smallest
  ratio was 0.856 within an hour and 0.734 across the 179-minute maintenance gap, so
  the rule has never fired. (P15, finding A-12; the user chose 50% on 2026-12-18.)
- Each row has the required keys for its kind. Unknown extra keys are counted per key and
  stored in the row's `extra` column, never dropped silently.
- Unknown `time_left` values or negative numbers raise `schema_drift`.
- An auction id can appear twice in an auctions response (FACTS.md, measured on the VPS:
  about 1 snapshot in 46, always an auction with a bid). One row per id is kept (P15,
  finding B-11): copies that are identical, or differ in `bid` only, become one row with
  the higher bid, and the number of dropped rows is counted (`duplicate_ids` in the
  `normalize_counters` diagnostic). No number is computed from `bid`. Copies that differ
  in anything else (never seen) raise `schema_drift`. The same rule is applied when a
  normalized file is read back (recovery, replay), because files written before P15
  keep both rows. The lifecycle keys its state by id; with both rows kept, that
  auction's state rows doubled and its end was counted twice.

`fah verify` runs the measurements of FACTS.md section 2 against the live API and writes
`docs/plan/verify-report.md` plus trimmed fixtures under `backend/tests/fixtures/`.

## 5. Item metadata

Queue-driven: every item id seen in a snapshot that has no `item` row, or whose row is
older than 30 days, is queued. A metadata job drains the queue. (P03: the queue is the
`item` table itself: due when `status='pending'`, when `retry_at` has passed, or when
`fetched_at` is older than 30 days. Order: never fetched items before refreshes; in each
of the two, items not yet tried before items that wait for a retry (P15: an item that
keeps failing must not use the budget first); then most listed first, by auctions in
`book_level`.)
The worker runs the job in the gap before its next poll, at most 2,000 Blizzard and 600
Wowhead calls per clock hour, and takes no new item, bonus key, tooltip or icon from 30 s
before the poll. A call is one item, media or tooltip request with its retries (up to 4
tries at Blizzard, up to 3 at Wowhead); icon downloads are not counted. A call that is
already running is not cut short, so a slow one (retries, a read timeout of up to 120 s)
can still delay the poll. `fah items backfill` drains the queue at once, without the
hourly caps. Only one metadata run works at a time (P15, finding A-28; a PostgreSQL
advisory lock): `fah items backfill` and `fah items tooltips` wait for a run that is
at work and say so (the worker's ends before its next poll), and while a command
holds the lock the worker skips its own metadata run, without a `job_run` row; polling
and the pipeline go on.

1. **Blizzard** `GET /data/wow/item/{id}`. On 200 store name (all locales), quality,
   class and subclass ids and names, item level, required level, inventory type,
   `sell_price` as `vendor_sell`, `purchase_price` as `vendor_list_price`, stackability,
   and the raw JSON. `source='blizzard'`. The API has no stack size (`max_count` is the
   unique-equip count), so `max_stack` stays NULL for these items; `is_stackable` is kept.
   Quality types map to Wowhead's numbers (POOR 0 ... LEGENDARY 5, ARTIFACT 6, HEIRLOOM 7).
   Forever has only qualities 0-5; 6 and 7 are mapped only so an unexpected value is not
   lost. UI filters offer Poor to Legendary.
2. **Wowhead**, when Blizzard answers 404 or a 200 whose document the parser rejects (no
   id, no English name, a number that is not an integer), and only for an item whose
   stored row did not come from Blizzard. (P15: a row with
   `source='blizzard'` is never replaced by Wowhead's, which has no class, level, skill
   or list price. When Blizzard has no usable document for it at the refresh, the row is
   kept as it is and asked again after 7 days.)
   `GET https://nether.wowhead.com/forever/tooltip/item/{id}` with a plain generic
   `User-Agent`, at most one request per second. A whole response must arrive within
   20 s (P15 session 4; the client's timeout of 20 s limits each read only), else it
   counts as a transport failure. A server error (500, 502, 503, 504) or a
   transport failure is tried twice more. A 403, a 429 or a server error that names a
   `Retry-After` is not retried (P15): the client pauses for the time named (10 minutes
   when none is named, at most an hour) and sends nothing meanwhile, and the job leaves
   its Wowhead work to a later run without marking anything as failed. Parse `name`,
   `quality` (0 POOR, 1 COMMON, 2 UNCOMMON, 3 RARE, 4 EPIC, 5 LEGENDARY), `icon`, and
   from the tooltip HTML the sell price (`whtt-sellprice`: gold x 10000 + silver x 100 +
   copper; absent div means `vendor_sell` unknown, stored as NULL, not 0) and
   `Max Stack: N`. Only the item's **own** sell-price div counts: a recipe's tooltip
   carries the crafted item's tooltip, with its own sell price, after the recipe's part.
   The embedded tooltip starts with the crafted item's name as a link to that item in a
   quality span (`<span class="q2"><a href="/forever/item=6239/...">`, fixture
   `wowhead_6271.json`, the only recorded case), and a div after that point is not read
   (P15). A div that is not understood in full (no coin, a coin twice, any other tag in
   it) gives NULL with a warning in the log, never a part of the price. Wowhead shows no
   div for an item no vendor buys (fixture `wowhead_6948.json`), so for a Wowhead item
   NULL also stands for "a vendor pays nothing". Class and subclass stay NULL.
   `source='wowhead'`.
3. Both answer 404 (or Wowhead's document has no name or tooltip): store
   `status='unknown'`, retry after 7 days. The UI shows `Item #id`.
   A transport or server failure (after the client's retries) leaves the row as it was and
   retries after an hour (`retry_at`). So does any other document that cannot be read or
   stored (not JSON, an unexpected shape, a value a column cannot hold): it fails its own
   item only and the run goes on (P15). In the same way a bonus key or tooltip whose
   HTML cannot be stored counts as a failed try, and an icon whose media document cannot
   be read waits for the next run.

Rules:

- `vendor_sell` NULL means unknown; 0 means a vendor pays nothing. Fee and vendor-flip code
  must treat NULL as "cannot compute" (spec 05).
- Icons: download once to `data/icons/{icon}.jpg` from the Blizzard media URL or
  `https://wow.zamimg.com/images/wow/icons/medium/{icon}.jpg`; the API serves them locally.
  Blizzard media (`GET /data/wow/media/item/{id}`) names icons by file data id
  (`render.worldofwarcraft.com/forever-eu/icons/56/{file_data_id}.jpg`), so a Blizzard
  item's `icon` is that number and a Wowhead item's is the Wowhead name; the two never
  clash. `item.icon_status` is NULL (to do), `ok` or `missing`; a missing icon is shown as
  `data/icons/placeholder.jpg` (Wowhead's `inv_misc_questionmark`). `missing` means the
  host has no such icon (any answer but 200 with a JPEG, 429 and server errors aside), the
  media document names none, or the name is not a safe file name; it is not tried again
  (for a Wowhead item: until its icon name changes at a refresh). A failure that may pass
  (no answer, 429, a server error, a failed media call) leaves the status NULL and the
  next run tries again (P15); after three such downloads the icon step ends for the run.
  Each download is written to a temporary file of its own and renamed.
- Suffix names for `bonus_key` (spec 03): the Wowhead tooltip applies a bonus with
  `?bonus=ID[:ID...]` and then shows the suffixed name in its bold title (P03:
  `14176?bonus=12742` is "Watcher's Boots of Frost Protection"). The suffix depends on the
  bonus only (12742 gives "of Frost Protection" on three different items), so one tooltip
  per bonus key, for any item carrying it, names every sku with that key. Results go to
  `bonus_suffix`, then `sku.suffix_name` is copied from it. A key whose tooltip shows no
  suffix is `none` (the UI shows the plain name); a 404 or failure is retried after 7
  days, and meanwhile the UI shows `Name (#bonus)`. The item asked is the smallest item
  id that carries the key; after a 404 or failure the next larger one, then the smallest
  again (P15: a 404 may be the item's, not the bonus's). Rows with `source='manual'`
  (none yet) are never overwritten.
- Tooltips (decided 2026-12-16, built in P08): the UI shows Wowhead's tooltip HTML,
  fetched by the backend from the tooltip endpoint above and stored, for every item
  (Blizzard-sourced items too, as an extra call) and once per bonus key (the `?bonus=`
  tooltip already fetched for suffix names). The browser never loads Wowhead's
  `tooltips.js` or calls Wowhead; the HTML is sanitised and styled with our own CSS.
  As built: a Wowhead-sourced item stores `tooltip` from its document; the metadata job
  fetches the others after the suffix step, within the Wowhead budget, most listed first
  (a 404 is `none`, a failure is retried after a day); bonus keys named before migration
  0008 are fetched again for their tooltip. A re-fetch that fails keeps the name, and so
  does one whose tooltip shows no suffix (P15); a key without a stored tooltip is tried
  again 7 days after the last try (`bonus_suffix.tooltip_at`).
  `fah items tooltips` drains both now. `GET /api/sku/{id}/tooltip` sanitises to the tags
  `table tbody tr td th b br span div a` with `class` only, and of its tokens only `q`,
  `q0` to `q9`, `whtt-*`, `money*` and `toycolor` (P15: any other token could be one of
  the app's own CSS classes); links lose `href`, scripts and their content are dropped.
  It answers `{html, source, suffix}`: a suffixed sku of
  the key's sample item gets the `?bonus=` tooltip; a suffixed sku of another item gets
  its item's plain tooltip with `suffix` set (the suffix stats are not shown, because one
  tooltip is stored per key, fetched for one item); `html` null shows no tooltip.
- Whether an item is a commodity is not metadata: it is observed (the item appears in the
  commodities stream) and stored in `item.is_commodity`.

## 6. Vendor-sold items

The API cannot say which items vendors sell. `backend/src/fah/metadata/vendor_items.yaml`
lists items with unlimited vendor supply, by exact English name, with an optional price
override. Loader rules:

- Resolve each name to exactly one item id; zero or several matches is a load error and
  nothing is changed. Names resolve through Blizzard's item search
  (`GET /data/wow/search/item?name.en_US=...`, all pages, exact English name only), which
  covers items that never reach the auction house; each resolved item's metadata is
  stored in `item` like any other. A later page that does not answer 200, or more than
  20 pages, is a load error too (P15: a part of the matches cannot show "exactly one").
  A result list the API cut off (`resultCountCapped`) is logged as a warning; it is not
  an error until a capped name search has been seen on the live API. The worker loads
  the list at start; `fah items backfill --vendors` loads it by hand.
- Price = override if given (a whole number of copper, 1 or more), else the item's
  `vendor_list_price` divided by
  `purchase_quantity`, rounded half up (the list price is for a bundle of
  `purchase_quantity`, e.g. Empty Vial 20 for 5, so 4 each). P03 checked ten entries: the
  result is in STATUS.md (list prices are trustworthy; no override needed).
- Limited-supply vendor items are not listed (their supply is not dependable).
- **A listed item is never resold for more than its vendor price** (2026-12-24, left to the
  session by the user): no dip buy, cycle trade or cross-house trade with it, and no craft of
  it, whose listing price is at or over the vendor's price (reject reason `vendors sell it for
  less`; the calculated recipe carries the flag `vendor_sold`). A buyer can always go to the
  vendor. On Blackwater players do pay more (FACTS.md section 1), but simulated Alliance
  accounts did worse without the rule. Horde ones did not: about even or better, depending on
  how the deposits of listings still up are counted (STATUS.md, 2026-12-26; cross-house trades
  only, no crafts).
  Below that price the trade is real: Rune Thread, 50s at a vendor, was listed on Alliance at
  43s 48c with an estimated 10,000 sold a day (dev dataset). Example: a plan to list at 599 is
  dropped with a vendor price of 599 and stays with 600. Vendor flips and the use as a reagent
  stay. Spinefin Halibut, Thunder Ale and Cherry Grog are listed for this reason alone, on the
  word of databases for Forever (FACTS.md section 1). Applies at the next hourly run;
  `generate.vendor_undersells`, for crafts `craft_job.calculate`. The sell advice for goods
  already held (spec 07 section 5) does not look at the vendor's price: it can name one above
  it. The user decided on 2026-12-26 to keep it so.
- The UI marks vendor-sourced costs so the user can report a wrong entry.

**Items no vendor takes** (`metadata/vendor_refuses.py`, by item id). An item can have a sell
price in Blizzard's data and on Wowhead and still not be accepted by any vendor; only a
player sees that. For a listed item there is no vendor flip and no vendor option in the sell
advice, and the Item page says so. The price stays in `item.vendor_sell`, because the deposit
is computed from it (whether the game still does so for such an item is not measured). First
entry: Blinding Powder (5530, listed at 1s 25c), switched off after a bug (the user,
2026-12-24). Remove an entry when the game takes the item again.

Starting content is written in P03 from known Classic vendor goods (vials, thread, flux,
dyes, coal, salt, spices, fishing and cooking supplies) and corrected in P09 against the
reagents that recipes actually use.
