# P14 design mockups

Static HTML mockups of the Dashboard and the Item page in three directions, for the user to
choose from (P14 task 1). They are not part of the app and are not built or served by it.

| Folder | Direction | Reference family | Typefaces |
|---|---|---|---|
| `terminal/` | Trading terminal: dense, sharp, monospace numbers | TradingView, a broker's terminal | IBM Plex Sans, IBM Plex Mono |
| `fintech/` | Modern fintech: airy, large numbers, gradient charts | Linear, Stripe, Vercel dashboards | Geist, Geist Mono |
| `warcraft/` | Warcraft-flavoured: gold accents, display titles, quality colours, icons | Wowhead, TradeSkillMaster, Raider.IO | Cinzel, Alegreya Sans |

- Open `<folder>/dashboard.html` or `<folder>/item.html` in a browser; no server is needed.
- `shots/` holds each page at 1440 and 390 px. Regenerate with
  `node docs/plan/design/shared/shoot.cjs [terminal|fintech|warcraft]` (uses the Playwright of
  `frontend/`, or a global one); the script fails when a page scrolls sideways at 390.
- `shared/mock.js` has the numbers and the chart drawing. The numbers are the dev dataset's (the
  values of `docs/plan/screens/P10` and `P11`); the item names are stand-ins for the dataset's
  "Synthetic ..." names. The fair-value band is drawn wider than the dataset's (2s 60c) so that
  it can be seen.
- Charts are hand-drawn SVG so the files need no build. The app keeps ECharts: every mark in the
  mockups exists there (line with a gradient area, a mark area for the band, mark lines for the
  limits, scatter marks for trades, a second grid for the quantity strip).
- Item icons are placeholder tiles. The app shows the icons it already stores from the API.
- Fonts: the candidates were all under the SIL Open Font License 1.1 (from the `@fontsource`
  packages). Since session 2 only Geist and Geist Mono are kept, in `frontend/src/assets/fonts/`;
  the other files are deleted, so the terminal and Warcraft mockups now open in system fonts
  (their screenshots in `shots/` show them as designed).
