-- 0006: statistics, seasonality and forecast (spec 02 section 3, spec 06; P07).

-- One row per sku listed in the newest snapshot of its stream; replaced per house by
-- the hourly statistics job.
CREATE TABLE sku_stats (
    house_id         SMALLINT NOT NULL,
    sku_id           INT NOT NULL,
    computed_at      timestamptz NOT NULL,
    as_of            timestamptz NOT NULL,
    fv               BIGINT,
    fv_cons          BIGINT,
    vol              REAL,
    z                REAL,
    slope_7d         REAL,
    slope_14d        REAL,
    sold_per_day     REAL,
    gold_per_day     REAL,
    sell_through     REAL,
    days_of_supply   REAL,
    avg_sale_price   BIGINT,
    days_seen        SMALLINT,
    tier             CHAR(1) NOT NULL,
    seas_amp         REAL,
    seas_buy_how     SMALLINT,
    seas_sell_how    SMALLINT,
    seas_consistency REAL,
    seas_kind        TEXT,
    forecast         JSONB,
    flags            JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (house_id, sku_id)
);

-- 168 effects per sku with a profile; replaced per house by the daily seasonality run.
CREATE TABLE seasonal_profile (
    house_id SMALLINT NOT NULL,
    sku_id   INT NOT NULL,
    how      SMALLINT NOT NULL CHECK (how BETWEEN 0 AND 167),
    effect   REAL NOT NULL,
    n        SMALLINT NOT NULL,
    PRIMARY KEY (house_id, sku_id, how)
);

-- The windows of each profile, kept between daily runs (the hourly job copies them
-- into sku_stats). One row per sku examined by the daily run, kind NULL when the sku
-- had too little history.
CREATE TABLE seasonal_summary (
    house_id         SMALLINT NOT NULL,
    sku_id           INT NOT NULL,
    computed_at      timestamptz NOT NULL,
    as_of            timestamptz NOT NULL,
    seas_kind        TEXT CHECK (seas_kind IN ('daily', 'weekly')),
    seas_amp         REAL,
    seas_buy_how     SMALLINT,
    seas_sell_how    SMALLINT,
    seas_consistency REAL,
    PRIMARY KEY (house_id, sku_id)
);
