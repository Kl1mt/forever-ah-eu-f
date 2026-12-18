-- Read-only checks for the P15 review. Run on the VPS from the repository root, after
-- `fah replay --all` has finished:
--
--   docker compose -f deploy/docker-compose.yml exec -T db psql -U fah -d fah < scripts/p15-checks.sql
--
-- Paste the whole output into the next P15 session.

\pset footer off
\echo '1. B-11: snapshots in which an auction id appeared twice (about 1 auctions snapshot in 46 so far; kept once since P15)'
SELECT count(*) AS snapshots_with_duplicate_ids FROM diagnostic
WHERE name = 'normalize_counters' AND (result->>'duplicate_ids')::int > 0;

\echo '2. A-20: Wowhead items whose only sell price stands in the tooltip of another item (expected no row)'
-- Corrected in session 2. The first form asked for any item link before the sell price
-- and listed 114 armour-set pieces (a set piece links the other pieces; its price is its
-- own, checked against Wowhead for four of them). This form is the parser's own test:
-- the embedded tooltip starts with the other item's name as a link in a quality span.
SELECT item_id, name, vendor_sell FROM item
WHERE source = 'wowhead' AND vendor_sell IS NOT NULL
  AND tooltip ~ '<span class="q[0-9]"><a href="[^"]*/item=[0-9]'
  AND position('whtt-sellprice' in tooltip)
      > position(substring(tooltip from '<span class="q[0-9]"><a href="[^"]*/item=[0-9]') in tooltip);

\echo '3. Replay: snapshots per pipeline version (expected: all at 3, except a stream''s rows the replay could not rebuild)'
SELECT house_id, kind, pipeline_version, count(*) AS snapshots,
       count(*) FILTER (WHERE flows_done) AS with_flows
FROM snapshot GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;

\echo '4. A-12: rows of a snapshot against the one before it (how far a real market shrinks in an hour)'
SELECT house_id, kind, count(*) AS transitions,
       round(min(r)::numeric, 3) AS smallest_ratio, round(max(r)::numeric, 3) AS largest_ratio,
       round(min(r) FILTER (WHERE gap <= interval '75 minutes')::numeric, 3) AS smallest_hourly
FROM (
  SELECT house_id, kind, ts - prev_ts AS gap,
         n_rows::float / nullif(lag(n_rows) OVER (PARTITION BY house_id, kind ORDER BY ts), 0) AS r
  FROM snapshot
) x WHERE r IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2;

\echo '5. B-10: likely sales of a listing that was the only one of its item (last 3 days)'
\echo '   lone = the item had one listing in the snapshot before; no_ref = it never had 3 listings'
\echo '   in those days; over_3x = its price was over 3 times its median market price of hours with 3 listings;'
\echo '   reposted = a new listing of the item stood at or below its price in the same snapshot'
WITH r AS (
  SELECT house_id, sku_id, percentile_disc(0.5) WITHIN GROUP (ORDER BY mkt_price) AS ref
  FROM sku_hour WHERE ts > now() - interval '3 days' AND n_auctions >= 3
  GROUP BY 1, 2
), h AS (
  SELECT s.kind, x.house_id, x.sku_id, x.sold_qty, x.sold_value, x.sold_certain_qty,
         x.new_qty, x.min_price,
         lag(x.n_auctions) OVER w AS prev_n, lag(x.mkt_price) OVER w AS prev_mkt,
         lag(x.min_price) OVER w AS prev_min
  FROM sku_hour x JOIN snapshot s USING (snapshot_id)
  WHERE x.ts > now() - interval '3 days'
  WINDOW w AS (PARTITION BY x.house_id, x.sku_id ORDER BY x.ts)
)
SELECT kind,
       count(*) AS hours_with_sales, sum(sold_qty) AS sold, round(sum(sold_value) / 1e4) AS gold,
       count(*) FILTER (WHERE prev_n = 1) AS lone_hours,
       sum(sold_qty) FILTER (WHERE prev_n = 1) AS lone_sold,
       round(sum(sold_value) FILTER (WHERE prev_n = 1) / 1e4) AS lone_gold,
       count(*) FILTER (WHERE prev_n = 1 AND ref IS NULL) AS lone_no_ref,
       round(sum(sold_value) FILTER (WHERE prev_n = 1 AND ref IS NULL) / 1e4) AS lone_no_ref_gold,
       count(*) FILTER (WHERE prev_n = 1 AND prev_mkt > 3 * ref) AS lone_over_3x,
       round(sum(sold_value) FILTER (WHERE prev_n = 1 AND prev_mkt > 3 * ref) / 1e4) AS lone_over_3x_gold,
       count(*) FILTER (WHERE prev_n = 1 AND new_qty > 0 AND min_price <= prev_min) AS lone_reposted,
       round(sum(sold_value) FILTER (WHERE prev_n = 1 AND new_qty > 0 AND min_price <= prev_min) / 1e4)
         AS lone_reposted_gold
FROM h LEFT JOIN r USING (house_id, sku_id)
WHERE sold_qty > sold_certain_qty GROUP BY kind ORDER BY kind;

\echo '6. B-10: the ten dearest of them'
WITH h AS (
  SELECT x.house_id, x.sku_id, x.ts, x.sold_qty, x.sold_value, x.sold_certain_qty,
         lag(x.n_auctions) OVER w AS prev_n
  FROM sku_hour x WHERE x.ts > now() - interval '3 days'
  WINDOW w AS (PARTITION BY x.house_id, x.sku_id ORDER BY x.ts)
)
SELECT h.house_id, i.name, k.bonus_key, h.ts, h.sold_qty, round(h.sold_value / 1e4) AS gold
FROM h JOIN sku k USING (sku_id) LEFT JOIN item i USING (item_id)
WHERE h.prev_n = 1 AND h.sold_qty > h.sold_certain_qty
ORDER BY h.sold_value DESC LIMIT 10;
