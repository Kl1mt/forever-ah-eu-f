# Status

Updated by every session. Newest notes at the top of each section.

## Phases

- [x] P01 Foundation and API verification
- [ ] P02 Collector, archive, price metrics, first deploy
- [ ] P03 Item metadata and vendor data
- [ ] P04 Listing lifecycle and inferred sales
- [ ] P05 API, login, web shell, HTTPS
- [ ] P06 Market and item pages
- [ ] P07 Statistics, seasonality, forecast
- [ ] P08 Fees, opportunity engine, Flips page
- [ ] P09 Recipes and crafting
- [ ] P10 Ledger, inventory, sell advisor
- [ ] P11 Alerts, Discord, daily plan
- [ ] P12 Backtest and calibration
- [ ] P13 Hardening, backups, security review
- [ ] P14 Optional: in-game companion addon

## Data collection

- Collector live since: not yet
- VPS disk size: unknown (ask in P02)
- Retention: `HOURLY_RETENTION_DAYS` 120, `RAW_RETENTION_DAYS` 60 (defaults, review in P02)
- Measured volumes (P01, one snapshot at 12:03 UTC 2026-12-15, decoded JSON):
  111 auctions 167,303 rows / 17.1 MB, commodities 118,304 / 10.3 MB;
  114 159,758 / 16.1 MB and 106,713 / 9.3 MB; 117 18,076 / 1.8 MB and 23,887 / 2.1 MB.
  About 57 MB per hour for six streams before compression. No `Content-Length`, so the
  wire size is unknown.

## User answers

- Region EU, ruleset Normal, home house Alliance (111). Horde character possible later.
- Hosting: own Debian 13 VPS, 2 cores, 4 GB RAM.
- Metadata fallback: Wowhead tooltips; addon only if that fails.
- In-game checks (FACTS.md section 5): C1 open, C2 open, C3 open, C4 open, C5 open.
- Hostname for the app: not chosen. Discord webhook: not created.
- Professions: not given. Budget and risk profile: not given.

## Assumptions and diagnostics

| Item | State | Numbers |
|---|---|---|
| D1 time-left buckets and durations | not measured | |
| D2 cheapest first | not measured | |
| D3 commodity or not | not measured | |
| D4 snapshot cadence | two points only (P01) | Last-Modified 11:03:28-38 and 12:03:28-39 UTC on 2026-12-15; P02 measures properly |

## How to run

All backend commands run from `backend/`. Python 3.13 and `uv` are needed
(`curl -LsSf https://astral.sh/uv/install.sh | sh` if `uv` is missing).

```bash
cd backend && uv sync                       # install (creates .venv from uv.lock)
uv run ruff check && uv run ruff format --check   # lint
uv run mypy                                 # types (strict for strategy, pipeline, analytics)
uv run pytest                               # tests; db tests skip without DATABASE_URL
```

Local database for the `db` tests (cloud session or any Debian/Ubuntu box with the
`postgresql` package; uses the newest installed version, 16 in Claude cloud sessions):

```bash
scripts/dev-db.sh                           # from the repo root; prints the URL below
export DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_test
cd backend && uv run pytest -m db           # db tests only
uv run fah migrate                          # apply migrations to $DATABASE_URL
scripts/dev-db.sh stop                      # or `reset` to delete it
```

Live API check (needs `BLIZZARD_CLIENT_ID` and `BLIZZARD_CLIENT_SECRET`; in a cloud
session the proxy injects the real credentials for `oauth.battle.net`, so placeholders do):

```bash
cd backend && BLIZZARD_CLIENT_ID=proxy-injected BLIZZARD_CLIENT_SECRET=proxy-injected uv run fah verify
```

It writes `docs/plan/verify-report.md` and the fixtures in `backend/tests/fixtures/`.
CI (`.github/workflows/ci.yml`) runs lint, types and all tests against PostgreSQL 17.

## Hand-off notes

Each session adds a dated entry: what was built, what deviates from the specs and why,
what the next session must know, open problems.

- **2026-12-15, P01 done.** Skeleton, `fah.config`, `fah.blizzard` (token cache, retries,
  rate limit, conditional GET), `fah migrate` with `0001_base`, `scripts/dev-db.sh`,
  `fah verify`, fixtures, CI. Every API row of FACTS.md section 2 is now `MEASURED` or
  left `COMMUNITY` with a reason; nothing contradicted the file. Things P02 must know:
  - **Publish minute:** :03 UTC in both runs (11:03 and 12:03). All houses within 11 s;
    117 first, 111 last. Both streams of one house share `Last-Modified`.
  - **House index path:** `/data/wow/ruleset/2/auctions/` and `/auctions/index` both
    work; `/auctions` without the slash is 404. Ruleset id 1 and 2 give identical data.
  - **Payload sizes** are in "Data collection" above; a large house is about 27 MB of
    JSON per hour (larger than FACTS' earlier 23 MB). Downloads take under 1 s.
  - **API surprises:** the ruleset index has no names (use `/data/wow/ruleset/{id}`);
    the auctions payload carries top-level `id`, `name`, `ruleset` and a `commodities`
    link besides `auctions`; commodity rows cap at `quantity` 10,000; item `context`
    is on about 28% of auction rows (spec 03's normalizer must accept and ignore or keep
    it); the profession index contains `2933 Test Profession [DNT]` (P09 must skip it);
    an item 404 has an empty body; names on `/ruleset/{id}` are plain strings while most
    other names are locale maps (`fah.verify.pick_name` handles both).
  - **Credentials:** the Blizzard client is saved as a network secret for
    `oauth.battle.net` on the user's *Default* cloud environment (this session could not
    move). A personal environment `forever-ah-eu-f` was also created for this repository
    (allowed hosts: oauth.battle.net, eu.api.blizzard.com, nether.wowhead.com,
    wow.zamimg.com); it does not hold the credential yet. Future sessions: either use
    Default, or pick `forever-ah-eu-f` and enter the credential there once.
  - The dev database (`scripts/dev-db.sh`) can stop when the container idles; just run
    the script again.

- **2026-12-15, planning.** Every worked example in specs 03 to 09 was recomputed twice,
  by the author's reference scripts and by an independent reviewer working from the
  prose alone; all values agree. The examples are authoritative: if code disagrees with
  one, the code is wrong. Where a formula could be read two ways the spec now states the
  reading (one cut rule in spec 05 section 1, arithmetic conventions in spec 07
  section 1, day and median conventions in spec 06). Nothing has been measured against
  the live API yet; that is P01.

## Deviations from the plan

- P01: local `db` tests run on PostgreSQL 16 in cloud sessions (17 is not packaged in
  the container's apt sources); CI and production use 17. The migrations are plain SQL
  valid on both.
- P01: the skill-tier fixture is trimmed to its first 3 categories and 10 recipes each
  (the full response is 279 KB, over the 200 KB fixture limit, because it carries every
  locale).
- P01: `schema_migrations` has `name` and `checksum` columns besides `version` and
  `applied_at` (spec 02 updated).
