# P18 — In-game companion addon and trade import

**Goal.** Remove the manual work of logging trades, and give the tool ground truth that
the API cannot: your own purchases, sales, postings and what is in your bags.

An addon only reads what the game exposes to addons and writes a saved-variables file; it
never acts for the player.

**State (2026-12-29).** The recorder and the import are built (sessions A1, A2, B1, B2 and C), the
user has played with them, and session C2 has corrected what their file contradicted and opened the
addon for every user. Only "Copy for TSM" is still shown to the admin alone, because nobody has
pasted its text into TSM (check C8). **Next: session D**, after some weeks of records and after P16.
The user agreed the scope on 2026-12-24 (STATUS.md, "User answers"): the addon writes down
everything, goods that were not bought cost 0 or what the user types, TSM's old records are not read
in, and Lua with `lupa` and `luacheck` is allowed for the tests. Behaviour: `docs/spec/12-addon.md`
(the addon), `docs/spec/13-addon-import.md` (the import) and `docs/plan/FACTS.md` section 4b.

**Prerequisites.** P10 merged. Sessions A1 to C can run next to P16: they change other code.
Shared are the notes (STATUS.md, FACTS.md, `whats-new.md`, `help/flips.md`), `lib/api.ts` and
`lib/opportunities.ts`; merge `origin/main` before the pull request. **Session D starts after
P16 is closed**: both change `backtest/truth.py`, spec 11 and the Model page.

**Why the recorder comes first.** A trade that is not recorded is lost. The addon keeps some
weeks of heavy trading by itself, so it can be used before the import page exists. P16 wants
real sales from January on, and own auctions can only be followed in our snapshots as long as
the archive keeps them: **`RAW_RETENTION_DAYS=30` on the VPS stays until session D is done.**

**Order.** A1, A2 to C, the evening of play, C2, D. Kickoff of each: "Continue phase P18".

| Session | Builds | Deploy |
|---|---|---|
| A1 (done) | the recorder: auction house and letters | no |
| A2, B1, B2, C (done together, 2026-12-25) | the rest of the recorder, "Copy for TSM", the download; the import with its page | yes, with migration 0023 |
| *the user* | *two checks of a minute each and one evening of play with the addon (below)* | |
| C2 (done 2026-12-29) | what the evening shows: facts confirmed, corrections, the addon for every user | yes |
| D | what the records prove: fees, sale times, the sales check | yes; the user runs one command before it and one after it |

**Reading.** Of STATUS.md (240 KB) a session of this phase reads "Phases", "User answers", "How to
run" and the hand-off notes that name P18.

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

## Sessions A2, B1, B2 and C — the rest of the recorder and the import (built 2026-12-25)

Built in one session, before any evening of play, as the user wished. What is there: STATUS.md,
hand-off note of 2026-12-25; how it behaves: specs 12 and 13. Two points of the first plan
were moved to C2 because they need the user's own records: the fixtures made from a real evening,
and "Get the addon" for every user.

## The evening of play

The server has to run this version first. The addon comes from the button "Get the addon" on the
Inventory page. Before the evening, two lines (a minute each, no addon needed), with the answers in
the first message of C2:

- TSM's Shopping box: `i:2589/12s50c/x200;i:4306/1g20s/x100`. Does it search for two items and
  show nothing above the two prices? (Check C8. The user does not do this one, 2026-12-26.)
- With the mailbox open and a letter in it: `/dump (select(7, GetInboxHeaderInfo(1)))` twice, ten
  seconds apart. The same number, or a smaller one? Then once more after a click on the first
  letter, without taking anything: did the number drop? (Check C12.)

**The first ten minutes**, in this order, so that a fault does not cost the evening (done on
2026-12-26, all well):

1. `/console scriptErrors 1`, `/reload`, `/fah`. The answer begins with "Forever AH Trader 0.2.0",
   and no error window opens. It says "records nothing": `/reload` once more. An error window: copy
   its text and do not trade yet. At the end of the evening `/console scriptErrors 0`.
2. Put one cheap thing up, cancel it and open its letter without taking anything: is "Reply" grey?
   If it can be pressed, stop: the addon would leave out every letter of an expired, a cancelled
   and an outbid auction, and `Mail.lua` needs another sign for them. (Check C6.)
3. `/fah` after the first purchase, the first posting, the first craft and the first letter of a
   sale. Its number behind "Today" goes up, and the last line of the list names the goods. If it
   stays where it was, stop.
4. Put one more thing up and press Escape at once, before the chat says that the auction is up.
   Does `/fah` list it? (Check C6.)
5. Only if `/fah` warns of errors: this line prints them.
   `/run for _,r in ipairs(ForeverAHTraderDB.open)do if r:find('"k":"error"',1,true)then print(r)end end`

**Then one evening of normal trading** with the addon and the rest of the checks C6, C8, C9, C11 and
C12 of FACTS.md section 5. A letter that was taken is gone, so the user first writes down at least
ten of them (sales, purchases, returned auctions): item, units, gold. A sale letter comes about an
hour after the sale, so they open the mailbox once more the next day and type /reload.

The saved file (`World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables/ForeverAHTrader.lua`)
goes two ways: onto the page Inventory, "Import", where the user compares the list with the notes
before anything is booked (a booking can be taken back there), and attached to the first message of
C2, because every session starts on a fresh machine.

## Session C2 — after the first evening (done 2026-12-29)

What it found and built: STATUS.md, hand-off note "2026-12-29, P18 session C2". `fah addon-check` on
the VPS settled A10. Left over: A17, because no auction of goods with bonus ids was in a snapshot, and
check C8 for "Copy for TSM" (hook `useTsmTrial`).

**Read.** STATUS.md, the hand-off notes of 2026-12-25 and of 2026-12-26 ("the first evening with
the addon"); spec 13 sections 1 to 5, 7, 9 and 11; spec 12 sections 3 to 8; FACTS.md section 4b
and checks C6 to C12.

1. The evening's file through `fah addon-check --file` and through the import on a local stack,
   beside the user's notes. It stays in `data/`, which git ignores, and is never committed: the
   repository is public.
2. The `ASSUMED` rows of FACTS.md that it settles. If one is wrong: STATUS.md first, then the user
   (CLAUDE.md), then the correction. A1 to A29 name what depends on each. The recorder writes down;
   the import decides: most corrections need no new version of the addon.
   A10 and A17 need the API's side: once the file is uploaded, the user runs `docker compose -f
   deploy/docker-compose.yml exec worker fah addon-check` on the VPS and sends what it prints. It
   looks the auctions of the evening up in the archive (item, bonus ids, units, price), and compares
   the deposits with the formula and the gold of every visit with the records.
3. Its cases become fixtures with invented names and GUIDs. `tests/addon/test_privacy.py` unpacks
   every one of them and fails on a name that is not on its list.
4. Every question the page asked: could the records have answered it? Then the rule is missing.
5. If the evening is right: the addon for every user. `useAddonTrial`
   (`frontend/src/lib/queries.ts`) and its conditions go, with the texts that say "in trial"
   (`grep -rin "in trial" frontend/src/help`) and their sentences in specs 09, 12 and 13; an entry
   in `whats-new.md`.
6. Deploy.

Done when: the list of the evening agrees with the letters the user noted, item by item, in
proceeds and cuts; it goes through without a question that its records could have answered.

## Session D — what the records prove

**Before it** the user runs `fah addon-check` on the VPS and sends the output with "Continue phase
P18". Needs some weeks of records.

**Read.** Spec 13 sections 3.3 to 3.5 and 7; spec 12 sections 4 and 5; FACTS.md sections 4b and 5;
spec 04 (its head and section 4); spec 05 section 3; spec 07 section 1; spec 11 section 6.

0. From this output: A17 (the bonus ids of own auctions in the archive), left over from C2. It needs one
   piece of gear with a suffix that was still up at a snapshot.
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
