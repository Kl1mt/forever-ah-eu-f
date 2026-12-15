-- 0002: items, skus, snapshots and hourly market facts (spec 02 sections 1, 2, 6; P02).

-- Minimal item row; P03 adds the metadata columns. A row with status 'pending' is
-- the metadata queue (spec 01 section 5).
CREATE TABLE item (
    item_id      INT PRIMARY KEY,
    name         TEXT,
    is_commodity BOOL,
    status       TEXT NOT NULL DEFAULT 'pending',
    first_seen   timestamptz NOT NULL DEFAULT now(),
    fetched_at   timestamptz
);

CREATE TABLE sku (
    sku_id      SERIAL PRIMARY KEY,
    item_id     INT NOT NULL,
    bonus_key   TEXT NOT NULL DEFAULT '',
    suffix_name TEXT,
    first_seen  timestamptz,
    UNIQUE (item_id, bonus_key)
);

CREATE TABLE snapshot (
    snapshot_id      BIGSERIAL PRIMARY KEY,
    house_id         INT NOT NULL REFERENCES house (house_id),
    kind             TEXT NOT NULL CHECK (kind IN ('auctions', 'commodities')),
    ts               timestamptz NOT NULL,          -- Last-Modified
    prev_ts          timestamptz,                   -- previous processed snapshot
    fetched_at       timestamptz,
    n_rows           INT,
    bytes            INT,                           -- decoded JSON size
    norm_path        TEXT,
    processed_at     timestamptz,
    pipeline_version INT,
    flows_done       BOOL NOT NULL DEFAULT false,
    UNIQUE (house_id, kind, ts)
);

CREATE TABLE sku_hour (
    house_id         SMALLINT NOT NULL,
    sku_id           INT NOT NULL,
    ts               timestamptz NOT NULL,
    snapshot_id      BIGINT NOT NULL,
    min_price        BIGINT,
    mkt_price        BIGINT,
    median_price     BIGINT,
    qty              INT NOT NULL,
    n_auctions       INT NOT NULL,
    n_bid_only       INT NOT NULL,
    qty_5pct         INT NOT NULL,
    qty_10pct        INT NOT NULL,
    qty_25pct        INT NOT NULL,
    -- flows since the previous snapshot of the same stream (P04; NULL before)
    sold_qty         INT,
    sold_value       BIGINT,
    sold_certain_qty INT,
    ambiguous_qty    INT,
    cancelled_qty    INT,
    expired_qty      INT,
    new_qty          INT,
    gap_minutes      SMALLINT,
    PRIMARY KEY (house_id, sku_id, ts)
) PARTITION BY RANGE (ts);

CREATE INDEX sku_hour_house_ts ON sku_hour (house_id, ts);

-- Latest book only; replaced per stream. `kind` (an addition to spec 02) says which
-- stream a level came from, so one stream's rows can be replaced alone.
CREATE UNLOGGED TABLE book_level (
    house_id   SMALLINT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('auctions', 'commodities')),
    sku_id     INT NOT NULL,
    unit_price BIGINT NOT NULL,
    qty        BIGINT NOT NULL,
    n_auctions INT NOT NULL,
    PRIMARY KEY (house_id, sku_id, unit_price)
);
CREATE INDEX book_level_house_kind ON book_level (house_id, kind);

-- Monthly partition `sku_hour_YYYYMM` holding `at` (UTC month bounds). Idempotent.
-- Returns the partition name.
CREATE FUNCTION ensure_sku_hour_partition(at timestamptz) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
    lo   timestamptz := date_trunc('month', at AT TIME ZONE 'UTC') AT TIME ZONE 'UTC';
    hi   timestamptz := (date_trunc('month', at AT TIME ZONE 'UTC') + interval '1 month')
                        AT TIME ZONE 'UTC';
    name text := 'sku_hour_' || to_char(at AT TIME ZONE 'UTC', 'YYYYMM');
BEGIN
    IF to_regclass(name) IS NULL THEN
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS %I PARTITION OF sku_hour FOR VALUES FROM (%L) TO (%L)',
            name, lo, hi);
    END IF;
    RETURN name;
END $$;

SELECT ensure_sku_hour_partition(now());
SELECT ensure_sku_hour_partition(now() + interval '1 month');
