# P18 — Optional: in-game companion addon

**Goal.** Remove the manual work of logging trades, and give the tool ground truth that
the API cannot: your own purchases, sales, postings and what is in your bags.

Build this only if the user wants it and addons are available in WoW: Forever
(FACTS.md check C5). An addon only reads what the game exposes to addons and writes a
saved-variables file; it never acts for the player.

**Prerequisites.** P10 merged (renumbered from P14 on 2026-12-17; still optional and last).

**Read.** `docs/spec/09-app.md` (section 3), `docs/spec/05-fees-profit.md`,
`docs/plan/FACTS.md` (section 5).

## Tasks

1. **Research first, and stop if it is not viable.** Find out from the user and from
   public addon documentation: the interface version of Forever, whether the auction
   house API is the modern `C_AuctionHouse` one, which events report a completed
   purchase, a posted auction, a sale, an expiry and a cancellation, and what mail
   exposes about auction proceeds. Look at how an existing open-source ledger addon for
   Forever records these (read, do not copy). Write the findings to
   `docs/spec/12-addon.md` and agree the scope with the user before writing code.
2. **Addon** (`addon/ForeverAHTrader/`): records, per character, to saved variables:
   purchases (item, bonus ids, quantity, unit price, time), postings (item, quantity,
   price, duration, deposit, time), sales and their proceeds and cut, expiries and
   cancellations, and a bag and bank snapshot on logout. Plain Lua, no libraries unless
   needed, version stamped.
3. **Importer** in the tool: upload of the saved-variables file on the Inventory page (or
   a small script the user runs that posts the file to the API); idempotent by a stable
   record id; maps records to `trade` rows with `source='addon'`; a preview before
   committing; reconciliation of the bag snapshot against computed positions with the
   differences shown.
4. **Ground truth uses**: feed the sales-estimate check (spec 11 section 6); measure real
   deposits by duration and confirm or correct the deposit table in spec 05; measure the
   real delay between a snapshot and the user's purchase to set `STALE_FILL`.
5. **Metadata export** (only if Wowhead coverage from P03 was insufficient): the addon
   also writes name, quality, vendor price and stack size for item ids listed in a file
   the tool generates.
6. **Shopping list hand-off** (if a common in-game shopping-list format exists and the
   user uses that addon): an export button on the plan that produces it.

## Acceptance criteria

- `docs/spec/12-addon.md` exists and was agreed before implementation.
- Importing the same file twice creates no duplicates (test).
- A real session of the user's trading appears in the ledger with correct proceeds and
  cuts (user confirms against the in-game mail).
- The deposit table in spec 05 is confirmed or corrected from recorded postings.

## Out of scope

Anything that automates buying, posting or cancelling.

## Hand-off

What the addon can and cannot observe, the confirmed fee and timing numbers.
