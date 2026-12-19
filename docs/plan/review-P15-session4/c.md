# P15 session 4, fixer c: the data endpoints of the API

Area H2 of `review-P15-session3.md`, with g1-1 (answer Q2), X-4 and the chart bar across
the maintenance gap. Tests: `backend/tests/test_review_p15_h2.py` unless another file is
named.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| h2-1 | A sorted list ends with the rows that have no value, ascending and descending. | `test_ascending_sort_keeps_rows_without_the_value_last` | 94fd936 |
| h2-2 | A search text is read as an item id only when it is 1 to 9 ASCII digits. `²` or `①` is a name search and answers 200, where it was an HTTP 500. | `test_a_search_text_of_non_ascii_digits_is_a_name_search`, `test_ascii_digits_still_find_the_item_by_id` | (h2-2) |
| h2-5 | `GET /api/items/{id}/recipes` takes an id from 1 to 2,147,483,647 and answers 422 for anything else, where an id over 64 bits was an HTTP 500. An unknown item still answers empty lists. | `test_an_item_id_no_item_can_have_is_a_422`, `test_an_item_without_recipes_still_answers_empty_lists` | (h2-5) |
| h2-11 | The item search orders items of one name by item id, so the short list of the search box is the start of the full result list. | `test_search_with_a_smaller_limit_is_the_start_of_the_longer_list` | (h2-11) |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|

## Spec corrected

- `docs/spec/09-app.md` section 1, market sorts: "NULLs last" now reads "NULLs last in
  both directions" and says it holds for every paged list.
- `docs/spec/09-app.md` section 1, `market`: "the item id when all digits" now reads "when it is 1 to 9 ASCII digits".
- `docs/spec/09-app.md` section 1, endpoint table, `/api/items/{id}/recipes`: the range of the id and the 422 are named.
- `docs/spec/09-app.md` section 1, endpoint table, `/api/items/search`: the order is written out (exact id, exact name, prefix, similarity, name, item id).

## To check: results

## For what's new

- Market: sorting a column from low to high no longer starts with the rows that show a
  dash. Rows without a value are at the end in both directions.

## For the lead

- `backend/src/fah/api/common.py`, `Page.order_by` (fixer b's file, the one line the task
  gives me): `NULLS LAST` in both directions. It applies to every list that uses
  `Page.order_by`: market, watchlist, `/api/jobs` and `/api/diagnostics`. For the admin
  lists this means: `/api/jobs?sort=duration&order=asc` now ends with the running jobs
  (no duration yet) where it began with them.
- Existing test changed: `backend/tests/test_api.py::test_page_order_by_whitelist`
  expected `"n ASC NULLS FIRST"`, now `"n ASC NULLS LAST"`. The old value was the defect
  h2-1 itself (spec 09 section 1 says "NULLs last").
