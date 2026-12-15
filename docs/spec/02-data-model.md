# Spec 02 — Data model

PostgreSQL 17. Plain SQL migrations in `backend/src/fah/db/migrations/NNNN_name.sql`,
applied in order by `fah migrate`, each in its own transaction, recorded in
`schema_migrations(version, name, checksum, applied_at)`. A migration is never edited after
it is merged; changes are new migrations. The runner refuses to continue if an applied
migration's SHA-256 checksum no longer matches its file.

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
```

A **sku** is the unit of trade: an item id plus its bonus key (spec 03). Every fact table
is keyed by `sku_id`.

## 2. Snapshots and market facts (P02, P04)

```sql
snapshot(snapshot_id BIGSERIAL PK, house_id INT, kind TEXT CHECK (kind IN
           ('auctions','commodities')), ts timestamptz NOT NULL,   -- Last-Modified
         prev_ts timestamptz, fetched_at timestamptz, n_rows INT, bytes INT,
         norm_path TEXT, processed_at timestamptz, pipeline_version INT,
         flows_done BOOL DEFAULT false, UNIQUE (house_id, kind, ts))

sku_hour(house_id SMALLINT, sku_id INT, ts timestamptz, snapshot_id BIGINT,
         min_price BIGINT, mkt_price BIGINT, median_price BIGINT,
         qty INT, n_auctions INT, n_bid_only INT,
         qty_5pct INT, qty_10pct INT, qty_25pct INT,
         -- flows since the previous snapshot of the same stream (P04; NULL before)
         sold_qty INT, sold_value BIGINT, sold_certain_qty INT, ambiguous_qty INT,
         cancelled_qty INT, expired_qty INT, new_qty INT, gap_minutes SMALLINT,
         PRIMARY KEY (house_id, sku_id, ts)) PARTITION BY RANGE (ts)   -- monthly

book_level(house_id SMALLINT, sku_id INT, unit_price BIGINT, qty INT, n_auctions INT,
           PRIMARY KEY (house_id, sku_id, unit_price))                 -- UNLOGGED

sku_day(house_id SMALLINT, sku_id INT, day DATE,     -- day in Europe/Paris
        open_mkt BIGINT, close_mkt BIGINT, low_mkt BIGINT, high_mkt BIGINT,
        median_mkt BIGINT, low_min BIGINT, avg_qty INT, sold_qty INT, sold_value BIGINT,
        expired_qty INT, cancelled_qty INT, new_qty INT, n_snapshots SMALLINT,
        PRIMARY KEY (house_id, sku_id, day))
```

```sql
sku_latest(house_id SMALLINT, sku_id INT, ts timestamptz, min_price BIGINT,
           mkt_price BIGINT, median_price BIGINT, qty INT, n_auctions INT,
           mkt_24h_ago BIGINT, mkt_7d_ago BIGINT, PRIMARY KEY (house_id, sku_id))
```

- `sku_latest` (added in P06) holds the newest row per sku and the comparison prices, so
  the market table never scans history. The pipeline refreshes it per processed stream.
- `sku_hour` gets one row per sku per snapshot when the sku is listed **or** has non-zero
  flows (a sku that sold out still gets a row with `qty = 0` and NULL prices).
- `book_level` holds only the latest snapshot. For each processed stream, delete that
  house's rows of that kind and bulk-load the new ones in one transaction with the
  `sku_hour` insert. It is unlogged: after a crash it is empty until the next snapshot.
- Monthly partitions of `sku_hour` are created a month ahead by the daily maintenance job.
- Lifecycle state (one row per live auction) is **not** in PostgreSQL. It is a Parquet
  file per stream under `data/state/` (spec 04). Reason: 800,000 rows change every hour.

## 3. Analytics (P07, P08, P12)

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
            active BOOL)

backtest_run(run_id SERIAL PK, started_at timestamptz, params JSONB, window TSTZRANGE,
             metrics JSONB, pipeline_version INT)
backtest_trade(run_id INT, strategy TEXT, sku_id INT, house_id SMALLINT, opened timestamptz,
               closed timestamptz, qty INT, cost BIGINT, proceeds BIGINT, fees BIGINT)
```

- `seas_buy_how` and `seas_sell_how` are hours of week (0 to 167) when `seas_kind` is
  `weekly` and hours of day (0 to 23) when it is `daily` (spec 06 section 4).

Each generation run marks the previous opportunities of the same house inactive and
inserts the new set. Inactive rows are kept 90 days: they are the record of what the tool
advised, used to score its advice later.

## 4. Crafting (P09)

```sql
profession(profession_id INT PK, name TEXT)
recipe(recipe_id INT PK, profession_id INT, tier TEXT, category TEXT, name TEXT,
       crafted_item_id INT, yield_min REAL, yield_max REAL, cooldown_s INT,
       source TEXT, status TEXT, raw JSONB)
recipe_reagent(recipe_id INT, item_id INT, qty INT, PRIMARY KEY (recipe_id, item_id))
craft_calc(house_id SMALLINT, recipe_id INT, computed_at timestamptz, cost_one BIGINT,
           revenue_one BIGINT, profit_one BIGINT, best_qty INT, profit_total BIGINT,
           profit_per_day BIGINT, complete BOOL, details JSONB,
           PRIMARY KEY (house_id, recipe_id))
```

## 5. User data (P05, P10, P11)

```sql
setting(key TEXT PK, value JSONB)          -- budget, risk profile, professions, tz, ...
watchlist(sku_id INT, house_id SMALLINT, note TEXT, added_at timestamptz,
          PRIMARY KEY (sku_id, house_id))
trade(trade_id BIGSERIAL PK, ts timestamptz, house_id SMALLINT, sku_id INT,
      side TEXT CHECK (side IN ('buy','sell','vendor_sell','craft_in','craft_out',
                                'deposit_lost','adjust')),
      qty INT, unit_price BIGINT, total BIGINT, cut BIGINT, strategy TEXT,
      opp_id BIGINT, note TEXT, source TEXT)
alert_rule(rule_id SERIAL PK, kind TEXT, params JSONB, enabled BOOL, created_at timestamptz)
alert_event(event_id BIGSERIAL PK, rule_id INT, fired_at timestamptz, payload JSONB,
            delivered BOOL)
job_run(job TEXT, started_at timestamptz, finished_at timestamptz, ok BOOL, detail JSONB)
diagnostic(name TEXT, computed_at timestamptz, value JSONB, PRIMARY KEY (name, computed_at))
```

## 6. Indexes

- `sku_hour`: the primary key serves item history. Add `(house_id, ts)` for whole-snapshot
  reads.
- `sku_day`: primary key, plus `(house_id, day)`.
- `item`: trigram index on `name` for search (`pg_trgm`).
- `opportunity`: `(active, buy_house, strategy, score DESC)`.

## 7. Volume and retention

Estimates, to be replaced by measurements in P02 (record them in STATUS.md):

| Data | Rate | Retention (config) |
|---|---|---|
| `sku_hour` | about 20,000 rows per hour, 14 million per month, about 2 GB per month with index | `HOURLY_RETENTION_DAYS=120`; older partitions dropped after `sku_day` is verified complete |
| `sku_day` | about 20,000 rows per day | forever |
| `book_level` | about 600,000 rows, replaced hourly | latest only |
| normalized raw archive | about 0.2 GB per day | `RAW_RETENTION_DAYS=60` |
| raw JSON | about 0.3 GB per day compressed | 3 days |

P02 asks the user for the VPS disk size (`df -h`) and sets the two retention values so
that projected use stays under 60% of the disk. A daily job checks free space (spec 10).

PostgreSQL settings for the 4 GB VPS: `shared_buffers=768MB`, `effective_cache_size=2GB`,
`work_mem=32MB`, `maintenance_work_mem=256MB`, `max_connections=30`, `wal_compression=on`.
