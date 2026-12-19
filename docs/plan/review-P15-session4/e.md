# P15 session 4, fixer e: the logic of the pages

Written as the work goes; every fix is committed with this file. Tests are in
`frontend/src/lib/` (`format.test.ts`, `ledger.test.ts`, `done.test.ts`, `pages.test.tsx`, `app.test.tsx`); the page tests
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
| To check 2 (the browser's clock) | The ages on screen ("42 min old", "next in 5 min", the amber badge from 75 minutes) are counted on the server's clock. The app takes it from `now` of every `GET /api/health` answer. A browser clock that is wrong no longer changes them. | `pages.test.tsx` "the age of the data on a browser whose clock is wrong" (3 tests) | this commit |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|

## Spec corrected

- `docs/spec/09-app.md` section 2, the paragraph "Gold amounts read ...": "Typed gold input accepts `1500`, `1,500`, `12.5` ... or `12g 34s 56c`" now also says what a comma means: it is read only where it groups thousands, any other comma is refused with the "use a point" message, and which forms show it; and that an amount above 10^15 copper is refused.

- `docs/spec/09-app.md` section 2: a new paragraph "As built in P15 (the code review of the pages' logic)" before the Playwright sentence. It holds what the fixes of this area changed; first the error boundary.

- Same paragraph: what the Settings form holds and sends (i-6) and what a settings save marks as out of date (i-5).

- Same paragraph: the session gate, the login page's cache and messages, and log out (i-9, i-10).

- Same paragraph: ledger and alert writes refresh the "getting started" card (i-11).

- Same paragraph, and a pointer in the Dashboard row of the page table ("ticks last the realm day"): the tick of a buy is for one offer (Q12), with an example.

- Same paragraph: the "best N are shown" line of Flips.

- Same paragraph: the "at cost" line of the Dashboard's net worth.

## To check: results

- `pages/Crafting.tsx` (a request per key press): a defect. Run: the test typed "mooncloth" and counted 10 requests to `/api/crafting` (1 for the page, 9 for the keys). Fixed, see the table.
- `components/SnapshotAge.tsx` and `lib/format.ts` (ages with the browser's clock): a defect. Run: with a browser clock 3 minutes behind, a snapshot of 2 minutes ago read "in 1 min old"; with a clock 30 minutes behind, data of 80 minutes ago read "50 min old" in green, although it is past the 75-minute limit. Fixed, see the table.
- `pages/Inventory.tsx` (`postCsv` calls `fetch` itself): a defect. Run: with a 401 the page stayed and showed "not logged in"; with the proxy's 502 page the dialog showed "Unexpected token '<' ... is not valid JSON". Fixed, see the table.
- `components/DailyPlan.tsx:34-38` (a tick is kept per house and item for the realm day): it was as the review read it; it is the user's question Q12 and is fixed above for buys. Craft and sell rows are unchanged, see "For the lead".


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

## For the lead

- **Edit in fixer d's file (i-1):** `frontend/src/lib/alerts.ts`, three lines: the import of line 3 (`goldError` added to the import from `@/lib/format`), and the two error lines of `ruleParams` where the dialog reads an amount: `return { error: goldError(f.price, 'Enter a price, e.g. 12.5 or 12g 50s.') }` (price rules) and `return { error: goldError(f.min_profit, 'Enter the minimum conservative profit in gold.') }` (opportunity rules). The texts in quotes are unchanged; `goldError` gives the "use a point" message when the text has a decimal comma. If the merge loses these lines, `pages.test.tsx` "the alert rule dialog: ..." fails.
- **Q12, what I did not decide:** the answer names buys. A craft row and a sell row still keep their tick for the whole realm day (per house and recipe, per house and item). A craft row comes back every hour while the craft stays profitable, because the plan does not know how many the user already crafted; clearing its tick at every snapshot would make "N of M done" never finish. A sell row of a position that was sold in part stays ticked although units are left. If the user wants the same rule there, it is one line each in `frontend/src/lib/done.ts`; I propose to ask in P16.
- **Q12, on the day of the deploy:** a buy tick stored before this change has no snapshot in its key. It counts as done but is on no row, so a buy ticked earlier that day shows as open again once. It is gone the next day.
