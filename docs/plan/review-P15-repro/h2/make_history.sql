-- Extends the private dev copy (fah_dev_h2) to about 70 days of hourly rows by shifting
-- the 12 real hours back in steps of 12 hours (139 copies): same skus, same row shape.
SELECT count(*) FROM ensure_sku_hour_partitions('2026-10-05 00:00+00', '2026-12-16 00:00+00');
INSERT INTO snapshot (house_id, kind, ts, prev_ts, fetched_at, n_rows, processed_at, pipeline_version, flows_done)
SELECT s.house_id, s.kind, s.ts - k * interval '12 hours', s.ts - k * interval '12 hours' - interval '1 hour',
       s.fetched_at - k * interval '12 hours', s.n_rows, s.processed_at - k * interval '12 hours', s.pipeline_version, true
FROM snapshot s, generate_series(1, 139) k;
UPDATE snapshot SET prev_ts = ts - interval '1 hour', flows_done = true WHERE prev_ts IS NULL;
INSERT INTO sku_hour
SELECT h.house_id, h.sku_id, h.ts - k * interval '12 hours', s2.snapshot_id, h.min_price, h.mkt_price,
       h.median_price, h.qty, h.n_auctions, h.n_bid_only, h.qty_5pct, h.qty_10pct, h.qty_25pct, h.sold_qty,
       h.sold_value, h.sold_certain_qty, h.ambiguous_qty, h.cancelled_qty, h.expired_qty, h.new_qty, h.gap_minutes
FROM sku_hour h
JOIN snapshot s ON s.snapshot_id = h.snapshot_id
CROSS JOIN generate_series(1, 139) k
JOIN snapshot s2 ON s2.house_id = s.house_id AND s2.kind = s.kind AND s2.ts = s.ts - k * interval '12 hours';
ANALYZE;
SELECT c.relname, c.reltuples::bigint FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
WHERE i.inhparent = 'sku_hour'::regclass ORDER BY 1;
