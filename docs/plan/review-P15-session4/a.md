# P15 session 4, fixer a: the ledger, the inventory, the sell advisor, the trade form

Area G1 of `review-P15-session3.md`, with i-2, i-3, i-4, i-8, l-0, l-1, l-2, X-3 and the
user's answers Q8 and Q11. Backend tests: `backend/tests/test_review_p15_g1.py` unless
another file is named.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| g1-2 = i-2, g1-9 (edit) | An edit keeps the trade's link to its opportunity. `PUT /api/trades/{id}` ignores the body's `opp_id`, so the edit form (which sends none) no longer empties the deal's row in "Advice against outcome", and an edit cannot set an id that does not exist. | `test_g1_2_an_edit_keeps_the_opportunity_of_the_trade`, `test_g1_9_an_edit_cannot_set_or_change_the_opportunity` | (g1-2) |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|

## Spec corrected

- `docs/spec/09-app.md` section 1, row of `PUT /api/trades/{id}`: it did not say what an
  edit does to `opp_id`. Now: "PUT: an edit keeps the trade's `opp_id`; the body's is
  ignored."

## To check: results

## For what's new

## For the lead

- My worktree started at `d6977f3` (the merge of pull request 50), without fixer b's
  commit. I fast-forwarded my branch to `claude/epic-ride-sk7zbv` (`ea1bb68`) before the
  first change, so my commits sit on top of the lead's branch.
