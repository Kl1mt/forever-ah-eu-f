-- P10: ledger, wallet log, advice pairs (spec 02 section 5, spec 09 section 3).
--
-- Every row belongs to a user. A trade's money columns are integer copper. `batch` ties
-- the `craft_in` rows of one craft to its `craft_out` row (the product's cost is the
-- reagents' first-in-first-out cost, recomputed on every replay). `move` carries units
-- from `house_id` to `to_house` at cost (a route: buy on one house, sell on another).

CREATE TABLE trade (
    trade_id    BIGSERIAL PRIMARY KEY,
    user_id     INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    ts          timestamptz NOT NULL,
    house_id    SMALLINT NOT NULL,
    sku_id      INT NOT NULL,
    side        TEXT NOT NULL CHECK (side IN ('buy', 'sell', 'vendor_sell', 'craft_in',
                                              'craft_out', 'deposit_lost', 'adjust', 'move')),
    qty         INT NOT NULL CHECK (qty <> 0),
    unit_price  BIGINT NOT NULL CHECK (unit_price >= 0),
    total       BIGINT NOT NULL CHECK (total >= 0),
    cut         BIGINT NOT NULL DEFAULT 0 CHECK (cut >= 0),
    strategy    TEXT,
    opp_id      BIGINT,
    batch       BIGINT,
    to_house    SMALLINT,
    note        TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL DEFAULT 'form',
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (qty > 0 OR side = 'adjust'),
    CHECK ((side = 'move') = (to_house IS NOT NULL))
);
CREATE INDEX trade_user_ts ON trade (user_id, ts, trade_id);
CREATE INDEX trade_user_sku ON trade (user_id, sku_id);
CREATE SEQUENCE trade_batch_seq;

-- Wallet gold as the user entered it, with the time; the net worth series starts from
-- these anchors and follows the ledger's cash flows between them.
CREATE TABLE wallet_log (
    user_id  INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    ts       timestamptz NOT NULL,
    copper   BIGINT NOT NULL CHECK (copper >= 0),
    PRIMARY KEY (user_id, ts)
);

-- The prediction a user acted on ("I bought this"), copied from the opportunity as the
-- user saw it; the realized side comes from the ledger. Read by the advice scoring and
-- by P12.
CREATE TABLE trade_advice (
    trade_id      BIGINT PRIMARY KEY REFERENCES trade ON DELETE CASCADE,
    user_id       INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    opp_id        BIGINT NOT NULL,
    strategy      TEXT NOT NULL,
    profile       TEXT,
    snapshot_ts   timestamptz,
    qty           INT NOT NULL,
    buy_cost      BIGINT NOT NULL,
    sell_price    BIGINT,
    exp_profit    BIGINT NOT NULL,
    cons_profit   BIGINT NOT NULL,
    days_to_sell  REAL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- The day's last lowest price, for the daily liquidation value of positions.
ALTER TABLE sku_day ADD COLUMN close_min BIGINT;
