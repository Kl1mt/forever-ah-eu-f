-- Weekly sku_hour partitions (P13, spec 02 section 7). A monthly partition is dropped only
-- when the whole month is older than HOURLY_RETENTION_DAYS, so the table held up to 31
-- days more than the retention; a week piece holds at most 7.
--
-- `sku_hour_YYYYMMDD` holds [lo, hi): lo is the UTC Monday of `at`'s week, clipped to the
-- start of `at`'s UTC month, hi the next Monday, clipped to the next month's start. A
-- month that already has a monthly partition `sku_hour_YYYYMM` (made before this
-- migration) keeps using it, so ranges never overlap. Idempotent; returns the name.
CREATE OR REPLACE FUNCTION ensure_sku_hour_partition(at timestamptz) RETURNS text
LANGUAGE plpgsql AS $$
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
        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS %I PARTITION OF sku_hour FOR VALUES FROM (%L) TO (%L)',
            name, lo AT TIME ZONE 'UTC', hi AT TIME ZONE 'UTC');
    END IF;
    RETURN name;
END $$;

-- Every partition [lo, hi] touches, oldest first (for bulk loads over a range).
CREATE FUNCTION ensure_sku_hour_partitions(lo timestamptz, hi timestamptz) RETURNS SETOF text
LANGUAGE plpgsql AS $$
DECLARE
    t    timestamptz := lo;
    seen text[] := '{}';
    n    text;
BEGIN
    LOOP
        n := ensure_sku_hour_partition(least(t, hi));
        IF NOT n = ANY(seen) THEN
            seen := seen || n;
            RETURN NEXT n;
        END IF;
        EXIT WHEN t >= hi;
        t := t + interval '1 day';  -- every piece is at least one day long
    END LOOP;
END $$;

-- Monthly partitions made ahead for months that have not begun are empty: drop them so
-- those months get week pieces. The current month's partition stays.
DO $$
DECLARE
    r     record;
    empty boolean;
BEGIN
    FOR r IN
        SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = 'sku_hour'::regclass AND c.relname ~ '^sku_hour_[0-9]{6}$'
          AND to_date(substr(c.relname, 10), 'YYYYMM')
              > date_trunc('month', now() AT TIME ZONE 'UTC')::date
    LOOP
        EXECUTE format('SELECT NOT EXISTS (SELECT 1 FROM %I)', r.relname) INTO empty;
        IF empty THEN
            EXECUTE format('DROP TABLE %I', r.relname);
        END IF;
    END LOOP;
END $$;
