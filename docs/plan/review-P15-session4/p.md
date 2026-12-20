# P15 session 4: the page checker (p)

The six fixers' work was run in a real browser (Chromium, Playwright) against the seeded
local stack: every page check that exists, and a new smoke check of what this session
changed. Screenshots went to the scratchpad; nothing under `docs/plan/screens/` changed.

## The page checks

| script | seed | result |
|---|---|---|
| `flips.cjs` | `seed_flips` | passes, 8 checks, unchanged |
| `crafting.cjs` | `seed_crafting` | passes, 10 checks, unchanged |
| `ledger.cjs` | `seed_ledger` | passes, 11 checks, unchanged |
| `alerts.cjs` | `seed_alerts` | passes, 10 checks, after one expectation was updated (below) |
| `phone.cjs` | `seed_alerts` | passes, 22 checks, after defect p-1 was fixed; the check itself is stricter now (below) |
| `users.cjs` | `seed_users` | passes, 10 checks, unchanged |
| `onboarding.cjs` | `seed_users` + `erin` | passes, 14 checks, after its wait was updated (below) |
| `review-p15.cjs` (new) | `seed_alerts` | passes, 23 checks |
| `analytics.cjs` | `seed_screens` | 5 of 6 pass; the sixth fails as it did before this session (see "For the lead") |
| `market.cjs`, `shell.cjs`, `measure.cjs` | dev dataset | not run: `data/export/dev` is not on this machine |

## Checks updated to the new behaviour (2)

| script | old expectation | new expectation | caused by |
|---|---|---|---|
| `alerts.cjs`, "send test message" | the answer holds "not configured" | the Channels card says "No Discord channel is set up for your account", and the answer is "Stored in the history below. No Discord channel is set up for your account. Ask the admin." | fixer d, Discord: every user has an own channel or none |
| `onboarding.cjs`, "every article renders with its values" | the values are loaded when the article holds no "…" (the mark of a value that is still loading) | the values are loaded when the page holds as many "…" as the article's own text does | fixers a and e: the Inventory and the Dashboard article now write "of which … at cost", so the old wait never ended. The pages are right: every value is filled |

## Fixed (defects the browser showed)

| id | what holds now | test | commit |
|---|---|---|---|
| p-1 | Dashboard on a phone: the collector line breaks into two lines. Its new text ("stale: 4 of 6 streams without a new snapshot for 100 min") was one line of 461 px on a 390 px screen, so "for 100 min" was cut off. | `phone.cjs` and `review-p15.cjs`: no text on a page is cut off by its box (new helper `clipped`; failed on the Dashboard before the fix, passes on all 17 pages after). No unit test: jsdom has no layout. | 48b3b41 |
| p-2 | Inventory on a phone: the net worth chart's legend stays on one row (arrows page through it). With the new fourth name ("of which at cost (no price)") the legend broke into a second row that lay over the top of the plot. | Seen in the browser at 390 and 1440 px before and after; no test (the legend is drawn on a canvas). | e0c65b0 |
| seed | `tests.seed_ledger` wrote a lost deposit and an adjustment with a unit price of 0 beside a total. No form or import can write such a row since g1-11, and the import refuses it, so "Check" on the page's own export failed with "Line 10: unit price 0 x 40 is not the total 36000". The seed writes the unit price the form stores (1,800 and 900). | `review-p15.cjs`, "Check on the page's own export" | 0a326ba |

## Recorded, not fixed

| id | why not | proposal | proposed phase |
|---|---|---|---|
| p-3 | Not from this session, and a question about the rule, not about a page: `analytics.cjs` expects sku 3 of `seed_screens` ("not enough history") to have no z. It has one (z -1.03, `days_seen` 3): its 48 hourly points touch three realm days. STATUS (P14 hand-off) says the same. | Decide whether a day with a few hours of data counts as a covered day; then correct the seed or the rule. | P16 |

## The smoke check `frontend/e2e/review-p15.cjs`

On `seed_alerts`. A console error, a page error or a failed `/api/` request fails the
check it happens in; a check names the answers it expects (a 401 for a wrong password).

- Login: a wrong password shows "Wrong username or password." and stays on the login
  page; the right one opens the Dashboard.
- Navigation, by clicking each link: Market, Flips, Crafting, Inventory, Alerts, System,
  Users, Settings, Help, Dashboard.
- Item page: the price chart draws; the tooltip of a sold bar reads "Sold (est.) 8 in
  60 min" and "Sold per hour 8.0".
- Trade form: `12,5` shows "Use a point for decimals (12.5)…", sends nothing and saves
  nothing; `12.5` saves 3 units at 12g 50s.
- "I bought this" on a Dashboard row and on a Flips row: the price field holds the limit,
  "each" is chosen, the line under the title names the cost of all units. With the
  quantity changed to 3 the trade is 3 x the limit.
- Ledger: a trade at second :37 is edited twice (time untouched, time emptied): the same
  time to the second, the same place in the ledger, the same row.
- Inventory: "Check" on the page's own export: "91 rows are fine; nothing written yet."
  and "All 91 rows are already in your ledger …". Nothing is written.
- Alerts and Settings: "No Discord channel is set up for your account"; neither page has
  a Discord switch.
- Phone (390 px, a second login): Dashboard and Inventory do not scroll sideways and cut
  no text off; the trade form fits the screen and logs a trade.
- Log out: the login page shows; a copy of the cookie from before is refused (401), and
  the phone, logged in on its own, is logged out too.

## For what's new

- Dashboard on a phone: the line about the collector is no longer cut off at the edge of
  the screen.
- Inventory on a phone: the names above the net worth chart no longer lie over the chart.

## For the lead

- **"How to run" line for STATUS.md** (after the P11 block):

  ```bash
  cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
    uv run python -m tests.seed_alerts       # replaces database `fah`; then from the repo root:
  scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
  node frontend/e2e/review-p15.cjs           # P15: 23 checks of the review's fixes; re-seed before a rerun
  ```

  `phone.cjs` now also fails when a box cuts text off (`clipped` in `helpers.cjs`, beside
  `fits`, which moved there from `phone.cjs`).
- **Edit outside my files:** `backend/tests/seed_ledger.py` lines 80 to 82 and 93 (two
  unit prices, see "seed" above). The amounts on the pages are the same; the two rows
  show "18s" and "9s" each in the ledger where they showed nothing.
- **A ledger row from before g1-11 can block its own export.** Until this session a body
  or an import file with a unit price and a total that disagree was stored as given. Such
  a row is exported with both, and "Check" now refuses the file with its line. The web
  form never sent both, so this needs a hand-edited CSV or a direct API call in the past.
  To know whether the live ledger has one (0 rows: nothing to do):
  `SELECT trade_id, side, qty, unit_price, total FROM trade WHERE NOT (unit_price * abs(qty) = total OR unit_price = (2 * total + abs(qty)) / (2 * abs(qty)));`
  If it has: let the export write the unit price as the total per unit (the ledger
  computes with the total). Not built: a decision about what an export holds.
- **The edit form's time field is not empty.** It shows the trade's minute and is sent
  only when it was changed; emptied, it also keeps the time. Both are checked. The label
  reads "Time (empty: unchanged)".
- **Seen in the browser, from before this session, not changed:**
  - Inventory at 1440 px: the "Sold" button of the positions table is cut at the card's
    right edge (the table scrolls sideways inside the card). The P14 picture shows the
    same.
  - Net worth chart: the axis name "gold" sits under the legend's "Wallet" mark. The P14
    picture shows the same.
  - A snapshot younger than a minute reads "just now old" in the top bar and the chips.
