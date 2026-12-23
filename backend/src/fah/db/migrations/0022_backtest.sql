-- P16 (spec 11, spec 02 section 3): the runs of the backtest and their trades.
-- `span` is the replayed window ("window" is a reserved word in PostgreSQL).
CREATE TABLE backtest_run (
    run_id           SERIAL PRIMARY KEY,
    started_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    status           TEXT NOT NULL DEFAULT 'running'
                     CHECK (status IN ('running', 'ok', 'failed')),
    params           JSONB NOT NULL,  -- profile, strategies, budget, home, changed settings
    span             TSTZRANGE NOT NULL,
    metrics          JSONB,           -- fah.backtest.metrics.report
    pipeline_version INT NOT NULL
);
CREATE INDEX backtest_run_started ON backtest_run (started_at DESC);

-- One row per filled order. Money in copper; `closed` NULL: units left at the end.
CREATE TABLE backtest_trade (
    run_id        INT NOT NULL REFERENCES backtest_run ON DELETE CASCADE,
    trade_no      INT NOT NULL,
    strategy      TEXT NOT NULL,
    tier          CHAR(1),            -- of the sold sku at the decision; NULL: vendor flips
    sku_id        INT NOT NULL,
    buy_house     SMALLINT NOT NULL,
    house_id      SMALLINT NOT NULL,  -- the sell house
    decided       timestamptz NOT NULL,
    opened        timestamptz NOT NULL,
    closed        timestamptz,
    planned_qty   INT NOT NULL,
    qty           INT NOT NULL,
    sold_qty      INT NOT NULL,
    cost          BIGINT NOT NULL,
    proceeds      BIGINT NOT NULL,    -- sale totals before the cut
    fees          BIGINT NOT NULL,    -- cut and lost deposits
    profit        BIGINT NOT NULL,    -- realized: proceeds - fees - cost of the units sold
    left_value    BIGINT NOT NULL,    -- liquidation value of the units left
    n_postings    INT NOT NULL,
    n_expired     INT NOT NULL,
    first_share   REAL,               -- share of the first posting that sold; NULL: still up
    pred_cost     BIGINT NOT NULL,
    pred_profit   BIGINT NOT NULL,
    pred_cons     BIGINT NOT NULL,
    pred_days     REAL NOT NULL,
    pred_q        REAL,
    after_pause   BOOLEAN NOT NULL,   -- bought or sold in the 12 h after a pause over 75 min
    unmade        BOOLEAN NOT NULL,   -- a craft that lacked a reagent: `qty` counts reagents, held at cost
    PRIMARY KEY (run_id, trade_no)
);
