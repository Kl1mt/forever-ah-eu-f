# Spec 12 — In-game addon

The addon `ForeverAHTrader` writes down what the player does at the auction house, the mailbox,
the merchant and the profession window. The tool reads its file and proposes ledger entries;
that half is spec 13. What the game shows an addon is in `FACTS.md` section 4b; its rows are
quoted as [A3].

**Status:** agreed with the user on 2026-12-24 (STATUS.md, "User answers"). Built so far:
sections 2 to 11 (sessions A1 and A2 of P18), without the note about an older addon in section
11, which belongs to the import page. Nothing of it has run in the game yet.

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

| In version 1 | Not in version 1 |
|---|---|
| Purchases, bids that won, postings, sales, expiries, cancellations | Trade window, cash on delivery, guild bank |
| Goods sold to a merchant and bought from one | Grey goods |
| Crafts with their reagents | Known recipes, cooldowns. Disenchanting: book the item out as "Lost", its dust comes in at cost 0; the total profit is right, the split is not |
| Stock (bags, bank, letters) and gold per character | What was looted, gathered or given by quests |
| Upload of the saved file | Copying a text out of the game; a program that uploads by itself |

**Agreed with the user** (2026-12-24):

- The addon writes down everything in the left column.
- Goods that were gathered, looted or owned before the addon cost 0, or what the user types when
  the page asks. (The market price of that day was the other choice; they would then use up the
  budget.)
- What TSM has recorded since launch is not read in (spec 13 section 8; possible until about
  mid-February).
- Lua for the addon; `lupa` and `luacheck` for its tests only, never on the server.
- The user uploads the file by hand. The other users get the addon as a download inside the
  tool. CurseForge can follow: it is public, updates the addon by itself and needs a licence for
  the repository.

## 2. Rules for every handler

- Hooks only through `hooksecurefunc`, set while the file loads. No function, table or window of
  Blizzard or another addon is changed.
- Every handler runs in its own `pcall`. An error becomes an `error` record (its text cut to 200
  characters, with `?` for all that is not plain ASCII, at most 20 a session) and never stops
  another handler. Nothing is recorded before `PLAYER_LOGIN`.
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
(kind) and the fields of section 4. A missing value is left out; inside a list it is `null`, so
that the places stay.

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
character (characters of this game have a surname too: "First Last"), `faction` (the English word),
`region` (`GetCurrentRegionName()`: "EU"), `mode`, the flags `pvp`, `rp`, `hc` (1 on, 0 off, left
out when this client does not tell) [A22], `locale`, `build`, `addon` (version), and `prev` and
`prev_n`: the number of the session before in this file and of its last record, as the file knew
them when it loaded. Each field is asked on its own: a function that a patch has dropped costs its
field, not the session. Only without `guid` nothing is recorded: nobody could say whose it is.

## 4. Kinds

`item` is the item id, `link` the item string without colour and name
(`item:9809::::::::29:1485::1:1:12728:1:28:4512:::::`). In today's game the link of crafted goods
also holds the id of the character who made them (`Player-...`); whether it does so here is not
known. If it does, the id is taken out, here and in section 8. `name` is the text between the
brackets of the link: in the client's language and with the suffix, like the name in a sale letter;
without a link, or while its brackets are still empty, it is `C_Item.GetItemNameByID`, which has no
suffix.

| Kind | Written when | Fields |
|---|---|---|
| `open` | the auction house opens; again half a second later if the map or a deposit was missing | `npc` (the auctioneer's number; may be hidden from addons for good [A23]), `fac` (its faction as the game says it), `maps` (the player's map and up to three parents), `gold`, `probe` (deposits the game names for 1,000 Linen Cloth over 2, 8 and 24 h) |
| `close` | the visit ends | |
| `buy` | hook `StartCommoditiesPurchase` | `item`, `qty` |
| `quote` | `COMMODITY_PRICE_UPDATED`, unless equal to the one before in the same purchase | `unit`, `total` |
| `quote_no` | `COMMODITY_PRICE_UNAVAILABLE` | |
| `buy_yes` | hook `ConfirmCommoditiesPurchase` | `item`, `qty` |
| `buy_ok`, `buy_no` | `COMMODITY_PURCHASE_SUCCEEDED`, `COMMODITY_PURCHASE_FAILED` | |
| `bid` | hook `PlaceBid` | `id` (auction), `amount`; from `GetAuctionInfoByID`: `item`, `link`, `name`, `buyout` |
| `bid_ok` | `AUCTION_HOUSE_PURCHASE_COMPLETED`, id not 0 | `id` |
| `post` | hooks `PostItem`, `PostCommodity` | `com` (1 for a commodity, missing for other goods), `item`, `link`, `name`, `qty`, `unit` (price of one), `bid`, `dur` (1 to 3), `dep` (the game's deposit: a commodity's whole post, else of **one** piece) |
| `post_ask` | `AUCTION_HOUSE_POST_WARNING` | |
| `post_yes` | hooks `ConfirmPostItem`, `ConfirmPostCommodity` | as `post` |
| `post_ok` | `AUCTION_HOUSE_AUCTION_CREATED` | `id`; from `GetAuctionInfoByID` when it answers: `item`, `link`, `name`, `unit` |
| `post_no` | `AUCTION_HOUSE_POST_ERROR`, `AUCTION_MULTISELL_FAILURE` | |
| `refused` | `AUCTION_HOUSE_SHOW_ERROR` | `code` (`Enum.AuctionHouseError`, 10 = internal error). Most refused posts end so, but the event also comes for bids, purchases and searches |
| `cancel` | hook `CancelAuction` | `id`, `cost` (the gold the game takes for it, `GetCancelCost` [A29]) |
| `gone` | `AUCTION_CANCELED`, id not 0 | `id` |
| `notice` | `AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION` | `what` (4 sold, 5 expired, others as they come), `id` (if the game names it). The text is not stored |
| `own` | section 5 | `id`, `sold` (0, 1), `item`, `link`, `name`, `qty`, `price` (the buyout as the game gives it [A9]; missing for an auction with a bid only), `bid` (as the game gives it; it can rise), `left` (seconds) |
| `gold` | `PLAYER_MONEY` while the auction house is open, unless the gold is hidden | `gold` |
| `letter` | section 6 | `type`, `what`, `from`, `name`, `count`, `bid`, `buyout`, `dep`, `cut`, `gold`, `seen`, `left`, `att`, `part` |
| `taken` | section 6 | `of` (`session-n` of the letter's record) |
| `shop` | section 7, at the end of a visit to a merchant | `from` (time it began), `after` (number of the last record before it), `npc`, `rows`, `rise`, `fall` |
| `recipe` | first `TRADE_SKILL_CRAFT_BEGIN` of a recipe in the session | `spell`, `ability` (`skillLineAbilityID` [A18]), `item` (the product, `outputItemID` of the schematic; missing for enchantments), `makes` (`quantityMin`, unless it is 0), `need` (list of `[item, qty]` for one craft: the slots of `reagentSlotSchematics` whose `reagentType` is `Enum.CraftingReagentType.Basic`, from each `reagents[1].itemID` and `quantityRequired`; a currency and a quantity of 0 are left out) |
| `cast` | `UNIT_SPELLCAST_SUCCEEDED` of the player with a spell that has a `recipe` record, in this session or an earlier one: a craft can end after a /reload | `spell` |
| `made` | `TRADE_SKILL_ITEM_CRAFTED_RESULT` that names an item and units (the game fills in 0 where it has none) | `item`, `link`, `qty`, `op`, `back` (reagents returned, list of `[item, qty]`; missing when none came back), `ench` (1 for an enchantment: the item is the one that was enchanted, nothing new), `extra` (1 for the reward of a first craft, which comes beside the product); both are missing otherwise |
| `end` | `PLAYER_LOGOUT` | |
| `error` | section 2 | `where`, `text` |

- **Finding the item of a post.** The hook runs after the call, and the bag slot is not always
  readable any more. In this order: the slot; what the sell window asked the deposit for last (our
  own calls do not count), that is `C_AuctionHouse.CalculateItemDeposit` for the same bag and slot
  in this visit, or `CalculateCommodityDeposit` for the same duration and quantity less than a
  second before the post, because that question names no slot (Blizzard's window asks it again when
  the button is pressed); `GetAuctionInfoByID` at `post_ok`; the `own` row with that id. A post is
  recorded even when none of them answers. With an empty slot `dep` of a commodity is asked with
  the item id; for other goods it is what the game named for the posted duration when the window
  asked last (the addon then asks for all three), else missing.
- **A craft** is a `cast`, and `made` tells what came out of it. Which of the two events the game
  sends first is not known (check C11).
- **Not hooked:** `CancelCommoditiesPurchase`. The game calls it every time the purchase window
  closes, also after a success.

## 5. Own auctions

From two seconds after the opening on, the addon calls `QueryOwnedAuctions({})` once per visit,
at the first moment when no `OWNED_AUCTIONS_UPDATED` has come in this visit yet,
`IsThrottledMessageSystemReady()` is true, nobody has sent a message for two seconds
(`AUCTION_HOUSE_THROTTLED_MESSAGE_SENT`) and no purchase or bid waits for its answer. A purchase
waits from the question for its price on, so also while the player reads it: a search in that
moment made purchases fail for one addon author. After 30 seconds nothing waits any more: some
bids never get an answer [A4], and nobody tells an addon that the player closed the dialog.

It reads the list at every `OWNED_AUCTIONS_UPDATED`, whoever asked, but only while the window is
open. The list may still be loading: a missing row never means anything. A row without a name is
not recorded yet; the addon looks again every half second, at most ten times, and then records it
without one.

A row is recorded unless the character's remembered rows have it: the same id, `sold`, `qty`,
`price` and `bid`, for a sold row also the same time of its letter (`t` + `left`, within 60
seconds). Each remembered row counts once per look, so two sales of 5 units of one auction are two
rows. Remembered rows are saved per character and forgotten two days after they were recorded.

| Remembered | In the list now | Recorded |
|---|---|---|
| none | id 7, 20 units, running | 1 row |
| id 7, 20 units, running | id 7, 20 units, running | nothing |
| id 7, 20 units, running | id 7, 15 units, running; id 7, 5 units, sold, letter 20:00 | both |
| id 7, 5 units, sold, letter 20:00 | twice id 7, 5 units, sold, letter 20:00 | 1 row |
| id 7, 5 units, sold, letter 20:00 | id 7, 5 units, sold, letter 21:30 | 1 row |

## 6. Letters

**When.** At every `MAIL_INBOX_UPDATE`, also when the mailbox is closed, and when it opens (the
client may still have the list of the visit before): at once, and again a second later. While a
letter has not loaded, again every second, at most ten times. The calls that take a letter are
not hooked: other addons replace them, and the looks are enough. The addon never calls
`GetInboxText` (it marks a letter as read), `CheckInbox`, or anything that takes something.

**Which.** Every letter with an invoice type. Without one: a letter that cannot be answered
(`canReply` false), was not returned, asks for no payment (`CODAmount` 0) and has a subject made
from the client's own auction texts (`AUCTION_SOLD_MAIL_SUBJECT`, `..._WON_...`,
`..._EXPIRED_...`, `..._REMOVED_...`, `..._OUTBID_...`). Every other letter is ignored; its goods
only count in section 8.

**Fields.** `type` is the invoice type; `what` is `sold`, `won`, `expired`, `cancelled` or
`outbid`, taken from the subject (the type is read first, because two subjects are equal in one
language); a sale that is not paid out yet (`seller_temp_invoice`) has none. `from` is the sender:
an auction house, never a player [A12]. `name` is the item name of the invoice, or what the subject
has in place of `%s`. The subject of a stack ends with its units, "Auction expired: Linen Cloth
(20)"; the client's text for that is `AUCTION_MAIL_ITEM_STACK`. They are no part of `name`: without
an invoice they are `count`, which is missing for one unit. `gold` is what lies in the letter,
`seen` the time of the list that was read, `left` the days left in it, `att` the list of
`[item, link, qty, name]`.

**Loaded.** The subject and the item name are there, that is neither empty nor one of the texts the
client shows while it loads (`RETRIEVING_DATA`, `RETRIEVING_ITEM_INFO`); a letter whose subject
says `sold` or `won` has its invoice, every attachment its link with a name in the brackets. A
letter that has not loaded waits for the next look. If it is taken before that, it is recorded as
far as it was read, with `part` = 1. (After a /reload it can be one that was recorded before.) Not
so a letter with neither invoice nor subject: it may be a player's, so it is never recorded. If one
of two equal letters of one moment is taken in the very second in which the other one loads, nobody
can tell which one is left: the addon takes it for the one it knows. An auction letter that hides
its days left could not be known again: then nothing changes but an `error` record, and the addon
looks again a second later.

**The same letter seen again.** The game gives letters no number. The addon knows a letter again by
its content and by the *end of its life* = time of the list + days left x 86,400 seconds. Per
character the saved file holds the letters recorded, each with its end and the list that showed it
last, and the last look: the time and the number of the list and all its days left.

1. *Is it still the list of the last look?* Yes, when every auction letter shows the days left that
   one letter of the last look showed (each of those counts once). The client kept its list and the
   days left stand still, so the list keeps its time and its number. In the old game the days left
   of a letter changed once it was read [A25]. So letters of players do not count, unless there are
   no others, and half of the auction letters are enough if they are more than agree on one shift
   (rule 2). Days are compared with seven decimals, because the saved file keeps 16 digits [A21].
2. *Otherwise its time is now*, and all its letters seem to end a little earlier or later than
   before, all by the same time, because the days left of two lists count from two moments that are
   known to the second only. To find this **shift**, every value from -10 to 10 seconds in steps of
   1/12 second is tried. It counts for each letter that ends within 0.25 seconds of a letter of the
   last look, each of these used once. The value with the highest count is right, the one nearest
   to 0 if several have it, and the shift is the mean of the differences of its pairs. The ends of
   all remembered letters move by it, but the end of a letter that newer lists do not show never
   more than 4 seconds from where it was when a list showed it last.
3. *A list that came while the closed mailbox read empty* has the time of its update instead of now.
   This holds only for a client whose days left stand still. The addon knows that once a look
   without an update shows the same days left more than a second later. (With a closed mailbox that
   reads empty and a slow server 12% of the letters were recorded twice without this rule, 0.05%
   with it.)
4. *Nothing new.* When every letter ends within 0.25 seconds of one of the last look, the list shows
   no new letter: it is the same list whose days left count down, or one that only got shorter. It
   keeps its number. (Nobody knows which the client does [A25]; both are right with these rules.)
   Any other list gets the next number.
5. *Pairs.* Each letter gets the first remembered one that is free and fits, both sides in the order
   of their end. One step after the other, for the letters that have none yet:

   | Step | Ends within | Fits |
   |---|---|---|
   | a | 0.25 s | same content, and this very list has shown it (an equal one of the same moment may be hidden behind newer letters) |
   | b | 0.25 s | one that was still loading at the last look of this list |
   | c | 0.25 s | any that this very list has shown, for a letter that has not loaded: after a /reload the client may load the texts of known letters again |
   | d | 0.25 s | same content |
   | e | 10 s | same content: the shift can be wrong when two lists have little in common |

   A letter that step b finds and that has loaded now goes on to d and e, but not with one that this
   list has shown already: that is another letter. A paired letter takes over the new end. A letter
   without a partner is a new record, once it has loaded; the oldest is written first. *Content* =
   `type`, `what`, `count`, `bid`, `buyout`, `dep`, `cut` and the name (without an invoice: the
   subject); after a change of the client's language the texts do not count.
6. *Taken.* A remembered letter that this list has shown and shows no more was taken or deleted. It
   is forgotten, so it can never stand for a later equal letter, and a record `taken` names it. A
   letter missing from a list with something new stays remembered: it may be hidden behind newer
   ones [A25].
7. *Empty.* An empty list counts only when this visit has shown letters and the last look showed a
   single one: that one was taken. (Letters are taken one by one. Only when two answers come in the
   same moment can one update stand for both [A25]. If these were the last two, their `taken`
   records are missing, and `mail` of section 8 is empty only a second later.) Otherwise the list
   has not come yet, or the mailbox reads empty because it closes or is closed: nothing changes,
   and only the time of the update is kept for rule 3, also over a /reload.
8. A remembered letter is forgotten two days after its end.

| Remembered, same content | In the list now | Result |
|---|---|---|
| none | 5 equal letters | 5 records |
| those 5, still there | the same 5, three minutes later | nothing new |
| one, still in the box, ends 12:00:10 | a new list with two: 12:00:11 and 12:00:50 | the first is known, the second is new |
| one, hidden behind newer letters, ends 12:00:10 | a new list with one: 12:00:12 | known |
| one, taken out of the last list, ended 12:00:10 | a new list with one: 12:00:12 | new |
| four, ending 12:00:01, :05, :09 and :13 | a new list, every letter 3 seconds earlier, the second not loaded | nothing new |
| two, ending 12:00:00 and :09 | a new list with two: 12:00:09 and 12:00:17.5 | the first is known, the second is new |
| two of one moment (640 bought = 320 + 320), one of them hidden since a newer letter came | the newer one is taken; the list shows one of the two | nothing new; the hidden one stays remembered |
| one, while an equal one of the same moment still loads | only the second, which has not loaded yet | the first was taken; the second is new once it has loaded |
| 5 equal letters, still there | a new list with one more, which came 15 minutes before the opening, while the closed mailbox read empty | only that one is new |
| one; the list ended between it and another one of the same moment | a new list with both, the other one not loaded | the first is known; the other is new once it has loaded |
| 8 letters, one every half a second | a new list without the fourth, every letter 0.35 seconds later | the fourth was taken, nothing new |
| one, then hidden; five new lists since, each with a new letter 3 seconds after the last one's | the first letter again | known: these lists moved its end by 4 seconds, not by 15 |
| one, beside four letters of players that are read: their days left fall to 3 | the same list, 45 seconds later | nothing new |
| two | none, and the mailbox has not said that it closes | nothing changes: the client may have emptied its list before that; after a single letter it counts as taken |
| three; then one was taken on another computer | a new list with the other two and something new | the two are known, the third stays remembered |

## 7. Merchant

A visit is one record, `shop`. The addon compares the bags; it hooks nothing and does not follow
single clicks. So goods bought back, refused purchases and sales by other addons need no rule:
the bags are right.

- **At the opening** it counts bags 0 to 5 before it does anything else (goods that are not
  bound and not grey). Then it reads the merchant's goods and the buyback list for the first
  time: what is bought back first is no longer in the list at the next event.
- **At every** `BAG_UPDATE_DELAYED` and `MERCHANT_UPDATE` until the record is written it counts
  again and reads both lists again (the prices are kept until the visit ends, also when the entry
  has left the list), but the merchant's goods only while his own window is open: after that they
  can be those of the next one. A buyback entry without a link or with price 0 has not loaded yet
  and is skipped [A26].
- **One second after the closing**, because the last goods can arrive late, or as soon as another
  visit begins, it counts for the last time and writes the record, if any number changed during the
  visit. A new window can open before the merchant's closes: the client opens the mailbox or the
  auction house first and then hides the merchant's to make room. What is taken out of the letters
  must not count here. When the world is left before the record is written, the addon does not count
  again, because the bags can read empty when the player quits [A20]: the last count of the visit
  stands and is written.

`rows` has one `[item, link, units, sell, price, pack]` for every item whose number changed
during the visit, also when it is the same again at the end. Goods of one id with other bonus ids
are another item; nothing else in the link counts (it holds the player's level, for example).
Goods without a link are known by their id alone. `units` = after less before. `sell`
is the price of one in the buyback list (price divided by quantity, rounded half up), `price` and
`pack` are the merchant's price for one pack and its size, if it is sold for gold alone; what was
not seen is 0. The client tells the quality of goods only once it has loaded them, so goods that
turn out to be grey later in the visit are left out of the record.

**A price does not say that anything was traded.** The buyback list stays from merchant to merchant
[A26], so `sell` can be the price of an earlier sale. `rise` and `fall`, the sums of all gains and
all losses of gold in the visit, tell how much can have been sold and bought (gold for grey goods
and repairs is in them, too).

`after` is the number of the last record before the visit. A craft belongs to the visit when the
number of its `cast` lies between this one and that of the `shop` record. `from` cannot tell: it
only knows the second, and a craft can end in the very second in which the window opens.

| Bags before | Bags after | Seen | Row |
|---|---|---|---|
| 300 Wool Cloth | 0 | buyback list: 20 for 660 | -300, sell 33 |
| 5 thread | 10 (20 bought, 15 used in crafts) | merchant: 1 for 10 | +5, price 10, pack 1 |
| 3 potions | 2 (one drunk) | nothing | -1, sell 0 |
| 2 pearls | 5 (a clam opened) | nothing | +3, sell 0 |
| 1 sword (sold, then bought back) | 1 | buyback list: 1 for 5,000 | 0, sell 5,000 |
| 10 robes | 0 (3 sold, 7 disenchanted) | buyback list: 1 for 30, three times | -10, sell 30, `rise` 90 |
| 3 potions | 1 (two drunk) | buyback list: 1 for 25, sold in an earlier visit | -2, sell 25, `rise` 0 |
| none | 3 pearls (a clam opened) | buyback list: 2 for 400, sold in an earlier visit | +3, sell 200, `fall` 0 |

## 8. What a character holds

One state per character, replaced and not collected. Each part has its own time. In the file
`gold` is `{t, gold}`, `bags` and `bank` are `{t, rows}` and `mail` is `{t, rows, gold, more}`; `t`
is the time of the look. The reader (`STATE` in `backend/src/fah/addon/chunks.py`, beside the
limits of every record in `KINDS`) drops any other name, and a part without `t`, and does not count
them as skipped, so the test of the evening compares the states too.

- `gold`: from `PLAYER_MONEY`, and once two seconds after `PLAYER_ENTERING_WORLD`.
- `bags`: bags 0 to 5, after `BAG_UPDATE_DELAYED` and at the same two seconds. While none of them
  has a slot, the client has not loaded them, and they are not empty.
- `bank`: tabs 6 to 14 during a visit to the bank: a second after the opening, because they can read
  empty before they have loaded, and after `BAG_UPDATE_DELAYED`. Only where the character's own bank
  can be seen (`C_Bank.CanViewBank`): the client also knows a banker who opens the bank of the
  account alone, and there these tabs could read empty. (Whether this game has one is not known.)
  The bank of the account is not read.
- The rows of `bags` and `bank` are `[item, link, qty]`, equal ones added up; bound and grey items
  are left out.
- `mail`, from the last list: the goods in **all** letters as `[item, link, qty]` (never sender,
  subject or text), but not those that wait for a payment (`CODAmount` above 0), because they are
  not the character's yet; the money of the auction letters together (of a letter that has not
  loaded only when it is known to be one); and `more`, the number of letters that did not fit into
  the list. An empty list counts when the last letter of this visit was taken (section 6, rule 7),
  or when the client has told of its list in this visit (`MAIL_INBOX_UPDATE`) and the second look,
  too, finds it empty and the mailbox open. Any other empty list says nothing: it has not come yet,
  or the client has dropped it because the mailbox closes or is closed [A25].
- **The last moment.** The server's answer to the last click can come after the mailbox or the bank
  has closed. Bags and gold still follow it, letters and bank do not: a closed mailbox reads empty
  [A25], and whether a closed bank can be read is not known. Until the next visit there, what was
  taken out counts twice, and what was put into the bank not at all.

**Never read at `PLAYER_LOGOUT`**, nor from `PLAYER_LEAVING_WORLD` until `PLAYER_ENTERING_WORLD`:
bags and gold can read empty then [A20]. What was seen last in play is what is saved.

## 9. The saved file

`SavedVariables: ForeverAHTraderDB`, one file per game account. It holds `db`, the number of the
last session and of its last record, the open records (each already a JSON string) with the headers
of their sessions, the finished parts, `last`, for `/fah` (section 10) today's counts, the last five
entries and the number of errors (`today`), and per character the state and what the next look is
compared with: the remembered letters and the last look into the mailbox (section 6), the remembered
own rows (section 5) and the spells of all recipes it has made (`cast`, section 4).

- **Part** = `FAHT1!` + Base64 of zlib-compressed JSON [A28]. zlib, not raw Deflate, because it has
  a checksum: of 344 single-bit errors in a small text raw Deflate accepted 274 with a wrong text,
  zlib none. The object: `f` (format, 1), `a` (addon version), `db`, `s` (headers of the
  sessions in this part, by number), `r` (records, each with its session `s`), `st` (states by
  GUID, only in `last`).
- After 500 open records a part is finished and stored as one string (11 to 16 KB, most for gear),
  with the time of its first record next to it. The newest 300 parts are kept: 150,000 records,
  3.5 to 5 MB. A heavy evening (300 purchases, 300 posts, 400 letters, 200 crafts) makes about 4,700
  records, so that is about 30 such evenings, and more than a year of ordinary ones. Older parts
  are dropped. Single strings also keep the file far below the limit of [A21].
- **At `PLAYER_LOGOUT`**, after the `end` record, the open records and the states are also
  written as one part into `last`, in place of the one from the last logout. That part is a
  copy: the open records stay until 500 of them have become a finished part, so nothing is lost
  when an upload is left out. The server knows records it already has by their id. If a step
  fails, `last` stays as it was, and an `error` record says so in the next one.
- The JSON writer is our own. Whole numbers are written with `%.0f` (`%d` fails above
  2,147,483,647 on Windows clients), `left` of a letter with five decimals.

## 10. In the game

`/fah` prints to the chat, for the player alone: the version; today's counts ('8 purchases, 12
sale letters, 15 posts, 3 crafts'); the last five entries ('22:04 bought 20 Silk Cloth for 1g
92s'), so that the player sees whether trades made with TSM are caught; the time of the oldest
record in the file; a warning when errors were recorded; and 'Type /reload or log out, then
upload the file in the tool.' There is no window, no button and no message without `/fah`.

Counts, entries and the warning belong to one day of the player's clock and to the game account;
they survive a /reload, and the next day begins with none. They are made from the records alone, so
they show what the file holds, whichever addon traded:

| Counts as | Record | Entry |
|---|---|---|
| purchase | `buy_ok`, `bid_ok` | bought 20 Silk Cloth for 1g 92s |
| sale letter | `letter` with `what` = `sold` | sold 2 Silk Cloth for 4g (the price before the cut) |
| post | the first `post_ok` after a `post`, because several pieces make several auctions | posted 18 Silk Cloth for 20s each |
| craft | `cast` | crafted Bolt of Linen Cloth |

What the client does not tell is "something". A purchase or a post that failed (`buy_no`,
`post_no`) is forgotten, so that a later one the hooks did not see does not get its goods. (Not so
at `refused`, which also comes for bids and searches.) In a session that records nothing, because
the character is not known (section 3), `/fah` says only that.

Texts are English. The addon works in every client language: it reads meaning from numbers and
from the client's own text constants, never from words.

## 11. Distribution and versions

- `GET /api/addon/download` (login needed) builds `ForeverAHTrader-<version>.zip` from
  `addon/ForeverAHTrader/`: one folder at the top. The backend image contains the folder (`COPY
  addon /app/addon` and `ENV ADDON_DIR=/app/addon` in the last stage of
  `deploy/Dockerfile.backend`; the setting `ADDON_DIR` is by default the repository's `addon/`).
- Until the addon has been tried in the game (one evening of play, `FACTS.md` section 5) only the
  admin sees the button "Get the addon" on the Inventory page (spec 09 section 2, "As built in
  P18"). It is `<a href="/api/addon/download" download>`, like the CSV export; a link inside a
  help article would go to the router.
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

- The addon runs in `pytest` (`backend/tests/addon/`): Lua 5.1 through `lupa`, a development
  dependency, and a small fake client. It reads the `.toc`, loads the files in order, fires
  events, and writes and reads the saved file as the client does. It refuses what the game
  refuses: `%d` above 2^31, `io` and `os`, an event it does not know, a hidden value that is
  touched, and calls to the seven functions of [A2] without a click. It empties bags and gold at
  logout. Lua 5.1 does not notice when a hidden value is compared with a value of another type,
  tested, or used as a key. For these places the fake client gives the real value and says that it
  is hidden (`game.hide`), so that a record shows whether the addon used it.
- Every table of this spec is a test. Further tests: five sessions of 120 records and one upload
  after the last give 600 records; no name of another player ever reaches the file, with letters
  from players and a hidden GUID in play; one whole evening is read back by the tool with nothing
  skipped or missing.
- **Simulated mailbox** with random timing, because equal letters, late texts and lists that come at
  the wrong moment decide whether the rules of section 6 hold. Base: 500 letters a day in groups of
  up to 12 equal ones, a list of 100 renewed at most once a minute, an "open all" addon in nine of
  ten visits, a /reload after every fourth, 1 to 2% of the texts up to 1.2 seconds late. Then the
  same with something changed, 22 settings in all: larger groups; groups of one moment, also of up
  to 60 different goods of which a tenth loads late; 30 or 12 letters a day, of one item or of
  several at once; a list of 50; a new list every 15 seconds; a slow server, also with a closed
  mailbox that reads empty; a list that is gone after the closing; letters left lying with many a
  /reload, with a list or its texts gone after it, with another language; days left that count down,
  also with a letter every half a second, or in whole seconds. In `pytest` each setting plays about
  1,000 letters: at most 0.1% of them may be lost, 0.3% recorded twice, 0.5% taken before the game
  had loaded them (these are recorded as far as they were read, with `part`) and 0.5% gone without a
  record `taken`; none may be marked as taken while it lies there. The long run (`uv run python -m
  tests.addon.test_mailbox 1 3`, five times as long, two seeds) on 2026-12-25: of 308,932 letters 30
  lost, 28 recorded twice, 334 taken before they had loaded, 88 gone without a mark and 5 marked
  wrongly; in the worst setting 0.03%, 0.08%, 0.4%, 0.2% and 0.02%. Tried once, but no setting of
  the test: a list that is gone after the closing and a slow server on top. There 0.09% are lost and
  3% gone without a mark, because what is taken in the last moment is then missing from a new list,
  where it could also be hidden. The mark only matters where the files of two computers hold equal
  letters (spec 13 section 4).
- `luacheck` in CI (Ubuntu package `lua-check`). The names the addon may use of the game stand in
  `addon/.luacheckrc`, the events in the fake client (`EVENTS`). Each was looked up in Blizzard's
  documentation of this client or, for the old functions missing there (mailbox, most of the
  merchant's, `hooksecurefunc`, `CreateFrame`), in the windows that call them. The mirror also
  holds windows of other clients: only files that a `.toc` loads for game type `camelot` or its
  family `mainline` count. So a merchant's goods are read with `C_MerchantFrame.GetItemInfo(i)`;
  `GetMerchantItemInfo` stands only in `Vanilla/MerchantFrame.lua` and does not exist here. A new
  name is looked up before it is added.
- In the game: checks C6 to C13 (`FACTS.md` section 5).
