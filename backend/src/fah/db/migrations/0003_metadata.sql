-- 0003: item metadata, icons, suffix names, vendor items (spec 01 sections 5, 6;
-- spec 02 section 1; P03).
--
-- The metadata queue is the `item` table itself: a row is due when
--   status = 'pending', or retry_at <= now() (404 or failure), or fetched_at is older
--   than 30 days (refresh).
-- Priority is how much of the item is listed now (`book_level`), so traded items first.

ALTER TABLE item
    ADD COLUMN name_i18n         JSONB,
    ADD COLUMN quality           SMALLINT,
    ADD COLUMN class_id          SMALLINT,
    ADD COLUMN subclass_id       SMALLINT,
    ADD COLUMN class_name        TEXT,
    ADD COLUMN subclass_name     TEXT,
    ADD COLUMN item_level        SMALLINT,
    ADD COLUMN required_level    SMALLINT,
    ADD COLUMN inventory_type    TEXT,
    ADD COLUMN vendor_sell       BIGINT,          -- NULL unknown, 0 vendor pays nothing
    ADD COLUMN vendor_list_price BIGINT,
    ADD COLUMN purchase_quantity INT,
    ADD COLUMN max_stack         INT,
    ADD COLUMN is_stackable      BOOL,
    ADD COLUMN icon              TEXT,            -- file name stem under data/icons/
    ADD COLUMN icon_status       TEXT,            -- NULL to do, 'ok', 'missing'
    ADD COLUMN source            TEXT CHECK (source IN ('blizzard', 'wowhead')),
    ADD COLUMN retry_at          timestamptz,
    ADD COLUMN raw               JSONB;

-- status: 'pending' (never fetched), 'ok', 'unknown' (both sources failed; retry_at set).
ALTER TABLE item ADD CONSTRAINT item_status_check
    CHECK (status IN ('pending', 'ok', 'unknown'));

CREATE INDEX item_due ON item (fetched_at) WHERE status = 'ok';
CREATE INDEX item_name_lower ON item (lower(name));

-- Suffix names come from the Wowhead tooltip with `?bonus=` applied (P03 finding). The
-- suffix depends on the bonus key only (12742 is 'of Frost Protection' on every item),
-- so one tooltip per bonus key names every sku with that key; `sku.suffix_name` is
-- copied from here. status: 'ok', 'none' (the tooltip shows no suffix), 'failed'
-- (retry after 7 days). `suffixes.yaml` entries override (source 'manual').
CREATE TABLE bonus_suffix (
    bonus_key      TEXT PRIMARY KEY,
    suffix_name    TEXT,
    status         TEXT NOT NULL CHECK (status IN ('ok', 'none', 'failed')),
    source         TEXT NOT NULL CHECK (source IN ('wowhead', 'manual')),
    sample_item_id INT,
    fetched_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sku_bonus_key ON sku (bonus_key) WHERE bonus_key <> '';

CREATE TABLE vendor_item (
    item_id INT PRIMARY KEY,
    price   BIGINT NOT NULL CHECK (price >= 0),
    note    TEXT
);
