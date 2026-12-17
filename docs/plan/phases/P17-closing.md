# P17 — Closing pass

**Goal.** Finish what the hardening phase (P13) and the review (P15) could not do before
the backtest existed and before the history was old enough, and leave the project
clean: every check closed or recorded, every spec matching the code.

Added 2026-12-17, when hardening moved in front of the backtest. It holds the parts of
the old hardening phase that need P16 or more data.

**Prerequisites.** P16 merged. The retention check (task 1) needs history older than the
retention settings: with the VPS values in STATUS "Data collection" (raw 30 days, hourly
60 days, collector started 2026-12-15) that is after about 2027-02-13. The other tasks
can run earlier; if this phase runs before that date, record task 1 as open with the date.

**Read.** `docs/spec/10-ops.md`, `docs/spec/02-data-model.md` (section 7),
`docs/spec/11-backtest.md`, STATUS.md in full, `docs/plan/review-P15.md` (the summary and
the open findings).

## Tasks

1. **Capacity with real numbers.** Table sizes after two months against the projection in
   STATUS.md; confirm on the VPS that the retention job really frees space (partition
   drop, archive pruning); adjust the retention values and project 6 and 12 months.
2. **Performance.** The backtest run and the Model page endpoints measured on the VPS;
   the collector must not be starved while a backtest runs. Repeat the slowest-five
   endpoint check from P13 now that P14 and P16 added endpoints.
3. **Security, what is new since P13.** The endpoints and settings added by P14 (row
   price lines, saved views) and P16 (backtests, model quality) against spec 10
   section 8; dependency audits again.
4. **Review of the backtest code**, by the method and on the model of P15 (Claude Fable,
   at the user's request; a separate short session is fine): the simulator, the as-of
   audit, the tuning script, the track-record factors, and the fixes made since P15.
   Add the findings to `docs/plan/review-P15.md` under a new heading.
5. **Open real-data checks from earlier phases.** STATUS.md lists them: the P03 coverage
   report, the P04 validation on the VPS, the P07 checks on real data and the tier A band
   coverage, the P08 twenty-opportunity review, the P09 fifteen-recipe review, the P11
   alert noise per day. Do each with the user, or record why it stays open.
6. **Documentation.** `docs/operations.md` and the in-app help match the system as it is
   now; the help has an article for every page.
7. **Clean-up.** Remove dead code and placeholder slots; make sure every spec matches the
   code; close or record every open item in STATUS.md.

## Acceptance criteria

- Disk projection and the final retention values are in STATUS.md, with the measured
  proof that retention frees space (or the date it can be measured).
- The backtest review is in the report; confirmed findings are fixed with tests or
  recorded.
- Every open check of task 5 is closed or recorded with its reason.
- No placeholder page or "soon" entry is left; all tests, lint and type checks pass.

## Out of scope

New features.

## Deploy

Standard update commands.

## Hand-off

Known limitations, and the maintenance a human should do and how often (for example
rerun the backtest monthly, review `vendor_items.yaml` after content patches, test a
restore every few months).
