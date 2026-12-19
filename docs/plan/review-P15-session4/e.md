# P15 session 4, fixer e: the logic of the pages

Written as the work goes; every fix is committed with this file. Tests are in
`frontend/src/lib/` (`format.test.ts`, `ledger.test.ts`, `done.test.ts`, `opportunities.test.ts`, `pages.test.tsx`, `app.test.tsx`, `market.test.tsx`, `help-pages.test.tsx`); the page tests
use the helper `frontend/src/lib/testing.tsx` (the review's `harness.tsx`).

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| i-1 (= g1-14), answer Q1 | A gold amount with a decimal comma (`12,5`, `0,07`, `0,500`) is refused; it is not read as 12.5 and no longer as 125 g. The form says "Use a point for decimals (12.5); a comma only groups thousands (1,500)" and saves nothing. `1,500` is still 1,500 g. This holds for the trade form (price and cut), the wallet form (which had no message at all), the rule dialog of Alerts, Settings (budget, digest profit) and the wizard (budget, wallet). | `format.test.ts` "takes a comma only where it groups thousands", "refuses a comma typed as the decimal sign", `goldError`; `ledger.test.ts` "refuses a price or a cut with a decimal comma"; `pages.test.tsx` "a gold amount typed with a decimal comma" (7 tests, one per form) | 7d7e145 |
| i-7, first half | `parseGold` refuses more than 10^15 copper (100,000,000,000 g, the most the API stores), so it never returns a number that is not exact. The form says "Too much: 100,000,000,000 gold at most". The live preview of Settings and the wizard no longer throws on 13 digits. | `format.test.ts` "refuses more than the largest amount the API stores", `goldError` "says when the amount is too large"; `pages.test.tsx` "Settings: 13 digits show the "too much" message and the page stays" | 7d7e145 |
| i-7, second half | A page that throws while it renders shows "Something went wrong on this page" with a Reload button and a link to the Dashboard, not a blank screen. The error's own text is not shown. One boundary is around the routes, one around the page inside the frame (the navigation stays); opening another page leaves the message. | `pages.test.tsx` "a page that throws while it renders" (2 tests) | 9a19125 |
| i-5 | A Settings save marks every cached answer except the settings and the session as out of date, so the Dashboard's plan, Flips, the sell advice of Inventory, Crafting and the readiness card are read again with the new budget, profile and home house. The wizard's saves do the same (its list of keys lacked the ledger, the readiness and the recipe page). | `pages.test.tsx` "saving Settings: marks what depends on the settings as out of date" | 81af4ae |
| i-6 | The Settings form holds only the user's unsaved changes. Save sends the changed keys only, and never the keys of other pages (`views`, `onboarding`, the Crafting switches). A field the user did not touch follows a change made in another tab and does not make the form "changed". A save that does not touch the characters no longer recalculates all recipes. | `pages.test.tsx` "saving Settings: sends only what the user changed, not the keys of other pages", "keeps a field the user edited when the settings are read again, and Reset drops it" | 81af4ae |
| i-9 | A signed-in user stays on the page, with the cache, when a later check of the session fails (502 during a deploy, no network). Only a 401 leads to the login page. When the very first check gets no answer the page says "The server does not answer" with "Try again", not a login form. The login page clears the whole cache on success, so the next user never sees answers of the previous one. It says "Wrong username or password" only when the API said so; on a 502 or without network it says "The server does not answer. Try again in a minute." (before: "Wrong username or password" on a 502). | `app.test.tsx` "the session check fails for a moment" (3 tests), "the login page" (4 tests), "the gates" (4 tests, the review's checks that were right) | 2f1db66 |
| i-10 | Logging out clears the cache and shows the login page only after the server answered that it did it. When the request fails (no network, 502) the page stays and says "Could not sign out. You are still signed in. Try again." A 401 from the logout (the session had ended already) leads to the login page as every 401 does, without a complaint. The same on the password page of a new account. The raw error toast ("Failed to fetch") no longer shows for login and logout. | `app.test.tsx` "logging out" (5 tests) | 2f1db66 |
| i-11 | A logged trade, a craft, a wallet entry, a deleted trade and a written alert rule mark the answer of the "getting started" card as out of date, so the card on the same page ticks its step at once. | `pages.test.tsx` "after a write" | 2c66969 |
| Answer Q12 | A tick on a buy row of the Dashboard is for that one offer of the plan. It is stored with the snapshot the row was planned from (house, item, snapshot: what the API matches a logged purchase to its row by). When a later snapshot makes the plan offer the same item again, the new row is open; the buy that was ticked still counts in "N of M done". | `done.test.ts` "buyKey" (3 tests); `pages.test.tsx` "the ticks of the daily plan" | 2f69187 |
| h2-7, follow-up | When more plans match than the API sends (`truncated`), the Flips page says "The best 1,000 are shown." after the count above the title (the number is the rows of the answer). The count is written with a thousands separator. | `pages.test.tsx` "the Flips page" (2 tests) | d514e07 |
| l-2, follow-up | The Dashboard's net worth tile says "of which X at cost: not listed now" under the number when positions without a market price are part of it, in the words of the Inventory tile. Nothing is added when every position has a price. | `pages.test.tsx` "the Dashboard's net worth" (2 tests) | e0dfe6b |
| To check 1 (Crafting search) | The Search box of Crafting asks the API once the typing has paused for 300 ms. The field and the address follow every key at once. Before, "mooncloth" sent nine requests, each answered with the whole recipe list. | `pages.test.tsx` "the Crafting page: asks the API once the typing pauses" | a047c75 |
| To check 5 (CSV import) | The CSV import goes through the app's API client like every other request. A 401 leads to the login page; a 502 page of the proxy reads "502 Bad Gateway" and no longer as a JSON syntax error. A 400 with per-line errors is still shown as the result of the check. | `pages.test.tsx` "the CSV import request" (5 tests) | fa57c76 |
| To check 2 (the browser's clock) | The ages on screen ("42 min old", "next in 5 min", the amber badge from 75 minutes) are counted on the server's clock. The app takes it from `now` of every `GET /api/health` answer. A browser clock that is wrong no longer changes them. | `pages.test.tsx` "the age of the data on a browser whose clock is wrong" (3 tests) | 5e1c5cf |
| To check 3 (the ledger table's cells) | The ledger table, the positions table of Inventory and the rules table of Alerts keep their cells when the page draws again. Before, each table built its columns anew on every render (they depended on a mutation's result object, or on a function made anew each time), and React replaced every cell: a button lost the keyboard focus, and a click that fell between two renders could be lost. | `pages.test.tsx` "the ledger table", "the positions table of Inventory", "the Alerts page: the rules table keeps its buttons in place" | c6cd16c |
| To check 4 (shopping list) | "Copy shopping list" merges lines by the item, not by its name. Two different items that read the same (two rolls of "Bracers of the Bear") stay two lines, each under its own limit. Before, they became one line with both quantities under the higher limit, which is a limit the plan never gave. The same item (a reagent of two crafts) is merged as before. | `opportunities.test.ts` "keeps two different items with the same name apart", "still merges the same item" | c6cd16c |
| To check 6 (Alerts, "Older") | On the Alerts page, "Older" is off while the next page of the history loads. Before, a second quick click put the same page into the history twice. | `pages.test.tsx` "the Alerts page: History: a second quick click on "Older" does not page twice" | c6cd16c |
| Pages not reached: Item, the price chart | A daily value of the price chart (the range "All" on an item with a long history) is named by its realm day, as a date with no hour. Before, the tooltip showed the row's time in the browser's zone: for the realm day 16 December a browser on London or UTC time read "15/12/2026, 23:00", the day before. Hourly values keep their time in the browser's zone. | `market.test.tsx` "names a daily value by its realm day, with no hour" | 52f0c32 |
| Pages not reached: Item, the order book | The order book of an item no longer marks a "buy limit" that belongs to something else. A craft plan is stored under the item it makes, and its limit is that of its dearest reagent. On the page of the crafted item the depth chart drew that reagent price as "buy limit", a price nobody should buy the product at. The mark (and the "Buy ≤" line of the price chart) now comes from the first plan that buys this item on the shown house. | `market.test.tsx` "does not mark a craft plan's reagent limit as a buy limit in the product's order book" | ab57654 |
| Pages not reached: Help, "What's new" | Opening "What's new" stores the newest entry as seen with one write. When the server refuses that write, the page tries once per visit. Before, a refused write brought the old state back, the page found the entry unseen and wrote again, without end: 1,365 writes in 0.3 seconds in the test, for as long as the page stayed open. | `help-pages.test.tsx` "opening "What's new"" (2 tests) | 6b6d546 |
| Pages not reached: Help, the report page | "Back to the page" after a sent report leads only to a page of the app. A link `/help/report?from=//other-site` made it a link to that site (`/\host` and a full address are refused too; they lead to the Dashboard). | `help-pages.test.tsx` "the problem report" (2 tests) | 6b6d546 |
| Pages not reached: Market, the Name filter | A key typed into the Name filter of Market stays. The filter writes its value to the address 300 ms after the last key; a key that arrived while the page was drawing that change was taken back out of the field (the page copied the address into the field). A preset, Reset and a saved view still set the field. | `market.test.tsx` "the Market page: keeps a key typed while the name filter is being written to the address", "takes the name from the address when a preset or Reset changes it" | b7e7547 |
| Pages not reached: Market, the ∿ mark | The hover text of the ∿ mark (a tradable cycle) gives the swing as the same figure as the Cycle column and the Item page: 22.1% for an amplitude of 0.2. It read "swing 20.0% (log)". | `market.test.tsx` "the Market page: gives the swing of a tradable cycle as the same figure as the Cycle column and the Item page" | b7e7547 |
| Pages not reached: Market, "Min sold / day" | Typing ".5" into "Min sold / day" no longer shows an error in place of the table. The lone "." on the way went to the API as it was, the API refused it (422), and the page showed "Could not load the market: min_sold: Input should be a valid number" plus a toast until the next key. A value is now sent only when it is a number. | `market.test.tsx` "the Market page: asks with "Min sold / day" only once it is a number" | 29f58cd |
| Pages not reached: Market, the count | The line above the title of Market names the number of items once the first answer is there. While loading (and after a failed load) it read "Alliance · 0 items": a number the page did not have. | `market.test.tsx` "the Market page: gives no number of items before the first answer is there" | 29f58cd |
| Pages not reached: Help, a section link | A help address whose `#section` cannot be decoded (`/help/faq#%E0%A4%A`, a cut-off link) opens the article at its top. It threw, and the page showed the "Something went wrong" message. | `help-pages.test.tsx` "a help article: opens when the address names a section that cannot be read" | 29f58cd |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|
| Q12 for craft and sell rows | The user's answer names buys. Whether a craft row and a sell row should lose their tick at the next snapshot too is the user's call (see "For the lead"). | Ask the user; one line each in `frontend/src/lib/done.ts`. | P16 |

Seen while reading the pages the review had not reached, with no test written. By the task's rule these do not count as findings; they are here so they are not lost.

- **The server's text of a 500 reaches the page.** `backend/src/fah/api/common.py` line 151 answers an unexpected error with `internal error (KeyError)`: the class name of the Python exception. The app shows the text of a refused request as it is: in the error toast, on the Item page (`pages/Item.tsx`, "if (detail.isError)") and on Market ("Could not load the market: ..."). It is no secret, but it is internal error text. Not changed: the API's wording is backend, and what a page says for a 5xx is one decision for the whole app. Proposal: the API answers `internal error` and writes the class to the log; or the client shows "The server had a problem. Try again in a minute." for a status of 500 and above.
- **One failed write, two toasts.** A mutation with its own `onError: toast.error(...)` also gets the global error toast of `main.tsx`: Watch on the Item page (the same text twice), the problem report, "Not saved: ..." in Settings, the Crafting switches and the rule dialog, Alerts, Admin. Since i-10 a mutation can opt out with `meta: OWN_ERROR`; only login and logout do. Not changed: eight places, and a test needs the client of `main.tsx`, which a test cannot import without starting the app. Proposal: move the client's setup into `lib/client.ts`, give these mutations `meta: OWN_ERROR`, test one toast per failure.
- **A failed read leaves a placeholder.** System (diagnostics, jobs, storage) and "On all three houses" of the Item page show a grey placeholder or an empty table for as long as their request fails; only the toast says so.
- **The forecast card has no "computed" time.** Its rows "6 h, 1 d, 3 d, 7 d" count from the time the statistics were computed (the hover of a row gives the target time); the pattern card beside it says "computed ...". If the statistics job were a day behind, "in 6 h" would lie in the past.

## Spec corrected

- `docs/spec/09-app.md` section 2, the paragraph "Gold amounts read ...": "Typed gold input accepts `1500`, `1,500`, `12.5` ... or `12g 34s 56c`" now also says what a comma means: it is read only where it groups thousands, any other comma is refused with the "use a point" message, and which forms show it; and that an amount above 10^15 copper is refused.

- `docs/spec/09-app.md` section 2: a new paragraph "As built in P15 (the code review of the pages' logic)" before the Playwright sentence. It holds what the fixes of this area changed; first the error boundary.

- Same paragraph: what the Settings form holds and sends (i-6) and what a settings save marks as out of date (i-5).

- Same paragraph: the session gate, the login page's cache and messages, and log out (i-9, i-10).

- Same paragraph: ledger and alert writes refresh the "getting started" card (i-11).

- Same paragraph, and a pointer in the Dashboard row of the page table ("ticks last the realm day"): the tick of a buy is for one offer (Q12), with an example.

- Same paragraph: the "best N are shown" line of Flips.

- Same paragraph: the "at cost" line of the Dashboard's net worth.

- Same paragraph: the Crafting search's pause, the server's clock for ages, the CSV import through the API client.

- Section 2, the shopping-list sentence: "the same item" is the item (its id; for gear with a suffix its sku), not its name.

- Same paragraph, the pages the review had not reached: Item (a daily value is named by its realm day; whose limit the "buy limit" mark is), Help ("What's new" is written as seen once per visit; where "Back to the page" may lead; a section that cannot be decoded), Market (the Name filter keeps a typed key; the swing figure of the ∿ mark; when `min_sold` is sent; when the count is shown).

- "Spec to correct" of the review, second item (the edit form keeps the trade's time to the second and its opportunity): read section 1 (the `PUT /api/trades/{id}` row) and section 2 (the trade form); fixer a had corrected both. Nothing left to change.

## To check: results

- `pages/Crafting.tsx` (a request per key press): a defect. Run: the test typed "mooncloth" and counted 10 requests to `/api/crafting` (1 for the page, 9 for the keys). Fixed, see the table.
- `components/SnapshotAge.tsx` and `lib/format.ts` (ages with the browser's clock): a defect. Run: with a browser clock 3 minutes behind, a snapshot of 2 minutes ago read "in 1 min old"; with a clock 30 minutes behind, data of 80 minutes ago read "50 min old" in green, although it is past the 75-minute limit. Fixed, see the table.
- `pages/Inventory.tsx:481-551` (the ledger's columns depend on the `del` mutation object): a defect. Run: the test found the pencil of a ledger row, drew the page again and the button was no longer in the page. The same in two more tables, found by searching for the pattern: the positions table of Inventory (its "Sold" callback was made anew on every render) and the rules table of Alerts. Fixed, see the table.
- `lib/opportunities.ts` (`merge` by item name): a defect. Run: two rows "Bracers of the Bear" (two skus) with limits 5 g and 12 g were copied as "Bracers of the Bear; 2; 12g 00s 00c". Fixed, see the table.
- `pages/Alerts.tsx` (events paging): a defect. Run: two quick clicks on "Older", then one on "Newer" did not lead back to the first page. Fixed, see the table.
- `pages/Inventory.tsx` (`postCsv` calls `fetch` itself): a defect. Run: with a 401 the page stayed and showed "not logged in"; with the proxy's 502 page the dialog showed "Unexpected token '<' ... is not valid JSON". Fixed, see the table.
- `components/DailyPlan.tsx:34-38` (a tick is kept per house and item for the realm day): it was as the review read it; it is the user's question Q12 and is fixed above for buys. Craft and sell rows are unchanged, see "For the lead".

## The pages the review did not reach

Read in full against spec 09 section 2 and the hard rules: `pages/Item.tsx`, `ItemChart.tsx`, `ItemAnalytics.tsx`, `Market.tsx`, `Help.tsx`, `System.tsx`. Nine defects, each with a test that failed first, are in the "Fixed" table (rows "Pages not reached"). What I read and found right:

**Item (`Item.tsx`)**
- Every amount is integer copper from the API, shown through `GoldAmount` or `formatGold`. I checked the types on the server for the fields that could be fractions: the average sale price is `BIGINT`, the forecast quantiles are integers (`forecast.band`), the net prices come from `proceeds`. The one float, gold per day, is a rate and is rounded for display only.
- "Sold per day", "Supply", the variants' and the houses' "Sold / day" read "not enough history" when the rate is missing, and carry the "estimated" mark when shown. In the statistics table a rate of a window with under 48 observed hours reads "not enough history". Fair value and the conservative value read "not enough history" when their rule failed (the server sends no value then, checked in `stats_job.py`), so the chart draws no fair-value line either.
- Plans read as limit orders (the popover's sentence, "Buy ≤" and "List" on the chart, "List at X · 24 h" in the advice). Times are in the browser's zone.
- An item id in the address that is not a number gives a message; a house that is not a number falls back to the home house.

**The price chart (`ItemChart.tsx`)**
- The sold bar is units per hour over the minutes its row covers, and there is no bar without flows or minutes. Under two priced points the card reads "not enough history". The range starts on the server's clock. Own trades are drawn only inside the range. Rounding to whole gold is for axis labels only; tooltips keep the exact amount.

**Statistics, pattern and forecast (`ItemAnalytics.tsx`)**
- The z and trend chips read "not enough history" without a value. Without a pattern the card says so and names the days needed, as the server gives them. The hours of the heat map are moved to the browser's zone when the difference to realm time is whole hours, else they stay in realm time, and the line under the map says which. Consistency without enough cycles reads "not enough cycles".
- The forecast shows the model's band only where it has skill and the "price stays" band elsewhere, with the note that this is no prediction of direction (spec 09, section 2). Not listed now, or no forecast: "not enough history".

**Market (`Market.tsx`)**
- Every sortable column's id is a sort key the API accepts (`MARKET_SORT`). A statistic reads a dash when the job has not seen the item yet and "not enough history" when its rule failed; "Sold / day" without a rate reads "not enough history". Filters, sort and page live in the address; a filter change goes back to page 1. A failed load shows a message in place of the table.

**Help (`Help.tsx`)**
- The search is local. An unknown article is the "not found" page. The report needs a text, shows that it was sent, and says that Discord only hears that a report arrived.

**System (`System.tsx`)**
- The page and its three API routes are for admins only (route guard, `admin.get`). The job table's sort ids are the API's (`JOB_SORT`). Times are in the browser's zone. The job errors and the diagnostics are shown as the server stored them; the backend has no `raise_for_status`, so no HTTP error text carries an address with a webhook token. I did not read further into what jobs put into their error text.

## For what's new

- A gold amount typed with a comma as the decimal sign (`12,5`) is no longer saved as 125 gold. The field asks you to use a point (`12.5`) and saves nothing until you do. `1,500` is still 1,500 gold. This holds everywhere gold is typed: the trade form, the wallet, alert rules, Settings and the setup wizard. (Help: a new question "How do I type a gold amount?" and a link from the Inventory article.)

- If a page ever fails to draw, you now see "Something went wrong on this page" with a Reload button, not an empty screen.

- After you save Settings, the Dashboard, Flips, Crafting and Inventory show the plan and the advice for the new budget, risk profile and home house at once. Before, the old plan could stay for up to five minutes.
- Saving Settings no longer undoes what you changed elsewhere meanwhile (a view saved on Market in another tab, the dismissed "getting started" card).

- When the server restarts for a moment (an update) while you have the app open, you stay on your page. Before, you were sent to the login page although you were still signed in, and a form you were filling in was lost.
- If you open the app while the server is down, it says "The server does not answer" with a "Try again" button. The login page no longer says "Wrong username or password" when the server is the problem.
- Log out tells you when it did not work ("Could not sign out. You are still signed in. Try again."). Before, the login page was shown as if you were signed out, although the session was still open. (Help article "Getting started", Settings section, updated.)

- The "getting started" card ticks "Log your first trade", "Enter the gold you have" and "Set your first alert" as soon as you have done it. Before, the tick came only after you left the page and came back.

- On the Dashboard, a tick on a buy is for that one offer. If the plan offers the same item again after a later snapshot, the new row is open and can be ticked again; what you ticked before still counts as done. (Help article "Dashboard and the daily plan" updated.)

- Flips says "The best 1,000 are shown." when more than 1,000 plans match. (Help article "Flips" updated.)

- The Dashboard's net worth says how much of it is goods counted at what you paid because they are not listed now ("of which … at cost"), as Inventory already does. (Help article "Dashboard and the daily plan" updated.)

- The age of the market data ("42 min old") no longer depends on the clock of your computer or phone. Before, a clock that was wrong could show old data as fresh.

- "Copy shopping list" no longer adds up two different items that have the same name under one price limit.
- The alert history's "Older" button cannot skip twice when clicked fast.

- Item page, range "All" on an item with a long history: a daily value is named by its day on the realm. Before, a browser on UK time showed it under the evening before ("15/12/2026, 23:00" for 16 December). (Help article "Market and the item page" updated.)
- Item page of something you can craft: the order book no longer draws a "buy limit" line that was the price limit of one of its reagents.
- Market: the Name filter no longer swallows a letter now and then while you type. Typing ".5" into "Min sold / day" no longer shows an error for a moment. The hover text of the ∿ mark gives the same swing as the Cycle column.

## For the lead

- **Edit in fixer d's file (i-1):** `frontend/src/lib/alerts.ts`, three lines: the import of line 3 (`goldError` added to the import from `@/lib/format`), and the two error lines of `ruleParams` where the dialog reads an amount: `return { error: goldError(f.price, 'Enter a price, e.g. 12.5 or 12g 50s.') }` (price rules) and `return { error: goldError(f.min_profit, 'Enter the minimum conservative profit in gold.') }` (opportunity rules). The texts in quotes are unchanged; `goldError` gives the "use a point" message when the text has a decimal comma. If the merge loses these lines, `pages.test.tsx` "the alert rule dialog: ..." fails.
- **Q12, what I did not decide:** the answer names buys. A craft row and a sell row still keep their tick for the whole realm day (per house and recipe, per house and item). A craft row comes back every hour while the craft stays profitable, because the plan does not know how many the user already crafted; clearing its tick at every snapshot would make "N of M done" never finish. A sell row of a position that was sold in part stays ticked although units are left. If the user wants the same rule there, it is one line each in `frontend/src/lib/done.ts`; I propose to ask in P16.
- **Q12, on the day of the deploy:** a buy tick stored before this change has no snapshot in its key. It counts as done but is on no row, so a buy ticked earlier that day shows as open again once. It is gone the next day.
- **Edits in fixer d's file `frontend/src/pages/Alerts.tsx`** (two "To check" items of my section live there; d's branch has changed other lines of the file, the import block and `ChannelCard`, so these should merge without a conflict):
  - `RulesTable`, the two `useAlertWrite` lines: `const { mutate: toggle, isPending: toggling } = useAlertWrite(...)` and `const { mutate: remove } = useAlertWrite(...)`, with a comment above; in the "act" cell `toggle(r, ...)`, `disabled={toggling}` and `remove(r, ...)` in place of `toggle.mutate`, `toggle.isPending`, `remove.mutate`; the dependency line is `[toggle, toggling, remove, onEdit]`.
  - `History`, the "Older" button: `disabled={!d?.next_before || events.isPlaceholderData}`, with a comment line above it.
  - If the merge loses them, the two tests of "the Alerts page" in `pages.test.tsx` fail.
- **An existing test whose input I changed (not its expected value):** `frontend/src/lib/opportunities.test.ts`, "writes Item name; quantity; max price per line". Its second row ("Bracers of the Bear") was built from the fixture's defaults and so had the ids of Linen Cloth (`sku_id: 1`, `item_id: 2589`, no bonus key). Lines are now merged by item, so the row got its own ids (`sku_id: 2, item_id: 9801, bonus_key: '1182'`). The expected text is unchanged.
- **Shopping list, left as the spec says:** the same item on two rows (a flip of Linen Cloth and Linen Cloth as a reagent) is still one line with both quantities under the higher of the two limits. That is the spec's rule; only the merge by name was the defect.
- **Merging my later commits:** the lead's branch holds my commits up to `5e1c5cf`. After that: `c6cd16c`, `52f0c32`, `6b6d546`, `b7e7547`, `29f58cd`, `ab57654` and the commit of this report. Fixer d changed one line of `frontend/src/pages/Help.tsx` (the Discord sentence of the report card); my three changes in that file are in other places (the "What's new" effect, a helper above the report page, the "Back to the page" link), so d's sentence should stay as d wrote it.
- **What was run:** `npm run typecheck`, `npm run lint` and `npm test` in `frontend/`; the result is in the final message. Not run: Playwright (no finding needed the browser), the backend suite, ruff and mypy (no backend file changed), and no database was used.
- **To decide:** Q12 for craft and sell rows; what the app shows for a 500 (first point under "Recorded, not fixed"); whether the double toasts are worth a pass in P16.

