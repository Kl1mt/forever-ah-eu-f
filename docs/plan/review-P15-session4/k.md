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

### Item 5: area A's test gaps (collector, worker)

| Gap | State | Test | Mutation it fails under |
|---|---|---|---|
| `Worker.run` untested | Session 3 tests run the real loop, but with every step replaced by a recorder that accepts any arguments | new: `test_review_p15_tests.py::test_one_worker_cycle_with_the_real_steps` (the loop once with its real steps against the drills' fake API; both streams processed, the eleven `job_run` rows `ok` in the order of spec 10 s2, nothing logged as an error) | a wrong argument list in the call of the statistics run or of the alerts (both passed every test before) |
| a failing recovery | closed in session 3 | `test_review_p15_collector.py::test_a3_failing_recovery_does_not_stop_the_fetch` and `..._cut_body_is_not_archived_while_recovery_fails` | |
| "paused, then a newer snapshot" | closed in session 3 | `test_review_p15_collector.py::test_a4_snapshot_paused_by_a_replay_is_not_skipped` | |
| the drift drill covers one required key | new | `test_normalize.py::test_every_required_key_is_required` (four keys of an auction row, five of a commodity row; spec 01 s4) | `quantity`, `time_left` or `id` read with a default |
| no DST case for `daily_slot` | new | `test_review_p15_tests.py::test_daily_slot_is_five_on_the_realm_clock` (winter, summer, 2026-10-25, 2027-03-28, each at and just before 05:00) | a fixed UTC+1; `<=` at the slot |
| the auctions fixture has no bid-only row and only `SHORT` | new; the recorded fixture is left as recorded | `test_pipeline_run.py::test_auction_stream_with_a_bid_only_row_and_every_time_left` (two snapshots of the auctions stream through the pipeline: `n_bid_only`, the book, the state's prices, codes and bounds of all four buckets, a sale inside `ITEM_TOL`, the bid-only row cancelled); `test_normalize.py::test_time_left_codes` and `test_buyout_and_bid_are_optional_on_an_auction` | the live pipeline calling the lifecycle with `commodity=True` for the auctions stream (passed every test before) |

### Item 6: area E, the rest (spec 06)

Line 59 of the review (a stored price of 0, the daily run on clock-change days, the
volatility a day earlier) was fixed in session 3, each with a test (`test_e6_`, `test_e7_`,
`test_e8_` in `test_review_p15_opsa.py`); the "Rules no test pins" paragraph is item 2.
Beyond those I changed 50 more constants and comparisons of `analytics/` by hand. 28 were
already killed; these passed the suite and fail now:

| Mutation (passed before) | Rule (spec 06) | Test that fails now |
|---|---|---|
| `LEVEL_HOURS` 24 to 30, 25, 23 | s5: the level reads the last 24 hours | `test_analytics_forecast.py::test_level_reads_the_last_24_hours` |
| `POOL_MIN` 200 to 199, 201 | s5: under 200 pooled residuals no forecast | `test_analytics_forecast.py::test_pooled_quantiles_need_200_residuals` |
| `KEEP_DAYS` 28 to 35, 27; `>` to `>=` | s7: issue slots of the last 28 days | `test_analytics_forecast.py::test_resolve_keeps_the_issue_slots_of_the_last_28_days` |
| `SLOPE_MIN[14]` 10 to 9, 11 | s2: `slope_14d` needs 10 covered days | `test_analytics_stats.py::test_slope_14d_needs_ten_covered_days` |
| regime `>` to `>=`; band 0.02 to 0.0205 | s2: `rising` if `> 0.02` | `test_analytics_stats.py::test_regime_band_is_strict_on_both_sides` |
| tier A gold 1,000,000 to 900,000; tier B sold 5 to 4 | s3: the tier table | `test_analytics_stats.py::test_tier_limits` (each limit from both sides) |
| detrend window 168 to 144, 169; half 84 to 72, 85; 85 trailing hours | s4 step 1: 168 hours centred, trailing for the latest 84 | `test_analytics_seasonality.py::test_detrend_level_is_centred_and_trailing_for_the_latest_84_hours` |
| `TRADABLE_CONSISTENCY` 0.7 to 0.5, 0.71; margin 0.05 to 0.048, 0.052 | s4: tradable | `test_analytics_seasonality.py::test_tradable_limits` |
| `SKILL_GAIN` 0.03 to 0.3, 0.028, 0.032 | s7: skill at 3% below the naive loss | `test_analytics_quality.py::test_skill_needs_a_loss_3_percent_below_the_naive_loss` |
| `EVAL_HOURS` 7 days to 9 days, plus and minus one hour | s7: scored over the last 7 days | `test_analytics_quality.py::test_forecasts_are_scored_over_the_last_7_days` |
| coverage range 0.70 to 0.60, 0.90 to 0.95, `<=` to `<`; lower clip 0.5 to 0.8; upper clip 3 to 4 | s7: outside 70% to 90% a factor, clipped to 0.5 to 3 | `test_analytics_quality.py::test_a_band_is_corrected_outside_70_to_90_percent` |
| the daily run asks for 10 stored covered days (today not counted) | s4 step 4: 10 covered days in the last 30 | `test_stats_job.py::test_seasonality_counts_today_among_the_ten_covered_days` |

Left open: `stats_job.FULL_SLOTS` (the 68 days of history the full recompute loads)
passes the suite at 38 days. It is a load size, no spec value; a test needs a database
series of 68 days through the whole job. The pure walk-forward is tested against the
live forecast (`test_walk_forward_matches_live_forecast`).

### Item 7: the worked examples of specs 01, 02, 03, 09 and 10

For each example or concrete value: the test that holds the spec's value, or "none"
before this session and the test written for it. "new" marks a test of this session.
Where a test existed I also changed the value in the code by hand; a value the suite
did not notice is listed with what it passed with.

#### Spec 01 (data sources)

| Section | Example or value | Test |
|---|---|---|
| 1 | token refreshed when under 10 minutes remain | `test_blizzard_client.py::test_token_refreshed_when_under_ten_minutes_left` (601 s kept, 599 s refreshed) |
| 1 | up to 4 tries, waits of 2, 5 and 15 s | `test_blizzard_client.py::test_gives_up_after_four_tries` |
| 1 | `Retry-After` replaces the wait, up to 300 s | none at the limit (passed with 3,000 s); new: `test_blizzard_client.py::test_retry_after_replaces_the_wait_up_to_300_s` |
| 2 | at most 3 archived snapshots a poll | the session 3 test reads the constant (passed with 2 and 4); new: `test_review_p15_tests.py::test_poller_limits_have_the_values_of_spec_01` |
| 2 | a `Last-Modified` more than 5 minutes ahead is refused | as above (passed with 1 and 50 minutes); same new test |
| 2 | poll timing, the seven rows of the table | `test_poll_timing.py::test_next_poll_at` (all seven, and three more) |
| 2 | `collector_stale` after 100 minutes | `test_collector.py::test_collector_stale` (99 and 101 minutes) |
| 3 | the raw body is kept 3 days | one side only (passed with 2); new: `test_collector.py::test_raw_bodies_are_kept_3_days` |
| 4 | under half the rows within 180 minutes is drift | `test_review_p15.py::test_a_snapshot_with_under_half_the_rows_is_drift` and `..._a_cut_off_snapshot_is_refused_and_a_lasting_low_count_is_accepted` |
| 4 | required keys of each kind | `test_normalize.py::test_every_required_key_is_required` (item 5) |
| 5 | an item is refreshed after 30 days | one side only (31 days; passed with 29); new: `test_metadata_job.py::test_an_item_is_due_again_when_older_than_30_days` |
| 5 | 2,000 Blizzard and 600 Wowhead calls per clock hour | none (the caps test sets its own; passed with 3,000 and 900); new: `test_metadata_job.py::test_the_hourly_caps_are_2000_and_600` |
| 5 | nothing new from 30 s before the poll | none (passed with 5 s); new: `test_review_p15_tests.py::test_metadata_takes_nothing_new_from_30_s_before_the_poll` |
| 5 | Wowhead: one request a second, a failure tried twice more | `test_metadata_job.py::test_wowhead_client_paces_and_retries` |
| 5 | Wowhead: a whole response within 20 s | `test_review_p15_deploy.py::test_a_trickling_tooltip_response_is_cut_off` |
| 5 | Wowhead pause: 10 minutes when none is named, at most an hour | the session 3 test reads the constants (passed with 5 minutes and two hours); new: `test_review_p15_metadata.py::test_a_wowhead_pause_is_10_minutes_and_at_most_an_hour` |
| 5 | quality 0 POOR to 5 LEGENDARY | 0, 1, 2 and 5 from recorded items; new: `test_metadata_parse.py::test_blizzard_quality_numbers` (all six) |
| 5 | sell price = gold x 10000 + silver x 100 + copper | `test_metadata_parse.py::test_wowhead_gold_silver_copper` (25 g 53 s 55 c), `::test_sell_price_variants` |
| 5 | item 3041 sells for 3769 | `test_metadata_parse.py::test_blizzard_3041_sell_price_is_3769`, `::test_wowhead_weapon_3041_is_3769` |
| 5 | unknown at both sources: retry after 7 days | one side only (more than 6 days; passed with 14); new: `test_metadata_job.py::test_an_unknown_item_is_tried_again_after_7_days` |
| 5 | after three failed icon downloads the step ends | the session 3 test reads the constant (passed with 4); new: `test_review_p15_metadata.py::test_the_icon_step_ends_after_three_failed_downloads` |
| 5 | bonus 12742 gives "of Frost Protection" | `test_metadata_parse.py::test_suffix_from_bonus_tooltip` |
| 5 | a failed tooltip is retried after a day, a suffix after 7 days | `test_tooltip.py::test_tooltip_failure_retries_and_budget`, `test_review_p15_metadata.py::test_a_failed_bonus_tooltip_refetch_is_tried_again_after_a_week` (fail with 2 and 14 days) |
| 6 | Empty Vial: 20 for 5, so 4 each, rounded half up | `test_metadata_job.py::test_unit_price_rounds_half_up` |
| 6 | more than 20 search pages is a load error | the session 3 test sets the limit to 1 (passed with 21); new: `test_review_p15_metadata.py::test_a_name_search_reads_up_to_20_pages` |

#### Spec 02 (data model)

Sections 1 and 4 to 6 are table and index definitions without an example.

| Section | Example or value | Test |
|---|---|---|
| 2 | `mkt_24h_ago` and `mkt_7d_ago`: the nearest row with a price within 90 minutes, the earlier one on a tie | a row exactly 24 hours back and one 2 hours off only (passed with 60 and 119 minutes and with the later row on a tie); new: `test_review_p15_tests.py::test_comparison_prices_come_from_the_nearest_row_within_90_minutes` |
| 2 | the change shown is `(mkt_price - mkt_X_ago) / mkt_X_ago` | `test_api_market.py::test_market_default_house_sort_and_paging` ((10,600 - 10,360) / 10,360) |
| 2 | week pieces from a UTC Monday to the next, clipped to the month | `test_migrate.py::test_market_schema_and_partitions`, `test_drills.py::test_month_boundary_without_a_partition` |
| 2 | making a piece waits at most 10 s for its lock | `test_review_p15_opsb.py::test_making_a_piece_does_not_wait_without_limit_for_its_lock` (the function's setting against the constant: fails when either is changed) |
| 2 | an item in both streams at one time: the second stream's rows are skipped and counted | none (the only test had 0 conflicts); new: `test_pipeline_run.py::test_an_item_in_both_streams_is_stored_once_and_counted`. A second new test is marked `xfail`: see "For the lead" |
| 2 | the daily maintenance makes the partitions of the coming eight days | not effective (it runs in December 2026, one monthly partition; passed with 1 and 15 days); new: `test_review_p15_tests.py::test_maintenance_makes_the_pieces_of_the_coming_eight_days` |
| 3 | `gold_per_day` as `REAL` is exact up to 16.7 million copper | none, and none written: a property of the column type, no code |
| 3 | `seas_buy_how` 0 to 167 weekly, 0 to 23 daily | `test_stats_job.py::test_job_on_synthetic_house`, `test_analytics_seasonality.py::test_synthetic_daily_cycle_28_days` |
| 3 | `forecast` keys `"6"`, `"24"`, `"72"`, `"168"`, `naive` | `test_stats_job.py::test_job_on_synthetic_house` |
| 3 | the residual cache holds the issue slots of the last 28 days | new in item 6: `test_analytics_forecast.py::test_resolve_keeps_the_issue_slots_of_the_last_28_days` |
| 3 | inactive opportunities are kept 90 days | 100 days against none (passed with 9 and 99); new: `test_generate.py::test_inactive_opportunities_are_kept_90_days` |
| 7 | `HOURLY_RETENTION_DAYS=70`, `RAW_RETENTION_DAYS=14` | `test_config.py::test_defaults` |
| 7 | raw JSON 3 days, a body not processed yet up to 14 days | new: `test_collector.py::test_raw_bodies_are_kept_3_days`; `test_review_p15_deploy.py::test_the_disk_stays_bounded_while_nothing_is_processed` |
| 7 | `job_run`, `diagnostic`, `alert_event` 90 days, and the rows kept whatever their age | `test_review_p15_opsb.py::test_log_rows_older_than_90_days_are_deleted` and the tests after it |
| 7 | the six PostgreSQL settings | none; new: `test_review_p15_tests.py::test_the_database_runs_with_the_settings_of_spec_02` |

#### Spec 03 (market metrics)

| Section | Example or value | Test |
|---|---|---|
| 1 | `bonus_key` `12722`, `101.12722`, empty | `test_normalize.py::test_bonus_lists_sorted` had the second and third; new: `::test_bonus_key_examples_of_the_spec` |
| 1 | `quantity > 1`: `buyout // quantity`, counted | `test_normalize.py::test_qty_gt1_auction` |
| 1 | neither buyout nor bid: dropped and counted | `test_normalize.py::test_no_buyout_and_bid_only` |
| 1 | a price of 0 is no price | `test_review_p15.py::test_a_price_of_zero_is_no_price` |
| 1 | `time_left` 0 SHORT to 3 VERY_LONG | `test_normalize.py::test_time_left_codes` (item 5) |
| 2 | levels; bid-only rows in `n_bid_only` only | `test_metrics.py::test_levels_and_bid_only` |
| 3 | the seven books of the table (n15, n30, taken, m, s, mkt, median, qty_5/10/25) | `test_metrics.py::test_spec_examples` (ex1 to ex7, every column but "Dropped", which the market price follows from in six of seven; the seventh gives 98 either way) and `::test_outlier_boundary_is_exact` |
| 4 | `buy_cost(4)` = 410 at 105; `buy_up_to(105)` = 5 units, 515; `buy_cost(11)` incomplete (10 units, 1,065) | `test_metrics.py::test_buy_cost_and_up_to` |
| 6 | median of an even count rounded half up; `n_snapshots` counts priced rows | `test_rollup.py::test_rollup_day_in_realm_time` (103, 104 gives 104; 4 of 5) |
| 6 | a day is a day in `Europe/Paris` | `test_rollup.py::test_rollup_day_in_realm_time`, `::test_rollup_on_a_clock_change_day` (item 3) |
| 6 | covered when `n_snapshots >= 12` | `test_analytics_stats.py::test_fair_value_example` and `::test_fv_needs_three_covered_days` (fail with 11 and with 13) |
| 6 | the drop waits at most 10 s for its lock | `test_review_p15_db.py::test_retention_does_not_wait_without_limit_for_the_lock_to_drop_a_piece` (the wait, with 300 ms) and `test_review_p15_opsb.py::test_making_a_piece_does_not_wait_without_limit_for_its_lock` (compares the constant with the `10s` of migration 0018: fails with 20 s) |

#### Spec 09 (the app)

Read for examples and limits, not for prose. Section 2a (the design system) and the
page descriptions of section 2 have no example with money or a limit beyond the rows
below; I wrote no test for them. "lead's branch" marks a test a fixer wrote this session
that is not in my worktree.

| Section | Example or value | Test |
|---|---|---|
| 1 | five failures lock for 15 minutes; then 1 hour, 6 hours, 24 hours | `test_api.py::test_lockout_after_five_failures_for_15_minutes`, `::test_lockout_escalates_on_repeated_lockouts` |
| 1 | example: four wrong passwords every 15 minutes and 1 second; failure 20 locks for 24 hours | `test_review_p15_h1.py::test_twenty_failures_in_a_day_lock_for_a_day`, `::test_about_20_guesses_a_day_per_username` (fail with 21) |
| 1 | session cookie of 30 days | `test_api.py::test_session_expires_after_30_days` (fails with 31) |
| 1 | a password has 12 characters or more and at most 1024 bytes | `test_review_p15_h1.py` (1024 taken, 1025 refused; lead's branch) |
| 1 | 600 API requests a minute, of which 60 state-changing | none at these values (the test sets 1 and 2; passed with 700 and 70); new: `test_users.py::test_the_request_limits_are_600_and_60_a_minute` |
| 1 | offsets up to 10,000,000, 422 above | `test_review_p15_h1.py::test_the_largest_offset_is_served` and the bad-input cases beside it (lead's branch) |
| 1 | at most 5 problem reports a user an hour | `test_help.py::test_feedback_reaches_admins` (fails with 6) |
| 1 | history example: 6 sold in 179 minutes is a bar of 2.01 an hour | `test_review_p15_h2.py` (the API gives 6 and 179) and `frontend/src/lib/market.test.tsx`, "draws the sold bar as units per hour over the minutes its flows cover" |
| 2 | gold: `1s 00c`, `1,234g 00s 00c`, `0c`, compact from 1,000 gold; input `1500`, `1,500`, `12.5`, `12g 34s 56c` | `frontend/src/lib/format.test.ts` |
| 3 | a partial lot's cost is its share rounded half up | `test_ledger.py::test_partial_lot_cost_rounds_half_up_and_keeps_the_rest` |
| 3 | example: 10 units at 100 with a lowest price of 901, 4 unlisted units at 50: total 8,750, `liquidation_at_cost` 200, cost basis 1,200 | `test_review_p15_g1.py::test_l_2_totals_say_which_part_is_only_the_cost` (8,550 + 200, 200, 1,200) |
| 3 | net worth: the day's price carried forward up to 7 days | `test_review_p15_g1.py::test_x_3_close_min_lookup_reads_the_houses_of_the_ledger` (7 days carried, 8 not; fails with 8), `test_ledger_api.py::test_wallet_and_net_worth` |
| 3 | the test of the section: sale total 2,250, cut 112, proceeds 2,138, cost 1,600, profit 538, left 5 units at 600, average 120 | `test_ledger.py::test_spec09_example`, `test_ledger_api.py` (cut 112, realized 538) |
| 4 | `collector_stale` at 100 minutes, `disk` over 80% | the rows of spec 10 above |
| 4 | the daily plan leaves out limits on data 75 minutes old (74 minutes: every row) | `test_review_p15_g2.py::test_the_daily_plan_leaves_out_limits_built_on_stale_data` |
| 4 | an `opportunity` rule defaults to 1 g and 0.6 | none (the tests pass their own numbers; passed with 2 g); new: `test_alerts_rules.py::test_an_opportunity_rule_starts_at_1_gold_and_0_6` |
| 4 | digest defaults: 10,000 copper and 0.6 | `test_api.py::test_settings_validation` (fails with 20,000) |
| 4 | a briefing is sent within two hours of its time | `test_alerts.py::test_due_briefing_and_text` (fails with 3 hours) |
| 4 | more than five waiting events go as one message, split at 2,000 characters | `test_alerts.py::test_more_than_five_events_are_batched`, `test_review_p15_g2.py::test_long_text_is_split_between_events_and_rows` (fail with 6 and with 3,000) |
| 4 | a failed event is tried at most five times | `test_alerts_channels.py` (an event at 5 tries is left; lead's branch). In my worktree the suite passes with 6 |

#### Spec 10 (operations)

Sections 2, 3 and 7 (install steps, HTTPS modes, the session environment) have no example
with a value; `test_review_p15_deploy.py` runs the scripts with stand-in commands.

| Section | Example or value | Test |
|---|---|---|
| 1 | the four services: memory limits, `restart: unless-stopped`, health checks, log rotation 10m and 3, no port published on all addresses outside public mode | none; new: `test_review_p15_tests.py::test_the_services_are_as_spec_10_lists_them` |
| 1 | one loop, the jobs one after another; a failed step is recorded and the cycle goes on | `test_review_p15_tests.py::test_one_worker_cycle_with_the_real_steps` (item 5), `test_review_p15_collector.py::test_a5_failing_rollup_does_not_end_the_cycle` |
| 1 | daily jobs at 05:00 realm time, tried once per slot | `test_review_p15_tests.py::test_daily_slot_is_five_on_the_realm_clock` (item 5), `test_review_p15_collector.py::test_a5_failing_maintenance_is_tried_once_per_daily_slot` |
| 1 | a heartbeat of the last 10 minutes, written each cycle and before each chunk of the recompute | the 10 minutes in the new services test; `test_review_p15_opsa.py::test_heartbeat_is_written_during_the_monday_recompute`, `test_review_p15_collector.py::test_a6_heartbeat_failure_does_not_end_the_loop` |
| 4 | a finished day's file is written once, and again while it is among the last 3 days | `test_backup.py::test_hourly_plan_writes_missing_and_recent_days_once` (fails with 2 and with 4) |
| 4 | a file goes when its day is older than `HOURLY_RETENTION_DAYS` plus 8 days and than the oldest partition | `test_backup.py::test_hourly_plan_deletes_past_retention_plus_a_week_and_the_oldest_partition` (fails with 7 and with 9) |
| 4 | 7 daily and 4 weekly dumps are kept | `test_backup.py` (fails with 6 and with 5) |
| 4 | a restore skips hourly files older than the dump's oldest piece | `test_review_p15_db.py::test_restore_skips_hourly_files_older_than_the_oldest_piece` |
| 4 | 62 GB disk, 41.6 GB used: a copy of 8 GB runs (exactly 80%), one of 9 GB is refused (81.6%) | `test_review_p15_deploy.py::test_j4_a_copy_fits_while_the_disk_stays_at_80_percent_or_less` |
| 5 | `collector_stale` at 100 minutes, `disk` over 80%, `job_failed` after two failed runs | `test_alerts.py::test_stale_alert_from_the_api_timer_without_a_worker` and the built-in rule tests (fail with 110, 85 and 3) |
| 5 | the api's timer: first 30 s after start, then every 300 s | none (passed with 60 s and 600 s); new: `test_review_p15_tests.py::test_the_alert_timer_runs_30_s_after_start_and_then_every_300_s` |
| 5 | the daily job records disk use; its mark is the 80% of the `disk` alert | none (passed with 85%); new: `test_collector.py::test_the_daily_job_marks_a_disk_over_80_percent` |
| 5 | the daily job: partitions of eight days, log rows 90 days, an unprocessed file up to 14 days | the rows of spec 02 above |
| 6 | dev dataset: 48 hours of normalized snapshots, under 50 MB | the round-trip test reads the constant and has two hours (passed with 72 hours and 80 MB); new: `test_review_p15_tests.py::test_the_dev_dataset_limits_have_the_values_of_spec_10` (the two values only) |
| 8 | login lock: five wrong passwords in 15 minutes, or twenty in a day | `test_api.py::test_lockout_after_five_failures_for_15_minutes`, `test_review_p15_h1.py::test_twenty_failures_in_a_day_lock_for_a_day` (fail with 6, 20 minutes and 21) |

For specs 09 and 10 I wrote tests only for examples that carry money or a limit and that
no fixer of this session had tested. Two values are not noticed by the suite of my
branch but are tested on the lead's branch, so I left them: the password limit of 1024
bytes (`test_review_p15_h1.py`) and the five Discord attempts
(`test_alerts_channels.py`).

Commits of item 7: 7572fe1 (specs 01 and 03), 73d986d (spec 02), 113ae0b and 0870b1e
(spec 10), 7b6ec51 (spec 09 and the two tables).

### Item 8: the two tests that failed now and then

| Test | What was wrong | Now | Commit |
|---|---|---|---|
| `test_review_p15_opsa.py::test_a28_worker_skips_its_metadata_run_while_a_command_holds_the_lock` | the test closed the connection that held the metadata lock and started the next step at once; PostgreSQL frees the locks of a closed session a moment later, so on a busy machine the lock was still held | the test gives the lock back with `pg_advisory_unlock` and checks the answer before it closes the connection; three runs in a row passed | 0569189 |
| `test_alerts.py::test_discord_retries_and_never_logs_the_url` | fails when it runs after a test that calls `cli.main`, which turns the `httpx` logger down for the whole process | left as it is in my branch: fixer d repaired it on the lead's branch (the test sets the level of the `httpx` logger itself) | none |

A mutation does not apply to item 8: both are repairs of tests, not gaps in what the
tests notice.

## Recorded, not fixed

| id | why not | proposal | proposed phase |
|---|---|---|---|
| spec 02 section 2, an item in both streams at two prices | the code keeps both streams' `book_level` rows, the spec says one; a source change, not mine to make; `tests/test_pipeline_run.py::test_an_item_in_both_streams_at_two_prices_keeps_one_stream_s_book` is `xfail(strict=True)` | the lead decides: skip by sku in the code, or change the sentence (see "For the lead") | P15 |
| `stats_job.FULL_SLOTS` (item 6) | a load size, no spec value to test against | none | none |
| `mypy` error in `tests/test_review_p15_g1.py` line 87 | another fixer's file (commit 47a580c); the lead's branch already has the fix (6c1a86a) | goes away with the merge | P15 |

## Spec corrected

None. I changed no spec file.

## To check: results

Run on my branch:

- Whole backend suite, after commit 7b6ec51: 1072 passed, 3 skipped, 1 xfailed
  (166.93 s). The three skips need the dev dataset, which is not on this machine. The
  xfail is the finding on spec 02 section 2. After that run one test changed in form
  only (the alert timer test: a lambda became a small function, for `mypy`); its file
  ran again, 22 passed. The whole suite was not run a second time for it.
- `ruff check`: all checks passed. `ruff format --check`: 162 files already formatted.
- `mypy`: 1 error, `tests/test_review_p15_g1.py:87` (see "Recorded, not fixed"). No
  error in a file I wrote or changed.
- `git diff backend/src frontend/src` was empty before every commit.

## For what's new

Nothing. This area changed tests only; no user sees a difference.

## Tests that cannot fail

Assertions that hold whatever the code does, or that check less than they say:

| Test | What was wrong | Now |
|---|---|---|
| `test_craft_job.py::test_profession_filter_on_opportunities` | `assert PRODUCT and R3`: two constants of the test file, always true | replaced by a check of the stored opportunity (item 4) |
| `test_crafting.py::test_worked_example_conservative` | `confidence > 0 and score > 0` | replaced by the values 0.45 and 0.7458 (item 4) |
| `test_analytics_forecast.py::test_residual_quantiles_own_pooled_none` | the comment says the second group has 59 + 140 = 199 residuals; the 140 are NULL, so it has 59 and the limit of 200 is not tested | left as it is; `test_pooled_quantiles_need_200_residuals` tests 199 and 200 (item 6) |
| `test_analytics_quality.py::test_skill_and_good_calibration` | `n == 3 * quality.EVAL_HOURS` reads the constant it checks | left as it is; `test_forecasts_are_scored_over_the_last_7_days` says 168 (item 6) |

## For the lead

- **Spec 02 section 2 against the code (found by item 7, not fixed, test marked
  `xfail(strict=True)`).** The spec: "If an item ever appears in both streams of a house
  at the same `ts`, the second stream's `sku_hour` and `book_level` rows for it are
  skipped". Input: house 111, one time; commodities stream first with item 700 at 40
  copper (5 units); then the auctions stream with item 700 at 55. Spec: `book_level`
  holds the commodities level of item 700 only. Code: `book_level` holds both, the
  commodities level at 40 and the auctions level at 55 (the key of `book_level` is
  house, sku and price, so only a level at the same price is skipped). `sku_hour` is as
  the spec says (one row, counted in `conflicts`). Never seen on the live data. Decide:
  change the code (skip by sku) or the sentence.
- **Spec 04 does not say how `gap_minutes` is rounded.** Section 4 says `gap_minutes =
  ts1 - ts0`; the code rounds to the nearest whole minute, half up (59 min 58 s is 60;
  180 min 30 s is 181 and so has no flows). The new test pins the code. A sentence in
  spec 04 section 4 would close it; I did not edit the spec (not my file).
- **Two existing assertions were replaced by stronger ones** (no expected value was
  changed): `test_crafting.py`, `assert ok.confidence > 0 and ok.score > 0` is now the
  two values 0.45 and 0.7458; `test_craft_job.py`, `assert PRODUCT and R3` is now a
  check of the stored opportunity.
- **One file of another fixer was changed:** `backend/tests/test_review_p15_opsa.py`
  (item 8, the A-28 test: a helper that gives the lock back, and its call). The lead's
  branch has no such change to that test today, so the merge should be clean.
- **The suite of my branch still has the order dependence in `test_alerts.py`** and the
  `mypy` error in `test_review_p15_g1.py`. Both are repaired on the lead's branch, so
  both go with the merge; run the whole suite and `mypy` once after it.
