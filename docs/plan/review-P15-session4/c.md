# P15 session 4, fixer c: the data endpoints of the API

Area H2 of `review-P15-session3.md`, with g1-1 (answer Q2), X-4 and the chart bar across
the maintenance gap. Tests: `backend/tests/test_review_p15_h2.py` unless another file is
named.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| h2-1 | A sorted list ends with the rows that have no value, ascending and descending. | `test_ascending_sort_keeps_rows_without_the_value_last` | 94fd936 |
| h2-2 | A search text is read as an item id only when it is 1 to 9 ASCII digits. `²` or `①` is a name search and answers 200, where it was an HTTP 500. | `test_a_search_text_of_non_ascii_digits_is_a_name_search`, `test_ascii_digits_still_find_the_item_by_id` | 71851f6 |
| h2-5 | `GET /api/items/{id}/recipes` takes an id from 1 to 2,147,483,647 and answers 422 for anything else, where an id over 64 bits was an HTTP 500. An unknown item still answers empty lists. | `test_an_item_id_no_item_can_have_is_a_422`, `test_an_item_without_recipes_still_answers_empty_lists` | 305160f |
| h2-11 | The item search orders items of one name by item id, so the short list of the search box is the start of the full result list. | `test_search_with_a_smaller_limit_is_the_start_of_the_longer_list` | 5a7decb |
| h2-7 | The opportunity list is selected and sized from all the user's stored rows, and so is the plan. The counts per strategy are of all the user's rows, with or without a filter. The answer holds the 1,000 best rows at most and says `truncated: true` when more matched. | `test_counts_are_of_all_the_users_rows`, `test_rows_a_user_is_never_shown_do_not_use_up_the_list` | 62ed23d |
| g1-1 (answer Q2) | Units a user logs on a deal come off the other users' book up to the deal's stored quantity, per user and deal. 1,050 typed for a deal of 160 takes 160; an edit to 10,000,000 takes 160. | `test_units_logged_on_a_deal_count_up_to_the_deals_quantity` | 1c4db45 |
| h2-8 (answer Q6) | A user is shown dips and cycle trades on the home house only. A dip on Blackwater (117) is for the users whose home is Blackwater. Another user's home house no longer changes my list or my plan. Routes and vendor flips are as before. | `test_a_dip_on_blackwater_is_for_users_whose_home_it_is` | 6e213b9 |
| h2-9 | A cycle trade is listed while its buy window is open, for every user alike. The window is checked against the clock when the list is read, not only for rows that are re-planned. After the window the row is gone for the user without a budget too, and from the plan, the counts and the alerts. | `test_a_cycle_row_ends_for_every_user_when_its_buy_window_ends` | 5ccfdc4 |
| X-4 | `GET /api/sku/{id}/history` reads a `from` or `to` without a time zone as UTC (`2026-12-15T10:00:00`, and the date `2026-12-15` as its midnight), where it was an HTTP 500. A value with another offset is turned into UTC, so the answer's `from` and `to` end in `Z`. Year 1, year 9999, `from` after `to` and an empty range still answer 200 or 400. | `test_history_reads_a_time_without_a_zone_as_utc`, `test_history_answers_every_time_in_utc`, `test_history_extreme_times_are_no_server_error` | d8b91ab |
| h2-10 | The chart's "All" range is the whole history. Without `from`, the history endpoint answers the daily rows as soon as there is a day older than the hourly rows, and for an item whose hourly rows are gone. While the hourly rows hold everything, the answer is hourly as before. | `test_all_range_shows_the_days_before_the_hourly_rows`, `test_all_range_stays_hourly_while_the_hourly_rows_hold_every_day`, `test_a_sku_with_daily_history_only_has_a_chart` | c759cff |
| B-3 (the chart bar across the maintenance gap) | The hourly rows of the history endpoint carry `gap_minutes`, the minutes their sales were counted over; a bucket carries the sum over its rows. The Item chart draws the sold bar as units per hour and names the count and the minutes in the tooltip. No bar where the row has no sales figure or no minutes. Daily rows are drawn as units per day. The sums in the statistics and the "Sold units" figure are untouched. | `test_hourly_history_carries_the_minutes_its_flows_cover`; `frontend/src/lib/market.test.tsx`, "draws the sold bar as units per hour over the minutes its flows cover" | 6fa9e2f |
| h2-12 | The unit cost of a reagent in the crafting calculation is whole copper, rounded half up (1,700 for 15 units is 113, not 113.33333333333333). No price leaves the crafting endpoints as a float. The value is in `craft_calc.details`, which every crafting run deletes and writes again: no stored history changes, and the rows written before the deploy are replaced by the next run (the page rounded them for display). | `test_the_unit_cost_of_a_reagent_is_whole_copper`, `test_a_reagent_without_a_source_has_no_unit_cost`, `test_the_recipe_page_gets_no_price_as_a_float` | 77c22a3 |
| To check: watchlist ties | `GET /api/watchlist` sorts by the chosen column, then sku, then house. One sku watched on two houses has a fixed order, so pages cannot repeat a row. The test showed the other order before the fix. | `test_watchlist_order_is_fixed_when_one_sku_is_watched_on_two_houses` | 5c73d0e |
| To check: `<embed>` in a tooltip | An `<embed>` tag is dropped and the rest of the tooltip is kept. It was treated as an element with content, which never ended, so everything after it was lost. The 39 hostile inputs of the review still leave nothing outside the allow list. | `test_an_embed_tag_does_not_swallow_the_rest_of_the_tooltip` | 5c73d0e |
| Older point: recipe coverage query | The report of `fah recipes coverage` looks for listed items by house and sku, which the key of `sku_hour` serves. The answer is the same; on 3.5 million hourly rows the query took 172 ms before and 2 ms after (40 candidates). | `test_recipe_coverage_names_items_listed_within_the_week_on_any_house` (a guard: it passes before and after) | 5c73d0e |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|
| Older point: `.unique("sku_id")` | Not in `strategy/` or `api/` (searched: no such call there). The one call is `analytics/stats_job.py:489`, the statistics job, not my file. It can keep either row only for a sku that is in both streams of a house with two different snapshot times. `FACTS.md` (measured 2026-12-15): no item id was in both streams; and at the same time the second stream's row is not stored (spec 02). No input reaches it today. | Sort the two streams' rows by time and keep the newer (`.sort("ts", descending=True).unique("sku_id", keep="first", maintain_order=True)`), with a test that seeds one sku in both streams. | P17, or never: only if diagnostics ever show an item in both streams |

## Spec corrected

- `docs/spec/09-app.md` section 1, market sorts: "NULLs last" now reads "NULLs last in
  both directions" and says it holds for every paged list.
- `docs/spec/09-app.md` section 1, `market`: "the item id when all digits" now reads "when it is 1 to 9 ASCII digits".
- `docs/spec/09-app.md` section 1, endpoint table, `/api/items/{id}/recipes`: the range of the id and the 422 are named.
- `docs/spec/09-app.md` section 1, endpoint table, `/api/items/search`: the order is written out (exact id, exact name, prefix, similarity, name, item id).
- `docs/spec/09-app.md` section 1, endpoint table, `/api/opportunities`: the counts are of all the user's rows, the answer holds 1,000 rows at most, `truncated` says when more matched, the plan is not cut.
- `docs/spec/07-strategies.md` section 6b, "Units other users bought": the cap per user and deal is written out, with a worked example (the test above).
- `docs/spec/07-strategies.md` section 4 ("As built (P08): houses per strategy") and section 6b step 2: section 4 decides. Step 2 now says that a dip or cycle row is the user's only on the home house; section 4 says that a Blackwater dip is offered to users whose home is Blackwater and to nobody else, with no setting.
- `docs/spec/07-strategies.md` section 4, cycle trade: a new "As built (P15)" paragraph says that the buy window is checked again when a user's rows are read, with an example (the test above).
- `docs/spec/09-app.md` section 1, `history`: how `from` and `to` are read (no zone means UTC, another offset is turned into UTC, out of range is a 400).
- `docs/spec/09-app.md` section 1, `history`: "No `from`/`to`: the sku's whole hourly range" now reads "No `from`: the sku's whole history", with the rule for `auto` and what `from` and `to` of the answer are. It agrees with section 2 ("range 24 h, 7 d, 30 d, all").
- `docs/spec/09-app.md` section 1, `history` and the endpoint table: `gap_minutes` on hourly rows and in buckets, with a worked example of the bar; section 2a, the chart: the bar is units per hour.
- `docs/spec/08-crafting.md` section 5, `craft_calc.details`: the unit cost is cost / quantity in whole copper, rounded half up, with two examples (the unit test).
- `docs/spec/09-app.md` section 1, first paragraph: "Every list endpoint takes `limit` (max 200), `offset`, `sort`, `order`" now names the six paged lists and says what the others take. "Every response that depends on market data carries `snapshot_ts`" now lists what each endpoint carries, and the five that carry no snapshot time at the top level (see "For the lead").
- `docs/spec/09-app.md` section 1: "an unknown `sort` is a 400" now names the book endpoint's 422; "a house that is not collected is a 400" now names the watchlist, where `house=` is only a filter and answers an empty list; the watchlist's sort order is written out.
- `docs/spec/09-app.md` section 1, "NULLs last": corrected with h2-1 (last in both directions).

## To check: results

- **Watchlist tie-break** (`api/market.py`, `GET /api/watchlist`): a defect in principle, fixed (table above). Two rows of one sku on two houses, written in the order 114, 111, came back in that order under `sort=name` and `sort=added_at`; with the house as last key the order is 111, 114 in both directions.
- **Live count of active opportunities per profile**: not measured, there is no access to the server from here. After h2-7 the number no longer changes what a user is offered or what the plan holds; above 1,000 rows for one user the page lists the best 1,000 and the answer says `truncated`. To read it on the server: `SELECT coalesce(profile, 'vendor'), user_id, count(*) FROM opportunity WHERE active GROUP BY 1, 2 ORDER BY 3 DESC;`
- **Tier D for a sku with two days of history**: fine, it is the rule. Spec 06 section 3: tier D is "anything else, or sales unknown", and "a sku with `covered_hours < 48` is tier D". The glossary says "D: rarely sold, or not enough history". The page can tell the two apart: `insufficient` holds `sold_per_day` in the second case and the sales figures show "not enough history" (checked by reading the spec, the glossary and the reviewer's printout `repro/test_h2_sufficiency.py`).
- **`<embed>` in a tooltip** (`metadata/tooltip.py`): confirmed (`sanitize('<embed src=x><b>after</b>')` was `None`) and fixed (table above). Ran the review's `tooltip_fuzz.py` after the fix: 39 cases, 0 with a problem.
- **Older point, `.unique("sku_id")`**: see "Recorded, not fixed". Ran: a search of `strategy/` and `api/` (no call), the read of `stats_job.py:470-491`, spec 02 (the second stream's row at the same time is skipped).
- **Older point, `metadata/recipes.py` joins without house or time**: the query for recipes without a product (now near line 461) joined `sku_hour` by the sku alone. It does have a time bound (the last 7 days), and the week piece is pruned. Without the house the table's key cannot be used: measured on a scratch database with 3,456,000 hourly rows (3 houses, 6,000 skus, 8 days), 40 candidates: 172 ms and 109,708 buffers before, 2 ms and 481 buffers with the house in the join, the same 40 rows. Only the command `fah recipes coverage` runs it. Fixed (table above).
- **Older point, `ILIKE` wildcards in the crafting search**: already fixed before this session (`api/crafting.py:83-84` uses the same escaping as Market). No test said so; added `test_the_crafting_search_reads_wildcards_as_text` (`%`, `_` and `\` are text).

## For what's new

- Market: sorting a column from low to high no longer starts with the rows that show a
  dash. Rows without a value are at the end in both directions.
- Flips and Dashboard: a quantity typed too high on "I bought this" no longer removes the deal for
  everyone else. A purchase counts for the others up to the size of the plan it was logged on.
  (Help: one sentence added to the Flips article.)
- Flips, Dashboard and alerts: dip and cycle trades are shown for your home house only. Before, a dip on the
  neutral house (Blackwater) appeared in everybody's list as soon as one user chose that house as home.
  Trades between the houses and vendor flips are unchanged.
- Flips: a cycle trade leaves the list when its cheap hours are over, for everyone. Before, it stayed for a user
  without a budget until the next snapshot was processed, while a user with a budget no longer saw it.
  (Help: the Flips article says so, and says that dip buys and cycle trades are for the home house.)
- Item page, price chart: "All" shows the whole history of the item, as daily values once the history is
  longer than the hourly data that is kept (about 70 days). An item that was last listed longer ago than
  that has a chart again. Nothing changes on the server before the end of February 2027.
- Item page, price chart: the bars under the price now show units sold per hour. The snapshot after the
  weekly maintenance holds about three hours of sales; its bar was three times too tall and is now as tall
  as an ordinary hour. Point at a bar to see how many units were sold in how many minutes.
  (Help: the Market article, section "The Item page", says both chart changes.)

## For the lead

- `backend/src/fah/api/common.py`, `Page.order_by` (fixer b's file, the one line the task
  gives me): `NULLS LAST` in both directions. It applies to every list that uses
  `Page.order_by`: market, watchlist, `/api/jobs` and `/api/diagnostics`. For the admin
  lists this means: `/api/jobs?sort=duration&order=asc` now ends with the running jobs
  (no duration yet) where it began with them.
- Existing test changed: `backend/tests/test_api.py::test_page_order_by_whitelist`
  expected `"n ASC NULLS FIRST"`, now `"n ASC NULLS LAST"`. The old value was the defect
  h2-1 itself (spec 09 section 1 says "NULLs last").
- h2-7: `GET /api/opportunities` has a new field `truncated` (true when the user has more
  than 1,000 rows under the filters). The Flips page (not my file) does not read it yet.
  If the live installation can pass 1,000 rows for one user, the page should say "the
  best 1,000 are shown" when it is true: one line in `frontend/src/pages/Flips.tsx`. A
  proposal, not built. The field is in the type `OpportunitiesResponse` of
  `frontend/src/lib/api.ts` (three lines there, a shared file).
- h2-7: the same request no longer reads the counts from the filtered list when a filter
  is 0 (`min_conf=0`, `sku=0`): a filter is "given" when it is not empty, not when it is
  not zero.
- h2-12: `frontend/src/lib/crafting.test.ts` line 11, a value of the test's own reagent
  (an input, not an expectation): `unit_cost: 113.3` is now `113`, since the field is
  whole copper. `frontend/src/pages/Recipe.tsx:84` still rounds the value before it shows
  it; that is harmless now and can go (not my file).
- Edits outside my files, both small and each with a test: `backend/src/fah/metadata/tooltip.py`
  (`DROP_VOID`, lines 27-29, and one condition each in `handle_starttag` and
  `handle_endtag`: the `<embed>` point of the "To check" list) and
  `backend/src/fah/metadata/recipes.py` (the `EXISTS` of the "unresolved" query in
  `coverage`, near line 465: joined by house and sku).
- Spec 09 section 1, "Every response that depends on market data carries `snapshot_ts`":
  I wrote down what each endpoint carries (a fact). Whether `/api/watchlist`,
  `/api/market/classes`, `/api/items/search`, `/api/recipes/{id}` and
  `/api/items/{id}/recipes` should get the field is a choice, not built.
- The question of area H2 on vendor flips (a lower confidence when the vendor price comes
  from a Wowhead tooltip) is not in the user's answers and is not built.
- My worktree started at `d6977f3` without the four fixes of the run that was cut off
  (h2-1, h2-2, h2-5, h2-11). They were on `claude/epic-ride-sk7zbv` (tip `5a7decb`); I
  fast-forwarded my worktree branch onto `5a7decb` and built on it. The branch
  `worktree-agent-a492d807424a584d6` therefore holds those four commits and mine.
- A test of that earlier run did not pass `ruff` (a comment with Arabic-Indic digits in
  `tests/test_review_p15_h2.py`); reworded in the h2-7 commit.
