# Flips

Buy-and-resell plans, sorted by score.

The "i" beside your profile's name at the top lists the rules your plans must pass (tiers, minimum return and profit, budget).

On a phone the table is a list of cards, one per row. "Filters" opens the filters in a sheet; the list beside "Columns" chooses the sort order, and "Columns" adds figures to the cards.

## Strategies

- **Dip buy**: bought below [fair value](/help/glossary#fair-value) and resold on the same
  house when the price recovers.
  The plan resells at the lowest of three prices: the fair value, the middle price of the
  last 24 hours and the market price now. After a price spike or a fall the 7-day fair
  value stays high for days, and without this rule ordinary listings would look like
  dips: a dip is a listing under the market, not a market that has fallen. Such a plan
  says "Last 24 hours" or "Market now" among its reasons. Cross-house trades follow the
  same rule on the house they sell on.
- **Cross-house**: bought on one house and resold on another; you need a character on both.
  Listed only when you trade on Blackwater, see below.
- **Vendor flip**: bought below what a vendor pays, and sold to the vendor at once. A few
  items have a vendor price in the game data and are still refused by every vendor; report
  one you meet and it leaves the list.
- **Cycle trade**: bought in the cheap hours of a daily or weekly price pattern and sold in
  the dear hours. It is listed only while the cheap hours last, and leaves the list for
  everyone when they are over.
- Dip buys and cycle trades are for your home house.
- **Vendor goods** such as spices, thread or Spinefin Halibut are listed for resale only below
  the price a vendor asks, because everybody can buy them there without limit. The Item page
  shows that price. If the tool wants to resell something a vendor sells for less, report it.
  The sell advice for goods you already hold looks at the auction house alone.
- **Crafting**: recipes whose product sells for more than the reagents cost. See
  [Crafting](/help/crafting).

### Trades on Blackwater {#blackwater}

Blackwater is the neutral house. It takes a larger cut and a higher deposit, and the tool
can only estimate what sells there at the planned prices. "Trade on Blackwater" in
[Settings](/settings) is off at first: Flips, the daily plan, your alerts and the digest
then leave out every plan that buys or sells there. Switched on, cross-house trades between
your house and Blackwater appear, and vendor flips from Blackwater. The Market and Item
pages show its prices either way, and stock you hold there keeps its sell advice.

Dip buys, cross-house trades and the crafting plans that price at fair value need
{{fv_min_days}} days of history on the item; cycle trades {{min_daily_days}} days or more.
Vendor flips work from the first snapshot.

## The table

The card above the table says the best-scored plan under your filters in full. Filter by
house, [confidence](/help/glossary#confidence) and item name. Each row shows the item's
price over the last 7 days on the house where the plan sells, the quantity, the price to buy at or below, the cost, the price to list at, the expected and
the [conservative profit](/help/glossary#conservative-profit), the return, the days it
should take to sell, the confidence and the [score](/help/glossary#score); the return and
the score start hidden, "Columns" shows them. "Views" saves your filters and columns under
a name (see [saved views](/help/market#views)). Only the
[tiers](/help/glossary#tier) your risk profile allows are listed. A banner warns when the
house's data is {{app_fresh_minutes}} minutes old or more. A house has two data streams
(stackable goods and everything else); the age shown is that of the older one. When
more than 1,000 plans match, the table holds the 1,000 with the best score and the line
above the title says so; the item filter then searches these only, so narrow the list
by strategy, house or confidence first.

When the list is empty because a craft has to wait for its
[cooldown](/help/crafting#cooldowns), the line below the table says until when.

A green **New** chip beside the item marks a plan that was not in the list when you last
looked at this page in this browser. Reloading keeps the chips; after a break of more
than 30 minutes the next look starts afresh. The first time you
open the page, the plans that came with the newest snapshot are the new ones. A plan that
drops out of the list for an hour and returns counts as new again. The column "Since"
(under "Columns") shows how long each plan has been recommended; sort by it to see the
newest or the longest-standing first.

Open a row for the whole plan: the plan sentence, the numbers behind it, *why* (fair
value and z, units at the limit, sales per day, regime, cycle, and how such trades did in
the [backtest](/help/model#track-record)), warning flags, and the
buttons "I bought this" (or "I crafted this") and "Open item page". When other users logged
a purchase from the same order book since the snapshot, your plan already leaves out the
units they took. A purchase counts up to the size of the plan it was logged on, so a
mistyped quantity cannot empty the plan for everyone else.

See [how recommendations work](/help/how-recommendations-work) for how a plan is built,
and the [Dashboard](/help/dashboard#reading-a-plan) for an example.

## Copy for TSM {#tsm}

**In trial:** only the admin sees this button for now.

"Copy shopping list" above the table copies what its rows buy as plain text. "Copy for TSM"
beside it copies the same as a search for the addon TradeSkillMaster: each item with the
highest price for one unit and the number of units. Paste it into the search box of TSM's
Shopping tab. It only searches; you do the buying. When the rows buy on more than one
house, each house has its own button: use the one of the house you are at.

- Reagents that a vendor sells are not in the text.
- The big transmutes [share one cooldown](/help/crafting#transmutes), yet each one in the
  table adds its reagents. The buttons on the [Dashboard](/help/dashboard#plan) copy only
  what the plan takes.
- Gear with a suffix ("of the Bear") is left out, and a message says how many items that
  were: the text names items by number, which is the same for every suffix.
- "The specified item was not found" means that the game has not loaded one of the items yet.
  Search again.
