# P15 — Complete code and logic review

**Goal.** An independent review of everything built in P01 to P14 against the specs and
FACTS.md: does the code compute what the specs say, are the specs themselves sound, and
is each user's data safe. Confirmed defects are fixed, each with a test.

Added 2026-12-17 at the user's request.

**Model.** The phases were built with Claude Opus. The user wants this review done by
**Claude Fable, not Opus**, so that the reviewer is not the author. At the start of the
session, check which model is serving it; if it is not Fable, stop and tell the user.

**Why here.** After the redesign (P14), so the frontend under review is the final one.
Before the backtest (P16), so calibration and the track-record factors are measured on
reviewed logic and not on a bug. It needs no new data, so it fits the wait for history.

**Timing.** A defect in the pipeline (normalising, lifecycle, sales inference) has been
written into the stored history. `fah replay` repairs it only for the hours the
normalized archive still holds (spec 04 section 7), and that archive is kept
`RAW_RETENTION_DAYS`: **14 days** on the VPS since P13 (STATUS "Data collection"; this
paragraph said 30 until session 1 corrected it). The collector started on 2026-12-15, so
the first hours leave the archive in the maintenance run of **2026-12-30**. A repair that
needs a replay must run by 2026-12-29, or the user raises the retention first.
(2026-12-18: the user raised it to **30 days**. The first hours now leave the archive
about 2027-01-14; a replay reaches the whole history until about 2027-01-13.)

**Prerequisites.** P14 merged. Sessions 1 and 2 review the backend only and do not depend on
the redesign: if P14 takes long, they may run before it is finished (see "Timing").

**Read.** `docs/plan/FACTS.md`; STATUS.md sections "User answers", "Assumptions and
diagnostics" and "Deviations from the plan" (the hand-off notes only for the area under
review); then, per area, the spec named in the table. Each session reads only the specs
of its own areas.

## Areas

| | Area | Code | Spec |
|---|---|---|---|
| A | Blizzard client, collector, archive, normalising, price metrics, item metadata | `blizzard/`, `collector/`, `pipeline/`, `metadata/` | 01, 02, 03 |
| B | Listing lifecycle, inferred sales, replay | `pipeline/lifecycle.py`, `replay.py`, `state.py` | 04, FACTS |
| C | Database: migrations, indexes, queries, partitions, retention | `db/`, SQL in every module | 02 |
| D | Fees, profit, strategies, sizing, the daily plan, per-user filtering | `strategy/` | 05, 07 |
| E | Statistics, seasonality, forecast; nothing reads past `as_of` | `analytics/` | 06 |
| F | Recipes and crafting | `metadata/recipes.py`, `strategy/crafting.py`, `craft_job.py` | 08 |
| G | Ledger, inventory, sell advisor; alerts | `ledger/`, `alerts/` | 09 sections 3, 4 |
| H | API and login: each user sees only their own data, admin gates, CSRF, rate limits, input checks, the forced password change | `api/` | 09 section 1, 10 section 8 |
| I | Frontend logic: money and time formatting, the helpers in `lib/`, query keys and caching, forms, the onboarding gate | `frontend/src/` | 09 section 2 |
| J | Deploy and operations: compose files, Caddyfile, scripts, backup and restore | `deploy/`, `scripts/` | 10 |
| K | Tests: does each spec example exist as a test with the spec's value; tests that cannot fail; untested paths that carry money | `backend/tests/`, `frontend/` tests | all examples |
| L | The hard rules of CLAUDE.md across the code: integer copper (no float money), UTC storage and `Europe/Paris` bins, sufficiency flags, limit orders only, no secret in the repository | everything | CLAUDE.md |

## Method

1. **One area at a time.** Read the spec section, then the code, then the tests. Use
   subagents for the wide reading so the session keeps its context; give each the spec
   and the files, not a conclusion to confirm.
2. **A finding is concrete**: the file and line, what is wrong, an input that shows it,
   and what the spec or FACTS.md says instead. Severity: wrong numbers, damaged stored
   data, security, robustness, clarity. No style remarks.
3. **Confirm before it counts.** Each finding gets a failing test or a reproduction on
   the dev dataset. An unconfirmed suspicion is listed separately as "to check".
4. **Fix** a confirmed defect in this phase when the fix is small and the test covers it.
   A larger one is recorded in STATUS.md with a proposed phase.
5. **Never change the expected value of a spec example to make a test pass.** If an
   example or a FACTS.md entry looks wrong, stop and ask the user (hard rule).
6. **A fix that changes stored history** (areas A and B, and anything they feed): raise
   the pipeline version, say what must be replayed and how long it takes, and agree the
   replay with the user.
7. Write the report as `docs/plan/review-P15.md`: per area what was read, the findings
   with their state (fixed, recorded, to check), and a short summary in plain words for
   the user at the top.

## Tasks

Three sessions are expected, each ending with its part of the report committed.

1. **Session 1: areas A, B, C.** The data everything else stands on.
2. **Session 2: areas D, E, F.** The arithmetic behind every recommendation.
3. **Session 3: areas G, H, I, J, K, L**, then the summary, STATUS.md and the fixes still
   open from sessions 1 and 2.

## Acceptance criteria

- The report has a section for every area naming the files read, with findings or
  "none found".
- Every confirmed finding has a test, and is fixed or recorded in STATUS.md with the
  reason.
- All tests, lint and type checks pass; no spec example's expected value was changed
  without the user's answer.
- A fix that touched stored history has its replay done or scheduled with the user.
- Specs corrected where the review found them wrong, in the same pull request.
- The user has read the summary.

## Out of scope

New features. Refactoring without a defect. The backtest code, which does not exist yet:
P17 reviews it the same way.

## Deploy

Standard update commands if anything was fixed; then the replay, if one was agreed.

## Hand-off

The findings left open, the "to check" list, and anything P16 must know before it tunes
parameters (for example a fix that changed sales estimates).
