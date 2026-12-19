# P15 session 4, fixer b: login, sessions, the API's event loop, input checks

## Fixed

| id | what holds now | test | commit |
|---|---|---|---|
| h1-2 | No request waits on the event loop any more. Every handler and every dependency is a plain `def` (FastAPI runs those in worker threads); the body is read by the one coroutine `common.read_body` (`raw: RawBody`), named before `Conn` so that a slow upload holds no pooled connection. A login that arrives while the four connections are busy waits in its thread and answers 200; the health check keeps answering. Argon2 runs two at a time at most (it ran one at a time on the event loop; in threads forty at once would take 2.5 GiB). | `test_review_p15_h1.py::test_no_route_runs_on_the_event_loop`, `::test_a_login_does_not_freeze_the_api_when_the_pool_is_busy` (from `repro/loop_freeze.py`), `::test_argon2_runs_two_at_a_time_at_most` | 2c8f900 |
| h1-2 (a), (b) | The two things the event loop used to serialise by accident hold in threads. (a) A username created between the check and the insert (two requests, or `fah users add` at the same moment) answers 409, not 500. (b) A login try is counted on the username and on the address before the password is checked: twelve wrong passwords sent together are five guesses (four 401, then 429), not twelve. No pooled connection is held while argon2 runs (login and password change), so waiting logins cannot use up the pool. | `test_review_p15_h1.py::test_logins_at_the_same_moment_get_five_guesses_not_one_each`, `::test_a_username_created_meanwhile_is_a_409` (from `repro/create_race.py`) | 5fa87e2 |
| h1-1 (Q3) | The spec's "about 20 guesses a day per username" holds at any pace. Wrong passwords are also counted over a day: the 20th within 24 hours locks the username (or the address) for 24 hours and tells the admins. Four wrong passwords per 15 minutes from new addresses are 20 guesses in a day now, not 384. The table of keys cannot grow without bound (a key lives a day; above 100,000 keys only locked and struck keys stay). | `test_review_p15_h1.py::test_twenty_failures_in_a_day_lock_for_a_day` (the spec's example), `::test_about_20_guesses_a_day_per_username` (from `repro/test_lockout.py`), `::test_a_flood_of_one_off_keys_does_not_fill_the_memory` | 1b22bd7 |
| Q4 | The lock stays per login name. `fah users unlock <name>` lifts it without an api restart. How the command reaches the lock: the lock is in the memory of the api process and the command runs in the worker container, so the command sets a flag on the account (`app_user.unlock_requested`, migration 0019); the api reads the flag with the user's row at the next login for that name, forgets the name's record and the records of the addresses its wrong passwords came from (a user who mistyped five times is locked by name and by address for the same failures), clears the flag and tries that login as the first. I kept the lock in memory (smallest change: no write to the database per wrong password, the existing tests of the lock stand). | `test_review_p15_h1.py::test_fah_users_unlock_lifts_a_lock_without_a_restart`, `::test_lift_forgets_the_username_and_the_addresses_of_its_failures` | 1617455 |
| Q5 | A logout and disabling an account make the server refuse every login cookie issued to that user before: the copied cookie, the other devices, and the old cookies after disable and enable. One counter per user (`app_user.session_epoch`, migration 0019) is part of the cookie's fingerprint; `POST /api/logout`, the admin panel's disable and `fah users disable` count it up. A password change ends the sessions as before. The upgrade logs nobody out (counter 0 keeps the old fingerprint). The frontend is not changed (i-10 is fixer e's). | `test_review_p15_h1.py::test_logout_ends_every_session_of_the_user`, `::test_disabling_ends_the_sessions_for_good`, `::test_a_password_change_still_ends_the_other_sessions`, `::test_the_fingerprint_carries_the_session_counter` (from `repro/test_sessions.py`) | 18640fa |
| h1-3 | The current password cannot be guessed without limit through `POST /api/password`. A wrong `current` counts on the username's lock like a wrong login: the fifth in 15 minutes (or the 20th in a day) answers 429, locks the name and tells the admins; the right password is refused during the lock; a right one clears the count. The open session goes on. | `test_review_p15_h1.py::test_the_current_password_cannot_be_guessed_without_limit` (from `repro/test_inputs.py`) | 150f001 |
| h1-4 | The inputs of the finding are refused with a 4xx and leave no stack trace in the log. (1) A login body of 12,000 opening brackets: 400. (2) `PUT /api/settings`: a NUL or a lone surrogate in a character name, a view name or a view query: 400; a profession id over 2^31-1: 422. (3) `POST /api/feedback` with a NUL in the text or the page: 400. (4) `POST /api/admin/users` with the username `"eve\n"`: 422 (`USERNAME_RE` ends with `\Z`). | `test_review_p15_h1.py::test_settings_values_are_refused_not_a_500`, `::test_login_and_admin_inputs_are_refused_not_a_500`, `::test_feedback_inputs_are_refused_not_a_500` (from `repro/h1/test_inputs.py`) | 0a10c8e |
| h2-3 | A NUL character in a text is a 400 on every endpoint, from one place. Query strings: the app's first middleware calls `common.query_refusal` (`/api/market?q=%00`, `/api/items/search`, `/api/crafting`, and every other route). JSON bodies: `common.parse_json`, which every endpoint with a JSON body calls (watchlist note, feedback, settings, alert rules, the trade form, admin, login). `market.py` and `crafting.py` are not edited. | `::test_a_bad_query_is_a_4xx_not_a_500`, `::test_a_bad_body_is_a_400_not_a_500`, `::test_parse_json_refuses_what_no_table_can_hold` (from `repro/h2/test_h2_market.py`) | 0a10c8e |
| h2-4 | `offset` is at most 10,000,000 on every endpoint: 422 above it. `page_params` declares it (`le=MAX_OFFSET`), and the same middleware check covers the endpoints that declare `offset` themselves (`/api/sku/{id}/book`), so `market.py` is not edited. | `::test_a_bad_query_is_a_4xx_not_a_500` (offset cases), `::test_the_largest_offset_is_served` | 0a10c8e |
| h2-6 | The two bodies that passed `parse_json` and ended as 500 are a 400: thousands of nested brackets (`RecursionError` becomes the `ValueError` the callers answer with 400), and a lone surrogate in any string or key (400 `a text is not valid Unicode`). | `::test_parse_json_refuses_what_no_table_can_hold`, `::test_a_bad_body_is_a_400_not_a_500` | 0a10c8e |

## Recorded, not fixed

| id | why not | proposal | proposed phase |
|---|---|---|---|
| b-1 (new, seen while fixing h1-2) | Not a finding of the review, and a new answer of the API. In threads, logins wait for one of two argon2 slots while each holds a worker thread (there are forty). A flood of logins from many addresses (Caddy allows ten a minute per address) can keep the forty busy, and other requests then wait for a thread. Nothing freezes for 30 seconds any more and no request fails; before the fix one login a time stalled everybody, so this is better than it was, not worse. | Let at most about ten logins be in progress and answer the eleventh at once with 503 and `Retry-After`. About 8 lines in `routes.login` and one test. | P16 |
| h1 question 1 (the lock per name) | Answered by the user (Q4): the lock stays per name. What stays true with it: whoever knows a login name can lock it again within seconds after `fah users unlock`, by five more wrong passwords. | Only if it ever happens: let a browser that logged in before try the right password during a lock (the reviewer's "known device" idea). | none now |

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
- `docs/spec/09-app.md` section 1, top: a new paragraph "Inputs every endpoint
  refuses": the largest `offset`, NUL in a query string, NUL and lone surrogates in a
  JSON body, too deep a body.
- `docs/spec/09-app.md` section 1, endpoint table, `PATCH /api/admin/users/{id}`
  ("Spec to correct", second item). New: an admin who sends `password` for their own
  account is not asked for the current one, gets no `must_change_password` and is
  logged out by it (no new cookie). A fact of the code, now with a test
  (`::test_an_admin_who_resets_their_own_password_is_logged_out`). Whether the admin
  should rather stay logged in is a question, see "For the lead".
- `docs/spec/09-app.md` section 1: passwords are "at most 1024 bytes", also for
  `fah set-password`; Settings keys: the profession id range, and the 422 for two
  character names that only the database takes for one.
- `docs/spec/10-ops.md` section 8: one new item on the login lock and the unlock command.
- `docs/spec/02-data-model.md` section 5, `app_user`: the two columns of migration 0019
  (`unlock_requested`, `session_epoch`).

## To check: results

- **Two requests that create the same user**: a defect once handlers run in threads, as
  the reviewer said. Fixed with h1-2 (a): 409. `repro/create_race.py` as a test with
  the check forced to pass. Also run as the reviewer ran it, against the real server
  (uvicorn) on this branch: five rounds of 8 parallel creates, each round one 201 and
  seven 409, no 500.
- **`repro/loop_freeze.py` against the real server on this branch**: the four slow
  queries are answered after 2.0 s (the reviewer: 31 s), the login 200 after 1.2 s
  (500 after 30 s), the health check at once (29 s). `repro/natural_freeze.py` needs
  the reviewer's copy of the dev dataset and was not run.
- **Address keys and username keys share one name space** (`X-Real-IP: user:bob`):
  fixed in the h1-1 commit, the address key is `addr:<address>` now.
  `test_review_p15_h1.py::test_an_address_named_like_a_username_key_locks_no_account`
  (from `repro/test_lockout.py::test_forged_x_real_ip_reaches_the_app_only_past_caddy`).
- **Character names: Python's `casefold()` against the index's `lower(name)`**: a
  defect. Run on the test database (locale C.UTF-8): `lower('İ') = 'i'` is true and
  `'İ'.casefold() == 'i'` is false, so two characters named `İ` and `i` passed the check
  and the unique index refused them: 500 `UniqueViolation`. Fixed: 422 `two characters
  have the same name`, nothing written (commit e61eac5).
  `test_review_p15_h1.py::test_two_characters_the_database_takes_for_one_name`.
- **`fah set-password` with a password over 1024 bytes**: a defect. Run: it printed an
  `APP_PASSWORD_HASH` line for 1025 characters, which the login refuses for ever.
  Fixed: the command applies the rules of every other password (12 characters at least,
  1024 bytes at most), commit e61eac5.
  `::test_set_password_refuses_a_password_the_login_would_never_take`.
- **The Caddyfile** (a forged `X-Real-IP`, Caddy's login limit): not run, there is no
  Caddy here. It stays a check for the server, see "For the lead".
- **`POST /api/alerts/test` answers 200 to a normal user**: the alerts area's (fixer of
  `api/alerts.py`); not looked at here.
- **`ItemLink.tsx` puts tooltip HTML into the page**: the metadata area's and the
  frontend's; not looked at here.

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

**Decisions for the user (none blocks the merge).**

- An admin who sets their own password in the admin panel (`PATCH /api/admin/users/{id}`
  with their own id) is logged out by it, without being asked for the current password.
  The spec now says so. Should the admin stay logged in (a new cookie, as in Settings),
  or should the panel send the admin to Settings for their own password? Not changed.
- b-1 above (a bound on logins in progress): build it in P16 or leave it.

**Deploy.** Migration 0019 adds two columns to `app_user`, and the api reads them on
every request: as with 0015, `fah migrate` must have run before the new api answers
(until then logins and every page answer 500). Nobody is logged out by the upgrade.

**Text for `docs/operations.md` (fixer f's file; I did not edit it).** The row of the
troubleshooting table that reads "Everyone locked out of login (429) | the api log |
Lockouts are in memory: `$DC restart api` clears them all." becomes two rows:

```
| One user is locked out of login (429 "too many failed logins") | the alert "Login lockout" in the app or in Discord names the account | `$DC exec worker fah users unlock <name>`. The lock on the name, and on the addresses the wrong passwords came from, is lifted at that user's next login; nothing restarts. Five wrong passwords in 15 minutes lock a name (15 minutes, then 1 hour, 6 hours, a day), twenty in a day lock it for a day. |
| Everyone is locked out of login (429) | the api log: `$DC logs api \| grep -i lock` | Lockouts are in memory: `$DC restart api` clears them all. |
```

And one line where the guide lists the `fah users` commands: "`fah users disable <name>`
followed by `fah users enable <name>` logs that user out on every device without
changing the password. A logout in the app does the same for the user who logs out."

**To confirm on the server (the review's "To check", Caddy is not installed here).**
Five wrong logins with `curl -H 'X-Real-IP: 1.2.3.4' -H 'X-Forwarded-For: 1.2.3.4'`,
then the sixth from the same machine must answer 429 (the forged header moved no
lock); the eleventh login post within a minute must get Caddy's own 429.

**Edits outside my files.**

- `backend/src/fah/api/ledger.py`, `alerts.py`, `market.py`: only the mechanical h1-2
  edit (commit 2c8f900): `async def` to `def`, a parameter `raw: RawBody` before `conn`,
  and `_body(raw)` / `parse_json(raw)` where the body was awaited. In `ledger.py` the
  helper `_read` is gone, in `alerts.py` `_body` takes the bytes.
- `docs/spec/02-data-model.md` section 5, `app_user`: four comment lines for the two
  columns of migration 0019.
- `frontend/src/help/admin.md` (Users: disabling logs out everywhere; System: the lock
  rules, twenty a day, the unlock command; the new value `{{lockout_day_failures}}` is
  served by `api/help.py`) and `frontend/src/help/getting-started.md` (Settings: logout
  logs out everywhere, the limit on wrong current passwords). Help text only; no
  frontend code. The help test, `typecheck`, `lint` and `npm test` were run.

**For the other fixers.**

- Fixer a (`api/ledger.py`, g1-8): a NUL in the note of the trade form is covered by the
  central check: every JSON body goes through `common.parse_json`, which answers 400
  (the g1 reproduction expects 400). The CSV import is not covered: its body is not
  JSON. A NUL in a CSV cell stays with fixer a.
- Fixer c (`api/market.py`, `api/crafting.py`): no edit of mine beyond h1-2. A NUL in
  `q` and an `offset` over 10,000,000 never reach those handlers (`common.query_refusal`
  in the app's first middleware). `sku_book` still declares `offset` without an upper
  bound in its signature; adding `le=MAX_OFFSET` there is tidy, not needed. h2-2 and
  h2-5 are untouched.
- Fixer e (frontend, i-10): `POST /api/logout` now ends every session of the user on
  the server. With a cookie that is no longer valid it answers 401 as before.
- Alerts: the `login_lockout` event is written as before (same kind, same text), now
  also for a lock that a wrong current password in `POST /api/password` started and for
  the 24-hour lock after twenty failures in a day. It still goes to the one shared
  Discord channel; the user's wish for a separate admin channel is not mine.

**Existing tests whose expectation I changed.** None.

**Other.**

- Results at the end: the whole backend suite 794 passed, 3 skipped (the dev dataset is
  not on this machine); `ruff check`, `ruff format --check` and `mypy` clean; frontend
  `typecheck` and `lint` clean, `npm test` 102 passed. The new tests are in
  `backend/tests/test_review_p15_h1.py` (40 tests; the H2 input cases are in it too).
- The lock counts a try before its password is checked. A right password takes the try
  back (`succeed`), so users see no difference; a request that fails for another reason
  after the count (the database down) leaves one failure counted.
- The api takes a pooled connection for the user's row before it looks at the lock (it
  needs the unlock flag), so a request during a lock costs one small query. Before, it
  cost none.
- `tests/test_alerts.py::test_discord_retries_and_never_logs_the_url` fails when it runs
  after `tests/test_users.py` in one pytest run (the command line's `main` sets the
  `httpx` logger to WARNING and the test reads httpx's INFO line). It passes in the
  suite's own order. It was so before this session; not changed.
