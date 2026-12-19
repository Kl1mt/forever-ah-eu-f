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

## Recorded, not fixed

Nothing so far.

## Tests that cannot fail

Nothing so far.

## For the lead

Nothing so far.
