# Spec 12 — In-game addon

The addon `ForeverAHTrader` writes down what the player does at the auction house, the mailbox,
the merchant and the profession window. The tool reads its file and proposes ledger entries;
that half is spec 13. What the game shows an addon is in `FACTS.md` section 4b; its rows are
quoted as [A3].

**Status: draft of 2026-12-24, nothing is built.** It was checked against the evidence and with
prototypes. The user agrees the scope first (P18; decisions D1 to D4 in section 1). The text is
written for the recommended answers.

Code: `addon/ForeverAHTrader/` (Lua), tests in `backend/tests/addon/`.

## 1. Scope

**Principles.**

1. *The addon records, the server interprets.* The addon stores what the game said, raw, with
   the time. Which house it was, which variant of an item, which posting a sale belongs to and
   what goods cost is decided on the server by pure functions with tests. A wrong rule there can
   be corrected and run again over the same records. What the addon did not record is lost.
2. *Nothing is booked without the user.* An upload stores records and shows proposals. Only
   "Book" writes to the ledger.
3. *Money comes from the letters.* They name exact totals. The live events add time, house and
   auction id. No purchase or sale is booked from both.
4. *No guesses.* What cannot be told apart is asked; what is unknown is shown as unknown.

**The addon never** buys, bids, posts, cancels, searches, or takes or deletes letters. It calls
none of the seven functions in [A2] and only watches them. It never stores another player's name
or chat text, not in a test version either. It sends one request of its own: the list of the
player's own auctions, once per visit (section 5), as Blizzard's own window does.

**Why an own addon.** TSM and others record purchases and sales, but not the auction id, the
deposit and the duration together with the house, nor crafts with their reagents. These are what
the tool cannot know today.

**Blizzard's rules for addons:** free of charge, readable code, no advertising, no request for
money in the game, nothing that plays for the user (from excerpts of the policy; the page itself
could not be opened from here).

| In version 1 (D1) | Not in version 1 |
|---|---|
| Purchases, bids that won, postings, sales, expiries, cancellations | Trade window, cash on delivery, guild bank |
| Goods sold to a merchant and bought from one | Grey goods |
| Crafts with their reagents | Known recipes, cooldowns. Disenchanting: book the item out as "Lost", its dust comes in at cost 0; the total profit is right, the split is not |
| Stock (bags, bank, letters) and gold per character | What was looted, gathered or given by quests |
| Upload of the saved file | Copying a text out of the game; a program that uploads by itself |

**Decisions of the user.** The first answer is the recommended one.

| | Question | Answers |
|---|---|---|
| D1 | What does the addon write down in version 1? | the left column above; or only auction house and letters (crafted goods then show their whole price as profit) |
| D2 | What do goods cost that were gathered, looted or owned before the addon? | 0, unless the user types a cost when the page asks; or the market price of that day (they then use up the budget) |
| D3 | The purchases and sales TSM has recorded since launch? | not in version 1 (possible until about mid-February); or only to check the sales estimate; or into the ledger too (spec 13 section 8) |
| D4 | Lua for the addon, and `lupa` and `luacheck` for its tests (never on the server)? | yes; or the addon is tested only in the game |

Set without a question, because it can change later without loss: the user uploads the file by
hand; the other users get the addon as a download inside the tool. CurseForge can follow: it is
public, updates the addon by itself and needs a licence for the repository.

## 2. Rules for every handler

- Hooks only through `hooksecurefunc`, set while the file loads. No function, table or window of
  Blizzard or another addon is changed.
- Every handler runs in its own `pcall`. An error becomes an `error` record (at most 20 a
  session) and never stops another handler.
- A value for which `issecretvalue` is true counts as missing [A23].
- Functions and events are tested before use (`C_EventUtils.IsEventValid`), so a patch can
  switch off one recorder but not the addon.
- Every time is `GetServerTime()` (Unix seconds, UTC). Money is integer copper.
- **Visits.** A visit to the auction house (interaction type 21), a merchant (5), a bank (8, 67
  or 68) or the mailbox (17) begins with `PLAYER_INTERACTION_MANAGER_FRAME_SHOW` of that type or
  with the window's own event (`AUCTION_HOUSE_SHOW`, `MERCHANT_SHOW`, `BANKFRAME_OPENED`,
  `MAIL_SHOW`), whichever comes first, and ends with the first of their counterparts.
  `PLAYER_LEAVING_WORLD` ends all visits. Two ways, because one addon waited for `MAIL_SHOW` and
  never saw it.

## 3. Records and sessions

A record is one flat JSON object: `n` (running number in the session, from 1), `t` (time), `k`
(kind) and the fields of section 4. A missing value is left out.

The saved file gets an id of eight letters and digits when it is first created (`db`, made from
the character's GUID, the time and `math.random`). A session starts whenever the addon loads
(login or /reload); its number is `max(server time, number of the last session + 1)`. On the
server a record's id is `db-session-n`.

| Last session in the file | Server time at load | Session |
|---|---|---|
| none | 1798398900 | 1798398900 |
| 1798398900 | 1798398900 | 1798398901 |
| 1798300000 (an older file was put back) | 1798400000 | 1798400000 |

So a file put back from a backup never uses an id twice.

A session has a header, sent with every part that holds records of it: `guid` and `name` of the
character, `faction`, `region`, `mode`, the flags `pvp`, `rp`, `hc` [A22], `locale`, `build`,
`addon` (version), and `prev` and `prev_n`: the number of the session before in this file and of
its last record, as the file knew them when it loaded.

## 4. Kinds

`item` is the item id, `link` the item string without colour and name
(`item:9809::::::::29:1485::1:1:12728:1:28:4512:::::`). `name` is the text between the brackets
of the link: in the client's language and with the suffix, like the name in a sale letter;
without a link it is `C_Item.GetItemNameByID`.

| Kind | Written when | Fields |
|---|---|---|
| `open` | the auction house opens; again half a second later if something was missing | `npc` (the auctioneer's number), `fac` (his faction as the game says it), `maps` (the player's map and up to three parents), `gold`, `probe` (deposits the game names for 1,000 Linen Cloth over 2, 8 and 24 h) |
| `close` | the visit ends | |
| `buy` | hook `StartCommoditiesPurchase` | `item`, `qty` |
| `quote` | `COMMODITY_PRICE_UPDATED`, unless equal to the one before | `unit`, `total` |
| `quote_no` | `COMMODITY_PRICE_UNAVAILABLE` | |
| `buy_yes` | hook `ConfirmCommoditiesPurchase` | `item`, `qty` |
| `buy_ok`, `buy_no` | `COMMODITY_PURCHASE_SUCCEEDED`, `COMMODITY_PURCHASE_FAILED` | |
| `bid` | hook `PlaceBid` | `id` (auction), `amount`; from `GetAuctionInfoByID`: `item`, `link`, `name`, `buyout` |
| `bid_ok` | `AUCTION_HOUSE_PURCHASE_COMPLETED`, id not 0 | `id` |
| `post` | hooks `PostItem`, `PostCommodity` | `com` (1 commodity), `item`, `link`, `name`, `qty`, `unit` (price of one), `bid`, `dur` (1 to 3), `dep` (the game's deposit: a commodity's whole post, else of **one** piece) |
| `post_ask` | `AUCTION_HOUSE_POST_WARNING` | |
| `post_yes` | hooks `ConfirmPostItem`, `ConfirmPostCommodity` | as `post` |
| `post_ok` | `AUCTION_HOUSE_AUCTION_CREATED` | `id`; from `GetAuctionInfoByID` when it answers: `item`, `link`, `name`, `unit` |
| `post_no` | `AUCTION_HOUSE_POST_ERROR`, `AUCTION_MULTISELL_FAILURE` | |
| `cancel` | hook `CancelAuction` | `id` |
| `gone` | `AUCTION_CANCELED`, id not 0 | `id` |
| `notice` | `AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION` | `what` (4 sold, 5 expired, others as they come), `id`. The text is not stored |
| `own` | section 5 | `id`, `sold` (0, 1), `item`, `link`, `name`, `qty`, `price` (as the game gives it [A9]), `left` (seconds) |
| `gold` | `PLAYER_MONEY` while the auction house is open | `gold` |
| `letter` | section 6 | `type`, `what`, `from`, `name`, `count`, `bid`, `buyout`, `dep`, `cut`, `gold`, `seen`, `left`, `att`, `part` |
| `taken` | section 6 | `of` (session and number of the letter's record) |
| `shop` | section 7, at the end of a visit to a merchant | `from` (time it began), `npc`, `rows`, `rise`, `fall` |
| `recipe` | first `TRADE_SKILL_CRAFT_BEGIN` of a recipe in the session | `spell`, `ability` (`skillLineAbilityID` [A18]), `item` (the product, `outputItemID` of the schematic; missing for enchantments), `makes` (`quantityMin`), `need` (list of `[item, qty]` for one craft) |
| `cast` | `UNIT_SPELLCAST_SUCCEEDED` of the player with a spell that has a `recipe` record | `spell` |
| `made` | `TRADE_SKILL_ITEM_CRAFTED_RESULT` | `item`, `link`, `qty`, `op`, `back` (reagents returned) |
| `end` | `PLAYER_LOGOUT` | |
| `error` | section 2 | `where`, `text` |

- **Finding the item of a post.** The hook runs after the call, and the bag slot is not always
  readable any more. In this order: the slot; what the sell window asked the deposit for last
  (hooks on `C_AuctionHouse.CalculateItemDeposit` for the same bag and slot, and on
  `CalculateCommodityDeposit`; our own calls do not count); `GetAuctionInfoByID` at `post_ok`;
  the `own` row with that id. A post is recorded even when none of them answers. With an empty
  slot `dep` of a commodity is asked with the item id; for other goods it is what the slot gave
  when the window asked, else missing.
- **Not hooked:** `CancelCommoditiesPurchase`. The game calls it every time the purchase window
  closes, also after a success.

## 5. Own auctions

From two seconds after the opening on, the addon calls `QueryOwnedAuctions({})` once per visit,
at the first moment when no `OWNED_AUCTIONS_UPDATED` has come in this visit yet,
`IsThrottledMessageSystemReady()` is true, nobody has sent a message for two seconds
(`AUCTION_HOUSE_THROTTLED_MESSAGE_SENT`) and no purchase waits for its answer.

It reads the list at every `OWNED_AUCTIONS_UPDATED`, whoever asked, but only while the window is
open. The list may still be loading: a missing row never means anything. While a row has no name
yet, the addon looks again every half second, at most ten times.

A row is recorded unless the character's remembered rows have it: the same id, `sold`, `qty` and
`price`, for a sold row also the same time of its letter (`t` + `left`, within 60 seconds). Each
remembered row counts once per look, so two sales of 5 units of one auction are two rows.
Remembered rows are saved per character and forgotten two days after they were recorded.

| Remembered | In the list now | Recorded |
|---|---|---|
| none | id 7, 20 units, running | 1 row |
| id 7, 20 units, running | id 7, 20 units, running | nothing |
| id 7, 20 units, running | id 7, 15 units, running; id 7, 5 units, sold, letter 20:00 | both |
| id 7, 5 units, sold, letter 20:00 | twice id 7, 5 units, sold, letter 20:00 | 1 row |
| id 7, 5 units, sold, letter 20:00 | id 7, 5 units, sold, letter 21:30 | 1 row |

## 6. Letters

**When.** At every `MAIL_INBOX_UPDATE`: at once, and once more a second later (one such timer at
a time); while a letter is incomplete, again every second, at most ten times. The calls that
take a letter are not hooked: other addons replace them, and the looks are enough. The addon
never calls `GetInboxText` (it marks a letter as read), `CheckInbox`, or anything that takes
something.

**Which.** Every letter with an invoice type. Without one: a letter that cannot be answered
(`canReply` false), asks for no payment (`CODAmount` 0) and has a subject made from the client's
own auction texts (`AUCTION_SOLD_MAIL_SUBJECT`, `..._WON_...`, `..._EXPIRED_...`,
`..._REMOVED_...`, `..._OUTBID_...`). Every other letter is ignored; its goods only count in
section 8.

**Fields.** `type` is the invoice type; `what` is `sold`, `won`, `expired`, `cancelled` or
`outbid`, taken from the subject (the type is read first, because two subjects are equal in one
language). `from` is the sender: an auction house, never a player [A12]. `name` is the item name
of the invoice, or what the subject has in place of `%s`. `gold` is what lies in the letter,
`seen` the time of the list, `left` the days left, `att` the list of `[item, link, qty, name]`.

**Complete.** The subject has loaded, an invoice has its item name, every attachment its link
with a name in the brackets. An incomplete letter waits for the next look. If it is taken before
that, it is recorded as it is, with `part` = 1.

**The same letter seen again.** The game gives letters no number, so the addon remembers the
letters it has recorded, per character.

- *Time of the list.* When more than half of the letters listed now show the same days left as
  at the last look, it is the same list and its time stays. Otherwise the list is new and gets
  the current time. (One source saw the days left stand still while the client keeps a list,
  another saw them count down; the rule is right in both cases.) The days left of the last look
  and the time of its list are saved per character, because the game may keep its list over a
  /reload. An empty list counts only when this visit has already shown letters (then all of them
  were taken); otherwise the list has not come yet and nothing changes.
- *End of life* = time of the list + days left x 86,400 seconds.
- *Content* = `type`, `what`, `name`, `count`, `bid`, `buyout`, `dep`, `cut`; without an invoice
  `what` and the subject. After a change of the client's language, name and subject are left
  out.
- *Pairing*, among the letters of one content. First the letters this same list has shown
  before: their end of life is the same number. Then the others and the remembered letters of
  earlier lists, both in the order of their end of life, each with the next free one at most 10
  seconds away. A paired letter takes over the new end of life. A letter without a partner is a
  new record.
- *Taken.* A remembered letter that this same list has shown and shows no more was taken or
  deleted. It is forgotten at once, so it can never stand for a later equal letter, and a record
  `taken` names it. While an incomplete letter in the list ends within 10 seconds of it, it
  stays: it may be that letter, because after a /reload the game may load the texts again. A
  letter missing from a **new** list stays remembered: it may be hidden behind newer ones [A25].
- A remembered letter is forgotten two days after its end of life.

| Remembered, same content | In the list now | Result |
|---|---|---|
| none | 5 equal letters | 5 records |
| those 5, still there | the same 5, three minutes later | nothing new |
| one, still in the box, ends 12:00:10 | a new list with two: 12:00:11 and 12:00:50 | the first is known, the second is new |
| one, hidden behind newer letters, ends 12:00:10 | a new list with one: 12:00:12 | known |
| one, taken out of the last list, ended 12:00:10 | a new list with one: 12:00:12 | new |

## 7. Merchant

A visit is one record, `shop`. The addon compares the bags; it hooks nothing and does not follow
single clicks. So goods bought back, refused purchases and sales by other addons need no rule:
the bags are right.

- **At the opening** it counts bags 0 to 5 before it does anything else (goods that are not
  bound and not grey).
- **At every** `BAG_UPDATE_DELAYED` and `MERCHANT_UPDATE` of the visit it counts again and reads
  the merchant's goods and the buyback list (its prices are kept until the visit ends, also when
  the entry has left the list). A buyback entry without a link or with price 0 has not loaded
  yet and is skipped [A26].
- **One second after the closing**, or when another visit begins or the world is left before
  that, it counts for the last time and writes the record, if any number changed during the
  visit.

`rows` has one `[item, link, units, sell, price, pack]` for every item whose number changed
during the visit, also when it is the same again at the end. `units` = after less before. `sell`
is the price of one in the buyback list (price divided by quantity), `price` and `pack` are the
merchant's price for one pack and its size, if he sells it for gold alone; what was not seen is
0. `rise` and `fall` are the sums of all gains and all losses of gold in the visit.

| Bags before | Bags after | Seen | Row |
|---|---|---|---|
| 300 Wool Cloth | 0 | buyback list: 20 for 660 | -300, sell 33 |
| 5 thread | 10 (20 bought, 15 used in crafts) | merchant: 1 for 10 | +5, price 10, pack 1 |
| 3 potions | 2 (one drunk) | nothing | -1, sell 0 |
| 2 pearls | 5 (a clam opened) | nothing | +3, sell 0 |
| 1 sword (sold, then bought back) | 1 | buyback list: 1 for 5,000 | 0, sell 5,000 |

## 8. What a character holds

One state per character, replaced and not collected. Each part has its own time.

- `gold`: from `PLAYER_MONEY`, and once two seconds after `PLAYER_ENTERING_WORLD`.
- `bags`: bags 0 to 5, after `BAG_UPDATE_DELAYED`; `bank`: tabs 6 to 14 during a visit to the
  bank. Rows `[item, link, qty]`, equal ones added up; bound items are left out.
- `mail`, from the last list: the goods in **all** letters as `[item, link, qty]` (never sender,
  subject or text), the money of the auction letters together, and `more`, the number of letters
  that did not fit into the list.

**Never read at `PLAYER_LOGOUT`:** bags and gold can read empty then [A20]. What was seen last
in play is what is saved.

## 9. The saved file

`SavedVariables: ForeverAHTraderDB`, one file per game account. It holds `db`, the last session
number, the open records (each already a JSON string), the finished parts, `last`, and per
character the state and what the next look is compared with: the remembered letters and the last
look into the mailbox (section 6), the remembered own rows (section 5).

- **Part** = `FAHT1!` + Base64 of zlib-compressed JSON. zlib, not raw Deflate, because it has a
  checksum: of 344 single-bit errors in a small text raw Deflate accepted 274 with a wrong text,
  zlib none. The object: `f` (format, 1), `a` (addon version), `db`, `s` (headers of the
  sessions in this part, by number), `r` (records, each with its session `s`), `st` (states by
  GUID, only in `last`).
- After 500 open records a part is finished and stored as one string (about 12 KB), with the
  time of its first record next to it. The newest 300 parts are kept: 150,000 records, about 3.5
  MB. A heavy evening (300 purchases, 300 posts, 400 letters, 200 crafts) makes about 4,700
  records, so that is about 30 such evenings, and more than a year of ordinary ones. Older parts
  are dropped. Single strings also keep the file far below the limit of [A21].
- **At `PLAYER_LOGOUT`**, after the `end` record, the open records and the states are also
  written as one part into `last`, in place of the one from the last logout. That part is a
  copy: the open records stay until 500 of them have become a finished part, so nothing is lost
  when an upload is left out. The server knows records it already has by their id. If a step
  fails, `last` stays as it was.
- The JSON writer is our own. Whole numbers are written with `%.0f` (`%d` fails above
  2,147,483,647 on Windows clients), `left` of a letter with five decimals.

## 10. In the game

`/fah` prints to the chat, for the player alone: the version; today's counts ('8 purchases, 12
sale letters, 15 posts, 3 crafts'); the last five entries ('22:04 bought 20 Silk Cloth for 1g
92s'), so that the player sees whether trades made with TSM are caught; the time of the oldest
record in the file; a warning when errors were recorded; and 'Type /reload or log out, then
upload the file in the tool.' There is no window, no button and no message without `/fah`.

Texts are English. The addon works in every client language: it reads meaning from numbers and
from the client's own text constants, never from words.

## 11. Distribution and versions

- `GET /api/addon/download` (login needed) builds `ForeverAHTrader-<version>.zip` from
  `addon/ForeverAHTrader/`: one folder at the top. The backend image contains the folder (`COPY
  addon /app/addon` in the last stage of `deploy/Dockerfile.backend`; a setting names the path,
  by default the repository's `addon/`).
- Until the import page exists only the admin sees the button "Get the addon" on the Inventory
  page (`<a href="/api/addon/download" download>`, like the CSV export; a link inside a help
  article would go to the router).
- The help article `addon` says where to unpack it (`World of
  Warcraft/_forever_/Interface/AddOns`), that the game must be started again, and where the
  saved file lies [A21].
- Folder name `ForeverAHTrader` for good: it also names the saved file.
- `.toc`: `## Interface: 16001, 16002`, `## Title`, `## Notes`, `## Version`, `##
  SavedVariables: ForeverAHTraderDB`. The version is in every part; the page says when the
  user's addon is older than the one offered.
- A new record kind or field does not change the format; the server skips what it does not know.
  `f` rises only when old readers would misread a part.

## 12. Tests

- The addon runs in `pytest`: Lua 5.1 through `lupa` (a development dependency, D4) and a small
  fake client that reads the `.toc`, loads the files in order, fires events, and writes and
  reads the saved file. It refuses what the game refuses: `%d` above 2^31, `io` and `os`, calls
  to the seven functions; and it empties bags and gold at logout.
- Every table of this spec is a test. Further tests: five sessions of 120 records and one upload
  after the last give 600 records; no name of another player ever reaches the file, with letters
  from players, chat and a hidden GUID in play.
- **Simulated mailbox** with random timing: lists renewed by the server, more letters than the
  list shows, letters taken by an "open all" addon, equal letters, late invoices, /reload, a
  change of language. In 8,000 letters at most 0.1% are lost and 0.3% recorded twice. (The
  prototype of 2026-12-24 lost 9 and doubled 11 of 98,097.)
- `luacheck` in CI (Ubuntu package `lua-check`): no leaked global names.
- API names used by the addon are compared with a list taken from Blizzard's documentation.
- In the game: checks C6 to C13 (`FACTS.md` section 5).
