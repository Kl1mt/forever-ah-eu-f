# P15 session 4: fixer k (area K, the tests)

No source file under `backend/src/` or `frontend/src/` was changed. Every entry below is a
test. Method per mutation: change the source by hand, see the old tests pass (the gap),
write the test, see it fail under the mutation and pass on the real code, undo the
mutation.

## Fixed

### Item 1: D1-3, the fee code

| Mutation (all passed the suite before) | Test that fails under it now |
|---|---|
| `fees.sale_plan` ignores the deposit multiplier | `test_fees.py::test_sale_plan_on_blackwater_pays_five_deposits_and_the_15_percent_cut` |
| `fees.sale_plan` drops `competition` (only the advisor's test saw it) | `test_fees.py::test_sale_plan_uses_the_competition_it_is_given` |
| planner: `deposit_mult=1` in the sale plan or the conservative one | `test_planner.py::test_a_sale_on_blackwater_pays_its_deposit_and_cut` |
| planner: `competition` not passed (either plan) | `test_planner.py::test_both_sale_plans_use_the_competition_setting` |
| crafting: `deposit_mult=1` (calculator or conservative case) | `test_crafting.py::test_a_product_sold_on_blackwater_pays_its_deposit_and_cut` |
| crafting: `competition` not passed (either plan) | `test_crafting.py::test_both_crafting_sale_plans_use_the_competition_setting` |
| sell advisor: `deposit_mult=1` | `test_review_p15_fees.py::test_advisor_on_blackwater_uses_its_deposit_and_cut` |
| ledger API: 5% for every house when a sale is logged (was seen only by the test of an edited sale), in the CSV import, in the value of a position | `test_review_p15_fees.py::test_blackwater_takes_15_percent_on_every_ledger_path` |
| ledger core: 5% for every house in the net worth | `test_ledger.py::test_net_worth_values_a_blackwater_position_at_15_percent` |
| generation: cut 500 and multiplier 1 loaded for every house (also each alone) | `test_generate.py::test_a_route_to_blackwater_is_priced_with_its_cut_and_deposit` |

Values: the examples of spec 05 sections 4 and 5 (20 units at 1,000, 40 ahead, 100 a day)
and of spec 07 and 08 (the worked examples), moved to Blackwater (15%, five deposits) or
to `COMPETITION` 3.0, each computed by hand in the test's comment. The crafting job and
the two APIs load the house rules through the same `generate.load_houses`, so the
generation test covers them.

### Item 2: the six analytics constants (spec 06)

| Mutation (all passed the suite before) | Test that fails under it now |
|---|---|
| `SHRINK_K` 2 → 50 (also 3) | `test_analytics_seasonality.py::test_weekly_effect_shrinks_a_bin_towards_its_hour_of_day_with_k_2` (section 4 step 5 on a four-week series: 4 x 0.2 / 6; also the empty bin) |
| `MIN_CYCLES` 3 → 1 (also 2 and 4) | `test_consistency_needs_three_cycles` (the function) and `test_two_cycles_give_no_consistency` (through the profile) |
| `seas.DAYS` 30 → 37 (also 31) | `test_covered_days_are_counted_over_the_last_30_days` (the count: a day 29 back counts, 30 back does not) and `test_consistency_reads_the_cycles_of_the_last_30_days_only` (the cycles) |
| `stats.SEEN_DAYS` 30 → 60 (also 31) | `test_analytics_stats.py::test_days_seen_counts_the_last_30_days` |
| `NOW_MAX_AGE` 2 h → 9 h (also 1 h and 3 h) | `test_analytics_stats.py::test_mkt_now_is_no_older_than_two_hours` (the example's row at 1 h 56 min and at 2 h 7 min) |
| `quality.MIN_EVAL` 100 → 1 (also 101) | `test_analytics_quality.py::test_skill_and_factor_need_100_forecasts` (99 and 100 forecasts) |

`seas.DAYS` is used in two places (the count of covered days, the hours and cycles that
are read); each has its own test, and each was mutated alone.

## Recorded, not fixed

Nothing so far.

## Tests that cannot fail

Nothing so far.

## For the lead

Nothing so far.
