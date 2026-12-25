-- P18: the records of the in-game addon and the ledger rows made from them (spec 13
-- section 4). The records are kept 90 days, the trades and their links for good.

-- A character belongs to the first user who uploads it. `state`: what it holds, each part
-- with its own time; `state_ts` is the newest of these times (spec 13 section 1).
CREATE TABLE addon_character (
    guid     TEXT PRIMARY KEY,
    user_id  INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    name     TEXT NOT NULL,
    faction  TEXT NOT NULL,
    house_id SMALLINT NOT NULL,  -- its home house: 111 or 114
    include  BOOL NOT NULL,      -- false: its records are kept and not read
    state    JSONB,
    state_ts timestamptz
);
CREATE INDEX addon_character_user ON addon_character (user_id);

-- `record_id` is `file-session-number`, for one line of a merchant's visit with its place
-- behind it. The header of a session is its record 0, kind `session`.
CREATE TABLE addon_record (
    user_id     INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    record_id   TEXT NOT NULL,
    guid        TEXT NOT NULL,
    ts          timestamptz NOT NULL,
    kind        TEXT NOT NULL,
    payload     JSONB,                                         -- NULL: content dropped
    decision    TEXT CHECK (decision IN ('booked', 'left')),   -- NULL: open
    imported_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, record_id)
);
CREATE INDEX addon_record_ts ON addon_record (user_id, ts);  -- the newest one, the daily delete

-- Which records a trade rests on. No foreign key to the record: the trade outlives it.
-- `before` is for "Undo": NULL when the booking wrote the trade; `{}` when it only linked a
-- trade that was there; else that trade's old ts, qty, unit_price, total and cut, all five.
CREATE TABLE addon_trade (
    trade_id  BIGINT NOT NULL REFERENCES trade ON DELETE CASCADE,
    user_id   INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    record_id TEXT NOT NULL,
    booking   INT NOT NULL,
    booked_at timestamptz NOT NULL DEFAULT now(),
    before    JSONB,
    PRIMARY KEY (trade_id, record_id)
);
CREATE INDEX addon_trade_record ON addon_trade (user_id, record_id);
