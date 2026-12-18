# What's new

Changes you can see, newest first.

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
