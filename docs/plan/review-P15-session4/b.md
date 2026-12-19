# P15 session 4, fixer b: login, sessions, the API's event loop, input checks

## Fixed

| id | what holds now | test | commit |
|---|---|---|---|
| h1-2 | No request waits on the event loop any more. Every handler and every dependency is a plain `def` (FastAPI runs those in worker threads); the body is read by the one coroutine `common.read_body` (`raw: RawBody`), named before `Conn` so that a slow upload holds no pooled connection. A login that arrives while the four connections are busy waits in its thread and answers 200; the health check keeps answering. Argon2 runs two at a time at most (it ran one at a time on the event loop; in threads forty at once would take 2.5 GiB). | `test_review_p15_h1.py::test_no_route_runs_on_the_event_loop`, `::test_a_login_does_not_freeze_the_api_when_the_pool_is_busy` (from `repro/loop_freeze.py`), `::test_argon2_runs_two_at_a_time_at_most` | 2c8f900 |
| h1-2 (a), (b) | The two things the event loop used to serialise by accident hold in threads. (a) A username created between the check and the insert (two requests, or `fah users add` at the same moment) answers 409, not 500. (b) A login try is counted on the username and on the address before the password is checked: twelve wrong passwords sent together are five guesses (four 401, then 429), not twelve. No pooled connection is held while argon2 runs (login and password change), so waiting logins cannot use up the pool. | `test_review_p15_h1.py::test_logins_at_the_same_moment_get_five_guesses_not_one_each`, `::test_a_username_created_meanwhile_is_a_409` (from `repro/create_race.py`) | h1-2b |

## Recorded, not fixed

(none yet)

## Spec corrected

(none yet)

## To check: results

(none yet)

## For what's new

(none yet)

## For the lead

- `tests/test_alerts.py::test_discord_retries_and_never_logs_the_url` fails when it runs
  after `tests/test_users.py` in one pytest run (the command line's `main` sets the
  `httpx` logger to WARNING and the test reads httpx's INFO line). It passes in the
  suite's own order. It was so before this session; not changed.
