# Spec 13 — Import of the addon's records

The user uploads the saved file of the addon (spec 12). The tool stores the records, proposes
ledger entries and books the ones the user confirms. `FACTS.md` section 4b is quoted as [A3], the
four principles and the decisions of the user are in spec 12 section 1.

**Status: agreed 2026-12-24, built 2026-12-25** (sessions A1, A2, B1, B2 and C) except the parts
of section 7 that need weeks of records (session D) and section 8. Nothing of it has met a file
from the game yet: that is session C2.

Code: `fah.addon` (pure functions: `chunks` reads the upload; `interpret`, with one module per
subject, turns records into proposals; `fill` finds missing units; `booking` makes the change of
the ledger and takes it back; `stock` compares; `inbox` is the page's JSON; `store` and `plans`
for the database; `report`, `deposits`, `archive` and `delay` for `fah addon-check`, section 7);
`fah.api.addon`; page `/inventory/import`.

## 1. Reading the upload

The body is the saved file. The server looks for `FAHT1!([A-Za-z0-9+/]+={0,2})` and reads each
part by itself; it runs no Lua. (In the file every part is a string of its own in quotes.)

| Found | Answer |
|---|---|
| no part at all | 400 "no data of the addon found in this file" |
| a damaged part | skipped; the page says how many |
| a part of a higher format than the server knows | 400 "this file comes from a newer version of the addon" |
| an older format | read; the reader keeps every old format |

**Limits.** 8,000,000 bytes; 400 parts; 2 MB per part and 60 MB together after unpacking
(unpacking stops there); 200,000 records, where every row of a `shop` counts as one; 10,000
sessions; 100 characters with a state, all states together 5 MB as text (the addon writes them in
one part): a file with more is a 400 that says so. Lists of at most
500 entries, the goods in a letter 16, `need`, `back` and `maps` 30, in a character's state 3,000
(a value of a row the game did not give is `null`); texts of at most 300 characters without NUL
and without half a surrogate pair; units from 1 to 10,000,000 (`count` of a letter also 0, in the
rows of a `shop` also 0 and below), other whole numbers from 0 to 10^11 (no price and no purse in
the game has more, and the sum of 60,000 is below 2^53, so the page can show it); only `left` of a
letter is a decimal, from 0 to 31; the time of a record from 2026-11-04 to ten minutes from now,
every other time from 2026-11-04 to the year 2100. Every record is checked by itself: one that
breaks a limit, has an unknown kind, belongs to a session without a header or lacks a field without
which it says nothing (`NEEDED` in `fah.addon.chunks`) is skipped and counted, and its number is
then one of those missing (below). Any other field may be missing. In a header a value that breaks
a limit counts as missing, and so does a `prev` that is not smaller than the session's own number.
A part of a state that breaks a limit is left out; the one stored before stays. Parts are read with
Python's `json`, not `orjson` (see `api/common.py`).

**Storing.** The header of a session is stored as its record 0 (kind `session`), also when its
character is refused or belongs to somebody else (then without its name, and nothing else of that
session): the chain of `prev` (section 4) runs through it. The rows of a `shop` record are stored
one by one (`db-session-n-i`, `i` from 1), each with the visit's fields, because each is decided by
itself. A record already stored is not stored again; if its content differs (headers are not
compared), the first version stays and the page says so; if one file holds a record twice, the
first counts. One whose content was dropped (see Memory) counts as known and stays without content.
Sessions that began more than 80 days ago are left out (section 9).

**States.** Each part of a character's state (`gold`, `bags`, `bank`, `mail`) has its own time and
replaces the stored one only if it is newer, because a second computer or an older file may be
uploaded later.

**Records missing.** When a session has a gap in its numbers, or the session before it is known by
`prev` and `prev_n` but not complete here, the page says it: '212 notes from 20 to 24 December are
missing.' (On the page the addon's records are its "notes".) What was left out on purpose is not
missing: sessions that began more than 80 days ago, and those of a character that is refused or
belongs to somebody else.

**Memory.** The API process has 400 MB for all users (spec 10 section 1) and takes 110 of them
itself. The import of 60,000 records takes 80 more, and the ledger, which it reads whole, 70 for
every 100,000 trades. So parts are unpacked and stored one by one. Upload, inbox, booking, undo,
the switch of a character and the deletion run one at a time for all users, in the order in which
they come: who has waited 25 seconds, or has sent the same request again meanwhile, gets a 503 and
tries again. Two files at most are in memory at a time, and one of each user: two that never arrive
would keep everybody else out. Of the bookings, whose answers have up to 5 MB, one of each user is
read at a time too, so a second file or booking waits for the first (spec 10 section 8).

The server keeps at most 60,000 records with content per user, and at most 10 MB of it as text:
60,000 records of a trader have 5, but as many letters with 16 goods each would need 600 MB here.
Above either the oldest sessions lose their `payload` (id, kind, time and decision stay), and the
page names the time since when the records are complete. The rules read every record with content
of the included characters, its decision and its links; a record without content costs no memory.
If an upload brings more than 30,000 new records, only the oldest 30,000 of them are stored, and
the page says: 'Book these, then upload the file again.' So what one computer writes does not lose
its content before it was shown, and letters still find the purchases and postings of the step
before. (An old file of a second computer can: when 60,000 newer records are here already, its own
are the oldest.) More than 20,000 sessions, 1,000,000 records, with or without content (90 evenings
of heavy trading are 470,000), or 5 MB of states of one user are a 400: the user deletes the data
(section 6) and uploads the file again.

A file made by hand can still need more than the 400 MB: 29,800 crafts of recipes with 30 reagents
are a file of 0.7 MB and need 2.7 GB. The API then starts anew, at every visit of that user to the
page. Nothing is lost, and deleting the data ends it.

## 2. Whose, where, what

**Character and market.** The tool knows the EU houses of the Normal ruleset only. The three
flags decide. All off: accepted, whatever `mode` says. One on: refused. Not readable: `mode` 15
is accepted, another number refused; without a number the character starts switched off, and the
user can switch it on. So does one whose client does not tell the region. The best result among
the sessions of the upload that brings a character counts; later uploads do not switch it.

| `region` | `pvp`, `rp`, `hc` | `mode` | Result |
|---|---|---|---|
| EU | all off | 15 | accepted |
| EU | all off | missing | accepted |
| EU | not readable | 15 | accepted |
| EU | `pvp` on | 14 | refused: another ruleset |
| EU | `hc` on | 15 | refused: another ruleset |
| US | all off | 15 | refused: another region |
| EU | not readable | missing | switched off; the user can switch it on |
| missing | any | any | switched off; the user can switch it on |

A character is listed once a session tells its name and faction; until then its records are kept
and wait. It belongs to the first user who uploads it. For anybody else its records are left out,
with a line that says so. The home house comes from the faction: Alliance 111, Horde 114.

**House of a visit.** Blackwater (117) when one of `maps` is 1434, 1446 or 1452 or `npc` is one
of its known auctioneers [A16]: the only neutral houses stand there. Otherwise the character's
home house. That nobody can use the other faction's auctioneer is `ASSUMED`; the sender of the
letters would show it. Without `maps` and with an unknown `npc` the house is not known. `fac`
and `probe` are recorded only for `fah addon-check`.

| `maps` | `npc` | Character | House |
|---|---|---|---|
| 1453, 1415 | 8670 | Alliance | 111 |
| 1434, 1415 | 15677 | Alliance | 117 |
| 1434, 1415 | 99999 | Horde | 117 |
| 1454, 1414 | 99999 | Horde | 114 |
| 1455, 1415 | 99999 | Alliance | 111 |
| missing | 99999 | Alliance | unknown |

**House of a letter.** The letter decides, and where it does, a posting or a visit of another
house does not fit it:

1. `from` is a name the API gives one of the three houses, in any language (a constant list from
   `tests/fixtures/house_index.json`): that house. Any other text decides nothing;
   `fah addon-check` lists it when the letter has an invoice, which only the auction house writes.
2. A sale: the cut. Up to 5% of the total, rounded down, is the home house, more is Blackwater;
   0 decides nothing. Totals of 100,000 with a cut of 5,000 and 15,000: home and Blackwater; 12
   with 1: Blackwater; 6 with 0: not decided.

If the letter does not decide, its posting (3.3) or its visit (3.2) does. If that is unknown too,
the page asks; only for a user who does not trade on Blackwater (`trade_blackwater` off and a
`home_house` other than 117, spec 07 section 4) it is the character's home house.

**Item.** The item id is field 1 of the link, field 13 the number of bonus ids, which follow
from field 14. 3524 is dropped first [A17]; the rest, sorted and joined with ".", is the
`bonus_key` (spec 03 section 1; `pipeline.normalize.bonus_key`). A commodity has "".

| Link | Item | `bonus_key` |
|---|---|---|
| `item:9809::::::::29:1485::1:1:12728:1:28:4512:::::` | 9809 | `12728` |
| `item:2589::::::::29:1485:::::::` | 2589 | "" |
| `item:9809::::::::29:1485::1:2:12735:3524::::` | 9809 | `12735` |
| `item:9809::::::::29:1485::1:2:12735:12001::::` | 9809 | `12001.12735` |

A pair (item, bonus key) the tool has never seen gets no new sku: only the collector creates
skus. The proposal waits and is tried again at the next visit of the page; a posted item appears
with the next snapshot.

A sale letter has only a name. It gets its item from the posting, whose `name` is the same text.
Without a posting the name is looked up in `item.name` and `item.name_i18n`, with the suffix
names of `bonus_suffix` in English. One sku with that name is taken; between several the user
chooses. If there is none (a suffix in another language), the choice is between all skus of the
item with the longest name that the text begins with, up to the end of a word; without such an
item the user searches for it.

## 3. From records to proposals

`interpret` takes the records with content of a user's included characters, the skus of the
items they name, the existing trades and the decisions already made, and returns proposals. It
has no memory of its own. Records are read per character in the order `(session, n)`.

### 3.1 Purchases seen live

- `buy` opens an order. A `quote` belongs to the newest order. `buy_yes` confirms the newest
  order of the same item and quantity. `buy_ok` completes the newest confirmed order without an
  end, `buy_no` ends it (a purchase started later takes the place of the one that waits).
  `quote_no` drops the newest order that is not confirmed, and so does a new `buy`.
- The price is the **total** of the order's last quote up to `buy_ok`. A quote may come after
  `buy_yes`.
- A `bid` whose amount is at least the buyout, with a later `bid_ok` of the same id, is a
  purchase of one unit for the amount. Every other bid counts only when its letter comes.
- A confirmed order without an answer after 30 seconds, or at the end of its session, is not
  booked. Its letter may.

| Records | Purchase |
|---|---|
| `buy` 10, `quote` 959 / 9,590, `buy_yes` 10, `buy_ok` | 10 for 9,590 (unit price 959) |
| twice: `buy` 10, `quote` 959 / 9,590, `buy_yes` 10, `buy_ok` | two purchases of 10 for 9,590 |
| `buy` 10, `buy_yes` 10, `quote` 959 / 9,590, `buy_ok` | 10 for 9,590 |
| `buy` 10, `quote` 9,590, `buy` 5, `quote` 4,700, `buy_yes` 5, `buy_ok` | 5 for 4,700 |
| `buy` 10, `quote` 9,590, `buy_yes` 10, `buy` 5, `quote_no`, `buy_ok` | 10 for 9,590 |
| `buy` 20, `quote` 19,200, no `buy_yes` | none |
| `buy` 10, `quote` 9,590, `buy_yes` 10, `buy_no` | none |
| `bid` id 77 amount 12,000 buyout 12,000, `bid_ok` 77 | 1 for 12,000 |
| `bid` id 77 amount 5,000 buyout 12,000 | none |

Time = `buy_ok` or `bid_ok`. House = that of the visit.

### 3.2 Letters of purchases

A letter of type `buyer` names units (`count`; if it is 0 or missing, the units inside the
letter) and total (`bid`); it was sent at its end of life minus 30 days. Per character and item:

1. A purchase and one or more letters sent from one minute before to two minutes after it, whose
   units and totals add up to the purchase: confirmed, nothing else happens.
2. The same, but only the units add up: the purchase gets the letters' total. The letter is right.
3. What is still left over, each at most five minutes from the next: if the letters hold at least
   as many units as the purchases, one purchase with the letters' units and total, at the first
   purchase's time. If they hold fewer, a letter is still missing: the purchases stand as seen
   live, and the page says for how many units a letter was seen (the letters count for one purchase
   after the other, the oldest first).
4. A letter alone: a purchase from the letter, at its time. If the letter does not decide the house
   (section 2), it is that of the newest earlier `bid` with this item and amount, else that of the
   visit open at that minute. A bid that won comes this way.
5. A purchase alone is booked from the live event; it says "no letter seen yet".

An order without an answer (3.1), and a bid of which nobody knows whether it bought, find their
letters by rules 1 and 2 as well, after the purchases that were seen. These letters are then one
purchase as in rule 4, and belong to no other one.

| Live | Letters of that minute | Booked |
|---|---|---|
| 480 for 48,000 | 320 for 32,000 and 160 for 16,000 | 480 for 48,000 |
| 480 for 48,000 | only 320 for 32,000 so far | 480 for 48,000 |
| 10 for 9,590 | 10 for 9,600 | 10 for 9,600 |
| 10 for 9,590 and 5 for 4,700 | 10 for 9,590 and 5 for 4,700 | both |
| 10 for 9,590 and 5 for 4,700 | only 5 for 4,710 so far | 10 for 9,590 and 5 for 4,710 |
| none | 1 for 5,000 (a bid that won) | 1 for 5,000 |

**Later news.** A purchase and its letters are one group, in whichever order they were uploaded,
also a letter that shows only a part of it (rule 3) and was booked by itself before. If a late
letter shows that what was booked as one purchase were several, they stay one group as long as
nobody has edited their trade: it stands for all of them. Once one of its records is booked or left,
the group is not proposed again. If a new record changes the group's units or total, only the
**difference** is proposed, as a correction: the booked trade changes by that many units and that
much money. What was known before is what the trade holds, or, if the user has edited it, what its
records said then. So an edited trade, and a hand row that stands for several purchases, keep the
rest. If the trade holds the group's units and total already, nothing is proposed.

**Wrong text** [A15]: if a letter has goods inside and their `name` in `att` differs from the
`name` in its text (compared as texts, not looked up), the text is ignored. It books no purchase;
the goods count as returned (3.5). An empty name proves nothing. A letter `outbid` gives no row.

### 3.3 Own auctions

A `post` with its `post_ok` records gives the own auctions: id, item, name, units, price of one,
end (time + 2, 8 or 24 h), deposit, house of the visit.

- A commodity post gets one id, any other post up to `qty` ids with one unit each. A post takes ids
  until it has them all, or until 60 seconds after the last of its `post`, `post_yes` and
  `post_ok`. The `close` of its visit ends it earlier, and so does a `post_no`, which is about the
  oldest post that still misses ids. Either answer still counts up to ten seconds after such an
  end, also in the next visit: the one to the last click can be on its way when the window closes.
  What is missing then was not created; those units stay in stock.
- A `post_ok` that names item and price goes to the oldest waiting post with both, then of that
  item, otherwise to the oldest waiting post; one that names goods which nobody posted in the last
  minute belongs to no post, another addon posted them past our hook [A2]. A `refused` (spec 12
  section 4) marks the oldest post without a mark that waits without an id and whose last event is
  at most five seconds old, because most posts the server refuses end that way, without a
  `post_no`. Of posts that fit an id equally well, one with a mark or a `post_no` gets it last.
- `post_ask` belongs to a `post` up to two seconds before or after it; together with `post_yes`
  they are one post. Without `post_yes` nothing was posted.
- An `own` row of a running auction, or without one a `post_ok`, that shows another item or another
  price than the post's `unit` corrects it (the ids of two quick posts were mixed up): the id goes
  to the post with this item and price whose last `post`, `post_yes` or `post_ok` is nearest to this
  `post_ok`, at most a minute from it, and takes its units, duration and deposit. An id of that post
  that no such row or name confirms takes the free place. If there is no such post, all of it comes
  from the row, and the deposit is not known. An auction with a starting bid only has neither
  `unit` nor `price`; its `bid` can rise and is not compared. The price of a sold row is the total
  of that sale [A9] and never changes the posting.
- If the click did not name the goods, a `post_ok` of the post names them for all of it, and an
  `own` row for its own auction. Units, duration and deposit stay those of the post.
- **An auction without a `post`** (running before the addon was installed, posted past our hook, or
  lost in a crash) is an own auction too: house of the visit, deposit not known. Its first running
  `own` row gives item, name, price or `bid`, end = `t + left` (`t` + 24 h without `left`), and the
  units: those of the row and of the sold rows beside it, whose letters are still on the way; a
  letter that came before that look takes none of them. It counts as posted at its `post_ok`, else
  24 hours before that end. As long as only its `post_ok` is known, it is one unit for 24 hours,
  and a letter with returned goods (3.5) also finds it after 2 or 8; the units of a commodity are
  then not known (a letter of any size fits, section 5 does not count it).
- Deposit paid: `dep` for a commodity; `dep` per auction for other goods.
- Of a cancellation the player's own click is taken: the `gone` that answers it names the house
  instead of the auction [A7]. It belongs to the oldest `cancel` of its session that still waits
  and is at most 30 seconds old. A `gone` with the auction's own id says that it sold or expired.
- A posting is no ledger row. The goods stay in stock.

| Records | Own auctions |
|---|---|
| `post` 5 pieces at 100,000; 2 `post_ok`; `close`; `post` 3 pieces at 90,000; 3 `post_ok` | two at 100,000, three at 90,000 |
| `post` 20 at 2,000, `post_ok` id 7; later `own` id 7 sold, 8 units, price 16,000 | id 7: 20 units at 2,000 |
| no `post`; `own` id 9 running, 12 units at 514, 3 h left | id 9: 12 units at 514, deposit not known |

### 3.4 Sales

A letter of type `seller` gives one `sell` row: `count` units (0 or missing counts as 1, as in
Blizzard's own window, unless the letter was taken before the game had loaded it), total = `bid`,
cut = `cut`, time = that of the letter (end of life minus 30 days). For goods that stack that is
when the player opened the mailbox: one letter then holds all units of one item and price that were
paid out by then, an hour after they sold. For a single piece it is the time of the sale [A13, A14].
The letter tells the two apart: for goods that stack, its `buyout` is the number of units [A11]. Type `seller_temp_invoice`
is not paid out yet and is never booked. A letter that by its subject is a sale or a purchase but
names no money is not booked either: it is listed as taken before the game had loaded it.

The own auction gives the sku and, if the letter does not decide it, the house: same character,
same name, price of one = `bid / count` (an auction with a `bid` in its `post` or its `own` row:
any price from that on, up to its buyout), units left, posted at most 31 days before the letter.
A letter may take units from several, in this order:

1. those posted before the sale can have been made: an hour before the letter for goods that stack
   (what was posted later comes last);
2. those with exactly this price before those with a starting bid;
3. auctions that are over, if this is the first letter an hour after their end or their return:
   what did not come back of them was sold, and this letter pays for it;
4. auctions of which a `notice` with `what` 4, else a sold `own` row, tells of a sale that this
   letter pays for;
5. the newest first, as the game sells commodities of one price (FACTS section 1, check C4).

One of unknown size (3.3) gives all that are still missing. Auctions posted more than 27 hours
before the letter, to which neither 3 nor 4 applies, count only if the others have too few units.

If those that fit differ in house or sku, the letter waits until all others, those of returned
goods too, have taken their units: often only one auction is left then. If several are, and the
letters that wait take everything these auctions still hold, it does not matter which letter is
which, and nobody is asked. Otherwise the page asks.

The letters that bring goods back (3.5) are worked through first: what is missing in them was sold.
Then those of sales, in the order of the last moment at which they can have been made; each takes
its units from the auctions, one that is booked first from those of its trade's item and house. One row per letter, with the letter's cut: three sales of 33 copper cost
1 + 1 + 1 = 3, one of 99 costs 4.

Worked example, faction house: 20 units posted at 2,000 each for 24 h, vendor price 75, so the
deposit is 900. A sale letter: 8 units, `bid` 16,000, `cut` 800, `dep` 360. Booked: `sell` 8,
total 16,000, cut 800. In the letter lie 16,000 + 360 - 800 = 15,560.

Second example: 20 at 2,000 posted on Monday on Alliance without any letter, 20 at 2,000 posted
on Thursday on Blackwater, a sale letter on Thursday whose sender is unknown and whose cut is 0:
Blackwater, no question.

A sale is also linked to the notices of the auctions it took units from (`what` 4, not one within 30
seconds of the start of a session [A8]), else to their sold `own` rows: for goods that stack to all
that are at least an hour older than the letter and not linked yet, for a single piece to one from a
minute before to five seconds after its time. A sold `own` row tells the sale's time as `t + left`
minus an hour [A9]. A sale whose auction is asked for gets none. Section 7 reads the time of the
sale from the links.

| Auctions, notices and letters of Cloth at 2,000 | Taken from |
|---|---|
| 7: 20 units on Monday 0:00, 8: 20 units on Tuesday 6:00; a letter on Wednesday 2:00 with 25 | 20 of 8, 5 of 7 |
| 7 and 8 with 20 each; a notice for 7 an hour before a letter with 1 | 1 of 7 |
| 1: 20 units, 12 came back after a day; 2: 20 units an hour later; a letter with 8 | 8 of 1 |
| 1: 20 units; 2: 50 units ten minutes before the letter with 20 | 20 of 1 |

### 3.5 Lost deposits

A letter `expired` or `cancelled` returns units: all slots of the item added up. It belongs to
one own auction of that item with at least that many units posted (or an unknown number, 3.3), each
used once:

- one with a `cancel` record and, after it, a `gone` record from two minutes before to one minute
  after the arrival, unless the letter says `expired`;
- without such a one: an auction that ended at most ten minutes before the arrival, or was still
  running then (the weekly maintenance returns them early [A5]; whether that letter says expired or
  cancelled is not known). One with a `cancel` counts as running until its letter has come.

Of several: one of which a `notice` with `what` 5 says at that moment that it expired, then one that
ended within a minute of the arrival, as most do [A13], then one whose units left equal the returned
ones, then the nearest in time, then the one that ended first. The letters that fit only one
auction ended within that minute come first. For the others, which came back together (the weekly
maintenance), it counts what is left after all sales of 3.4 have taken their units on trial. 20 at
2,000 and 20 at 2,100, back at one moment with 12 and with 20, then a letter for 8 at 2,000: the 12
are of the first. If sales had
already taken some of these units from it (3.4), they were sold from the other auctions of this
item, house and price and leave those instead. More than 16 stacks come back in several letters, as
with purchases [A14]: one whose 16 places are all filled leaves its auction to the next, unless it
brings back exactly what was left. Without an auction the deposit is not known: no row, and the
letter is tried again at the next upload. A house that neither the letter nor the posting decides is
asked (section 2).

`lost = paid - share(paid, sold, posted)` with `sold = posted - returned` (`ledger.core.share`,
rounded half up). Unless the letter says `expired`, the `cost` that the game named at a `cancel` is
added: it can take gold for that when somebody has bid. A loss of 0 gives no row. A letter with gold
and without goods brings back a bid of the player, because the seller has cancelled the auction:
nothing.

| Paid | Posted | Returned | `deposit_lost` |
|---|---|---|---|
| 900 | 20 | 12 | 540 |
| 17 | 7 | 3 | 7 |
| 2,700 | 20 | 20 | 2,700 |
| 50, then `cancel` with `cost` 600 | 1 | 1 | 650 |
| unknown posting | | 5 | no row; listed as "deposit not known" |

Further case: 20 units posted on Tuesday 19:00 for 24 h, deposit 900, come back on Wednesday
05:00, as expired or as cancelled; an older posting of 20 with a deposit of 300 was never settled:
the loss is 900.

The returned letters of one item, house and realm day in one booking make one `deposit_lost`
row: units and losses added, time of the last letter, strategy = that of the item's oldest lot
in the ledger at that time (none without one), so that a loss counts against the strategy that
bought the goods.

### 3.6 Crafts

One `cast` is one craft. Which of `cast` and `made` the game sends first is not known (`ASSUMED`,
check C11), and times are whole seconds. So a `made` belongs to the last `cast` before it, else
to the first one after it, of the same session and at most three seconds away, that has no `made`
yet and whose recipe makes that item. If there is none, it belongs to the nearest such `cast`
whatever its recipe makes, and that craft is listed and not booked. A `made` that finds no `cast`
is nothing. Without a `made` the product is `makes` units of the recipe's `item`. `ench` = 1 is
no product; `extra` = 1 is the reward of a first craft: found goods, and no reason to refuse the
craft. A `cast` without a recipe in its session takes the newest older one of that spell (a craft
can end after a /reload). Crafts belong to the character's home house.

The casts without a decision are joined as long as they are of one recipe, follow each other in one
session, and nothing else was recorded in between (`recipe`, `made`, `gold`, `gone`, `notice` and
`error` do not count, and neither do crafts of this recipe that have a decision or cannot be
booked; the latter are listed once for each reason). A craft of another recipe always ends a run,
also one that has a decision. Each such run is one entry at the time of its last cast. So nothing
is made after it was used or sold, and crafts that go on after an upload are an entry of their own.

An entry has one `craft_in` row per reagent (`need` x crafts, less what came back; no row when
nothing is left) and one `craft_out` row, tied by a `batch` (spec 09 section 3). Without a
product (an enchantment on a worn item), without a reagent row, with a reagent the client does
not show (`null` in `need` or `back`), or when `made` names another item than the recipe, it is
listed and not booked. If the recipe names no item, `made` says what it makes.

| Records | Entry |
|---|---|
| `recipe` with `need` 5 leather, 3 `cast` (a fourth was broken off), `made` 2, 2, 2 | 3 crafts: 15 leather in, 6 out |
| 3 `cast`, no `made`, `makes` 1 | 3 crafts, 3 out |
| bolt, bolt, bolt, bag, bolt | 3 entries: 3 bolts, 1 bag, 1 bolt |
| 3 crafts, uploaded and booked, 2 more a minute later | a new entry of 2 |
| bag, bag, bag, bolt, bag; the second bag and the bolt are booked already | 2 entries: 2 bags, 1 bag |
| 3 `cast`, `made` 3, 1, 1 | 3 crafts, 5 out |
| 3 `cast`, `made` 1, 1, 1, beside the first one another item with `extra` = 1 | 3 crafts, 3 out |
| 3 `cast` of one recipe, the second `made` names another item | an entry of 2; the second is listed |
| `recipe` without `item`, `cast`, `made` with `ench` = 1 | listed: no product |
| `need` 5 leather and one `null`, `cast`, `made` 1 | listed: a reagent is not known |
| `recipe`, a /reload, `cast`, `made` 1 | 1 craft, 1 out |

Every row with a `made` holds in both orders: `made` after its `cast` and before it.

### 3.7 Merchant

For each item of a visit: `net = units + used - made`, with what the character's own crafts in
the visit used and made: the `cast` records of the session whose number lies between `after` and
that of the `shop` record. (Never by time: a craft can end in the very second in which the window
opens.) Goods the tool has no sku for are skipped and not listed.

| `net` | Price seen | Meaning, as far as the gold of the visit pays for it |
|---|---|---|
| below 0 | `sell` | sold: `-net` units at `sell` each, the gold really paid, never the price from the item data [A19] |
| below 0 | no `sell` | used up, put on or destroyed, or sold together with more than twelve other things at one moment: nothing is booked; it is listed (3.11) if the ledger holds the units |
| above 0 | `price`, `pack` | bought: `net x price / pack`, rounded half up |
| above 0 | only `sell` | bought back: cancels the newest units of the item this character sold to a merchant; if that sale is booked already, the difference is proposed as a correction (as in 3.2); if nothing is left of it, the trade is deleted and its records are open again |
| above 0 | none | found, for example in a clam that was opened: nothing |

A purchase counts at the beginning of the visit, a sale at its end.

A correction of a booked sale takes from its trades what they have more than is left of the sale,
at most the units bought back. If the user has already taken them out of the trade, there is
nothing to correct.

**The gold decides.** `sell` and `price` are prices and no proof: the buyback list stays from
merchant to merchant, and goods are used up or found while the window is open. `rise` and `fall`
(spec 12 section 7) say how much can have been sold and bought. When `rise` pays for all lines
below 0 with a `sell` together (half a copper a unit less is enough, because `sell` is rounded),
all of them were sold. Otherwise, when one of the lines costs just as much, that one was sold (the
first, if there are several). If not, they are paid for one after the other, in the order of the
rows, as long as the gold lasts. What is not paid for was used up. None of the visit's sales is
ticked then, and the entry asks whether it was really sold: an addon that sells and repairs at one
moment can make `rise` too small, so the user decides. `fall` pays in the same way for the lines
above 0 with a `price` (bought) or only a `sell` (bought back); what it does not pay for was found,
and the entry of such a line asks whether it was really bought back. Lines the gold pays for take
back their units first, a doubtful one only from what is left; a line the gold pays for counts for
every sale it takes units from, whatever was decided about one of them. A line has one decision:
the correction of a booked sale is booked together with the open sale of which the same line bought
units back, or neither of them, and the page says so. When only the open sale is left out, the
correction stays in the list. A sale from which a doubtful line takes units back keeps them and is
not ticked; when it is booked already, the correction is not ticked. Limit: gold for grey goods and
repairs is in `rise` and `fall` too and can hide such a case.

| Row, crafts in the visit | Result (where no gold is named, it is enough) |
|---|---|
| Wool Cloth -300, sell 33 | 300 sold for 9,900 |
| thread +5, price 10, pack 1; 3 crafts used 15 | 20 bought for 200 |
| potion -1, no price | nothing |
| pearl +3, no price; two pearls were sold the day before | nothing |
| next visit: sword +1, sell 5,000; it was sold for 5,000 before | that sale is cancelled |
| potion -2, sell 25, `rise` 0 | nothing sold |
| robe -10, sell 30, `rise` 90 | 3 sold for 90, not ticked |
| robe -10, sell 30, then cloth -10, sell 33, `rise` 420 | 10 sold for 300 and 3 for 99, both not ticked |
| potion -1, sell 25, then sword -1, sell 5,000, `rise` 5,000 | the sword sold for 5,000, not ticked |
| potion -1, robe -1, both sell 25, then sword -1, sell 5,000, `rise` 25 | the potion sold for 25, not ticked |
| cloth -7, sell 5, and potion -3, sell 5, `rise` 47 | all sold, for 35 and 15 |
| pearl +3, sell 200, `fall` 0; two pearls were sold the day before | nothing, that sale stands |
| pearl +1, sell 100, then sword +1, sell 5,000, `fall` 5,000; it was sold for 5,000 before | that sale is not ticked, the pearl was found |
| pearl +3, price 500, pack 1, `fall` 0 | nothing |

- **Sold** gives a `vendor_sell` row, but only for units the ledger holds, from the character's
  home house first, then Blackwater: 10 sold at 25 each with 6 held gives 6 for 150. The rest is
  loot, as long as no purchase or craft of it turns up (3.8). If the ledger holds none, nothing is
  booked and the row stays open, because the purchase or the craft may come later from another
  computer; it is tried again at every upload and not listed. `fill` applies this, because it
  depends on what else is ticked. A sale out of both houses is two rows; whoever deletes one of
  them in the trade log deletes both, as with a craft; a row that the user has edited stays when
  the other one is deleted.
- **Bought** is booked only when a sale or a craft needs the units (3.8), so food and arrows do not
  fill the ledger.

### 3.8 Missing units

The ledger refuses a sale or a craft of units it does not hold (spec 09 section 3), and gathered
goods never had a purchase. `fill` walks through the trades and the accepted proposals together,
in time order. Before each trade of the addon that lacks units it adds, one second earlier and
only for the units that are missing:

1. `move` between the character's home house and Blackwater (117), at cost; never between
   Alliance and Horde;
2. `buy` from goods bought at a merchant (3.7) by a character of the same home house and not used
   yet, the oldest first, in the house that lacks them, at their own time and price. Such a
   purchase is always booked whole, also when fewer units are missing; the rest stays in stock;
3. for a craft, a reagent on the vendor list: `buy` at the list price (as the craft form does);
4. `adjust` for the rest, note "no purchase known". The page lists these items before the
   booking, one line per item ('No purchase known: 12 Rugged Leather') with the field "cost of
   one"; 0 is the same as empty. It holds for the units that this booking lacks.

Units at cost 0 are free: their whole price is profit. Sold as they are, they count under no
strategy. A craft made from them still counts as `craft` and looks better than its plan, so it
gets no plan link (3.10).

**Guesses are made again.** Rows of 2 rest on a record and have `source = 'addon'`. Rows of 1, 3
and 4 are guesses: `source = 'addon-fill'`. Every booking removes those from the time for which
the records are complete (at most 80 days, section 9) and finds the missing units again in the
same `store.change`. So a purchase or craft that comes later takes the place of a guess, and the
result does not depend on how the records were split over uploads. The rows of 2 and the
`vendor_sell` rows (3.7) are made again in the same way, from their records and with the number
and time of their booking; if nothing of one is needed or held any more, it is not written again
and its record is open. Rows whose records are gone stay: older ones, and all when the user has
deleted the data (section 6). An item for which nothing changes keeps its rows as they are.

A guess with a cost above 0 that the user typed, and any of these rows the user edits in the trade
log, is their statement: it gets `source = 'form'` and stays (`PUT /api/trades/{id}` writes `form`
for a row of the addon). A sale to a merchant of which the user has edited one row is made again
for the other house only, with at most the units it had there; units that went from there once do
not come back. That holds too when the row became "used by me" or an auction. Guesses of one second
stand in the order of the trades that need them.

A trade logged by hand gets units only up to what these rows had given it: what it lacks once they
are out and before anything new is booked. (The sales to merchants count as they are now; if not
even a booking of nothing would hold then, what the trade lacks without them counts.) If a booking
would leave it with less, the latest sale to a merchant before it gives way, first one out of the
same house, then one out of the other house of the pair, last one of the other faction: whose units
those were is a guess, the trade is a statement. If that is not enough, nothing is written and the
page names that trade: usually the same sale is then in the ledger twice.

A sale or craft whose item still has an open purchase or craft before it (no sku yet, a question
not answered, not ticked) is not ticked at the start and says so.

Worked examples:

- 5 units held on Alliance (cost 500) and 4 on Blackwater (cost 360). A sale of 12 on Alliance
  for 2,400, cut 120. Added: `move` 4, `adjust` +3 at 0. Profit: 950 - 500 = 450, 760 - 360 =
  400, 570 - 0 = 570.
- 20 cloth needed for a craft, 12 held (cost 2,400): `adjust` +8 at 0; the product costs 2,400.
- A sale of 10 for 20,000 (cut 1,000) is booked, the next day its purchase of 10 for 15,000: 0
  units held, profit 4,000.
- 10 held on Alliance; a Horde character sells 10 gathered units on 114 for 15,000, cut 750: 10
  still on Alliance, profit 14,250.
- 200 Runecloth bought before the addon and sold on the first evening for 50 g, cut 2 g 50 s:
  field empty: profit 47 g 50 s; 20 s typed as cost of one: 7 g 50 s.

### 3.9 Trades logged by hand

A *hand row* is a trade without a row in `addon_trade` (section 4); rows of a CSV file count.
Each is used once: one that was taken over or kept has its link and is no hand row any more.
Purchases, letters or crafts that add up to one row are one proposal with one answer. It may be
the same trade when side and sku are equal, the house too (if the proposal still asks for the
house, a row on the character's home house or on Blackwater answers it; if it asks for the item,
a row with one of those to choose from), and it lies within 24 hours of the proposal; for a
letter the 24 hours after it count from the moment the letter was first seen (`t` of its record),
because users log a sale when they read it, and the time before it from the posting of the first
auction that the sale took units from, if that is earlier: they can log it as soon as the game
tells of it, days before the letter is written. Equal money goes first, then the nearest in time.

- **The units fit**, in this order: one row and one proposal; one row and neighbouring purchases
  or sale letters that add up to it; neighbouring rows that add up to one letter. Neighbouring
  means following each other in time, first among those of one character and one price, then of
  one character. The answer `take` is ticked beforehand: the rows keep their units, id, plan link
  and note and get the money and the time of the addon (of several purchases the time of the
  first, of several sale letters that of the last; several rows share the money with
  `ledger.core.share`). Planned 10 at 1,000 each, bought 7 for 6,650 and 3 for 2,940: one row of
  10 units, total 9,590, unit price 959, still linked to its plan.
- **They do not fit:** every proposal such a row may belong to names it and asks (those with the
  same price of one first, then the nearest in time); nothing is ticked. With `take` the row gets
  the units of the addon too, and the other proposals ask no more. When several rows are named,
  the answer says which one it means (`row`). Two answers that take the same row, or one that
  takes and one that keeps it, are a 400; `mine` may keep one row for several proposals (five
  letters of one sale that was logged as one).
- An item the user has to search for (section 2) may be any: rows with the same units and the
  same money are named, and nothing is ticked.
- The other answers: `mine` (the row stays as it is, the records count as booked) and `both`
  (another trade: the proposal is booked as well, each purchase, letter or craft in it for itself
  and linked with its own records, and the page asks what that row would have answered).
- A `move` logged together with a purchase (same second, sku and units) takes the new units and
  time too.
- A **craft** logged by hand is a `craft_out` of the same product and house within 24 hours. If
  one entry of 3.6, or entries that follow each other, add up to its units, `mine` is ticked
  beforehand and stands for all of them (10 bags logged once, entries of 4, 3 and 3: no new row).
  If they do not fit, every entry it may belong to asks, and nothing is ticked. The other answer
  is `both`. Whoever wants the addon's numbers deletes their craft first; if the ledger refuses
  that, because the product is sold already, `mine` is the answer, and the stock table (section 5)
  shows what differs.
- All rows of such a craft (its `batch`), and a `move` that was changed with its purchase, get the
  link too; none of them is a hand row any more.

### 3.10 Link to a plan

For a purchase without a link the page may suggest one: an opportunity of that house and sku that
the user could see (their houses, their risk profile or none; spec 07 sections 4 and 6b), generated
in the two hours before the purchase, not a craft, with a price of one unit at or under
`max_buy_price`, and that sells where the character can carry the goods: there, on its home house
or on Blackwater. Of several that were active at the purchase the best `score` counts, as on the
Dashboard: the newest would always be the route to Blackwater, whose plans are made last. If all
had ended, the last that did counts, because the user may have seen it before. When a plan ended is
not stored; but a run replaces all plans that buy or sell in its house (spec 07 section 7), so a
later plan shows it, if its houses are both among those of the first one. For a craft: the user's
newest plan of that recipe (its API id is `ability` [A18]) from the 24 hours before it, unless the
craft used units without a known purchase: its profit would flatter the advice. (A link that was
sent along stays when the user has typed a cost for those units.)

It is never linked by itself, because the link feeds the score of the advice. Above the
purchases stands one line: '5 purchases fit a plan that was active then: link all / none'; each
row can be changed. A ticked link writes `opp_id`, the plan's `strategy` and the `trade_advice`
row, as `POST /api/trades` does. If the plan sells in another house, the purchase is followed by
the `move` there, in the same second and at cost, as with the Dashboard's tick: the advice on
what is held is then that of the house where the goods are to be sold. News that changes the
units of the purchase (3.2) changes its move too. So does the user who edits the purchase in the
trade log, after the Dashboard's tick alike; deleting it deletes both, and one that was in truth
bought where the goods are sold keeps no move. Sold at home after all, 3.8 brings them back.

### 3.11 What is not booked

The page lists it with the reason: item not known yet, deposit not known, not paid out yet,
purchase without a quote or an answer (waits for its letter), craft without a product, without a
reagent row, with a reagent the client does not show or with another product than its recipe's,
goods that left the bags at a merchant and that nobody paid for, a letter taken before the game
had loaded its units, total or goods (`part`).

## 4. Booking

A proposal has a `key` (kind and first deciding record id), the ledger rows, the records it rests
on and, if needed, questions. `rev` is a hash of all proposals, the stock table and the gold.

`POST /api/addon/book` takes

```
{"rev", "answers": {"<key>": {"do": "book" | "leave", "house_id", "sku_id",
                              "hand": "take" | "mine" | "both", "row": trade id, "opp_id"}},
 "costs": {"<house_id>:<sku_id>": copper for one unit},
 "stock": {"<sku_id>": {"do": "used" | "lost" | "add", "cost": copper for one unit}},
 "wallet": true | false}
```

`leave` never proposes it again; for a purchase the page calls it "For me": it never becomes
stock and does not use the budget. A key that is missing stays open. A proposal booked without
the answer to its question is a 400 that names it, unless a trade logged by hand takes its place
(`take`, `mine`). Questions with the same cause (the same visit, the same name) are asked once,
and the answer holds for all of them.

In one transaction under the ledger's lock (`store.LEDGER_LOCK`): make the proposals again; if
the `rev` differs, 409; remove the old guesses, find missing units, `store.change`; link the
rows to their records; mark the records. If the ledger refuses, nothing is written and the
reason is shown. After a 409 the page loads the list again and keeps the answers of all
proposals that have not changed.

`POST /api/addon/book?dry_run=true` takes the same body, writes nothing and answers all rows it
would write, those of `fill` marked with their reason, or the ledger's refusal. The page shows
them before "Book 42 entries".

**Decisions.** Only the records a row is written from are marked: for a purchase its `buy_ok` or
`bid_ok` and its letters; for a sale or a lost deposit the letter; for a craft its `cast`s; for a
merchant the row of the visit and the rows that bought units of it back. `session`, `post`,
`post_ok`, `own`, `notice` and `gold` never carry a decision, because one posting serves several
sales; units that booked letters took from a posting stay taken. Rows of `fill` are linked to the
record of the trade that needed them, goods bought at a merchant (3.8, rule 2) to their own row of
the visit. Every record marked as booked is linked to at least one trade; one of a kind that
carries a decision, and that comes in and already has a row in `addon_trade`, is stored as booked.
When a correction leaves nothing of a trade, its record is linked with the other trades of that
sale or purchase; a line of buying back on which no row rests any more is open again.

```sql
-- migration 0023_addon.sql
CREATE TABLE addon_character (
    guid TEXT PRIMARY KEY, user_id INT NOT NULL REFERENCES app_user ON DELETE CASCADE,
    name TEXT NOT NULL, faction TEXT NOT NULL, house_id SMALLINT NOT NULL, include BOOL NOT NULL,
    state JSONB);
CREATE TABLE addon_record (
    user_id INT NOT NULL REFERENCES app_user ON DELETE CASCADE, record_id TEXT NOT NULL,
    guid TEXT NOT NULL, ts timestamptz NOT NULL, kind TEXT NOT NULL,
    payload JSONB,                                          -- NULL: content dropped (section 1)
    decision TEXT CHECK (decision IN ('booked', 'left')),   -- NULL: open
    PRIMARY KEY (user_id, record_id));
CREATE TABLE addon_trade (
    trade_id BIGINT NOT NULL REFERENCES trade ON DELETE CASCADE,
    user_id INT NOT NULL REFERENCES app_user ON DELETE CASCADE, record_id TEXT NOT NULL,
    booking INT NOT NULL, booked_at timestamptz NOT NULL DEFAULT now(),
    before JSONB,                   -- for "Undo": NULL: this booking wrote the trade; {}: it only
                                    -- linked it; else its old time, units, unit price, total, cut
    PRIMARY KEY (trade_id, record_id));
CREATE INDEX ON addon_character (user_id);
CREATE INDEX ON addon_record (user_id, ts);
CREATE INDEX ON addon_trade (user_id, record_id);
```

**Undo.** Each booking has a number (`addon_trade.booking`). "Undo" beside the last bookings
(`POST /api/addon/undo`) takes one back in one `store.change`: the trades it wrote are deleted,
those it changed (hand rows and corrected trades) get back the time, units, unit price, total and
cut it had found, those it only linked (`mine`) stay, its links are removed, `fill` runs again, and
its records are open again. The kind that the user has given such a trade since stays: goods they
used themselves keep units below 0, and only a sale gets its cut back. What later bookings or the
user changed on these trades is undone with it, and those records are open again too; so is a
correction of them that was left out. What was left out in that booking stays left. If the ledger
refuses (a later trade needs the units), or if a trade logged by hand would then lack units that it
has today, nothing changes and the page shows the reason.

Only a booking whose trades all lie in the time for which the records are complete (at most 80
days, section 9) can be undone. An undo does not write a trade again that the booking had deleted
(a sale to a merchant that was bought back): its records are open, and the list proposes it.
Numbers are used again after an undo, so the request names the time of the booking too, and a
wrong one is a 409. Rows from the stock table stay; they are deleted in the trade log. The gold
entry stays too, until a newer one takes its place.

Records that were left, and booked ones whose trades were deleted by hand, stand under "Not
booked" with "Put back" (the same endpoint with their keys). That is how a corrected rule runs
over the same records: undo, look, book.

| What happens | Result |
|---|---|
| the same file twice | 0 new records, the same proposals |
| book, then the same file again | nothing is proposed |
| two uploads of one file at the same moment | every record once |
| the user deletes an imported trade, uploads again | it is not proposed again |
| the user edits an imported trade, uploads again | the edit stays |
| the user deletes the stored data (section 6), uploads again | nothing that stands in the ledger is proposed; what was left, or deleted in the trade log, is asked again |
| a booked purchase, its letter uploaded a day later, 91 days pass | nothing is proposed |
| two computers saw the same two equal sale letters | 2 sales, not 4 |
| the second computer saw three of them | 3 sales |
| two equal sales 40 seconds apart, each seen on one computer only | 2 sales |
| an older file was put back, three letters still in the box are recorded again | 3 sales, not 6 |

For the last four rows: equal letters (one character; the same content as in spec 12 section 6,
with the goods (item, `bonus_key`, units) in place of the subject, and names only when both clients
speak the same language; ends of life at most 10 seconds apart) from sessions that did not know
each other count once, paired one to one, unless one of them was taken (`taken`, or a letter with
`part` at the time of its record) before the other was first seen. Sessions do not know each other
when they come from different files (`db`), or when the `prev` of the later one, followed back from
session to session, does not lead to the earlier one (an older file was put back). A session
without a header on that way counts as known: it is older than 80 days. Where they know each other
the addon has already done it, but not for a letter with `part`, which was gone before it could
compare: that one counts once with an equal one there, too, as long as no `taken` names it.

## 5. Stock and gold

**Stock.** For every sku: units in the ledger over all houses against units in the game over all
included characters. The houses are taken together, because bags belong to a character and not to
a house. The ledger keeps units until their letter is booked. So the game side counts, beside
bags, bank and the goods in letters as last seen (without those of a letter that waits for a
payment, spec 12 section 8), also

- the units of own auctions that no letter has settled yet: running, ended, sold and waiting for
  the money, or posted after the last look;
- the units of purchases whose letter has not been seen (3.2).

Both stop counting when the mailbox was read more than a day after the auction's end or the
purchase and no letter had come, because some never come [A13].

Each character is shown with the time of its last look and with what was never read or did not fit
(`more`). An item with an open proposal shows its numbers but no difference (a sale to a merchant
that is not listed, 3.7, does not count). No difference is ticked beforehand. Beside missing units
stands: 'Sent to another of your characters? Open the mailbox there first.' and 'Put into the bank
right before you closed it? Open it once more.' Beside more units than the ledger has, and always
beside the gold: 'Taken out right before you closed the mailbox or the bank? Open it once more.'
The server's answer to the last click can come after the window has closed (spec 12 section 8, "The
last moment").

When a character was looked at more than ten minutes after its newest record here, the rest of
its records is still to come (section 1, Memory) or was in a damaged part. Then there is neither
a table nor a proposal for the gold, and the page says why.

| Ledger | Game | Difference |
|---|---|---|
| 30 Alliance, 10 Blackwater | 12 bags, 5 bank, 10 on their way | 13 too many in the ledger |
| 20 | 20 in the bags, all posted, logout | none |
| 10 | bought live, letter not seen | none |
| 20 | 12 running, 8 sold, money letter not come | none |
| 40 | all mailed to an own character who has not opened the mailbox | 40 too many, not ticked, with the hint |

Too many in the ledger, the user's home house first (`home_house`), then the others: "Used by me"
writes `adjust` -13 with the total equal to the cost of these units, so the profit is 0; "Lost"
writes it with total 0, a loss. Goods the game shows and the ledger does not know stand in a list
of their own ("Not in the ledger"), open at the first import and closed afterwards; "Add" writes
`adjust` on the home house of the character who holds most of these units, note "stock count",
with the cost of one that the user types, 0 by default. All three get the time of the reading, or
of the item's last trade when that is later. The difference is counted again when it is booked,
after the missing units were found; if it is gone then, no row is written.

**Gold.** Proposed wallet entry = gold of all included characters + the money in their auction
letters (a sale counts from its letter on) + the deposits that are still out, as far as known: of
every own auction counted under "Stock" the part for the units no letter has settled yet,
`paid - share(paid, settled, posted)` (the ledger has no row for a deposit that is out: it comes
back with the letter or is booked as `deposit_lost`). 120 g and 35 g, 8 g in letters, 30 s in
deposits: 163 g 30 s. 20 posted with a deposit of 900, a sale letter for 8: 540 count. The entry
gets the time of the newest reading of gold or mailbox, not of the click, and is proposed again
as soon as a reading is newer than the last entry of the wallet. The line names each character
with the time of its last look and says: 'Characters not played since the addon was installed are
missing, and their gold with them: tick this once all of yours are here.'

## 6. API and page

All endpoints need the login; the admin's view of another user (`?user=`) shows nothing of this
section.

| Endpoint | Purpose |
|---|---|
| `POST /api/addon/upload` | body: the saved file; stores records and states; answers counts (new, known, changed, skipped, too old, left over, damaged parts), characters |
| `GET /api/addon/inbox` | `rev`, characters, missing records and the time since when they are complete (section 1), proposals, not booked, stock, gold, last bookings |
| `GET /api/plan`, `GET /api/positions` | new field `addon_ts`: time of the user's newest record, for the line on Dashboard and Inventory; null without one and with `?user=` |
| `POST /api/addon/book` | section 4; with `?dry_run=true` nothing is written |
| `POST /api/addon/undo` | `{"booking", "at"}` or `{"keys"}` (section 4) |
| `PUT /api/addon/characters/{guid}` | `{"include"}` |
| `DELETE /api/addon/data` | delete all records, states and characters of the user; trades and their links (`addon_trade`) stay |
| `GET /api/addon/download` | the zip (spec 12 section 11) |

The exact fields stand in `frontend/src/lib/api.ts` (`AddonInbox` and the types around it).

**Page** `/inventory/import`, opened by "Import" on the Inventory page, with the tabs "Addon" and
"CSV file" (the import that exists). The Addon tab, from top to bottom: how to get the addon (once
data has arrived it is closed and stands below the characters), drop the saved file (the page shows
where it lies [A21]), characters and a line to delete the data, proposals in groups (questions
first, then purchases, sales, crafts, vendor, lost deposits, corrections, no purchase known),
stock, gold, not booked, last bookings ('42 entries, 24 Dec 22:14', with "Undo").

- Each group has one line per item ('Silk Cloth: 12 sales, 240 units, 8g 40s'); a click opens
  the single entries.
- Everything without a question is ticked from the start, and a question with a preselected
  answer counts as answered. Exceptions: 3.7 (gold that does not cover the visit), 3.8 (an open
  purchase before it), 3.9 (units that do not fit), stock, and the gold: only the user knows
  whether a character is missing in it, and a wallet that is too low makes the plans too small.
- A purchase has three answers: "Book" (chosen beforehand), "For me", "Later". A line with several
  entries has the same three once more for all of them; "Book" leaves out what asks something until
  its question is answered.
- One request books everything, because writes are limited to 60 a minute. The button names what
  it sends ('Book 42 entries, 2 stock corrections and the gold') and is there for each of the
  three alone.
- After a booking the page says what was booked and what is still in the list.
- What the user has chosen stays when the list comes anew (after an upload, a booking, an undo or
  a change in the trade log), as long as the list still offers it.
- After the first upload, Dashboard and Inventory show 'Trades from the game up to 24 Dec
  22:14', with "Import", because stock, budget and sell advice are as old as the last upload.

Help article `addon`: every evening open the mailbox on each character that sells, log out or
type /reload, then drop the file. Goods from before the addon cost nothing until you type what
you paid: in the field "cost of one" for what is sold already, in the list "Not in the ledger"
for what you still have. You can still tick a purchase on the Dashboard while you play; the
import then only corrects its numbers. `inventory` and `faq` change too, and `whats-new` gets an
entry.

## 7. Other uses of the records

**Sales check (spec 11 section 6).** Today it takes the 24 hours before a sale was logged, and
what a user sold of an item at one price on one day counts as one sale. With the addon:

- The time of a sale is that of its linked records (3.4): the notices, else the sold `own` rows
  (`t + left` - 1 hour). The window is the interval between two snapshots that holds it and one on
  each side; one letter can pay for several sales, and then its window reaches from the first to the
  last of them. The sale is left out when a snapshot of its window is missing. The 24 hours and
  `MIN_SNAPSHOTS` = 12 stay for rows logged by hand.
- Without a link, the letter of a single piece still has the time of its sale. That of goods that
  stack has the time at which the mailbox was opened [A13], which says nothing about the sale: it
  stays out.
- Sales of one item and house in the same interval count as one sale, units and totals added:
  ten buyers of one posting are not ten proofs.
- One query for all sales instead of one per sale, because an import can bring hundreds.

**Auction by auction** [A10]. An own auction is followed by its id through the archive of
normalized snapshots, and the class the lifecycle gives it (spec 04 section 4) is compared with
the letters. Table: sold, expired, cancelled against `sold_certain`, `sold_likely`, `ambiguous`,
`expired`, `cancelled`, "never in a snapshot" (an answer, not a miss: goods that sell within the
hour). Shares from 30 auctions on. `lifecycle.transition` also returns the class of each
vanished auction and the ids of partly sold ones; the flows do not change, so `PIPELINE_VERSION`
stays. `fah addon-check --auctions`, run by hand in a container of its own like `fah backtest`,
replays the archive once and prints the table; its numbers go into FACTS.md. No table in the
database and no page. The archive keeps `RAW_RETENTION_DAYS` (30 on the VPS while P18 runs, 14
by default).

**Report.** `fah addon-check [--user NAME]` compares the stored records with what FACTS.md section
4b does not know for certain [A2, A3, A5, A6, A10, A12, A16, A17, A19, A29]. It only reads, and it
takes the records as if nothing had been booked yet. Where nothing was compared it says "nothing to
compare" and not "0 different"; what it left out is counted, with the reason. It begins with what it
rests on: the records of the included characters that still have their content, from when to when,
how many are missing (section 1), and how many characters do not count here. Then it counts:

- **Purchases** by where they were seen: live, in letters, or both. Letters "say otherwise" when
  their total is not the one that the game had named before [A3]. One in letters alone is one that
  the addon missed [A2], unless a bid below the buyout explains it: the server never answers those.
- **Posts** with all, some or none of their ids, or refused, those of several pieces also by
  themselves [A5]; ids without a post, which went past our hook [A2]; ids that came after the window
  had closed [A5].
- **Own auctions** by duration and outcome, and what the game names for a cancellation [A29].
- **Houses** of visits, and those of letters by the rule that found them; the senders of invoices
  that are none of the three houses [A12].
- Sessions with and without `end`, and the errors that the addon recorded.

Then it compares and lists the differences:

- **Vendor prices** [A19]. What merchants paid against `item.vendor_sell`, because the vendor flip
  (spec 07 section 4) buys up to that price.
- **Deposits** (spec 05 section 3). What the game named at each post against the formula, per house
  and duration. "Equal only when rounded down" confirms the rounding; an equal deposit of 1 copper
  says nothing about the rate. If merchants paid another price than the item data say, a difference
  names it, with what the formula gives for it. For goods that do not stack the game names the
  deposit of one piece. That `n` auctions cost `n x deposit(1)` [A6] shows in the gold of their
  visit; spec 05 and its users (`fees.sale_plan`, `backtest/sim.py`) get that rule once our own
  posts confirm it. For the 1,000 Linen Cloth of each visit (`probe`) the report says whether the
  formula of a faction house or that of Blackwater fits, whichever house the visit was taken for
  [A16].
- **Gold.** What left the purse at each visit (`gold`) against what the game had named there:
  purchases, bids, deposits, cancelling [A29]. Where they differ, the game took another price than
  it had named, or the addon missed something (check C8). A visit counts as different only when its
  records are whole: no number missing, clicks and answers that match, every price known, no series
  of posts that broke off, and two seconds between the last click and the close, because the client
  hears of the gold a moment later.
- **Own auctions** [A10, A17], per house. Their item, bonus ids, units and price against the first
  of the three snapshots after the post that has their id. Fewer units there are no difference: some
  were sold. An auction that no snapshot has was "perhaps sold before", because no letter says which
  of several was sold; when every auction of that item came back, it is "not there though it came
  back unsold", which speaks against the ids or the house. The ids of quick posts can be mixed up
  (3.3). So the report blames the game only where the game itself had named the goods with the id
  (in an `own` row, or in the `post_ok` of goods that do not stack), and says "perhaps of another
  post" elsewhere.
- **Time to act (`STALE_FILL`, spec 07).** From `trade_advice.snapshot_ts` to a purchase linked to
  a plan, else from the newest snapshot of the house that the tool had by then. The value of
  `STALE_FILL` stays with `fah tune`.

With `--file PATH` it reads a saved file without a database. It prints the sessions with their gaps
and the purchases, postings, sales and lost deposits, for the user to compare with the letters in
the game, then the counts, the `probe` and the gold; `--records` adds every record. Characters have
numbers and no names, because the user shows the output to others.

## 8. Later: TSM history (not in version 1)

TSM has kept sales and purchases since launch [A24], without house, cut, deposit and crafts: in
the ledger crafted goods would show their whole price as profit. It would serve the sales check
only, which looks back 60 days, so sales from 2026-12-15 on are useful until 2027-02-13. If the
user wants it: own table `tsm_sale(user_id, line_key, ts, house_id, sku_id, qty, total, PRIMARY
KEY (user_id, line_key))`; `line_key` = hash of the line plus a running number among equal
lines, so a second import adds nothing. The listed price of one unit is the smallest whole `g`
with `floor((q*g - floor(q*g*5/100)) / q + 0.5)` = TSM's price; total = `q*g`, cut =
`floor(total*5/100)`.

| TSM: units, price each after the cut | Total | Cut |
|---|---|---|
| 20 at 95 | 2,000 | 100 |
| 1 at 6,378 | 6,713 | 335 |
| 3 at 47 | 147 | 7 |

## 9. Privacy and keeping

- No other player's name anywhere. A test unpacks every fixture and fails on names, GUIDs or
  account folders that are not on the list of invented ones: the repository is public.
- The admin sees another user's ledger as before, not the records.
- Records are kept 90 days, then deleted by the daily maintenance
  (`collector/maintenance.run_daily`), a session as a whole by the time it began, so that no
  record loses its header. Uploads skip sessions that began more than 80 days ago, so a deleted
  record cannot come back. Nothing is proposed for a time more than 80 days ago or, once sessions
  have lost their content (section 1), before the time since when the records are complete: the
  record that says it is booked may be gone. The trades stay.
- Tables per user, so `db/backup.py` (`KEY_TABLES`), spec 02 sections 5 and 7 and the marker row
  of `tests/test_devdata.py` change with the migration.

## 10. Shopping list for TSM

A button "Copy for TSM" stands beside "Copy shopping list" (daily plan and Flips) and takes the
same lines (`purchases` and `merge` of `lib/opportunities.ts`): reagents of crafts are in (in the
daily plan those that are not held, spec 07 section 6), vendor goods are out, an item that occurs twice is one entry with the units added and the higher
limit, keys `sku:` (gear with a suffix) are left out and counted. One text per buying house. The
text goes into the search box of TSM's Shopping tab [A27]: one entry per item, joined with `;`,
each `i:<item>/<limit>/x<units>`. The limit is the price for one unit in whole gold, silver and
copper, without the parts that are zero. It is a search and buys nothing.

The clipboard holds one text, so rows that buy on several houses give a button for each,
"Copy for TSM: Alliance" and so on, always in the order of the house ids. After the click a
message says how many items were left out and why; if nothing but such gear is to be bought on
that house, nothing is copied. Until check C8 has confirmed the format, only the admin sees the
button (spec 09 section 2, "As built in P18").

| To buy | Text |
|---|---|
| 200 of item 2589 at or below 1,250 copper | `i:2589/12s50c/x200` |
| 100 of item 4306 at or below 12,000 | `i:4306/1g20s/x100` |
| 10 of item 2589 at or below 45 | `i:2589/45c/x10` |
| the first two together | `i:2589/12s50c/x200;i:4306/1g20s/x100` |

No space, no line break and no `;` at the end: one part TSM cannot read refuses the whole text.
An item the game has not loaded yet is answered with "The specified item was not found";
searching again helps.

## 11. Tests

- Every table and example of this spec is a test.
- Two tests run whole evenings through addon, file, upload and booking. One of them is the evening
  of play in the phase file of P18, step by step.
- **Simulated evenings:** a small game that knows the truth (several characters and professions,
  partial and merged sales, price cuts, goods mailed between own characters, gathered goods,
  crafts, merchants, letters taken days later, uploads in the middle of a purchase, two computers,
  trades also logged by hand, proposals left open) plays random evenings; total gold, units and
  profit per item must equal the truth. Some evenings do not hold the answer: in about 1 of 100
  runs `deposit_lost` may differ (several auctions of one item come back at once, at the
  maintenance or because the player cancels them, while the letter of a sale is on its way; the
  addon missed a posting; or a `cancel` is uploaded after its letter), the cost of some units
  (goods bought back at a later visit), or what a hand row stands for (it fits two entries, or the
  ledger refuses the booking and names it, 3.8). With goods used up or found while a merchant's
  window is open it is about 8 of 100.
- With the same allowance, the result does not depend on how the records are split over uploads.
  (A difference of 2 copper in the profit of an item is none: a total is shared over other lots.)
- **Files made by hand** must not stop the import for everybody: thousands of equal letters,
  thousands of purchases in one minute or a `prev` that points at itself take seconds, and
  records that lack any field outside `NEEDED` make nothing crash.
