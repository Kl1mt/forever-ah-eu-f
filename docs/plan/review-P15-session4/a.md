# P15 session 4, fixer a: the ledger, the inventory, the sell advisor, the trade form

Area G1 of `review-P15-session3.md`, with i-2, i-3, i-4, i-8, l-0, l-1, l-2, X-3 and the
user's answers Q8 and Q11. Backend tests: `backend/tests/test_review_p15_g1.py` unless
another file is named. Frontend tests: `frontend/src/lib/ledger.test.ts` and the new
`frontend/src/lib/inventory.test.tsx`.

Not mine and not touched: g1-1 (fixer c, done) and g1-14 = i-1 (fixer e, `parseGold`).

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| g1-2 = i-2, g1-9 (edit) | An edit keeps the trade's link to its opportunity. `PUT /api/trades/{id}` ignores the body's `opp_id`, so the edit form (which sends none) no longer empties the deal's row in "Advice against outcome", and an edit cannot set an id that does not exist. | `test_g1_2_an_edit_keeps_the_opportunity_of_the_trade`, `test_g1_9_an_edit_cannot_set_or_change_the_opportunity` | 8fc21bb |
| g1-4 = i-3 | An edit that names no time keeps the trade's time, seconds included. The edit form sends a time only when the user changed the field (or nothing when it is emptied), and `PUT /api/trades/{id}` without `ts` keeps the stored time instead of taking "now". So saving a note no longer reorders two trades of one minute, a sale edited in the minute of its buy is no longer refused, and the second 02:30 of the day the clocks go back stays where it was. | `test_g1_4_an_edit_without_a_time_keeps_the_trades_time`; `frontend/src/lib/inventory.test.tsx` ("the edit form of a trade", 5 tests) | 3c1817b |
| g1-3 = i-4 | The type "Move" can be saved. A move (and a reagent row) is at cost, so `core.complete_money` takes a missing price as 0 for these two types; every other type still needs a unit price or a total. The body the form sends (`side`, houses, item, quantity, no money) is stored, and the move that "I bought this" writes for a route can be edited. | `test_g1_3_a_move_needs_no_price`, `test_g1_3_a_move_as_the_form_sends_it` | d5b5c87 |
| g1-5, g1-9 (craft) | A craft logged from a craft plan is scored. "Crafted k" with the plan's `opp_id` keeps the prediction (`trade_advice`) on the product row, and the craft shows in "Advice against outcome" once the product sells. The id must be a craft plan of this recipe that the user can see: an id that does not exist, a flip's id or another recipe's plan is a 400 and nothing is stored (before, any number was stored). | `test_g1_5_a_craft_logged_from_a_craft_plan_is_scored`, `test_g1_5_a_craft_takes_only_a_craft_plan_of_its_recipe` | 82aa14f, 9be6591 |
| g1-6 | The net worth chart walks the ledger once: each day applies its own trades to the state of the day before, where the whole ledger was replayed for every day. Measured with the review's script (pure function): 10,950 trades over 365 days 7.3 s before, 0.11 s now; 21,900 trades 16.8 s before, 0.18 s now (0.45 s with a wallet entry: the wallet of a day is still a sum over the cash flows, a cheap one). The points are equal to the old ones on a ledger with buys, sales, moves and crafts. | `test_g1_6_net_worth_series_applies_every_trade_once` | 2d2f789 |
| g1-7 | The form and the CSV import have the same limits, checked in one helper (`_money` in `api/ledger.py`): a quantity up to 10^7, and a unit price, a total and a cut up to 10^15 copper, also when the total is computed from unit price x quantity. 9,000 x 10^15 is a 400 where it was stored, 10,000 x 10^15 is a 400 where it was an HTTP 500, and an import row of 2,000,000,000 units is refused with its line. | `test_g1_7_a_total_computed_from_the_unit_price_is_bounded`, `test_g1_7_the_import_has_the_limits_of_the_form` | 87abc0e |
| g1-8 | Bad input is a 400 or an error of its line, never an HTTP 500. Form: a time that a zone carries out of the calendar (`0001-01-01T00:00:00+01:00`, `9999-12-31T23:59:59-01:00`) and a note with a NUL character are a 400. CSV: the same times, a NUL in any cell, an `opp_id` outside 0 to 2^62 and a cell longer than the reader's limit (131,072 characters) are errors of their line, and "Check" gives the same answer as the import (quantity and total out of range: see g1-7). Ranges: `/api/networth` ends on today at the latest, and `to` before 2000-01-01 is a 400 on `/api/networth` and `/api/pnl`. | `test_g1_8_bad_form_input_is_a_400` (3 cases), `test_g1_8_a_date_range_at_the_edge_of_the_calendar_is_no_500` (7), `test_g1_8_a_bad_import_row_is_an_error_of_its_line` (9) | 3d5fff1 |
| g1-11 | A unit price and a total given together must agree: the total is unit price x quantity, or the unit price is the total per unit rounded half up (the two shapes the form and the export write; `core.money_agrees`). Anything else is a 400 in the form ("unit price 100 x 10 is not the total 5; give one of the two") and an error of its line in the import, in "Check" too. An exported file still imports again. | `test_g1_11_money_agrees`, `test_g1_11_a_unit_price_and_a_total_that_disagree` | 38680d0 |
| g1-12 | The import refuses a time in the future, as the form does (more than 5 minutes ahead: "ts must not be in the future", with the line). "Check" says so before the import. | `test_g1_12_the_import_refuses_a_time_in_the_future` | bce0eb3 |
| g1-13 | A trade that another request deleted between the read and the write of an edit or a delete is a 404 "no such trade", where it was an HTTP 500 (`KeyError`). Nothing wrong was stored before either. | `test_g1_13_a_trade_gone_since_it_was_read_is_a_404` (delete, put) | 71dc02e |
| g1-10 | An exported text cell does not start a spreadsheet formula. `item_name`, `note` and `source` get one apostrophe in front when they start with `=`, `+`, `-`, `@`, a tab or a carriage return (`csvio.safe_text`); the import takes it off again (`csvio.plain_text`), so export, import and export still give the same text and the ledger keeps the note as typed. The number columns stay numbers (`qty` of an adjustment is `-2`). | `test_g1_10_text_cells_are_escaped_and_read_back`, `test_g1_10_exported_text_cells_do_not_start_a_formula` | 8a7bbb9 |
| g1-15 | The advice line promises no sale in zero days. For an option without a sale plan (`no_history`: no statistics, no fair value or no sales rate) the line reads "List 10 at 0.09 g: not enough sales history, net 0.85 g if it sells" ("no price history" when the fair value is missing, as before), and the options table of the Inventory page shows a dash for its days, where it showed "0.0". | `tests/test_advisor.py::test_g1_15_no_sales_rate_does_not_promise_a_sale_in_zero_days`; `frontend/src/lib/ledger.test.ts` ("optionDays") | e086e97 |
| l-0 | `advisor.peak_candidates` rounds a forecast price half up (`fees.round_half_up`), where `int(v)` cut the fraction off: 1234.5 is 1235. A price under half a copper is no price (0.9 is 1 copper, 0.4 gives no peak option), so nothing is listed at 0 copper. The stored forecast holds whole copper today, so no advice changes. | `tests/test_advisor.py::test_l_0_a_fractional_forecast_price_is_rounded_half_up` | e086e97 |
| g1-16 | `GET /api/positions` names the time of the prices it is built on: `snapshots`, the block `/api/opportunities` has (per house: time, age in minutes, `stale`), for the houses that hold a position. The Inventory page shows the age of each house's prices as chips in the head of the positions card (the chip turns to a warning when the data is old, as on the Flips page). | `test_g1_16_positions_carry_the_time_of_the_prices` | a584a4d |
| l-2 | The totals of `/api/positions` name the part that is only a cost: `liquidation_at_cost` and `fair_at_cost` (positions that are not listed, or have no fair value, count at their cost). The Inventory tiles "Net worth", "If sold now" and "At fair value" write "of which X at cost" under the number when there is such a part. When the whole total would be cost, "If sold now" reads "none of it is listed now", "At fair value" shows the "not enough history" mark and "Unrealized" a dash. The net worth chart draws `at_cost` as a dashed line when any day has such a part (the field was sent and never read). | `test_l_2_totals_say_which_part_is_only_the_cost`; `frontend/src/lib/ledger.test.ts` ("valuedPart") | a78a8ca |
| X-3 | `store.close_min_lookup` names the houses of the ledger (`house_id = ANY(...)`, the houses the user's trades and moves touch), so the primary key of `sku_day` (house, sku, day) serves the query. The result is pinned by a test: the day's price per house and sku, else the latest earlier one of up to 7 days; nothing for a house or a sku that was not asked for. `EXPLAIN ANALYZE` on 3,510,000 synthetic rows (3 houses, 10,000 skus, 117 days; a ledger over 200 skus on 2 houses, 56 days): before, a bitmap scan of `sku_day_house_day` over 1,680,000 index entries with 548,800 rows removed by the filter per worker, 529 ms; now, a bitmap scan of `sku_day_pkey` with `house_id = ANY` and `sku_id = ANY` as index conditions over 22,400 entries, 19 ms. | `test_x_3_close_min_lookup_reads_the_houses_of_the_ledger` | c0ab027 |
| Q8 (the user's answer: yes) | "Check" says how many rows of the file are already in the ledger. The answer of `POST /api/trades/import` (dry run and import) carries `duplicates`: rows with the same time, house, item, type, quantity and total as a ledger row, each ledger row matching one file row. The import still appends every row (spec 09). The dialog shows a warning under "N rows are fine", for example "All 2 rows are already in your ledger (same time, house, item, type, quantity and total). Import adds them a second time." | `test_q8_check_names_the_rows_that_are_already_in_the_ledger`; `frontend/src/lib/ledger.test.ts` ("importDuplicates") | 47a580c |
| Q11 (the user's answer: yes) | "I bought this" opens the trade form with the price **each**: the plan's limit, where it was the plan's cost as a total. A user who bought 3 of 5 and changes only the quantity now logs 3 units at the price each (before: 3 units at the cost of 5). The line under the title names the limit and the plan's cost for all units. The "each / total" switch still takes a total. | `frontend/src/lib/inventory.test.tsx` ("I bought this", 3 tests) | cdb725f |
| i-8 = l-1 | The "N days" range of the Inventory profit card covers N realm days. Its start is counted back from the realm's today (`rangeStart` in `lib/ledger.ts`: `daysBefore(realmDay(), N - 1)`, as the Dashboard and the API count), where it was the browser's date cut to the UTC date. At 00:30 realm time on 19 December, "30 days" starts on 20 November (before: 19 November, 31 days). | `frontend/src/lib/ledger.test.ts` ("rangeStart", 2 tests) | cb6d1fc |
| G1 "To check", third item (a back-dated craft) | "Crafted k" counts as held the smaller of the stock at the craft's time and the stock now. A craft dated before the purchase of its vendor reagent buys the reagent at the vendor price at the craft's time (before: refused with "craft_in of 2 units ... only 0 are held then"). A craft dated now, and a craft whose reagents were sold since, behave as before. | `test_g1_check_a_backdated_craft_counts_the_reagents_held_then` | ca589d9 |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|
| g1-9 (import) | Nothing to fix, as the review says. A CSV row may carry any `opp_id`: an exported file must import again, and the id is only a label there (no prediction is kept, so it is not scored and takes no units from another user's deal). The value is bounded to 0 to 2^62 now (g1-8). | None. | None |
| G1 "To check", fourth item (a plan's units used in a craft) | Confirmed, small, but a decision: what should "Advice against outcome" say for a flip whose units were crafted away and never sold? Today the row stays "open" with sold 0 for ever. The lot loses its `opp_id` when a `craft_in` row consumes it (`core.apply`), so the ledger would have to count "used in a craft" per opportunity: about 15 lines in `ledger/core.py`, two fields in `/api/advice-scores` and a column or a badge on the page. | Count the units a craft consumed per opportunity (`used`), and call a row done when sold + used reaches bought; score only the units sold, as today. The badge then reads "done" (or "used in a craft") in place of "open". | P16 (it reads the same pairs for the model check) |

## Spec corrected

- `docs/spec/09-app.md` section 1, row of `PUT /api/trades/{id}`: it did not say what an
  edit does to `opp_id`. Now: "PUT: an edit keeps the trade's `opp_id`; the body's is
  ignored."
- `docs/spec/09-app.md` section 1, same row: new sentence "A PUT without `ts` keeps the
  trade's time (POST without `ts`: now)." Section 1, "As built in P10 (frontend)": new
  sentence "The time is shown to the minute and sent only when the user changed it".
- `docs/spec/09-app.md` section 1, row of `POST /api/trades`: new clause "a `move` is at
  cost and needs no `unit_price` or `total` (the form shows no price for it)".
- `docs/spec/09-app.md` section 1, row of `POST /api/trades/craft`: new sentence on
  `opp_id` (a craft opportunity of this recipe, else 400; the prediction is kept on the
  product row). Row of `GET /api/advice-scores`: "I bought this" now reads "I bought this"
  and "I crafted this" from a plan.
- `docs/spec/09-app.md` section 1, row of `POST /api/trades`: new sentence with the limits
  of g1-7 (quantity, money) and the rule of g1-11 (a unit price and a total given
  together must agree).
- `docs/spec/09-app.md` section 1, row of the CSV endpoints: the import has the limits and
  checks of the form (g1-7, g1-11, g1-12), and the export writes an apostrophe before a
  text cell that would start a formula (g1-10).
- `backend/src/fah/ledger/csvio.py`, module docstring ("exporting, importing into an empty
  ledger and exporting again gives the same text"): true for the rows. Added: the
  predictions kept at "I bought this" and "I crafted this" (`trade_advice`) are not in
  the file, so an imported ledger has no advice scores and `opp_id` is only a label
  there. Added: the apostrophe rule of g1-10.
- `docs/spec/09-app.md` section 1, row of `GET /api/positions`: it now names `snapshots`.
  "As built in P10 (frontend)": the positions table has the age of each house's prices
  as chips above it.
- `docs/spec/09-app.md` section 3, "Unrealized value": new sentences on the totals
  (`liquidation_at_cost`, `fair_at_cost`), what the page shows, and a worked example
  (8,750 with 200 at cost; the test `test_l_2_totals_say_which_part_is_only_the_cost`
  holds the same numbers). "Net worth": the chart draws `at_cost`.
- `docs/spec/09-app.md` section 1, row of the CSV endpoints: new sentence on `duplicates`
  (Q8). "As built in P10 (frontend)": after Check a warning names the rows that are
  already in the ledger.
- `docs/spec/09-app.md` section 1, "As built in P10 (frontend)": "I bought this" prefills
  the plan's limit as the price each, where the spec said the plan's cost (Q11).
- `docs/spec/09-app.md` section 1, row of `POST /api/trades/craft`: new sentence on what
  "held" means for a back-dated craft.
- `docs/spec/07-strategies.md` section 5, "As built": two sentences for the advisor
  fixes. `peak`: a `p25` with a fraction of a copper is rounded half up, and under half
  a copper there is no `peak` (l-0). `no_history`: the reason line names no duration and
  no number of days (g1-15).
- The three items of the G1 "Spec to correct" list: (1) spec 09, the row of `PUT
  /api/trades/{id}` and `opp_id`: done, first entry above. (2) Spec 07 section 6b, the
  cap per user and deal: already there, written by fixer c with g1-1 ("Per user and deal
  at most the deal's stored quantity counts"). (3) The `csvio.py` docstring: done, see
  above.

## To check: results

The five items of the G1 section, in its order.

1. **The handlers that write are `async def` and block the one API process.** Fixed by
   fixer b (h1-2), not by me: in my history the six handlers of `api/ledger.py`
   (`create_trade`, `update_trade`, `craft`, `import_trades`, `put_wallet` and
   `delete_trade`) are plain `def` and take the body through `RawBody`. Checked by
   reading the file after the fast-forward; nothing left to do here.
2. **A sale costs time in proportion to the open lots of its item.** Fine today. Ran a
   pure replay with one item that keeps N open lots while 5,000 buys and 5,000 sales
   follow: 30 open lots 0.03 s (10,030 trades), 1,000 open lots 0.12 s, 10,000 open lots
   0.95 s (20,000 trades). A ledger has tens of lots per item, so no change. If it ever
   matters: keep a running quantity on `Position` in place of the sum over its lots.
3. **`craft` decides from the stock held now how many vendor reagents to buy.** Ran both
   cases. (a) Reagent bought on the 18th, craft dated the 17th: 400 "craft_in of 2 units
   ... only 0 are held then", although a vendor sells the reagent. That is a defect:
   fixed, see the table. (b) Reagent held on the 12th and sold on the 15th, craft dated
   the 12th: the craft buys 2 at the vendor on the 12th. That is right, not "more than
   was missing": without the buy the sale of the 15th would be left without stock.
4. **Units bought with "I bought this" and then used as reagents are never "sold" for
   the score.** Confirmed by a run: a dip of 60 units logged with its plan, all 60 used
   in a craft, the product sold: the score row reads bought 60, sold 0, realized 0, not
   done, for ever. Recorded, not fixed (see "Recorded, not fixed"): what such a row
   should say is a decision.
5. **Not read by the reviewer.** (a) How the alert rules read positions:
   `alerts/engine.py:196-198` takes `positions_body(conn, uid)["items"]`, the same rows
   the Inventory page shows, and reads their quantity, cost, liquidation value and the
   advised option. None of these fields changed here. The new `snapshots` block is added
   in the `/api/positions` handler only, so the alert engine and the plan do no extra
   query. (b) The charts of the Inventory page: read with
   the fixes of l-1 and l-2. Profit: one bar per realm day that has a sale, gold for
   display only, the tooltip turns the value back to whole copper. Net worth: one point
   per realm day, `total` is never null; without a wallet entry the page says that the
   line shows the positions only. One thing to know, not changed: the profit chart's
   axis lists only the days with sales, so two bars next to each other can be weeks
   apart.

## For what's new

- Inventory, editing a trade: the trade keeps its time unless you change the time field
  (before, every save moved it to the full minute, which could reorder two trades logged
  in the same minute or be refused). It also keeps the plan it was logged from, so a
  corrected trade stays in "Advice against outcome". The time field of the edit form
  reads "Time (empty: unchanged)".
- Log trade, type "Move": it can be saved now. Before, the form offered the type and the
  server refused every move ("give a unit price or a total").
- Inventory, "Advice against outcome": a craft logged with "I crafted this" from a craft
  plan is listed now, with the plan's predicted profit against what the products made.
  Crafts logged before this change have no prediction and stay out of the list.
- Inventory, Export: a note, a source or an item name that starts with =, +, - or @ is
  written with an apostrophe in front, so a spreadsheet shows it as text and does not
  run it as a formula. Import takes the apostrophe off again.
- Inventory, Import: a file row is checked like the form. A quantity over 10,000,000, an
  amount over 10^15 copper, a time in the future, and a unit price that does not match
  the total are named with their line by "Check", where some of them were imported or
  ended in "internal error".
- Inventory, sell advice: for an item with too little sales history the advice no longer
  says "for 24 h ... in about 0.0 d". It names the price and what it brings if it sells,
  and the options table shows a dash for the days.
- Inventory, positions: chips above the table say how old each house's prices are. The
  values and the sell advice are built on those prices; when a house's data is stuck,
  the chip shows it.
- Inventory, totals: an item that is not listed now, or has no fair value yet, counts at
  what it cost. The tiles now say so ("of which 12g at cost: not listed now") and show
  no number when the whole figure would be cost. The net worth chart shows that part as
  a dashed line.
- Inventory, Import: "Check" now says how many rows of the file are already in your
  ledger (same time, house, item, type, quantity and total). An import always adds its
  rows, so importing the same file twice doubles those trades; the warning shows before
  you press Import.
- "I bought this" (Flips, Today): the form starts with the plan's quantity and the plan's
  limit as the price each, where it started with the plan's cost as a total. If you
  bought fewer units, change the quantity; if you paid less than the limit, change the
  price. The line under the title names the plan's cost for all units.
- Inventory, "Realized profit": "30 days" is 30 realm days at every hour. In the first
  hour after midnight realm time (the first two in summer) the range held one day more.

## For the lead

- **NUL characters (g1-8).** Fixer b's central check (a NUL in a query string or a JSON
  body is a 400) was not in my history when I worked: `api/common.py` at `ea1bb68` has
  none. So the ledger refuses a NUL itself in the two places where one reached the
  database: the note of the trade form (one condition in `parse_trade`) and every cell of
  a CSV row (`csvio.parse`; the central check cannot cover these, the import body is not
  JSON). The other text inputs of the ledger (`side`, `strategy`, the filters of
  `GET /api/trades`) are compared with fixed lists in Python and never reach SQL. When
  fixer b's check lands, the condition in `parse_trade` is redundant and harmless.

- **An existing test's input changed (g1-11).** `tests/test_ledger_api.py::
  test_csv_round_trip_and_dry_run` posted a buy of 5 with `unit_price: 0` and
  `total: 999` (the helper's positional `0`). That is the shape g1-11 refuses now. Old
  input `_trade("buy", 5, 0, total=999, ...)`, new input `_trade("buy", 5, None,
  total=999, ...)` (no unit price, so the API derives 200). No expected value of the test
  changed.
- **Dashboard net worth (l-2), fixer e's file.** `pages/Dashboard.tsx:107` shows
  `net_worth` from the same endpoint. `totals.liquidation_at_cost` is in the answer now
  (type in `lib/api.ts`); the Dashboard does not say "of which X at cost" yet. One line
  there, with `valuedPart` from `lib/ledger.ts`, if the lead wants it.
- **Q11, one consequence to know.** The task says "the price each (the plan's limit)",
  and that is what is built. The limit is the highest price of the plan: a plan that
  buys 30 at 6s and 30 at 7s costs 39g, and 60 x the limit is 42g. So quantity x limit
  is more than the plan's cost whenever the book has cheaper levels. A user who presses
  "Log trade"
  without a change now logs the limit for every unit (before: the plan's exact cost).
  The cost is never understated, and the line under the title names the plan's cost. If
  the lead or the user prefers the plan's average price each (`buy_cost / qty`, rounded
  half up), it is one line in `boughtInit` (`components/TradeForm.tsx`) and one expected
  value in `inventory.test.tsx`.
- **A spec file outside my list.** `docs/spec/07-strategies.md` section 5 (the sell
  advisor, "As built"): two sentences added for l-0 and g1-15, at lines 200 to 206.
  Fixer c edited section 6b of the same file (line 328); the two edits do not touch.
- My worktree started at `d6977f3` (the merge of pull request 50), without fixer b's
  commit. I fast-forwarded my branch to `claude/epic-ride-sk7zbv` (`ea1bb68`) before the
  first change, so my commits sit on top of the lead's branch.
- **One mypy error at my base, not mine.** `backend/tests/test_review_p15_h2.py:309`
  (fixer c's test: `opportunities.generate` is no attribute of the module). It was there
  at `ea1bb68` before my first change and is fixed on the lead's branch since. I did not
  touch the file. With it, `mypy` on my branch reports 1 error; my files have none.
- **Checks at the end.** Backend: 851 passed, 3 skipped (the dev data set is not on this
  machine); `ruff check` and `ruff format --check` pass. Frontend: `typecheck` and `lint`
  pass, 117 tests in 18 files pass.
