# Getting started

Set the tool up in a few minutes and know where to look first.

## What the tool does

It reads the auction houses of the realm from Blizzard's data once an hour, keeps the
price history, estimates what sells, and suggests what to buy, craft and sell, and when.
It only reads and advises: you do every trade yourself in the game.

Every suggestion is a limit order: *buy up to N at or below X, list at Y for D hours*. The
[Dashboard](/help/dashboard#reading-a-plan) article walks through one with real numbers;
[how recommendations work](/help/how-recommendations-work) says how the numbers are made.

## Finding your way {#shell}

The pages are in the navigation on the left; on a phone the main ones sit in a bar at the
bottom and "More" holds the rest. The bar at the top has two things:

- **Search.** Press Ctrl+K (Cmd+K on a Mac), or click the search bar, and type part of an
  item's name, a page or a help topic. The arrow keys move, Enter opens.
- **Data age.** How old the newest snapshot of your home auction house is, and when the
  next one is expected. Snapshots come about hourly. An open page refreshes by itself
  when the next one has been processed, so you never need to reload.

## The setup steps {#steps}

The setup wizard asks for these once; you can [open it again](/welcome) at any time, and
change every value later in [Settings](/settings).

1. **Home auction house and time zone.** The house you trade on: {{house_111}},
   {{house_114}} or {{house_117}}. Lists and the daily plan use it. Times are shown in your
   time zone.
2. **Budget and risk profile.** The budget is the gold you are willing to tie up in
   trades: the stock you already hold counts, the daily plan spends only the rest, and
   one item never takes more than your profile's share of it. Leave it empty while you do not want a limit. The profile sets
   which items are traded and the minimum return:
   - *conservative*: tier {{tiers_conservative}}, at least {{roi_conservative}} return, at
     most {{position_conservative}} of the budget in one item;
   - *balanced*: tiers {{tiers_balanced}}, {{roi_balanced}}, {{position_balanced}};
   - *aggressive*: tiers {{tiers_aggressive}}, {{roi_aggressive}},
     {{position_aggressive}}.

   Start with conservative and small amounts: the advice has not yet been tested on past
   prices. The [tier](/help/glossary#tier) says how often an item sells.
3. **Characters and professions.** Each character with its house, professions and skill. The
   Crafting page and the daily plan use the best skill in each profession among your characters
   on your home house and on Blackwater (goods of the other faction do not get there), and
   trades on [Blackwater](/help/flips#blackwater), which are off at first, need a character on
   both houses.
4. **Gold and messages** (optional). The gold you have now, the time the daily plan
   message arrives, and whether your alerts go to your Discord channel (the admin sets
   one up for each user).

## Your first day {#first-day}

The Dashboard lists the steps still open, and three first actions:

- **Read today's plan** on the [Dashboard](/help/dashboard): what to buy, craft and sell
  today within your budget.
- **Log your first trade** when you buy or sell something the tool suggested, so your
  positions, profit and sell advice are right. See [Inventory](/help/inventory).
- **Set your first alert**, for example when an item drops below a price. See
  [Alerts](/help/alerts).

## When the history is short {#history}

The tool needs history before it trusts a number. In the first days you see prices, order
books, vendor flips and crafting at today's prices; estimated sales and liquidity tiers
follow after about {{tier_min_hours}} hours, fair value after {{fv_min_days}} days, daily
price patterns after {{min_daily_days}} days and weekly ones after {{min_weekly_days}}
days. The Dashboard's "Price history" card shows where the tool stands. Until then a
number built on too little shows as "not enough history", and some lists stay empty.

## Settings {#settings}

[Settings](/settings) holds everything the wizard asked, plus sub-crafting (whether a
recipe may use reagents you craft yourself), your password, and the alert settings
(quiet hours, daily plan times, the digest, Discord). Each user has their own settings;
nobody else sees them.

Logging out ends your login on every device you use, not only on this one. If the
server cannot be reached at that moment, the page says "Could not sign out": you are
still signed in, so try again before you leave a shared computer. A new
password does the same for the other devices. To set a new password you type the
current one; after five wrong tries the app refuses more for a while, as at the login.
