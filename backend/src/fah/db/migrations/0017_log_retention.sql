-- P15 (review C-8): job_run, diagnostic and alert_event are kept 90 days (spec 02
-- section 7; `fah.db.jobs.prune_logs`, run by the daily maintenance).
--
-- The delete finds the rows that crossed the line by their time. Every index these
-- tables had leads with another column (job, name, user_id), so it would have read the
-- whole table each day.
CREATE INDEX job_run_started ON job_run (started_at);
CREATE INDEX diagnostic_run ON diagnostic (run_at);
CREATE INDEX alert_event_fired ON alert_event (fired_at);

-- The newest event of a rule: the delete keeps it whatever its age, because the Alerts
-- page shows it as "Last fired"; that page read all of alert_event once per rule for it.
CREATE INDEX alert_event_rule ON alert_event (rule_id, fired_at DESC)
    WHERE rule_id IS NOT NULL;
