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

-- Added in session 2 (2026-12-18). Queries 7 to 9 are new; run the whole file again.

\echo '7. C4 on live data: at equal price the newest commodity listing sells first (expected: violations 0 or a handful)'
SELECT house_id, sum((lifecycle->>'partial_fills')::bigint) AS partial_fills,
       sum((lifecycle->>'same_price_fills')::bigint) AS same_price_fills,
       sum((lifecycle->>'newest_first_violations')::bigint) AS newest_first_violations
FROM snapshot WHERE kind = 'commodities' AND lifecycle ? 'same_price_fills'
GROUP BY 1 ORDER BY 1;

\echo '8. A-13: prices of zero ever stored (expected 0 and 0)'
SELECT (SELECT count(*) FROM sku_hour WHERE min_price = 0 OR mkt_price = 0) AS sku_hour_rows,
       (SELECT count(*) FROM book_level WHERE unit_price = 0) AS book_levels;

\echo '9. B-10 by price: likely sales of single-item auctions, all against lone listings (whole history)'
\echo '   below / equal / above = a new listing of the item stood below, at or above the price in the same'
\echo '   snapshot; none = no new listing. Counts are listings, gold is their value.'
WITH h AS (
  SELECT x.sold_qty, x.sold_value, x.sold_certain_qty, x.new_qty, x.min_price,
         lag(x.n_auctions) OVER w AS prev_n, lag(x.min_price) OVER w AS prev_min
  FROM sku_hour x JOIN snapshot s USING (snapshot_id)
  WHERE s.kind = 'auctions'
  WINDOW w AS (PARTITION BY x.house_id, x.sku_id ORDER BY x.ts)
), b AS (
  SELECT *, sold_value / sold_qty AS price, prev_n = 1 AS lone,
         CASE WHEN new_qty = 0 OR min_price IS NULL THEN 'none'
              WHEN min_price < prev_min THEN 'below'
              WHEN min_price = prev_min THEN 'equal' ELSE 'above' END AS rel
  FROM h WHERE sold_qty > sold_certain_qty AND sold_qty > 0
)
SELECT CASE WHEN price < 10000 THEN '1: under 1 g' WHEN price < 100000 THEN '2: 1 to 10 g'
            WHEN price < 1000000 THEN '3: 10 to 100 g' WHEN price < 10000000 THEN '4: 100 to 1,000 g'
            ELSE '5: 1,000 g and more' END AS price_band,
       sum(sold_qty) AS all_sold, round(sum(sold_value) / 1e4) AS all_gold,
       count(*) FILTER (WHERE lone) AS lone, round(coalesce(sum(sold_value) FILTER (WHERE lone), 0) / 1e4) AS lone_gold,
       count(*) FILTER (WHERE lone AND rel = 'below') AS below,
       round(coalesce(sum(sold_value) FILTER (WHERE lone AND rel = 'below'), 0) / 1e4) AS below_gold,
       count(*) FILTER (WHERE lone AND rel = 'equal') AS equal,
       round(coalesce(sum(sold_value) FILTER (WHERE lone AND rel = 'equal'), 0) / 1e4) AS equal_gold,
       count(*) FILTER (WHERE lone AND rel = 'above') AS above,
       round(coalesce(sum(sold_value) FILTER (WHERE lone AND rel = 'above'), 0) / 1e4) AS above_gold,
       count(*) FILTER (WHERE lone AND rel = 'none') AS none,
       round(coalesce(sum(sold_value) FILTER (WHERE lone AND rel = 'none'), 0) / 1e4) AS none_gold
FROM b GROUP BY 1 ORDER BY 1;

-- Added in session 3 (2026-12-18). Query 10 is new; it alone is enough to run again:
--   sed -n '/^-- Added in session 3/,$p' scripts/p15-checks.sql | docker compose -f deploy/docker-compose.yml exec -T db psql -U fah -d fah

\echo '10. C4: where the newest-first violations of query 7 fall'
\echo '    a) by the time between the two snapshots'
SELECT CASE WHEN (lifecycle->>'gap_minutes')::numeric <= 75 THEN '1: up to 75 min'
            WHEN (lifecycle->>'gap_minutes')::numeric <= 135 THEN '2: 75 to 135 min'
            ELSE '3: over 135 min' END AS gap,
       count(*) AS snapshots,
       count(*) FILTER (WHERE (lifecycle->>'newest_first_violations')::bigint > 0) AS with_violations,
       sum((lifecycle->>'same_price_fills')::bigint) AS same_price_fills,
       sum((lifecycle->>'newest_first_violations')::bigint) AS violations
FROM snapshot WHERE kind = 'commodities' AND lifecycle ? 'same_price_fills'
GROUP BY 1 ORDER BY 1;

\echo '    b) by realm hour of the day (Europe/Paris)'
SELECT extract(hour FROM ts AT TIME ZONE 'Europe/Paris')::int AS realm_hour,
       sum((lifecycle->>'same_price_fills')::bigint) AS same_price_fills,
       sum((lifecycle->>'newest_first_violations')::bigint) AS violations
FROM snapshot WHERE kind = 'commodities' AND lifecycle ? 'same_price_fills'
GROUP BY 1 ORDER BY 1;

\echo '    c) the ten snapshots with the most'
SELECT house_id, ts, round((lifecycle->>'gap_minutes')::numeric) AS gap_min,
       (lifecycle->>'partial_fills')::bigint AS partial_fills,
       (lifecycle->>'same_price_fills')::bigint AS same_price_fills,
       (lifecycle->>'newest_first_violations')::bigint AS violations
FROM snapshot WHERE kind = 'commodities' AND lifecycle ? 'same_price_fills'
ORDER BY 6 DESC, ts LIMIT 10;

-- Added in session 4 (2026-12-19). Query 11 alone:
--   sed -n '/^-- Added in session 4/,$p' scripts/p15-checks.sql | docker compose -f deploy/docker-compose.yml exec -T db psql -U fah -d fah

\echo '11. C4: do the newest-first violations follow a pause of the snapshots (maintenance, a realm restart)?'
\echo '    a) each pause over 75 minutes, the three houses together: the snapshot that ends it (0) and the eight after it'
WITH s AS (
  SELECT house_id, ts, (lifecycle->>'gap_minutes')::numeric AS gap,
         (lifecycle->>'same_price_fills')::bigint AS fills,
         (lifecycle->>'newest_first_violations')::bigint AS viol
  FROM snapshot WHERE kind = 'commodities' AND lifecycle ? 'same_price_fills'
), p AS (
  SELECT house_id, ts AS pause_end, gap FROM s WHERE gap > 75
)
SELECT date_trunc('hour', p.pause_end) AS pause_end, round(max(p.gap)) AS pause_min, x.n AS snapshots_after,
       min(x.ts) AS ts, sum(x.fills) AS same_price_fills, sum(x.viol) AS violations
FROM p CROSS JOIN LATERAL (
  SELECT row_number() OVER (ORDER BY s.ts) - 1 AS n, s.ts, s.fills, s.viol
  FROM s WHERE s.house_id = p.house_id AND s.ts >= p.pause_end ORDER BY s.ts LIMIT 9
) x
GROUP BY 1, 3 ORDER BY 1, 3;

\echo '    b) all snapshots: within 12 hours after a pause, and the rest'
WITH s AS (
  SELECT house_id, ts, (lifecycle->>'gap_minutes')::numeric AS gap,
         (lifecycle->>'same_price_fills')::bigint AS fills,
         (lifecycle->>'newest_first_violations')::bigint AS viol
  FROM snapshot WHERE kind = 'commodities' AND lifecycle ? 'same_price_fills'
), p AS (
  SELECT house_id, ts AS pause_end FROM s WHERE gap > 75
)
SELECT CASE WHEN EXISTS (SELECT 1 FROM p WHERE p.house_id = s.house_id AND s.ts > p.pause_end
                         AND s.ts <= p.pause_end + interval '12 hours')
            THEN '1: up to 12 hours after a pause' ELSE '2: all other snapshots' END AS snapshot_is,
       count(*) AS snapshots, sum(fills) AS same_price_fills, sum(viol) AS violations,
       round(100.0 * sum(viol) / nullif(sum(fills), 0), 2) AS percent
FROM s GROUP BY 1 ORDER BY 1;
