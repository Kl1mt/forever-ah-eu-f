-- 0004: listing lifecycle and inferred sales (spec 04, spec 03 section 6; P04).

-- Diagnostic counters of the transition that produced the snapshot's flows (spec 04
-- section 5); the daily diagnostics aggregate them. NULL before pipeline version 2.
ALTER TABLE snapshot ADD COLUMN lifecycle JSONB;

-- Daily rollup (spec 03 section 6). A day is a calendar day in Europe/Paris.
CREATE TABLE sku_day (
    house_id      SMALLINT NOT NULL,
    sku_id        INT NOT NULL,
    day           DATE NOT NULL,
    open_mkt      BIGINT,
    close_mkt     BIGINT,
    low_mkt       BIGINT,
    high_mkt      BIGINT,
    median_mkt    BIGINT,
    low_min       BIGINT,
    avg_qty       INT,
    sold_qty      INT,
    sold_value    BIGINT,
    expired_qty   INT,
    cancelled_qty INT,
    new_qty       INT,
    n_snapshots   SMALLINT NOT NULL,
    PRIMARY KEY (house_id, sku_id, day)
);
CREATE INDEX sku_day_house_day ON sku_day (house_id, day);

-- Sales rates (spec 04 section 6) per sku of a house, as of `p_as_of`, over the window
-- (p_as_of - p_window_days, p_as_of]. `covered_hours` counts the transitions with flows
-- of the sku's stream (gap = ts - prev_ts in whole minutes, as `gap_minutes`), from the
-- sku's first `sku_hour` row on when that is younger than the window. Rates are NULL
-- with fewer than 48 covered hours. Reads nothing after `p_as_of`.
CREATE FUNCTION sales_rates(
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
), cov AS (
    SELECT a.*,
           (coalesce((SELECT max(cum_min) FROM tr WHERE tr.kind = a.kind), 0)
            - coalesce((SELECT max(cum_min) FROM tr WHERE tr.kind = a.kind
                          AND tr.ts <= (SELECT min(x.ts) FROM sku_hour x
                                        WHERE x.house_id = p_house AND x.sku_id = a.sku_id)),
                       0))::double precision / 60 AS hours
    FROM agg a
)
SELECT c.sku_id, c.kind, c.hours, c.sq, c.sv,
       CASE WHEN c.hours >= 48 THEN c.sq / c.hours * 24 END,
       CASE WHEN c.hours >= 48 THEN c.sv / c.hours * 24 END,
       CASE WHEN c.hours >= 48 AND c.sq > 0 THEN (2 * c.sv + c.sq) / (2 * c.sq) END,
       CASE WHEN c.hours >= 48 AND c.sq + c.lost > 0
            THEN c.sq::double precision / (c.sq + c.lost) END
FROM cov c
$$;
