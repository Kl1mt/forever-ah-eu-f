# The in-game addon

It writes down your trades while you play, so that you do not have to log them by hand.

**In trial.** Only the admin gets the addon for now, and it still has to show in the game
that it catches everything: look at each entry before you book it. Everybody else logs
trades as before, see [Inventory](/help/inventory#log).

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
2. Unpack that folder into `World of Warcraft/_forever_/Interface/AddOns`.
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
4. Press "Import" on [Inventory](/inventory) and drop the file on the tab "Addon". Each game
   account has its own file:
   `World of Warcraft/_forever_/WTF/Account/<account>/SavedVariables/ForeverAHTrader.lua`
5. Look at the entries, answer the questions, and press "Book".

You can skip an evening, the file keeps what you did. Dropping the same file twice books
nothing twice.

You can still tick a purchase on the [Dashboard](/) while you play. The import then only
corrects its numbers.

## Goods without a known price {#cost}

Goods from before the addon, and goods you looted or gathered, cost nothing until you type
what you paid. Until then their whole price counts as profit. There are two places to type
it on the import page:

- "cost of one", for what you have sold already;
- the list "Not in the ledger", for what you still have.
