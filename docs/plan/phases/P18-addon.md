# P18 — In-game companion addon and trade import

**Goal.** Remove the manual work of logging trades, and give the tool ground truth that
the API cannot: your own purchases, sales, postings and what is in your bags.

An addon only reads what the game exposes to addons and writes a saved-variables file; it
never acts for the player.

**State (2026-12-24).** The research says it is viable: every purchase, posting, sale, fee and
expiry can be read in the running game. The user agreed the scope on 2026-12-24 (STATUS.md, "User
answers"): the addon writes down everything, goods that were not bought cost 0 or what the user
types, TSM's old records are not read in, and Lua with `lupa` and `luacheck` is allowed for the
tests. **Session A1 is built** (branch and hand-off note in STATUS.md); A2 is next. Behaviour:
`docs/spec/12-addon.md` (the addon), `docs/spec/13-addon-import.md` (the import) and
`docs/plan/FACTS.md` section 4b.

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
| A1 (done) | the recorder: auction house and letters | no |
| *the user* | *two checks of a minute each, no addon needed (below)* | |
| A2 | the rest of the recorder, "Copy for TSM", the download | yes |
| *the user* | *one evening of play with the addon, then its file into B1 and B2* | |
| B1 | import: reading, purchases, sales, lost deposits | only if the recorder needs a correction |
| B2 | import: crafts, merchant, missing units, booking, undo | no |
| C | import: stock, gold, the page, the report | yes, with a migration |
| D | what the records prove: fees, sale times, the sales check | yes; the user runs one command before it and one after it |

**Reading.** Of STATUS.md (240 KB) a session of this phase reads "Phases", "User answers", "How to
run" and the hand-off notes that name P18.

**Prototypes.** `docs/plan/p18-prototypes/` holds the import that tested the rules of spec 13
against a small game that knows the truth. It is throwaway code and no spec: where they differ,
the spec wins. B1 and B2 make their code and tests from it, and B2 deletes the folder.

## Session A1 — recorder: auction house and letters (built 2026-12-24)

**Read.** Spec 12 sections 1 to 6, 9, 11 (the last three points) and 12; FACTS.md section 4b;
spec 13 section 1.

1. Test bench: `lupa` as a development dependency, the fake client, `luacheck` and the list
   of API names in CI (spec 12 section 12).
2. Core: records, sessions, saved file (sections 2, 3, 9).
3. The reader of parts, `fah.addon.chunks`, with its limits (spec 13 section 1) and
   `fah addon-check --file`: the addon's own output is read back in the tests.
4. Auction house: purchases, bids, postings, cancellations, notices, own auctions (4, 5).
5. Letters (6): every row of the table and the simulated mailbox.

Done when: the tests pass, the simulated mailbox included, and `fah addon-check --file` prints
the records of a simulated evening.

**Before A2 the user tries two lines in the game** (a minute each, no addon needed) and writes the
answers into the first message of A2:

- TSM's Shopping box: `i:2589/12s50c/x200;i:4306/1g20s/x100`. Does it search for two items and
  show nothing above the two prices? (Check C8.)
- With a letter in the mailbox: `/dump (select(7, GetInboxHeaderInfo(1)))` twice, ten seconds
  apart. The same number, or a smaller one? Then once more after a click on the first letter,
  without taking anything: did the number drop? (Check C12.)

## Session A2 — recorder: the rest, and the download

**Read.** Spec 12 sections 1 to 4 and 6 to 12; FACTS.md section 4b; spec 13 section 10; spec 09
sections 1 and 2; spec 10 section 1.

1. "Copy for TSM" (spec 13 section 10), after the user's answer to the TSM line above: its format
   is `ASSUMED` until then (FACTS.md A27). It needs no addon and is useful at once.
2. Merchant (spec 12 section 7), crafts (4), stock and gold (8), `/fah` (10).
3. The zip behind the login, the button on the Inventory page (admin only for now), the help
   article `addon` (11).
4. Deploy.

Done when: the zip installs and `/fah` answers in the user's game.

**Then the user plays one evening** with the addon: checks C6, C8, C9, C11 and C12 of FACTS.md
section 5. A letter that was taken is gone, so they first write down at least ten of them (sales,
purchases, returned auctions): item, units, gold. A sale letter comes about an hour after the sale,
so they open the mailbox once more the next day and type /reload. They attach the saved file
(`World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables/ForeverAHTrader.lua`) and the
notes to the first message of B1, and the same file to the first message of B2: every session
starts on a fresh machine. The session keeps it in `data/`, which git ignores, and never commits
it: the repository is public.

## Session B1 — import: trades of the auction house

**Read.** Spec 13 sections 1 to 3.5, 4 (the SQL, and of "What happens" the last four rows with the
paragraph below the table; the rest is B2's), 6 (the upload), 7 ("Report"), 9 and 11; spec 12
sections 3 to 6; FACTS.md section 4b and checks C6 to C12; spec 02 sections 5 and 7; spec 05
section 3; spec 07 section 4 (`trade_blackwater`); spec 09 sections 1 and 3.

1. The evening's file through `fah addon-check --file`; the `ASSUMED` rows it settles.
   - If the recorder made an error, it is corrected first, in a pull request of its own with a
     deploy, and the user installs the new zip.
   - A10 and A17 need the API's side: give the user one command for the VPS that looks up the
     auction ids of the evening's posts in the archive and prints item, bonus ids, units and price.
   - Its cases become fixtures with invented names and GUIDs. The test of spec 13 section 9 that
     unpacks every fixture comes with the first of them.
2. Migration (the next free number) with the backup list, spec 02 and the marker row of the
   dev-data test (9); storing (1); characters, markets, houses, items (2).
3. Purchases and their letters, own auctions, sales, lost deposits (3.1 to 3.5).
4. `POST /api/addon/upload`. Request bodies are limited to 6 MB in two places today
   (`deploy/Caddyfile`, `MAX_BODY_BYTES` in `api/app.py`): this path needs `MAX_FILE`.
5. The small game that knows the truth (11), for purchases, sales, returned auctions and two
   computers: what `interpret` proposes must equal it.

Done when: every table of these sections is a test, and the list `fah addon-check --file`
prints for the evening agrees with the letters the user noted.

## Session B2 — import: crafts, missing units, booking

**Read.** Spec 13 sections 1 to 4, 6, 9 and 11; spec 12 sections 3, 4 and 7; FACTS.md section 4b;
spec 07 section 6b; spec 09 sections 1 and 3.

1. Crafts, merchant, missing units, rows logged by hand, plan links (3.6 to 3.11).
2. Booking, dry run, undo, the inbox and character endpoints, deleting the data (4, 6), without
   `stock`, `wallet` and `gold`: those come in session C.
3. Keeping 90 days (9).
4. The simulated evenings (11): the game of B1 with crafts, merchants, trades logged by hand and
   booking.

Done when: importing the same file twice creates no duplicates; the simulated evenings give the
true gold, units and profit within the allowance of spec 13 section 11; the real evening goes
through without a question that its records could have answered.

## Session C — import: stock, gold, the page

**Read.** Spec 13 sections 1 to 7; spec 12 sections 3, 4, 8 and 11; FACTS.md section 4b; spec 05
section 3; spec 09 sections 1 to 3.

1. Stock and gold (5).
2. `/inventory/import` with the tabs Addon and CSV file (6), on phones too.
3. The line "Trades from the game up to ..." on Dashboard and Inventory; "Get the addon" for
   every user.
4. The report `fah addon-check` over the stored records (7): session D starts from its numbers.
5. Help: `addon` (also the page help of `/inventory/import`, `PAGE_HELP`), `inventory`, `faq`,
   `whats-new`; page checks in `frontend/e2e/`: `review-p15.cjs` still expects the old import
   dialog, and CI does not run it.
6. Deploy with the migration.

Done when: a real evening of the user's trading appears in the ledger with correct proceeds
and cuts (the user compares with letters still in the mailbox or written down before).

## Session D — what the records prove

**Before it** the user runs `fah addon-check` on the VPS and sends the output with "Continue phase
P18". Needs some weeks of records.

**Read.** Spec 13 sections 3.3 to 3.5 and 7; spec 12 sections 4 and 5; FACTS.md sections 4b and 5;
spec 04 (its head and section 4); spec 05 section 3; spec 07 section 1; spec 11 section 6.

1. From this output: the deposit table of spec 05 confirmed or corrected, with the rounding for
   goods that do not stack; the time between snapshot and purchase for `STALE_FILL`; the
   merchants' prices.
2. Sales check: one query, the real time of a sale (spec 11 section 6 changes with it).
3. Own auctions followed one by one through the archive (`fah addon-check --auctions`).
4. Deploy. The user runs `fah addon-check --auctions` on the VPS and pastes the table.
5. FACTS.md section 4b: every `ASSUMED` row confirmed, corrected or listed as open. Then the
   archive may go back to 14 days.

Done when: the deposit table is confirmed or corrected from recorded postings, and the
Model page shows the sales check with real sales.

## Changes with the code

Specs 02 (tables, backup), 04 (what `transition` returns), 05, 09, 10 and 11 change in the session
that changes their code. FACTS.md rows change as checks answer them.

## Acceptance criteria

- `docs/spec/12-addon.md` and `docs/spec/13-addon-import.md` exist and were agreed before
  implementation (2026-12-24).
- Importing the same file twice creates no duplicates (test).
- A real session of the user's trading appears in the ledger with correct proceeds and
  cuts (user confirms against the in-game mail).
- The deposit table in spec 05 is confirmed or corrected from recorded postings. For
  Blackwater only if somebody trades there; otherwise its rates stay `COMMUNITY`, and that is no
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
