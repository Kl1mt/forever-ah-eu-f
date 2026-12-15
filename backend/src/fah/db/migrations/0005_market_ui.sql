-- 0005: market and item pages (spec 02 sections 2, 5, 6; spec 09; P06).

-- Newest row per sku and house, refreshed by the pipeline for each processed stream
-- (`fah.analytics.latest`). Holds only skus listed in the stream's newest snapshot.
-- `mkt_24h_ago` / `mkt_7d_ago`: `mkt_price` of the sku's `sku_hour` row nearest to
-- 24 hours / 7 days before `ts` among rows with a market price within 90 minutes of that
-- time, NULL otherwise. The rates are `sales_rates(house, as_of, 7)` with `as_of` the
-- house's newest snapshot; they are refreshed once per house after a poll (worker job
-- `rates`), and a stream refresh carries a sku's previous rates over.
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
    rates_as_of    timestamptz,      -- as_of of the sales_rates call the rates came from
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

-- sales_rates (0004) with the sku's first `sku_hour` row looked up once per sku instead
-- of once per transition row (18 s to under 2 s for a 45,000-sku house over 7 days, P06).
-- Same results; test_sales_rates covers them.
CREATE OR REPLACE FUNCTION sales_rates(
    p_house INT, p_as_of timestamptz, p_window_days INT DEFAULT 7, p_sku INT DEFAULT NULL)
RETURNS TABLE (
    sku_id         INT,
    kind           TEXT,
    covered_hours  DOUBLE PRECISION,
    sold_qty       BIGINT,
    sold_value     BIGINT,
    sold_per_day   DOUBLE PRECISION,
    gold_per_day   DOUBLE PRECISION,
    avg_sale_price BIGINT,
    sell_through   DOUBLE PRECISION)
LANGUAGE sql STABLE AS $$
WITH win AS (
    SELECT p_as_of - make_interval(days => p_window_days) AS t0
), tr AS (
    SELECT s.kind, s.ts,
           sum(round(extract(epoch FROM s.ts - s.prev_ts) / 60))
               OVER (PARTITION BY s.kind ORDER BY s.ts) AS cum_min
    FROM snapshot s, win
    WHERE s.house_id = p_house AND s.flows_done AND s.prev_ts IS NOT NULL
      AND s.ts > win.t0 AND s.ts <= p_as_of
), agg AS (
    SELECT h.sku_id, min(sn.kind) AS kind,
           coalesce(sum(h.sold_qty), 0)::bigint AS sq,
           coalesce(sum(h.sold_value), 0)::bigint AS sv,
           coalesce(sum(h.expired_qty) + sum(h.cancelled_qty) + sum(h.ambiguous_qty), 0)::bigint
               AS lost
    FROM sku_hour h JOIN snapshot sn ON sn.snapshot_id = h.snapshot_id, win
    WHERE h.house_id = p_house AND h.ts > win.t0 AND h.ts <= p_as_of
      AND (p_sku IS NULL OR h.sku_id = p_sku)
    GROUP BY h.sku_id
), firsts AS (
    SELECT a.*, (SELECT min(x.ts) FROM sku_hour x
                 WHERE x.house_id = p_house AND x.sku_id = a.sku_id) AS first_ts
    FROM agg a
), tot AS (
    SELECT kind, max(cum_min) AS cum_min FROM tr GROUP BY kind
), before AS (
    -- covered minutes up to each distinct first row time (few: one per snapshot at most)
    SELECT d.kind, d.first_ts,
           (SELECT max(tr.cum_min) FROM tr WHERE tr.kind = d.kind AND tr.ts <= d.first_ts)
               AS cum_min
    FROM (SELECT DISTINCT kind, first_ts FROM firsts) d
), cov AS (
    SELECT f.*,
           (coalesce(t.cum_min, 0) - coalesce(b.cum_min, 0))::double precision / 60 AS hours
    FROM firsts f
    LEFT JOIN tot t ON t.kind = f.kind
    LEFT JOIN before b ON b.kind = f.kind AND b.first_ts = f.first_ts
)
SELECT c.sku_id, c.kind, c.hours, c.sq, c.sv,
       CASE WHEN c.hours >= 48 THEN c.sq / c.hours * 24 END,
       CASE WHEN c.hours >= 48 THEN c.sv / c.hours * 24 END,
       CASE WHEN c.hours >= 48 AND c.sq > 0 THEN (2 * c.sv + c.sq) / (2 * c.sq) END,
       CASE WHEN c.hours >= 48 AND c.sq + c.lost > 0
            THEN c.sq::double precision / (c.sq + c.lost) END
FROM cov c
$$;
