# P01 — Foundation and API verification

**Goal.** A clean project skeleton, a working Blizzard client, and a measured,
written-down confirmation of every API fact the design relies on.

**Prerequisites.** The user has a Blizzard API client (plan README section 6).

**Read.** `docs/plan/FACTS.md`, `docs/spec/01-data-sources.md`, `docs/spec/02-data-model.md`
(sections 1, 2 and 7 only), `docs/spec/10-ops.md` (section 7 only).

## Tasks

1. **Clean out the old app.** Delete `app.js`, `index.html`, `style.css`, `manifest.json`,
   `robots.txt.txt` and the PNG at the repository root. Replace `README.md` with a short
   description that points to `docs/plan/README.md`.
2. **Skeleton** as in CLAUDE.md "Layout": `backend/` (`pyproject.toml`, `uv.lock`,
   `src/fah/`, `tests/`), `frontend/` (empty placeholder with a README; built in P05),
   `deploy/` (placeholder), `.gitignore` (`data/`, `.env`, caches), `.editorconfig`.
   Tools: `ruff` (lint and format), `mypy` (strict for `fah.strategy`, `fah.pipeline`,
   `fah.analytics`; standard elsewhere), `pytest`.
3. **Config** (`fah.config`): typed settings from environment and `.env`; a table in
   `deploy/env.example` documenting every variable.
4. **Blizzard client** (`fah.blizzard`) exactly as spec 01 section 1: token cache,
   retries, rate limit, conditional GET helper returning `(status, last_modified, body)`.
   Unit tests with `httpx.MockTransport` for: token refresh on expiry and on 401, retry
   and `Retry-After`, 304 handling, no secret in logs or exceptions.
5. **Ask for credentials** through the secure credential form (host `oauth.battle.net`,
   basic auth), then run live checks. Never ask for secrets in chat.
6. **`fah verify`**: measures and prints, and writes `docs/plan/verify-report.md`:
   - ruleset index (ids and names for EU);
   - house index with both path forms; which works;
   - for houses 111, 114, 117: row counts of both streams, payload bytes, response time,
     `Last-Modified`, behaviour of `If-Modified-Since`, the set of keys seen on rows and
     on `item`, the distribution of `time_left`, the share of rows with `bid`, with
     `buyout`, with `bonus_lists`, with `modifiers`, the maximum `quantity` in the
     auctions stream, item ids present in both streams;
   - that the ruleset id in the path does not change the result (compare ids 1 and 2 for
     house 111 by row count);
   - static item endpoint for 20 item ids sampled from the snapshot: found or 404, keys;
   - profession index and one recipe: keys.
7. **Fixtures.** From the live responses, write trimmed samples to
   `backend/tests/fixtures/` (first 300 rows of each stream of house 111, the ruleset and
   house indexes, three item responses including a 404 case, one profession, one skill
   tier, three recipes). Keep each file under 200 KB. No tokens in them.
8. **Update `FACTS.md`**: change each API row to `MEASURED` with the date, or correct it.
   Anything that contradicts the file: stop and tell the user before going on.
9. **Database base.** `fah migrate` (plain SQL runner, spec 02), migration `0001` with
   `schema_migrations`, `house` (seeded), `setting`, `job_run`, `diagnostic`. A
   `scripts/dev-db.sh` that starts a local PostgreSQL for tests in a cloud session
   (spec 10 section 7). Database tests carry the `db` marker.
10. **CI.** GitHub Actions workflow: `ruff`, `mypy`, `pytest` (with a PostgreSQL service).
11. **STATUS.md "How to run"**: exact commands for install, lint, types, tests, dev
    database, `fah verify`.

## Acceptance criteria

- `uv run ruff check`, `uv run mypy`, `uv run pytest` pass locally and in CI, including
  the `db` tests.
- `fah verify` ran against the live API; `verify-report.md` is committed; every API row
  of FACTS.md section 2 and the house table are updated.
- Fixtures are committed and loadable by a test that parses each one.
- The old app files are gone; the repository root matches the layout.
- No secret appears in the diff (search for the client id before committing).

## Out of scope

Polling loop, storage of snapshots, Docker, frontend.

## Hand-off

Record in STATUS.md: the measured publish minute of snapshots, payload sizes, any API
surprise, and the house index path that works.
