-- P09B second session: advice per user (spec 02 sections 3 to 5, spec 07 section 6b,
-- spec 08 section 4).
--
-- Flip opportunities are generated once per house for each risk profile, without a budget
-- (`profile`; NULL for vendor flips, which no profile changes). Craft calculations and
-- craft opportunities belong to a crafting owner (`user_id`): a user with professions, or
-- 0 for the shared run of every user without professions.

ALTER TABLE opportunity ADD COLUMN profile TEXT
    CHECK (profile IN ('conservative', 'balanced', 'aggressive'));
ALTER TABLE opportunity ADD COLUMN user_id INT;  -- craft rows only; 0 = shared run
CREATE INDEX opportunity_profile ON opportunity (profile) WHERE active;

-- Today's flip rows were generated with the admin's profile; vendor rows fit every profile.
UPDATE opportunity SET profile = coalesce(
    (SELECT value #>> '{}' FROM user_setting WHERE user_id = 1 AND key = 'risk_profile'),
    'balanced')
WHERE strategy IN ('dip', 'route', 'cycle');

-- Today's crafting rows were calculated with the admin's characters (or for nobody).
ALTER TABLE craft_calc ADD COLUMN user_id INT NOT NULL DEFAULT 0;
UPDATE craft_calc SET user_id = 1
WHERE EXISTS (SELECT 1 FROM character c JOIN character_profession USING (character_id)
              WHERE c.user_id = 1);
ALTER TABLE craft_calc DROP CONSTRAINT craft_calc_pkey;
ALTER TABLE craft_calc ADD PRIMARY KEY (user_id, house_id, recipe_id);
UPDATE opportunity SET user_id = (SELECT coalesce(max(user_id), 0) FROM craft_calc)
WHERE strategy = 'craft';

-- "Active" users for the counter of other plans (spec 09): seen within 7 days.
ALTER TABLE app_user ADD COLUMN last_seen_at timestamptz;
UPDATE app_user SET last_seen_at = last_login_at;
