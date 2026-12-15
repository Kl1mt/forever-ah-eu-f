# P04 — Listing lifecycle and inferred sales

**Goal.** For every item and hour: how many units sold, at what value, how many expired or
were cancelled. Daily rollups. The diagnostics that tell us whether our assumptions about
the game hold.

This phase carries the most inference in the project. Follow spec 04 to the letter and
treat its gate (section 5) as binding.

**Prerequisites.** P02 merged; at least 24 hours of archived snapshots on the VPS. A dev
dataset is not available yet, so develop on fixtures and synthetic data, and validate on
the VPS through the replay command.

**Read.** `docs/spec/04-lifecycle-sales.md`, `docs/spec/03-market-metrics.md` (sections 5
and 6), `docs/spec/02-data-model.md` (section 2), `docs/plan/FACTS.md` (sections 5, 6).

## Tasks

1. **Ask the user** for in-game checks C1, C2, C4, C5 (FACTS.md section 5) at the start,
   so the answers arrive while you build. Record them in STATUS.md and FACTS.md. If C1
   says commodities are not bought cheapest first, or C2 shows other durations, stop and
   re-plan with the user before coding the classification.
2. **Expiry bounds** (spec 04 section 3) as a pure function; every row of the worked
   table is a test.
3. **Transition** (spec 04 section 4): state plus snapshot to new state, flows and
   diagnostic counters. Both worked examples are tests, plus: first snapshot (no flows),
   gap over 180 minutes, quantity increase, bid-only auction vanishing, a sku selling out
   completely, a sku appearing for the first time.
4. **State files**: atomic write after the database commit (spec 03 section 5 step 6);
   recovery when the state file is missing or older than the last snapshot (rebuild as
   censored, no flows for that transition).
5. **Pipeline integration**: flows into `sku_hour`, including rows for skus that left the
   book. `PIPELINE_VERSION` constant.
6. **Replay** (spec 04 section 7): `fah replay`. Test: replaying three archived fixture
   snapshots gives the same rows as processing them live.
7. **Daily rollup** `sku_day` (spec 03 section 6): hourly job plus `fah rollup --from`.
   Now enable hourly retention in the maintenance job, guarded by "the partition's days
   are all present in `sku_day`".
8. **Sales rates** (spec 04 section 6) as SQL views or functions with tests.
9. **Diagnostics D1 to D4** computed daily into `diagnostic`; `fah diagnostics` prints
   them; `GET /api/diagnostics` is added in P05 from the same function.
10. **Dev dataset export** (spec 10 section 6): `fah export-dev`, `fah import-dev`,
    `deploy/publish-dev-data.sh`, the deploy key step in `bootstrap.sh`.
11. **Validate on the VPS.** After deploying, the user runs `fah replay` over the whole
    archive and `fah diagnostics`, and pastes the output. Check the gate. Then sanity
    check ten liquid commodities: estimated units sold per day against listed quantity
    (days of supply between an hour and a few weeks is plausible; a thousand days or a
    minute is not). Record the numbers.

## Acceptance criteria

- All spec 04 examples and the edge cases pass as tests.
- Replay equals live processing (test).
- On the VPS data: D1 anomaly share and D2 violation share are both under 5%, or the
  work stopped and the user was asked. Numbers are in STATUS.md.
- `sku_day` exists for every day since the collector started; a rerun changes nothing.
- The transition for the largest stream runs in under 20 seconds on the VPS (user
  reports the job timing from `fah status`).
- `fah export-dev` produces a dataset under 50 MB and the user has published it.

## Out of scope

Statistics beyond the sales rates, the UI.

## Deploy

Update commands, then `docker compose exec worker fah replay --all` and
`fah diagnostics`, then `deploy/publish-dev-data.sh`.

## Hand-off

The diagnostic numbers, the answers to C1 to C5, any parameter changed from the defaults
and why, and how long a full replay takes.
