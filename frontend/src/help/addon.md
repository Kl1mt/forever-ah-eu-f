# The in-game addon

It writes down your trades while you play, so that you do not have to log them by hand.

You can still log trades by hand, see [Inventory](/help/inventory#log): when the addon saw the
same trade, the import asks or recognizes it and does not count it twice.

## What it writes down {#what}

For each of your characters:

- what you buy at the auction house, and the bids you win;
- what you post, with the deposit, and what sold, expired or was cancelled;
- what you craft, with the reagents it took;
- what you sell to a vendor, and what you buy from one;
- your stock (bags, bank and letters) and your gold.

It does not write down trades with other players, letters with payment on delivery, the
guild bank, grey and soulbound items, what you loot or gather, and what you disenchant.
Goods you looted or gathered show up when you sell or use them, see [below](#cost).

## What it never does {#never}

The addon only watches. It never buys, bids, posts, cancels or searches, and it never takes
or deletes a letter. It never stores another player's name or anything from the chat. It
asks the game for one thing by itself: the list of your own auctions, at most once each time
you open the auction house.

What it writes stays on your computer until you drop the file into the tool. Nothing gets
into your ledger until you press "Book" there.

## Installing it {#install}

1. Press "Get the addon" on [Inventory](/inventory). You get a zip file that holds one
   folder, `ForeverAHTrader`.
2. Unpack that folder into `World of Warcraft/_forever_/Interface/AddOns`. If there is no
   such folder yet, make it.
3. Close the game and start it again.
4. Open the list of addons from the game menu. "Forever AH Trader" must be in it, with a
   tick.
5. Type `/fah` in the chat: the addon answers with its version.

A new version goes the same way: put the new folder in place of the old one. What the addon
wrote down so far lies in another folder and stays. After a patch of the game the list may
call the addon out of date, and then it is not loaded. Allow out-of-date addons at the top
of that list until there is a new version here.

## Every evening {#evening}

1. Play as usual. `/fah` shows, to you alone, how much the addon wrote down today and its
   last five entries: a quick way to see that it catches your trades, also those you make
   with another addon. If it warns of errors, some trades may be missing.
2. Open the mailbox on each character that sells. A sale is booked from its letter, so the
   addon must have seen the letter. You can take your letters as always.
3. Log out, close the game or type `/reload`. The game writes the file only then; when it
   crashes, what happened since the last time is lost.
4. Press "Import" on [Inventory](/inventory) and drop the file on that page. Each game
   account has its own file, on each computer you play on:
   `World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables/ForeverAHTrader.lua`
   Upload them all before you book: one file can explain what the other one shows.
5. Answer the questions at the top, look over the list, and press "Book".

You can skip an evening, the file keeps what you did. Dropping the same file twice books
nothing twice.

You can still tick a purchase on the [Dashboard](/) while you play. The import then only
corrects its numbers.

## The list on the import page {#list}

One line per item; open it to see its single entries. What is certain has its tick already.

- **Questions** come first: which auction house it was, which item a letter means, or whether
  an entry is a trade that you logged yourself. The entries of an open question are not
  booked. If no answer fits, leave the entry out in the list.
- **Three answers for each entry.** "Book" puts it into your ledger. "For me" (for a sale or a
  craft "Leave out") takes it off the list without booking it. "Later" leaves it there. What
  you sold or made from a purchase that stays open waits with it. Above the entries of an open
  item, the same three answer for all of them at once.
- **"link all / none"** above purchases or crafts: these fit a plan that the tool showed you
  then. Link those you made because of it, and "Advice" on [Inventory](/inventory) compares
  the plan with what they brought. The numbers of the trades stay the same. Goods that the
  plan sells in another house then count as carried there. The link also tells the
  [daily plan](/help/dashboard#plan) that you bought goods to resell them. Without it they count
  as goods for your crafts.
- **"Check"** shows every trade that "Book" would write or change, and writes nothing.
- **Stock.** Where the ledger has more than your characters hold, say "Used by me" (no profit
  and no loss) or "Lost" (a loss). The mailbox and the bank count as you last opened them.
- **Gold.** Tick it, and the gold of all your characters becomes the gold you have. It has no
  tick beforehand, because a character that you have not played since you installed the addon is
  missing in it: log in to each of them once.
- **Dates.** A purchase has the time of your click. A sale has the time of its letter, and for
  goods that stack the game writes that letter when you open the mailbox.
- **"Undo"** beside one of the last bookings takes it back, but not the gold and not its stock
  corrections: delete these in the ledger on [Inventory](/inventory). "Not booked" says what
  is not in the list and why; what you left out can be put back there.
- **"Delete the addon's data"** stands under your characters. Your trades stay.

## Goods without a known price {#cost}

Goods from before the addon, and goods you looted or gathered, cost nothing until you type
what you paid. Until then their whole price counts as profit. There are two places to type
it on the import page, always as the cost of one:

- "No purchase known", for what you have sold or used already;
- "Not in the ledger", for what you still have.

Write it as `20s` or `1g 50s`: a number alone is [gold](/help/faq#typing-gold).
