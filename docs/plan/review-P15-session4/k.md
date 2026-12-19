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

### Item 3: area B's mutation list, `pipeline/lifecycle.py` (spec 04)

All tests are in `test_lifecycle.py`. The source file was mutated by hand and restored;
nothing in it is changed.

| Mutation | Before | Test that fails under it now |
|---|---|---|
| `EPS` 0; `expirable` with `<` | failed already (session 2, B-6) | `test_expirable_examples`, `test_sale_at_the_earliest_end_is_counted` |
| price guard removed; with `<`; 4 x instead of 3 x | passed | `test_price_guard_alone_decides` (the book of the worked example, all gone: 303 is a sale, 304 and 500 are not) |
| rule c with `<` | failed already | `test_equal_price_worked_example` |
| `ITEM_TOL` 0.06 or 0.04 (not on the list, found on the way) | passed | `test_item_tolerance_at_the_limit_of_the_worked_example` (1,092 and 1,093) |
| D2 with `<=` | passed | `test_d2_does_not_count_an_untouched_survivor_at_the_same_price` |
| gap minutes cut off instead of rounded | passed | `test_gap_minutes_are_rounded_to_the_nearest_minute` (as built, see "For the lead") |
| the 75-minute D1 limit (180; 74) | passed | `test_d1_reads_first_sightings_after_gaps_up_to_75_minutes` |
| crossed bounds never reset (in `transition`; `tighten()` is called by tests only) | passed | `test_crossing_bounds_reset_through_transition` |
| upper feasibility bound with `<=` | passed | `test_upper_feasibility_bound_is_strict` (SHORT after 90 and after 91 minutes) |
| a quantity increase counted as new | passed | `test_a_quantity_increase_changes_no_flow` |
| VERY_LONG bucket up to 2,880 minutes (found on the way) | passed | `test_bucket_bounds_of_a_censored_auction` |
| the survivor code's `max` / `min` of the bounds | failed already | `test_table_through_transition` |

The rest of that paragraph, "no test for":

| Gap | Test now | Mutation it fails under |
|---|---|---|
| replay with a missing normalized file | existed already (session 2): `test_replay.py::test_replay_after_a_missing_file_in_the_middle` | |
| the gate's fail path (spec 04 s5: above 5%) | `test_review_p15_tests.py::test_the_lifecycle_gate_fails_above_5_percent` (5% passes, 6% of D1 or of D2 fails; D4 counts gaps over 75 minutes; the stored `lifecycle_gate`, `D1`, `D2` rows) | `>=`, 50%, D2 left out, D4 with `>=` |
| a rollup on a clock-change day (spec 03 s6) | `test_rollup.py::test_rollup_on_a_clock_change_day` (2026-10-25 with 25 hours, 2027-03-28 with 23) | a fixed UTC+1 in the SQL, or in the day's bounds |
| `sales_rates` with two streams (spec 04 s6) | `test_sales_rates.py::test_covered_hours_come_from_the_sku_s_own_stream` | the running sum taken over both streams |

### Item 4: area F's weak tests (spec 08)

| Weak test | What it asserts now | Mutations it fails under (all passed before) |
|---|---|---|
| `test_crafting.py::test_worked_example_conservative`, the line `confidence > 0 and score > 0` | Spec 08 s4 with spec 07 s3 on the worked example: confidence 1.0 x 1.0 x 0.5 x 1.0 x 0.9 (R1: 15 needed, 15 in the book) = 0.45; score 808 / (1,950 x max(0.125, 0.25)) x 0.45 = 0.7458; with a deep book and a 70% certain sales split 0.85 | the 0.9 factor set to 1; "under twice" read as "under once"; the score without the 0.25-day floor; the score without the confidence |
| `test_craft_job.py::test_profession_filter_on_opportunities`, the line `assert PRODUCT and R3` (always true) | The one opportunity is owner 0's, of the recipe, for the product's sku, with R1 from the auction house and R2 from the vendor on its shopping list and no R3 (no sub-craft without the profession); the user's own run still has its `craft_calc` row (5 crafts, 893) | the shopping list not stored; the opportunity written for a reagent's sku |

The old lines are replaced by the stronger ones (see "For the lead").

## Recorded, not fixed

Nothing so far.

## Tests that cannot fail

Nothing so far.

## For the lead

- **Spec 04 does not say how `gap_minutes` is rounded.** Section 4 says `gap_minutes =
  ts1 - ts0`; the code rounds to the nearest whole minute, half up (59 min 58 s is 60;
  180 min 30 s is 181 and so has no flows). The new test pins the code. A sentence in
  spec 04 section 4 would close it; I did not edit the spec (not my file).
- **Two existing assertions were replaced by stronger ones** (no expected value was
  changed): `test_crafting.py`, `assert ok.confidence > 0 and ok.score > 0` is now the
  two values 0.45 and 0.7458; `test_craft_job.py`, `assert PRODUCT and R3` is now a
  check of the stored opportunity.
