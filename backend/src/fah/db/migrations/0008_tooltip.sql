-- 0008: stored Wowhead tooltip HTML (spec 01 section 5 "Tooltips", spec 02; P08 task 13).

-- The tooltip HTML as Wowhead sent it; the API sanitises it when serving.
-- tooltip_status: NULL to fetch, 'ok', 'none' (Wowhead answered 404), 'failed' (retried
-- after a day). Wowhead-sourced items already hold the document in `raw`.
ALTER TABLE item
    ADD COLUMN tooltip        TEXT,
    ADD COLUMN tooltip_status TEXT CHECK (tooltip_status IN ('ok', 'none', 'failed')),
    ADD COLUMN tooltip_at     timestamptz;

UPDATE item SET tooltip = raw->>'tooltip', tooltip_status = 'ok', tooltip_at = fetched_at
WHERE source = 'wowhead' AND raw ? 'tooltip';

-- The `?bonus=` tooltip of the key's sample item (the one fetched for the suffix name).
-- tooltip_at NULL: fetch again (rows named before this migration).
ALTER TABLE bonus_suffix
    ADD COLUMN tooltip    TEXT,
    ADD COLUMN tooltip_at timestamptz;
