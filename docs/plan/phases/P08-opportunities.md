# P08 — Fees, opportunity engine, Flips page

**Goal.** The tool says what to buy, up to which price, how many, what to list it for,
for how long and what it expects you to earn, ranked and fitted to your budget.

An arithmetic error here costs the user gold. Every formula comes from the specs and
every worked example is a test.

**Prerequisites.** P07 merged and computing statistics on the VPS. Ask the user for their
budget and risk profile at the start if STATUS.md does not have them.

**Read.** `docs/spec/05-fees-profit.md`, `docs/spec/07-strategies.md`,
`docs/spec/03-market-metrics.md` (section 4), `docs/spec/02-data-model.md` (section 3),
`docs/spec/09-app.md` (P08 rows and section 2, item link), `docs/spec/01-data-sources.md`
(section 5, the "Tooltips" rule only).

## Tasks

1. **Fees** (`fah.strategy.fees`): cut, proceeds, break-even, deposit, sale probability,
   sale plan and duration choice, flip profit. Every table row in spec 05 is a test.
   Property tests: `proceeds(break_even(c)) >= c` and `proceeds(break_even(c) - 1) < c`
   for random costs on both house types; the deposit never returns less than 1; NULL
   vendor price propagates as "unknown" and never as 0.
2. **Flip planner** (spec 07 section 2) as a pure function over a book, statistics,
   settings and fee functions. The worked example is a test at every step of its table.
   More tests: budget cap binding, existing position reducing the size, falling knife
   excluded, `days_to_sell` over the maximum, the conservative case turning negative,
   empty book, single-unit book.
3. **Confidence and score** (section 3), with the example as a test.
4. **Strategies** (section 4): dip, route, vendor, cycle. The vendor example is a test.
5. **Generation job** after each snapshot (section 7): batch over all eligible skus of
   the house from frames loaded once; transactional replace; under one minute per house.
6. **Allocator** (section 6): tests for the budget walk, the per-sku cap, the class cap
   and re-planning a partial fit.
7. **Endpoints**: `/api/opportunities`, `/api/plan`.
8. **Flips page** (spec 09): tabs per strategy and "All"; columns item, quantity, buy at
   or below, cost, list at, expected profit, conservative profit, return, days to sell,
   confidence, score; filters; the expanded row with the full plan and the reasons
   (z, fair value, cheap units available, units ahead, sold per day, flags, best sell
   window); snapshot age prominent; "copy shopping list" button giving plain text
   `Item name; quantity; max price`.
9. **Dashboard**: the daily plan section (buys and sells with totals).
10. **Item page**: current opportunities for the item; break-even line on the order book.
11. **Sanity review on real data**: take the top twenty opportunities from the dev
    dataset and check each by hand against its item page (is the item really cheap
    against its last week, is the quantity sane against sales). Write what you found in
    STATUS.md; fix rule errors, do not hide symptoms with thresholds.
12. **Explain page** `/help/how-recommendations-work`: fees, how a plan is built, what
    confidence means, and the limits from spec 07 section 8, in plain words.
13. **Item tooltips** (spec 01 section 5 "Tooltips"; decided 2026-12-16, STATUS.md
    hand-off). Eye candy, so do it last and leave it out rather than squeeze the tasks
    above. Store Wowhead's tooltip HTML for every item (Blizzard-sourced items need an
    extra Wowhead call; Wowhead-sourced ones already have it in `item.raw`) and once per
    bonus key (keep the `?bonus=` document the suffix job already fetches). Fill the gap
    through the metadata job within its Wowhead budget, plus a one-off backfill command.
    Serve the HTML with the item, sanitised (tables, `b`, `br`, `span`, `div`, `a`,
    `class` only), and show it on hover of the item link with our own CSS for `q`,
    `q0`-`q5`, `whtt-sellprice` and `money*`. Never load Wowhead's `tooltips.js`.
    Tests: the sanitiser strips scripts and event attributes; a suffixed sku gets its
    bonus tooltip, a plain one the item's; an item without a tooltip shows none.

## Acceptance criteria

- All spec 05 and spec 07 examples pass; property tests pass.
- No opportunity is emitted for a sku failing eligibility (tests per rule).
- Generation runs within the time target on the dev dataset.
- The sanity review is recorded with at least twenty checked opportunities.
- Screenshots in `docs/plan/screens/P08/` of the Flips page, an expanded plan and the
  dashboard plan.
- Task 13 (tooltips): a hovered item link shows its tooltip, including a suffixed item's;
  or, if skipped, the reason is in STATUS.md.

## Out of scope

Crafting (P09), positions and sell advice (P10), alerts (P11), backtest (P12).

## Deploy

Standard update commands, then the tooltip backfill (task 13) if it was built. Tell the user to start with the conservative profile and
small amounts until P12 has measured the advice.

## Hand-off

Settings in effect, the sanity review findings, generation timings.
