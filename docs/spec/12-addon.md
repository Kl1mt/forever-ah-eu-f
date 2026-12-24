# Spec 12 — In-game addon and trade import

The addon `ForeverAHTrader` writes down what the player does at the auction house, the
mailbox, the vendor and the profession window. The tool reads its file, proposes ledger
entries and books the ones the user confirms. What the game shows an addon is in
`FACTS.md` section 4b; its rows are quoted here as [A3].

**Status: draft of 2026-12-24, nothing is built.** The scope is to be agreed with the user
first (P18 task 1). The four open decisions D1 to D4 are in section 1; the text is written
for the recommended answers.

Code: `addon/ForeverAHTrader/` (Lua); `fah.addon` (pure functions: `chunks` reads the
upload, `interpret` turns records into proposals, `fill` finds missing units, `tsm`; and
`store` for the database); `fah.api.addon`; page `/inventory/import`.

## 1. Scope

**Principles.**

1. *The addon records, the server interprets.* The addon stores what the game said, raw,
   with the time. Which house it was, which variant of an item, which posting a sale
   belongs to and what goods cost is decided on the server by pure functions with tests.
   A wrong rule can be corrected and run again over the same records.
2. *Nothing is booked without the user.* An upload stores records and shows proposals.
   Only "Book" writes to the ledger.
3. *Money comes from the letters.* They name exact totals. The live events add time, house
   and auction id. No purchase or sale is booked from both.
4. *No guesses.* What cannot be told apart is asked; what is unknown is left out and shown.

**The addon never** buys, bids, posts, cancels, searches, or takes or deletes letters. It
calls none of the seven functions in [A2] and only watches them. It never stores another
player's name or chat text, not in a test version either. It sends one request of its own:
the list of the player's own auctions, once per visit (section 2.4).

| In version 1 (D1) | Not in version 1 |
|---|---|
| Purchases, bids that won, postings, sales, expiries, cancellations | Trade window, cash on delivery, guild bank |
| Goods sold to a vendor (not grey), goods bought from a vendor | Grey goods |
| Crafts with their reagents | Known recipes, cooldowns, disenchanting |
| Stock (bags, bank, letters, running auctions) and gold per character | What was looted, gathered or given by quests |

**Open decisions.** The first answer is the recommended one.

| | Question | Answers |
|---|---|---|
| D1 | What does version 1 record? | the left column above; or auctions only |
| D2 | What do gathered and looted goods cost in the ledger? | 0, marked "no purchase known"; or the market price of that day |
| D3 | Import what TSM has recorded since launch, once? | only for the sales check; or into the ledger too; or not at all (section 10) |
| D4 | How do the other users get the addon? | a download inside the tool; or CurseForge (public, needs a licence and an icon file) |

## 2. The recorder

### 2.1 Rules for every handler

- Hooks only through `hooksecurefunc`, set while the file loads. No function, table or
  window of Blizzard or another addon is changed.
- Every handler runs in its own `pcall`. An error becomes an `error` record (at most 20 a
  session) and never stops another handler.
- A value for which `issecretvalue` is true counts as missing [A23].
- Functions and events are tested before use (`C_EventUtils.IsEventValid`), so a patch can
  switch off one recorder but not the addon.
- Every time is `GetServerTime()` (Unix seconds, UTC). Money is integer copper.

### 2.2 Records and their ids

A record is one flat JSON object: `n` (running number in the session, from 1), `t` (time),
`k` (kind) and the fields of section 2.3. A missing value is left out.

The saved file gets an id of eight letters and digits when it is first created (`db`, made
from the character's GUID, the time and `math.random`). A session starts whenever the addon
loads (login or /reload); its number is `max(server time, number of the last session + 1)`.
On the server a record's id is `db-session-n`.

| Last session in the file | Server time at load | Session |
|---|---|---|
| none | 1798398900 | 1798398900 |
| 1798398900 | 1798398900 | 1798398901 |
| 1798300000 (an older file was put back) | 1798400000 | 1798400000 |

So a file put back from a backup never uses an id twice.

A session has a header, sent with every part that holds records of it: `guid` and `name`
of the character, `faction`, `region`, `mode`, the flags `pvp`, `rp`, `hc` [A22],
`locale`, `build`, `addon` (version).

### 2.3 Kinds

`item` is the item id, `link` the item string without colour and name
(`item:9809::::::::29:1485::1:1:12728:1:28:4512:::::`).

| Kind | Written when | Fields |
|---|---|---|
| `open` | `AUCTION_HOUSE_SHOW` | `npc` (the auctioneer's number), `fac` (his faction as the game says it), `maps` (the player's map and up to three parents), `gold`, `probe` (deposit the game names for 1,000 Linen Cloth over 24 h) |
| `close` | `AUCTION_HOUSE_CLOSED` (it comes twice: the first) | |
| `buy` | hook `StartCommoditiesPurchase` | `item`, `qty` |
| `quote` | `COMMODITY_PRICE_UPDATED` | `unit`, `total` |
| `buy_yes` | hook `ConfirmCommoditiesPurchase` | `item`, `qty` |
| `buy_ok`, `buy_no` | `COMMODITY_PURCHASE_SUCCEEDED`; `COMMODITY_PURCHASE_FAILED`, `COMMODITY_PRICE_UNAVAILABLE` | |
| `bid` | hook `PlaceBid` | `id` (auction), `amount`; from `GetAuctionInfoByID`: `item`, `link`, `buyout` |
| `bid_ok` | `AUCTION_HOUSE_PURCHASE_COMPLETED`, id not 0 | `id` |
| `post` | hooks `PostItem`, `PostCommodity` | `com` (1 commodity), `item`, `link`, `name` (in the client's language), `qty`, `unit` (price of one), `bid`, `dur` (1 to 3), `dep` (the game's deposit: a commodity's whole post, else of **one** piece) |
| `post_ask` | `AUCTION_HOUSE_POST_WARNING` | |
| `post_yes` | hooks `ConfirmPostItem`, `ConfirmPostCommodity` | as `post` |
| `post_ok` | `AUCTION_HOUSE_AUCTION_CREATED` | `id`; from `GetAuctionInfoByID` when it answers: `item`, `link`, `unit` |
| `post_no` | `AUCTION_HOUSE_POST_ERROR`, `AUCTION_MULTISELL_FAILURE` | |
| `cancel` | hook `CancelAuction` | `id` |
| `gone` | `AUCTION_CANCELED`, id not 0 | `id` |
| `notice` | `AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION` | `what` (4 sold, 5 expired, others as they come), `id`. The text is not stored |
| `own` | section 2.4 | `id`, `sold` (0, 1), `item`, `link`, `qty`, `price` (as the game gives it [A9]), `left` (seconds), `same` |
| `letter` | section 2.5 | `type`, `what`, `name`, `count`, `bid`, `buyout`, `dep`, `cut`, `gold` (in the letter), `seen` (time of the list), `left` (days), `att` (list of `[item, link, qty]`), `part`, `like` |
| `shop` | a merchant opens (`PLAYER_INTERACTION_MANAGER_FRAME_SHOW`, type 5) | `npc`, `gold` |
| `shop_sell`, `shop_back` | a new or vanished last entry of the buyback list, not grey | `item`, `link`, `qty`, `price` (for all) |
| `shop_buy` | hook `BuyMerchantItem` | `item`, `link`, `qty` (units), `price` (for all) |
| `recipe` | first `TRADE_SKILL_CRAFT_BEGIN` of a recipe in the session | `spell`, `ability` (Blizzard's recipe id [A18]), `makes`, `need` (list of `[item, qty]` for one craft) |
| `cast` | `UNIT_SPELLCAST_SUCCEEDED` of the player with a spell that has a `recipe` record | `spell` |
| `made` | `TRADE_SKILL_ITEM_CRAFTED_RESULT` | `item`, `link`, `qty`, `op`, `back` (reagents returned) |
| `gold` | `PLAYER_MONEY` while the auction house, the mailbox or a merchant is open | `gold` |
| `end` | `PLAYER_LOGOUT` | |
| `error` | section 2.1 | `where`, `text` |

- **Finding the item of a post.** The hook runs after the call, and the bag slot is not
  always readable any more. In this order: the slot; the item last put into the sell
  window; `GetAuctionInfoByID` at `post_ok`; the `own` row with that id. A post is recorded
  even when none of them answers.
- **Not hooked:** `CancelCommoditiesPurchase`. The game calls it every time the purchase
  window closes, also after a success.
- **Grey goods** (quality 0) are not recorded. "Sell all junk" does not fill the buyback
  list, so nothing has to be filtered there.
- **Buyback list.** It is read when the merchant opens (that is the baseline), at
  `MERCHANT_UPDATE` and after `BAG_UPDATE_DELAYED`. It holds the last 12 sales. New sales
  are the smallest number `k` of entries at its end that explains both the list and the
  rise in gold since the last look:

  | Before | After | Rise in gold | New sales |
  |---|---|---|---|
  | A, B | A, B, C (30) | 30 | C |
  | 12 times A (25) | 12 times A (25) | 50 | A, A |
  | 12 times A (25) | 12 times A (25) | 0 | none |
  | A, B (40) | A | -40 | B was bought back |

### 2.4 Own auctions

Two seconds after the auction house opens the addon calls `QueryOwnedAuctions({})` once,
if `IsThrottledMessageSystemReady()` is true and no purchase waits for its answer. It tries
for 20 seconds, then it leaves it for this visit.

It reads the list at every `OWNED_AUCTIONS_UPDATED`, whoever asked, but only while the
window is open and `HasFullOwnedAuctionResults()` is true. A row is recorded when it is
new or its `sold`, `qty` or `price` has changed. Equal rows of one id are counted (`same` =
1, 2, ...): two sales of 5 units of one auction are two rows. The running auctions go into
the character's state (section 2.6).

### 2.5 Letters

**When.** At every `MAIL_INBOX_UPDATE`: at once, and again 0.5 and 1.5 seconds later. Also
one letter alone, right after a call that takes or deletes it (hooks on `TakeInboxMoney`,
`TakeInboxItem`, `AutoLootMailItem`, `DeleteInboxItem`). Other addons replace these four, so
the first way has to be enough. The addon never calls `GetInboxText` (it marks a letter as
read), `CheckInbox`, or anything that takes something.

**Which.** A letter that cannot be answered (`canReply` false) and has an invoice type or a
subject made from the client's own auction texts (`AUCTION_SOLD_MAIL_SUBJECT`,
`..._WON_...`, `..._EXPIRED_...`, `..._REMOVED_...`, `..._OUTBID_...`). `type` is the invoice
type; `what` is `sold`, `won`, `expired`, `cancelled` or `outbid`, taken from the subject.
The type is read first, because two subjects are equal in one language. Every other letter
is ignored.

**Complete.** The subject has loaded, an invoice has its item name, every attachment its
link. An incomplete letter waits for the next look. If it is taken before that, it is
recorded as it is, with `part = 1`.

**The same letter seen again.** The game gives letters no number, so the addon remembers
the letters it has recorded, per character.

- *Time of the list.* When more than half of the letters show the same subject and the same
  days left as at the last look, it is the same list and its time stays. Otherwise the list
  is new and gets the current time. (The days left stand still while the client keeps one
  list.)
- *End of life* = time of the list + days left x 86,400 seconds.
- *Content* = `type`, `what`, `name`, `count`, `bid`, `buyout`, `dep`, `cut`; without an
  invoice `what` and the subject. After a change of the client's language, name and subject
  are left out.
- *Pairing.* Each letter in the list is paired with a remembered one of the same content,
  the nearest end of life first, each used once: at most 120 seconds apart if the
  remembered letter was in the list at the last look, at most 10 seconds if it was not.
  A letter without a partner is a new record. If a remembered letter of the same content
  within 120 seconds was passed over, the new record names it in `like`.
- A remembered letter is forgotten two days after its end of life.

| Remembered, same content | In the list now | Result |
|---|---|---|
| none | 5 equal letters | 5 records |
| those 5, still there | the same 5, three minutes later | nothing new |
| one, still there, ends 12:00:10 | two: 12:00:11 and 12:00:50 | the first is known, the second is new |
| one, not there at the last look, ends 12:00:10 | one: 12:00:12 | known (it was hidden behind others) |
| one, not there at the last look, ends 12:00:10 | one: 12:00:50 | new, `like` = the first |

### 2.6 What a character holds

One state per character, replaced and not collected: `gold` (from `PLAYER_MONEY`), `bags`
(bags 0 to 5, after `BAG_UPDATE_DELAYED`), `bank` (tabs 6 to 14 while the bank is open),
`mail` (goods in the auction letters and their money together, from the last list) and
`auctions` (`[id, item, link, qty, price, left]`). Each part has its own time. Rows are
`[item, link, qty]`, equal ones added up; bound items are left out.

**Never read at `PLAYER_LOGOUT`:** bags and gold are empty then [A20]. What was seen last
in play is what is saved.

### 2.7 Saved file and export

`SavedVariables: ForeverAHTraderDB, ForeverAHTraderExport`. The first holds `db`, the last
session number, the open records (each already a JSON string), the finished parts, the
session headers, the states and the remembered letters. The second is one string.

- **Part** = `FAHT1!` + Base64 of zlib-compressed JSON. zlib, not raw Deflate, because it
  has a checksum: of 208 single-bit errors raw Deflate passed 149 as good, zlib none. The
  object: `f` (format, 1), `a` (addon version), `db`, `s` (headers of the sessions in this
  part, by number), `r` (records, each with its session `s`), `st` (states by GUID, only in
  the export), `lost` (records dropped so far).
- After 500 open records a part is finished and stored as one string (about 14 KB). The
  newest 100 parts are kept: 50,000 records, about 1.4 MB, some weeks of heavy trading.
  Older ones are dropped and counted in `lost`. Single strings also keep the file far below
  the limit of [A21].
- At `PLAYER_LOGOUT` the open records and the states are written as one more part into
  `ForeverAHTraderExport`. If a step fails, the open records stay as they are for the next
  session.
- The JSON writer is our own. Whole numbers are written with `%.0f` (`%d` fails above
  2,147,483,647 on Windows clients), `left` of a letter with five decimals.

### 2.8 The window

`/fah` (and the addon button at the minimap) opens a small window: version, number of
records since the last save, time of the last save, and

- **Save now**: reloads the interface, which writes the file. Only from the player's click.
- **Copy for the website**: a text box with the parts that were not copied yet and the
  current records. The player clicks into it and presses Ctrl+A and Ctrl+C. The addon does
  not set the keyboard focus itself (it crashed a client with a gamepad).
- a warning when records were dropped or errors were recorded.

Texts are English. The addon works in every client language: it reads meaning from
numbers and from the client's own text constants, never from words.

## 3. Reading the upload

The body is the saved file or the pasted text. The server looks for
`FAHT1!([A-Za-z0-9+/]+={0,2})` and reads each part by itself; it runs no Lua.

| Found | Answer |
|---|---|
| no part at all | 400 "no data of the addon found" |
| a damaged part | skipped; the page says how many |
| a part of a higher format than the server knows | 400 "this file comes from a newer version of the addon" |
| an older format | read; the reader keeps every old format |

Limits: 5,000,000 bytes; 400 parts; 2 MB per part and 40 MB together after unpacking
(unpacking stops there); 100,000 records; texts 300 characters; whole numbers from 0 to
10^15; times from 2026-11-04 to ten minutes from now; no NUL. A record that breaks a limit
or has an unknown kind is skipped and counted.

A record already stored is not stored again. If its content differs, the first version
stays and the page says so. Records older than 80 days are left out (section 11).

## 4. Whose, where, what

**Character and market.** The tool knows the EU houses of the Normal ruleset only.

| `region` | `pvp`, `rp`, `hc` | `mode` | Result |
|---|---|---|---|
| EU | all off | 15 | accepted |
| EU | not readable | 15 | accepted |
| EU | `pvp` on | 14 | refused: another ruleset |
| US | all off | 15 | refused: another region |
| EU | not readable | missing | the page asks once |

A character belongs to the first user who uploads it. For anybody else its records are left
out, with a line that says so. The home house comes from the faction: Alliance 111,
Horde 114.

**House of a visit.** The first rule that applies:

1. One of `maps` is 1434, 1446 or 1452: Blackwater, 117. No faction house stands there.
2. `npc` is in the list of known auctioneers [A16].
3. `fac` is `Alliance` (111) or `Horde` (114).
4. Otherwise unknown.

Later the archive can correct it: when an own auction id of the visit is found in another
house's snapshot with the same item and price, that house wins.

| `maps` | `npc` | `fac` | House |
|---|---|---|---|
| 1453, 1415 | 8670 | Alliance | 111 |
| 1434, 1415 | 15677 | missing | 117 |
| 1434, 1415 | 99999 | Alliance | 117 |
| 1454, 1414 | 99999 | Horde | 114 |
| 1455, 1415 | 99999 | missing | unknown |

**House of a sale without a known posting.** From the cut: 0 is unknown, up to a tenth of
the total is the home house, more is Blackwater. Totals of 100,000 with a cut of 5,000 and
15,000: home and Blackwater; a total of 6 with a cut of 0: unknown. Unknown is the home
house when the user has Blackwater switched off (`trade_blackwater`, spec 07 section 4),
otherwise the page asks.

**Item.** The item id is field 1 of the link, field 13 the number of bonus ids, which follow
from field 14. 3524 is dropped, the rest sorted and joined with "." is the `bonus_key`
(spec 03 section 1; `pipeline.normalize.bonus_key`). A commodity has "".

| Link | Item | `bonus_key` |
|---|---|---|
| `item:9809::::::::29:1485::1:1:12728:1:28:4512:::::` | 9809 | `12728` |
| `item:2589::::::::29:1485:::::::` | 2589 | "" |
| `item:9809::::::::29:1485::1:2:12735:3524::::` | 9809 | `12735` |
| `item:9809::::::::29:1485::1:2:12735:12001::::` | 9809 | `12001.12735` |

A pair (item, bonus key) the tool has never seen gets no new sku: only the collector
creates skus. The proposal waits and is tried again at the next visit of the page; a posted
item appears with the next snapshot.

A sale letter has only a name. It gets its item from the posting (section 5.4). Without one
the name is looked up in `item.name` and `item.name_i18n`, with the suffix names of
`bonus_suffix` in English; one hit with one sku is taken, anything else is asked.

## 5. From records to proposals

`interpret` takes all stored records of a user's included characters, the skus, the
existing trades and the decisions already made, and returns proposals. It has no memory of
its own. Records are read per character in the order `(session, n)`.

### 5.1 Purchases seen live

- `buy` opens an order. A `quote` belongs to the newest order. `buy_yes` confirms the
  newest order of the same item and quantity. `buy_ok` completes the oldest confirmed order
  without an end, `buy_no` ends it. A new `buy` drops an older order that was not confirmed.
- The price is the **total** of the order's last quote up to `buy_ok`. A quote may come
  after `buy_yes`.
- A `bid` whose amount is at least the buyout, with a later `bid_ok` of the same id, is a
  purchase of one unit for the amount. Every other bid counts only when its letter comes.
- A confirmed order without an answer after 30 seconds is not booked. Its letter may.

| Records | Purchase |
|---|---|
| `buy` 10, `quote` 959 / 9,590, `buy_yes` 10, `buy_ok` | 10 for 9,590 (unit price 959) |
| `buy` 10, `buy_yes` 10, `quote` 959 / 9,590, `buy_ok` | 10 for 9,590 |
| `buy` 10, `quote` 9,590, `buy` 5, `quote` 4,700, `buy_yes` 5, `buy_ok` | 5 for 4,700 |
| `buy` 20, `quote` 19,200, no `buy_yes` | none |
| `buy` 10, `quote` 9,590, `buy_yes` 10, `buy_no` | none |
| `bid` id 77 amount 12,000 buyout 12,000, `bid_ok` 77 | 1 for 12,000 |
| `bid` id 77 amount 5,000 buyout 12,000 | none |

Time = `buy_ok` or `bid_ok`. House = that of the visit.

### 5.2 Letters of purchases

A letter of type `buyer` names units (`count`) and total (`bid`); it was sent at its end of
life minus 30 days. Per character and item:

1. A purchase and one or more letters sent from one minute before to two minutes after it,
   whose units and totals add up to the purchase: confirmed, nothing else happens.
2. Purchases and letters left over within five minutes of each other: one purchase with the
   letters' units and total, at the first purchase's time. The letter is right.
3. A letter alone: a purchase from the letter, at its time. The house is that of the visit
   open at that minute, otherwise unknown (section 4). A bid that won comes this way.
4. A purchase alone is booked from the live event; it says "no letter seen yet".

A letter that arrives after its purchase was booked: equal numbers confirm it silently,
other numbers are proposed as a correction of that trade.

| Live | Letters of that minute | Booked |
|---|---|---|
| 480 for 48,000 | 320 for 32,000 and 160 for 16,000 | 480 for 48,000 |
| 10 for 9,590 | 10 for 9,600 | 10 for 9,600 |
| 10 for 9,590 and 5 for 4,700 | 10 for 9,590 and 5 for 4,700 | both |
| none | 1 for 5,000 (a bid that won) | 1 for 5,000 |

**Wrong text** [A15]: if a letter has goods inside and their name is not the name in its
text, the text is ignored. It books no purchase; the goods count as returned (section 5.5).

### 5.3 Postings

A `post` with its `post_ok` records gives the own auctions: id, item, units, price of one,
end (time + 2, 8 or 24 h), deposit, house of the visit.

- A commodity post gets one id, any other post up to `qty` ids with one unit each. A
  `post_ok` that names an item goes to the oldest post of that item still missing ids,
  otherwise to the oldest post missing ids. An `own` row that shows another item or price
  for the id corrects it.
- `post_ask` with `post_yes` is one post. Without `post_yes`, and for any post without a
  `post_ok` within 60 seconds, nothing was posted.
- Deposit paid: `dep` for a commodity; `dep` per auction for other goods.
- A posting is no ledger row. The goods stay in stock.

### 5.4 Sales

A letter of type `seller` gives one `sell` row: `count` units, total = `bid`, cut = `cut`,
time = the letter's arrival (end of life minus 30 days). Type `seller_temp_invoice` is not
paid out yet and is never booked.

The posting gives the sku and the house. Same character, same name, price of one =
`bid / count`, posted before the arrival and at most 31 days earlier, units left. Several
that fit are used oldest first, and a letter may take units from several. If those that fit
differ in house or sku, the page asks. Without any, section 4 decides from cut and name.

Letters are worked through in order of arrival; each takes its units from the auctions.

Worked example, faction house: 20 units posted at 2,000 each for 24 h, vendor price 75, so
the deposit is 900. A sale letter: 8 units, `bid` 16,000, `cut` 800, `dep` 360. Booked:
`sell` 8, total 16,000, cut 800. In the letter lie 16,000 + 360 - 800 = 15,560.

One row per letter, with the letter's cut: three sales of 33 copper cost 1 + 1 + 1 = 3, one
of 99 costs 4.

A record with `like` (section 2.5) is proposed with the question "Two equal sales within
two minutes. Count both?"; the answer "yes" is preselected.

### 5.5 Lost deposits

A letter `expired` or `cancelled` returns units: all slots of the item added up. It belongs
to the own auction of that item that ended within ten minutes of its arrival; a cancelled
one to the auction with a `cancel` and a `gone` record in the two minutes before; otherwise
to the oldest with that many units left. `lost = paid - share(paid, sold, posted)` with
`sold = posted - returned` (`ledger.core.share`, rounded half up).

| Paid | Posted | Returned | `deposit_lost` |
|---|---|---|---|
| 900 | 20 | 12 | 540 |
| 17 | 7 | 3 | 7 |
| 2,700 | 20 | 20 | 2,700 |
| unknown posting | | 5 | no row; listed as "deposit not known" |

One `deposit_lost` row: units returned, total = the loss, time = the arrival.

### 5.6 Crafts

One `cast` is one craft. Its product are the `made` records until the next `cast`, at most
three seconds later; if none came, the recipe's `makes`. Crafts of one recipe by one
character with less than ten minutes between them are one entry at the time of the last:
one `craft_in` row per reagent (`need` x crafts, less what came back) and one `craft_out`
row, tied by a `batch` (spec 09 section 3).

| Records | Entry |
|---|---|
| 4 `TRADE_SKILL_CRAFT_BEGIN`, 3 `cast`, `made` 2, 2, 2; `need` 5 leather | 3 crafts: 15 leather in, 6 out |
| 3 `cast`, no `made`, `makes` 1 | 3 crafts, 3 out |

A cast without a product (an enchantment on a worn item) is listed and not booked.

### 5.7 Vendor

- `shop_sell` gives a `vendor_sell` row with the gold really paid, never the price from the
  item data [A19]. Only units the ledger holds are booked, from the home house first: 10
  sold at 25 each with 6 held gives 6 for 150. Loot sold to a vendor is no trade.
- `shop_back` within the same visit cancels the newest equal `shop_sell`.
- `shop_buy` is booked only when a sale or a craft needs the units (section 5.8), so food
  and arrows do not fill the ledger.

### 5.8 Missing units

The ledger refuses a sale or a craft of units it does not hold (spec 09 section 3), and
gathered goods never had a purchase. `fill` walks through existing trades and accepted
proposals together, in time order. Before the first trade that lacks units it adds, one
second earlier and only for the units that are missing:

1. `move` from another house where the item is held, at cost;
2. `buy` rows from `shop_buy` records not used yet, at their own time and price;
3. for a craft, a reagent on the vendor list: `buy` at the list price (as the craft form
   does);
4. `adjust` for the rest: cost 0, note "no purchase known" (D2). It has no strategy, so the
   statistics of the strategies do not count it.

Worked example: 5 units held on Alliance (cost 500) and 4 on Blackwater (cost 360). A sale of
12 on Alliance for 2,400, cut 120. Added: `move` 4, `adjust` +3 at 0. Profit: 950 - 500 =
450, 760 - 360 = 400, 570 - 0 = 570.

Craft: 20 cloth needed, 12 held (cost 2,400): `adjust` +8 at 0; the product costs 2,400.

### 5.9 Trades logged by hand

A trade of the same side, house and sku that was not written by an import, within 24 hours,
is probably the same purchase or sale. The page proposes to take over the addon's numbers:
units, money and time of the hand row change, its id, plan link and note stay. The other
answers are "keep both" and "keep mine".

- One hand row may stand for several purchases: neighbouring ones in time whose units add up
  to it. Planned 10 at 1,000 each, bought 7 for 6,650 and 3 for 2,940: one row of 10 units,
  total 9,590, unit price 959, still linked to its plan.
- If units differ, only a single candidate is proposed; with several there is no proposal.

### 5.10 Link to a plan

For a purchase without a link the page may suggest one: the newest opportunity of that
house and sku generated before the purchase, of the user's risk profile or without one, not
a craft, still active at that time, with a price of one unit at or under `max_buy_price`.
For a craft: the user's craft plan of that recipe. The user ticks it, it is never linked by
itself: the link feeds the score of the advice, and nothing records which plan a user
followed.

### 5.11 What is not booked

The page lists it with the reason: item not known yet, house not known, deposit not known,
not paid out yet, purchase without an answer, craft without a product.

## 6. Booking

A proposal has a `key` (kind and first record id), the ledger rows, the records it rests on
and, if needed, a question. `rev` is a hash of all proposals.

`POST /api/addon/book` sends the `rev` and one answer per proposal: `book`, `leave` (never
propose it again) or nothing (it stays). In one transaction under the ledger's lock
(`store.LEDGER_LOCK`): make the proposals again; if the `rev` differs, 409 "new data has
arrived, please look again"; fill missing units; `store.change`; link the rows to their
records; mark the records. If the ledger refuses, nothing is written and the reason is
shown.

```sql
-- the next free migration
addon_character(guid TEXT PRIMARY KEY, user_id INT, name TEXT, faction TEXT,
                house_id SMALLINT, include BOOL DEFAULT true, header JSONB,
                state JSONB, state_ts timestamptz)
addon_record(user_id INT, record_id TEXT, guid TEXT, ts timestamptz, kind TEXT,
             payload JSONB, decision TEXT NULL,     -- 'booked', 'left', NULL = open
             imported_at timestamptz, PRIMARY KEY (user_id, record_id))
addon_trade(trade_id BIGINT REFERENCES trade ON DELETE CASCADE, user_id INT,
            record_id TEXT, PRIMARY KEY (trade_id, record_id))
```

Rows of the addon have `source = 'addon'`. Deleting a user deletes all three.

| What happens | Result |
|---|---|
| the same file twice | 0 new records, the same proposals |
| book, then the same file again | nothing is proposed |
| two uploads of one file at the same moment | every record once |
| the user deletes an imported trade, uploads again | it is not proposed again |
| the user edits an imported trade, uploads again | the edit stays |
| two computers saw the same two equal sale letters | 2 sales, not 4 |
| the second computer saw three of them | 3 sales |

For the last two rows: letters from different files (`db`) of one character with the same
content are paired one to one when their ends of life are at most 120 seconds apart. Within
one file the addon has already done that.

## 7. Stock and gold

**Stock.** For every sku with an open position: units in the ledger over all houses against
units in the game over all included characters (bags, bank, letters, running auctions). The
houses are taken together, because bags belong to a character and not to a house. Each
character's time is shown. An item with open proposals shows no difference.

Example: ledger 30 on Alliance and 10 on Blackwater; game 12 in the bags, 5 in the bank, 10
in auctions: 13 too many in the ledger. "Book out" writes `adjust` -13, home house first; the
cost becomes a loss ("used or gone"). If the game has more, "Add" writes `adjust` with a cost
the user types, 0 by default.

**Gold.** Proposed wallet entry = gold of all included characters + the money in their
auction letters, because a sale counts from its letter on. 120 g and 35 g with 8 g in
letters: 163 g. Deposits of running auctions are not in it.

## 8. API and page

All endpoints need the login; the admin's view of another user (`?user=`) shows nothing of
this section.

| Endpoint | Purpose |
|---|---|
| `POST /api/addon/upload` | body: file or text; stores records and states; answers counts (new, known, changed, skipped, too old, damaged parts), characters, versions |
| `GET /api/addon/inbox` | `rev`, characters, proposals, not booked, stock, gold |
| `POST /api/addon/book` | section 6; also the chosen stock and gold rows |
| `PUT /api/addon/characters/{guid}` | include it or not; answer the ruleset question |
| `DELETE /api/addon/data` | delete all records and characters of the user; trades stay |
| `GET /api/addon/download` | the zip (section 12) |
| `POST /api/addon/tsm` | section 10 |

**Page** `/inventory/import`, opened by "Import" on the Inventory page, with the tabs "Addon"
and "CSV file" (the import that exists). The Addon tab, from top to bottom: how to get the
addon (closed once data has arrived), drop a file or paste a text, characters, proposals in
groups (questions first, then purchases, sales, crafts, vendor, lost deposits) with a tick
each, stock, gold, not booked. The button names what it does: "Book 42 entries". One request
books everything, because writes are limited to 60 a minute.

Help: a new article `addon`, `inventory` changed, `whats-new` entry.

## 9. Other uses of the records

**Sales check (spec 11 section 6).** Today it takes the day before a sale was logged. With
the addon:

- the time of a sale is the `notice`, else the `own` row (`t + left` - 1 hour), else the
  letter's arrival; the window is the interval between the snapshots around it, with one
  more on each side; from a letter alone three hours before it;
- one query for all sales instead of one per sale, because an import can bring hundreds;
- **auction by auction** [A10]: an own auction is followed by its id through the archive of
  normalized snapshots, and the class the lifecycle gives it (spec 04 section 4) is
  compared with the letters. Table: sold, expired, cancelled against `sold_certain`,
  `sold_likely`, `ambiguous`, `expired`, `cancelled`, "never in a snapshot". Shares from 30
  auctions on. "Never in a snapshot" is an answer, not a miss: goods that sell within the
  hour. The archive keeps 30 days, so the comparison is stored when it is made.

**Deposits (spec 05 section 3).** Gold that left the purse around a post (`gold` records)
against the formula, per duration and house. For goods that do not stack the deposit of `n`
auctions is `n x deposit(1)` [A6]; spec 05 and its users get that rule once our own posts
confirm it.

**Time to act (`STALE_FILL`, spec 07).** The time from the snapshot a purchase was based on
to the purchase itself. How much of the offer was gone by then comes from the backtest.

**Report.** `fah addon-check [--user]` prints counts without items or names: purchases seen
live against letters, posts with and without an id, ids found in the archive, houses by
which rule, deposits against the formula, sessions with and without `end`. It settles the
`ASSUMED` rows of FACTS.md section 4b.

## 10. TSM history (D3)

TSM has kept sales and purchases since launch [A24]. The user chooses their
`TradeSkillMaster.lua`; the page reads it in the browser and sends only the lines of
`csvSales` and `csvBuys` without the column of the other player. Only `source` = `Auction`,
from 2026-11-04 to the first session of the addon.

**Only for the sales check (recommended).** The sales are stored as records of the kind
`tsm`, not as trades. The check then has real sales from 2026-12-15 on, when our snapshots
begin. The price before the cut is reconstructed for the home house: total =
`break_even(net, 500)` (spec 05 section 2), cut = total - net.

| TSM: units, price each after the cut | Net | Total | Cut |
|---|---|---|---|
| 20 at 95 | 1,900 | 1,999 | 99 |
| 1 at 6,378 | 6,378 | 6,713 | 335 |
| 3 at 47 | 141 | 148 | 7 |

**Into the ledger too.** The same, booked as `buy` and `sell` with `source = 'tsm'`. TSM
records no crafts: crafted goods would show the whole price as profit, and the reagents would
stay in stock until they are booked out. Sales on Blackwater cannot be told apart.

## 11. Privacy, limits, keeping

- No other player's name anywhere. A test unpacks every fixture and fails on names, GUIDs or
  account folders that are not on the list of invented ones: the repository is public.
- The admin sees another user's ledger as before, not the records.
- Records are kept 90 days, then deleted by the daily maintenance. Uploads skip records
  older than 80 days, so a deleted record cannot come back. The trades stay.
- Tables per user, so `db/backup.py` (`KEY_TABLES`), spec 02 sections 5 and 7 and the
  marker row of `tests/test_devdata.py` change with the migration.

## 12. Distribution and versions

- `GET /api/addon/download` builds `ForeverAHTrader-<version>.zip` from
  `addon/ForeverAHTrader/`, which the backend image contains; one folder at the top. The
  page says where to unpack it (`World of Warcraft/_forever_/Interface/AddOns`) and that the
  game must be started again.
- Folder name `ForeverAHTrader` for good: it also names the saved file.
- `.toc`: `## Interface: 16001, 16002`, `## Version`, `## SavedVariables`. The version is in
  every part; the page says when the user's addon is older than the one offered.
- A new record kind or field does not change the format; the server skips what it does not
  know. `f` rises only when old readers would misread a part.

## 13. Tests

- The addon runs in `pytest`: Lua 5.1 through `lupa` (a development dependency, needs the
  user's agreement) and a small fake client that reads the `.toc`, loads the files in order,
  fires events, and writes and reads the saved file. It refuses what the game refuses: `%d`
  above 2^31, `io` and `os`, calls to the seven functions, empty bags and gold at logout.
- Every table of this spec is a test. One test runs a whole evening through addon, file,
  upload and booking, twice.
- `luacheck` in CI (Ubuntu package `lua-check`): no leaked global names.
- API names used by the addon are compared with a list taken from Blizzard's documentation.
- In the game: checks C6 to C11 (`FACTS.md` section 5).

## 14. Shopping list for TSM

The daily plan gets a button "Copy for TSM". The text goes into the search box of TSM's
Shopping tab: one entry per item to buy, joined with `;`, each `i:<item>/<limit>/x<units>`.
The limit is the plan's price for one unit in whole gold, silver and copper, without the
parts that are zero. It is a search and buys nothing.

| To buy | Text |
|---|---|
| 200 of item 2589 at or below 1,250 copper | `i:2589/12s50c/x200` |
| 100 of item 4306 at or below 12,000 | `i:4306/1g20s/x100` |
| 10 of item 2589 at or below 45 | `i:2589/45c/x10` |
| the first two together | `i:2589/12s50c/x200;i:4306/1g20s/x100` |

No space, no line break and no `;` at the end: one part TSM cannot read refuses the whole
text. Gear with a suffix is left out, and the button says how many were. An item the game
has not loaded yet is answered with "The specified item was not found"; searching again
helps.
