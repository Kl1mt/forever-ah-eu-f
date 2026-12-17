# P12 — Onboarding and help

**Goal.** A new user can set the tool up and understand what it shows without asking the
owner: a forced password change, a short setup wizard, a "getting started" checklist, a
help section inside the app, and one honest message about what works while the price
history is still short.

Added 2026-12-17 at the user's request, after the move to a public domain: the site has
about ten users and no guidance. Runs before the hardening phase (P13) and the redesign
(P14). It replaces the `docs/user-guide.md` task that the hardening phase used to carry.

**Prerequisites.** P11 merged (it is).

**Read.** `docs/spec/09-app.md` (sections 1 and 2), `docs/spec/02-data-model.md`
(section 5). For the help texts: the existing page
`frontend/src/pages/HelpRecommendations.tsx`, and only the section of spec 05, 06, 07 or
08 that defines a number or rule an article states. Do not read whole specs for this.

## User answers (2026-12-17)

- Wanted: an automated walkthrough on first login, how to set the tool up, and "a wiki of
  some sorts".
- Order agreed: this phase, then hardening (P13), then the redesign (P14). Build the pages
  from the shared components so the redesign restyles them without rework.

## Decisions to confirm at the start of the session

Recommended on 2026-12-17; the user said "write the plan" without answering each one, so
ask once before building.

1. **Checklist, not a spotlight tour.** A wizard for the settings plus a checklist card on
   the Dashboard. No tour that steps through page elements: people click through them
   and they break when a page changes (and P14 changes every page).
2. **Help lives in the repository**, not in a user-editable wiki: with one admin and ten
   users, text that ships with the code stays in step with the specs.
3. **Help format.** Recommended: Markdown files under `frontend/src/help/`, rendered in
   the app. This needs one new frontend dependency (a Markdown renderer): name it and
   ask, as the stack rule requires. Alternative without a dependency: pages written as
   components, like the existing help page.
4. **Forced password change**: yes (see the design).
5. **Problem reports** go to the database and the admin panel; Discord gets one line
   without the report text, because the channel is shared by all users.

## Design

- **Forced password change.** New column `app_user.must_change_password` (migration
  0015). Set when an admin creates an account or resets a password (API and `fah users`),
  cleared when the user changes their own password. While set, every endpoint except
  session, password change and logout answers 403 with the code
  `password_change_required`, and the app shows only the change-password step. For the
  accounts that exist today: find out from the code how `password_changed_at` is written
  and whether it tells an admin-set password from a user-set one; if it does not, set the
  flag for every non-admin account and tell the user before the deploy.
- **Setup state.** One `user_setting` key `onboarding`: `wizard_done`, `dismissed`,
  `confirmed` (the steps the user confirmed that have a default, such as the home house)
  and `seen_news` (see "What's new"). Whether a step is done is computed from the real
  data where possible (budget above 0, at least one character with a profession, wallet
  gold entered, an alert rule or a daily plan time), so the checklist cannot drift from
  the settings.
- **Wizard**, shown after the first login until finished or skipped; every step except
  the password can be skipped, and the wizard can be reopened from Help and Settings.
  1. Password (forced).
  2. Home auction house and time zone (the browser's zone preselected).
  3. Budget and risk profile, in plain words: what the budget limits, what each profile
     trades. Conservative is preselected for a new user until the backtest (P16) has
     measured the advice (master plan, section 7). Budget 0 stays "not set".
  4. Characters and professions (the existing editor).
  5. Optional: wallet gold, the daily plan message time, Discord on or off.
  6. "What next": today's plan, how to log a trade, where the help is.
- **Getting started card** on the Dashboard: the open steps and three first actions (read
  today's plan, log a first trade, set a first alert), each with a link. Dismissible;
  reachable again from Help.
- **Data readiness.** One endpoint and one component that say how many days of history
  the home house has and what that unlocks (which statistics, which strategies, full
  confidence). The thresholds are read from the constants the analytics and strategy
  code uses, never typed into the text. Shown on the Dashboard and wherever a list is
  empty or thin for lack of history (Flips, Crafting, Item); it replaces the separate
  texts those pages have today.
- **Help section** at `/help`, in the navigation for every user. Articles: getting
  started; how recommendations work (the existing page, moved here); Dashboard and the
  daily plan; Market and the Item page (how to read the charts and the order book);
  Flips; Crafting; Inventory and logging trades; Alerts and Discord; glossary (tier,
  confidence, fair value, conservative profit, break-even, cut, deposit, sku, estimated
  sales); questions and answers ("why is my list empty", "why does the game show another
  price", "why not enough history"); what's new. A search box over titles and glossary
  terms. Every page header gets a "?" link to its article, and the tier, confidence and
  "estimated" markers link to their glossary entries.
- **Every number and rule in a help text comes from a spec or a code constant.** Where the
  code has the value, the text takes it from the code (as the existing page does with
  `TIER_HELP`). No game rule is written from memory.
- **What's new.** A short dated list in the help section and a dot on the Help entry until
  the user has opened it (`onboarding.seen_news`). Add one line to CLAUDE.md under "End
  of every session": a phase that changes what users see adds an entry.
- **Report a problem.** A small form (text, the page it was sent from) behind the help
  section: `POST /api/feedback`, table `feedback`, a list in the admin panel, rate
  limited per user.
- **No phase numbers in text the user reads.** The navigation and some placeholders say
  "Coming in P16" or "arrives in P10": replace them with plain words.

## Tasks

Two sessions are expected: tasks 1 to 5, then 6 to 10.

1. Migration 0015 and the forced password change in the API, the CLI and the login flow.
   Tests: a flagged user gets 403 from every other endpoint; the flag clears on the
   user's own change and returns on an admin reset.
2. The `onboarding` setting, its validation and the rules that compute each step. Unit
   tests for the step rules.
3. The wizard and the "getting started" card.
4. The readiness endpoint and component; replace the per-page texts. Test: the numbers
   shown equal the constants in the code.
5. Remove phase numbers from user-facing text. A test that fails on `P\d\d` in rendered
   navigation and placeholders.
6. Help section: routing, navigation entry, article list, search, the existing page
   moved in (keep the old URL working).
7. The articles. Keep each short; one worked example of reading a plan ("buy up to N at
   or below X, list at Y for D hours") with numbers from the dev dataset.
8. "?" links on every page and glossary links on the shared markers. Test: every entry
   of the navigation has an article.
9. What's new and the problem report.
10. Page checks (`frontend/e2e/`): first login of a fresh user through the wizard to the
    Dashboard; help search; a problem report reaching the admin panel. Screenshots at
    1440 and 390 in `docs/plan/screens/P12/`. Specs 02 and 09 updated.

## Acceptance criteria

- A newly created account cannot use anything before changing its password, through the
  UI and through the API.
- A fresh user can finish the wizard in a few minutes, and the settings it wrote are the
  ones the Settings page shows.
- The checklist reflects the real state: setting a budget on the Settings page ticks the
  step.
- Every page in the navigation has a help article and a link to it.
- The readiness message shows thresholds taken from the code.
- No phase number appears in text a user can see.
- All tests, lint and type checks pass; screenshots exist.

## Out of scope

The visual redesign (P14). Spotlight tours over page elements. Public sign-up, email,
two-factor login (reconsidered in P13). A wiki users can edit. Translations.

## Deploy

Standard update commands (both compose files, see STATUS "How to run"). Tell the users
that their next login asks for a new password if the flag was set for existing accounts.

## Hand-off

Which decisions were confirmed, how existing accounts were flagged, and the list of
articles, so later phases know where to add theirs (P16 adds the Model page article).
