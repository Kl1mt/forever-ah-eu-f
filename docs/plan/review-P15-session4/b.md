# P15 session 4, fixer b: login, sessions, the API's event loop, input checks

## Fixed

| id | what holds now | test | commit |
|---|---|---|---|
| h1-2 | No request waits on the event loop any more. Every handler and every dependency is a plain `def` (FastAPI runs those in worker threads); the body is read by the one coroutine `common.read_body` (`raw: RawBody`), named before `Conn` so that a slow upload holds no pooled connection. A login that arrives while the four connections are busy waits in its thread and answers 200; the health check keeps answering. Argon2 runs two at a time at most (it ran one at a time on the event loop; in threads forty at once would take 2.5 GiB). | `test_review_p15_h1.py::test_no_route_runs_on_the_event_loop`, `::test_a_login_does_not_freeze_the_api_when_the_pool_is_busy` (from `repro/loop_freeze.py`), `::test_argon2_runs_two_at_a_time_at_most` | 2c8f900 |
| h1-2 (a), (b) | The two things the event loop used to serialise by accident hold in threads. (a) A username created between the check and the insert (two requests, or `fah users add` at the same moment) answers 409, not 500. (b) A login try is counted on the username and on the address before the password is checked: twelve wrong passwords sent together are five guesses (four 401, then 429), not twelve. No pooled connection is held while argon2 runs (login and password change), so waiting logins cannot use up the pool. | `test_review_p15_h1.py::test_logins_at_the_same_moment_get_five_guesses_not_one_each`, `::test_a_username_created_meanwhile_is_a_409` (from `repro/create_race.py`) | 5fa87e2 |
| h1-1 (Q3) | The spec's "about 20 guesses a day per username" holds at any pace. Wrong passwords are also counted over a day: the 20th within 24 hours locks the username (or the address) for 24 hours and tells the admins. Four wrong passwords per 15 minutes from new addresses are 20 guesses in a day now, not 384. The table of keys cannot grow without bound (a key lives a day; above 100,000 keys only locked and struck keys stay). | `test_review_p15_h1.py::test_twenty_failures_in_a_day_lock_for_a_day` (the spec's example), `::test_about_20_guesses_a_day_per_username` (from `repro/test_lockout.py`), `::test_a_flood_of_one_off_keys_does_not_fill_the_memory` | 1b22bd7 |
| Q4 | The lock stays per login name. `fah users unlock <name>` lifts it without an api restart. How the command reaches the lock: the lock is in the memory of the api process and the command runs in the worker container, so the command sets a flag on the account (`app_user.unlock_requested`, migration 0019); the api reads the flag with the user's row at the next login for that name, forgets the name's record and the records of the addresses its wrong passwords came from (a user who mistyped five times is locked by name and by address for the same failures), clears the flag and tries that login as the first. I kept the lock in memory (smallest change: no write to the database per wrong password, the existing tests of the lock stand). | `test_review_p15_h1.py::test_fah_users_unlock_lifts_a_lock_without_a_restart`, `::test_lift_forgets_the_username_and_the_addresses_of_its_failures` | 1617455 |
| Q5 | A logout and disabling an account make the server refuse every login cookie issued to that user before: the copied cookie, the other devices, and the old cookies after disable and enable. One counter per user (`app_user.session_epoch`, migration 0019) is part of the cookie's fingerprint; `POST /api/logout`, the admin panel's disable and `fah users disable` count it up. A password change ends the sessions as before. The upgrade logs nobody out (counter 0 keeps the old fingerprint). The frontend is not changed (i-10 is fixer e's). | `test_review_p15_h1.py::test_logout_ends_every_session_of_the_user`, `::test_disabling_ends_the_sessions_for_good`, `::test_a_password_change_still_ends_the_other_sessions`, `::test_the_fingerprint_carries_the_session_counter` (from `repro/test_sessions.py`) | 18640fa |
| h1-3 | The current password cannot be guessed without limit through `POST /api/password`. A wrong `current` counts on the username's lock like a wrong login: the fifth in 15 minutes (or the 20th in a day) answers 429, locks the name and tells the admins; the right password is refused during the lock; a right one clears the count. The open session goes on. | `test_review_p15_h1.py::test_the_current_password_cannot_be_guessed_without_limit` (from `repro/test_inputs.py`) | h1-3c |

## Recorded, not fixed

(none yet)

## Spec corrected

- `docs/spec/09-app.md` section 1, Auth, the P13 paragraph. The sentence "That leaves
  about 20 guesses a day per username" stays (Q3). New after it: failures are also
  counted over a day, the 20th in 24 hours locks for 24 hours, with a worked example
  (a unit test); a try is counted before its password is checked; the two key forms.
- `docs/spec/09-app.md` section 1, same paragraph. Old: "A restart of the api clears
  every lockout (the admin's way to unlock a user early)." New: the restart still clears
  them, and `fah users unlock <name>` lifts one account's lock without a restart, with
  how it works.
- `docs/spec/09-app.md` section 1, the P05 and P09B paragraphs ("Spec to correct",
  third item, overtaken by Q5). Old: "nothing is stored server side. Logout clears the
  cookie." New: no session is stored; logout also ends the user's sessions on the
  server; a new P15 paragraph says how (the counter in the fingerprint, what counts it
  up, that the upgrade logs nobody out).
- `docs/spec/09-app.md` section 1, endpoint table, `POST /api/password`: new, what a
  wrong `current` counts on and the 429.
- `docs/spec/10-ops.md` section 8: one new item on the login lock and the unlock command.
- `docs/spec/02-data-model.md` section 5, `app_user`: the two columns of migration 0019
  (`unlock_requested`, `session_epoch`).

## To check: results

- **Two requests that create the same user**: a defect once handlers run in threads, as
  the reviewer said. Fixed with h1-2 (a): 409. `repro/create_race.py` as a test with
  the check forced to pass.
- **Address keys and username keys share one name space** (`X-Real-IP: user:bob`):
  fixed in the h1-1 commit, the address key is `addr:<address>` now.
  `test_review_p15_h1.py::test_an_address_named_like_a_username_key_locks_no_account`
  (from `repro/test_lockout.py::test_forged_x_real_ip_reaches_the_app_only_past_caddy`).

## For what's new

- **Log out means logged out everywhere.** Logging out ends your login on every device
  you use, not only in this browser. Before, a copy of the login cookie kept working
  for up to 30 days.
- **A disabled account stays logged out.** When an admin disables an account and enables
  it again, the user has to log in again.
- **Wrong passwords are counted over the whole day.** Twenty wrong passwords for one
  login name within a day lock the name for a day, however slowly they come. Five within
  15 minutes lock it as before. (Help: "For the admin".)
- **Changing your password.** After five wrong tries of the current password the app
  refuses more for a while, as at the login.
- **For the admin: a locked user can be let in at once.** `fah users unlock <name>` on
  the server lifts the lock; nothing is restarted.

## For the lead

- `tests/test_alerts.py::test_discord_retries_and_never_logs_the_url` fails when it runs
  after `tests/test_users.py` in one pytest run (the command line's `main` sets the
  `httpx` logger to WARNING and the test reads httpx's INFO line). It passes in the
  suite's own order. It was so before this session; not changed.
