# Spec 09 — API, web app, ledger and alerts

## 1. API (`fah.api`, FastAPI)

JSON under `/api`. Money is integer copper; times are ISO 8601 UTC. The paged lists take
`limit` (max 200), `offset`, `sort`, `order`: `/api/market`, `/api/watchlist`,
`/api/trades`, `/api/jobs`, `/api/diagnostics` and `/api/sku/{id}/book`. The other lists
are not paged (P15, as built): `/api/opportunities` answers the user's 1,000 best rows at
most and says `truncated` when there are more, `/api/crafting` every recipe of the
house, `/api/items/search` takes `limit` only (max 50), `/api/alerts/events` `limit` and
a `before` cursor, `/api/market/classes` and `/api/houses` none of them. A response that
depends on market data says which snapshot it shows: `snapshot_ts` on `/api/market`,
`/api/sparks` and the `/api/sku/{id}` endpoints (detail, history, book, houses);
`snapshots` (per house) on `/api/opportunities` and `/api/plan`; `snapshot` and
`computed_at` on `/api/crafting`; `as_of` on seasonality and forecast. No snapshot time
at the top level: `/api/watchlist` (each row has its `ts`), `/api/market/classes`,
`/api/items/search`, `/api/recipes/{id}` (`calc.computed_at` only) and
`/api/items/{id}/recipes`. Errors: `{"error": "..."}` with a 4xx or 5xx status.

**Inputs every endpoint refuses (P15, `fah.api.common`).** `offset` is at most
10,000,000 (`MAX_OFFSET`; 422 above it, also on `/api/sku/{id}/book`, which declares its
own). A NUL character in the query string is a 400 `a text must not contain a NUL
character`. In a JSON body (`parse_json`, which every endpoint with a JSON body calls) a
NUL character in any string or key is the same 400, a surrogate without its pair is a
400 `a text is not valid Unicode`, and a body nested too deeply to parse is the 400 of
a body that is not JSON. PostgreSQL cannot store a NUL and the driver cannot send a lone
surrogate: each was a 500 wherever a text is stored or searched. The trades CSV import
is not JSON and checks its cells itself. A body of more than 256,000 bytes is a 413
`request body too large`; the three endpoints that take more say so below (spec 10
section 8).

**Auth.** Several users since P09B (before: one password). `POST /api/login` with
`{"username", "password"}` checks the user's argon2 hash in `app_user` (spec 02
section 5) and sets a signed, HTTP-only, Secure, SameSite=Lax session cookie (30 days).
Everything except `/api/health` and `/api/login` needs it. Five failed logins from an
address, or for a username, lock that address or that username out for 15 minutes.

As built in P05: the cookie `fah_session` is signed with `SESSION_SECRET`
and carries its issue time (itsdangerous); no session is stored server side. Logout
clears the cookie, and since P15 it ends the user's sessions on the server (below). The
lockout is kept in memory by the single API process (failures older than 15 minutes do
not count for the five; a success clears the record); a locked address or username gets
429 with `Retry-After`.
As built in P13 (the user's choice, 2026-12-17): repeated lockouts escalate. The n-th
lockout of a key in a row lasts 15 minutes, 1 hour, 6 hours, then 24 hours for every
further one (`auth.LOCKOUT_STEPS`); a lockout that starts 24 hours or more after the
previous one ended counts as the first again (`STRIKE_MEMORY`). That leaves about 20
guesses a day per username. As built in P15 (finding h1-1, the user's choice
2026-12-19), so that this holds at any pace: failures are also counted over a day, and
the twentieth failure of a key within 24 hours without a success locks it for 24 hours
(`auth.DAY_FAILURES`, `DAY_SECONDS`; it counts as a lockout in the row above). Before,
four failures per 15 minutes never locked: 384 guesses a day. Example: four wrong
passwords every 15 minutes and 1 second. Failures 1 to 19 lock nothing; failure 20,
60 minutes and 4 seconds after the first, locks the username for 24 hours. A try is
counted on both keys before its password is checked, so tries that arrive together
cannot each get a guess in before the fifth failure counts. The keys are
`user:<name, lower case>` and `addr:<address>`. A key is forgotten a day after its last
failure; above 100,000 keys only locked keys and keys with a lockout behind them are
kept. When an existing account's username is locked, a built-in
event `login_lockout` (user NULL: admins in the app, and the admins' Discord channel)
says which account and for how long, never the address. A restart of the api clears
every lockout. As built in P15 (the user's answer Q4, 2026-12-19): the lock stays per
username, and `fah users unlock <name>` lifts the lock of one account without a
restart. The command runs in another process than the api and cannot reach the
lockout: it sets `app_user.unlock_requested` (migration 0019); the next login for that
name, right or wrong, takes the request, forgets the username's record and the records
of the addresses whose failed logins for that name were counted in the last day (they
are locked for the same failures), and is then tried as the first. A request made when
nothing was locked is used up the same way. Two-factor login: not now
(decided 2026-12-17, STATUS "User answers").
As built in P09B: the cookie value is `<user_id>:<fingerprint>:<random>`, the
fingerprint being the first 16 hex digits of SHA-256 of the user's password hash, so a
new password ends every session of that user. Every request loads the user: a missing
or disabled user, or a changed password, is a 401.
As built in P15 (the user's answer Q5, 2026-12-19): a logout and disabling an account
end every session of that user on the server. `app_user.session_epoch` (migration 0019)
is counted up by `POST /api/logout` and when an enabled account is disabled (admin
panel or `fah users disable`); the fingerprint is taken of `<password hash>:<epoch>`
(of the password hash alone while the epoch is 0, so the upgrade logged nobody out). A
cookie issued before is a 401 from then on: a copy of a logged-out cookie, the user's
other devices (accepted by the user: logging out on one device logs out on all), and
the old cookies of an account that was disabled and enabled again. A password change
needs no count: the hash is in the fingerprint. Wrong username and wrong password
both answer 401 `wrong username or password` (an unknown name still costs one argon2
check); a disabled user with the right password gets 403 `this account is disabled`.
Usernames are 1 to 32 of `A-Z a-z 0-9 . _ -`, unique ignoring case; passwords at least
12 characters and at most 1024 bytes (also the first admin password of
`fah set-password`, P15). `APP_PASSWORD_HASH` is optional since P09B: at the API start, at each
login and at `fah migrate` it fills the password of an admin whose hash is still empty
(the account migration 0011 creates) and renames it from `admin` to `ADMIN_USERNAME`
(default `admin`); once that account has a password it is never read again. Admins get
the `admin` router: `/api/system`, `/api/jobs`, `/api/diagnostics` and `/api/admin/...`
answer 403 `admin only` to other users. Every user-data endpoint reads and writes the
session user's rows: settings, characters, watchlist, the default house (the user's
`home_house`), the plan (the user's budget and profile), `/api/opportunities`
`settings`, and `mine`/`able` on the crafting endpoints. Opportunities are generated per
house and profile and selected and sized per user (spec 07 section 6b); `craft_calc` and
craft opportunities are read for the user's crafting owner (spec 08 section 4), on the
crafting table, the recipe page and the item's recipe lists. The client address is Caddy's `X-Real-IP` (spec 10 section 3).

**Forced password change (P12).** An account whose password an admin chose (created in
the admin panel or with `fah users add`, or reset there or with `fah users reset`; not an
admin setting their own, and not with `--keep`) has `must_change_password`. While it is
set, every endpoint except `GET /api/session`, `POST /api/password` and
`POST /api/logout` answers 403 `{"error": "password_change_required"}`, admin routes
included; the session and login responses carry `must_change_password`, and the web app
shows only the password step. The user's own change clears it, and must differ from the
given password (422).

**CSRF and rate limits (P09B task 8).** Every `POST`, `PUT`, `PATCH` and `DELETE` under
`/api`, the login included, must carry the header `X-Requested-With: fah` (the web app
sends it on every call); without it the answer is 403 `request refused: missing
X-Requested-With header`. A cross-site form cannot set the header, and a cross-site script
cannot send it without a CORS preflight, which the API never answers. When the request
has an `Origin` header, its host must equal the `Host` header (Caddy passes the client's
`Host` through; the Vite dev proxy is set to keep it), else 403 `request refused:
cross-origin request`. Each logged-in user may make 600 API requests a minute, of which 60
state-changing; over that the answer is 429 with `Retry-After` (counted in memory per
user, fixed one-minute windows). An
unknown `/api/...` path is a JSON 404. The paged lists answer
`{"items", "total", "limit", "offset"}`; `limit` defaults to 50, `order` to `desc`, and
an unknown `sort` is a 400 (on `/api/sku/{id}/book`, whose only sort is checked as a
pattern, a 422). Times are serialized as UTC with a `Z`.

As built in P06 (`fah.api.market`):
- `house` defaults to the `home_house` setting everywhere; a house that is not collected
  is a 400. The exception is `GET /api/watchlist`, where `house=` is only a filter over
  the user's rows: no default, and a house that is not collected answers an empty list.
  An unknown sku is a 404 `no sku N`.
- `market`: rows of `sku_latest` (spec 02 section 2) joined to item and sku. `kind` is
  `commodity` or `gear` (the auctions stream); `q` matches name or suffix (substring,
  `%` and `_` literal), or the item id when it is 1 to 9 ASCII digits (other digit
  characters such as `²` are a name search; P15); `min_sold` compares `sold_per_day`
  (rows without enough history drop out); `watch=true` keeps the house's watchlist.
  Sorts: `value` (default, `mkt_price x qty`), `name`, `min_price`, `mkt_price`, `qty`,
  `chg_24h`, `chg_7d`, `sold_per_day`, `days_supply` (`qty / sold_per_day`, NULL when
  no sales), `quality`, `item_level`; NULLs last in both directions (P15: ascending put
  them first; the same holds for every paged list). `chg_*` are shares (0.05 = +5%).
- `sku/{id}` `stats`: per window (7, 30 days) `sales_rates` (`sufficient` = rates not
  NULL) and the window's flow sums from `sku_hour` (`n_hours` rows, sold certain,
  ambiguous, cancelled, expired, new), as of the newest snapshot of the sku's stream.
  `latest` is NULL when the sku is not listed now; `last_seen` then gives its newest
  listed row.
- `history`: `hour` reads `sku_hour`; above 2,000 hours it is bucketed with `date_bin`
  (`bucket_hours`): min of lowest prices, rounded means of the other prices and of
  quantity, sums of flows. An hourly row also carries `gap_minutes`, the minutes its
  flows cover (the stream's previous snapshot to this one: 60 as a rule, 179 across the
  weekly maintenance, NULL with the flows on a sku's first row and after a gap over 180
  minutes); a bucket carries the sum over its rows that have flows, which is not
  `bucket_hours x 60` (a sku has no row in an hour without listings and flows). The
  chart draws sold per hour, `sold_qty x 60 / gap_minutes`, and no bar where either is
  NULL (P15, B-3: the bar after maintenance held three hours of sales). Example: 6 sold
  in 179 minutes is a bar of 2.01 an hour beside the 2.00 of an hour with 2 sold; a
  4-hour bucket with 24 sold in 240 minutes is 6 an hour
  (`market.test.tsx`, "draws the sold bar as units per hour"). `day` reads `sku_day` (`ts` = the realm day's start, plus
  `day`, `low_mkt`, `high_mkt`; market = close). `auto` (default) is `hour` unless the
  range is over 2,000 hours or starts more than a day before the hourly rows and
  `sku_day` has days there. No `from`: the sku's whole history (the chart's range
  "all", section 2). `hour` then answers all its hourly rows; `auto` answers `day` over
  all its days as soon as `sku_day` has a day before the realm day of the first hourly
  row, or the sku has no hourly row: the hourly rows are kept about 70 days and the days
  for ever (spec 02 section 7), so "all" showed the last 70 to 77 days only, and no
  chart for a sku not listed within them (P15, h2-10). While `sku_day` holds no older
  day the answer is hourly as before. The answer's `from` and `to` are the bounds asked
  for; a bound not given is the first hourly row and the newest hourly row, or in a
  `day` answer the start of the first day answered and, without hourly rows, of the last.
  `from` and `to` are ISO 8601 times or Unix seconds. A value without a zone
  (`2026-12-15T10:00:00`, or the date `2026-12-15`, read as its midnight) is UTC, and
  a value with another offset is turned into UTC, so `from` and `to` of the answer end
  in `Z` like every other time (P15, X-4: a value without a zone was an HTTP 500). A
  value whose offset takes it out of the years 1 to 9999 is a 400.
- `book`: `limit` max 200, `order` defaults to `asc`, the only sort is `price`;
  cumulative figures always count from the cheapest level. Also `total_qty`, `min_price`.
- `houses`: `net_*` = `proceeds(price, cut_bps)` of spec 05 section 1 for one unit.
- `watchlist`: `GET` paged (sorts `added_at`, `name`, `house_id`, then sku and house so
  that one sku watched on two houses has a fixed order, P15; `house=` filters) with
  the latest metrics; `PUT` body `{"sku_id", "house_id"?, "note"?}` (upsert);
  `DELETE ?sku_id=&house=` (404 when not watched).
- Every response carries `Server-Timing: app;dur=<ms>`; API calls over 300 ms are
  logged (`fah.api.app`).

Endpoints (each phase adds its own; names are fixed here):

| Phase | Endpoint | Returns |
|---|---|---|
| P05 | `GET /api/health` | collector status, latest snapshot per stream, database ok |
| P05 | `GET /api/houses` | houses with latest snapshot time |
| P05 | `GET/PUT /api/settings` | all settings, defaults and options; PUT takes a partial object, validates every key and writes all or nothing (422 on a bad value). P12: `options.profiles` gives each risk profile's `min_roi`, `tiers`, `max_position_pct`, `min_profit` as generation runs it (defaults plus the installation's overrides). P14: the key `views` holds the saved views of Market and Flips, `{market: [...], flips: [...]}`, per page up to 12 of `{name, query, hidden}`: a name of 1 to 40 characters (unique per page, case ignored), the page's URL query (filters and sort, up to 400 characters, stored as text) and the ids of the hidden columns |
| P05 | `POST /api/logout`, `GET /api/session` | clear the cookie; `{"authenticated": true, "user": {user_id, username, is_admin}}` for the frontend's session check (P09B adds `user`) |
| P09B | `POST /api/password` | body `{"current", "new"}`: 403 on a wrong current password, 422 under 12 characters; ends the user's other sessions and sets a new cookie. P15 (h1-3): a wrong `current` counts on the username's lockout key like a failed login (the same five in 15 minutes and twenty a day, the same `login_lockout` event); while the username is locked the answer is 429 `too many wrong passwords; try again later` with `Retry-After`, also for the right password; a right `current` clears the record |
| P09B | `GET/POST /api/admin/users`, `PATCH /api/admin/users/{id}`, `GET /api/admin/users/{id}` | admin only. List (user fields, `budget`, `risk_profile`, `home_house`, number of `characters`; never the hash); create `{"username", "password", "is_admin"?}` (201, 409 when taken); change any of `disabled`, `is_admin`, `password` (422 for the admin's own disable or demotion and for the last enabled admin). An admin who sends `password` for their own account is not asked for the current one, gets no `must_change_password`, and ends their own session with it like every other session of theirs: the response sets no new cookie and the next request is a 401 (as built; P15 review). The own-password form of Settings uses `POST /api/password`, which keeps the session; one user's `settings`, `professions`, `options` and today's `plan`, read-only |
| P05 | `GET /api/system` (admin only from P09B) | pipeline version, snapshots per pipeline version, disk, archive and database size, table sizes, last run per job with failures in 24 h, item coverage (cached 10 min), retention |
| P05 | `GET /api/jobs?job=&status=` (admin only from P09B) | `job_run` rows, paged; sort `started_at`, `job`, `status`, `duration` |
| P06 | `GET /api/items/search?q=&house=&limit=` | items by name (substring or trigram) or id, at most 50; each with the sku to open. Order: exact id, exact name, prefix, then similarity, name and item id (P15: the id makes the order of items with one name fixed) |
| P06 | `GET /api/market?house=&class=&subclass=&quality=&q=&kind=&min_sold=&watch=` (P07: `&max_z=&tier=&cycle=`) | market table rows: item, min, market price, quantity, change 24 h and 7 d, sold per day, days of supply; P07 adds `fv`, `fv_cons`, `vol`, `z`, `tier`, `regime`, `slope_7d`, `seas_kind`, `seas_amp`, `seas_consistency`, `tradable`, `insufficient` |
| P06 | `GET /api/market/classes?house=` | item classes and subclasses listed on the house (filter options) |
| P14 | `GET /api/sparks?skus=1,2,3&house=` | the 7-day price line of the rows on screen, one request per house: `{house_id, days: 7, bucket_hours: 4, from, to, series: {"<sku_id>": [[bucket, copper], ...]}, snapshot_ts}`. Reads `sku_hour` over the 7 days ending at the house's newest snapshot; a bucket (0 to 41, the newest hour in 41) is 4 hours and its value the rounded mean of the hours' `mkt_price`; hours without a price are left out, a sku without any has no entry. Up to 200 skus; 400 on a bad, empty or longer list or an unknown house |
| P06 | `GET /api/sku/{id}?house=` | metadata, latest metrics (or last seen), statistics for 7 and 30 days, variants of the item, watched |
| P06 | `GET /api/sku/{id}/history?house=&from=&to=&res=auto\|hour\|day` | series: min, market, median, quantity, sold, expired, cancelled (hour: also ambiguous, new and `gap_minutes`) |
| P06 | `GET /api/sku/{id}/book?house=&limit=&offset=&order=` | price levels with cumulative quantity and cost |
| P06 | `GET /api/sku/{id}/houses` | the same sku on all three houses, lowest and market price net of each house's cut |
| P06 | `GET/PUT/DELETE /api/watchlist` | watchlist |
| P07 | `GET /api/sku/{id}/seasonality?house=` | 168 effects, windows, kind, consistency |
| P07 | `GET /api/sku/{id}/forecast?house=` | quantiles per horizon, skill flags |
| P08 | `GET /api/opportunities?strategy=&house=&min_conf=&sku=` | active opportunities by score with item fields (`house` matches buy or sell house; `sku` for the Item page), counts per strategy, the strategy settings in effect, the houses the user trades on (`houses`), and per house (`snapshots`) the snapshot time its data is complete to (the older of its two streams' newest processed snapshots, spec 07 section 7) with age and `stale` (75 minutes or more). P09B: the session user's rows, selected and sized as in spec 07 section 6b (`sized` true on a row re-planned to the position cap), each with `others` (the counter of other plans). P15: selection and sizing run on all the user's stored rows, and so does the plan; `counts` are of all the user's rows, whatever the filters; `rows` holds the 1,000 best scores at most and `truncated` is true when more matched (before, the stored rows were cut to 1,000 ahead of the per-user selection) |
| P08 | `GET /api/plan` | the daily plan (spec 07 section 6): `buys` (opportunity rows, re-planned to fit, `replanned` flag; P09B: the user's sized rows, each with `others`), `crafts` (P09: craft opportunities share the budget with the buys; since 28 December 2026 with `to_buy`, the cost of what is still to be bought, and with `missing` on each line of `details.shopping` when some of it is held; cut to the goods held, `replanned`, when the rest does not fit; and less what the user made since the snapshot; one with a cooldown carries `cooldown`: `characters`, `waiting`, `ready_at`, `cast_at`, `recipe`, `shared`, since 28 December 2026 `by`, `made` and `full_until`, spec 08 section 4), `cooldowns` (those with somebody waiting, also of crafts that are left out for it), `full` (crafts of which the market takes no more for now: `recipe_id`, `recipe`, `made`, `until`) and `sells` (P10: the open positions with their sell advice, best expected profit first; since 28 December 2026 without the units `kept` for a craft: item fields, `house_id`, `qty`, `held`, `crafts` with `recipe_id`, `recipe`, `crafts`, `qty`, `ready_at`, spec 07 section 6), `totals` (budget; `held`, the cost of the stock held; `used`, `held` plus what the rows take from the budget, P15, for a craft only what is still to be bought; `capital`, the cost of the rows; expected and conservative profit), `skipped` counts; `needs_budget` true and no buys while the budget is 0. P18: `addon_ts`, the time of the newest record of the user's addon, booked or not (spec 13 section 6); null without one, and in the `plan` of `GET /api/admin/users/{id}` |
| P09 | `GET /api/crafting?house=&profession=&mine=&profitable=&min_sold=&q=&basis=` | recipe table (`craft_calc` rows with recipe, profession and product, and `today_price`, `today_revenue`, `today_profit` from spec 08 section 3a, `required_skill` and `able` from spec 08 section 2b; `mine=true` keeps rows with `able`), professions with recipe counts, the user's professions; `basis=today` makes `profitable` mean a positive today profit and sorts by it (default `fair`) |
| P09 | `GET /api/recipes/{id}?house=` | recipe detail: `cooldown` as on a craft row of the plan (null without one, or when the craft misses a rule of the profile), recipe, reagents with item, lowest price, vendor price and the recipes that make them, product, `craft_calc` row, active craft opportunity (since 28 December 2026 with the `shopping` list of its quantity), recipe-item payback, `recipe.required_skill` and `able` (spec 08 section 2b) |
| P09 | `GET /api/items/{id}/recipes?house=` | Item page (`id` from 1 to 2,147,483,647, else 422; an unknown item answers empty lists): `made_by` and `used_in` recipes with their numbers on the house; `teaches` for a recipe item (`<Prefix>: <recipe name>`, class Recipe): the recipes it teaches, its lowest price on the house and the crafts to pay it back |
| P10 | `GET /api/trades?sku=&house=&side=&strategy=&from=&to=` (paged, newest first) | the ledger with item fields; per trade `realized` (profit booked by a sale), `craft_cost` (a crafted product's cost) and `cut_computed` (true when the stored cut is the one the API computes from the total and the house, false when the user typed another) |
| P10 | `POST /api/trades`, `PUT /api/trades/{id}`, `DELETE /api/trades/{id}` | log, edit, delete a trade (an `{id}` that is not a number is a 404); every write replays the whole ledger first and a change that breaks it (selling more than held) is a 400 naming the trade. POST: `opp_id` keeps the prediction (`trade_advice`) and fills `strategy`; for a flip the trade must be of the opportunity's sku, and a buy on its buy house, else 400 (the link feeds advice scoring and the units other users no longer see, spec 07 section 6b); `move_to` follows a buy with a move (a route); a `move` is at cost and needs no `unit_price` or `total` (the form shows no price for it). Limits, for the form and the CSV import alike: `qty` up to 10^7, `unit_price`, `total` and `cut` up to 10^15 copper (a computed total included); a `unit_price` and a `total` given together must agree (the total is `unit_price * qty`, or the unit price is the total per unit rounded half up), else 400. PUT: an edit keeps the trade's `opp_id`; the body's is ignored. A PUT without `ts` keeps the trade's time (POST without `ts`: now). POST and PUT: a sale without `cut` gets `cut(total)` of its house (spec 05 section 1), so a PUT without `cut` computes the cut again from the new total and house; a `cut` in the body is stored as typed. P18: a PUT of a trade that the import wrote (`source` `addon` or `addon-fill`) makes it `form`, the user's own statement, which no booking makes again (spec 13 section 3.8), and the move that was logged with a purchase (`move_to`, or a plan that the import linked: same second, item, house and units) follows an edit of the purchase. DELETE of a craft row deletes the whole craft (`batch`) and the crafts that were logged with it (`made_for`, section 3 "Crafting"), P18: of a purchase also the move that was logged with it, of a sale to a merchant also the row that the import wrote for it on the other house (`vendor_sell`, `source` `addon`; spec 13 section 3.7); `deleted` lists every id |
| P10 | `POST /api/trades/craft` | "crafted k of recipe": `craft_in` per reagent, one `craft_out` (body `recipe_id`, `crafts`, optional `product_qty`, `house_id`, `ts`, `opp_id`); a vendor-sold reagent not held (with `opp_id` also one that is held for another row) is bought first at its vendor price; one that the user's professions make of goods held gets its craft logged first (28 December 2026, section 3 "Crafting"); with `opp_id` it takes the goods that the daily plan has put into its row (section 3 "Crafting"); any other missing reagent is a 400 that names what is needed, what is held and the way out. The answer: `trade_ids`, `batch`, and `made`, the crafts logged in addition (`recipe_id`, `recipe`, `crafts`, `batch`, `item_id`, `name`, `qty`, `used`: `item_id`, `name`, `qty`). "Held" is the stock at the craft's time or the stock now, whichever is smaller (a reagent bought after a back-dated craft did not go into it). `opp_id` is the craft plan the user followed: it must be a craft opportunity of this recipe that the user can see (else 400), and its prediction is kept on the product row (`trade_advice`), as POST `/api/trades` keeps it on a buy |
| P10 | `GET /api/trades/export`, `POST /api/trades/import?dry_run=` | CSV (columns in `fah.ledger.csvio`); import appends, all rows or none, errors per line, with the limits and checks of the form (quantity, money, a unit price and a total that agree, no time in the future); `dry_run` writes nothing. The file has at most 5,000,000 bytes (413 `CSV larger than 5 MB`; `request body too large` above 6,000,000). A second import of the same user waits until the first is done; after 25 seconds, or when a third one comes, it gets the 503 of `POST /api/addon/upload`. The answer's `duplicates` counts the rows of the file that the ledger already holds (same time, house, sku, side, quantity and total; a row counts once per matching ledger row); they are appended all the same, and the page shows the count after "Check". Export writes an apostrophe before a text cell (`item_name`, `note`, `source`) that starts with `=`, `+`, `-`, `@`, a tab or a carriage return, so that a spreadsheet does not run it as a formula; import takes it off again |
| P10 | `GET /api/positions` | open positions with value (liquidation, fair), sell advice (spec 07 section 5), totals, wallet and net worth; `snapshots` as in `/api/opportunities`, for the houses that hold a position (the prices, values and advice are built on that book). P18: `addon_ts` as in `/api/plan`, null when `?user=` names another user |
| P10 | `GET /api/pnl?from=&to=&group=day\|item\|strategy\|house` | realized profit rows and `total` (realm days; default the last 30). A row has `qty`, `proceeds`, `cost` (of the units sold, and the lost deposits), `deposits_lost` (the part of `cost` that is lost deposits), `profit` (`proceeds - cost`) and `trades` |
| P10 | `GET /api/networth?from=&to=`, `GET/PUT /api/wallet` | net worth per realm day; the wallet gold entered (`{"copper"}`) and its estimate now |
| P10 | `GET /api/advice-scores` | the opportunities the user acted on ("I bought this" and "I crafted this" from a plan, `trade_advice`, the first per `opp_id`): units bought and sold, the prediction scaled to the units sold (`exp_profit * sold / units`, rounded half up; `units` = what the plan advised in units, for a craft what its crafts make, section 3 "Advice scores"), realized profit, `error`, predicted and real days held, `done`; `totals` over rows with sales (P16 reads the same pairs) |
| P10 | `?user=` on the GET endpoints above | admins only: another user's ledger, read-only (P09B decision 2) |
| P11 | `GET/POST/PUT/DELETE /api/alerts`, `GET /api/alerts/events` | alert rules and history |
| P12 | `GET /api/onboarding` | the user's `onboarding` setting as `state`, `steps` (`id`, `kind` setup or action, `done` computed from the data: see section 2), `open`, `show_wizard`, `show_card` |
| P12 | `GET /api/readiness?house=` | days of history on the house (default the home house) between its first and newest processed snapshot, `milestones` (`id`, `days`, `reached`) with the day counts of the analytics constants, `next`, and `rules` (the per-item sufficiency constants: `covered_min`, `fv_min_days`, `fv_days`, `vol_min_points`, `rate_min_hours`, `min_daily_days`, `min_weekly_days`) |
| P12 | `GET /api/help/values` | every value a help article names, as display text keyed by name (`{"values": {...}}`): read from the analytics, strategy, alert and lifecycle constants (`fah.api.help.code_values`) and the `house` table (`cut_<house>`, `deposit_mult_<house>`, `house_<house>`) |
| P12 | `POST /api/feedback` | a problem report `{"body", "page"?}` (body 1 to 4000 characters after trimming, page cut to 200); 201 with `feedback_id`; at most `FEEDBACK_PER_HOUR` (5) per user an hour, then 429 with `Retry-After`. Adds a built-in `feedback` alert event (admins only; the admins' Discord channel gets one line with the number of open reports and a link, never the text) |
| P12 | `GET /api/admin/feedback?resolved=`, `PATCH /api/admin/feedback/{id}` | admin only: reports newest first (at most 200) with `username`, and `open`; `{"resolved": bool}` |
| P16 | `GET /api/backtests` | the 100 newest finished backtests: window, profile, changed settings, strategies, home house, budget, `certain_only`, `own_recipes`, `standard` (stands for the advice, spec 11 section 5), `preliminary`, totals of the whole window; `outdated`, the number of runs left out because their simulator had a defect |
| P16 | `GET /api/backtests/{run_id}` | one run with its report (spec 11 section 3): the parts `all`, `tune`, `test`, `pause`, `steady` with total and groups per strategy and tier, calibration, equity curve (at most about 600 points), `min_trades`, `tune_share`; 404 for an unknown or outdated run |
| P16 | `GET /api/model-quality` | the newest weekly forecast check per house (spec 06 section 5) with its limits, the sales estimate against logged sales (spec 11 section 6; counts and shares over all users, no sale of anybody), the track record stored and proposed for the user's home house, the settings in effect |
| P18 | `GET /api/addon/download` | the in-game addon as `ForeverAHTrader-<version>.zip` (spec 12 section 11), made at each request from the files in `ADDON_DIR`: one folder, hidden files left out, the version from its `.toc`, the same bytes for the same files. It takes no parameter. 404 `the addon is not on this server` when the folder, the `.toc` or a usable version is missing or cannot be read |
| P18 | `POST /api/addon/upload` | stores the addon's saved file (spec 13 section 1), which is the body as it is, up to 8,000,000 bytes (413 `request body too large` above): the `damaged` parts, the records that were `new`, `known`, `changed`, `too_old`, `skipped` (per reason) or `left_over`, and `characters` with what became of each. 400 with the reason when nothing of the file can be stored. This endpoint and the five below read no `?user=` and work on one request at a time over all users, in the order in which they came: one that has waited 25 seconds, or whose user sends the same again meanwhile, gets 503 `another import is running; try again in a moment` with `Retry-After: 10`. A second file of the same user waits until the first is done, and so does a second booking |
| P18 | `GET /api/addon/inbox` | what the records propose (spec 13 sections 3 to 5), made anew at each request: `rev`, `characters`, `missing` periods, `questions`, `entries`, the units without a known purchase (`unknown`), `stock`, `gold`, `not_booked` with reasons, the last `bookings`; `items` has every item the answer names |
| P18 | `POST /api/addon/book?dry_run=` | books the answers to that list (`rev`, `answers` per entry, `costs`, `stock`, `wallet`; at most 5,000,000 bytes, 413 above) as one change of the ledger: `booking`, its number, null when there is nothing to undo (the answers to the entries wrote, changed and linked no trade; what was left out, the stock rows and the gold are written all the same), and `entries`, how many of them it booked. `dry_run=true` writes nothing and answers the trades that it would write, change and delete, or `refused`. 409 `the list has changed; load it again` when `rev` is not that of the list now. 400 and nothing written: a body that is not such an object; an answer that cannot be booked, with the `key` of its entry; a change the ledger refuses, with the `trade` at which it does |
| P18 | `POST /api/addon/undo` | takes back a booking (`{"booking", "at"}`) or puts entries of `not_booked` back into the list (`{"keys"}`); `opened` counts the records that are open again. 404 `no such booking`, `no such entry`; 409 as above when `at` is not the time of that booking, because numbers are used again; 400 `this booking is too old to undo; delete its trades in the ledger`; 400 with `trade` as above |
| P18 | `PUT /api/addon/characters/{guid}` | `{"include": bool}`: whether the character's records are read; 404 `no such character` |
| P18 | `DELETE /api/addon/data` | deletes the user's records and characters, `{"deleted": n}` records; the trades and what they rest on (`addon_trade`) stay |
| P05 | `GET /api/diagnostics?name=&house=&latest=` (admin only from P09B) | diagnostics (spec 04 section 5); by default the newest row per name and house; sort `run_at`, `name`, `house_id` |

## 2. Web app (`frontend/`)

Dark theme, desktop first, usable on a phone; the look is defined in section 2a (P14).
Shared components: gold amount
(`12g 34s 56c`, coloured), item link with icon and quality colour (on hover it shows the stored Wowhead
tooltip, styled by our own CSS; spec 01 section 5; fetched on the first hover), snapshot-age badge
(green under 75 minutes, amber at 75 minutes or more), confidence meter, "estimated" marker on every
sales-derived number, "not enough history" placeholder.

| Page | Phase | Content |
|---|---|---|
| Login | P05 | password form; from P09B username and password |
| Dashboard | P05, grows | from P14 "Today's plan": the hero (date, home house, snapshot ages; expected profit, capital used against the budget, conservative profit, actions still to do), then the buy, craft and sell lists as action rows (tick box, icon, name and the limit-order sentence, 7-day line, cost or held, profit, confidence; a click opens the full plan; ticking opens the prefilled trade form and the tick is set when it is saved; ticks last the realm day and live in the browser; P15: the tick of a buy is for one offer, see "As built in P15" below; P18: the sell list shows its first ten rows and "Show all N", spec 07 section 6), one "Copy shopping list" for buys and crafts; then profit (today, 7 and 30 days, net worth with its line) and recent alerts; a system strip (collector, streams fresh, and for admins disk, failed jobs and item coverage) that opens to the per-stream list. The "getting started" card shows until it is dismissed, the data-readiness card while a milestone is still ahead |
| Market | P06 | filterable, sortable table of all skus on the chosen house; from P14 a 7-day price line per row (`/api/sparks`, one request for the page) and saved views (the views menu saves, applies and deletes named sets of filters, sort and hidden columns). The page has no search box of its own: the top bar's search finds items |
| Item | P06, grows | header (prices, fair value, z, tier, regime); price chart (market price, lowest price, fair value band; sold and listed quantity as bars; range 24 h, 7 d, 30 d, all); order book depth chart and table; the three houses side by side; from P07 the hour-by-weekday heat map with best buy and sell windows and the forecast fan; from P08 current opportunities for the item; from P09 "used in" and "made by"; from P10 my position and trades. P14 order: header (icon, name, house, Watch, Alert me, the market price as the display number, chips for the 24 h and 7 d change, tier, z and regime, the facts lowest, fair value, conservative, sold per day, listed, supply, vendor price); the price chart (section 2a); a section bar; the plan cards; weekly pattern and forecast; order book and the three houses; statistics (with median price, hourly volatility and covered days); my position with the trades in the item; crafting |
| Flips | P08 | opportunities table by strategy with filters; a row expands to the plan: buy up to N at or below X, list at Y for duration D, expected and conservative profit, reasons, flags; button "I bought this" opens the trade form prefilled; from P14 the best-scored plan under the filters said in full above the table, a 7-day line per row (the price where the plan sells) and saved views as on Market; Return and Score start hidden (both are in the row's plan) |
| Crafting | P09 | recipe table and recipe detail (spec 08 section 5) |
| Inventory | P10 | positions with sell advice, trade ledger, profit and loss by day, item and strategy, net worth chart |
| Import | P18 | trades from the in-game addon (admin only, in trial) or from a CSV file; see "As built in P18" below |
| Alerts | P11 | rules, history, channel test button |
| Help | P12 | articles per page, glossary, questions and answers, what's new, problem report, search; the "how recommendations work" page is one of the articles |
| Model | P16 | backtest results per strategy and tier, forecast calibration, sales-inference check against own trades; see "As built in P16" below |
| System | P04, grows | diagnostics, job runs, disk use, pipeline version; admins only from P09B |
| Users | P09B | admin only: accounts (create, reset password, enable or disable, make admin) and a read-only view of one user's settings, characters and plan |
| Settings | P05, grows | home house, budget, risk profile, characters with their professions, sub-crafting, time zone; from P09B the user's own, plus a password change; from P11 alert settings (quiet hours, daily plan times, digest, whether my alerts go to my Discord channel, or one sentence in place of the switch when the admin has set up no channel for the account) |

Settings keys (P05; later phases add theirs): `home_house` (one of `FAH_HOUSES`, default
111), `budget` (integer copper 0 to 10^15, default 0), `risk_profile` (`conservative`,
`balanced`, `aggressive`; default `balanced`), `time_zone` (IANA name, default
`Europe/Berlin`), `trade_blackwater` (boolean, default false; spec 07 section 4; added
2026-12-24). A stored value that stops validating reads as its default. P09 adds
`characters` (list of at most 50 `{name, house_id, professions}`: name 1 to 40 characters
after trimming, unique ignoring case; `house_id` one of `FAH_HOUSES`; `professions` at most
20 `{id, skill}` with id 1 to 2^31-1 and skill 1 to 300 or null, merged per id; default
empty; P15: the check compares names with Python's `casefold()` and the table's unique
index with `lower(name)`, and two names only the index takes for one, such as `İ` and
`i`, are a 422 `two characters have the same name` with nothing written) and
`allow_subcraft` (boolean, default true) and `cooldowns_ready` (boolean, default false; spec 08
section 2). P12 adds `onboarding`: `{wizard_done, dismissed, confirmed, seen_news}`, two
booleans, a list of the steps the user ticked by hand (only `house`, `risk_profile`,
`notifications`, `plan`: the others follow the data) and the date YYYY-MM-DD of the newest
"what's new" entry opened, or null; default all false, empty and null. Saving `characters`, `allow_subcraft` or `cooldowns_ready` recalculates the
home house's recipes at once (`recalculated` in the response); otherwise the job waits for
the next snapshot. The user's professions are the union over the
characters who craft for the home house (entered for it or for Blackwater, spec 08 section 2;
until 28 December 2026 over all), the highest skill each (a skill beats none); `GET /api/settings` returns them
as `professions` (read-only) and the profession list as `options.professions`; `PUT` returns
`settings` and `professions`.

Gold amounts read `12g 34s 56c`: leading zero units are dropped, later units are padded
to two digits (`1s 00c`, `1g 00s 00c`), gold is grouped (`1,234g 00s 00c`), negatives
lead with `-`; 0 is `0c`. A compact form shows gold only from 1,000 gold. Typed gold
input accepts `1500`, `1,500`, `12.5` (up to four decimals) or `12g 34s 56c` and is parsed
to copper without floats. A comma is read only where it groups thousands (`1,500`,
`1,234,567.5`, `1,234g 50s`: a first group of 1 to 3 digits that does not start with 0,
then groups of 3). Any other comma is refused, so a comma typed as the decimal sign is
neither a decimal nor dropped: `12,5` is not 12.5 gold and not 125 gold, `0,07` and
`0,500` are refused too (P15, the user's answer Q1; before, every comma was dropped and
`1,5` was saved as 15 gold). The form then says "Use a point for decimals (12.5); a comma
only groups thousands (1,500)" and saves nothing: the trade form (price and cut), the
wallet form, the rule dialog of Alerts (price, minimum profit), Settings (budget, digest
profit) and the wizard (budget, wallet). An amount above 10^15 copper, the most the API
stores, is refused as well ("Too much: 100,000,000,000 gold at most"), so every parsed
amount is an exact integer. The hidden page `/dev/components` shows every shared component.

Charts use ECharts. Series longer than 2,000 points are downsampled by the API (`res`).

As built in P06: the Market filters, sort and page live in the URL (`house`, `class`,
`subclass`, `quality`, `q`, `kind`, `min_sold`, `watch`, `sort`, `order`, `page`); presets
"Liquid commodities" (`kind=commodity`, `min_sold=20`, sorted by sold per day) and "My
watchlist". On phones the table starts with item, market price, 24 h change and sold
per day (the column chooser adds the rest). The Item page (`/item/:skuId?house=`) shows
the header, a variant picker and table when the item has several skus, the price chart
(needs two priced points in the range, else "not enough history"), the three houses
(lowest, market, both net of cut), the order book (depth chart to 3x the lowest price,
first 25 levels), raw statistics and dashed slots for P07 to P10. Every "est." marker
opens the spec 04 section 8 biases. Item icons are `/icons/{icon}.jpg`. A search box
(name or id) sits in the Market and Item headers.
As built in P07: statistics come from `sku_stats` (spec 06), LEFT JOINed, so a sku the
job has not seen has NULL `tier` and values. Market filters `max_z` (z below), `tier`
(letters, `AB` = A or B), `cycle` (`any`, `daily`, `weekly`: a tradable cycle, spec 06
section 4); sorts `fv`, `z`, `tier`, `seas_amp` put rows without the value last in both
directions. Presets "Cheap against fair value" (`max_z=-1.5&tier=AB`, sorted by z
ascending) and "Strong weekly cycle" (`cycle=weekly`, sorted by `seas_amp`). Columns fair
value, z, tier (with ∿ for a tradable cycle) and cycle swing (shown with the cycle
filter). Sku detail has `analytics` (the `sku_stats` row with `regime`, `tradable`,
`insufficient`, `forecast_skill`; null when not computed). `seasonality` returns the 168
effects (log units, index 0 = Monday 00:00 realm time) with `n`, `kind`, `cycle_hours`,
`buy_how`, `sell_how`, `window_hours`, `amp`, `consistency`, `tradable`; `kind` null and no
effects when there is no profile. `forecast` returns per horizon `target_ts`, `model`,
`naive` and `skill`. Item page: tier, z and regime chips, fair and conservative value
("not enough history" per failed rule); fair value line and band on the price chart; the
heat map (diverging blue to orange, buy window outlined blue, sell orange) shifted into
the browser's time zone when it differs from realm time by whole hours, else in realm
time, labelled "Weekly pattern" or "Daily pattern"; the fan uses the model's quantiles
only for horizons with skill and the naive band elsewhere, with the "no forecast skill"
note when no horizon has skill.
As built in P08: Flips (`/flips`) keeps `strategy`, `house`, `min_conf` and `q` (item
name, filtered in the browser) in the URL; tabs All and one per strategy with counts
(crafting from P09); a row click expands the plan (the plan sentence as a limit order,
expected and conservative profit, days to sell, sale chance, deposit, the conservative
case, reasons, flags in words, a travel note for routes); "I bought this" is disabled
until P10. "Copy shopping list" copies `Item name; quantity; max price` lines for the rows
shown; with something to buy on more than one house, each house's lines follow a `# House` line.
`trade_blackwater` off (the answer's `houses` is the home house alone): Flips has no
Cross-house chip, no house filter and no age of the other houses, except while an address
or saved view still filters by one of them; an empty list says that these trades are
switched off, with a link to Settings. Settings shows the switch under the risk profile,
and not when the home house is Blackwater.
Snapshot ages per house head the Flips page, the plan card and the Item card; a warning
shows when a house the listed plans use is stale. Since 2026-12-21 a row carries a "New"
chip when its `first_seen` (spec 02) is later than the user's visit before this one. A visit
goes on while the list was on screen within the last 30 minutes, so a reload keeps the
chips and a tab left open overnight starts a new visit; `localStorage` `fah.flips.visit`
holds `{before, seen}` and is shared by the browser's tabs (`nextVisit`).
Without an earlier visit the rows that came with the newest run are new. The column
"Since" (hidden at first) shows the age of `first_seen` and sorts by it. The dashboard's plan card shows
budget, capital used, expected and conservative profit, the buy list (re-planned rows
marked "resized") and the skipped counts. The Item page's Opportunities card lists the
sku's plans; the order book's depth chart marks `break_even` of the cheapest unit and
the buy limit of an opportunity on that house. `GET /api/sku/{id}/book` returns
`cut_bps` and `break_even` (spec 05 section 2, of `min_price`). The explain page is
`/help/how-recommendations-work`. Item links open a hover card after 250 ms with the
sku's tooltip (`GET /api/sku/{id}/tooltip`, cached an hour); none when `html` is null;
a line names a random suffix whose stats the item's tooltip lacks. The Item page header
shows the same card on hover of its icon and title.
As built in P09: Crafting (`/crafting`) keeps `house`, `profession`, `mine`, `profitable`,
`min_sold` and `q` in the URL; columns recipe (with the product link), profession, cost of
one craft, sells for, profit per craft, crafts (`best_qty`), total profit, sold per day
(est.), flags (no market, incomplete, cooldown, vendors sell it, floods market); sorted by
total profit.
The recipe page (`/crafting/:id?house=`) shows the product (list price, fair value, tier,
sold per day, lowest listed, units ahead, listing length, sale chance, days to sell), the
profit figures with the stop reason in words, the active craft opportunity or why there is
none, the recipe-item payback, the reagent table (per craft, needed, source, unit cost,
total, limit, make or buy with every source's cost, sub-crafts indented under their
reagent, "made by" links), the cost curve (cost, revenue, profit in gold against crafts,
best quantity marked) and the shopping list with a copy button, headed "Shopping list for N
crafts" (28 December 2026: those of the active opportunity, else the best quantity). Crafts that
pass the rules and have to wait (`waitTexts` in `lib/crafting.ts`) are named with the reason: on the
recipe's page, below the plan's crafts and, when nothing else is listed, below the Flips table.
The cooldown says until when and its source ("Read from the logged crafts.", "Read from the casts
the addon recorded.", or both); a full market says how many were made in two days and when the
next one fits. An empty craft list then says "Nothing to craft right now: a craft that passes the
rules has to wait, ..." and not that no craft passes them. A cooldown shows as a
badge on the table and the recipe page. Flips has the Crafting tab; a craft row expands to
"Buy the reagents below ..., craft k x recipe, then list u at s each for D" with the
shopping list table and an "Open recipe" link. "Copy shopping list" expands a craft row
into its auction-house reagents (one line per item; the same item from several rows is
merged, quantities added, the higher limit kept; P15: "the same item" is the item, not
its name: a reagent by item id, a flip by its sku when it has a bonus key, so two rolls
of one name stay two lines, each under its own limit) and lists vendor reagents after a
`# Vendor` line. In the daily plan (28 December 2026) a craft's row knows what the user holds
(spec 07 section 6): "Buy what you still need ..." or "You hold all the reagents ...: craft ...",
the table says "Still to buy: 4 of 15", both copy buttons leave out what is held, and with
nothing to buy they are off. `GET /api/opportunities` and `/api/plan` add `name`, `quality`, `icon`
and `sku_id` to each craft shopping line. The dashboard plan lists crafts in their own
table under the buys. The Item page's Crafting card lists "Made by" and the best 15 of
"Used in", and for a recipe item what it teaches and its payback. Settings edits the
characters (name, house, professions with optional skill) and shows the union used for
crafting. Later in P09: a "Prices from" select on the Crafting page (`basis` in the URL):
"History (fair value)" shows sells for, profit per craft, crafts and total profit;
"Today's lowest listing" swaps them for list price, revenue and profit per craft at
today's lowest listing (spec 08 section 3a), under a warning that it is not a
recommendation. When no recipe has a history-based price yet, a note says that prices need
about 3 days of history and points to that select. The recipe page shows the today
estimate in its Profit card. The two sourcing switches ("Craft reagents myself when that
is cheaper" = `allow_subcraft`, "My cooldowns are up" = `cooldowns_ready`) sit at the top of
the Crafting page and save at once; the Settings page no longer has them.
As built in P09B (first session): the login form asks for the username; the sidebar
shows "Signed in as <name>"; System and Users are in the navigation of admins only, and
their routes render the not-found page for other users. Users (`/admin`) lists the
accounts (state badges, budget, profile, home house, characters, last login) with
"Reset password", "Make admin"/"Remove admin" and "Enable"/"Disable" (the admin's own
row cannot be demoted or disabled) and a "New account" form; a name opens
`/admin/users/:id`, the read-only settings, characters and daily plan of that user.
Settings has a Password card (current, new, repeat; 12 characters or more).
P09B, second session: rows on Flips, the daily plan (Dashboard and the admin's view) and
the Crafting table show a badge "in N other plans" when other active users have the same
deal in their plan (`others` > 0, spec 07 section 6b); nothing when N is 0.
As built in P10 (frontend): Inventory (`/inventory`) shows totals (net worth, wallet
estimate with "enter"/"update", positions at cost, if sold now, at fair value,
unrealized), the positions table (the age of each house's prices as chips above it;
held, average cost, cost basis, unrealized, the advice
as "Sell now / List at fair value / Wait for the peak / Vendor it: price · duration" with
the reason and flags `below cost`, `falling market`, `no history`, `deposit unknown`
(hover: the sentence the flips show for that flag), expected profit, a
"Sold" button that opens the sale form prefilled with the quantity and the advised price;
a row opens every option valued), the net worth chart (net worth, wallet, positions),
realized profit by day (bars; 7, 30, 90 or 365 days) with by-item and by-strategy tables
(units, proceeds, lost deposits, profit; side by side from 1,400 px on, below that one
under the other, because the five columns need the width),
"Advice against outcome" (`/api/advice-scores`), and the ledger (filter by type, paged,
edit and delete; a craft row deletes the whole craft, craft rows are not edited), with
Log trade, CSV Import (Check = dry run, then Import; after Check a warning names the
rows that are already in the ledger; from P18 on a page of its own) and Export. The trade form (a dialog)
has item search, type, house (and to-house for a move), quantity, price each or total in
typed gold, cut for sales (empty = computed), time (empty = now), strategy and note.
Editing a trade prefills the form with the stored values, except the cut: a computed cut
(`cut_computed`) is left empty, so a changed price, quantity or house gets its cut
computed again; only a cut the user typed is shown and sent back. The time is shown to
the minute and sent only when the user changed it, so an edit of anything else leaves the
trade at its stored second (the ledger is ordered by time).
"I bought this" on a flip row prefills the plan's quantity, the plan's limit as the price
each (not the plan's cost as a total: a user who bought fewer units changes only the
quantity; the line under the title names the plan's cost) and the buy house, keeps
`opp_id` and, for a route, moves the units to the sell house; a craft row and the recipe
page have "I crafted this" (`POST /api/trades/craft`, the missing reagent named in the
form; since 28 December 2026 it opens with the number of crafts that is advised, 1 where nothing
is, and a message names the crafts that were logged along with it, section 3). The Item page has "My position" (positions, trades, Log trade) and the average cost
of the units held on the house as a dashed line on the price chart. The dashboard has
"Profit and net worth" (realized today, 7 and 30 realm days, net worth) and the plan's
Sell list with "Sold". Admins open a user's inventory read-only at
`/admin/users/:id/inventory`. Rows of `/api/opportunities` and `/api/plan` carry `taken`
when other users bought from the same book (spec 07 section 6b).
As built in P12 (first session): an account with `must_change_password` sees only a
password page (given password, new, repeat; sign out). Then, until `onboarding.wizard_done`,
every page leads to the setup wizard `/welcome` (outside the page frame; the app waits for
`GET /api/onboarding` before rendering a page): 1 home house and time zone (the browser's
zone preselected until the step is done), 2 budget (empty = 0 = not set) and risk profile
(conservative preselected until the profile step is done; each profile described from
`options.profiles`, with the per-item cap `floor(max_position_pct x budget)`), 3 characters
(the Settings editor), 4 optional wallet gold, one daily plan time and the Discord switch,
5 what next. Each step saves with one `PUT /api/settings` that also confirms its step;
every step but the last can be skipped, and "Skip setup" ends the wizard. Settings and the
card link to `/welcome` again. The steps and their rules (`fah.api.onboarding`): `house`
(home house or time zone saved, or confirmed), `budget` (above 0), `risk_profile` (saved
or confirmed), `characters` (a character with a profession), `wallet` (a wallet entry),
`notifications` (an alert rule, saved `briefing_times` or `discord`, or confirmed); first
actions `plan` (confirmed by following the card's link), `trade` (a trade logged), `alert`
(an alert rule). The Dashboard's "Getting started" card lists them, ticked from the data,
until dismissed or all done; beside it "Price history" lists the readiness milestones (from
the start: prices, books, vendor flips, crafting at today's listing; then sales rates and
tiers, fair value with dip and route flips and crafting at fair value, the full fair-value
window, daily and weekly cycles) with the days still to go. Flips (no rows), Crafting (no
fair value yet) and the Item page's Opportunities card (none) add one readiness line; the
Item page names the per-item rules from `rules`. A unit test fails on a phase number in any
string of the frontend source or the help Markdown.
As built in P14 (last session): Crafting's table sits in a card; its introduction and
sort note are the "i" in the table's toolbar. Flips says the profile's rules (tiers,
minimum return and profit, budget, the link to Settings and to the explain page) in the "i"
beside the eyebrow "<profile> profile · N opportunities". Market's column notes are the "i"
in its table's toolbar. Inventory and Recipe have a section bar (Inventory: totals,
positions, net worth, profit, advice, ledger; Recipe: product, profit, reagents, cost
curve, shopping list; on Recipe only when the recipe has a calculation).
As built in P12 (second session): Help (`/help`, in the navigation of every user) lists
the articles (`frontend/src/help/*.md`, registered in `frontend/src/help/index.ts`) with a
search over titles, summaries and every `##`/`###` heading (glossary terms, questions);
`/help/:slug` renders one with `react-markdown` (no raw HTML), `## Heading {#id}` sets an
anchor. Numbers are `{{key}}` placeholders filled from `GET /api/help/values` or, for the
web app's own constants, `APP_VALUES` (`app_` keys); tests fail on a key nobody serves, a
link to a missing article or section, a page of the navigation without an article, and
`TIER_HELP`/`REGIME_HELP` text that differs from `stats.TierThresholds` and
`stats.REGIME_BAND`. Every `PageHeader` shows "?" linking the page's article (by path,
`PAGE_HELP`); the tier badges, the confidence meter and the "est." popover link the
glossary. What's new (`whats-new.md`, `## YYYY-MM-DD · title` entries) puts a dot on the
Help entry until opened, which stores the newest date in `onboarding.seen_news`. "Report a
problem" (menu and help pages) opens `/help/report?from=<page>`; admins read the reports
at `/admin/feedback` (a button on Users with the open count) and mark them resolved. The
"getting started" article shows the card even when dismissed.
As built in P15 (the code review of the pages' logic): a page that throws while it renders
shows "Something went wrong on this page" with "Reload" and a link to the Dashboard, not
a blank screen, and never the error's own text (`components/ErrorBoundary.tsx`: one
boundary around the routes and one around the page inside the frame, so the navigation
stays; opening another page leaves the message). Settings: the form holds only the
user's unsaved changes, laid over the stored settings, so a field the user did not touch
follows a change made in another tab and does not make the form "changed"; Save sends
only the changed keys of the ones the page edits (`home_house`, `budget`, `risk_profile`,
`trade_blackwater`, `time_zone`, `characters`, `quiet_hours`, `briefing_times`, `digest`,
`digest_min_profit`, `digest_min_confidence`, `discord`), never `views`, `onboarding`, `allow_subcraft` or
`cooldowns_ready` (before, it sent its copy of all keys from the moment the page was
opened, which deleted a view saved meanwhile and recalculated the recipes on every save).
A settings save, on Settings and in the wizard, marks every cached answer but the
settings and the session as out of date (`settingsSaved` in `lib/queries.ts`): the plan
and the opportunities follow the budget and the profile, the sell advice the profile,
every request without a house the home house. The session gate: only "not signed in"
leads to the login page, that is a 401 from any request (cache cleared, `next` kept) or a
first session check that the API refused. A later check of a session that was read once
may fail (502 while the API restarts, no network) without consequence: the page and the
cache stay, the check runs again at the next focus. A first check that gets no answer
shows "The server does not answer" with "Try again", not the login form. The login page
clears the whole cache on success, so the next user never starts from answers a previous
user left in an open tab, and it says "Wrong username or password" only on the API's
answer (no answer or a 5xx: "The server does not answer. Try again in a minute."). Log
out (the frame and the password page): the cache is cleared and the login page shown only
after `POST /api/logout` succeeded; when it fails the page stays and says "Could not sign
out. You are still signed in. Try again."; a 401 from it means the session had ended and
takes the 401 path. A mutation whose page words its own error carries `meta: OWN_ERROR`
and gets no global error toast (login, logout). A ledger write (trade, craft, wallet,
delete) and an alert rule write also mark `GET /api/onboarding` as out of date, so the
"getting started" card ticks "Log your first trade", "Enter the gold you have" and "Set
your first alert" at once. It marks every answer that rests on the ledger: positions, profit
and scores (`ledger`), the plan, the opportunities, the crafting table, since 28 December 2026
also the recipe's page (its recommendation and cooldown) and the admin's view of a plan. The Dashboard's ticks (the user's answer Q12): the tick of a
buy row is stored under house, sku and the row's `snapshot_ts`, the three the API matches
a logged purchase to its row by (spec 07 section 6), so it stays on the row the user
bought from until the next snapshot, and a row the plan offers for the same item from a
later snapshot is open. The old tick still counts in "N of M done" (a ticked row that left
the plan always did). Example: a buy ticked on the row of 05:02; the plan of 06:02 offers
the item again: that row is open and "1 of 1 done" becomes "1 of 2 done". A craft
with a cooldown (2026-12-26) has the tick of its offer, too: house, recipe, the newest craft that
started the cooldown and how many wait (`craftKey`). The API leaves out what was logged, so
after one of two casts the row says "Craft 1", is open, and "To do" says "1 of 2 done". Such a row
is always still to do (28 December 2026): a stored tick for it is of a craft that was deleted
since, and the count, the box and the click pass it over (`validTicks`). Other
crafts and sales keep one tick per house and recipe or item for the realm day, as before (a
tick stored before this change, without a snapshot, counts as done and is on no row). What was
logged of such a craft is off its row until the next snapshot (28 December 2026, spec 07
section 6). It gets its tick when all of the row was logged, and the tick counts as done although
the row is gone.
Flips: when `GET /api/opportunities` answers `truncated`, the eyebrow adds "The best N
are shown." after the count (N = the rows of the answer, 1,000); the count is grouped
(`1,500 opportunities`). Dashboard: the net worth tile shows "of which X at cost: not
listed now" under the number when positions without a price are in it
(`totals.liquidation_at_cost` of `/api/positions` above 0), as the Inventory tile does
(section 3). Crafting: the Search box writes `q` to the URL at every key and the
request follows 300 ms after the last one (`useDebounced`). Ages (the snapshot-age badge
and its 75-minute limit, "next in N min", the chart ranges) are counted on the server's
clock: every `GET /api/health` answer carries `now`, and the app adds the difference to
the browser's clock (`syncClock`, `useNow` in `lib/hooks.ts`); before, a browser clock 30
minutes behind showed data of 80 minutes ago as "50 min old" in green. The CSV import is
sent through the API client like every other request (401 to the login page; an answer
that is not JSON reads as its status). Item: the price chart names a daily value by its
realm day, as a date with no hour (`realmDay` in `pages/ItemChart.tsx`); the row's `ts`
is the realm's midnight, which read "15/12/2026, 23:00" for the realm day 16 December in
a browser on UTC or London time. Hourly values keep their time in the browser's zone.
The "buy limit" mark of the order book and the "Buy ≤" line of the price chart are the
limit of the first plan that buys the item on the shown house, never a craft plan's
(`buyLimitOn` in `pages/Item.tsx`): a craft plan is stored under its product and its
`max_buy_price` is the limit of its dearest reagent, which the order book of the product
showed as a price to buy the product at.
Help: opening "What's new" writes `seen_news` once per visit; a write the server refuses
is not repeated until the page is opened again (before, each refused write was followed
by a read of the old state and the next write, without end). "Back to the page" on the
report page follows `from` only when it is a path of the app (`/market`; not `//host`,
`/\host` or a full address, which lead to the Dashboard). Market: the Name filter
keeps a key that is typed while the value before it is on its way into the URL (the page
took the URL's value back into the field, and the key was gone); a preset, Reset or a
saved view still sets the field. The hover of the ∿ mark gives the swing as
`exp(seas_amp) - 1`, the figure of the Cycle column and of the Item page ("22.1%"; it
read "20.0% (log)"). "Min sold / day" is sent as `min_sold` only when it is a number: a
lone "." on the way to ".5" is not asked with (the API answered 422 and the table gave
way to the error). The line above the title names the number of items once the first
answer is there (it read "0 items" while loading). A help address whose `#section`
cannot be decoded opens the article at its top (decoding threw).

As built in P16: **Model** (`/model`, `pages/Model.tsx`, every user). Buttons choose the
profile (the user's own first), a list any other stored run. Cards, top to bottom: the
result of the newest standard run for the user's home house, with or without trades on
Blackwater as the user's setting says (`blackwater` on a run; realized profit, unsold stock
at what it would fetch against its cost, share of trades that made money, share of listings
that expired, the curve of gold and of gold with stock against the budget; the realized
profit of the certain-sales run of the same window when there is one, as the floor); per
strategy and tier, for the reported part, the whole window or without pauses, with the note
that a simulation cannot show whether items sell on Blackwater; predicted against realized
(profit, sale chance, days to sell, and by listing length); the track record in use; the
sales estimate against logged sales; the weekly forecast check; what the simulation assumes
with the settings in effect. A run under 21 days says "Preliminary". The share of trades that
made money needs 30 finished or late ones (spec 11 section 3), every other figure 30 finished
trades or orders; under that it reads "too few". Without a run for the profile the page says
so, and that older ones are hidden when the API counts some as `outdated`. A calibration
group under 10 trades is drawn pale, in the listing-length table it reads "too few". Predicted is orange and realized
purple in every chart: the theme's purple and blue are not told apart by colour-blind
readers. **Flips, Dashboard, Item:** an opened plan names the record of its strategy and
tier among the reasons ("In the backtest: 64% of 212 such trades made money", with
"(preliminary, 8 days)" when it is, or "only 4 such trades finished, too few to judge"; late
ones are named beside it and count, "200 never sold in time").
Rows of `/api/opportunities` and `/api/plan` carry it as `track`; `min_conf` filters after
the track-record factor.

As built in P18: what has not been tried in the game yet is shown to the admin only. One
hook decides it (`useAddonTrial` in `lib/queries.ts`) for two buttons and the tab "Addon" below. "Get the addon" on
Inventory, beside "Export", is a plain link to the download; the admin's view of another
user has none. "Copy for TSM" stands beside "Copy shopping list" on the daily plan and
Flips (spec 13 section 10). The help article `addon` can be read by every user, like
`admin`; its first lines say that the addon is in trial.

**Import** (`/inventory/import`, `pages/Import.tsx`, every user), opened by "Import" on
Inventory. The CSV import moved there from a dialog of Inventory (`components/CsvImport.tsx`);
after an import it starts anew and says how many trades came in, because a second click would
add every row once more. The admin has the tabs "Addon" and "CSV file"; everybody else sees
the CSV import alone, without tabs.

The tab "Addon" (`components/addon/`, rules in `lib/addonImport.ts`) is the page of spec 13
section 6. Top to bottom: the box for the saved file (dropped anywhere on the page or picked;
several files go one after the other; the input is emptied after each pick, because the game
writes the same file again), the characters with their last looks and "Delete the addon's
data", how to get the addon (open and above the box only until the first data has arrived), a
warning for notes that are missing, the questions, the list, stock and gold, the preview of
"Check", "Not booked" and the last bookings. A bar at the bottom of the window, on a phone
above the tab bar, has the count of ticks and open questions, "Check" and the one main button,
which names what it sends. A refusal of the ledger stands there too, with a link to the trade.
After a booking the message says what was booked and, by the new list, what is still in it: a
sale to a vendor stays while the purchase of its goods waits (spec 13 section 3.7). The texts
say "notes" for the addon's records.

What the page remembers: the list is one query (`['addon', 'inbox']`) that never loads again by
itself, neither by time nor by focus nor by the hourly refresh, because a list must not change
under the user's hands. An upload, a booking, an undo, a switched character and deleted data
load it again; a trade that is logged, edited or deleted and a change of the settings drop it
while the page is closed, so that it is new when the page opens. The user's choices stand beside it
(`['addon-choices']`) and outlive leaving the page; only what the user did is kept, and it is
taken over into every new list as far as the list still offers it (`takeOver`). An entry that
loses a part of its answer says "changed" and has no tick until the user has looked at it,
unless the game says by now what the user had answered. After a 409 the page loads the list,
says "The list has changed. Look at it again." and sends nothing by itself. Without a network a
request fails at once, instead of waiting and booking when nobody is looking. A list that cannot
be loaded shows why, "Try again" and "Delete the addon's data".

What is shown is what is sent. An entry has a tick when nothing about it is asked and nothing
before it is open: `after` names what is open by itself, and for a purchase or a craft that the
user puts on "Later" the page finds the sales and crafts that need its units by their items
(`standingOf`). The user's own tick counts more than that. "For me" and "Leave out" are
decisions, so nothing waits for them. Where an entry names several trades logged by hand, the
first that no other entry has is picked (`tradeOf`). An answer or a cost that is still sent
keeps its place on the page, also when the new list no longer asks for it.

One line per item, with a dash in its box while only a part of it is ticked; only an open line
renders its single entries, and lines out of view are not painted (`content-visibility`), so
that a tick among 2,000 entries stays quick (0.2 s on a slow computer). Below 1181 px the units stand beside the
count, both numbers of a stock row below its item, and the answers of an entry on a row of
their own, so that every tick, button and cost field stays in sight. On a phone the item's name
has its own row too: its end is all that tells two suffixes apart.

Dashboard and Inventory show "Trades from the game up to 24 Dec 22:14" with "Import" once there
is a record (`addon_ts`), and deleting a sale to a vendor that the import wrote asks for it "on
every house it was booked for". Page check: `e2e/addon-import.cjs` with `tests.seed_addon`.

Every page is checked in Playwright against seeded data before the phase ends, with a
screenshot at 1440 px and at 390 px width.

### 2a. Design system (P14)

Direction "modern fintech", chosen by the user on 2026-12-18 from three mockups
(`docs/plan/design/`; the reference is `fintech/`). Dark only. Built by P14 in four sessions (tokens, type, shared
components, shell, chart theme and motion helpers; Dashboard, Item, Market and Flips; then
the other pages, the phone card lists and the filter sheets). This section describes the
build.

**Principles.** One hero per page (Dashboard: today's plan; Item: the price chart; Flips:
the opportunity). Surfaces are separated by tone and spacing, not borders. Explanations
live in an info popover ("i") that links the help article, not in a paragraph under the
title. Numbers and their meaning do not change with the look.

**Colour tokens** (CSS variables in `frontend/src/index.css`, the only place a colour is
written; components, chart options and inline styles use the tokens, and
`src/lib/no-hard-colours.test.ts` fails on a hex, `rgb(` or `hsl(` literal or a fixed
Tailwind palette class (`text-white`, `bg-red-500`) elsewhere in `frontend/src`). Each token
is also the Tailwind colour of its name (`bg-surface-2`, `text-muted`, `text-pos`); the
shadcn/ui names used before P14 (`foreground`, `card`, `primary`, `destructive`, `ok`) are
gone. A chart option names a token with `tok('pos')` or `tok('pos', 0.1)` (an opacity)
from `src/lib/theme.ts`, and `Chart.tsx` resolves it when it draws, because a canvas cannot
read a CSS variable; `theme.ts` is the one other file that builds a colour string.

| Token | Value | Use |
|---|---|---|
| `bg` | `#0a0b0f` | page |
| `surface`, `surface-2`, `surface-3` | `#12141a`, `#191c24`, `#222631` | card; row, control, hover; chip, tooltip, pressed |
| `line` | white at 6% | row separators inside a card only |
| `text`, `muted`, `faint` | `#eeeff3`, `#9299a8`, `#7c8393` | values; labels; column heads (`faint` on `bg` and `surface` only: it is under 4.5 to 1 on the raised surfaces) |
| `accent`, `accent-ink`, `accent-soft` | `#8f7dff`, `#b9adff`, accent at 14% | primary button and ticked box (text on it is `bg`, 6.1 to 1); links, active icons, focus ring; chips |
| `pos`, `neg`, `warn` | `#45dba0`, `#ff8792`, `#f3b453` | profit and fresh data; loss and errors; stale data and flags. Always with a sign or a word |
| `gold`, `silver`, `copper` | `#f2c14e`, `#c5cad6`, `#d9905f` | the unit letters of a gold amount (the digits are `text`, or `pos`/`neg` for a signed profit) |
| `buy`, `sell` | `#5cb2ff`, `#f5a45d` | buy limit and own buys; list price and own sales; the heat map's cheap and dear ends |
| quality | poor `#9d9d9d`, common `#eceef2`, uncommon `#4fe07a`, rare `#5aa2ff`, epic `#c07cf5`, legendary `#ff8000` | item names and the icon frame (the game's colours, lightened where they fail 4.5 to 1) |

Further tokens: `accent-hover` (`#a394ff`, the primary button under the pointer), the
chart's own (`chart-line` `#a596ff`, `chart-area`, `chart-grid`, `chart-axis`,
`chart-sold`, `chart-listed`), `scrim` (behind a dialog) and the overlay shadow.

Measured contrast on `surface`: text 16.0, muted 6.4, faint 4.8, pos 10.4, neg 8.0, buy
8.1, sell 9.1, copper 7.1; every pair used is 4.5 to 1 or more.

**Type.** Geist (variable, weights 400, 500, 600) for everything, with tabular lining
figures on every number; Geist Mono only for code-like text (ids, the shopping list
preview). The files are self-hosted under `frontend/` (SIL Open Font License 1.1); the
browser calls no font service. Scale in px: display 46 (one per page, the hero number),
h1 30, big number 22, h2 17, plan sentence 19, body 14, table 13.5, label 12.5, column
head 11.5. Headings and big numbers use weight 600 with tight tracking (-0.015 to -0.035
em); labels 500. On phones: display 36, h1 25, big number 19. Tailwind sizes: `text-display`,
`text-h1`, `text-big`, `text-say`, `text-h2`, `text-sm` (body), `text-table`, `text-label`,
`text-head`; radius `rounded-sm` 7, `rounded-md` 10, `rounded-lg` 12, `rounded-xl` 16.

**Logo** (2026-12-23). An hourglass gavel whose glass is one infinity line, in four flat
colours on a green tile; sources, sizes and the export script are in `docs/brand/`. The
app uses `/favicon.svg` (simplified) at 26 px in the sidebar and the phone's top bar and at 32 px in the setup,
and `/logo.svg` at 56 px on the login page. Both are images from `frontend/public/`, so
their colours are not tokens.

**Space, radius, elevation.** A 4 px unit: gaps 8, 12, 16, 20; card padding 24 (16 on
phones); page padding 40 (16 on phones); section spacing 20. Radius: card 16, row, tooltip
and popover 12, button, input and select 10, chip 7, pill badges fully round. No drop
shadow on cards; only overlays (tooltip, popover, dialog, menu) have one. The hero alone
carries a faint accent glow (a radial gradient behind it).

**Components.** Gold amount: digits with small coloured unit letters (0.72 em). Item
link: the stored icon with the quality colour as its frame (20 px in a table row, a 38 px
tile in an action row: `size="lg"`), the name in the quality colour. Snapshot-age badge: a pill with a dot, `pos` under 75 minutes and
`warn` from 75. Confidence meter: five bars and the percentage. "est." stays a superscript
that opens the popover. "Not enough history": a hatched muted pill in place of the number.
Chips for strategy, tier, z and regime. Controls are real select, popover, dialog and tabs
components (`src/components/ui/`, on Radix as shadcn/ui is), not native ones: the select
keeps a native select's shape (`<option>` children, `onChange` with `e.target.value`) and
opens a styled list with keyboard support; a dialog is a sheet from the bottom on phones;
`InfoPopover` is the "i"; `Segmented` and `Tabs` are the segmented control; `Checkbox` is
the accent tick box. Lists of actions are rows (tick box, icon, name
and the limit-order sentence, a 7-day line, the figures; how they fit a narrow window is
under Breakpoints), not bordered tables.
A card's explanation is `info` on its `CardTitle` (the "i" beside the title, `infoTo` the
help article); a table's is an `InfoPopover` in the `DataTable` toolbar. A sentence that
reports a value or a state (a total, "No Discord channel is set up for your account", a stop reason, an input
rule) stays visible under the title. `FilterSheet` holds a page's filters (Market, Flips,
Crafting). `Table` with `cards` (every `DataTable`, and the hand-written tables that do not
fit a phone) is a card list under the phone breakpoint.

**Shell.** A 232 px side navigation (icons and names; admin entries under their own
heading; the account at the bottom) and a sticky 60 px top bar with the global search
(items and pages, Ctrl+K) and the data age: the badge for the home house and the countdown
to the next expected snapshot ("next in 23 min"; "next due 20 min ago" in `warn` once it
is more than 15 minutes late). The search (`CommandPalette`) lists pages, items (the item
search endpoint, from two letters) and help articles; arrows move, Enter opens, Escape
closes. The shell asks `/api/health` every minute, and every 20 s from two minutes before
the expected snapshot until 15 minutes after it; when the newest `processed_at` of the
streams whose flows are done moves forward, every market-derived query of the open page
is refetched (`src/lib/live.ts`), so the page shows the new snapshot without a reload. A
long page (Item, Recipe, Inventory) has a sticky section bar under the top bar
(`SectionBar`).

**Charts** (ECharts, themed from the tokens in `Chart.tsx`): smooth lines, 2 px, monotone
(a curve never overshoots its points, so it shows no price that was not there); the
price line is `accent-ink`-toned with a gradient area that fades to nothing; grid lines
white at 5%, axis labels 11 px `muted`, the price axis on the right in short gold
(`2g 50s`). Every axis of amounts is `GOLD_AXIS`: the chart holds copper, each step has its
unit and no empty units at the end (`8g`, `45g 20s`, `70s`), and where the crosshair meets
the axis stands the amount (`46g 56s 06c`; from 1,000 gold up whole gold). An end that a
chart sets itself has no label, because it is no step but an odd amount beside one. No title
stands over the axis: the legend is there. The Item price chart: fair value as a `pos` line
with a band down to the conservative value at 10%; the plan's buy limit (`buy`) and list
price (`sell`) as dashed lines with a labelled pill; the user's average cost as a dotted
`muted` line; own buys and sales as up and down triangles; the last price as a dot with a
pill on the axis, in two units at most (`43g 72s`); sold
(bars, `surface-3`-toned; units per hour on hourly rows, the count and its minutes in the
tooltip; units per day on daily rows) and listed (a thin line on its own scale) in a
strip under the plot with a shared time axis, never over the price. Crosshair with a tooltip (time, price,
distance to fair value, sold est., listed); drag or wheel zoom; range tabs 24 h, 7 d,
30 d, All. Heat map: `buy` to `sell` diverging by opacity, 4 px rounded cells, the windows
outlined. Small 7-day lines in rows are `neg` when the price ends below its start and the
accent otherwise, with a soft area and an end dot; each line has its own scale, the box
stands for the whole week, and a row with under a day of prices shows a dash instead of a
sliver. Charts draw in once (about 0.9 s line,
then the area fades in).

**Motion.** 150 to 300 ms, CSS and the browser's view transitions: hover and focus 150 ms;
cards rise 300 ms on a page change; a number ticks and its row flashes once when a new
snapshot changes it; the chart draw-in above. Nothing loops and nothing delays a click.
One switch (`prefers-reduced-motion: reduce`) turns every transition and animation off,
the chart's included: a rule in `index.css` for CSS, and `src/lib/motion.ts` for what CSS
cannot reach; no other file asks the media query. The helpers: `Tick` (a number ticks when
its value changes), `useFlash` (the class that flashes a row once), `Rise` and the
layout's keyed page container (blocks rise on a page change), `withViewTransition`. A
first value after loading does not tick or flash; skeletons do not pulse (nothing loops).

**Breakpoints** (Tailwind `md:` is 761 px and up, `xl:` 1181 px and up). 1180 px: the Item facts wrap.
The capital used, the conservative profit and "To do" stand beside the expected profit from
1240 px on (`plan-oneline`, like a row of the plan) and below it in a narrower window. They share a
line where 12,345g 67s 89c has room in each (`hero-three`: 34rem and 544 px are left for them),
otherwise the capital has a line of its own; with large letters beside the side navigation each
has one (`hero-one`, under 22rem). They ask for the width that is left, not for the window's
(28 December 2026: from 761 to 824 px, and with large letters in much wider windows, they ran into
each other).
A row of the daily plan is one line from 1240 px on. In a narrower window a name has no room
beside the figures: from 940 px the 7-day line, the cost, the profit and the confidence are a
second line under the name and the sentence; below that, as on a phone, the second line is the
7-day line and the profit, and the opened row begins with the cost and the confidence. Both
steps (`plan-oneline` and `plan-figures` in `index.css`) and the columns of the figures grow
with the letters set in the browser (rem; the pixels hold for the usual 16 px), and so does the
greatest width of a page (1280 px, 80rem): the figures do not run into each other and the names
keep their room. With smaller letters the steps stay at these pixels. The 7-day line gives way
where a small phone is too narrow for it. A grid that holds a chart or a table names its column
also when it has only one (`grid-cols-1`), or gives its children `min-w-0`: otherwise the box
keeps its old width when the window gets narrower. 760 px (phone): the side
navigation becomes a fixed bottom tab bar (Today, Market, Flips, Inventory, More; "More" opens the rest of the
navigation and the account as a sheet), the search collapses to an icon, the price chart
runs edge to edge, section bars scroll inside themselves. Tables become card lists
(`table.cards` in `index.css`): each row is a `surface-2` card, its title the row's name
(the first column, or the one marked `lead`), the other cells in two columns under their
column head (`data-label`; a `wide` cell takes the full width, a `desktopOnly` one is not
shown), an expanded row a card of its own under its row. The column heads are not shown,
so the sort is a select beside "Columns" with a direction button. The columns a phone
starts with are the page's (Market: item, market price, 7-day line, 24 h change, sold per
day; "Columns" adds the rest to the cards). Two tables stay tables because they fit: the
Item page's order book (price, quantity, cumulative cost; auctions and cumulative quantity
are not shown on a phone) and its statistics. Filters open in a sheet: one "Filters" button
with the number of filters set (Market: all but the house; Flips; Crafting), "Show results"
closes it; the controls are the desktop's, rendered once. No page scrolls sideways at
390 px, and nothing in a page is wider than the screen unless its own box scrolls
(`frontend/e2e/phone.cjs` checks every page behind the login, the daily plan in windows of 375
to 1860 px with letters of 12 to 24 px, and pages whose window is made narrower).

**Accessibility.** Text contrast 4.5 to 1 or more; a visible 2 px focus ring
(`accent-ink`) on every control; profit and loss carry a sign, flags carry words.

## 3. Ledger (`fah.ledger`)

`trade` rows (spec 02), per user. Sides: `buy`, `sell`, `vendor_sell`, `craft_in`
(reagents consumed), `craft_out` (product received, valued at the reagents' cost),
`deposit_lost`, `adjust`, `move` (P10: units carried from `house_id` to `to_house` at
cost, e.g. bought on Blackwater to sell at home; positions are per house).

As built (P10, `fah.ledger.core`, pure): trades replay in `(ts, trade_id)` order and the
first that cannot apply stops the replay, so a write is checked against the whole ledger
and an edit or delete recomputes everything after it. A partial lot's cost is its share
rounded half up (the rest stays on the lot); a sale over several lots books one
realization per lot with the proceeds split by quantity (the parts add up exactly) and the
lot's strategy and `opp_id`. `adjust` with `qty > 0` adds a lot at `total` (holdings
entered at their real cost); with `qty < 0` it removes units first in, first out and books
`total - cost` (a write-off when `total` is 0). `craft_in` rows and their `craft_out` share
a `batch`; the product's cost is the reagents' cost in the replay (a `craft_out` without a
batch costs its `total`). Cash flows: `buy` and `deposit_lost` out, `sell` (total - cut)
and `vendor_sell` in, the rest none.

- **Positions** per (house, sku): first in, first out. Quantity held, average cost,
  cost basis.
- **Realized profit** of a sale = proceeds (after the cut entered or computed with spec
  05) minus the cost of the units sold under first in, first out. Lost deposits are
  charged to the sku and day they occurred. `/api/pnl` and the tables name them
  (`deposits_lost`), so that a row's profit can be followed. Example: a unit held at 560
  is sold at 504 on a faction house (cut 25, proceeds 479), profit -81; another listing of
  the item was cancelled and its deposit of 3 is lost: the item's profit is **-84**,
  `deposits_lost` **3**.
- **What the units are there for** (28 December 2026, `core.stock_by_use`). The daily plan has to
  know which of the units held are there for its crafts and which to be sold (spec 07 section 6).
  First in, first out does not say it. Example: two crystals are bought for a transmute, then ten
  from a flip, and nine are sold. First in, first out books out the two and seven of the ten, and
  the plan would ask for two crystals again. So the units are counted once more by their use,
  without costs, in this order:
  1. for the crafts: purchases without a strategy or with "Crafting", stock that was entered, what
     the addon booked without a link to a flip, and what was made before the prices of the plan;
  2. made since the prices of the plan, with or without a link to one of its rows;
  3. to be sold again: purchases with the strategy of a flip, also when they were logged by hand;
  4. bought from a flip of the current snapshot.

  A craft takes the units of the first use first, and everything else (a sale, a trip to another
  house, a write-off) those of the last. On another house they keep their use. In the example two
  crystals are left for the transmute and one to be sold
  (`test_a_flip_that_is_sold_leaves_the_craft_its_own`). The costs stay first in, first out.
- **Unrealized value** of `n` units held: two figures, liquidation
  (`proceeds(n * (min_price - UNDERCUT))`) and fair (`proceeds(n * fv)`). A position
  that is not listed has no liquidation figure, one without a fair value no fair figure.
  In the totals of `/api/positions` such a position counts at its cost, and the totals
  name that part (`liquidation_at_cost`, `fair_at_cost`). The Inventory page writes "of
  which X at cost" under a total that holds such a part, and shows no number for a total
  that is only cost ("none of it is listed now", "not enough history"). Example: 10
  units bought at 100 each with a lowest price of 901 on a 5% house, and 4 units of an
  unlisted item bought at 50 each: liquidation total `proceeds(10 * 900) + 200` =
  8,550 + 200 = **8,750**, `liquidation_at_cost` **200**, cost basis 1,200.
- **Net worth** = wallet gold (a setting the user updates) + liquidation value of
  positions; one point per day. As built: each wallet entry is kept (`wallet_log`); the
  wallet at a time is the last entry before it plus the ledger's cash flows since (before
  the first entry: that entry minus the flows in between). The day's positions are priced
  at `sku_day.close_min` (the last snapshot's lowest price), carried forward up to 7 days;
  a position without a price counts at cost (`at_cost` in the point; the chart draws it
  as a dashed line "of which at cost (no price)" when any day has such a part).
- Entry: a form (item search, side, quantity, unit price or total, time defaulting to
  now); prefilled from an opportunity (which also stores `opp_id`, so advice can be
  scored against what happened); CSV import and export with a documented column layout.
- Crafting: one action "crafted k of recipe" writes the `craft_in` rows for the reagents
  and one `craft_out` row.
  - **Reagents the user made** (28 December 2026). The plan sends the user for ore where
    smelting is cheaper than the bar (spec 08 section 2), so a reagent that is missing may have
    been made on the way. When a vendor does not sell it and the user's professions make it of
    goods that are held, the same action logs that craft first: for the missing units, rounded up
    to whole crafts at the recipe's smallest yield, with a batch of its own. The recipes are those
    the calculation may use (`allow_subcraft`, `cooldowns_ready`, spec 08 section 2), over as many
    steps as it goes deep. Of several recipes the one is taken that needs the fewest units from a
    vendor. The page says what was logged in addition. Example: 5 Thorium Ore bought at 3,000
    each and 2 Arcane Crystals at 142,000, nobody holds a bar. "2 x Transmute: Arcanite" logs
    2 x Smelt Thorium (2 ore, 2 bars at 3,000) and then the transmute: 2 Arcanite Bars at
    **145,000** each, 3 ore left. With one ore less than the bars need, nothing is logged.
  - **With the `opp_id` of a recommendation** (from a row of the plan or of Flips, and from the page
    of a recipe while it is recommended) the craft takes the goods that the plan has put into its
    row (`goods_of_craft`, spec 07 section 6). With 80 bars smelted for sale since the last snapshot
    and 2 ore bought for it, "2 x Transmute: Arcanite" smelts the ore and leaves the 80 bars. From
    the next snapshot on these bars are goods like all others and are used first; the help says to
    log the smelting by itself then. Bars that the plan has put into the row of another craft are
    taken instead of smelting the ore on the way, and that row gets the ore: the user smelted two
    bars for the Arcanite and logged that. What is missing then and sold by a vendor is bought, also
    when the user holds some of it for another row. When something else is missing, when more is
    logged than the row has, or when the plan has no such row, the craft takes from all that is held,
    what is ready made first, as it does without an `opp_id`.
    While there is ore for both, bars that have a row of their own count for that row, whatever the
    user smelted them for: with 80 to sell and 2 for the Arcanite, two that were smelted and logged by
    themselves leave 78 to do, and the transmute smelts its own two ore on the way. Until the last ore
    is smelted the stock then says two bars where the bags hold two ore. The help says to log only the
    transmute in that case. When there was only the ore of the Arcanite, the two bars are for it, and
    the row still says 80.
  - **When it is refused**, the message names each reagent with the units needed and held and
    says to log the purchase or the craft that made it. A reagent that is held in full today and
    was not at the time of the craft is named apart: its purchase needs an earlier time.
  - **Deleting** the craft deletes what was logged with it as well (`trade.made_for` holds the
    batch of the craft it was made for): the entry is one action, and one click takes it back.
    When the goods made on the way were used elsewhere since (one ore gives two bars, and the
    second was sold), the ledger would not hold without them, and they stay. What was bought from
    a vendor stays, as before. An exported file does not carry the tie: after an import each
    craft stands alone.

- **Advice scores.** The prediction kept with a trade (`trade_advice`) is scaled to the units
  sold: `pred_profit = exp_profit * sold / units`, rounded half up. `units` is the quantity of
  a flip and, of a craft, the units its crafts make (`details.units`, cut to the cooldown as the
  plan is). Until 28 December 2026 a craft was divided by its number of crafts. Example: a plan
  of 5 crafts of 5 units each with 12,267 expected; after 10 units sold the prediction is
  **4,907**, after all 25 **12,267** (before: 61,335).

Test: buy 10 at 100, buy 10 at 120, then sell 15 in one sale at 150 each on a faction
house. Sale total 2,250, cut 112, proceeds 2,138. First in, first out cost of the 15 units
= 10 x 100 + 5 x 120 = 1,600. Realized profit **538**. Left: 5 units, cost basis 600,
average cost 120. The cut is computed on the sale total, not per unit (spec 05 section 1;
per unit it would be 105 and the proceeds 2,145).

## 4. Alerts (`fah.alerts`)

Rule kinds:

| Kind | Fires when |
|---|---|
| `price_below` / `price_above` | a sku's lowest or market price crosses a level on a house |
| `z_below` | a watched sku's z falls under a level |
| `opportunity` | a new opportunity appears with `cons_profit` and `confidence` at or over the given levels |
| `position` | a position's liquidation gain or loss crosses a percentage, or its regime turns `falling` |
| `collector_stale` | a stream's newest processed snapshot is 100 minutes old or older, or it has none (spec 01 section 2; built in, always on) |
| `disk` | disk use over 80% (built in) |
| `schema_drift` | the normalizer rejected a snapshot (built in) |
| `job_failed` | the last two finished runs of a job failed (built in; spec 10 section 5) |
| `retention_refused` | the daily maintenance could not drop an hourly partition that is due (built in; spec 10 section 5) |

Besides the rules, `POST /api/feedback` (P12) adds an event of kind `feedback` with
`user_id` NULL (admins only, like the built-ins), delivered to the admins' Discord channel
as one line without the report's text.

User rules are evaluated by the worker after each processed snapshot. Built-in rules are
evaluated by the `api` service on its own five-minute timer, so a stopped or crashed
worker is still reported. A rule fires once, then again only after its condition has been
false at least once (no repeats every hour). Quiet hours are a setting; built-in rules
ignore them. One user's rules that raise do not stop the other users' (the error is
logged); the run of the `alerts` job is then stored as failed, so a failure that repeats
at the next snapshot reaches the built-in `job_failed`. A rule that its user deletes
while it is evaluated is skipped, and the user's other rules go on (P15).

Channels: in-app list always; Discord when the event's destination has a webhook (one
message per event, items linked to the app; batch more than five events into one
message). There is no shared channel (owner's choice 2026-12-19): built-in events go to
the admins' webhook `DISCORD_ADMIN_WEBHOOK_URL`, a user's events to that user's own
webhook from `DISCORD_USER_WEBHOOKS`. A channel sits behind an interface so another can
be added.

**Briefing.** At the times in setting `briefing_times` (default 18:00 realm time): the
daily plan as one Discord message (top five buys, crafts and sells with limit prices,
and yesterday's realized profit). The message gives no limit that is built on stale
data (owner's choice 2026-12-19): a house is stale from the age at which the pages say
so (75 minutes, spec 07 section 7, measured at the time the message is built; a house
without data is stale). A buy or craft is left out when its buy house or its sell house
is stale, a sale when its house is; one line per stale house says why ("No limits for
Alliance: its market data is 6 h old."), and "Nothing to buy, craft or sell right now"
is not said then. A vendor flip reads "sell to a vendor for X each", not "list at". A craft
names the reagents that are still to be bought (spec 07 section 6): "reagents up to X", "missing
reagents up to X" or "you hold the reagents".
Examples (`test_the_daily_plan_leaves_out_limits_built_on_stale_data`): data 74 minutes
old: every row; Horde 75 minutes old: its crafts and sales and the routes that sell
there are left out; every house stale: only the reasons and yesterday's profit.

**As built (P11).** Code in `fah.alerts`: `rules` (pure predicates, `step`, quiet hours),
`channels` (message text, batching, `DiscordChannel`, `FakeChannel`), `engine` (database
side), `timer` (the api timer); endpoints in `fah.api.alerts`.

- Tables: migration 0014 (spec 02 section 5). Built-in rules are four `alert_rule` rows
  with `user_id` NULL; their events are shown to admins only (owner's choice
  2026-12-16). Every user sees `stale` (collector stale) for a banner.
- A rule's condition yields *subjects*: one for price and z rules, one per opportunity
  (key: strategy, buy house, sell house, sku, recipe), one per position and threshold
  (`house:sku:gain|loss|falling`), one per stream for `collector_stale` and
  `schema_drift`, one per job for `job_failed`, one per refused partition for
  `retention_refused`. `alert_state` holds the subjects that
  held at the last evaluation; a subject fires when it holds and is not in the set.
- Parameters: `price_below`/`price_above` `{house_id, sku_id, price, field: min|market}`
  (at or below / at or above; `house_id` is an integer like the other ids, `111.0` is
  refused); `z_below` `{house_id, sku_id, z}` (strictly under; no z,
  i.e. not enough history, never fires); `opportunity` `{min_profit, min_confidence,
  strategy?}` over the user's own sized opportunities (defaults 1 g and 0.6);
  `position` `{house_id?, sku_id?, gain_pct?, loss_pct?, falling?}`: gain = (liquidation
  value - cost basis) / cost basis, `falling` = regime of `slope_7d`. Any rule may carry
  `note`. Changing a rule's params clears its state, and so does turning the rule off
  or on (only when the value changes); the rules of a disabled account lose their state
  at the next evaluation. A rule that comes back therefore behaves like a new one: it
  fires at the next evaluation if its condition holds then.
- Quiet hours hold: during them a user rule neither fires nor becomes active, but a
  subject whose condition cleared re-arms; a condition still true when they end fires at
  the next evaluation. In-app events are held too. The digest is held the same way
  (owner's choice 2026-12-19): during the quiet hours none is stored or sent, so the
  first digest after them (with the next snapshot) lists what came meanwhile and is
  still there. The briefing is not held: the user sets its times.
- User settings (all in the user's `time_zone`, a deviation from "realm time"):
  `quiet_hours` `{start, end}` or null; `briefing_times` (default `["18:00"]`, at most
  four); `digest` (off), `digest_min_profit` (10,000 copper), `digest_min_confidence`
  (0.6); `discord` (on): my events also go to my Discord channel, if I have one.
- Discord destinations (owner's choice 2026-12-19, replacing the one shared channel of
  2026-12-16), `channels.Channels`:
  - **Admins.** `DISCORD_ADMIN_WEBHOOK_URL`. Every event with `user_id` NULL goes there
    and nowhere else: the built-in rules, `login_lockout`, `feedback`. Without it these
    events are not queued (`delivered` NULL): they stay in the app, for admins only, and
    never go to another channel.
  - **One channel per user.** `DISCORD_USER_WEBHOOKS`, written by the admin:
    `login=webhook` pairs separated by commas (`alice=https://discord.com/api/webhooks/...,
    bob=https://...`; blanks around a pair are ignored; the pair is cut at its first `=`).
    A login name holds what an account name holds (`[A-Za-z0-9_.-]`, 1 to 32 characters)
    and is matched as the login matches it: the case does not matter. A name twice, a
    pair without `=` or without a webhook, or a webhook that does not start with one of
    Discord's webhook prefixes is a config error at start; no error text shows a piece
    that could be a webhook. A user's rule events, digest, briefing and test message go
    to that user's webhook only, and only while the user's `discord` setting is on. A
    user without an entry gets them in the app only: such events are not queued.
  - The destination is looked up again when an event is sent. An event that was queued
    for a destination which has no channel any more (the entry was removed) is taken off
    the queue (`delivered` NULL) and stays in the app.
  - `DISCORD_WEBHOOK_URL` (the shared channel until P15) is no longer used and no
    message goes to it. When it is set and neither new variable is, the worker and the
    api log one warning at start that names the two new variables
    (`Settings.discord_notice`).
  - Webhook URLs are `Secret`s from `.env` only: never in the database, a log line, an
    API answer or a test. Two entries may name the same webhook (for example the admin's
    own account and the admins' channel); that is the admin's choice.
  - `fah discord-test` sends one test message to the admins' channel, `fah discord-test
    --user NAME` to that user's; exit status 1 when there is no channel or Discord
    refuses.
- Delivery (`engine.deliver_pending`, by the worker after each cycle and by the api
  timer): the waiting events are sent per destination, each destination as its own batch
  in its own transaction (`engine.deliver_to`), so a webhook that fails holds back nobody
  else's events. A run starts no further destination after 60 seconds (`RUN_BUDGET_S`);
  the rest waits for the next run. User events are prefixed `[username]`.
  **Old events are not sent.** An event that has waited longer than two hours
  (`MAX_DISCORD_AGE`, the span after which a missed briefing is skipped; decided in P15)
  is taken off the queue, tried or not (`delivered` NULL): it stays in the app and is
  never sent, so that advice of hours ago does not arrive as news when a webhook comes
  back. Examples (`test_an_alert_that_waited_over_two_hours_is_not_sent_any_more`): an
  event fired at 20:05 is still sent by a run at 22:05 and not by a run at 22:06; an
  event given up after five tries leaves the queue the same way.
  Links use `APP_URL` (`/item/<sku>?house=<house>`). Sending retries 429 (after its
  `retry_after` seconds, held between 0 and 30; after the usual 1 or 2 s when the answer
  has no usable number), 5xx and transport errors three times; any other 4xx is not retried.
  A failed event is retried by the next run, at most five times. More than five waiting
  events go as one message, split only at Discord's 2,000 characters: between two
  events, and inside one event (a digest, a briefing) only when it is too long by
  itself, and then between two of its rows; only a single row over the limit is
  shortened (`channels.plan`). The events of each accepted message are marked as sent
  at once; a run stops at the first message that fails, counts a try for the events of
  that message and leaves the later ones untried for the next run.
- Briefing: sent by the api timer within two hours after each time, once per time
  (unique index), to enabled users seen in the last seven days. A digest is a `digest`
  event per new processed snapshot of a stream of the home house (its subject is the
  newest processed snapshot time of each of the house's streams, so the second stream
  of an hour, processed in a later poll cycle, gets its own digest) listing at most ten
  opportunities that the previous digest did not list; an empty one is stored but
  neither sent nor listed.
- Endpoints: `GET /api/alerts` (rules with item name and `active` subject count,
  `discord` = a Discord channel is set up for the caller's account, options, defaults;
  admins also `builtin`),
  `POST /api/alerts` `{kind, params, enabled?}`, `PUT /api/alerts/{id}` `{params?,
  enabled?}` (kind fixed), `DELETE /api/alerts/{id}`, `GET /api/alerts/events?limit&before`
  (`events` with plain `text`, `next_before`, `active` built-ins for admins, `stale`),
  `POST /api/alerts/test` (an in-app `test` event, sent to the caller's own Discord
  channel and to no other; `discord`: `sent`, `failed`, or `off` when the account has no
  channel).
  At most 200 rules per user.
- Pages (P11 frontend): **Alerts** (`/alerts`): the user's rules (item, "fires when" in
  words, state `armed`/`holding (n)`/`off`, last fired; turn on or off, edit, delete;
  editing keeps the kind), a channels card that says whether a Discord channel is set
  up for the account ("No Discord channel is set up for your account. Ask the admin."
  when there is none), with "send test message" and its outcome,
  admins a built-in card (each built-in rule `clear` or `active` with its streams and
  since when), and the history (50 per page, Newer/Older by `before`, Discord state per
  event, a link to the item). One dialog creates and edits every kind; amounts are typed
  in gold (`parseGold`), z as a number. **"Alert me"** on the Item page header opens it
  with the item, house and today's lowest price (switching to price above starts from the
  market price, to z from -2); the bell on a position row (Inventory, Item page, the
  Dashboard sell list) opens a position rule for that house and sku (take profit and stop
  loss in percent, "trend turns falling"). **Settings** has an Alerts card for the six
  keys (quiet hours on/off with two times, up to four daily plan times, digest with
  profit in gold and confidence, the Discord switch; where the account has no channel,
  the same sentence stands in place of the switch, here and in the setup wizard,
  component `DiscordSwitch`). **Dashboard**: "Recent alerts"
  (five newest) and a banner while `active` is non-empty (admins) or `stale` (everyone).
