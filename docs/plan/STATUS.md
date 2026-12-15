# Status

Updated by every session. Newest notes at the top of each section.

## Phases

- [ ] P01 Foundation and API verification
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
- Measured volumes: none yet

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
| D4 snapshot cadence | not measured | |

## How to run

Filled in by P01 (tests, lint, local database, CLI commands) and kept current.

## Hand-off notes

Each session adds a dated entry: what was built, what deviates from the specs and why,
what the next session must know, open problems.

- **2026-12-15, planning.** Every worked example in specs 03 to 09 was recomputed twice,
  by the author's reference scripts and by an independent reviewer working from the
  prose alone; all values agree. The examples are authoritative: if code disagrees with
  one, the code is wrong. Where a formula could be read two ways the spec now states the
  reading (one cut rule in spec 05 section 1, arithmetic conventions in spec 07
  section 1, day and median conventions in spec 06). Nothing has been measured against
  the live API yet; that is P01.

## Deviations from the plan

None yet.
