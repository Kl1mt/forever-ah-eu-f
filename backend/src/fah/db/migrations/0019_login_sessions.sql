-- P15 (review area h1; the user's answers Q4 and Q5 of 2026-12-19).
--
-- unlock_requested: set by `fah users unlock <name>`. The login lock lives in the
--   memory of the api process, which a command in another container cannot reach. The
--   api reads this flag with the user's row at the next login for that name, lifts the
--   lock and clears the flag. No restart is needed.
-- session_epoch: counted up by a logout and when the account is disabled. It is part of
--   the fingerprint in the session cookie, so every cookie issued to the user before is
--   refused from then on (a copied cookie too, and old cookies after disable and
--   enable). 0 keeps the fingerprint of the cookies issued before this migration:
--   nobody is logged out by the upgrade.
ALTER TABLE app_user
    ADD COLUMN unlock_requested BOOL NOT NULL DEFAULT false,
    ADD COLUMN session_epoch INT NOT NULL DEFAULT 0;
