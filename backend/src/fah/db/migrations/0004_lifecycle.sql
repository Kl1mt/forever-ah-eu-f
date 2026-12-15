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
CREATE INDEX sku_day_day ON sku_day (day);
