# P14 — Redesign

**Goal.** The app looks and feels like a designed product: its own visual identity, clear
hierarchy, market charts worth looking at, purposeful motion, and a phone layout that
works beside the game. Behaviour and numbers do not change.

Added 2026-12-17 at the user's request ("less like AI did it and more like a fancy modern
website, with nice market graphs, animations, polished"). Runs after hardening (P13) and
before the review (P15), so the review sees the final frontend and the Model page (P16)
is built in the new design from the start.

**Prerequisites.** P12 and P13 merged.

**Read.** `docs/spec/09-app.md` (section 2). Session 1 also looks at the newest
screenshots in `docs/plan/screens/` (one Dashboard, one Item page, one phone page) to
know the starting point. No other spec: this phase changes presentation only.

## What is wrong with the look today (2026-12-17)

- Stock defaults: system font, default shadcn/ui cards, native dropdowns.
- No hierarchy: every block is the same bordered card at the same weight.
- A paragraph of grey text under almost every card title.
- The Item page's price chart: the "listed" bars fill the plot and drown the price line.
- The Item page is about 2,600 px tall with no way to jump between its parts.
- At phone width the Market table cuts off its price column.

## Design brief

- One direction, chosen by the user from mockups, carried through every page. The three
  to mock up: **trading terminal** (dense, sharp, monospace numbers), **modern fintech**
  (airy, large numbers, gradient charts), **Warcraft-flavoured** (gold accents, a display
  typeface, item quality colours and icons up front; our own styling, no Blizzard art
  beyond the item icons the API already gives us).
- Hierarchy before decoration: one thing per page is the hero (today's plan, the price
  chart, the opportunity). Fewer borders, more spacing, a real type scale.
- Explanations move out of the page into small info popovers that link to the help
  articles of P12.
- Motion has a reason and is short (about 150 to 300 ms): a number ticks when a new
  snapshot changes it, a changed row flashes once, a chart draws in, rows and pages
  transition. Nothing loops, nothing delays a click, and everything is off under
  `prefers-reduced-motion`.
- This is a tool used beside the game: density and speed matter more than effects.

## Decisions to confirm

Ask at the start of session 1, and record the answers in STATUS.md.

1. **Reference sites.** Two or three sites whose look the user likes (asked 2026-12-17,
   not yet answered).
2. **Direction**, after the mockups.
3. **Fonts.** Self-hosted font files with an open licence, served by our own server (the
   browser must not call a font service). New files in the repository: ask.
4. **Stack additions.** Charts stay on ECharts and components on shadcn/ui and Tailwind.
   Motion uses CSS and the browser's view transitions first; an animation library or a
   command-palette component is a new dependency: name it and ask before adding it.
5. **Dark only** stays (spec 09) unless the user asks for a light theme.

## Tasks

Four sessions are expected: 1 direction, 2 foundation, 3 and 4 pages.

**Session 1: direction**

1. Three mockups of the Dashboard and the Item page as static HTML with dev-dataset
   numbers, each at 1440 and 390, kept in `docs/plan/design/` and out of the app bundle.
   Show the user screenshots; the user picks one, or a mix.
2. Write the design system into spec 09 section 2: colour tokens, type scale, spacing,
   radius, elevation, motion rules, chart rules, the phone breakpoints.

**Session 2: foundation**

3. Tokens and fonts in `frontend/src/index.css`; the shared components restyled (button,
   card, table, inputs, badges, gold amount, item link, snapshot age, confidence meter,
   "estimated" and "not enough history" markers); real select, popover, dialog and tabs
   components in place of native controls.
4. Layout shell: navigation, page header, a top bar with a global search for items and
   pages (Ctrl+K) and the live data age: a countdown to the next expected snapshot and a
   refresh of the open page when a new one has been processed.
5. Chart theme in `frontend/src/components/Chart.tsx`: the palette from the tokens (no
   hard-coded colours), crosshair, zoom, tooltips, the draw-in animation.
6. Motion helpers (number tick, row flash, page and row transitions) with the
   reduced-motion switch in one place.

**Sessions 3 and 4: pages**

7. **Dashboard as "what to do today"**: the buy, craft and sell lists as actions that can
   be ticked; ticking opens the existing trade form prefilled, so the action is logged.
   Net worth and profit as the secondary block; system health stays admin only and moves
   to the bottom.
8. **Item page**: the price chart as the hero (price line with a soft area, sold and
   listed quantity in their own strip below, fair value as a shaded band, the plan's buy
   and sell limits as lines, the user's own buys and sells from the ledger as marks); a
   sticky section bar; the weekly pattern, forecast, order book and statistics restyled.
9. **Market and Flips**: a small 7-day price line in each row (one endpoint that returns
   the series for the rows on screen, from stored daily or hourly data, within the page's
   response-time target; spec 09 section 1 gets the row); saved views (filters and
   columns per user, in `user_setting`).
10. **Crafting, Recipe, Inventory, Alerts, Settings, Help, Login, wizard, admin pages**
    in the new system.
11. **Phone layout**: tables become card lists under the phone breakpoint, filters
    collapse into a sheet, no page scrolls sideways at 390.
12. Page checks updated; before and after screenshots of every page at 1440 and 390 in
    `docs/plan/screens/P14/`; spec 09 matches what was built; a "what's new" entry.

## Rules for this phase

- **No number changes.** No formula, API meaning, rounding or sufficiency rule is touched.
  Money stays integer copper and is formatted by the existing helpers.
- The shared markers of spec 09 stay, restyled: coloured gold amounts, the snapshot-age
  badge, the "estimated" marker, "not enough history" instead of a weak number.
- Every existing page check in `frontend/e2e/` passes after each session; if a check must
  change, it changes because the page's structure changed, not its content.
- Measure the built JavaScript and CSS size and the Dashboard's load on the dev dataset
  before session 2 and after session 4, and record both in STATUS.md; ECharts stays in
  its own lazily loaded chunk.
- Text contrast of at least 4.5 to 1, visible keyboard focus, and profit or loss never
  shown by colour alone (the sign stays).
- The user looks at the screenshots at the end of every session before the next begins.

## Acceptance criteria

- The user has chosen the direction and signed off each session's pages.
- Every page uses the tokens: no hard-coded colour outside the theme file, in components
  or in chart options (a test or a lint rule checks it).
- No sideways page scroll at 390 on any page; the Market table is readable there.
- All page checks, unit tests, lint and type checks pass.
- Before and after screenshots and the size and load numbers are recorded.
- Spec 09 section 2 describes the design system as built.

## Out of scope

New analytics, strategies or recommendations. The Model page (P16 builds it in this
design). A light theme, unless decision 5 changes. Translations.

## Deploy

Standard update commands after each merged session; the pages work between sessions
because the foundation lands first.

## Hand-off

The chosen direction, the dependencies added, the measurements, and how a later phase
adds a page in this design (which components, which tokens).
