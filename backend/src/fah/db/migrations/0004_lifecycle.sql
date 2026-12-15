-- 0004: listing lifecycle and inferred sales (spec 04, spec 03 section 6; P04).

-- Diagnostic counters of the transition that produced the snapshot's flows (spec 04
-- section 5); the daily diagnostics aggregate them. NULL before pipeline version 2.
ALTER TABLE snapshot ADD COLUMN lifecycle JSONB;
