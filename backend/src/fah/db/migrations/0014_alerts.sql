-- P11: alert rules, their firing state, events (spec 02 section 5, spec 09 section 4).
--
-- A rule with user_id NULL is built in (collector_stale, disk, schema_drift, job_failed):
-- evaluated by the api service's five-minute timer, shown to admins only. User rules are
-- evaluated by the worker after each processed snapshot.

CREATE TABLE alert_rule (
    rule_id     SERIAL PRIMARY KEY,
    user_id     INT REFERENCES app_user ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN ('price_below', 'price_above', 'z_below',
                                              'opportunity', 'position', 'collector_stale',
                                              'disk', 'schema_drift', 'job_failed')),
    params      JSONB NOT NULL DEFAULT '{}',
    enabled     BOOL NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    CHECK ((user_id IS NULL) = (kind IN ('collector_stale', 'disk', 'schema_drift',
                                         'job_failed')))
);
CREATE INDEX alert_rule_user ON alert_rule (user_id);
CREATE UNIQUE INDEX alert_rule_builtin ON alert_rule (kind) WHERE user_id IS NULL;

INSERT INTO alert_rule (user_id, kind)
VALUES (NULL, 'collector_stale'), (NULL, 'disk'), (NULL, 'schema_drift'), (NULL, 'job_failed');

-- The subjects of a rule whose condition held at the last evaluation (fire once, then
-- again only after the condition has been false: spec 09 section 4).
CREATE TABLE alert_state (
    rule_id  INT NOT NULL REFERENCES alert_rule ON DELETE CASCADE,
    subject  TEXT NOT NULL,
    since    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (rule_id, subject)
);

-- kind: a rule kind, or 'briefing', 'digest', 'test'. delivered: NULL = in-app only
-- (no webhook, or the user turned Discord off), false = waiting for Discord, true = sent.
CREATE TABLE alert_event (
    event_id   BIGSERIAL PRIMARY KEY,
    user_id    INT REFERENCES app_user ON DELETE CASCADE,  -- NULL: built in (admins)
    rule_id    INT REFERENCES alert_rule ON DELETE SET NULL,
    kind       TEXT NOT NULL,
    subject    TEXT NOT NULL DEFAULT '',
    fired_at   timestamptz NOT NULL DEFAULT now(),
    payload    JSONB NOT NULL DEFAULT '{}',
    delivered  BOOL,
    attempts   SMALLINT NOT NULL DEFAULT 0,
    sent_at    timestamptz
);
CREATE INDEX alert_event_user ON alert_event (user_id, fired_at DESC);
CREATE INDEX alert_event_pending ON alert_event (event_id) WHERE delivered = false;
-- one briefing per scheduled time and one digest per snapshot
CREATE UNIQUE INDEX alert_event_once ON alert_event (user_id, kind, subject)
    WHERE kind IN ('briefing', 'digest');
