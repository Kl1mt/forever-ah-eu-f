# P09 — Recipes and crafting

**Goal.** For every recipe: what it costs to make from current auction and vendor
prices, what the product sells for after fees, how many to craft, and the shopping list.

**Prerequisites.** P08 merged. Ask the user which professions their characters have
(and skill levels if they want filtering) at the start.

**Read.** `docs/spec/08-crafting.md`, `docs/spec/05-fees-profit.md` (sections 1, 3 to 5),
`docs/spec/01-data-sources.md` (sections 1 and 6), `docs/spec/02-data-model.md`
(section 4), `docs/spec/09-app.md` (P09 rows).

## Tasks

1. **Recipe loader** (spec 08 section 1) with the resolution order for the product, the
   overrides file, weekly refresh job. Tests on the P01 recipe fixtures and on hand-made
   cases (faction-specific product, missing product resolved by name, ambiguous name left
   unresolved, range yield).
2. **Coverage report** `fah recipes coverage`. Run it against the live API in the session
   and put the table in STATUS.md. If a profession is under 80%, tell the user and
   explore the Wowhead spell tooltip as a second source before continuing; whatever the
   outcome, record it.
3. **Vendor list review**: list every reagent used by recipes that has no auction
   listings or whose lowest auction price is above its vendor list price by more than
   three times; these are candidates for `vendor_items.yaml`. Go through them with the
   user (they know which are vendor goods); update the file.
4. **`acquire`** (spec 08 section 2): auction, vendor and sub-craft sources, depth and
   cycle guard. Tests: each source winning; incomplete book; a cycle (A from B, B from A)
   terminating; depth limit.
5. **Recipe profit** (section 3): the worked example is a test for every row and output.
   More tests: first craft unprofitable gives quantity 0; cap by market share binding;
   product not listed (sell at fair value); product without statistics (`no_market`).
6. **Calculation job** after each snapshot of the home house: all recipes in one pass
   from loaded frames; writes `craft_calc` and the `craft` opportunities (section 4).
   Under one minute.
7. **Endpoints**: `/api/crafting`, `/api/recipes/{id}`.
8. **Crafting page** and recipe detail (spec 08 section 5), including the cost curve
   chart, make-or-buy comparison, shopping list copy button, cooldown marker.
9. **Item page**: "Used in" and "Made by" sections. Recipe-item payback where applicable.
10. **Dashboard plan**: the craft list joins the buys and sells.
11. **Settings**: professions (multi-select with optional skill), `allow_subcraft`.
12. **Sanity review**: the top fifteen recipes by total profit on the dev dataset checked
    by hand (reagent prices against item pages, product sales against the chart). Record
    findings.

## Acceptance criteria

- All spec 08 examples and listed edge cases pass.
- Coverage report recorded; unresolved recipes that matter have overrides or are listed
  as known gaps.
- `vendor_items.yaml` reviewed with the user and loads cleanly.
- Sanity review recorded.
- Screenshots in `docs/plan/screens/P09/`.

## Out of scope

Enchanting services and other crafts without a tradable product; cooldown scheduling.

## Deploy

Standard update commands, then `docker compose exec worker fah recipes load`.

## Hand-off

Coverage table, the overrides added, vendor list changes, open gaps.
