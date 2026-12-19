-- P15 (review C-11): making a sku_hour piece, as 0016 does it, with two corrections.
--
-- 1. Two sessions that ask for the same new piece at once (the daily maintenance, the
--    pipeline, `fah replay`): the second saw no table, waited for the first and then
--    failed with "relation already exists" in spite of IF NOT EXISTS, which tests for
--    the name before it waits. It now takes that error as "made" and returns the name.
-- 2. The create needs an exclusive lock on sku_hour. Behind a transaction that holds the
--    table (the nightly dump, a session left open) it waited without limit, and every
--    reader of sku_hour waited behind it. It now gives up after 10 s with
--    lock_not_available, like the drop of a piece (`DROP_LOCK_TIMEOUT` in
--    fah.analytics.rollup); the caller's job fails and its next run tries again.
--
-- The body is otherwise that of 0016. A piece that exists is returned without a lock.
CREATE OR REPLACE FUNCTION ensure_sku_hour_partition(at timestamptz) RETURNS text
LANGUAGE plpgsql
SET lock_timeout = '10s'
AS $$
DECLARE
    u       timestamp := at AT TIME ZONE 'UTC';
    m_lo    timestamp := date_trunc('month', at AT TIME ZONE 'UTC');
    m_hi    timestamp := date_trunc('month', at AT TIME ZONE 'UTC') + interval '1 month';
    monthly text := 'sku_hour_' || to_char(at AT TIME ZONE 'UTC', 'YYYYMM');
    lo      timestamp := greatest(date_trunc('week', at AT TIME ZONE 'UTC'), m_lo);
    hi      timestamp := least(date_trunc('week', at AT TIME ZONE 'UTC') + interval '7 days', m_hi);
    name    text := 'sku_hour_' || to_char(lo, 'YYYYMMDD');
BEGIN
    IF to_regclass(monthly) IS NOT NULL THEN
        RETURN monthly;
    END IF;
    IF to_regclass(name) IS NULL THEN
        BEGIN
            EXECUTE format(
                'CREATE TABLE IF NOT EXISTS %I PARTITION OF sku_hour FOR VALUES FROM (%L) TO (%L)',
                name, lo AT TIME ZONE 'UTC', hi AT TIME ZONE 'UTC');
        EXCEPTION WHEN duplicate_table OR unique_violation THEN
            NULL;  -- another session made it between the test above and the create
        END;
    END IF;
    RETURN name;
END $$;
