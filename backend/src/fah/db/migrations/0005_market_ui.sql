-- 0005: market and item pages (spec 02 sections 2, 5, 6; spec 09; P06).

-- Newest row per sku and house, refreshed by the pipeline for each processed stream
-- (`fah.analytics.latest`). Holds only skus listed in the stream's newest snapshot.
-- `mkt_24h_ago` / `mkt_7d_ago`: `mkt_price` of the sku's `sku_hour` row nearest to
-- 24 hours / 7 days before `ts` among rows with a market price within 90 minutes of that
-- time, NULL otherwise. The rates are `sales_rates(house, ts, 7)` of the same refresh.
CREATE TABLE sku_latest (
    house_id       SMALLINT NOT NULL,
    sku_id         INT NOT NULL,
    kind           TEXT NOT NULL CHECK (kind IN ('auctions', 'commodities')),
    ts             timestamptz NOT NULL,
    snapshot_id    BIGINT NOT NULL,
    min_price      BIGINT,
    mkt_price      BIGINT,
    median_price   BIGINT,
    qty            INT NOT NULL,
    n_auctions     INT NOT NULL,
    qty_5pct       INT NOT NULL,
    qty_10pct      INT NOT NULL,
    qty_25pct      INT NOT NULL,
    mkt_24h_ago    BIGINT,
    mkt_7d_ago     BIGINT,
    covered_hours  DOUBLE PRECISION,
    sold_per_day   DOUBLE PRECISION,
    gold_per_day   DOUBLE PRECISION,
    avg_sale_price BIGINT,
    sell_through   DOUBLE PRECISION,
    PRIMARY KEY (house_id, sku_id)
);
CREATE INDEX sku_latest_house_kind ON sku_latest (house_id, kind);

CREATE TABLE watchlist (
    sku_id   INT NOT NULL,
    house_id SMALLINT NOT NULL,
    note     TEXT,
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (sku_id, house_id)
);

-- Item search (spec 02 section 6). pg_trgm is a trusted extension: the database owner
-- may create it.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX item_name_trgm ON item USING gin (name gin_trgm_ops);
