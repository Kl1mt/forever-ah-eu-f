# P16 — Backtest and calibration

**Goal.** Measure how the tool's advice would have performed on the recorded history,
tune the few parameters that the data can support, and show the result honestly.

Renumbered from P12 on 2026-12-17; it now follows the review (P15), so the backtest
measures reviewed logic.

**Prerequisites.** P15 merged. At least 21 days of collected data for a reported result
(spec 11 section 4); with less, build everything and mark results "preliminary". Refresh
the dev dataset with a longer raw window first: the user runs
`fah export-dev --days 30 --raw-days 14 --top 400` and publishes it (raise the size limit
to 200 MB for this export and say so in spec 10).

**Read.** `docs/spec/11-backtest.md`, `docs/spec/07-strategies.md`,
`docs/spec/05-fees-profit.md` (sections 4 to 6), `docs/spec/06-analytics.md` (section 5
"Skill" and "Calibration"), `docs/spec/02-data-model.md` (section 3).

## Tasks

1. **As-of audit**: confirm every analytics and strategy function the simulator calls
   takes `as_of` and passes the leak test; fix any that do not before building further.
2. **Simulator** (spec 11 section 2) reusing production functions. The four tests of
   spec 11 section 7 on the synthetic market, plus a hand-computed end-to-end run of five
   trades whose final cash is asserted to the copper.
3. **Statistics as of each day**: cached per day; verify on three random days that the
   cached statistics equal a direct computation.
4. **Runner** `fah backtest --from --to --profile ... --strategies ...`: writes
   `backtest_run` and `backtest_trade`; resumable; reports progress. It must run on the
   VPS without starving the collector: single process, lowest scheduling priority, memory
   under 1 GB, and pause while the pipeline is processing a snapshot.
5. **Metrics and calibration** (section 3) and the **tuning procedure** (section 4) as a
   script that prints before and after tables. Apply a parameter change only under the
   rule in spec 11; record every change in STATUS.md.
6. **Track-record factors** (section 5) written to settings and used by the confidence
   score. Strategies with negative test return are switched off by default.
7. **Sales-estimate check** (section 6) when the ledger has at least 30 timed sales.
8. **Endpoints and Model page**: per strategy and tier the metrics, the equity curve of
   the latest run, predicted against realized charts (profit, days to sell, sale
   probability), forecast calibration from P07, the assumptions list, and the date range
   and sample sizes next to every number.
9. **Opportunity rows** show the track record of their strategy and tier ("in the
   backtest: 64% of 212 such trades made money").
10. **Write the findings** in STATUS.md in plain words for the user: which strategies
    earn, which do not, what profile to use, what the main sources of error are.

11. **Fit the rest of the app**: the Model page uses the design system of P14 (spec 09
    section 2); add its help article and a "what's new" entry (P12).

## Acceptance criteria

- Simulator tests pass, including the as-of leak test and the hand-computed run.
- A backtest over the available window completes on the dev dataset in the session, and
  the user has run it on the VPS over the full window.
- Results on the Model page carry sample sizes and the preliminary label when required.
- Every parameter change is recorded with before and after numbers on both the tuning
  and the test part.
- Screenshots in `docs/plan/screens/P16/`.

## Out of scope

New strategies. This phase measures and tunes what exists.

## Deploy

Standard update commands, then the run in a container of its own (`exec` would share
the worker's memory limit):
`docker compose -f deploy/docker-compose.yml run --rm --no-deps worker fah backtest --all`.

## Hand-off

The findings, the parameter values now in effect, the run time on the VPS, and a
suggested date to rerun when more history exists.
