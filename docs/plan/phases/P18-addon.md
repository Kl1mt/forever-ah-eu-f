# P18 — In-game companion addon and trade import

**Goal.** Remove the manual work of logging trades, and give the tool ground truth that
the API cannot: your own purchases, sales, postings and what is in your bags.

An addon only reads what the game exposes to addons and writes a saved-variables file; it
never acts for the player.

**State (2026-12-24).** Task 1, the research, is done and it is viable: every purchase,
posting, sale, fee and expiry can be read in the running game. Result: `docs/spec/12-addon.md`
(the addon), `docs/spec/13-addon-import.md` (the import) and `docs/plan/FACTS.md` section 4b.
**No addon code before the user has agreed the scope** (decisions D1 to D4 in spec 12
section 1).

**Prerequisites.** P10 merged. Sessions A1 to C can run next to P16: they change other code.
Shared are the notes (STATUS.md, FACTS.md, `whats-new.md`, `help/flips.md`), `lib/api.ts` and
`lib/opportunities.ts`; merge `origin/main` before the pull request. **Session D starts after
P16 is closed**: both change `backtest/truth.py`, spec 11 and the Model page.

**Why the recorder comes first.** A trade that is not recorded is lost. The addon keeps some
weeks of heavy trading by itself, so it can be used before the import page exists. P16 wants
real sales from January on, and own auctions can only be followed in our snapshots as long as
the archive keeps them: **`RAW_RETENTION_DAYS=30` on the VPS stays until session D is done.**

**Order.** A1, A2, one evening of play, B1, B2, C, D. Kickoff of each: "Continue phase P18".

| Session | Builds | Deploy |
|---|---|---|
| A1 | the recorder: auction house and letters | no |
| A2 | the rest of the recorder, "Copy for TSM", the download | yes |
| *the user* | *one evening of play with the addon, then the file into the session* | |
| B1 | import: reading, purchases, sales, lost deposits | no |
| B2 | import: crafts, merchant, missing units, booking, undo | no |
| C | import: stock, gold, the page | yes, with a migration |
| D | what the records prove: fees, sale times, the sales check | yes |

## Session A1 — recorder: auction house and letters

**Read.** Spec 12 sections 1 to 6, 9 and 12; FACTS.md section 4b; spec 13 section 1.

1. Test bench: `lupa` as a development dependency, the fake client, `luacheck` and the list
   of API names in CI (spec 12 section 12).
2. Core: records, sessions, saved file (sections 2, 3, 9).
3. The reader of parts, `fah.addon.chunks`, with its limits (spec 13 section 1) and
   `fah addon-check --file`: the addon's own output is read back in the tests.
4. Auction house: purchases, bids, postings, cancellations, notices, own auctions (4, 5).
5. Letters (6): every row of the table and the simulated mailbox.

Done when: the tests pass, the simulated mailbox included, and `fah addon-check --file` prints
the records of a simulated evening.

## Session A2 — recorder: the rest, and the download

**Read.** Spec 12 sections 2, 4, 7, 8, 10 and 11; spec 13 section 10; spec 09 section 2.

1. "Copy for TSM" (spec 13 section 10). It needs no addon and is useful at once.
2. Merchant (spec 12 section 7), crafts (4), stock and gold (8), `/fah` (10).
3. The zip behind the login, the button on the Inventory page (admin only for now), the help
   article `addon` (11).
4. Deploy.

Done when: the zip installs and `/fah` answers in the user's game.

**Then the user plays one evening** with the addon (checks C6, C8, C9, C11 and C12 of FACTS.md
section 5), notes what the letters said, and gives the saved file to the next session. It is
never committed: the repository is public.

## Session B1 — import: trades of the auction house

**Read.** Spec 13 sections 1 to 3.5 and 4 (tables only); spec 09 section 3; spec 05
section 3.

1. The evening's file through `fah addon-check --file`; the `ASSUMED` rows it settles.
2. Migration (the next free number), storing (1), characters, markets, houses, items (2).
3. Purchases and their letters, own auctions, sales, lost deposits (3.1 to 3.5).
4. `POST /api/addon/upload`.

Done when: every table of these sections is a test, and the list `fah addon-check --file`
prints for the evening agrees with the letters the user noted.

## Session B2 — import: crafts, missing units, booking

**Read.** Spec 13 sections 3.6 to 4, 9 and 11; spec 09 section 3.

1. Crafts, merchant, missing units, rows logged by hand, plan links (3.6 to 3.11).
2. Booking, dry run, undo, the inbox and character endpoints (4, 6).
3. Backup, keeping, the dev-data test (9).
4. The simulated evenings (11).

Done when: importing the same file twice creates no duplicates; the simulated evenings give the
true gold, units and profit; the real evening goes through without a question that its records
could have answered.

## Session C — import: stock, gold, the page

**Read.** Spec 13 sections 4, 5 and 6; spec 09 section 2.

1. Stock and gold (5).
2. `/inventory/import` with the tabs Addon and CSV file (6), on phones too.
3. The line "Trades from the game up to ..." on Dashboard and Inventory; "Get the addon" for
   every user.
4. Help: `addon`, `inventory`, `faq`, `whats-new`; page checks in `frontend/e2e/`.
5. Deploy with the migration.

Done when: a real evening of the user's trading appears in the ledger with correct proceeds
and cuts (the user compares with the letters in the game).

## Session D — what the records prove

**Read.** Spec 13 section 7; spec 11 section 6; spec 04 section 4; spec 05 section 3.

1. Sales check: one query, the real time of a sale (spec 11 section 6 changes with it).
2. Own auctions followed one by one through the archive (`fah addon-check --auctions`).
3. Deposit table of spec 05 confirmed or corrected, with the rounding for goods that do not
   stack.
4. Time between snapshot and purchase for `STALE_FILL`; the merchants' prices.
5. FACTS.md section 4b: every `ASSUMED` row confirmed, corrected or listed as open.
6. Deploy; then the archive may go back to 14 days.

Done when: the deposit table is confirmed or corrected from recorded postings, and the
Model page shows the sales check with real sales. Needs some weeks of records.

## Changes with the code

CLAUDE.md "Layout" gets `addon/` in session A1. Specs 02 (tables, backup), 05, 09, 10 and 11
change in the session that changes their code. FACTS.md rows change as checks answer them.

## Acceptance criteria

- `docs/spec/12-addon.md` and `docs/spec/13-addon-import.md` exist and were agreed before
  implementation.
- Importing the same file twice creates no duplicates (test).
- A real session of the user's trading appears in the ledger with correct proceeds and
  cuts (user confirms against the in-game mail).
- The deposit table in spec 05 is confirmed or corrected from recorded postings. For
  Blackwater only if somebody trades there; otherwise its rows stay `ASSUMED`, and that is no
  open point.
- No name of another player in the saved file, the database or the repository (test).

## Changed from the first version of this phase

- "Bag and bank snapshot on logout" cannot work: bags and gold read empty then. The addon
  keeps what it saw last in play.
- The metadata export is dropped: names are known for 99.8% of the listed quantity.
- The shopping list goes to TSM, which the user runs.

## Out of scope

Anything that automates buying, posting or cancelling.

## Hand-off

What the addon can and cannot observe, the confirmed fee and timing numbers.
