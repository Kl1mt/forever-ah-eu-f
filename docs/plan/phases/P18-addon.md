# P18 — In-game companion addon and trade import

**Goal.** Remove the manual work of logging trades, and give the tool ground truth that
the API cannot: your own purchases, sales, postings and what is in your bags.

An addon only reads what the game exposes to addons and writes a saved-variables file; it
never acts for the player.

**State (2026-12-24).** Task 1, the research, is done and it is viable: every purchase,
posting, sale, fee and expiry can be read in the running game. Result: `docs/spec/12-addon.md`
and `docs/plan/FACTS.md` section 4b. **No addon code before the user has agreed the scope**
(decisions D1 to D4 in spec 12 section 1).

**Prerequisites.** P10 merged. Independent of P16: it can run at the same time, as the two
touch different files (shared are only STATUS.md, FACTS.md, `whats-new.md` and spec 11).

**Read.** `docs/spec/12-addon.md`, `docs/plan/FACTS.md` (sections 4b and 5). Session B also
`docs/spec/09-app.md` (section 3) and `docs/spec/05-fees-profit.md`; session D also
`docs/spec/11-backtest.md` (section 6) and `docs/spec/04-lifecycle-sales.md` (section 4).

**Why the recorder comes first.** A trade that is not recorded is lost. The addon keeps
some weeks by itself, so it can be used before the import page exists. The backtest phase
wants real sales from January on, and own auctions can only be followed in our snapshots for
30 days.

## Session A — the recorder

1. Test bench: `lupa` as a development dependency, the fake client, `luacheck` and the list
   of API names in CI (spec 12 section 13).
2. Core: records, sessions, saved file, export (sections 2.1, 2.2, 2.7).
3. Auction house: purchases, bids, postings, cancellations, notices, own auctions (2.3, 2.4).
4. Letters (2.5), with every row of its table as a test.
5. Vendor, crafts, stock and gold (2.3, 2.6).
6. The window (2.8), and the zip behind the login with a help article "Addon" (12).

Done when: the tests pass; the zip installs; **the user has played one evening with it**
(checks C6 to C11), pasted the exported text into the session, and the decoded records
agree with what the user did. Deploy: yes (for the download).

## Session B — the import, server side

1. Reader with its limits (3); character, market, house, item (4).
2. Proposals: purchases and their letters, postings, sales, lost deposits (5.1 to 5.5).
3. Crafts, vendor, missing units, rows logged by hand, plan links (5.6 to 5.10).
4. Migration, booking, characters, the endpoints (6, 8); backup, retention, dev-data test
   (11); stock and gold (7).
5. TSM history as decided (10); `fah addon-check` (9).

Done when: every table of sections 3 to 7 and 10 is a test; importing the same file twice
creates no duplicates; the evening of session A goes through without a question that the
records could have answered.

## Session C — the import page

1. `/inventory/import` with the tabs Addon and CSV file (8), on phones too.
2. Stock and gold comparison (7).
3. "Copy for TSM" on the daily plan (section 14).
4. Help: `addon`, `inventory`, `whats-new`; page checks in `frontend/e2e/`.

Done when: a real evening of the user's trading appears in the ledger with correct proceeds
and cuts (the user compares with the letters in the game). Deploy: yes, with a migration.

## Session D — what the records prove

1. Sales check: one query, the real time of a sale, own auctions followed one by one (9;
   spec 11 section 6 changes with it).
2. Deposit table of spec 05 confirmed or corrected, with the rounding for goods that do not
   stack; Blackwater if somebody trades there.
3. Time between snapshot and purchase for `STALE_FILL`.
4. FACTS.md section 4b: every `ASSUMED` row confirmed or corrected.

Done when: the deposit table is confirmed or corrected from recorded postings, and the
Model page shows the sales check with real sales. Needs some weeks of records.

B and C, or C and D, may share a session if there is room.

## Acceptance criteria

- `docs/spec/12-addon.md` exists and was agreed before implementation.
- Importing the same file twice creates no duplicates (test).
- A real session of the user's trading appears in the ledger with correct proceeds and
  cuts (user confirms against the in-game mail).
- The deposit table in spec 05 is confirmed or corrected from recorded postings.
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
