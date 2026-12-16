-- 0007: opportunities (spec 02 section 3, spec 07; P08).

-- One row per piece of advice. Each generation run marks the previous active rows of a
-- house inactive and inserts the new set in one transaction. Inactive rows are kept 90
-- days (daily maintenance), the record of what the tool advised.
CREATE TABLE opportunity (
    opp_id        BIGSERIAL PRIMARY KEY,
    generated_at  timestamptz NOT NULL,
    snapshot_ts   timestamptz NOT NULL,
    strategy      TEXT NOT NULL CHECK (strategy IN ('dip', 'route', 'vendor', 'cycle', 'craft')),
    buy_house     SMALLINT NOT NULL,
    sell_house    SMALLINT NOT NULL,
    sku_id        INT NOT NULL,
    recipe_id     INT,
    qty           INT NOT NULL CHECK (qty > 0),
    max_buy_price BIGINT NOT NULL,
    buy_cost      BIGINT NOT NULL,
    sell_price    BIGINT NOT NULL,
    exp_profit    BIGINT NOT NULL,
    cons_profit   BIGINT NOT NULL,
    roi           REAL NOT NULL,
    days_to_sell  REAL NOT NULL,
    confidence    REAL NOT NULL,
    score         REAL NOT NULL,
    details       JSONB NOT NULL DEFAULT '{}',
    active        BOOL NOT NULL DEFAULT true
);
CREATE INDEX opportunity_active ON opportunity (buy_house, sell_house) WHERE active;
CREATE INDEX opportunity_sku ON opportunity (sku_id) WHERE active;
CREATE INDEX opportunity_generated ON opportunity (generated_at);
