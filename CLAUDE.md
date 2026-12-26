# Forever AH Trader — project rules (read every session)

A self-hosted gold-making tool for **World of Warcraft: Forever** (EU, Normal ruleset).
It collects hourly auction house snapshots from Blizzard's Battle.net API, stores price
history, infers sales, and recommends what to buy, craft and sell, and when.

The work is split into phases. **One phase = one session.** The plan lives in `docs/`.

## Start of every session

1. Read `docs/plan/STATUS.md` (what is done, open issues, decisions made since the plan).
2. Read your phase file `docs/plan/phases/PNN-*.md`.
3. Read **only** the spec files that phase lists under "Read". Do not read other specs or
   other phase files; they cost context and are not needed.
4. If STATUS.md says a prerequisite phase is not merged, stop and tell the user.

## End of every session

1. All acceptance criteria of the phase pass, or the ones that do not are listed in STATUS.md
   with the reason.
2. Update `docs/plan/STATUS.md`: tick the phase, add handoff notes (anything the next
   session must know that is not in the code), and record every deviation from the specs.
3. If a spec turned out wrong, fix the spec file in the same PR. Specs are the source of
   truth and must match the code.
4. A phase that changes what users see adds a dated entry to
   `frontend/src/help/whats-new.md` and updates the help article of each changed page.
5. Commit, push, open a PR to `main`, and tell the user the exact deploy commands if the
   phase has a deploy step.

## Context budget

The user wants each session to stay near half of its context window. Work through the
phase's tasks in order and commit after each one. If the session has grown long before
the phase is done (many large tool outputs, repeated debugging, or a context warning):
finish the task in hand, commit and push, add a **Resume** note under "Hand-off notes" in
STATUS.md listing the tasks done and the tasks left, and tell the user to start a new
session with "Continue phase PNN". A phase split over two sessions is fine; a session
that runs out of context mid-task is not.

## Hard rules

- **Data sources.** Auction data comes only from Blizzard's API. Item metadata comes from
  Blizzard first, then Wowhead's tooltip endpoint for items Blizzard lacks. No other
  third-party source without asking the user. See `docs/spec/01-data-sources.md`.
- **Never guess an API field or game rule.** Use `docs/plan/FACTS.md` and the recorded
  fixtures in `backend/tests/fixtures/`. A fact marked `ASSUMED` must be checked by the
  diagnostic named next to it before code depends on it. If measurements contradict
  FACTS.md, stop, record it in STATUS.md and ask the user.
- **Money is integer copper** (`BIGINT` in SQL, `int` in Python, `number` in TS only for
  display). 1 gold = 10,000 copper. Never store or compute prices as floats; ratios and
  percentages may be floats. Round half up when a formula yields a fraction of a copper,
  unless the spec says floor.
- **Time is UTC** in storage (`timestamptz`). Day and hour-of-week bins use the realm
  time zone `Europe/Paris`. The UI shows the user's browser time zone.
- **The tool only reads and advises.** It never automates in-game actions.
- **Secrets** (`BLIZZARD_CLIENT_SECRET`, passwords, webhook URLs) live in `.env` on the
  VPS only. Never commit them, print them or put them in tests. The repository is public.
- **Every formula in a spec has worked examples; each example is a unit test.** Do not
  change an expected value to make a test pass. If you believe an example is wrong,
  stop and ask.
- **Recommendations are limit orders**, never specific auctions: "buy up to N units at or
  below X", "list at Y". Snapshots are up to an hour old when the user acts.
- **Insufficient data means no recommendation.** Every statistic carries a sufficiency
  flag; the UI says "not enough history" instead of showing a number built on too little.

## Stack (do not change without asking)

Python 3.13, `uv`, `httpx`, `orjson`, `polars`, `numpy`, `psycopg` 3, FastAPI, PostgreSQL 17,
plain SQL migrations. Frontend: React, TypeScript, Vite, Tailwind, shadcn/ui, TanStack
Query and Table, ECharts. Deploy: Docker Compose and Caddy on a Debian 13 VPS (2 cores,
4 GB RAM). Lint and types: `ruff`, `mypy`, `eslint`, `tsc`. Tests: `pytest`, `vitest`,
Playwright for page checks.

## Layout

```
backend/src/fah/      blizzard/ collector/ pipeline/ metadata/ analytics/ strategy/
                      backtest/ ledger/ addon/ alerts/ api/ db/ worker.py cli.py config.py
backend/tests/        unit tests, fixtures/ (recorded API samples)
frontend/             React app
addon/                in-game addon ForeverAHTrader (Lua); tests in backend/tests/addon/
deploy/               docker-compose.yml, Dockerfiles, Caddyfile, env.example, scripts
docs/plan/            README.md (master plan), STATUS.md, FACTS.md, phases/
docs/spec/            numbered specs (the source of truth for behaviour)
data/                 git-ignored: raw/ state/ icons/ backups/
```

## Working style

- Keep pure logic (pricing, lifecycle, analytics, strategies) in functions that take and
  return polars frames or plain values, with no database or network access, so they are
  unit-testable and replayable. Database and HTTP code stays in thin outer layers.
- Analytics functions take an `as_of` time and must not read data after it. The backtest
  depends on this.
- Prefer a small number of clear modules over abstraction layers. No ORMs, no task queues.
- Keep context lean: read files in ranges, search before reading, delegate wide searches
  to a subagent, and do not print large data files.
- Commands (kept current by each phase): see `docs/plan/STATUS.md` section "How to run".
