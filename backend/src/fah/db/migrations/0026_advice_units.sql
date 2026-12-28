-- 0026: the units a prediction is for (spec 09, `GET /api/advice-scores`).
--
-- `qty` counts what the plan counts: units for a flip, crafts for a craft. Sales count units, so
-- the prediction of a craft was scaled by too much: 5 crafts of 5 units each showed five times
-- the expected profit once all 25 units were sold. `units` is the units of all `qty`.

ALTER TABLE trade_advice ADD COLUMN units INT;

UPDATE trade_advice SET units = qty WHERE strategy <> 'craft';

-- A craft's from its opportunity, which is kept for 90 days, longer than there are such rows. A
-- plan cut to the cooldown has its units cut in proportion, as `personal.cap_crafts` does.
-- NULL where the opportunity does not say.
UPDATE trade_advice a
   SET units = floor((o.details->>'units')::numeric * a.qty / o.qty)
  FROM opportunity o
 WHERE a.strategy = 'craft' AND o.opp_id = a.opp_id AND o.qty > 0
   AND jsonb_typeof(o.details->'units') = 'number';
