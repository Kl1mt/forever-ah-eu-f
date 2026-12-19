-- P15 (review session 3, the alerts section): a built-in alert for a refused hourly
-- retention.
--
-- The daily maintenance drops the `sku_hour` pieces older than the retention, oldest
-- first, and refuses a piece whose days lack their daily rows or whose lock it cannot
-- get. A refused piece holds back every newer one, so the hourly history grows until
-- somebody looks. The result is stored as the diagnostic `hourly_retention` (`ok` is
-- false when a piece was refused); until now only a mark on the System page said so.
-- The built-in rule `retention_refused` fires once per refused piece (spec 10 section 5).
--
-- Both CHECK constraints of `alert_rule` list the built-in kinds (migration 0014), so
-- both are replaced.
ALTER TABLE alert_rule
    DROP CONSTRAINT alert_rule_kind_check,
    DROP CONSTRAINT alert_rule_check;
ALTER TABLE alert_rule
    ADD CONSTRAINT alert_rule_kind_check
        CHECK (kind IN ('price_below', 'price_above', 'z_below', 'opportunity', 'position',
                        'collector_stale', 'disk', 'schema_drift', 'job_failed',
                        'retention_refused')),
    ADD CONSTRAINT alert_rule_check
        CHECK ((user_id IS NULL) = (kind IN ('collector_stale', 'disk', 'schema_drift',
                                             'job_failed', 'retention_refused')));

INSERT INTO alert_rule (user_id, kind) VALUES (NULL, 'retention_refused');
