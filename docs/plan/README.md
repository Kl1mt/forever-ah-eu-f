# Forever AH Trader — master plan

Planned 2026-12-15. Built phase by phase, one Claude session per phase.

## 1. What is being built

A private web app on your VPS that makes gold on the WoW: Forever auction house:

- **Collects** every auction of the three EU Normal houses (Alliance 111, Horde 114,
  Blackwater 117) from Blizzard's API each hour and keeps the price history.
- **Estimates sales** by comparing consecutive snapshots, so it knows what actually
  moves, not just what is listed.
- **Analyses** each item: fair value, volatility, trend, liquidity, the daily and weekly
  price cycle, and a price forecast with honest error bands.
- **Recommends**: what to buy and up to which price, how many, what to list it for and
  when; which recipes pay and how many to craft; when to sell what you hold. Everything
  is ranked by conservative profit per gold invested per day and fitted to your budget.
- **Tracks** your trades, positions, profit and net worth, and scores its own past advice.
- **Alerts** you on Discord when a good opportunity or a watched price appears, and sends
  a daily plan.

The old Gemini app in this repository was a browser page over a third-party site's API.
Nothing of it is kept; P01 deletes it.

## 2. Decisions made with you

| Topic | Decision |
|---|---|
| Data source | Blizzard Battle.net API directly, with your own API client |
| Scope | EU, Normal ruleset; all three houses collected; Alliance is the home house; Horde ready when you make a character |
| Hosting | Your Debian 13 VPS (2 cores, 4 GB), Docker Compose |
| Item names and vendor prices | Blizzard first; Wowhead's tooltip endpoint for the half of items Blizzard lacks (tested, works). No addon is needed for names (P18) |
| Building | Claude Opus 5.5, one phase per session, each kept to roughly half of its context |
| Review | The complete code and logic review (P15) and the review of the backtest (P17) run on Claude Fable, not on the model that wrote the code (2026-12-17) |

## 3. Architecture

```
 Blizzard API ──(6 streams, hourly)──▶ worker ──▶ raw archive (Parquet, 60 days)
                                        │
                                        ├─▶ normalize ─▶ price metrics ─┐
                                        ├─▶ lifecycle diff ─▶ sales ────┤
                                        │                               ▼
 Wowhead tooltips ─▶ item metadata ─▶ PostgreSQL ◀── statistics, forecast, opportunities
                                        ▲
                         api (FastAPI) ─┘◀── Caddy (HTTPS) ◀── you (browser, phone)
                                        │
                                        └─▶ Discord alerts and daily plan
```

Principles that shape everything (details in the specs):

1. **Raw first, replayable.** Every snapshot is archived before processing. When an
   inference rule improves, history is recomputed. No hour of data is ever wasted.
2. **Integer copper, UTC, pure functions.** Pricing, fees and strategies are pure
   functions with worked examples as tests.
3. **Limit orders, not auctions.** Advice survives the hour of staleness.
4. **Conservative numbers decide.** Ranking uses the conservative profit; expected profit
   is shown beside it.
5. **No history, no advice.** Each number knows whether it has enough data behind it.

## 4. Phases

Each phase is one session. Kickoff prompt for every session:

> Execute phase PNN of the plan. Read CLAUDE.md, docs/plan/STATUS.md and
> docs/plan/phases/PNN-*.md first, then only the specs that phase lists. Work on a new
> branch, open a pull request to main when the acceptance criteria pass, and update
> STATUS.md.

| Phase | Title | Needs | You do |
|---|---|---|---|
| P01 | Foundation and API verification | Blizzard API client | enter credentials in the secure form |
| P02 | Collector, archive, price metrics, first deploy | P01 | run the install script on the VPS; in-game check C3 |
| P03 | Item metadata and vendor data | P02 | deploy |
| P04 | Listing lifecycle and inferred sales | P02, a day of data | in-game checks C1, C2, C4, C5; deploy |
| P05 | API, login, web shell, HTTPS | P03 | choose a hostname; deploy |
| P06 | Market and item pages | P04, P05 | deploy |
| P07 | Statistics, seasonality, forecast | P06, a week of data | deploy |
| P08 | Fees, opportunity engine, Flips page | P07 | set budget and risk profile; deploy |
| P09 | Recipes and crafting | P08 | tell it your professions; deploy |
| P09B | Multiple users (accounts, per-user settings, characters, admin) | P09 | create the users; share the Tailscale machine |
| P10 | Ledger, inventory, sell advisor | P09B | deploy; start logging trades |
| P11 | Alerts, Discord, daily plan | P10 (per-user, after P09B) | create a Discord webhook; deploy |
| P12 | Onboarding and help (forced password change, setup wizard, help section) | P11 | confirm five decisions; deploy; tell the users |
| P13 | Hardening, backups, security review | P12 | test a restore; decide on two-factor login; deploy |
| P14 | Redesign (visual identity, charts, motion, phone layout) | P12, P13 | name sites you like; pick a direction from mockups; look at each session's screenshots |
| P15 | Complete code and logic review (on Claude Fable) | P14 | start the sessions on Fable; read the summary; agree a replay if one is needed |
| P16 | Backtest and calibration | P15, three weeks of data | deploy |
| P17 | Closing pass (capacity, backtest review, open checks, clean-up) | P16, two months of data for the retention check | open checks on the VPS |
| P18 | In-game companion addon and trade import (sessions A1, then A2 to C in one, C2 after the first evening of play, D; all but D can run next to P16) | P10; the last session also P16 | agree the scope; try one line in TSM; install the addon; one evening of play with it, then its file into session C2; deploy three times; three commands on the VPS (one for C2, two for D) |

**Renumbered on 2026-12-17.** P12, P14, P15 and P17 are new. The backtest was P12 and is
now P16; the addon was P14 and is now P18; hardening keeps P13 but moved in front of the
backtest, and its last tasks became P17. Finished phases keep their numbers (P09B too:
code, screenshots and notes refer to it).

**Timing.** Run P01 and P02 on the same day: history only exists from the first
snapshot the collector stores, and nothing can recover the hours before it. P03 to P06
can follow at any pace. P07 gives real results after about a week of data and P16 after
about three; both can be built earlier, but their acceptance checks on real data wait.
P12 to P15 need no new data, so they fill the wait: 21 days of history exist from
2027-01-05. The first two sessions of P15 (pipeline and arithmetic) should be done before
about 2027-01-14, while the archive still holds every hour for a replay (see the phase
file). P17's retention check needs history older than the retention, about 2027-02-13.

**Order can flex.** P09, P10 and P11 are independent of each other once P08 is merged,
except that P09B (added 2026-12-16) must come before P10 and P11: they store per-user data.

**If a session runs long.** P02, P04 and P08 are the largest. A session that grows too
big commits its work, writes a Resume note in STATUS.md and asks you to start a fresh one
with "Continue phase PNN" (the rule is in CLAUDE.md). Nothing is lost by splitting.

## 5. How sessions stay small and correct

- Each phase file names the few spec files to read. Nothing else needs to be loaded.
- `docs/plan/STATUS.md` is the hand-off: what is done, what changed, how to run things.
- Specs carry worked examples that become tests, so a session cannot drift from the
  intended arithmetic without a failing test.
- Facts about the game and the API live in `docs/plan/FACTS.md` with a certainty tag.
  Assumptions have a named diagnostic or a short in-game check for you.
- A session that finds a contradiction stops and asks instead of improvising.
- Merge each phase's pull request before starting the next session; new sessions start
  from `main`.

## 6. What you need to prepare

1. **Blizzard API client** (free): <https://develop.battle.net/access/clients> →
   Create Client, any name, redirect URL `http://localhost`. Keep the client id and
   secret for P01 (entered in a secure form, never in chat).
2. **VPS**: root SSH access, and the output of `df -h /` (disk size decides how much
   history is kept; 40 GB or more is comfortable).
3. **A hostname** for the app (a subdomain you own, or a free dynamic-DNS name) before P05.
4. **A Discord server and webhook** before P11 (Server Settings → Integrations → Webhooks).
5. **Ten minutes in game** for the checks in FACTS.md section 5.

## 7. Recommendations

**About the tool**

- *Know where the edge is.* The data is up to an hour old, and players with scanning
  addons see bargains first. The tool earns from things a scan does not show: dips that
  statistically revert, the weekday and hour cycle (raid nights), crafting spreads with
  correct fees and sizing, and not over-buying thin markets. The plan is built around that.
- *Trust is earned by measurement.* The Model page (P16) reports how the advice would have
  performed and how well predictions matched outcomes. Use the conservative profile until
  it has three weeks of results.
- *Log your trades* from P10 on (one click from an opportunity). It is the only ground
  truth for the sales estimate and the only way to see real profit per strategy.
- *Alliance and Horde later.* Horde and Blackwater data is collected from day one, so
  when you make a Horde character the history is already there. Moving goods between the
  factions through Blackwater is deliberately left out of the first version.
- *Events move prices.* The Spring 2027 content update will shift demand (consumables,
  resistance gear). After P16, an "events calendar" that tags affected items would be a
  worthwhile addition; it is listed under "Later".

**About the process**

- *Start the collector today.* It is the one thing that cannot be caught up later.
- *One optional exception to "Blizzard only".* A one-time import of the last 60 days of
  hourly prices from the community site forever-ah.com would give the statistics a
  month of history on day one. It is off in this plan because you asked for Blizzard
  data only; say so if you want it added to P07 as a clearly marked seed.
- *A complete review by a second model.* P15 reviews all code and logic on Claude Fable
  before the backtest tunes anything; P17 does the same for the backtest itself.
- *Review the two phases where an error costs the most*, P04 (sales inference) and P08
  (profit arithmetic): after merging each, a short separate session running `/code-review`
  on that pull request is cheap insurance.
- *The repository is a public fork.* The plan never commits secrets, and only market data
  goes to the `dev-data` branch. If you want your settings and strategy tuning private,
  create a new private repository and push this one into it before P01 (a fork of a
  public repository cannot be made private).
- *The API is unofficial for Forever.* Blizzard has not documented these endpoints and
  has changed them before. The collector validates every snapshot and alerts on drift
  rather than storing nonsense; expect to spend a short session on a fix some day.

## 8. Later (not in these phases)

- Alliance to Horde transfer routes through Blackwater.
- Bid sniping on auctions with low bids and little time left.
- An events calendar (raid releases, holidays) with tagged items.
- German item names (the data is stored in all locales already).
- Market-reset detection (buying out a thin market) with strict safety limits.

## 9. Files

| Path | Purpose |
|---|---|
| `CLAUDE.md` | rules every session follows |
| `docs/plan/STATUS.md` | progress, hand-off notes, how to run |
| `docs/plan/FACTS.md` | game and API facts with certainty |
| `docs/plan/phases/PNN-*.md` | the work order of each session |
| `docs/spec/01` to `13` | behaviour specifications with worked examples |
