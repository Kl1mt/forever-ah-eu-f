# P09B — Multiple users

**Goal.** About ten people (more later) use one installation. Each has their own login,
settings and characters with professions, and gets advice sized to their own budget,
risk profile and professions. Market data (snapshots, history, statistics) is collected
once and shared. One admin (the owner) manages accounts and alone sees the System,
Jobs and Diagnostics pages.

Inserted between P09 and P10 at the user's request (2026-12-16): the ledger (P10) and
alerts (P11) store per-user data, so users come first. Runs before P10.

**Prerequisites.** P09 merged.

**Read.** `docs/spec/09-app.md` (sections 1 and 2, the P05 and P08 rows),
`docs/spec/02-data-model.md` (section 5), `docs/spec/07-strategies.md` (sections 2 and 6),
`docs/spec/08-crafting.md` (sections 2 to 4), `docs/spec/10-ops.md` (sections on access
and secrets).

## User answers (2026-12-16)

- About 10 users now, maybe more later. All on the same realm and faction now; that may
  change, so the home house stays a per-user setting.
- One admin, the owner: System pages and an admin panel. Everyone else is equal.
- Access stays Tailscale for now (the owner shares the app's machine with each user).
  Later the app moves to a real domain on the public internet: build login and sessions
  so that move needs no redesign (see task 8).

## Decisions after the plan review (2026-12-16)

1. **Users chasing the same deals.** Every opportunity and craft row shows how many other
   users have it in today's plan (a counter, no names), so people can spread out. P10
   adds the second half: quantities other users logged as bought are subtracted from
   what is recommended to the rest.
2. **Privacy.** Users do not see each other's data. The admin has insight: per user the
   settings, characters, today's plan, and from P10 trades and profit (read-only views in
   the admin panel). A group leaderboard may follow later; not in this phase.
3. **Accounts.** No sign-up, no email, no two-factor login: the admin creates accounts
   and resets passwords. Two-factor is reconsidered with the public-domain move.
4. **Characters.** Name, house, professions with skill; advice uses all of a user's
   characters together, not per character.
5. **Size.** Two sessions expected: tasks 1 to 3 and 6 first (accounts, scoping, admin),
   then 4, 5, 7 to 9.

## Design (confirmed in the review above)

- **Accounts.** Table `app_user` (`user_id`, `username` unique case-insensitive,
  `password_hash` argon2, `is_admin`, `disabled`, `created_at`, `last_login_at`). No public
  sign-up: the admin creates accounts and sets a first password; users change their own.
  The session cookie carries the user id (signed, as today) and is invalidated when the
  password changes or the account is disabled. Lockout per username and per address.
- **Migration of today's data.** The first migration creates the admin from
  `APP_PASSWORD_HASH` (username from a new setting `ADMIN_USERNAME`) and moves every row of
  `setting` that is a user preference to that user. After that `APP_PASSWORD_HASH` is only
  read if no admin exists (bootstrap), and `fah users` (CLI) can create or reset users.
- **Per-user data.** `user_setting(user_id, key, value)` replaces `setting` for user keys
  (home house, budget, risk profile, time zone, `allow_subcraft`); `setting` keeps
  installation-wide keys. `character(character_id, user_id, name, house_id, note)` and
  `character_profession(character_id, profession_id, skill)`. Watchlist gets `user_id`.
  The crafting job uses the union of a user's characters' professions (highest skill).
- **Shared versus personal advice.** Generation keeps running once per house, but with
  the most permissive settings of any profile and no budget, producing candidates. The
  API filters candidates per user (tiers of the user's profile, `MIN_ROI`, `MIN_PROFIT`)
  and re-sizes them to the user's budget and position cap with the existing re-plan path
  (spec 07 section 6). Check with the spec 07 examples that a candidate filtered for a
  profile equals what generation with that profile would have emitted; record any gap.
- **Crafting per user.** Sub-crafts and the profession filter depend on the user, so the
  crafting job runs per user with professions set (about 0.5 s each per house), writing
  `craft_calc` keyed by `user_id`; users without professions share one run without
  sub-crafts. Craft opportunities carry `user_id`.
- **Admin.** `is_admin` gates `/api/system`, `/api/jobs`, `/api/diagnostics` and the new
  `/api/admin/users` (list, create, disable, reset password, make admin). Non-admins get
  403 and do not see those pages in the navigation.

## Tasks

1. Migration and data model as above; existing single-user data becomes the admin's.
   Tests: an upgrade from a P09 database keeps every setting and opportunity.
2. Auth: per-user login, sessions bound to the user, logout, password change, lockout
   per username. Tests: wrong user, disabled user, cookie after a password change,
   lockout.
3. Every user-data endpoint scoped by the session's user (settings, watchlist, plan,
   crafting, opportunities). Tests: user B never sees user A's data, through every
   endpoint.
4. Candidate generation and per-user filtering and sizing (see the design). Tests against
   the spec 07 examples per profile.
5. Crafting per user; characters and professions on the Settings page (one block per
   character: name, house, professions with skill).
6. Admin panel page and admin-only routes; `fah users list|add|reset|disable` in the CLI.
   Admin insight: read-only view of any user's settings, characters and today's plan.
6b. "In N other plans" counter on opportunity and craft rows (decision 1): the number of
   other active users whose current plan contains the row; no names. Define "active" in
   the spec (proposed: logged in within 7 days and a budget set).
7. Page checks: two users see different budgets, plans and crafting rows; a non-admin
   cannot open the System page or the admin API.
8. Public-domain readiness (not the move itself): sessions with `Secure`, `HttpOnly`,
   `SameSite=Lax`; CSRF protection on every state-changing request; rate limits per user;
   password rules (length 12+); write down in spec 10 what the move needs (DNS, Caddy
   with a real certificate, firewall, backups first). The move is a later phase.
9. Specs 02, 09 and 10 updated; P10 and P11 phase files checked so their tables carry
   `user_id`.

## Acceptance criteria

- Two test users with different budgets, profiles and characters get different plans and
  crafting advice from the same market data.
- A non-admin cannot reach admin data through the UI or the API.
- The counter shows 1 on a row that a second test user's plan contains, and the admin
  can open that user's plan read-only.
- The upgrade from a P09 database loses nothing; the owner logs in as admin.
- Screenshots in `docs/plan/screens/P09B/`.

## Out of scope

The move to a public domain (later phase); sharing data between users (shared budgets,
group plans); more realms or rulesets than today's three houses.

## Deploy

Standard update; then `docker compose exec worker fah users add <name>` for each user
(or the admin panel), and share the Tailscale machine with each user.
