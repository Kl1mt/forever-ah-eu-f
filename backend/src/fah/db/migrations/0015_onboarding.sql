-- P12: forced password change and problem reports (spec 02 section 5, spec 09 section 1).
--
-- `must_change_password` is set when an admin creates an account or sets a password for
-- another user (API and `fah users`), and cleared when the user changes their own. While
-- it is set, the API answers 403 `password_change_required` to everything except the
-- session check, the password change and logout.
--
-- `password_changed_at` cannot tell an admin-set password from a user-set one (both go
-- through the same update), so every existing non-admin account is flagged: its next
-- login asks for a new password. Admin accounts keep theirs (the first one's comes from
-- APP_PASSWORD_HASH, set by the owner).

ALTER TABLE app_user ADD COLUMN must_change_password BOOL NOT NULL DEFAULT false;
UPDATE app_user SET must_change_password = true WHERE NOT is_admin;

-- "Report a problem" (P12): text and the page it was sent from; listed for admins.
CREATE TABLE feedback (
    feedback_id  BIGSERIAL PRIMARY KEY,
    user_id      INT REFERENCES app_user ON DELETE SET NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    page         TEXT NOT NULL DEFAULT '' CHECK (length(page) <= 200),
    body         TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 4000),
    resolved     BOOL NOT NULL DEFAULT false
);
CREATE INDEX feedback_created ON feedback (created_at DESC);
