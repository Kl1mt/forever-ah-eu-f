-- P09B: several users (spec 02 section 5).
--
-- Accounts, per-user settings, characters with professions, and the watchlist per user.
-- Every user preference that lived in `setting` moves to user 1, the admin. Its username
-- and password come from ADMIN_USERNAME and APP_PASSWORD_HASH at the next `fah migrate`
-- or API start (fah.db.users.bootstrap_admin), which fills an empty password hash only.

CREATE TABLE app_user (
    user_id        SERIAL PRIMARY KEY,
    username       TEXT NOT NULL CHECK (username ~ '^[A-Za-z0-9_.-]{1,32}$'),
    password_hash  TEXT NOT NULL DEFAULT '',
    is_admin       BOOL NOT NULL DEFAULT false,
    disabled       BOOL NOT NULL DEFAULT false,
    created_at     timestamptz NOT NULL DEFAULT now(),
    last_login_at  timestamptz,
    password_changed_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX app_user_username ON app_user (lower(username));

INSERT INTO app_user (user_id, username, is_admin) VALUES (1, 'admin', true);
SELECT setval('app_user_user_id_seq', 1);

CREATE TABLE user_setting (
    user_id    INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    key        TEXT NOT NULL,
    value      JSONB NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, key)
);

CREATE TABLE character (
    character_id SERIAL PRIMARY KEY,
    user_id      INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    name         TEXT NOT NULL,
    house_id     SMALLINT NOT NULL,
    note         TEXT,
    position     SMALLINT NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX character_user_name ON character (user_id, lower(name));

CREATE TABLE character_profession (
    character_id  INT NOT NULL REFERENCES character ON DELETE CASCADE,
    profession_id INT NOT NULL,
    skill         SMALLINT CHECK (skill BETWEEN 1 AND 300),
    PRIMARY KEY (character_id, profession_id)
);

-- User keys move from `setting` to user 1.
INSERT INTO user_setting (user_id, key, value, updated_at)
SELECT 1, key, value, updated_at FROM setting
WHERE key IN ('home_house', 'budget', 'risk_profile', 'time_zone', 'allow_subcraft',
              'cooldowns_ready');

-- Characters: the P09 JSON list [{name, house_id, professions: [{id, skill}]}].
INSERT INTO character (user_id, name, house_id, position)
SELECT 1, btrim(c.value->>'name'), (c.value->>'house_id')::smallint, (c.ord - 1)::smallint
FROM setting s, jsonb_array_elements(s.value) WITH ORDINALITY AS c(value, ord)
WHERE s.key = 'characters' AND jsonb_typeof(s.value) = 'array'
  AND jsonb_typeof(c.value->'name') = 'string' AND btrim(c.value->>'name') <> ''
  AND jsonb_typeof(c.value->'house_id') = 'number'
ON CONFLICT DO NOTHING;

INSERT INTO character_profession (character_id, profession_id, skill)
SELECT ch.character_id, (p.value->>'id')::int, max((p.value->>'skill')::int)::smallint
FROM setting s, jsonb_array_elements(s.value) AS c(value)
JOIN character ch ON ch.user_id = 1 AND lower(ch.name) = lower(btrim(c.value->>'name'))
CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof(c.value->'professions') = 'array'
         THEN c.value->'professions' ELSE '[]'::jsonb END) AS p(value)
WHERE s.key = 'characters' AND jsonb_typeof(s.value) = 'array'
  AND jsonb_typeof(p.value->'id') = 'number'
GROUP BY 1, 2;

DELETE FROM setting
WHERE key IN ('home_house', 'budget', 'risk_profile', 'time_zone', 'allow_subcraft',
              'cooldowns_ready', 'characters');

-- The watchlist belongs to a user; today's rows to user 1.
ALTER TABLE watchlist ADD COLUMN user_id INT NOT NULL DEFAULT 1
    REFERENCES app_user ON DELETE CASCADE;
ALTER TABLE watchlist ALTER COLUMN user_id DROP DEFAULT;
ALTER TABLE watchlist DROP CONSTRAINT watchlist_pkey;
ALTER TABLE watchlist ADD PRIMARY KEY (user_id, sku_id, house_id);
