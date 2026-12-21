-- When a recommendation first appeared.
--
-- Every hourly run replaces a house's opportunities with new rows, so `generated_at` is
-- always the newest run and a page could not tell a recommendation that has stood for a
-- day from one that came with the last snapshot. `first_seen` is carried from the active
-- row a new row replaces (same strategy, houses, sku, profile, recipe and owner). NULL
-- means the row's own `generated_at`: every row written before this migration, and a
-- row that replaced nothing.
ALTER TABLE opportunity ADD COLUMN first_seen timestamptz;
