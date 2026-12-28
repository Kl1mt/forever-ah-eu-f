# Spec 02 — Data model

PostgreSQL 17. Plain SQL migrations in `backend/src/fah/db/migrations/NNNN_name.sql`,
applied in order by `fah migrate`, each in its own transaction, recorded in
`schema_migrations(version, name, checksum, applied_at)`. A migration is never edited after
it is merged; changes are new migrations. The runner refuses to continue if an applied
migration's SHA-256 checksum no longer matches its file, or if a file that is not applied
yet is numbered below an applied one (P15: it would run out of order; it needs the next
free number). One run at a time: an advisory lock is taken before anything else.

Conventions: money `BIGINT` copper; time `timestamptz` (UTC); quantities `INT` (sums
`BIGINT`); ids `INT` unless noted. Each phase adds its own tables; this file lists them all
so names stay consistent. Column lists are the required minimum; phases may add columns.

## 1. Reference tables (P01 to P03)

```sql
house(house_id INT PK, ruleset TEXT, faction TEXT CHECK (faction IN
        ('alliance','horde','blackwater')), name TEXT, cut_bps INT, deposit_mult INT,
      enabled BOOL)
-- seed: (111,'normal','alliance','Alliance',500,1,true)
--       (114,'normal','horde','Horde',500,1,true)
--       (117,'normal','blackwater','Blackwater',1500,5,true)

item(item_id INT PK, name TEXT, name_i18n JSONB, quality SMALLINT, class_id SMALLINT,
     subclass_id SMALLINT, class_name TEXT, subclass_name TEXT, item_level SMALLINT,
     required_level SMALLINT, inventory_type TEXT, vendor_sell BIGINT,
     vendor_list_price BIGINT, purchase_quantity INT, max_stack INT, is_commodity BOOL,
     icon TEXT, source TEXT, status TEXT, fetched_at timestamptz, raw JSONB)

sku(sku_id SERIAL PK, item_id INT NOT NULL, bonus_key TEXT NOT NULL DEFAULT '',
    suffix_name TEXT, first_seen timestamptz, UNIQUE (item_id, bonus_key))

vendor_item(item_id INT PK, price BIGINT NOT NULL, note TEXT)   -- loaded from YAML

bonus_suffix(bonus_key TEXT PK, suffix_name TEXT, status TEXT ('ok','none','failed'),
             source TEXT ('wowhead','manual'), sample_item_id INT, fetched_at timestamptz)
```

Notes (P03, migration 0003): `item` also has `is_stackable BOOL`, `icon_status TEXT`
(NULL to do, `ok`, `missing`), `retry_at timestamptz` and `first_seen`; `status` is
`pending`, `ok` or `unknown`, and `source` is `blizzard` or `wowhead`. The `item` table is
the metadata queue (spec 01 section 5). `bonus_suffix` holds one suffix name per bonus
key; `sku.suffix_name` is copied from it.
Migration 0008 (P08): `item.tooltip TEXT`, `tooltip_status TEXT` (NULL to fetch, `ok`,
`none` for a Wowhead 404, `failed`), `tooltip_at timestamptz`; `bonus_suffix.tooltip TEXT`,
`tooltip_at timestamptz` (NULL: fetch again). The HTML is stored as Wowhead sent it and
sanitised when served (spec 01 section 5, "Tooltips").
Migration 0010 (P09): `item.skill_profession_id INT` and `skill_level SMALLINT`, the
profession and skill a recipe item needs (Blizzard's `preview_item.requirements.skill`;
NULL for every other item; partial index `item_recipe_skill` on `skill_profession_id`),
and the view `recipe_skill(recipe_id, required_skill)`: per recipe the lowest
`skill_level` of the class-9 items named `<prefix>: <recipe name>` that need the recipe's
profession (spec 08 section 2b). Migration 0024 adds the SQL functions `plain_name(text)` and
`taught_name(text)`, with which the view compares names whatever their punctuation and case. A
recipe taught only by a trainer has no row.

A **sku** is the unit of trade: an item id plus its bonus key (spec 03). Every fact table
is keyed by `sku_id`.

## 2. Snapshots and market facts (P02, P04)

```sql
snapshot(snapshot_id BIGSERIAL PK, house_id INT, kind TEXT CHECK (kind IN
           ('auctions','commodities')), ts timestamptz NOT NULL,   -- Last-Modified
         prev_ts timestamptz, fetched_at timestamptz, n_rows INT, bytes INT,
         norm_path TEXT, processed_at timestamptz, pipeline_version INT,
         flows_done BOOL DEFAULT false, lifecycle JSONB,   -- spec 04 s5 counters (P04)
         UNIQUE (house_id, kind, ts))

sku_hour(house_id SMALLINT, sku_id INT, ts timestamptz, snapshot_id BIGINT,
         min_price BIGINT, mkt_price BIGINT, median_price BIGINT,
         qty INT, n_auctions INT, n_bid_only INT,
         qty_5pct INT, qty_10pct INT, qty_25pct INT,
         -- flows since the previous snapshot of the same stream (P04; NULL before)
         sold_qty INT, sold_value BIGINT, sold_certain_qty INT, ambiguous_qty INT,
         cancelled_qty INT, expired_qty INT, new_qty INT, gap_minutes SMALLINT,
         PRIMARY KEY (house_id, sku_id, ts)) PARTITION BY RANGE (ts)   -- week pieces

book_level(house_id SMALLINT, kind TEXT, sku_id INT, unit_price BIGINT, qty BIGINT,
           n_auctions INT, PRIMARY KEY (house_id, sku_id, unit_price)) -- UNLOGGED

sku_day(house_id SMALLINT, sku_id INT, day DATE,     -- day in Europe/Paris
        open_mkt BIGINT, close_mkt BIGINT, low_mkt BIGINT, high_mkt BIGINT,
        median_mkt BIGINT, low_min BIGINT, avg_qty INT, sold_qty INT, sold_value BIGINT,
        expired_qty INT, cancelled_qty INT, new_qty INT, n_snapshots SMALLINT,
        close_min BIGINT,   -- P10 (0013): the day's last min_price, for net worth
        PRIMARY KEY (house_id, sku_id, day))
```

```sql
sku_latest(house_id SMALLINT, sku_id INT, kind TEXT, ts timestamptz, snapshot_id BIGINT,
           min_price BIGINT, mkt_price BIGINT, median_price BIGINT, qty INT, n_auctions INT,
           qty_5pct INT, qty_10pct INT, qty_25pct INT,
           mkt_24h_ago BIGINT, mkt_7d_ago BIGINT,
           covered_hours DOUBLE PRECISION, sold_per_day DOUBLE PRECISION,
           gold_per_day DOUBLE PRECISION, avg_sale_price BIGINT, sell_through DOUBLE PRECISION,
           rates_as_of timestamptz, PRIMARY KEY (house_id, sku_id))   -- 0005, P06
```

- `sku_latest` (added in P06) holds the newest row per sku and the comparison prices, so
  the market table never scans history (`fah.analytics.latest`). It holds only the skus
  listed (`qty > 0`) in the newest snapshot of their stream.
  - **Prices**: after a stream's newest snapshot is stored, the pipeline replaces that
    stream's rows (`refresh_stream`, one transaction, timed as `latest` in the pipeline
    timings). `mkt_24h_ago` / `mkt_7d_ago` are the `mkt_price` of the sku's `sku_hour`
    row nearest to `ts - 24 h` / `ts - 7 d` among rows with a market price within 90
    minutes of that time (earlier row on a tie), NULL otherwise. The change shown is
    `(mkt_price - mkt_X_ago) / mkt_X_ago`.
  - **Rates**: `sales_rates(house, as_of, 7)` (spec 04 section 6) with `as_of` the
    house's newest snapshot, written into every row of the house by `refresh_rates`. It
    scans the house's last seven days of `sku_hour`, so it runs once per house after a
    poll that brought a new snapshot of either stream (worker job `rates`), not per
    stream; a stream refresh carries each sku's previous rates over, with a
    `rates_as_of` no later than the `ts` of the row they were computed for. (The two
    streams of a house carry the same snapshot time; when the second is processed a
    poll cycle after the first, its rows are older than the house's newest time and the
    rates run again.) Measured on a
    synthetic VPS-sized house (45,000 skus, 7 days, 7.56 M `sku_hour` rows, cloud
    session): stream refresh 1.2 s (35,000 skus) and 0.3 s (10,000), rates 4.1 s.
  - `fah latest`, `fah replay` and `fah import-dev` rebuild it for every stream.
- `sku_hour` gets one row per sku per snapshot when the sku is listed **or** has non-zero
  flows (a sku that sold out still gets a row with `qty = 0` and NULL prices).
- `book_level` holds only the latest snapshot. For each processed stream, delete that
  house's rows of that kind (the `kind` column) and bulk-load the new ones in one
  transaction with the `sku_hour` insert. It is unlogged: after a crash it is empty
  until the next snapshot.
- `item` starts in P02 with `item_id, name, is_commodity, status, first_seen,
  fetched_at`; P03 adds the metadata columns. `status = 'pending'` is the metadata queue.
- Partitions are week pieces `sku_hour_YYYYMMDD` (P13, migration 0016): from the UTC
  Monday of a week to the next Monday, both clipped to the UTC month, so a month starts a
  new piece and a piece is one to seven days long. A month that already had a monthly
  partition `sku_hour_YYYYMM` (made before 0016: December 2026 on the VPS) keeps it. The SQL
  function `ensure_sku_hour_partition(ts)` creates the one holding `ts` and the pipeline
  calls it before insert; `ensure_sku_hour_partitions(lo, hi)` covers a range (imports).
  A piece that exists is returned without a lock. Making one needs an exclusive lock on
  `sku_hour`: the function waits at most 10 s for it (migration 0018, P15) and then fails
  with `lock_not_available`, so the caller's job fails and its next run tries again,
  instead of every reader waiting behind it. Two sessions that make the same piece at
  once both get its name (before 0018 the second failed with "relation already exists").
- If an item ever appears in both streams of a house at the same `ts`, the second
  stream's `sku_hour` and `book_level` rows for it are skipped and counted (per sku) in
  the pipeline job's `conflicts`. The `book_level` rows are skipped by sku, at every price,
  so the book of an item is the one its `sku_hour` row was computed from. A sku
  whose first `sku_hour` row has `qty = 0` (it left that stream, the row only carries
  flows) has no book there and keeps the second stream's `book_level` rows.
- The daily maintenance job creates the partitions of the coming eight days.
- Lifecycle state (one row per live auction) is **not** in PostgreSQL. It is a Parquet
  file per stream under `data/state/` (spec 04). Reason: 800,000 rows change every hour.

## 3. Analytics (P07, P08, P16)

```sql
sku_stats(house_id SMALLINT, sku_id INT, computed_at timestamptz, as_of timestamptz,
          fv BIGINT, fv_cons BIGINT, vol REAL, z REAL, slope_7d REAL, slope_14d REAL,
          sold_per_day REAL, gold_per_day REAL, sell_through REAL, days_of_supply REAL,
          avg_sale_price BIGINT, days_seen SMALLINT, tier CHAR(1),
          seas_amp REAL, seas_buy_how SMALLINT, seas_sell_how SMALLINT,
          seas_consistency REAL, seas_kind TEXT, forecast JSONB, flags JSONB,
          PRIMARY KEY (house_id, sku_id))

seasonal_profile(house_id SMALLINT, sku_id INT, how SMALLINT, effect REAL, n SMALLINT,
                 PRIMARY KEY (house_id, sku_id, how))    -- how = 0..167, Mon 00:00 = 0

opportunity(opp_id BIGSERIAL PK, generated_at timestamptz, snapshot_ts timestamptz,
            strategy TEXT, buy_house SMALLINT, sell_house SMALLINT, sku_id INT,
            recipe_id INT, qty INT, max_buy_price BIGINT, buy_cost BIGINT,
            sell_price BIGINT, exp_profit BIGINT, cons_profit BIGINT, roi REAL,
            days_to_sell REAL, confidence REAL, score REAL, details JSONB,
            active BOOL,
            profile TEXT NULL,   -- P09B: the risk profile a flip was generated for;
                                 -- NULL for vendor flips (no profile changes them) and crafts
            user_id INT NULL,    -- P09B: crafts only, the crafting owner (0 = shared run)
            first_seen timestamptz NULL)  -- 0021: when the recommendation first appeared

-- 0022 (P16)
backtest_run(run_id SERIAL PK, started_at timestamptz, finished_at timestamptz NULL,
             status TEXT, params JSONB, span TSTZRANGE, metrics JSONB, pipeline_version INT)
backtest_trade(run_id INT, trade_no INT, strategy TEXT, tier CHAR(1) NULL, sku_id INT,
               buy_house SMALLINT, house_id SMALLINT, decided timestamptz, opened timestamptz,
               closed timestamptz NULL, planned_qty INT, qty INT, sold_qty INT, cost BIGINT,
               proceeds BIGINT, fees BIGINT, profit BIGINT, left_value BIGINT, n_postings INT,
               n_expired INT, first_share REAL NULL, pred_cost BIGINT, pred_profit BIGINT,
               pred_cons BIGINT, pred_days REAL, pred_q REAL NULL, after_pause BOOL,
               unmade BOOL, PRIMARY KEY (run_id, trade_no))
```

- `backtest_run` (migration 0022): `status` running, ok or failed; `params` holds the
  profile, changed settings, strategies, home house, budget, `certain_only`, `own_recipes`
  and `simulator` (the version of the simulator, spec 11 section 2; absent is 1); `span` is
  the replayed window (named so because `window` is reserved in PostgreSQL); `metrics` is
  `fah.backtest.metrics.report`. `backtest_trade.house_id` is the sell house, `proceeds`
  the sale totals before the cut, `fees` the cut and the lost deposits, `profit` the
  realized part, `left_value` the liquidation value of the units left.
- `opportunity.first_seen` (migration 0021, 2026-12-21): every run replaces a house's
  rows, so `generated_at` is always the newest run. A new row takes `first_seen` from
  the active row it replaces, the one with the same strategy, houses, sku, profile,
  recipe and owner (`generate.carry_first_seen`, used by the flip and the craft
  writer). NULL reads as the row's own `generated_at`: rows from before the migration
  and rows that replaced nothing. A recommendation absent for one run is new again.
  The API returns `first_seen` with the NULL resolved.
- `opportunity.snapshot_ts` is the newest processed snapshot of the row's buy house when
  the row was generated (spec 07 section 6b; P15, D2-2).
- `sold_per_day` and `gold_per_day` of `sku_stats` are `REAL` (0006): rate estimates
  with 7 significant digits, so `gold_per_day` is exact only up to 16.7 million copper a
  day (1,677 gold) and rounded above. `sku_latest` holds its rates as `DOUBLE PRECISION`.
- `seas_buy_how` and `seas_sell_how` are hours of week (0 to 167) when `seas_kind` is
  `weekly` and hours of day (0 to 23) when it is `daily` (spec 06 section 4).
- As built (migration `0006_analytics`, P07): `sku_stats` has one row per sku with a
  `sku_hour` row in the newest snapshot of its stream. That is every sku listed there
  and every sku that sold out or left in that hour (`qty = 0`, written for its flows):
  such a sku has no row in `sku_latest` but keeps its statistics for an hour, with
  `days_of_supply` 0 and the z-score of the last price seen (the sell advisor reads
  them; P15, E-5: this line said "listed") (`tier` NOT NULL, `flags` NOT NULL with
  `insufficient` and `forecast_skill`); it is replaced per house by each hourly run.
- `seasonal_summary(house_id, sku_id, computed_at, as_of, seas_kind, seas_amp,
  seas_buy_how, seas_sell_how, seas_consistency)`, PK `(house_id, sku_id)`: the windows
  of each profile, written with `seasonal_profile` by the daily run and copied into
  `sku_stats` by the hourly runs. Both are replaced per house by the daily run.
- `sku_stats.forecast` (JSONB, NULL when nothing was issued): one key per horizon
  (`"6"`, `"24"`, `"72"`, `"168"` hours) with the model band, `naive` with the naive bands, and
  (added in P08) `level`, the forecast level `l` at the newest slot (a natural-log price,
  spec 06 section 5). Cycle trades price from `level` (spec 07 section 4).
- **Residual cache** (spec 06 section 5): not a table. 32 Parquet files per house,
  `data/state/forecast/<house>/<part>.parquet` with `part = sku_id // 100 % 32` (`00` to
  `31`; a part without rows has no file), each rewritten atomically by each run, columns
  `sku_id INT32, h INT16, u INT32` (issue hour slot, hours since the Unix epoch),
  `yhat, ynaive, r, rn FLOAT32` (`r`, `rn` NULL while the target hour is ahead). Issue
  slots of the last 28 days; 67 million rows (about 820 MB in the files, 1,760 MB in memory)
  for a synthetic house of 32,000 listed skus with a forecast for 25,000. No run holds the
  whole table (spec 06 section 7, "Memory"). The rows of a file are ordered by `h`, so that
  one horizon can be read alone. Until 2026-12-27 a house had one file,
  `data/state/forecast/<house>.parquet`: the first run deals it out to the parts and removes
  it when all are written. A run that is killed leaves some parts of its own hour and some of
  the hour before; the next run works with both. Losing the cache costs nothing but skill:
  the next daily run refills tiers A and B, Monday's run every sku.

Each generation run marks the previous opportunities of the same house inactive and
inserts the new set. Inactive rows are kept 90 days: they are the record of what the tool
advised, used to score its advice later.

## 4. Crafting (P09)

```sql
profession(profession_id INT PK, name TEXT)
recipe(recipe_id INT PK, profession_id INT, tier TEXT, category TEXT, name TEXT,
       crafted_item_id INT, yield_min REAL, yield_max REAL, cooldown_s INT,
       source TEXT, status TEXT, product_by TEXT, flags TEXT[], loaded_at timestamptz,
       raw JSONB)
recipe_reagent(recipe_id INT, item_id INT, qty INT, PRIMARY KEY (recipe_id, item_id))
craft_calc(user_id INT, house_id SMALLINT, recipe_id INT, computed_at timestamptz,
           cost_one BIGINT, revenue_one BIGINT, profit_one BIGINT, best_qty INT,
           profit_total BIGINT, profit_per_day BIGINT, complete BOOL, details JSONB,
           PRIMARY KEY (user_id, house_id, recipe_id))
           -- user_id (P09B): the crafting owner, a user with professions or 0 for the
           -- shared run of the users without (spec 08 section 4); no foreign key
```

Status values and `details` are in spec 08. Money columns of `craft_calc` are NULL when
not known (`no_market` rows have only `cost_one`). The job replaces an owner's rows on a
house each run; craft opportunities carry `recipe_id` and `user_id` and are replaced by
the crafting job only (flip generation leaves them alone).

## 5. User data (P05, P09B, P10, P11, P12, P18)

```sql
setting(key TEXT PK, value JSONB, updated_at timestamptz)  -- installation-wide: strategy
                                     -- overrides (spec 07 section 1), collector state,
                                     -- `track_record` (P16, spec 11 section 5)
app_user(user_id SERIAL PK, username TEXT CHECK (~ '^[A-Za-z0-9_.-]{1,32}$'),
         password_hash TEXT DEFAULT '', is_admin BOOL, disabled BOOL,
         created_at timestamptz, last_login_at timestamptz,
         password_changed_at timestamptz,
         last_seen_at timestamptz,  -- P09B; unique index on lower(username); last_seen_at:
                                    -- last authenticated request, written at most hourly
         must_change_password BOOL, -- P12: the password was set by an admin (create,
                                    -- reset, `fah users add|reset`); cleared by the
                                    -- user's own change
         unlock_requested BOOL,     -- P15 (0019): `fah users unlock`; the api lifts the
                                    -- login lock at the next login and clears it
         session_epoch INT)         -- P15 (0019): part of the session cookie's
                                    -- fingerprint; +1 at logout and at disabling
user_setting(user_id INT FK app_user ON DELETE CASCADE, key TEXT, value JSONB,
             updated_at timestamptz, PRIMARY KEY (user_id, key))
                                     -- spec 09 Settings keys except `characters`
character(character_id SERIAL PK, user_id INT FK app_user ON DELETE CASCADE, name TEXT,
          house_id SMALLINT, note TEXT, position SMALLINT)
                                     -- unique (user_id, lower(name)); position = order
character_profession(character_id INT FK character ON DELETE CASCADE,
                     profession_id INT, skill SMALLINT NULL CHECK (1..300),
                     PRIMARY KEY (character_id, profession_id))
watchlist(user_id INT FK app_user ON DELETE CASCADE, sku_id INT, house_id SMALLINT,
          note TEXT, added_at timestamptz, PRIMARY KEY (user_id, sku_id, house_id))
trade(trade_id BIGSERIAL PK, user_id INT FK app_user ON DELETE CASCADE, ts timestamptz,
      house_id SMALLINT, sku_id INT,
      side TEXT CHECK (side IN ('buy','sell','vendor_sell','craft_in','craft_out',
                                'deposit_lost','adjust','move')),
      qty INT CHECK (<> 0; < 0 only for adjust), unit_price BIGINT, total BIGINT,
      cut BIGINT, strategy TEXT, opp_id BIGINT,
      batch BIGINT,          -- P10: ties a craft's craft_in rows to its craft_out
      made_for BIGINT,       -- 0025: on a craft logged along with another that needed its
                             -- product: the batch of that other craft (spec 09 section 3)
      to_house SMALLINT,     -- P10: destination of a move (set exactly for moves)
      note TEXT,
      source TEXT,           -- where the row comes from, see below
      created_at timestamptz)   -- index (user_id, ts, trade_id)
wallet_log(user_id INT FK app_user ON DELETE CASCADE, ts timestamptz, copper BIGINT,
           PRIMARY KEY (user_id, ts))          -- P10: each wallet gold entry
trade_advice(trade_id BIGINT PK FK trade ON DELETE CASCADE,
             user_id INT FK app_user ON DELETE CASCADE, opp_id BIGINT,
             strategy TEXT, profile TEXT, snapshot_ts timestamptz, qty INT,
             buy_cost BIGINT, sell_price BIGINT, exp_profit BIGINT, cons_profit BIGINT,
             days_to_sell REAL, created_at timestamptz,
             units INT)   -- 0026: what `qty` makes in units (a craft's `qty` counts crafts);
                          -- NULL: a craft stored before whose opportunity did not say
             -- P10: the opportunity as the user saw it when logging "I bought this";
             -- the realized side comes from the ledger (advice scoring, P16)
addon_character(guid TEXT PK, user_id INT FK app_user ON DELETE CASCADE, name TEXT,
                faction TEXT, house_id SMALLINT, include BOOL,
                state JSONB NULL)                        -- P18; index (user_id)
addon_record(user_id INT FK app_user ON DELETE CASCADE, record_id TEXT, guid TEXT,
             ts timestamptz, kind TEXT, payload JSONB NULL,
             decision TEXT NULL CHECK (decision IN ('booked','left')),
             PRIMARY KEY (user_id, record_id))           -- P18; index (user_id, ts)
addon_trade(trade_id BIGINT FK trade ON DELETE CASCADE,
            user_id INT FK app_user ON DELETE CASCADE, record_id TEXT, booking INT,
            booked_at timestamptz, before JSONB NULL,
            PRIMARY KEY (trade_id, record_id))           -- P18; index (user_id, record_id)
alert_rule(rule_id SERIAL PK, user_id INT NULL FK app_user ON DELETE CASCADE, kind TEXT,
           params JSONB, enabled BOOL, created_at timestamptz, updated_at timestamptz)
           -- P11: user_id NULL = built in (four seeded rows, unique per kind)
alert_state(rule_id INT FK alert_rule ON DELETE CASCADE, subject TEXT, since timestamptz,
            PRIMARY KEY (rule_id, subject))  -- P11: subjects whose condition holds
alert_event(event_id BIGSERIAL PK, user_id INT NULL FK app_user ON DELETE CASCADE,
            rule_id INT NULL FK alert_rule ON DELETE SET NULL, kind TEXT, subject TEXT,
            fired_at timestamptz, payload JSONB,
            delivered BOOL,        -- NULL in-app only, false waiting for Discord, true sent
            attempts SMALLINT, sent_at timestamptz)
            -- P11: kind also 'briefing', 'digest', 'test'; unique (user_id, kind, subject)
            -- for briefing and digest
feedback(feedback_id BIGSERIAL PK, user_id INT NULL FK app_user ON DELETE SET NULL,
         created_at timestamptz, page TEXT (at most 200), body TEXT (1 to 4000),
         resolved BOOL)            -- P12: "report a problem", listed for admins
job_run(job_run_id BIGSERIAL PK, job TEXT, started_at timestamptz, finished_at timestamptz,
        status TEXT CHECK (status IN ('running','ok','failed','skipped')), detail JSONB,
        error TEXT)                        -- created in P01 (0001_base)
diagnostic(diagnostic_id BIGSERIAL PK, name TEXT, run_at timestamptz, house_id INT,
           ok BOOL, result JSONB)          -- created in P01 (0001_base)
```

Migration 0011 (P09B) creates user 1, `admin`, an admin with an empty password hash
(no login until `APP_PASSWORD_HASH` fills it, spec 09 section 1), moves the user keys
of `setting` (`home_house`, `budget`, `risk_profile`, `time_zone`, `allow_subcraft`,
`cooldowns_ready`) to `user_setting` of user 1, the P09 `characters` JSON list to
`character` and `character_profession` (skills merged per profession by the highest),
and gives every watchlist row to user 1. Strategy overrides stay in `setting`; the
strategy settings of a user are `setting` overlaid by that user's `user_setting`. The user
key `trade_blackwater` (boolean, no row: false) came later (spec 07 section 4), without a
migration.
P10 and P11 tables (`trade`, `alert_rule`, `alert_event`) carry `user_id` too.
Migration 0013 (P10) creates `trade`, `wallet_log`, `trade_advice` and the sequence
`trade_batch_seq`, and adds `sku_day.close_min` (NULL on older days until
`fah rollup --from` recomputes them). Migration 0014 (P11) creates `alert_rule` (with the
built-in rows), `alert_state` and `alert_event`.

Migration 0015 (P12) adds `app_user.must_change_password` and sets it for every existing
non-admin account (`password_changed_at` is written the same way for an admin-set and a
user-set password, so it cannot tell them apart; admin accounts keep theirs), and creates
`feedback`. The user setting `onboarding` (spec 09 Settings keys) holds the wizard state.

Migration 0012 (P09B, second session) adds `opportunity.profile` (today's flip rows get the
admin's profile, vendor rows NULL) and `opportunity.user_id`, `craft_calc.user_id` (today's
rows go to user 1 when the admin has professions, else to 0) and `app_user.last_seen_at`
(from `last_login_at`).

`trade.source` says where a row comes from: `form` (what the user stated: a trade logged or
edited in the app, P18 also a cost or a stock difference entered at a booking of the addon's
records), `craft` (a craft logged in the app), `csv` (imported; a file with a `source` column
keeps what it says), and from P18 on `addon` (booked from what the in-game addon recorded) and
`addon-fill` (a guess without which such a booking would not hold; every booking makes these
again, spec 13 section 3.8).

Migration 0023 (P18) creates the three tables of the in-game addon; spec 13 has their rules.

- `addon_character`: a character belongs to the first user who uploads it. `house_id` is its home
  house (111 or 114). With `include` false its records are kept and not read. `state` is what it
  held when the addon last looked (`gold`, `bags`, `bank`, `mail`), each part with its own time.
- `addon_record`: one row per record of the addon, and per line of a visit to a merchant.
  `record_id` is `<file>-<session>-<number>`, for such a line with its place behind it; a session
  is known by the second in which it began. Its header is record 0, kind `session`, and all that
  is kept of a character that was refused or belongs to somebody else. `payload` NULL: the
  content was dropped, because the user has more content than is kept (section 7);
  number, kind, time and decision stay, so the record is known when it comes again. `decision`
  NULL: still open.
- `addon_trade`: the records a trade rests on. There is no foreign key to the record, because the
  trade and its links outlive it. `booking` counts a user's bookings. `before` is what "Undo"
  needs: NULL when the booking wrote the trade; `{}` when it only linked one that was there; else
  the `ts` (ISO text), `qty`, `unit_price`, `total` and `cut` that the trade had before.

## 6. Indexes

- `sku_hour`: the primary key serves item history. Add `(house_id, ts)` for whole-snapshot
  reads.
- `sku_day`: primary key, plus `(house_id, day)`.
- `item`: trigram index on `name` for search (`pg_trgm`, GIN `item_name_trgm`, 0005). It
  serves both `ILIKE '%q%'` and the `%` similarity operator.
- `sku_latest`: primary key, plus `(house_id, kind)` for the per-stream refresh.
- `watchlist`: primary key `(user_id, sku_id, house_id)` (0011; `(sku_id, house_id)`
  before users).
- P06 measured every market endpoint on the VPS-sized synthetic house above without
  further indexes: market table 17 to 97 ms (sort by name with offset 20,000 the
  slowest), item search about 55 ms, sku detail 12 ms, history 5 to 9 ms, book and houses
  under 10 ms.
- `opportunity`: partial indexes on the active rows, `(buy_house, sell_house)`,
  `(sku_id)`, `(recipe_id)` where it is not NULL and `(profile)`, and `(generated_at)` on
  all rows for the 90-day prune (0007, 0009, 0012). There is no index on score: a feed
  reads the active rows of its houses and sorts them.
- `alert_event`: `(user_id, fired_at DESC)`, `(event_id)` where `delivered = false`, the
  unique `(user_id, kind, subject)` for briefing and digest, and (0017)
  `(rule_id, fired_at DESC)` where `rule_id` is not NULL: the newest event of a rule,
  for "Last fired" on the Alerts page and for the 90-day delete, which keeps it.
  `job_run`: `(job, started_at DESC)`. `diagnostic`: `(name, run_at DESC)`.
  0017 also adds the time alone, `job_run (started_at)`, `diagnostic (run_at)` and
  `alert_event (fired_at)`: the daily delete of section 7 finds the rows that crossed
  the 90-day line by it (every other index leads with another column).

## 7. Volume and retention

Measured in P02 (snapshot 2026-12-15 12:03 UTC, six streams). Random-suffix gear makes
the sku count about four times the item count, so `sku_hour` is about three times the
planning estimate:

| Data | Rate (measured) | Retention (config) |
|---|---|---|
| `sku_hour` | 65,600 rows per hour (house 111: 29,461 + 1,427; 114: 26,656 + 1,412; 117: 5,425 + 1,198); 9.8 MB per hour with indexes (7.0 heap + 2.8 index), about 235 MB per day, 7 GB per month, before P04's flow columns are filled | `HOURLY_RETENTION_DAYS=70` (P13; the weekly forecast recompute reads 68 days); partitions wholly older are dropped, oldest first, once every (house, realm day) they hold has `sku_day` rows (spec 03 section 6), so a week piece makes it up to 77 days held. The days are counted back from the newest processed snapshot, not from the clock (P15): while nothing is collected (the worker down, a stream the API changed) nothing is dropped, because the statistics look back from that snapshot; `sku_hour` does not grow then either. The raw and the normalized archive and the 90 days of the logs below are counted from the clock: the raw archive and the logs grow while the collector is broken, and a server that stays broken must not fill its disk. For the same reason a raw or normalized file that was not processed yet is kept longer than its period, but never past 14 days (P15, spec 01 section 3). The December 2026 monthly partition (made before week pieces) goes only when the whole month is older, on 2027-03-12: up to 86 days until then |
| `sku_day` | about 65,000 rows per day planned; the VPS measured about 100,000 (325,406 rows, 106 MB, after about three realm days, 2026-12-17), about 1 GB per month | forever (P17 decides on thinning old rows: about 13 GB a year) |
| `book_level` | 180,000 rows, replaced hourly | latest only |
| normalized raw archive | 2.9 MB per hour, 70 MB per day (VPS: 78) | `RAW_RETENTION_DAYS=14` (P13) |
| raw JSON (zstd level 6) | 5.6 MB per hour, 134 MB per day | 3 days; a body not processed yet up to 14 days (spec 01 section 3) |
| `addon_record` (P18) | about 4,700 records on a heavy evening (300 purchases, 300 posts, 400 letters, 200 crafts); 60,000 with content are 18 MB, a million without content 200 MB, with indexes. After 76 such evenings, each stored and booked as it came (393,000 records on PostgreSQL 17, 2026-12-25), the table has 114 MB: a quarter is room that dropped content left and new records take | 90 days from the beginning of their session: the daily maintenance deletes whole sessions, so that no record loses its header (`addon_records_pruned` in its detail). Per user at most 60,000 records with content and 10 MB of it as text (60,000 of a trader have 5; above either the oldest sessions lose their `payload`), because the import reads these into memory, with their decisions and links; and 20,000 sessions, 1,000,000 records and 5 MB of `state` as text (an upload that goes beyond is refused). Spec 13 section 1 has the reasons and what the memory of the API allows. `addon_character` and `addon_trade` have no limit in time |
| `addon_trade`, `trade` (P18) | about 2,100 links and 620 trades on such an evening, 0.6 MB with indexes | forever. The import and every page that shows the ledger read all trades of a user, 70 MB of the API's 400 for every 100,000 |
| `job_run`, `diagnostic`, `alert_event` | not measured on the VPS; the P15 review estimates about 490,000 rows and 350 MB a year together | 90 days (`LOG_RETENTION_DAYS` in `fah.db.jobs`; the user's decision of 2026-12-18, review P15 C-8): the daily maintenance deletes older rows, except the rows below |

Rows the 90-day delete keeps whatever their age, because a reader asks for them (P15;
"newer" is by time, and of two rows with the same time both stay):

- `job_run`: the two newest finished runs (`ok` or `failed`) of each job (`job_failed`
  reads them), and the newest `ok` run of each job, told apart by the house in its
  `detail` and by whether the `detail` has `user` or `from`. The "is a run due" tests read
  that run: generation and crafting per house (a one-user crafting run has `user` and
  does not count), the hourly rollup (`fah rollup` has `from` and does not count), the
  weekly recipes load.
- `diagnostic`: the newest row of each name, house and stream (`kind` in the result).
  The System page and the weekly model check read the newest per name and house, the
  `schema_drift` alert the newest per stream.
- `alert_event`: the newest event of each rule ("Last fired" on the Alerts page) and
  the newest digest of each user (the next digest lists what that one did not). An
  event that has waited 90 days for Discord is deleted unsent.

So the job list and the diagnostics history of the System page, the alert history of the
Alerts page and `fah diagnostics --days N` (its count of auctions with a quantity over
one) go back 90 days. No automatic reader looks further back than these rows and a
week (the job times of the System page: 7 days of `job_run`; the lifecycle gate: 3 days
of `diagnostic`).

P02 asks the user for the VPS disk size (`df -h`) and sets the two retention values so
that projected use stays under 60% of the disk. A daily job checks free space (spec 10).
P13 measured the VPS (2026-12-17: `sku_hour` 757 MB for 4.15 M rows, 183 bytes a row with
indexes, about 13 MB an hour) and set 70 and 14; the projection is in STATUS.md.

PostgreSQL settings for the 4 GB VPS: `shared_buffers=768MB`, `effective_cache_size=2GB`,
`work_mem=32MB`, `maintenance_work_mem=256MB`, `max_connections=30`, `wal_compression=on`.
