# P10 — Ledger, inventory, sell advisor

**Goal.** The tool knows what you hold and what you paid, reports real profit by item and
strategy, and tells you for each position whether to sell now, wait for a better window,
or cut a loss.

**Prerequisites.** P08 and P09B merged. Every table and endpoint of this phase is per
user (`user_id`, scoped by the session; P09B). Two additions decided with P09B
(2026-12-16): (a) units other users logged as bought from an active opportunity are
subtracted from the quantity recommended to everyone else; (b) the admin can view any
user's trades, positions and profit read-only.

Notes from P09B's second session (spec 07 section 6b): opportunities are stored per risk
profile, so the same deal has a different `opp_id` for each profile. Match a logged
purchase to "the same deal" for (a) by the key (strategy, buy house, sell house, sku,
recipe) that the counter of other plans uses (`fah.strategy.personal.key`), not by
`opp_id`. The position cost of spec 07 section 2 step 4 (zero until now) is per user:
pass it into the per-user sizing (`personal.size`, `position_cap` minus the user's open
cost basis in the sku) and into the allocator's re-plan.

**Read.** `docs/spec/09-app.md` (section 3 and P10 rows), `docs/spec/07-strategies.md`
(sections 5, 6 and 6b), `docs/spec/05-fees-profit.md`, `docs/spec/02-data-model.md`
(section 5).

## Tasks

1. **Ledger core** (`fah.ledger`): trade validation, first-in-first-out positions,
   realized profit, lost deposits, unrealized value (liquidation and fair), net worth
   series. The spec 09 test is a test; add: selling more than held is rejected; a sale
   spanning three buy lots; crafting consuming reagents and creating a product lot at
   cost; a vendor sale; an adjustment; deleting a trade recomputes everything after it.
2. **Endpoints**: trades CRUD, CSV import and export (documented columns, dry-run mode
   that reports what would be imported), positions, profit and loss grouped by day, item
   or strategy.
3. **Sell advisor** (spec 07 section 5) as a pure function per position: options, value,
   the falling-regime rule, the `below_cost` flag, the reason line. Tests for each rule,
   including a position with no statistics and one where vendoring wins.
4. **Allocator integration**: open positions count against the per-sku cap, and the plan
   includes the sell list.
5. **Inventory page** (spec 09): positions table with advice and a "sold" quick action
   (prefilled sale form), ledger table with edit and delete, profit by day (bars), by
   item and by strategy (tables), net worth chart, wallet gold setting.
6. **Trade entry everywhere**: "I bought this" on an opportunity (stores `opp_id`),
   "crafted k" on a recipe, "log trade" on an item page.
7. **Advice scoring**: for opportunities the user acted on (`opp_id` set) and later sold,
   show predicted against realized profit and days on the Inventory page; store the
   pairs for P16.
8. **Item page**: my position and trades for the item; average cost line on the chart.
9. **Dashboard**: realized profit today, 7 days, 30 days; net worth; the sell list.

## Acceptance criteria

- All ledger and advisor tests pass.
- Import then export of a CSV round-trips exactly (test).
- Totals reconcile: sum of realized profit by item equals the total for the same period
  (test on a generated ledger of 500 trades).
- Screenshots in `docs/plan/screens/P10/` with a seeded ledger.
- No user data is included in `fah export-dev` (test that the export contains no
  `trade`, `setting`, `watchlist` or `alert` rows).

## Out of scope

Automatic import from the game (P18).

## Deploy

Standard update commands. Ask the user to enter their current holdings (as `adjust` or
`buy` trades at their real cost) and wallet gold.

## Hand-off

CSV column layout, anything in the advisor that needed judgment.
