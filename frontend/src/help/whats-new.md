# What's new

Changes you can see, newest first.

## 2026-12-29 · An addon that writes down your trades

- **No more logging by hand.** "Get the addon" on [Inventory](/inventory) downloads an addon for
  the game. It writes down what you buy, post, sell, craft and sell to vendors. In the evening you
  drop its file on [Import](/inventory/import), look over the list and book it with one click. It
  only watches: it never buys, posts or cancels anything. How to install it and what to do every
  evening is under [The in-game addon](/help/addon).
- **One answer for all entries of an item.** Open an item in the list, and "Book", "For me" and
  "Later" above its entries count for all of them: useful when you bought the goods in five steps
  for yourself.
- **The gold waits for your tick.** Characters that you have not played since you installed the
  addon are missing in it. Tick it when all of yours are there.
- **Cancelled auctions are recognized.** The game does not name the auction when you cancel one, so
  the import took it for one that sold. A sale is now matched with the right one of several
  postings as well.

## 2026-12-29 · The rest of a deal keeps its gold

- **Bought half of a deal? The plan still counts the other half.** When a deal was as large as your
  risk profile allows for one item and you logged a part of it, the rest stayed in the plan but took
  nothing from your budget. Another deal came in for the same gold, and buying both went beyond the
  budget. Now the rest takes what it costs. More under [The daily plan](/help/dashboard#plan).

## 2026-12-29 · Goods for a craft count once

- **Buying the reagents no longer pushes a craft out of the plan.** They counted against your
  budget twice: as stock you hold and as the cost of the craft. When a plan used most of the
  budget, its crafts could vanish while you bought for them, and their reagents turned up under
  "Sell", often below what you paid. Now a craft takes from the budget only what you still have to
  buy. More under [The daily plan](/help/dashboard#plan).
- **The more you hold for a craft, the earlier it comes.** A craft now counts with what it earns on
  the gold that you still have to spend for it. Before, the next prices could bring a new deal in
  and push out a craft for which you had bought everything. Once you hold the goods for half of a
  craft, the plan may even go up to 5% beyond your budget to finish it.
- **No room left in the budget? The plan uses up what you hold.** It makes as many of a craft as
  you have the goods for and marks the row "resized".
- **The shopping list leaves out what you hold.** An opened craft of the plan says how many of
  each reagent you still have to buy. "Copy shopping list" copies only those, and the daily message
  says what they cost.
- **A craft that you logged comes off the plan** until the next snapshot, one with a cooldown until
  a character is ready again. The other rows stay, also when you make and log the reagents one by
  one. Before, the plan asked for a craft without a cooldown once more, with all its reagents, and
  other crafts shrank or dropped out.
- **"I crafted this" takes the goods of the plan.** When you smelt bars for sale and hold ore for a
  transmute, logging the transmute from the plan uses the ore and leaves the bars. That holds until
  the next snapshot; from then on finished bars are used first.
- **What you bought to resell brings no new craft into the plan.** It is for sale. From the next
  snapshot on, a craft that is in the plan anyway uses some of it instead of buying, and one that
  waits for its cooldown keeps what it needs.

## 2026-12-28 · Crafts with a cooldown, from the plan to the log

- **As many crafts as your cooldowns allow now.** The daily plan, Flips and alerts said
  "Craft 4 × Transmute: Arcanite" to somebody with two alchemists, because they counted the
  next cast two days ahead. Now they say 2, one for each character, with the reagents and the
  profit of those 2. The same goes for every recipe with a cooldown.
- **The plan knows which cooldowns are running.** Log a transmute with "I crafted this", and it
  leaves the plan until the character is ready again. Below the crafts, on the recipe's page and
  on an empty Flips page you read until when, and whether your log or the addon says so. More
  under [Running cooldowns](/help/crafting#cooldowns).
- **The plan no longer sells what its crafts need.** Reagents for a craft of the plan, or for one
  that waits for its cooldown, stay off the sell list. A line below it says what is kept.
- **"I crafted this" does more.** It opens with the number of the plan. If you smelted the bars
  yourself, it logs the smelting along with the transmute and says so, instead of refusing it.
- **The tool knows the skill that the transmutes need.** An alchemist below it no longer counts.
- **Only characters who can trade on your auction house count for its crafts:** those on your home
  house and on Blackwater. Check the house and the skill of yours in [Settings](/settings).
- **No more crafts than buyers take.** What your characters made in the last two days now counts
  against it, so the plan does not offer the same craft to the next alchemist when one is enough.
- **The shopping list on a recipe's page** is for the crafts that are recommended now, and its
  heading says for how many.
- **"Advice against outcome"** on [Inventory](/inventory) showed too high a prediction for crafts
  that make several units at once. It is right now, for old trades too.
- **A craft you logged by mistake and deleted** is open again in the plan, not ticked.
- **Narrow windows and large letters:** the figures at the top of the plan no longer run into each
  other, and "I crafted this" stays inside a phone's window.

## 2026-12-26 · Lost deposits have their own column

- **"Realized profit" shows the lost deposits.** The tables by item and by strategy on
  [Inventory](/inventory) have a column for them. The profit has always counted them; now you
  can see why it is lower than what the ledger shows for your sales.
- **Charts say gold, silver and copper.** Every amount beside a chart has its unit: a craft for
  silver reads 10s, not 0.1g. The pointer on a price chart shows 46g 56s 06c instead of 465,606.
- **The daily plan fits narrower windows.** In a window of half the screen the Dashboard hid the
  names of the items. Where there is no room beside a name, its figures now stand below it. On a
  phone, an opened row also shows the cost and the confidence.
- **Pages follow a window that gets narrower.** A recipe's page and Model stayed as wide as
  before when you made the window smaller or turned the phone, until you loaded them again.
- **Larger letters get more room.** If you have set larger letters in your browser, the pages
  now get wider with them in a wide window.

## 2026-12-26 · One big transmute at a time, and stricter advice

- **The daily plan names one big transmute, not several.** Arcanite, Legionite and the
  essence transmutes share one cooldown, so nobody can do them all. The plan takes the one
  that earns most per hour of cooldown. More under [Transmutes](/help/crafting#transmutes).
- **No plan resells goods for more than a vendor asks.** Flips and crafting drop plans to buy
  or make goods such as Mild Spices, Spinefin Halibut, Thunder Ale or Cherry Grog and sell
  them above the price of the vendors, who have them without limit. The Item page shows that
  price. The sell advice for goods you already hold is as before.
- **Plans that never sold count against a strategy.** Before, the share of trades that made
  money left them out, so a strategy whose goods nobody bought could still look good. See
  [The result](/help/model#result).
- Backtests from before these changes are hidden.

## 2026-12-25 · Importing trades has its own page

- **"Import" on Inventory opens a page** instead of a window. Everything on it works as
  before: choose the CSV file, "Check" it, then import it. After an import the page says how
  many trades came in and starts again from the beginning, so that a second click cannot add
  them twice.
- **Pick an item without the mouse.** Where you search for an item (logging a trade, an alert
  rule), the arrow keys mark a hit and Enter takes it.
- **A shorter sell list on the Dashboard.** It shows the ten goods that should earn the most;
  "Show all" opens the rest. "To do" counts at most ten sales a day, so with full bags you
  can still finish the list.
- **A purchase and its move belong together.** "I bought this" on a plan that sells in the
  other house logs both. If you edit or delete the purchase on [Inventory](/inventory), the
  move now follows; before, it stayed behind and later sales were refused.

## 2026-12-24 · Blackwater is off, and Blinding Powder is no vendor flip

- **Trades on Blackwater are a switch, off at first.** Flips, the daily plan, alerts and the
  digest no longer send you to the neutral house, so expect fewer plans. In the backtest,
  nearly all the profit of those trades rested on estimated sales. To get them back, switch
  on "Trade on Blackwater" in [Settings](/settings); an alert for cross-house trades stays
  silent until then. More under [Trades on Blackwater](/help/flips#blackwater).
- **No more vendor flips with Blinding Powder.** The game data still lists a vendor price,
  but no vendor takes it at the moment. Flips, the daily plan and the sell advice no
  longer count on it, and the Item page says so. Backtests from before this change are
  hidden, because much of their vendor profit came from this one item.

## 2026-12-23 · The Model page

- **How good is the advice?** The new [Model page](/model) replays the recorded market: a
  simulated player follows the daily plan, one hour late, and you see what came of it, per
  strategy and tier, next to what the plans had promised. It also shows how good the price
  forecast is, and will compare the tool's sales estimate with the sales you log once there
  are {{sales_check_min}} of them.
- **Preliminary for now.** There is about a week of history. The page says "preliminary"
  until it covers {{backtest_min_days}} days, and until then it changes no recommendation.
- **Plans show their track record.** An opened plan on Flips says how such trades did in
  the backtest, or that too few have finished to judge.

## 2026-12-23 · A logo

- **The site has a logo**: an hourglass that is also an auction gavel, with an
  infinity sign for its glass. It is in the sidebar, on the login page, in the setup and
  on the browser tab, where a plain "F" and a stand-in icon were.

## 2026-12-21 · Flips: fewer false dips, and what is new

- **Fewer false dips after a price spike or a fall.** A plan used to resell at the
  7-day fair value alone. After a spike that value stays high for days, so listings at
  the normal price looked like bargains. A plan now resells at the lowest of the fair
  value, the middle price of the last 24 hours and the market price now, and says so
  among its reasons. This removes plans or lowers their profit; it never adds one. On
  the two days it could be checked against, about half of the old dip buys were no
  longer worth it a day later; with the new rule nearly all of the ones left were.
- **See what is new.** On Flips, a green "New" chip marks the plans that were not there
  when you last opened the page. The new column "Since" (under "Columns") shows how long
  each plan has been recommended.

## 2026-12-20 · Review, last part: Discord channels, login, ledger, pages

- **Discord: everyone gets an own channel.** There is no shared Discord channel any
  more. Your alerts, the daily plan and the digest go to a channel of your own, which
  the admin sets up. System alerts (a stale collector, a failed job, a login lockout, a
  problem report) go to a separate channel for admins. If no channel is set up for your
  account, the Alerts page, Settings and the setup say so, and your alerts show in the
  app only. "Send test message" goes to your own channel.
- **Log out means logged out everywhere.** Logging out ends your login on every device,
  not only in this browser, and the app tells you when a logout did not work. A disabled
  account stays logged out after it is enabled again. Twenty wrong passwords for one
  login name within a day lock the name for a day, however slowly they come; five within
  15 minutes lock it as before. The admin can lift a lock at once.
- **Gold amounts.** An amount typed with a comma as the decimal sign (`12,5`) is no
  longer saved as 125 gold. The field asks you to use a point (`12.5`) and saves nothing
  until you do. `1,500` is still 1,500 gold. This holds in the trade form, the wallet,
  alert rules, Settings and the setup.
- **Logging trades.** "I bought this" starts with the plan's quantity and the plan's
  limit as the price each, where it started with the plan's cost as a total: if you
  bought fewer units, change the quantity; if you paid less, change the price. Editing
  a trade keeps its time and the plan it was logged from. The type "Move" can be saved.
  A craft logged from a craft plan now appears in "Advice against outcome". A purchase
  logged with too high a quantity no longer removes the deal for everyone else.
- **Inventory.** Import's "Check" says how many rows of the file are already in your
  ledger, and names a wrong quantity, amount or time with its line. Export writes a
  text that starts with =, +, - or @ so that a spreadsheet does not run it as a formula.
  Chips above the positions say how old each house's prices are. An item that is not
  listed now counts at what it cost, and the tiles say so ("of which 12g at cost"); the
  Dashboard's net worth says the same. "30 days" of realized profit is 30 realm days at
  every hour. Sell advice for an item with too little sales history names the price and
  shows a dash for the days instead of "in about 0.0 d".
- **Flips and the daily plan.** Dip and cycle trades are shown for your home house
  only. A cycle trade leaves the list when its cheap hours are over. Flips says "The
  best 1,000 are shown." when more plans match. On the Dashboard a tick on a buy is for
  that one offer: when the plan offers the same item again later, the new row is open.
  The daily plan message in Discord gives no limits when the market data is stale; it
  says which house has old data and how old it is.
- **Alerts.** A rule that you turn off and on again starts afresh. The digest waits
  during your quiet hours and then lists what came meanwhile; it no longer misses the
  opportunities of the second half of an hour's data, and a long digest arrives whole.
  A Discord message about a vendor flip says "sell to a vendor" and one about a craft
  says "craft N, reagents up to ...". A message that could not be sent within two hours
  is not sent late; it stays in the list on the Alerts page.
- **Market and the Item page.** Sorting a column from low to high ends with the rows
  that show a dash. The chart's "All" range shows the whole history, as daily values
  once it is longer than the hourly data that is kept. The bars under the price are
  units sold per hour, so the hour after the weekly maintenance is no longer three times
  too tall. The order book of an item you can craft no longer draws a reagent's limit as
  "buy limit".
- **The app.** When the server restarts for a moment you stay on your page instead of
  being sent to the login. If the server is down the app says "The server does not
  answer". After you save Settings, the plan and the advice follow the new budget and
  risk profile at once. The age of the market data no longer depends on the clock of
  your computer. The "getting started" card ticks a step as soon as you have done it.
- **On a phone.** The Dashboard's line about the collector is no longer cut off at the
  edge of the screen, and the names above the net worth chart on Inventory no longer
  lie over the chart.
- **For the admin.** The Dashboard's "Collector" line turns to "stale" when a single
  data stream has stopped, and says how many are affected. A new system alert tells you
  when the daily clean-up could not remove old hourly history. After a live restore
  that did not end with "restore OK" no backup is written until you restore again; a
  restore of an older backup moves the files of the replaced state into a dated folder
  and deletes nothing. A snapshot that was downloaded but not processed is kept up to
  14 days.

## 2026-12-19 · Review, third part: logs, catching up after an outage

- **Logs are kept 90 days.** The list of fired alerts, and the job runs and diagnostics
  on the System page, go back 90 days; older entries are removed once a day. The last
  time each rule fired, the newest successful run of each job and the newest result of
  each diagnostic stay. Nothing is that old before the middle of March 2027.
- **After an outage the houses catch up together.** Snapshots that were downloaded but
  not yet processed are worked off a few per data stream each round, so one stream's
  backlog no longer holds back the others. A damaged file in the archive is skipped or
  rebuilt by itself instead of stopping its stream.
- **Statistics.** A new item shows its volatility a day earlier, once yesterday and
  today hold 48 hourly prices. On the two days a year the clocks change, the daily run
  comes at 05:00 realm time as on every other day.
- **System page.** The size figures cover every table of the database, and the worker
  no longer shows as unhealthy during the long recompute on Mondays.

## 2026-12-18 · Review, second part: budget, plans, crafting

- **Your stock now counts against the budget.** The daily plan spends the budget less
  what your open positions cost. With 2,000 g of budget and 1,500 g in stock it plans
  buys for at most 500 g; before, it planned the full 2,000 g on top. The Dashboard
  shows the capital used with the stock in it. Selling frees the gold again.
- **Sales estimate, one more correction.** When the only listing of an item disappears
  and a new one appears at the same or a lower price in the same hour, the seller
  re-posted it: it no longer counts as sold. On the live data this was about 1.5% of the
  gold counted as sold, mostly single expensive items. The System page shows
  "pipeline v4" once the stored history has been recomputed.
- **Data age.** A house has two data streams. The age badges and the "stale" warning now
  follow the older one, and plans, crafting results and alerts are refreshed when the
  second stream of an hour arrives later than the first (before, they waited an hour).
- **Routes.** Units another user bought from a book now also come off the cross-house
  rows that buy from the same book, not only off the dip rows.
- **Crafting.** A recipe's page says "in today's recommendations" only when the recipe
  passes your risk profile, as the list does. A weekly recipe refresh that gets an
  incomplete answer from Blizzard no longer empties the recipe list.
- **Inventory.** Editing a sale recomputes the auction house cut unless you typed your
  own. Sell advice uses the same competition assumption as the plans, and marks an
  option "deposit unknown" when the item has no vendor price on record.
- **Safety.** A download that holds under half the rows of the hour before is treated
  as cut off: it is kept for inspection, not processed, and reported on the System page.
- Behind the scenes: the hourly statistics no longer repeat their heavy daily part
  every hour during a house's first weeks.

## 2026-12-18 · Sales estimates corrected

- A review of the whole tool found that the sales estimate missed real sales: a listing
  that disappeared at the first moment it could have run out was treated as "may have
  expired". A 2-hour auction that sold out was never counted, and longer ones lost an hour.
  Such a listing now counts as a likely sale. On a sample of real data the units counted
  as sold rose by about half.
- The other way round for stackable goods: when several listings have the same price,
  the game sells the newest first. A listing that disappears while a newer one at its
  price is untouched was cancelled or ran out, and no longer counts as sold (4% fewer
  units on the same sample, and far fewer "ambiguous" ones).
- Sold per day, gold per day, sell-through, tiers and everything built on them
  (expected profit, days to sell, scores) move with it once the stored history has been
  recomputed. Expect more items in tiers A to C and somewhat different plans.
- The System page shows "pipeline v3"; the line beside it tells how many snapshots have
  been recomputed.
- "I bought this" now refuses a trade that is not the plan's item on the plan's buy
  house, so a mistyped entry cannot change another user's plan.

## 2026-12-18 · New look: the remaining pages and phones

- Crafting, Recipe, Inventory, Alerts, Settings, Help and the admin pages follow the new
  design. The grey explanations under titles are gone: the small "i" beside a title
  opens the same text, with a link to the help.
- Inventory and Recipe have a bar under the title that jumps to their sections.
- On a phone every table is a list of cards: the name on top, the figures under their
  labels. "Filters" opens the filters in a sheet, and the sort is a list beside "Columns".
  No page scrolls sideways any more.
- On Flips the rules of your profile are behind the "i" beside "profile".
- No number or recommendation changed.

## 2026-12-18 · New look: Dashboard, Item, Market and Flips

- The Dashboard is now "Today's plan": what the plan should earn and what it costs at the
  top, then each thing to buy, craft and sell as one row you can tick off. Ticking opens
  the trade form already filled in.
- The Item page opens with the price chart. It marks fair value, the plan's buy limit and
  list price, your average cost and your own buys and sales.
- Market and Flips show each item's price over the last 7 days as a small line.
- Saved views on Market and Flips: keep a set of filters and columns under a name.
- The search box on the Market and Item pages is gone; the search at the top does the same.
- No number or recommendation changed.

## 2026-12-18 · New look, first part

- A new design: darker, calmer, with its own typeface. The pages are being redone one by
  one; until then some look only half new. No number or recommendation changed.
- Search from anywhere: press Ctrl+K (Cmd+K on a Mac) or use the bar at the top to find
  an item, a page or a help article.
- The top bar shows how old your home auction house's data is and when the next snapshot
  is expected. A page that is open refreshes by itself when the new snapshot is in.
- On a phone the main pages sit in a bar at the bottom; "More" holds the rest.
- With "reduce motion" switched on in your system, the app does not animate.

## 2026-12-17 · Safer operation

- Daily backups of all history and accounts, kept on the server and copied off it.
- A login name that gets locked out again soon after stays locked longer each time, and
  admins hear about it.
- Admins see the slowest pages and background jobs on the System page.

## 2026-12-17 · Setup and help

- A new account sets its own password at the first login.
- A short setup wizard asks for your home auction house, budget, risk profile, characters
  and messages. Open it again from [Settings](/settings) or the
  [getting started](/help/getting-started) article.
- The Dashboard lists the setup steps still open, and how much price history the tool has
  with what it unlocks next.
- This help section: an article for every page, a [glossary](/help/glossary), answers to
  [common questions](/help/faq), and a way to [report a problem](/help/report).
