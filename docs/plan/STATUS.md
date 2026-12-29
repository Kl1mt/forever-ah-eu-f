# Status

Updated by every session. Newest notes at the top of each section.

## Phases

- [x] P01 Foundation and API verification
- [x] P02 Collector, archive, price metrics, first deploy (PRs 3, 4, 5, 6); collector live
  on the VPS since 2026-12-15 13:26 UTC
- [x] P03 Item metadata and vendor data (code done; VPS coverage report pending, see
  hand-off)
- [x] P04 Listing lifecycle and inferred sales (code done; VPS validation pending, see
  hand-off: replay, gate, sanity check, timing, dev dataset)
- [x] P05 API, login, web shell, HTTPS (PR 11; VPS checked 2026-12-16)
- [x] P06 Market and item pages (PR 14; VPS check passed 2026-12-16)
- [x] P07 Statistics, seasonality, forecast (code done; real-data checks, task 9 and the
  tier A band coverage wait for history until about 2027-01-12, see hand-off)
- [x] P08 Fees, opportunity engine, Flips page (code done; the twenty-opportunity sanity
  review waits for VPS history with tiers A to C, see hand-off)
- [x] P09 Recipes and crafting (code done; the fifteen-recipe sanity review, task 12,
  waits for VPS history with statistics, see hand-off)
- [x] P09B Multiple users (added 2026-12-16 at the user's request; before P10). Session 1:
  tasks 1, 2, 3, 6 (PRs 26, 27); session 2: tasks 4, 5, 6b, 7, 8, 9 (branch
  `claude/focused-brahmagupta-3m05c9`). Deploy, then a VPS check, see hand-off
- [x] P10 Ledger, inventory, sell advisor (session 1: tasks 1 to 4, the backend, PR 29;
  session 2: tasks 5 to 9, the P09B purchase subtraction, page checks, PR 30). VPS check
  passed 2026-12-16
- [x] P11 Alerts, Discord, daily plan (session 1: backend, tasks 1 to 5 and the task 6
  endpoints; session 2: pages, tasks 6 and 7; PR 32). VPS check passed 2026-12-17: test
  message and the stopped-worker `collector_stale` alert reached Discord
- [x] P12 Onboarding and help (new 2026-12-17). Session 1: tasks 1 to 5 (PR 37, branch
  `claude/jolly-shannon-vsxyvj`); session 2: tasks 6 to 10 (branch
  `claude/ecstatic-franklin-gowsro`, holds both sessions). Not deployed yet, see hand-off
- [x] P13 Hardening, backups, security review (moved in front of the backtest 2026-12-17).
  Session 1: tasks 1 to 3, the lockout; session 2: tasks 4 to 8 (branch
  `claude/magical-hopper-xe547k`, holds both; PR 39). Deployed 2026-12-17, VPS restore
  test passed, security checklist complete (SSH switched to keys only)
  Session 1 (branch `claude/sharp-turing-38f4ok`): tasks 1, 2, 3 and the lockout part
  of 6 done; see the Resume note in the hand-off
- [x] P14 Redesign (new 2026-12-17). Session 1: direction, tasks 1 and 2 (PR 41); session
  2: foundation, tasks 3 to 6 (PR 42); session 3: pages, tasks 7 to 9 (PR 43); session 4:
  the other pages, the phone layout, the after screenshots and the final measurement,
  tasks 10 to 12 (PR 45, branch `claude/ecstatic-ramanujan-kbuhvd`). The user's sign-off of the
  session 4 screenshots (`docs/plan/screens/P14/after/`) is the one open criterion
- [x] P15 Complete code and logic review, on Claude Fable (new 2026-12-17). Session 1
  (areas A to C) done 2026-12-18 and continued the same day: B-1 and B-9 coded
  (`PIPELINE_VERSION` 3), 32 more findings fixed. Session 2 (areas D to F and the
  carried-over points) done 2026-12-18: 16 defects fixed, three decisions of the user
  built (A-12 threshold, B-10 re-post rule with `PIPELINE_VERSION` 4, the budget counts
  stock held); deployed, replayed (version 4) and the recipes reloaded on the VPS by the
  user 2026-12-18. Session 3 (2026-12-18 and 19, PR 50): areas G to L read by seven
  reviewers, 59 confirmed findings; 19 carried-over points fixed (the 90-day log
  retention C-8 among them, migrations 0017 and 0018). Session 4 (2026-12-19 and 20,
  PR 51): the 59 findings fixed, the user's answers Q1 to Q13 built (a Discord
  channel per user among them; migrations 0019 and 0020), area K (72 tests), the pages
  checked in a browser. Merged and **deployed on the VPS by the user 2026-12-20**
  ("everything worked"). The user read the summary on 2026-12-21: **every acceptance
  criterion is met.** Check 11 was run on 2026-12-23; see "Hand-off notes".
  Reports `docs/plan/review-P15.md`, `docs/plan/review-P15-session3.md` and
  `docs/plan/review-P15-session4/`
- [ ] P16 Backtest and calibration (was P12; needs 21 days of data, from 2027-01-05).
  Session 1 (2026-12-23): tasks 1 to 4 and the metrics of task 5. Session 2 (2026-12-23):
  everything that can be built before the data is there (tuning command, track record,
  sales check, endpoints, Model page, help), and what the first backtest on the VPS taught
  (PR 65, merged 2026-12-26). **Left: the runs on the VPS from 2027-01-05, tuning, factors,
  findings; see the Resume note of session 2**
- [ ] P17 Closing pass (new 2026-12-17: the tasks of the old hardening phase that need the
  backtest or older data, a review of the backtest, the open real-data checks)
- [ ] P18 In-game companion addon and trade import (was P14). Agreed with the user 2026-12-24
  (`docs/spec/12-addon.md`, `docs/spec/13-addon-import.md`, facts in `FACTS.md` section 4b).
  **Sessions A1, A2, B1, B2 and C are built (2026-12-25; PR 67, merged 2026-12-26)**: the
  recorder, its download, "Copy for TSM" and the import with its page. **Session C2 is done
  (2026-12-29, PR 83, merged and deployed that day)**: the user's file read, two facts and the
  import corrected, the addon opened to every user, A10 settled on the VPS. "Copy for TSM" stays with
  the admin until check C8. **Next: session D, after some weeks of records and after P16**

**Phase numbers changed on 2026-12-17.** Old P12 (backtest) is P16 and old P14 (addon) is
P18; P13 is still hardening. Every reference in the code, specs, phase files and the
notes below was renumbered, so "P16" in a note written before that date meant "P12"
when it was written. One place could not change: the comment in migration
`0013_ledger.sql` says "P12" and means the backtest (applied migrations are checksummed).
Finished phases kept their numbers, P09B included.

## Data collection

- **Collector live since 2026-12-15 about 13:26 UTC** on the VPS (first snapshot in the
  database: 13:03 UTC). History begins here.
- VPS disk: 62 GB (`/dev/vda4`), 6.0 GB used after install (OS, Docker images).
- **Logs kept 90 days (user, 2026-12-18; built 2026-12-19, P15 session 3).** The daily
  maintenance deletes `job_run`, `diagnostic` and `alert_event` rows older than 90 days
  (`db.jobs.LOG_RETENTION_DAYS`), sparing the rows a reader needs (hand-off note). No row
  is that old before 2027-03-15.
- **Archive retention back to 30 days (user, 2026-12-18; confirmed as run at the start
  of the P15 continuation): `RAW_RETENTION_DAYS=30`** in the VPS `deploy/.env`.
  `HOURLY_RETENTION_DAYS` stays 70 (first hourly drop 2027-03-12). The first archive day
  (2026-12-15) is deleted about 2027-01-14, so a replay reaches the whole history until
  about 2027-01-13, and P16 finds its 21 days on 2027-01-05. About 1.25 GB more disk
  than option A below (69% at 3 months, 85% at 12). It can go back to 14 after P16 and
  after session D of P18, which follows the user's own auctions through the archive.
- **Retention since P13 (user, 2026-12-17, option A): `HOURLY_RETENTION_DAYS=70`,
  `RAW_RETENTION_DAYS=14`, Docker build cache capped at 1 GB**, and `sku_hour` in week
  pieces (migration 0016), so the database holds at most 77 days of hourly rows. 70
  because the weekly forecast recompute reads 68 days (`stats_job.FULL_SLOTS`).
  Projection from the VPS sizes of 2026-12-17 (sku_hour 13 MB an hour, 310 MB a day;
  sku_day about 33 MB a day, about 1 GB a month, kept forever; normalized archive 78 MB a
  day; raw JSON 159 MB a day for 3 days; hourly backup files about 43 MB a day kept 78
  days; sku_day backup files about 2.5 MB a day; eleven dumps without sku_hour and
  sku_day about 0.5 GB; system and images 5.5 GB; build cache 1 GB; WAL and temporary
  2 GB; other tables 0.3 GB), on the 62 GB disk:

  | | 3 months | 6 months | 12 months |
  |---|---|---|---|
  | A (chosen): 70 / 14 / 1 GB, week pieces | 41.6 GB, 67% | 44.9 GB, 72% | 51.5 GB, 83% |
  | before P13: 60 / 30 / 3 GB, monthly partitions | 49.7 GB, 80% | 53.0 GB, 85% | 59.6 GB, 96% |

  The hourly part levels off after about 77 days (24 GB in the database, 3.4 GB of
  backup files); after that only `sku_day` grows (1.1 GB a month with its files), so
  the disk alert (80%) fires after about 10 months. **Open for P17:** thin `sku_day`
  rows older than a year (e.g. skus with no sale that month) or enlarge the disk; decide
  with the measured growth then. The earlier projection below assumed 10 MB a day for
  `sku_day` and monthly partitions.
- Retention chosen: `HOURLY_RETENTION_DAYS=60`, `RAW_RETENTION_DAYS=30` (set in the VPS
  `deploy/.env`; the repository defaults stay 120 and 60). Projection at steady state:
  6 GB system + 17.6 GB `sku_hour` (12.3 MB/h, i.e. the measured 9.8 MB/h plus 25% for
  P04's flow columns) + 2.2 GB normalized archive + 0.4 GB raw JSON + 3.6 GB `sku_day`
  in the first year + 3 GB WAL and bloat + 4 GB backups (P13) = about 36 GB, 58% of the
  disk. Alternative offered: hourly 45 and raw 60 (about 32 GB). `sku_hour` is not pruned
  before P04 (rollup guard), so until then it grows about 7 GB per month.
- VPS first hour (13:03 UTC): 111 174,901 + 123,892 rows (17.9 + 10.8 MB JSON); 114
  165,134 + 112,886 (16.7 + 9.9 MB); 117 18,642 + 26,031 (1.8 + 2.3 MB). 66,775
  `sku_hour` rows, 40,937 skus over 7,764 items, `book_level` 184,643. Archive 5.8 MB JSON
  and 3.0 MB Parquet per hour.
- Measured by P02 (one live snapshot per stream, 2026-12-15 12:03 UTC, processed
  2026-12-15 12:15 UTC in the session and again in the worker container):
  - `sku_hour` 65,579 rows per hour (111: 29,461 + 1,427 skus; 114: 26,656 + 1,412;
    117: 5,425 + 1,198), 9.8 MB per hour with indexes, about 7 GB per month. That is
    about 3x spec 02's estimate (random-suffix gear: 7,758 items make 40,504 skus).
    Default retention (120 days) would need about 28 GB for `sku_hour` alone.
  - Archive per hour: raw JSON 5.6 MB (zstd 6), normalized Parquet 2.9 MB (zstd 9).
    Per day: 134 MB and 70 MB. `book_level` 180,417 rows. Database after one hour 47 MB.
  - Timing per stream (worker container): 1.9 s for 111 auctions, 1.7 s for 114
    auctions, under 1 s for the others; whole poll of six streams under 10 s.
    Peak RSS of `fah poll-once` over all six streams: 512 MB.
- Measured volumes (P01, one snapshot at 12:03 UTC 2026-12-15, decoded JSON):
  111 auctions 167,303 rows / 17.1 MB, commodities 118,304 / 10.3 MB;
  114 159,758 / 16.1 MB and 106,713 / 9.3 MB; 117 18,076 / 1.8 MB and 23,887 / 2.1 MB.
  About 57 MB per hour for six streams before compression. No `Content-Length`, so the
  wire size is unknown.

## User answers

- **P18 session C2 (2026-12-29), two answers:** the two facts that the first file contradicts (A7, A13)
  are corrected as recommended: a cancelled auction is known by the player's own click, and the time of
  a sale comes from the game's notice instead of the letter. And: until now only the game's own auction
  window was used, no other addon, so A2's "the hook also sees other addons" and check C8 stay open.
- **The budget and the goods of a craft (2026-12-28):** goods that are held count for the budget, but
  reagents for a craft of the plan only once (spec 07 section 6). Asked because it changes the
  rule of P15 that the stock counts.
- **P18 (2026-12-25):** build as much as possible now, also for the website; the user tests later.
  So sessions A2 to C were built in one go, before the first evening of play.
- **P18 scope (2026-12-24), four answers, all as recommended** (asked in a dialog once the plan
  stood):
  - Version 1 of the addon writes down **everything**: purchases, postings, sales, expired and
    cancelled auctions, crafts, goods sold to merchants, stock and gold.
  - Goods that were not bought cost **0, or what the user types** when the page asks.
  - What TSM has recorded since launch is **not read in now** (possible until about mid-February;
    spec 13 section 8).
  - **Lua** for the addon, `lupa` and `luacheck` for its tests only, never on the server: **yes**.
  - Told without an objection: the user uploads the file by hand; friends get the addon as a
    download from the tool, not from CurseForge; `RAW_RETENTION_DAYS` stays 30 until session D.
- **P14 decisions (2026-12-18, session 1).** Reference sites: "do all", so each mockup is
  steered to its own family (trading terminal: TradingView and broker terminals; modern
  fintech: Linear, Stripe, Vercel; Warcraft-flavoured: Wowhead, TradeSkillMaster,
  Raider.IO). Fonts: **yes**, self-hosted files under the SIL Open Font License in the
  repository, served by our own server. **Dark only** stays. Stack additions: none asked
  yet (session 2 asks before adding any). **Direction: modern fintech** (chosen
  2026-12-18 from the three mockups, no mix asked for).

- **P15 session 4 (2026-12-19), the answers to Q8 to Q13 and Q18** (asked at the start
  of the session; Q14 to Q17 and Q19 are not answered and block nothing):
  - **Q8 yes:** the CSV "Check" says how many rows of the file are already in the
    ledger. Import still appends.
  - **Q10 yes:** the digest respects the user's quiet hours.
  - **Q11 yes:** "I bought this" opens the trade form with the price each, not the total.
  - **Q12 yes:** a tick on the Dashboard clears when the plan offers a new buy of the
    same item on the same day.
  - **Q13 yes:** a live restore of an older dump moves the day files of the replaced
    state into a dated folder by itself; it never deletes them.
  - **Q9, the user's own answer** (none of the three options offered): "I want a
    separate channel for the admin alerts ... I don't want all alerts for all users to
    be in the same channel." Asked how each user gets a channel, the user chose
    **"you list them in `.env`"**: the admin creates one private Discord channel per
    user, each with its webhook, and lists them in `.env` (login name = webhook). A
    user's rule alerts, digest and morning message go to that user's channel only; a
    user without an entry gets them in the app only. Built-in alerts go only to a
    second webhook, `DISCORD_ADMIN_WEBHOOK_URL`; without it they stay in the app. The
    shared `DISCORD_WEBHOOK_URL` is no longer used. Secrets stay in `.env` (hard rule).
  - **Q18: keep rule c** of spec 04 section 4. The user ran check 10 (the exceptions
    to "newest first" sit in the hours after the weekly maintenance of 2026-12-16 and
    in a second burst on 2026-12-19 00:02 UTC; `FACTS.md`); check 11 was added and run
    on 2026-12-23: the exceptions follow a pause of the snapshots. P16 decides whether
    the hours after a pause need a special case.
- **P15 session 3 (2026-12-19), seven answers: "everything as proposed except 5", then
  5 as well** (the
  seven questions put to the user at the end of the session; `docs/plan/review-P15.md`,
  "Questions for the user"). To build in session 4:
  - **Q1:** a gold amount typed with a decimal comma (`12,5`) is refused with a message
    to use a point; it is not read as 12.5.
  - **Q2:** units logged against a deal count for other users at most up to the deal's
    stored quantity (`opportunity.qty`) per user and opportunity.
  - **Q3:** the login lock changes in the code so that the spec's "about 20 guesses a
    day" holds (wrong passwords are also counted over a day); the sentence stays.
  - **Q4:** the lock stays per login name; an admin command lifts a lock without an
    api restart.
  - **Q6:** dips on Blackwater are offered to nobody whose home is another house. No
    setting is built in this phase (a new feature); the routes between houses stay.
  - **Q7:** the morning message leaves the limits out when the data is stale (the age
    at which the pages say "stale") and says why.
  - **Q5: yes ("End sessions on logout"), answered after an explanation.** The user
    had asked whether "password change" meant a new password at every logout; it does
    not (a password change already ends the user's sessions). Decided: logout and
    disabling an account make the server refuse every login cookie issued to that user
    before (one counter per user in the cookie's fingerprint, a migration). Accepted
    side effect, told to the user: logging out on one device logs the user out on all.
  - Q8 to Q19 were not put to the user one by one and are not answered; they can wait
    or be asked again by session 4 where a fix depends on one (Q8 to Q13).
- **P15 session 1 (2026-12-18):** the `expirable` rule of spec 04 section 4 changes as
  proposed in finding B-1 (**yes**; to be coded in the continuation session, with a
  replay). `RAW_RETENTION_DAYS`: recommended back to 30 until P16 is done, command given;
  **confirmed as run by the user at the start of the continuation ("set to 30 days
  now")**. The three-day lifecycle gate was run and passed.
- **P15 continuation (2026-12-18): B-9 yes** ("Add B-9 rule"): at equal price the
  newest commodity listing sells first, so a vanished listing is not counted as sold
  while a later-posted one at its price is still there. Coded with B-1 under
  `PIPELINE_VERSION` 3. **C-8: 90 days** ("keep the logs for 90 days"): `job_run`,
  `diagnostic` and `alert_event` rows older than 90 days are deleted by the daily
  maintenance, always keeping the two newest finished runs per job and the newest
  diagnostic per (name, house), as proposed. Not built yet (session 3, with the review
  of the alert and operations code that reads these tables); nothing is older than 90
  days before 2027-03-15, so nothing is lost by the wait.
- **P15 session 2 (2026-12-18), three answers.** **A-12:** "is this more like a safety
  measure? ... just do A as you recommended": a snapshot with under 50% of the rows of
  the stream's previous snapshot (at most 180 minutes older) is refused as schema
  drift. **B-10:** "Count as re-posted": a lone listing that vanishes and is followed
  in the same snapshot by a new listing of the sku at or below its price is not a sale
  (spec 04 section 4 rule d, `PIPELINE_VERSION` 4). **Budget:** "Count stock held":
  the daily plan spends the budget less the cost of the open positions (spec 07
  section 6).
- **P13 retention (2026-12-17, session 2), option A of three:** `HOURLY_RETENTION_DAYS=70`
  (the weekly forecast recompute reads 68 days), `RAW_RETENTION_DAYS=14`, Docker build
  cache 1 GB. Projection under "Data collection". `sku_day` thinning or a bigger disk is
  P17's decision (the disk passes 80% after about 10 months).
- **P13 decisions (2026-12-17), all as recommended:** off-site backups are **pulled by
  the user's own computer** over Tailscale (no credentials for another system on the
  VPS); **no two-factor login for now** (12+ character passwords, argon2, lockout and
  Caddy's login limit stay the defence; the app only reads and advises); **escalating
  login lockout plus an admin alert**: 15 min, 1 h, 6 h, then 24 h per further lockout
  of a username within 24 h of the previous one's end, and a `login_lockout` event to
  the admins (built in P13 session 1, spec 09 section 1).

- **Plan extended (2026-12-17), user experience.** The user asked for a first-login
  walkthrough, setup guidance and "a wiki", then for a redesign ("less like AI did it and
  more like a fancy modern website, with nice market graphs, animations, polished"), and
  for a complete code and logic review "by Fable and not Opus". Answers and decisions:
  - Order: onboarding and help (P12), hardening (P13), redesign (P14), review (P15),
    backtest (P16), closing pass (P17), addon (P18). The user wanted the redesign right
    after onboarding because the backtest waits for data; hardening went between them on
    the session's recommendation (public site, one manual backup) and the user said
    "write the plan".
  - Onboarding is a phase of its own, not a "B" phase, and the phases are numbered in
    order again.
  - **P12 decisions, answered 2026-12-17** (all as recommended): a setup wizard plus a
    "getting started" checklist, no spotlight tour; help in the repository, not an
    editable wiki; help as Markdown files under `frontend/src/help/` rendered with
    **`react-markdown`** (the one new frontend dependency, approved; no `remark-gfm`);
    forced password change, existing accounts with an admin-set password flagged too;
    problem reports to the database and the admin panel, Discord gets one line without
    the text.
  - **Not yet answered**, asked again by the phase files: the sites whose look the user
    likes, and the design direction (P14).
  - The review runs after the redesign and before the backtest (reasons in
    `docs/plan/phases/P15-review.md`); its first two sessions should be done before about
    2027-01-14 (see the hand-off note).
- Region EU, ruleset Normal, home house Alliance (111). Horde character possible later.
- Hosting: own Debian 13 VPS, 2 cores, 4 GB RAM.
- Metadata fallback: Wowhead tooltips; addon only if that fails.
- In-game checks (FACTS.md section 5), answered 2026-12-15 (P04):
  - C1 passed: commodities are bought by quantity; the price defaults to the cheapest and a
    buyer may pick a higher one, but the purchase still fills from the cheapest units up
    to it. Cheapest first holds. Commodity tolerance kept at 0 as a config value
    (`COMMODITY_TOL`); D2 on VPS data decides whether to loosen it (user's choice).
  - C2 durations 2 h, 8 h, 24 h (matches `DURATIONS_MIN`). Deposits per length (2026-12-16,
    P08): Dragonbreath Chili, vendor 3s, faction house: 2 h 15c, 8 h 60c, 24 h 1s 80c, i.e.
    5%, 20%, 60% as `fees.DEPOSIT_RATE_PCT` assumed. C2 fully passed.
  - C3 passed (house 111 is the user's Alliance AH; FACTS.md section 3).
  - C4 equal unit price: the most recently posted listing sells first.
  - C5 weekly reset Wednesday 05:00 CET. The user runs TSM; addons work (P18).
- **Public domain (2026-12-17):** the app will move from the tailnet name to a public
  domain with **plain DNS** (an A record to the VPS, Caddy's own Let's Encrypt
  certificate), chosen over a Cloudflare Tunnel. SSH stays on Tailscale. **Moved
  2026-12-17** (spec 10 section 3, `deploy/README.md`). The domain is in `deploy/.env`
  (`PUBLIC_DOMAIN`), not in this public repository; its DNS is at Cloudflare as an apex A
  record, "DNS only" (never proxied: the lockout needs real client addresses), no AAAA.
- Access (superseded for the web app on 2026-12-17, see above): Tailscale only, no port
  open to the internet (2026-12-15). The app's hostname
  will be the tailnet name `fah` (HTTPS via `tailscale serve`, decided in P05).
  Discord webhook: not created.
- **Alerts (2026-12-16, P11; the shared channel is superseded by the answer to Q9 of
  2026-12-19 above):** one Discord webhook in `deploy/.env`
  (`DISCORD_WEBHOOK_URL`), a channel shared by all users (no per-user webhooks); built-in
  system alerts go to the admin only, other users see a "data may be stale" banner.
- VPS: being reinstalled fresh (2026-12-15) before the P02 install.
- Professions (2026-12-16, P09): main Leatherworking 250 (165) and Skinning 300 (393);
  first alt Tailoring 148 (197) and Enchanting 169 (333); second alt Herbalism 60 (182),
  Alchemy planned (171). Profession ids in brackets. The Settings page (P09 frontend)
  should take characters with their professions, not one flat list (see the next item);
  the crafting job uses the union, highest skill per profession. Skill is checked against
  the recipe item's "Requires <Profession> (<skill>)" (spec 08 section 2b, PR 25).
- **Several users (2026-12-16, P09):** the tool will be used by more people than the
  owner; each needs their own login, settings (home house, budget, risk profile, time
  zone) and characters with professions. Answers: about 10 users now, maybe more; same
  realm and faction now, may change (home house stays per user); one admin, the owner,
  who alone sees the System pages and an admin panel; access via Tailscale sharing for
  now, a real public domain later (P09B prepares for it, a later phase moves). Planned as
  phase P09B between P09 and P10 (`docs/plan/phases/P09B-users.md`). Plan reviewed
  with the user the same day; the five decisions (other-plans counter now and logged
  purchases in P10; users private from each other but admin insight; no sign-up or
  two-factor; characters as planned; two sessions) are in the phase file. Today's code is
  single-user: one password (`APP_PASSWORD_HASH`), one `setting` table, opportunities and
  craft calculations generated with one user's settings.
- Budget and risk profile (2026-12-16, P08): the user has about 300 g; recommended and
  accepted: budget 300 g (3,000,000 copper) and the **conservative** profile (tier A only,
  `MIN_ROI` 0.25, at most 10% = 30 g per sku). To be set on the Settings page after the
  P08 deploy (`budget` 3000000, `risk_profile` conservative); the repository defaults
  stay balanced and 0 (0 = not set).
- Item tooltips (2026-12-16): show Wowhead's tooltip HTML, stored on our server and styled
  with our own CSS (option 1). Not Wowhead's `tooltips.js` embed: the browser never calls
  Wowhead. Eye candy; scheduled as P08 task 13 (see hand-off 2026-12-16, tooltips).

## Assumptions and diagnostics

| Item | State | Numbers |
|---|---|---|
| D1 time-left buckets and durations | **Gate PASS** on the VPS (2026-12-15 14:37 to 2026-12-18 14:37 UTC, 70 snapshots a stream, output pasted by the user in P15 session 1): 0.00% anomalies. Earlier: first live transition, 0 of 201,107 | 0 of 8,615,501 new auctions without a feasible duration; first time_left only LONG, MEDIUM, VERY_LONG (no SHORT); expired lifetimes near a duration 95.8% to 96.4%; `qty_increase` 0; `bounds_reset` 0.06% to 0.29% of new auctions (to look at, P15) |
| D2 cheapest first | **Gate PASS** on the VPS (same three days): 0.02% violations (limit 5%). C1 passed in game | 13 of 70,699 commodity partial fills behind a cheaper untouched survivor (111: 6 of 29,729; 114: 4 of 28,224; 117: 3 of 12,746). So `COMMODITY_TOL` stays 0 |
| C4 newest first at equal price | **Holds for 99.57%, not for all** (VPS, 79 transitions a stream, pipeline version 4, pasted by the user in P15 session 3). In game: C4 passed 2026-12-15. **The exceptions follow a pause of the snapshots (check 11, 2026-12-23): 666 of 25,726 (2.59%) in the 12 hours after a gap over 75 minutes, 37 of 126,354 (0.03%) otherwise**; rule c of spec 04 section 4 is kept (the user, Q18, 2026-12-19). **Check 10 (2026-12-19): 407 of 73,334 (0.55%), 193 of them in ten snapshots: the four hours after the weekly maintenance of 2026-12-16 and 2026-12-19 00:02 UTC; realm hours 16 to 00: 19 of 30,308 (0.06%).** Reason inferred, not proven: after a realm restart older listings are not taken newest first (`FACTS.md`) | 270 of 62,496 partial fills that had another listing of the sku at their price left a later-posted one whole (111: 137 of 26,839; 114: 97 of 25,423; 117: 36 of 10,234). Dev dataset: 0 of 2,196 |
| D3 commodity or not | none in both streams (P03, 18:04 UTC 2026-12-15, all houses); runs daily in maintenance (`diagnostic` name `D3`) | 0 of 7,805 item ids |
| D4 snapshot cadence | hourly at :03 for five hours (11:03 to 15:03 UTC 2026-12-15); a 20-s poll of all six streams from 13:51 to 15:51 saw nothing between rebuilds, and new snapshots were downloadable 2 to 25 s after `Last-Modified`. The minute drifts: after the 2026-12-16 maintenance gap it moved from :03-:04 to :02:30. Weekly maintenance skips snapshots (gap 01:03 to 04:02 UTC on Wednesday 2026-12-16, FACTS.md section 2) | Last-Modified 11:03:28-38 and 12:03:28-39 UTC on 2026-12-15; P02 measures properly |

## How to run

All backend commands run from `backend/`. Python 3.13 and `uv` are needed
(`curl -LsSf https://astral.sh/uv/install.sh | sh` if `uv` is missing).

```bash
cd backend && uv sync                       # install (creates .venv from uv.lock)
uv run ruff check && uv run ruff format --check   # lint
uv run mypy                                 # types (strict for strategy, pipeline, analytics)
uv run pytest                               # tests; db tests skip without DATABASE_URL
```

Local database for the `db` tests (cloud session or any Debian/Ubuntu box with the
`postgresql` package; uses the newest installed version, 16 in Claude cloud sessions):

```bash
scripts/dev-db.sh                           # from the repo root; prints the URL below
export DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_test
cd backend && uv run pytest -m db           # db tests only
uv run fah migrate                          # apply migrations to $DATABASE_URL
scripts/dev-db.sh stop                      # or `reset` to delete it
```

Live API check (needs `BLIZZARD_CLIENT_ID` and `BLIZZARD_CLIENT_SECRET`; in a cloud
session the proxy injects the real credentials for `oauth.battle.net`, so placeholders do):

```bash
cd backend && BLIZZARD_CLIENT_ID=proxy-injected BLIZZARD_CLIENT_SECRET=proxy-injected uv run fah verify
```

It writes `docs/plan/verify-report.md` and the fixtures in `backend/tests/fixtures/`.

Collector (P02). Same credentials note as above; `DATA_DIR` defaults to `./data`:

```bash
cd backend
uv run fah poll-once        # poll the six streams once, process new snapshots, print timings
uv run fah worker           # the loop: poll every 3 min, daily maintenance at 05:00 Paris
uv run fah status           # latest snapshot per stream, row counts, errors, disk (--json)
uv run fah maintenance      # run the daily job now
```

Item metadata (P03). The worker does this by itself between polls; by hand:

```bash
uv run fah items backfill [--vendors]   # drain the metadata queue now (no hourly caps);
                                        # --vendors first loads vendor_items.yaml
uv run fah items show 3041 [--raw]      # one item: metadata, skus, suffixes, vendor price
uv run fah items coverage [--json]      # share of skus and listed quantity named, by source; D3
```

Lifecycle (P04):

```bash
uv run fah replay --all                     # recompute flows from the normalized archive
uv run fah replay --house 111 --kind commodities --from 2026-12-16 --to 2026-12-17T12:00
                                            # a range is safe since P15: the 30 hours before
                                            # it are read for the state only, not rewritten
uv run fah rollup --from 2026-12-15         # recompute sku_day (realm days, Europe/Paris)
uv run fah diagnostics [--days 3] [--json]  # D1 to D4, class shares, the spec 04 gate
uv run fah export-dev [--days 21 --top 400 --raw-days 2]  # dev dataset to data/export/dev
```

Dev dataset in a session (once the user has published it):

```bash
git fetch origin dev-data
mkdir -p data/export/dev && git archive FETCH_HEAD | tar -x -C data/export/dev
cd backend && uv run fah import-dev --src ../data/export/dev   # empty database; --force replaces
```

Web app (P05). API: `uv run fah api` (needs `APP_PASSWORD_HASH`, `SESSION_SECRET`).
Frontend, from `frontend/` (Node 22): `npm ci`, `npm run dev` (proxies `/api` and `/icons`
to :8000), `npm run lint && npm run typecheck && npm test && npm run build`.
Local stack with real data and page screenshots (from the repo root):

```bash
scripts/seed-dev.sh                 # dev-db, database `fah`, dev dataset, maintenance + rollup
scripts/dev-stack.sh &              # API :8000 + built frontend :4173, password dev-password-123
node frontend/e2e/screens.cjs       # login, then each page at 1440 and 390 px -> docs/plan/screens/P05
PAGES=market=/market node frontend/e2e/screens.cjs docs/plan/screens/P06   # later phases
```

Redesign (P14): `node frontend/e2e/shell.cjs` (dev dataset: search, data age, controls,
motion, phone shell), `node frontend/e2e/phone.cjs` (seed `tests.seed_alerts`: every page at
390 px, card lists, the filter sheet; the daily plan from 375 to 1860 px with letters of 12 to
24 px; windows made narrower) and `node frontend/e2e/measure.cjs` (the Dashboard's load, median
of `RUNS` cold loads). Page checks choose and read a select through
`frontend/e2e/helpers.cjs` (`selectOption`, `selectValue`).

`scripts/dev-stack.sh` only builds `frontend/dist` if it is missing; run `npm run build`
after frontend changes. `fah set-password` prints the `.env` line (`--stdin` for scripts,
`--session-secret` for a new secret too).

Market pages (P06):

```bash
uv run fah latest                   # rebuild sku_latest (prices and rates) for every stream
node frontend/e2e/market.cjs        # P06 page checks against the seeded dev stack
PAGES="market=/market,item=/item/30516" node frontend/e2e/screens.cjs docs/plan/screens/P06
```

Backtest (P16; spec 11). It continues an interrupted run by itself; `--fresh` does not:

```bash
uv run fah backtest --all                       # everything recorded, three profiles, 100 g
uv run fah backtest --profile balanced --budget 500 --parts     # tuning and test part too
uv run fah backtest --profile balanced --set competition=2.0    # one setting changed
uv run fah backtest --profile balanced --certain                # sell only from certain sales
uv run fah backtest --user                                      # craft only with the user's professions
uv run fah backtest --all --blackwater                          # with trades on Blackwater (off otherwise)
uv run fah tune --profile balanced              # tuning tables (6 runs); changes nothing
uv run fah track-record                         # what the newest runs would set; --apply stores it, --clear removes it
```

Only one backtest runs at a time (`fah tune` counts as one). In a cloud session export
`DATA_DIR` as an absolute path, otherwise the runner finds no archived snapshots.

Statistics (P07):

```bash
uv run fah stats [--house 111]      # hourly run now (the worker runs it after each new snapshot)
uv run fah stats --all              # first full computation: seasonality and every sku's residuals
uv run fah model-quality            # forecast skill and band coverage into `diagnostic` (weekly in the worker)
```

P07 page checks and screenshots (synthetic house: weekly cycle, daily cycle, two days):

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_screens      # replaces database `fah`; then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
node frontend/e2e/analytics.cjs
PAGES="item-weekly=/item/1?house=111,item-daily=/item/2?house=111" node frontend/e2e/screens.cjs docs/plan/screens/P07
```

`frontend/e2e/market.cjs` needs the dev dataset (`scripts/seed-dev.sh`). It looks for its items
in the loaded dataset; where none fits, it fails and names what the dataset lacks. Only the step
for variants then reads "NOT CHECKED" and the script passes: no item in the dataset of 2026-12-23
has two variants. The next published dataset has some (`fah export-dev` adds them).

Opportunities (P08):

```bash
uv run fah opportunities [--house 111]  # regenerate now (the worker runs it after the statistics)
uv run fah items tooltips               # fetch every missing Wowhead tooltip now (one call a second)
```

P08 page checks and screenshots (synthetic house with books, a dip and a vendor flip,
tooltips on skus 6 and 9):

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_flips        # replaces database `fah`; then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
SHOTS=docs/plan/screens/P08 node frontend/e2e/flips.cjs
PAGES="flips=/flips,dashboard=/,item=/item/6?house=111" node frontend/e2e/screens.cjs docs/plan/screens/P08
```

SQL: `SELECT * FROM sales_rates(111, now(), 7)` (spec 04 section 6; one sku: add its id).

Crafting (P09):

```bash
uv run fah recipes load             # walk professions and recipes (about 2,500 calls, 4 minutes)
uv run fah recipes coverage [--json]  # recipes per profession, product and item metadata shares
uv run fah crafting [--house 111]   # recalculate every recipe now (the worker runs it after each snapshot)
```

SQL: `SELECT * FROM craft_calc WHERE house_id = 111 ORDER BY profit_total DESC NULLS LAST`.

P10 page checks and screenshots (the P09 seed plus a three-week ledger for `admin`:
88 trades, open positions on five skus, one below cost, a lost deposit, a vendor sale,
an "I bought this" partly sold, wallet entries). The script logs, edits and deletes
trades, so re-seed before running it again:

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_ledger       # replaces database `fah`; then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
SHOTS=docs/plan/screens/P10 node frontend/e2e/ledger.cjs
```

P09 page checks and screenshots (the P08 house plus five synthetic recipes, one craft
opportunity, a recipe item, two characters; `flips.cjs` needs the plain P08 seed, as the
craft row changes its counts):

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_crafting     # replaces database `fah`; then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
node frontend/e2e/crafting.cjs
PAGES="crafting=/crafting,recipe=/crafting/990010,recipe-subcraft=/crafting/990001,item=/item/10,dashboard=/,settings=/settings,flips-craft=/flips?strategy=craft" \
  node frontend/e2e/screens.cjs docs/plan/screens/P09
```

P11 page checks and screenshots (the P10 ledger seed plus six alert rules for `admin`,
one of them off, one evaluation of the user and built-in rules, a test event; the
synthetic house has only Alliance streams, so collector stale is active for the other
four and the banner shows). The script adds and deletes rules and saves settings, so
re-seed before running it again:

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_alerts       # replaces database `fah`; then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
SHOTS=docs/plan/screens/P11 node frontend/e2e/alerts.cjs
```

The review's fixes in a browser (P15): on the same seed and stack,
`node frontend/e2e/review-p15.cjs` (24 checks: login, every page by its link, the
chart's units per hour, the decimal comma, "I bought this", a trade edited twice, the
import check on the page's own export, the pages without a Discord channel, a phone, a
server that answers 502, logout on every device). It logs trades and logs out, so
re-seed before running it again. `phone.cjs` and this script fail on text that a box
cuts off (`clipped` in `helpers.cjs`).

Users (P09B). Accounts: `uv run fah users list|add|reset|disable|enable|unlock <name>`
(`--stdin` for the password, `add --admin`; `unlock` lifts a login lock at that name's
next login, `disable` then `enable` logs the user out everywhere; P15). Discord (P15):
`uv run fah discord-test [--user NAME]` sends a test message to the admins' channel or
to one user's. Page checks and screenshots (the P09 seed plus `bob`,
50 g conservative, and `carol`, disabled; the admin logs in as `admin`):

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_users        # replaces database `fah`; then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
SHOTS=docs/plan/screens/P09B node frontend/e2e/users.cjs
```

Onboarding and help (P12). The seeds of the earlier page checks (`seed_screens`, and so
every seed built on it, `seed_users`, `scripts/seed-dev.sh`) mark their accounts through
the setup wizard (`tests.seed_onboarded`, also runnable alone). The P12 check needs a
fresh account an admin created; it changes that account, so re-seed (or reset `erin` and
delete its `user_setting` and `wallet_log` rows) before running it again. Run
`users.cjs` before it on the same seed only if the names differ (`users.cjs` creates
`dave`):

```bash
cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah DATA_DIR=../data \
  uv run python -m tests.seed_users        # replaces database `fah`
printf 'erin password 12\n' | DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah \
  uv run fah users add erin --stdin        # then from the repo root:
scripts/dev-stack.sh &                     # (npm run build first after frontend changes)
SHOTS=docs/plan/screens/P12 node frontend/e2e/onboarding.cjs   # 14 checks
```

Backups (P13). The worker writes one daily after maintenance; by hand, and the restore
check into a scratch database (spec 10 section 4):

```bash
uv run fah backup [--rewrite-from 2026-12-16]   # dump + hourly/ and daily/ files in $DATA_DIR/backups
uv run fah restore latest --into fah_restore --replace --migrate --drop-after   # prints counts
                                     # (refuses when the copy would fill the disk past 80%:
                                     # --no-disk-check; P15)
bash deploy/restore.sh test          # on the VPS, from /opt/fah: the same in the worker image
bash deploy/restore.sh live fah-20261218T040012Z.dump   # disaster only: replaces `fah`
```

Failure drills (P13): `uv run pytest tests/test_drills.py` (db), and the SIGKILL script
`DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_drill uv run python -m
tests.drill_kill --delays 0.5,0.8,1.0,1.2,1.4` (empties that database; tune the delays so
kills land in different steps: the pipeline of a 200,000-row body takes about 1.2 s here).

Since P09B every state-changing API call needs the header `X-Requested-With: fah` (the
web app sends it; add `-H 'X-Requested-With: fah'` to curl, `headers=CSRF` to test
clients). `frontend/e2e/flips.cjs` needs the plain P08 seed (`tests.seed_flips`), not the
P09/P09B seeds (it counts rows).

The e2e scripts log in as `DEV_USER` (default `admin`). Five wrong logins lock the
username `admin` for 15 minutes; restart the API (`dev-stack.sh`) to clear the lockout.

On the VPS (from `/opt/fah`): `docker compose -f deploy/docker-compose.yml exec worker fah status`
(or `... exec worker fah items coverage`).

**Deploy command (the VPS is on the public domain since 2026-12-17): always both compose
files.** Give the user exactly this at the end of a session, nothing shorter:

```bash
cd /opt/fah && git pull && docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build
```

An `up` with the main file alone restarts Caddy on `127.0.0.1:8080` only and the public
address refuses connections (it happened after P14 session 3; the same command with both
files puts it back). `exec`, `logs`, `ps` and `run` work with the main file alone.
Deploy files and first install: `deploy/README.md`.
CI (`.github/workflows/ci.yml`) runs lint, types and all tests against PostgreSQL 17.

In-game addon and import of its records (P18):

```bash
cd backend && uv run pytest tests/addon         # addon in a fake client (Lua 5.1), import, evenings (about 3 min)
uv run python -m tests.addon.test_mailbox 1 3   # long mailbox simulation, two seeds (about 3 min)
uv run python -m tests.addon.evenings --help    # more simulated evenings than the tests play
uv run fah addon-check --file ForeverAHTrader.lua [--records]   # what a saved file holds
uv run fah addon-check [--user NAME]            # what the stored records say about the game
uv run python -m tests.seed_addon               # the admin with two evenings, for the import page
uv run python -m tests.seed_addon FOLDER        # writes evening-1.lua and evening-2.lua to upload by hand
cd ../addon && luacheck .                       # Ubuntu package lua-check
```

Crafts with a cooldown: `uv run python -m tests.seed_transmutes` (replaces database `fah`; four users
with the same password, see its head), then `scripts/dev-stack.sh` and
`node frontend/e2e/transmutes.cjs` (from the plan to the log and back; it logs trades, so seed again
before the next run).

Page checks: `frontend/e2e/addon.cjs` (download, "Copy for TSM", second user) on `tests.seed_users`,
`frontend/e2e/addon-import.cjs` (the import page) on `tests.seed_addon`; it calls `uv` to write its
files.

## Hand-off notes

Each session adds a dated entry: what was built, what deviates from the specs and why,
what the next session must know, open problems.

- **2026-12-29, P18 session C2: the user's first file, four days of play** (addon 0.2.0, 15 sessions,
  1,607 records, English client). Branch `claude/youthful-dijkstra-9zkysg`. No migration, no replay,
  nothing in `.env`; the addon itself did not change.
  - **Result.** The ten sales in the user's notes equal their letters in proceeds and cut to the copper;
    all 96 cuts of the file are exact, the 13 purchases that were seen live equal their letters, and all
    118 deposits with a known vendor price follow the formula. 138 entries, **no question**. Eight
    returned auctions have no known deposit, because they were posted before the addon came.
  - **Two measurements contradicted `FACTS.md` section 4b** (the user was asked, see "User answers"):
    1. *A7, the end of a cancelled auction.* After the player's `cancel` the game sends the notice of
       kind 1 and `AUCTION_CANCELED` with the id **111**, the number of the house, instead of the id of
       the auction. The import looked for a `gone` with the auction's own id, found none, and gave the
       returned stone to another auction of the same item that had been sold. Here it cost nothing,
       because both deposits were 3 copper. One case only.
    2. *A13, the date of a sale letter.* The letter of goods that stack is dated **when the mailbox is
       opened**: 95 of 95 had exactly 30 days left at the first look, up to 19 hours after the sale.
       That of a single item is dated in **the second of the sale** (one letter). The import took "an
       hour before the letter" for the time of a sale.
  - **Built in the import** (spec 13 sections 3.3 to 3.5, 3.9 and 7): a cancellation is matched by the
    click before it. Letters that bring goods back are read before those of sales, so what is missing in
    them is known to be sold. A sale takes its units from auctions that were up before it can have been
    made; then from those that are over and must be paid by this letter, those that a notice tells of, the
    newest first. It is linked with the notices of just these auctions (80 of the 96; the others sold
    while no notice was written). A trade logged by hand between the posting and the letter is
    recognized as the same sale.
  - **The date of a booked sale is still that of its letter**: for goods that stack the time at which the
    mailbox was opened. The time of the sale itself is in the links and is for session D.
  - **The simulated evenings play by the measured rules now** (`tests/addon/truth.py`, `trader.py`,
    `client/mailbox.lua`). With them the old import was wrong on 65 of 240 evenings; the new one differs
    on 21 of 1,200, all of which no record can decide (`KNOWN` in `tests/addon/evenings.py`: goods used
    or found while a merchant's window is open, two equal auctions back at one moment, a posting the
    addon did not see, which run a craft logged by hand stands for).
  - *Changed expected values, dates and order only:* the fake client dates the letters of sales as the
    game does, so the sales in `test_a_day_worked_out_by_hand` (`test_import_recorder.py`) and in three
    tests of `test_addon_whole.py` have other times. No amount and no example of a spec changed.
  - The two points left for C2: (a) an opened item has "Book / For me / Later" once more for all its
    entries; (b) the gold line is never ticked beforehand, and the text beside it says why.
  - **For every user:** "Get the addon" and the tab "Addon". Only "Copy for TSM" stays with the admin
    (hook `useTsmTrial`), because its text was never pasted into TSM (C8). The user does not want to do
    that test; whoever does it once can open the button.
  - **`fah addon-check` on the VPS** (2026-12-29, after the deploy; 1,571 records up to 28 December 22:26
    UTC, the last play of the file above was not uploaded yet). No difference anywhere:
    - *A10 settled:* 28 own auctions were in a snapshot, all with the item, price and units of the post
      (4 partly sold). 112 were "not there and perhaps sold before", 1 had no two snapshots. The notices
      in the file fit: 25 auctions were still up at the next snapshot, 106 were over before it, of 10 the
      end is not known.
    - *A17 stays open:* none of the 28 was of goods with bonus ids.
    - All 141 deposits (Alliance, 2 h) follow the formula, 6 of them only when rounded down; the gold of
      all 25 visits with a payment is right; 12 prices of merchants equal the item data. The 6 purchases
      "in letters alone" were made before the addon was installed.
    - *For session D:* from the newest snapshot to a purchase it took 24, 31 and 38 minutes (quarters), 50
      at most, 13 purchases; none was linked to a plan, which is too few for `STALE_FILL`. No post of
      several pieces and none of 8 or 24 h yet.
    - *For session D and P16:* 105 of the 113 own sales whose time is known were over before the next
      snapshot, most of them seconds after the post (nearly all one commodity). Snapshots never show such
      sales, so the sales that the tool infers miss them. "Never in a snapshot" will be the largest
      class of the table of step 3.
  - **Open:** A17 (above); whether a letter that is left in the box grows (rest of C7); Blackwater's
    window and deposits (C10); A2 for other addons and A27 (C8); the German client (C13).
  - `RAW_RETENTION_DAYS=30` stays until session D is done.
  - **Deployed by the user 2026-12-29.**

- **2026-12-29, outside the phases: The rest of a flip costs the budget what it costs.** Asked for by
  the user. Branch `claude/relaxed-tesla-gves34`. No migration, no replay, nothing in `.env`; the
  usual update brings it.
  - *What* (spec 07 section 6, "The stock held counts"): the position cap takes the units that were
    bought from a dip, route or cycle row off it, and `paid` in `make_plan` credited the row with them
    as well. Now the units that the cap took off (`Advice.capped`, offered less sized) come off the
    credited ones first. A row that the cap did not cut is charged as before.
  - *Offered* is the quantity after the units that other users bought and before the cap. Those of
    others are not the user's stock and must not count as cut by the cap.
  - The example on the recorded market of 23 December that showed the fault was not run again; the
    tests build the same case on the seed (`tests/test_review_p15_strategy.py`). The backtest calls
    `allocate` without `paid`, so its results stay.

- **2026-12-29, outside the phases: The goods of a craft count once for the budget.** The gap (1) at
  the end of the next note; the user agreed to the rule. Branch `claude/craft-budget-gap`, PR 80. No
  migration, no replay, nothing in `.env`. **Deployed by the user 2026-12-29.**
  - *What* (spec 07 section 6, "The goods of a craft count once"): a craft takes from the budget only
    what is still to be bought for it. `strategy/goods.py` is the stock while the plan is made,
    `allocate(..., goods=)` hands it out. The backtest calls the walk without it, so its results and
    `SIM_VERSION` 4 stay.
  - *What came with it out of the trials*, named to the user with the pull request: the more of a craft
    is held, the earlier it comes; to finish it the plan may go up to 5% beyond the budget; a craft
    that does not fit is made of what is held; goods that are there to be sold go into a craft only in
    place of a purchase (`ledger.core.stock_by_use`, spec 09 section 3). "I crafted this" from a row
    takes the goods that the plan has put into it (`Goods.for_log`), and bars that another row has
    ready made instead of smelting on the way.
  - *A logged craft changes nothing else.* The plan is made as if nothing had been crafted since its
    prices (`goods.Crafted`), and its rows then take the stock as it is (`Goods.settle`). Earlier
    forms looked at the logged crafts while the plan was made, and each moved some other row: a
    reagent that was made by itself, a row that is a reagent of another one, the last craft of a row
    that was cut. When goods of the plan went into something else, it is made once more, of the stock
    as it is: so a craft whose bars are there stays when all the ore was smelted. (An earlier form took
    the lost goods out of the first plan round by round. That was up to 200 rounds, and what the user
    did next moved other rows three times as often.) Whoever changes this runs the random evenings of
    `tests/test_goods.py` with other seeds and more steps, too.
  - *Trials on the recorded market of 23 December* (the table in spec 07): 808 g of 21,202 g of reagents
    are for sale an hour later instead of 9,836 g, all of them because a better transmute takes the
    cooldown, and another 167 g because the market takes fewer of a craft. At the prices of the plan
    nothing leaves it while the user buys and crafts.
  - *To repeat such trials* give `craft_job.run_house` and `generate.Replanner` the recorded time as
    `now`. With the date of today the statistics of the last seven days run empty, the confidence
    moves, and one transmute gives way to another for that reason alone.
  - *Tried and left out*: cutting a craft to the budget (hardly less for sale, but the plan could then
    grow beyond the budget); a separate rule for the half that an item class may hold (no effect);
    keeping what was in stock before the plan apart from what was bought for it (exact also with old
    goods, but too much for 0.2% of the gold).
  - *Not built, for the user to decide*: crafts without a cooldown that were made in the last two days
    do not count against what the market takes (those with one do, spec 08 section 4).

- **2026-12-28, outside the phases: Twenty flaws of crafts with a cooldown repaired** (found on
  2026-12-26 in a check of PR 70; asked for by the user). Branch `claude/fix-crafting-plan-flaws`.
  Migrations 0024 to 0026, nothing in `.env`, no replay. **Once after the deploy: `fah recipes load`**
  (about 4 minutes; done by the user 2026-12-29). Only this command looks for the items that teach recipes; the worker's weekly
  refresh does not. The metadata job then fetches them in its next runs, and from then on the tool
  knows the skill that 13 transmutes need.
  - *What the crafts keep* (spec 07 section 6, `strategy/reagents.py`): the plan's sell list leaves out
    what its crafts need, and those that wait. The Inventory page still advises on everything.
  - *"I crafted this"* (spec 09 section 3) logs a sub-craft with the craft when its product is
    missing (`trade.made_for`, migration 0025). Deleting the craft deletes both. A CSV export loses the
    tie. The form opens with the plan's number.
  - *Recipe names* (spec 08 section 5, migration 0024): "Recipe: Transmute Arcanite" teaches "Transmute:
    Arcanite". Checked with all 2,494 recipes and 1,972 recipe items: 18 more pairs, each one right.
  - *Who waits* (spec 08 section 4): the casts of the addon plus the logged crafts that no cast
    explains. *What the market takes*: crafts of the last two days come off the stored quantity. The
    backtest calls the same function without them, so its results and `SIM_VERSION` 4 stay.
  - *Characters* (spec 08 section 2) count on the house they are entered for; those on Blackwater
    everywhere, and with Blackwater as home all. Somebody whose characters are all on the other
    faction is treated as if none were entered. A new character starts on the home house.
  - *Advice scores* (spec 09): `trade_advice.units` (migration 0026), filled in from the
    opportunities, which are kept for 90 days, longer than there are such rows.
  - *Assumed then, confirmed by the user on 2026-12-29* (FACTS.md, check C14): a transmute blocks its
    group for its own length, Arcanite too for only 23 hours after an essence transmute, and every
    character has cooldowns of their own. The code counts so.
  - *Found on the way, not repaired*: (1) with a budget that only just holds a craft, buying its
    reagents makes the craft too dear for the plan (they count as stock and again as cost), so it
    takes a cheaper transmute and offers the reagents for sale (repaired since, the note above);
    (2) with letters of 24 px the search box in the top bar wraps in windows under about 880 px.

- **2026-12-28, outside the phases: Caddy limits connections and running requests.** Branch
  `claude/caddy-memory-limits`. Asked for by the user: what the note "a whole request body may take
  5 minutes" had left open. No migration, no replay, nothing in `.env`; the usual update brings it.
  **To be deployed soon after the merge.**
  - *What* (the numbers and their reasons are in spec 10 section 8): 64 connections and 100 running
    requests for an address, 400 and 250 in all; 7 minutes for an answer; the frontend's files
    compressed when the image is built, the api's answers with gzip only; no HTTP/3; 256 MB for
    Caddy instead of 100. The user chose this on 2026-12-28 over a firewall rule.
  - *`deploy/caddy-limits`* is Go code of our own, about 200 lines: a listener wrapper
    (`conn_limit`) and a handler (`active_limit`). Its tests run in the build of the image, so a
    failing one stops the deploy before anything is replaced. After an update of Caddy change the
    version in `Dockerfile.caddy` and in its `go.mod` (then `go mod tidy`).
  - A new static file type that should be compressed goes into the list in `deploy/precompress.mjs`.
  - Browsers that used HTTP/3 before remember it for a while and fall back to HTTP/2 by themselves.
  - If somebody ever sees a 429 in ordinary use, many people share one address: raise `per_address`
    of `active_limit`, not the sums, which are what bounds the memory.
  - The repository is public, so by the user's decision the measurements of attacks are not
    written down here.

- **2026-12-28, outside the phases: The statistics in parts, checked again and a little faster.**
  Branch `claude/inspiring-fermi-hqmr7z`. The task of the note below was started a second time after
  PR 76 had been merged, so this session measured the merged code and changed one function. No
  migration, no replay, nothing in `.env`. **Not urgent**: it can go with any later deploy. The change
  that has to be live before Monday 2027-01-04, 05:00 Paris, is PR 76.
  - *The pooled quantiles split each part by group once.* `forecast.pooled_quantiles` filtered every
    part once per group (tier and item class), so with 40 groups the hourly run had become slower than
    before PR 76. Hourly run with 28 days of history on 2 cores, prices that move, same values:

    | | before PR 76 | PR 76 | now |
    |---|---|---|---|
    | 32,000 items | 41 s, 4,497 MiB | 46 s, 451 MiB | 39 s, 430 MiB |
    | 5,000 items | 6.5 s | 11 to 13 s | 8 s |

  - *The Monday run as the worker does it.* The seasonal run and the recompute of every item happen in
    one call; the table below has them apart. With the old file to take over and 28 days: at most
    641 MiB in a process of its own, so about 910 in the worker, and 200 after it. Before PR 76 it
    took 4,450. Ten hourly runs in one process: the same peak from the second on, nothing builds up.
  - *The results*, code before PR 76 against now, on 5,000 items with moving prices, all four tiers,
    gaps and items that have left: five hours one by one, among them the daily A/B recompute and
    Monday's, and two quality runs. Identical, except for the rounding of two losses named below.
  - *A trap in the measuring script* of that task (it is not in the repository): its `random()` runs
    once per item, so an item has one price for all hours, and after a recompute every residual is 0.
    Good enough for memory, but it proves nothing about results. The note below names that house
    for the recompute too; what counts there is the dev dataset, and here the check above.

- **2026-12-27, outside the phases: The statistics job works in parts.** Branch
  `claude/stats-memory-parts`. No migration, no replay, nothing in `.env`. **It must be deployed
  before Monday 2027-01-04, 05:00 Paris**: that recompute needs about 4,130 MiB with the code
  before, and the worker's container may use 3,000 with swap. It would be killed and started
  again in every cycle, without opportunities, crafting, alerts and the daily backup.
  - *Why.* The residual cache grows by four rows per item and hour for 28 days: up to 67 million
    rows for house 111, where P07 had expected 9. The worker has been at the limit of its container
    since about 2026-12-22 (1,568 MiB on 12-27, and 428 in swap).
  - *What.* `run_house` computes everything that needs only an item's own history for one of 32
    parts of the house after the other; the cache has a file per part; the pooled quantiles and
    `quality.evaluate` read one horizon at a time (spec 02 section 3, spec 06 section 7
    "Memory"). The cache alone was not enough: with an empty one the old run took 933 MiB for the
    hours, the grid and the joins. The stored seasonal profiles (5.4 million rows once 32,000
    items have one) are read by part too.
  - *Measured* with 32,000 items, 25,000 of them priced in every hour, 2 cores, in a process of
    its own (the worker holds about 270 MiB more):

    | | before, 12.5 days | now, 12.5 days | now, 28 days |
    |---|---|---|---|
    | hourly run | 1,945 MiB, 21 s | 443 MiB, 19 s | 456 MiB, 33 s |
    | recompute of every item | 2,482 MiB, 222 s | 507 MiB, 244 s (one core) | 608 MiB, 330 s (one core) |
    | quality | 2,076 MiB, 10 s | 172 MiB, 6 s | 279 MiB, 13 s |
    | seasonal run | not measured | not measured | 475 MiB, 84 s (one core) |

  - *The results are the same.* `sku_stats`, the seasonal tables and every row of the cache are
    identical to those of the code before: on the house above (hourly and recompute), on the dev
    dataset (three houses, 30 hours one by one, on the schedule), and on a mixed house of 260 items
    with 41 days. In `forecast_quality` the two losses were rounded to single precision before and
    are not now (a relative difference of 5e-8); everything else in it is identical.
  - *The present file* `data/state/forecast/<house>.parquet` is dealt out by the first run after
    the deploy (11 s more for 30 million rows, 33 s for 67) and removed when all parts are
    written. Code from before this change does not find the parts: going back costs the residuals
    of tiers C and D until the next Monday.
  - *Not tried here:* the server itself, and its slower disk. The morning after the deploy: the
    query "The worker's memory by day" in `docs/operations.md`, section with the alerts, and the
    restarts of the container.

- **2026-12-27, a whole request body may take 5 minutes** (asked for by the user: what the note
  below had left open). Caddy ended only a body of which nothing had come for 60 seconds. A byte
  now and then kept an unfinished one in memory for ever, and one user could leave 60 more behind
  every minute.
  - `servers { timeouts { read_body 5m } }` in the global options of the Caddyfile. It counts for
    every path and in both access modes. One user now has 360 unfinished bodies at most: 60 writes
    a minute are allowed, and 5 minutes touch six of the minutes in which they are counted.
  - *Why 5 minutes.* The time counts for the upload too. 8 MB need a line of 27 kB a second then,
    and the 5 MB that the addon writes at most one of 17. With 3 minutes the 8 MB would need 44.
    With 10, one user could have 660, and Caddy was out of memory before it had 600 (over
    HTTP/1.1). A test in `test_api.py` holds both sides.
  - Measured in the layout of the server (api limited to 400 MB, Caddy 2.11.9 to 100, PostgreSQL
    17): one user leaves 60 more unfinished every minute and sends each a byte every 20 seconds,
    for 20 minutes. Before, Caddy was out of memory after 9 minutes over HTTP/1.1 and after 12
    over HTTP/2, and the api after 16 over HTTP/3. Now each one ends after 300 seconds, 300 are
    open at most, and nothing restarts: the api has 191 MB at most, and Caddy 78 over HTTP/1.1 and
    70 over the other two.
  - *Over HTTP/1.1 and HTTP/2 Caddy is full first, and not the api,* which the spec had expected.
    With 360 at once, the most that one user can have, renewed again and again, the api has 230 MB
    at most and Caddy 78, over all three protocols.
  - 8 MB at 28 kB a second, sent beside such waves, came through after 290 to 292 seconds. At 26 kB
    they were ended after 300, and the page says "The file could not be sent. Choose it again."
  - The 60 seconds without data still count (30 over HTTP/3, because the connection itself ends
    then; 60 if the client keeps it alive). When one request is ended, others on the same HTTP/2 or
    HTTP/3 connection go on. A download that takes longer is not cut (tried with a limit of 20
    seconds).
  - Left open here: the 360 are for each user, and nothing limited what Caddy holds in all. Closed on
    2026-12-28, see the entry "Caddy limits connections and running requests".
  - If it is ever too strict for slow lines, or 360 are too many: `read_body_idle 1m 20000` gives a
    body a minute, and for what has come so far the time that it takes at 20 kB a second. With it a
    byte now and then was ended after 73 seconds, over all three protocols. Tried only, not built.
  - No migration, and nothing to do in `.env`. The Caddyfile is part of the image of Caddy, so the
    usual update (`up -d --build`, with both compose files) brings it.

- **2026-12-27, request bodies of at most 256 KB** (asked for by the user: the gap that the P18
  note named). A user who was logged in and left 58 requests of 5.9 MB each unfinished brought the
  api over its 400 MB in 3 seconds, and Docker restarted it.
  - Three paths may still send more (`MAX_BODIES` in `api/app.py`): the upload of the addon's file
    8 MB, the CSV import 6 MB, the booking 5 MB. The Caddyfile has the same numbers, and a test
    compares the two for every route. The 5 MB come from the lists of
    `tests/addon/test_import_load.py`: 17 heavy evenings are a request of 0.5 MB, and 60,000
    entries, the most that a list can have, one of 3.7 MB (4.9 with house and item answered).
  - The CSV import and the booking now take one body of a user at a time, as the upload does. The
    waiting moved from `api/addon.py` to `api/places.py`, because `ledger.py` cannot import from
    `addon.py`. A route that is added to `MAX_BODIES` needs an `OwnPlace` before its
    `raw: RawBody`; a test fails without it.
  - The limit goes by the path alone, so every route that such a path leads to needs the place.
    `PUT /api/trades/{trade_id}` was one, with "import" as the id: FastAPI reads the body before it
    looks at the id. The id of a trade is now a number in the route (`{trade_id:int}`), anything
    else a 404 instead of a 422.
  - *The place is for a user and a path, not one for all three paths.* An upload over a slow line
    takes over a minute, and with one place it would turn away the same user's bookings and CSV
    import after 25 s. So a user can have 19 MB in memory, not 8.
  - Two imports of one user at the same moment now run one after the other, so the second one
    counts the rows of the first as `duplicates`. Before, both ran and neither saw the other. Of
    more than two, only the newest one waits, and the others get the 503 at once.
  - Measured in the layout of the server (api limited to 400 MB, Caddy 2.11.9, PostgreSQL 17): the
    58 requests took the api from 79 MB over its limit on an ordinary path and on the CSV import,
    with and without a `Content-Length`, and on the booking (tried with one only); spread over
    these and the upload they took 359 MB. Now it has 103 MB at most and does not restart, and 117
    MB with 58 bodies as large as each path allows. A file of 8 MB, a CSV of 5 MB and a booking of
    30,000 entries (1.4 MB) still get through. A list of 60,000 entries (made by hand) does not:
    the api runs out of memory while it makes the list or books it, before this change as well
    (spec 13 section 1).
  - Left open here: who keeps unfinished requests alive with a byte now and then could leave 58
    ordinary bodies more every minute, 21 MB. Closed, see the entry above this one.
  - No migration, and nothing to do in `.env`. The Caddyfile is part of the image of Caddy, so the
    usual update (`up -d --build`, with both compose files) brings everything.

- **2026-12-27, outside the phases: The dev export reads its tables in parts.** Branch
  `claude/gallant-dijkstra-0hcxhw`. No migration, no replay; it works only after a deploy.
  - `_frame` (`devdata.py`) held every row of a table as Python values. It now turns them into
    frames in parts of 20,000. Measured on a scratch copy of the dataset brought to January's size
    (822,000 hourly rows, 260,000 pairs of house and sku in the ranking, order books of the
    server's size): **2,238 MB before, about 370 MB after**, with the same tables and snapshots.
  - Beside the worker that should fit into the container's 1,500 MB, but the worker's own peak was
    last read on 2026-12-17 (1,016 MB), before its first weekly recompute. **Read again on
    2026-12-27: it did not fit any more** (the worker alone at the limit, 428 MB in swap). See
    "The statistics job works in parts" at the top: with that change deployed the worker should
    need about 910 at most, and the export fits beside it. P16 exports between 2027-01-05 and
    2027-01-13: first look at the query in `docs/operations.md` ("The worker's memory by day").
  - What moves the peak: twice as many pairs in the ranking add 40 MB. The number of order books
    (240 tried) and the size of a part (2,000 to 20,000 rows) do not matter.
  - **The size limit of the export is 250 MB instead of 200 MB** (the user's decision). A day is
    9.0 MB of order books and 0.6 MB of tables. With `--days 30 --raw-days 22` that makes about
    201 MB on 2027-01-05 and 213 MB on 2027-01-13, by projection from the present dataset.
    `publish-dev-data.sh` checks the size after the export and publishes nothing above the limit;
    then take a smaller `--raw-days`. No file comes near GitHub's 100 MB for a single one.

- **2026-12-27, outside the phases: Sku ids and the dev export.** Branch
  `claude/sku-ids-dev-export`. No migration, `PIPELINE_VERSION` stays 4: no replay. Both work
  only after a deploy.
  - **Sku ids no longer run out.** `assign_skus` (`pipeline/run.py`) inserted every key of a
    snapshot with `ON CONFLICT DO NOTHING`, and PostgreSQL draws the next number before it sees
    the conflict: about 69,000 ids an hour (the highest was 21,959,449 on 2026-12-21), so the
    32-bit serial would have ended about mid-2030, sooner with every full replay. It now inserts
    only the missing keys. Existing ids stay, and so does the gap in the numbers. To check after
    the deploy: `SELECT last_value FROM sku_sku_id_seq` grows from hour to hour only by the
    number of new skus.
  - **`fah export-dev` adds what the page checks need** (`missing_examples` in `devdata.py`, spec
    10 section 6): two variants of a gear item, and an item with under 48 covered hours, where the
    most traded skus lack them. It prints them, and the manifest lists them (`added`, `lacking`).
    On the dataset of 2026-12-23 (top 300) the old and the new code wrote the same tables and
    snapshots. The choice and the tables are now read in one database transaction (repeatable
    read), so a snapshot stored meanwhile cannot take an added item off the market.
  - Tried on a copy of that dataset with a variant and a young item put outside the top 300: the
    export added both, and all 14 steps of `market.cjs` ran and passed after the import. The
    published dataset is still the old one, so the "NOT CHECKED" and the fallback in
    `tests/test_devdata_pages.py` stay until the next publish (P16's RESUME list).
  - Found on the way: the export of January would have needed more memory than the worker's
    container has. Repaired, see the entry above this one.

- **2026-12-27, outside the phases: the page check `market.cjs` finds its items itself.** Branch
  `claude/gallant-dijkstra-0hcxhw`. Only the check changed: no migration, nothing to deploy.
  - It named four skus of the first dataset (34572, 37715, 698, 30516); that of 2026-12-23 holds
    only the last. It now takes its items from `/api/market` and the endpoints of the item page,
    and says in one sentence what a dataset lacks.
  - **The step for variants does not run on the dataset of 2026-12-23: no item in it has two
    variants** (571 skus of 571 items; that of 2026-12-21 had none either, see
    `tests/test_devdata_pages.py`). `fah export-dev` takes the 400 most traded skus of each house,
    and two suffixes of one item are seldom among them. The script then says "NOT CHECKED" and
    passes. The step itself was run on copies of the dataset with variants added by hand: both on
    one house, on two houses, one of them off the market, three variants.
  - **The next dataset may fail at "item with little history".** In this one a single item has
    under 48 observed hours (46.2). The message names it; the page is not at fault.
  - Both are solved for the next dataset, see the entry above this one.
  - Two comparisons were too weak for this dataset. The type filter was held against 398, the
    size of the first dataset's list; this one has 392, so a filter that did nothing passed. It
    must now give the number of commodities the API lists. "Not enough history" stands on every
    item page of this dataset, so the step now looks at the row "Sold per day".
  - Found on the way: a sku that is known already used up an id at every snapshot. Repaired,
    see the entry above this one.

- **2026-12-26, lost deposits get a column, gold charts get units** (asked for by the user on
  the first evening with the addon: their ledger said -81c for a sale, "Realized profit" said
  -84c, because it also counts the 3c deposit of a cancelled listing).
  - `/api/pnl` rows have `deposits_lost`, a part of `cost` (spec 09 sections 1 and 3); the
    tables by item and by strategy show it. The profit itself did not change.
  - Every axis of amounts is now `GOLD_AXIS` of `Chart.tsx`, and its chart holds copper. Before,
    the charts of Inventory and of a recipe counted in gold ("-0.002"), the title "gold" was cut
    off or lay in the legend, and the crosshair on the Item page showed the bare copper number.
    A chart that sets its own `min` or `max` hides the label of that end (the prices and the
    order book of the Item page): it is an odd amount beside a step.
  - A page that sets the text of its axis labels keeps their colour and size (`themed`); before,
    they fell back to the darker look of ECharts.
  - A table that is wider than its place must scroll in its own box. In a CSS grid without named
    columns the box grows with the table instead (`grid-cols-1` is needed), the page never scrolls
    sideways, and the last column is out of reach. The usual measure (`scrollWidth` against
    `clientWidth`) does not see it; `e2e/ledger.cjs` now compares the box with its card.
  - The daily plan had an older fault of the same kind, repaired on the user's word. In windows of
    761 to about 1,000 px the names of its items had no room at all, a long one was whole only
    from about 1,210 px on, and below about 940 px the last column left the window. Its rows now
    have three layouts (spec 09 section 2a, Breakpoints). The steps are 940 and 1240 px, not
    Tailwind's. From 940 px on the four figures fit beside the side navigation and a scroll bar of
    17 px; from 1240 px on one line leaves a name about 220 px. They are `plan-figures` and
    `plan-oneline` in `index.css`, in rem like the columns: in px, the figures ran into each other
    once the browser's letters were set to 20 px. The page's greatest width is in rem for the same
    reason (`Layout.tsx`): it stopped at 1280 px, and at 24 px letters one line left a name 154 px.
    With smaller letters the steps stay at 940 and 1240 px, because the names (always 14 px) and
    the side navigation do not shrink.
  - The rows of a phone are as they were. On one of 360 to 375 px the profit lay over the end of
    the 7-day line; the line now gives way. The opened rows begin with the cost and the confidence:
    until now a phone showed the confidence, and the average cost of a position, nowhere in the plan.
  - `grid-cols-1` was also missing around the charts of a recipe, Model and System: a window made
    narrower, or a phone turned upright, kept their old width until the page was loaded again. Two
    tables of System stuck out below about 800 px even then.
  - `e2e/phone.cjs` checks all of this, and Model with a made-up backtest (the seed has none). It
    says for each list of the plan what a row must read, so a changed sentence belongs there too.
    `fits` in `e2e/helpers.cjs` now also reports a chart that is wider than its card. Playwright
    hides the scroll bar; this script starts further browsers that show it.
  - Found and not changed: `cn` (tailwind-merge) takes the project's letter sizes for colours and
    drops them where a colour follows (`text-head … text-faint`). Column heads of tables are
    13.5 px instead of 11.5, field labels 14 instead of 12.5. The repair is to name the sizes in
    `lib/utils.ts` (`extendTailwindMerge`); it changes the look of every table and form.
  - No migration.

- **2026-12-26, the first evening with the addon (P18), measured by the user so far** (addon
  0.2.0, English client, Alliance house). Session C2 checks this against the saved file and
  then puts it into `FACTS.md`:
  - *Deposit:* one stone for which a vendor pays 75c, for 2 h: 3c, whatever price is asked. So
    the 5% are rounded down. Sold for 504, its letter says: deposit +3, cut -25, received 482,
    exactly what the tool calculates.
  - *C6, first part:* the letter of a cancelled auction comes from "Alliance Auction House", its
    subject is "Auction canceled: NAME", the item is attached; that of a sale says "Auction
    successful: NAME". Reply is grey on both. An auction goes up, and the addon counts it, even
    when the window is closed right after the click. Still open: A5 for a post of several units,
    A10, A17 and A29.
  - *C7, a hint only:* a stone sold about 16:16 has its sale dated 17:21, the minute in which the
    letter was seen. The file (`seen`, `left`) tells whether a letter is dated when the mailbox
    is opened.
  - *C11, first part:* three crafts in one go are counted as three.
  - *C12, first part:* the days left go on with the clock while the mailbox is open (10, 40 and
    115 seconds of age), and a click on a letter does not lower them.
  - *C8:* the user does not do the test with TSM, so its part of A2 and A27 stays ASSUMED.
  - The first real file went in without a question card; the page asked only what the sold stone
    had cost, because it knew no purchase of it. Every sum was right, and the ledger is as it
    should be. The Stock and Gold part of the page has not been looked at with it yet.
  - For C2 to decide: (a) the import asks "For me" per purchase only, so five purchases of one
    item are five clicks, and a line that is not ticked comes back every time as "Later"; (b) the
    gold line is ticked beforehand even when characters that were not played since the addon
    came are missing, and booking it then sets the wallet too low.

- **2026-12-26, PR 67 (P18) and PR 65 (P16) merged. One deploy brings both**; the migration
  of P18 runs by itself.
  - **After the deploy, in this order:**
    1. `docker compose -f deploy/docker-compose.yml logs worker | grep "vendor list"` says
       "vendor list loaded: 35 items". Tried on 2026-12-26 with the real API: every name is
       known exactly once, and the new three cost 8s (Spinefin Halibut), 50c (Thunder Ale) and
       3s 40c (Cherry Grog) by the API's list prices.
    2. The backtest again, because `SIM_VERSION` 4 hides every run before (until then the Model
       page says so): `docker compose -f deploy/docker-compose.yml run --rm --no-deps worker fah
       backtest --all`. 34 minutes for 8.9 days of data, more by now. Its output goes to the next
       P16 session.
    3. The user's evening of play (P18, session C2).
  - **PR 65 was reviewed on top of P18 before the merge**, by three reviewers and three who
    tried to refute them. The order of the daily plan equals an independent reading of spec 07
    section 6 on 60,000 random plans. Repaired: the simulator forgot the hour a cycle trade had
    waited for once its first listing had expired, so far too many of them counted as overdue
    (spec 11 section 3); a flip dropped out of the plan behind a transmute of the same product
    that the plan then left out (spec 07 section 6; seen in no recorded hour); the crafting table
    did not mark goods that vendors sell; an opened plan counted the late trades twice; and
    sentences on the pages and in the help that said more than is built.
  - Noticed, older, left as it is: spec 07 section 6 step 2 cuts a plan to the quantity that
    fits the budget. The code does that for flips only; a craft that does not fit is left out
    (`Replanner.replan`). The help now says so. For P17 to decide: build it or change the spec.
    (Decided on 2026-12-28: such a craft is cut to the goods that are held, and the spec says so.)
  - **Decided by the user (2026-12-26): the sell advice stays as it is**, without the vendor's
    price as a limit; nothing is left to do. On Blackwater players pay more than vendors ask:
    hardly anything cheaper is listed there, and why they do not go to a vendor is not known
    (`FACTS.md` section 1). Measured on the dev dataset (8.1 days, so preliminary):
    - *Example:* 40 Rune Thread on Blackwater, 2026-12-23 16:14 UTC, 50s at a vendor, the
      cheapest listing 59s 88c. The advice is 65s 69c for 24 h, expected 21.53 g after fees in
      1.1 days. One copper under the vendor, 49s 99c for 8 h: 16.89 g in 0.3 days. On Alliance
      the advice was 43s 47c, under the vendor's price anyway.
    - *Simulated:* goods in the bags on Blackwater, sold for up to 72 hours; 31 starts, four
      hours apart; what is left at the end counts as nothing. The length of a listing comes
      from the sale plan of its price, with the limit as soon as a sales rate is known;
      otherwise it is 24 hours. Gold after fees, on average:

      | Goods | sold by | all estimated sales | certain sales only |
      |---|---|---|---|
      | 40 Rune Thread | the advice | 20.53 | 13.39 |
      | | the advice, at most 49s 99c | 17.00 | 15.70 |
      | | the advice, 2-hour listings only | 20.53 | 16.77 |
      | 200 Crystal Vials | the advice | 11.42 | 4.66 |
      | | the advice, at most 4s 99c | 8.48 | 7.65 |
      | | the advice, 2-hour listings only | 11.72 | 8.35 |

      With all estimated sales the advice beats the limit in 27 and 28 of the 31 starts. With
      certain sales only (a floor: a listing bought whole is not among them) in 16 for both,
      but a bad start costs more than a good one brings, so **there the limit is ahead on
      average**. The cause is a dear price in a long listing, both together: it expires more
      often and then loses Blackwater's deposit, for Rune Thread 7.68 g a start against 1.29 g
      with the limit. With 24 hours for every listing the limit is far ahead (Rune Thread
      17.00 g against 12.17 g), with 2 hours the advice (16.77 g against 12.97 g), as long as
      somebody lists again every two hours, day and night. That belongs to S1 and S2 (P16,
      RESUME).
    - In 20 of the 31 starts the record was too short for a fair value; the advice is then one
      copper under the cheapest listing. The other 11, with certain sales only: Rune Thread
      16.52 g by the advice, 14.03 g with the limit, 17.65 g with 2-hour listings; the vials
      3.87 g, 7.02 g and 5.37 g.
  - **The rule for new plans stays, too: the session's choice, not the user's.** It drops a
    resale at or over the vendor's price (spec 01 section 6). Backtests with trades on
    Blackwater, with the rule and without it: three profiles, 100 g and 1,000 g, all sales and
    certain ones only, so 12 pairs for each home house:

    | Without the rule | home Alliance | home Horde |
    |---|---|---|
    | cash and stock at the end: lower, the same, higher | 8, 3, 1 | 5, 2, 5 |
    | the 12 runs together | 427 g less | 56 g more |
    | gain (spec 11 section 4): lower, the same, higher | 6, 3, 3 | 2, 2, 8 |
    | the 12 runs together | 262 g less | 227 g more |
    | Crystal Vials bought, sold, realized | 8,643, 3,262, -87 g | 6,167, 2,240, -105 g |
    | Rune Thread bought, sold, realized | 305, 246, +22 g | 1,140, 725, +4 g |

    The end value counts the deposits of listings still up as lost, the gain as returned; the
    truth lies between. So an Alliance account does worse without the rule by both measures, a
    Horde account by neither: about even by the end value, better by the gain. Both homes
    together end lower without it (371 g and 34 g less), so it stays.
    - **Limits:** the accounts traded only in the last 2.7 days, because a plan needs 5 days of
      history; for Alliance 27 of the 29 purchases of vials, for Horde all 21, fell on
      2026-12-22; 63% of the vials were still unsold at the end. The two goods are the only
      vendor goods recorded on Blackwater, and the dataset has no recipes, so there is no craft
      in these runs.
    - To repeat it (optional): in a copy of `backend`, with a database of its own, because on
      the server such a run would count as the newest one. Let `generate.vendor_undersells`
      return False and, for crafts, take the comparison with `inp.vendor` out of
      `craft_job.calculate`. Then, in the copy, `uv run fah backtest --all --fresh
      --blackwater`, also with `--budget 1000`, `--certain` and `--home 114` (a `.venv/bin/fah`
      copied along would run the original code).
- **2026-12-26, the plan said "Craft 4 × Transmute: Arcanite"** (the user saw it on another
  user's plan). Not the fault repaired on 2026-12-24: that one named several big transmutes at
  once, this one is the count of one of them. `cooldown_cap` counts the casts that fit in two
  days, with a cooldown of 47 hours 2 per alchemist, so 4 is two alchemists. The backtest cut
  that to one each (`Advisor.ready`), the live advice never did.
  - **Built:** `personal.castable`, one function for both: the daily plan, Flips, alerts and the
    recommendation on a recipe's page name one craft per character able to make it, with the
    reagents and profits in proportion (spec 08 section 4, examples as tests). The Crafting
    page keeps its best quantity for two days (the user's choice of 2026-12-16) and says so.
    The crafting job stores `details.characters`; a row without it counts as one character,
    until the next snapshot. No migration, no new `SIM_VERSION`: the backtest's numbers are
    the same.
  - **Chosen without asking:** the hourly transmutes follow the same rule, so the plan says 1
    (per alchemist), not up to 49, and names it again an hour after it was logged. `MIN_PROFIT` is checked before the cut, as in the backtest, so
    such a row can earn less than the minimum.
  - **Running cooldowns (the user asked for it the same day).** `strategy/cooldowns.py` reads who
    waits from the crafts in the ledger and the addon's `cast` records (spec 08 section 4, table
    as tests). No migration: a craft is recognised by product and reagents, because a trade has
    no recipe and the addon's `ability` is still ASSUMED (A18). A craft nobody can make now
    leaves the plan, Flips, alerts and the recipe page's recommendation; the plan and the page
    say until when. A tick on a craft with a cooldown belongs to the offer, as a buy's does
    (`craftKey`): after one of two casts the other one is open.
  - **Still not known:** casts that are neither logged nor in an uploaded addon file, and who has
    learned a recipe. Sub-crafts through cooldown recipes ("My cooldowns are up") count two days
    and are not checked against the log. The addon part has only been tried with made-up records;
    session C2 can compare it with the user's evening.

- **2026-12-25, P18 sessions A2, B1, B2 and C in one go: the whole addon and the import of its
  records.** Branch `claude/p18-addon-import`. Migration 0023 (three tables), `PIPELINE_VERSION`
  stays 4: no replay. The user wished to have everything built before testing, so **nothing of it
  has run in the game**, and the addon, "Copy for TSM" and the tab "Addon" are shown to the admin
  only (`useAddonTrial` in `frontend/src/lib/queries.ts`).
  - **Built.** *Addon* (0.2.0): `Merchant.lua`, `Crafts.lua`, `Bags.lua`, `Character.lua` and
    `Slash.lua` beside the files of A1; `GET /api/addon/download` makes the zip from the folder in
    the image. *Import*: `backend/src/fah/addon/` works everything out from the stored records at
    every visit of the page (`interpret` calls `where`, `letters`, `purchases`, `auctions`,
    `sales`, `crafts`, `merchant`, `hand`, `stock`); nothing in between is stored. `booking` and
    `fill` turn the answers into one change of the ledger, `store` holds all SQL, `inbox` the JSON
    of the page, `fah.api.addon` the routes. *Page*: Inventory, "Import" (`/inventory/import`) with
    the tabs "Addon" and "CSV file"; the CSV import moved there from its dialog and stays open to
    everybody. *Report*: `fah addon-check --file`, and on the VPS `fah addon-check [--user]`
    (`report`, `archive`, `deposits`, `delay`). The Dashboard's sell list shows its best ten rows,
    because after an import every kind of goods in the bags is a position.
  - **How it was checked.** Every table and example of specs 12 and 13 is a test (4,387 backend
    tests, before P18 1,427), and so is the evening of play of the phase file, step by step, with
    the real addon and the real API. Simulated evenings with a known truth go through the whole
    import, up to the ledger: 5,000 players over four evenings each (10 ways to play, 500 seeds of
    each; the tests play 12 of each): 4,956 ledgers are the true one. In the other 44 the records
    do not tell the truth, mostly about a lost deposit: 1 silver in the middle and 56 silver at
    most, of 104 gold traded. When goods are used up or found while a merchant's window is open, 75
    of 1,000 are off, by 12 silver at most (a tunic that was bought back counts as sold). The real
    addon plays evenings in the fake client, and the import books its files: 3 of 2,600 evenings
    end with a wrong deposit. Each package had a reviewer who took rules out to see that a test
    fails. Two readers compared the addon with Blizzard's own interface code of this build
    (1.60.1.71619), call by call and window by window. One agent played the user for three
    evenings, by mouse, by keyboard and as a phone, and kept books of its own: equal. One ran the
    whole stack in Docker with PostgreSQL 17.12: update from main (the API is away for 3 s), the
    way back (`deploy/README.md`, "Back to the code before P18"), backup, both restores, the memory
    limits. At the end six reviewers read the whole branch, for the money, for security, for the
    words, for what can go, for the changes that came last, and for what the tests prove (166 rules
    of the import taken out one at a time: each time a test fails): seven faults in what is offered
    or booked, one in the uploads and eight texts repaired, and what nobody used is out.
  - **Not checked: anything in the running game.** Every row of `FACTS.md` section 4b that is
    `ASSUMED` still is. The phase file lists what the first evening has to show, with the first ten
    minutes step by step (its `/run` line prints only errors that are not packed yet, that is of
    the last 500 records or so; the saved file has them all). Two acceptance criteria of the phase
    are open for this reason: a real evening in the ledger that agrees with the letters (C2), and
    the deposit table from recorded postings (D).
  - **Decided while building** (each stands in its spec):
    - The addon records, the server decides. Most corrections after the first evening need no new
      version of the addon and no new upload: "Import" reads all stored records again. **So the
      server has to run this version before the first file is uploaded, the other way round costs
      nothing.**
    - "Stock" and "Gold" change only by a click of the user.
    - A purchase linked to a plan that sells in the other house gets the `move` that "I bought this"
      writes, too.
    - One import at a time over all users, in the order in which they come; others wait up to 25 s
      and then get a 503. A user has one upload at a time.
    - A purchase for the other house and its `move` are one on the page: an edit changes both, and
      deleting the purchase deletes the move. Before, the move stayed behind and the ledger refused
      the next trade.
  - **Known limits.**
    - *Cannot be told from the records:* which of several equal auctions was sold or came back,
      when this happens in the same minute (who takes everything back and posts it cheaper all
      evening: 5 of 125 evenings, up to 4 silver of lost deposits or 10 units too many in "Stock");
      what a posting cost that the addon has not seen; goods used up or found while a merchant's
      window is open; which run of a recipe a craft logged by hand stands for. Purchases the addon
      did not see, beside others logged by hand: about 1 in 40 such evenings joins the wrong ones.
      Goods bought at a merchant and logged by hand days later, too, can stand twice. A sale logged
      by hand as one trade whose letters come in two uploads: after "This one is mine" for the
      first, the second is offered beside it.
    - *Two computers:* both files should be there before anything is booked (the help says so).
      What was booked without the other file can keep a wrong lost deposit (20 of 480 runs, once 1
      gold), and the fee of a cancellation that only the other file knows is missing.
    - *The last moment:* what the server answers after the mailbox or the bank has closed counts
      twice or not at all until the next visit there (the page says so beside the row). The bank of
      the account is not read.
    - *Undo:* a trade that it gives back counts as logged by hand; about 1 in 1,000 to 4,000 random
      undos does not bring back every number (which lots a merchant sale takes). No rule of the
      ledger is broken by it. The user's own edits of a trade go with the booking that wrote it.
    - *Ledger:* units with a typed cost stay when their purchase is imported later, so they stand
      twice until "Stock" is answered. The gold entry has the time of the newest reading of any
      character: what another one sold between its last reading and that time is missing until the
      next entry (and in that day's point of the net worth). Goods of a cross-house plan that were
      sold at home after all, and logged by hand, can stop a later booking with "a trade logged by
      hand would lack N units": a move back, logged by hand, solves it.
    - *Load:* the api needs 292 MB of its 400 at most after 90 evenings of heavy trading beside a
      ledger of 150,000 trades, and 364 MB beside 300,000 (16 months of 620 trades an evening).
      After that only a higher `mem_limit` in `docker-compose.yml` helps, 70 MB for every further
      100,000 trades. A forged file of somebody with a login can bring the api over its limit
      whenever they open the page: Docker starts it again, nothing is lost, and "Delete the addon's
      data" ends it. Measured on another machine with PostgreSQL 16 and in Docker with 17, not on
      the VPS. The Model page asks the database once for every sale (1.7 s for 10,000 sales);
      session D makes it one query, as planned.
    - *Page:* lost deposits, and one craft logged by hand in several rows, are asked one by one. An
      import purchase is ticked on the Dashboard only with the next plan. TSM's own text format is
      not proved (check C8), and long lists are not shortened. Tried in Chromium only, on no real
      phone and with no screen reader.
    - Letters read by a client in another language do not find a posting recorded in English.
    - *Users:* a character belongs to the account that uploads it first (`docs/operations.md`,
      section 5, says how to move it). "Delete the addon's data" leaves the links between trades
      and records, and backups hold the deleted records until they are rotated.
    - Should the game hide only `canReply` and show the sender, the letter of a player with a
      subject like that of the auction house would be recorded with that player's name. Unlikely.
      Look for it first in C2: `fah addon-check --file FILE --records` shows every `from`.
  - **Found on the way, not part of P18:** a login ends after 30 days, however often the tool is
    used. In every money field of the tool a number alone means gold. Repaired: from about 45
    requests at once on, the api stood still for 30 s (`THREADS` in `api/app.py`).
  - **For C2.** The phase file has the steps. The user's file goes to `data/` (ignored by git),
    never into the repository. The shortest way to a local stack with it: `tests.seed_addon` for
    the admin, then upload the file on the page. If a fact of the game turns out otherwise, its row
    in `FACTS.md` section 4b names the rule that depends on it. `docs/plan/p18-prototypes/` is
    gone: the simulated evenings of `backend/tests/addon/` do its work with the real code.
  - **Deploy** with both compose files, as always. The migration runs by itself.
- **2026-12-25, P18 session A1: the addon's recorder for the auction house and the letters.**
  Branch `claude/tender-sagan-jwz8qq`. No migration, no page changed, **nothing to deploy**: the
  server image does not hold the addon yet, the download comes with A2.
  - **Built.** `addon/ForeverAHTrader/`: `Core.lua` (hooks, events, timers and visits, each under
    a guard, so an error in the addon never reaches the game), `Store.lua` (records, sessions,
    parts, saved file), `Auction.lua` (purchases, bids, postings, cancellations, own auctions),
    `Mail.lua` (letters). The reader `fah.addon.chunks` with every limit of spec 13 section 1, and
    `fah addon-check --file`. Tests in `backend/tests/addon/` with a fake client; `luacheck` in CI.
  - **How it was checked.** Every table of spec 12 up to section 6 is a test. The mailbox is
    simulated in 21 settings: of 294,442 letters 29 were lost, 28 recorded twice and 325 recorded
    only in part (`part` = 1: taken before the game had loaded them). Four reviewers read the code
    (26 findings). The rules for the letters were rewritten after that, and three more checked
    them, the spec against the code, and whether A2 can be built from its text (18 findings). All
    are built in or named in the spec. Nearly every rule of the addon was then taken out once to
    see that a test fails.
  - **Not checked: anything in the running game.** Two things nobody could tell us are handled
    either way: whether the days left of a letter stand still while the client keeps its list, and
    whether its texts load again after a /reload (check C12).
  - **For A2.** The user's answers (phase file, end of A1) come with the first message. If the days
    left of a letter drop once it is clicked, every auction letter that is read before it is taken
    would be recorded twice: then change rule 1 of spec 12 section 6 before anything else.
    `ns.setState(name, fields)` exists and is tested, nothing calls it yet. A new file goes into
    `ForeverAHTrader.toc`; the tests read the list from there. A new function of the game is looked
    up and added to `addon/.luacheckrc`, a new event to `EVENTS` in
    `backend/tests/addon/client/game.lua`.
  - **For B1.** Uploads: request bodies are limited to 6 MB in `deploy/Caddyfile` and in
    `api/app.py` (`MAX_BODY_BYTES`), a saved file may have 8 MB. If many `own` rows of the real
    evening have no name, the addon can ask for it with `C_Item.RequestLoadItemDataByID`.
- **2026-12-24, P18 planning: researched, designed, checked and agreed; no code.** Same branch.
  No migration, nothing to deploy.
  - **Viable.** An addon can read every purchase, posting, sale, fee and expiry in the
    running game. Facts and sources: `FACTS.md` section 4b (A1 to A28), checks C6 to C13 in
    section 5. The user agreed the scope the same day ("User answers").
  - **How it was checked.** Five readers looked for errors, two others tried to refute what they
    found: 106 findings, all of them built in. The rewritten specs went through a second round (111
    findings, among them that two sessions could not have been built from the text they were told
    to read). Prototypes of the letter rule (now the simulated mailbox in `backend/tests/addon/`)
    and of the import (simulated evenings with the real ledger code, in
    `docs/plan/p18-prototypes/`, deleted 2026-12-25) stand behind the rules. The merchant rule
    (spec 12 section 7, spec 13 section 3.7) replaced one that followed the buyback list and still
    lost 0.6 to 4% of the sales.
  - **Not checked:** anything in the game. No other addon for Forever joins purchase,
    house, deposit and craft, so there is no example to compare with.
  - **Found on the way, not part of P18: for some items merchants pay less than the item data
    says** (`FACTS.md` A19, reported by three addon authors). Example: Blizzard's API said
    15,495 copper for item 7734, merchants pay 12,002, and Wowhead shows 12,002. We take
    Blizzard's price first (`metadata/parse.py`), and the vendor flip buys up to that price,
    so a wrong one costs gold. How many items it concerns is unknown. To see what we store:
    `SELECT item_id, name, source, vendor_sell, fetched_at FROM item WHERE item_id IN (2865,
    4390, 7734);` (paid: 577, 125, 12,002). Once the addon runs, it shows the gold really paid
    (spec 13 section 7). Open question for the user: should the lower of the two prices count
    until then?
- **2026-12-23, outside the phases: the backend suite has no warning and no expected
  failure any more.** Branch `claude/laughing-ptolemy-g9wwk1`. No migration, no page
  changed, `PIPELINE_VERSION` stays 4: no replay.
  - **`httpx2` is a development dependency** (agreed by the user 2026-12-23).
    `starlette.testclient` is built on it and deprecates plain `httpx`
    (<https://starlette.dev/testclient/>). Genuine: owned on PyPI by Pydantic, published
    from `github.com/pydantic/httpx2`. Only the tests load it, through `TestClient`; the
    app's client stays `httpx`, and the server image is built with `--no-dev`.
    **A test that puts an old cookie back must call `cookies.clear()` first:** with two
    cookies of one name the two clients send them in opposite order.
    `test_password_change_ends_other_sessions` depended on that order.
  - **An item in both streams of a house at one time** (decided by the user 2026-12-23:
    change the code, not the spec). `run.store` skips the second stream's `book_level`
    rows by sku, as spec 02 section 2 says; before, only levels at a price both streams
    had were skipped. An item that left the first stream keeps its new stream's book
    (spec sentence and test added). Why no version bump: `book_level` holds only the
    latest snapshot, a replay does not write it, and the `sku_hour` rows are as before.
- **2026-12-23, logo (outside the phases, at the user's request).** Branch
  `claude/brave-thompson-u62fdc`. Sources, sizes and the export script in `docs/brand/`
  (README there); an hourglass gavel with an infinity line for its glass (the user's
  idea, third version of the day, accepted). The other ideas (carved gavel, order-book F,
  coin stacks, pixel gavel, lot tag) are in commit `a79a80a` under `docs/brand/options/`. The "F" tiles of the sidebar, login page
  and setup and the stock Vite favicon are replaced; the token `--brand` is gone (unused). For P18:
  `docs/brand/curseforge-400.png` is the CurseForge project logo; an icon in the game's
  addon list (`## IconTexture`) would need a TGA or BLP export, not made yet. Deploy: the
  usual command, no migration. After the merge (PR 59) the browser tab kept the old icon
  until a reload, because the address was the same; the links now carry `?v=2`.

- **2026-12-24, the first VPS backtest read item by item** (runs 7 to 9, simulator version
  2, so with Blackwater and Blinding Powder; 8.9 days, 4,323 items, 34 minutes for the
  three profiles; every recipe known). PR 64 (the two entries below) was merged after it.
  - Conservative, realized: crafts +152.8 g, routes +134.7 g, vendor flips +94.2 g, of
    which Blinding Powder 92.5 g. No dip trade in any profile.
  - **72 of the 78 conservative crafts are transmutes** (+54.3 g: Water 8, Life 4, Earth 4,
    Arcanite 1, Iron to Gold 31, Mithril to Truesilver 24; the costs match the reagents).
    Prices hold: Mooncloth +35.2 g on one craft (38.8 g against two Felcloth at 0.74 g, 798
    sold a day). Doubtful: Greater Spellblasting Potion +42.4 g with 1% of the first
    listing sold (promised 24%).
  - **The big transmutes share one cooldown** (the user's answer; FACTS.md section 1,
    COMMUNITY: guides contradict each other, an in-game look would settle it). Built:
    `cooldown_group` in `recipe_overrides.yaml`, one craft per group in the daily plan
    (`allocator.by_score`, spec 07 section 6), shared in the simulator, flag
    `shared_cooldown`. `SIM_VERSION` 4 hides every run before, `STATE_VERSION` 4. No
    migration, no replay, no recipe load. Chosen without asking: the plan prefers profit
    per hour of cooldown over the score between them.
  - **Tier B and C crafts are not to be trusted.** Balanced: 122 of 138 never sold.
    Spinefin Halibut +72.9 g with 1 of 48 finished; gear with a random suffix is promised a
    sale chance of 25% per listing and got 0 to 7%.
  - **Plans that never sold count as misses** (the user left the choice to the session). The
    track record counted finished trades only, so such a group kept a hit rate of 100%.
    Rule and examples: spec 11 section 3, "Overdue"; `metrics.overdue`. Chosen: after
    `max(2 days, 2 x predicted)`, and not when the units sold have paid for all.
  - **Nothing is resold or crafted for sale at or over a vendor's price** (same decision;
    spec 01 section 6; below it the trade is real, see Rune Thread there). Mild Spices had
    been a route. Spinefin Halibut, Thunder Ale and Cherry
    Grog added to `vendor_items.yaml` on the word of web databases for Forever, not checked
    in game; Flash Powder left out, nothing found (`FACTS.md` section 1). The list loads
    when the worker starts. **Check after the deploy** that its log has "vendor list
    loaded: 35 items": a name the API does not know exactly once keeps the old list. The
    backtest has to run again, too (the entry of 2026-12-26 has both commands).
- **2026-12-24, P16 session 2, after the merge of PR 63: Blinding Powder is not
  vendorable.** The user knows it from the game (`FACTS.md`). Nearly all vendor-flip profit
  of the first VPS run (+75 to +84 g) was this item. New list
  `metadata/vendor_refuses.py` (spec 01 section 6): no vendor flip, no vendor option in the
  sell advice, "not taken at the moment" on the Item page. `SIM_VERSION` 3, so runs from
  before are hidden: **the VPS backtest of 2026-12-24 (version 2) has to be repeated after
  the deploy**. No migration, no replay.
  - **Measured for the user's question whether to leave Blackwater out** (dev dataset, 8.1
    days, 400 skus a house, no recipes): all stored opportunities are routes over
    Blackwater. The backtest without routes (`--strategies dip vendor cycle craft`):
    conservative and balanced 1 finished trade, +0.36 g; aggressive 4 trades, +10 g.
    Crafting is not in these numbers.
  - **Trades on Blackwater are a switch per user, off by default** (the user's decision;
    deviation from spec 07 section 4, which gave them to everybody; specs 02, 07, 09 and 11
    changed). Setting `trade_blackwater`, read in one place: `generate.trade_houses` in
    `api/opportunities.user_advice`, which Flips, the daily plan, alerts, the digest and "I
    bought this" all use. Generation and the collector are unchanged, so it can be switched
    on again at any time without a gap. The backtest leaves Blackwater out too, unless
    `--blackwater` is given (`fah backtest`, `fah tune`, `fah track-record`), and the Model
    page and the track record take the runs that match the user's setting. After the deploy
    every user, the ones who traded there included, starts with it off.
  - **Few plans are left with it off.** In the dev dataset the balanced list is empty (21
    cross-house plans with the switch on); there are no recipes in it, so crafting is
    missing from the picture. How full the lists are on the VPS is not known yet. Look at
    Flips after the deploy.
- **2026-12-23, P16 session 2: tasks 5 to 9 and 11 are built; the real runs, the tuning
  and the findings (task 10) wait for 21 days of data.** Branch
  `claude/lucid-knuth-adjsob`. No migration, `PIPELINE_VERSION` stays 4: no replay.
  - **RESUME ("Continue phase P16") between 2027-01-05 and 2027-01-13.** Before 01-05
    there are under 21 days, after 01-13 the first archive day is deleted. In order:
    1. The user runs on the VPS, one after another (about 27 minutes each for 8 days of
       data and all items, so expect 1 to 2 hours each), and pastes the output:
       `fah backtest --all`, `fah backtest --profile balanced --certain`,
       `fah tune --profile <each of the three>`, then `fah track-record` (no `--apply`).
       Also a new dev export (`fah export-dev --days 30 --raw-days 22`; 14 raw days were
       80 MB for 8 days of data; by projection it will have 201 to 213 MB, and the limit is
       250 MB since 2026-12-27). The user publishes it with
       `bash /opt/fah/deploy/publish-dev-data.sh --days 30 --raw-days 22`, after a deploy of
       the changes of 2026-12-27: without them it needs more memory than the worker's container
       has, and lacks two variants. Then run `frontend/e2e/market.cjs` against the new dataset by
       hand (CI does not): all steps must run. If they do, its "NOT CHECKED" can become a
       failure, and `tests/test_devdata_pages.py` can drop its fallback for a dataset
       without variants.
    2. Task 5: apply a change only when `fah tune` proposes it for the setting; one table
       per change here, tuning and test part, before and after.
    3. Task 6: look at the proposed factors with the user, then `--apply`.
    4. Task 7: the check fills itself once all users together have logged 30 auction
       sales. Read it on the Model page.
    5. Task 10: the findings in plain words, from the reported part.
    6. **S1 and S2** (sale chance and days per listing length): decide with the table
       "Listing length" on the Model page (`calibration.duration`). First sight on 8.1 days,
       balanced, with trades on Blackwater: 2-hour listings predicted 83%, realized 43% (31
       trades); 8-hour listings 97% and 59% (18). Both sell only half to two thirds as often as
       predicted, so `COMPETITION` or the sale-chance formula is off, not one length. It costs
       most on Blackwater, where an expired listing loses five times the deposit. In the
       backtests of 2026-12-26 (all sales) the plans for Blackwater expected 84% (home
       Alliance) and 93% (home Horde) of a first listing to sell; 42% and 41% did. With certain
       sales only, 2-hour listings did better there than the advised ones (entry of
       2026-12-26). **The commands of step 1 do not trade on Blackwater**, so for that house run
       `fah backtest --all --blackwater`, also with `--certain`, in the session on the new dev
       export. **S6** (the tier's gold threshold): untouched, needs the same runs.
    7. The other points the review left for this phase, none started: a plan used up in a
       craft stays "open" in "Advice against outcome"; a cap on logins in progress (the
       user's call); an age limit for `job_failed`; the tick on craft and sell rows (the
       user's call); four wording points on the pages; `schema: behind` in `/api/health`;
       a deadline for the icon download.
    8. Close the phase: tick it, run date for the next backtest. Retention back to 14 only
       when session D of P18 is done too.
  - **Built.** `fah tune` (`backtest/tune.py`), `fah track-record` (`backtest/track.py`),
    the sales check (`backtest/truth.py`), `GET /api/backtests`, `/api/backtests/{id}`,
    `/api/model-quality` (`api/backtests.py`), the Model page, the record of its strategy
    and tier in every opened plan, help article "Model". Spec 11 "As built" has the rules,
    spec 09 "As built in P16" the page.
  - **A defect of session 1 found by looking at the page.** The simulated account doubled
    for one hour on 12-23 (250 g to 570 g and back): unsold stock was valued at the lowest
    listing, and after a buy-out the lowest one left asks ten times the price. It is now
    valued at the fair value at most (spec 11 section 2). Realized profits did not
    change. **Runs made before this are hidden**: they carry simulator version 1, the
    Model page and the track record ignore them. Until a new run finishes on the VPS, the
    Model page there says that no backtest exists. **The same weakness is in the live app
    (for P17):** Inventory's liquidation value and the net worth use the lowest listing
    alone (spec 09 section 3). Not changed: it is a number the user sees every day.
  - **Preliminary numbers after the fix** (dev dataset, 8.1 days, 100 g, home 111; no
    conclusion): realized as in session 1's table (+154, +145, +94 g; certain sales only
    -2 g); the unsold stock against its cost is now +24, +50 and +61 g, +47 g with
    certain sales only. `fah tune` on these data proposes nothing, as it must: the tuning
    part has no trades (the first plans need five covered days).
  - **How the track record works.** It is stored only by hand (`--apply`) and only from
    runs over 21 days or more, per home house and profile. In the balanced profile a
    route of tier A shows "In the backtest: 92% of 37 such trades made money
    (preliminary, 8 days)" already; that is information and changes no number.
  - **Not verified here:** the VPS with every item (run time of `fah tune`: six runs over
    one reading of the archive, 22 s for 521 items here), crafts on real data (the dev
    dataset has no recipes), the sales check on real logged sales (none exist).
- **2026-12-23, P16 session 1 (its Resume list is replaced by session 2's above). Tasks 1
  to 4 and the metrics half of task 5.** Branch `claude/p16-backtest`; PR 57 (the dev export, merged)
  and the pull request of this note. Migration **0022**. No page changed, so no "what's
  new" entry.
  - **Built.** `fah export-dev --raw-days`, limit 200 MB. The new dev dataset (2026-12-23
    17:00 UTC, published by the user) holds all books since the start: 192 snapshots a
    stream, 80 MB. `fah.backtest` (spec 11, "As built"), `fah backtest`. The pure half of
    `Replanner.replan` is now `generate.replan_with`, which both use.
  - **As-of audit (task 1).** `daily_medians`, `fair_value`, `trend`, `seasonality`,
    `build_grid` and `sales_rates` take `as_of` and read nothing later; `generate`,
    `replan_with`, `allocate`, `advise` and the crafting calculation read only what they
    are handed. Not `as_of`: `load_books` and `load_stats` (the live tables), so the
    backtest builds the same inputs itself. Nothing had to be fixed. A leak of one hour
    put in on purpose is caught by `test_later_rows_change_nothing_before_them` and
    `test_day_statistics_equal_the_live_jobs`.
  - **First VPS run (2026-12-23, by the user; 8.2 days, 4,264 items, 100 g): 27 minutes,
    about 6 of them waiting for the worker. Its craft numbers are WRONG** (stored runs 1 to
    3; do not show them): the simulator ignored craft cooldowns from one hour to the next,
    so Mooncloth (95 h) was made 36 times. Conservative: 2,007 of 2,023 g craft profit came
    from cooldown recipes. **Fixed** (spec 11, "Cooldowns"; `Advisor.ready`), with `--user`
    for the user's own professions. The gold those crafts made also paid for the other
    trades, so the whole runs need repeating. What else they showed: (1) vendor flips +75
    to +84 g, but nearly all of it one item, Blinding Powder (96,360 units bought and sold
    to a vendor, 7% return, in 68 hourly purchases): check its vendor price in the game.
    (2) Routes of tiers B and C: 99% of the postings expired; tier C -21 g (aggressive).
  - **Preliminary numbers, dev dataset, 8.1 days, 100 g, home 111. No conclusion, nothing
    tuned** (under 21 days; decisions only from the fifth covered day on):

    | run | trades (open) | made money | realized | stock against its cost |
    |---|---|---|---|---|
    | conservative | 78 (16) | 97% | +154 g | +30 g |
    | balanced | 57 (15) | 93% | +145 g | +65 g |
    | aggressive | 38 (11) | 96% | +94 g | +66 g |
    | balanced, 20 g | 53 (7) | 93% | +61 g | +12 g |
    | balanced, 1,000 g | 78 (49) | 93% | +197 g | +428 g |
    | **balanced, certain sales only** | 12 (10) | 2 of 2 | **-2 g** | +63 g |

    (1) **Nearly all of it is the route 111 to Blackwater.** Counting only certain sales
    the balanced run earns nothing and all its gold ends up in unsold stock, so the
    result rests on the estimated sales there. The in-game test (note of 2026-12-21)
    is what settles it. (2) No dip buy filled (one was planned). Vendor flips: 4% to 5%
    of the planned units an order, the rest was gone an hour later. (3) Selling is slower
    than predicted: postings with a predicted chance of 96% sold 61% of their units
    (39 trades); predicted 0.06 days at the median, realized 0.31 for the closed ones
    (S1, `COMPETITION`). (4) Realized profit of the closed balanced trades 145 g against
    163 g expected and 98 g conservative; closed trades only, which favours them.
    (5) `STALE_FILL` 0.6: routes filled 68% to 91% per order.
  - **Run time and memory:** 11 s and 193 MB for 521 items and three profiles in the
    session. **Not measured:** the VPS with every item, and crafts on real data (the dev
    dataset has no recipes; the craft path is tested on the synthetic market only).
  - **Run it on the VPS with `run --rm`, not `exec`** (deviation from the phase file):
    `exec` shares the worker container's 1.5 GB limit, so a large run could get the
    worker killed. A separate container has its own limit.
  - `test_the_timer_and_the_worker_use_the_channels_they_are_given` failed on `main` too
    when run between 17:00 and 19:00 UTC (a briefing was due); it uses a fixed hour now.
- **2026-12-21, outside the phases (the user: "too many flips, false positives, since
  the spike of the 18th; I cannot see which recommendations are new").** Branch
  `claude/cool-darwin-xzp2dd`, PR 54, merged. **Deployed on the VPS by the user
  2026-12-21** ("everything worked"; migration 0021 applied).
  - **Dev dataset republished by the user 2026-12-21 12:23 UTC** (21 days asked, 6.5
    held, 400 skus a house, pipeline version 4). The findings below are from it, home
    house 111, `fah stats` and `fah opportunities` run locally.
  - **Measured.** (1) On 111 and 114 the daily medians show no general spike on the
    18th: the median sku moved from 1.04 of its own median on the 16th to 0.98 on the
    20th, the upper quarter from 1.21 to 1.00 (a fall, the first days were dearer).
    (2) The flips are routes home to Blackwater, not dips: balanced 4 dips and 24
    routes, aggressive 9 and 56 (of 400 skus; the VPS has every sku, so more). (3) On
    Blackwater several route items did jump on the 18th and stayed (sku 30113 daily
    medians 3,898 then 8,100, 6,500, 5,840; 30078 89,994 then 193,125, 170,834).
    (4) Blackwater's fair value is above BOTH faction houses for most skus: 1.33 times
    the home value at the median of 226 skus, 1.60 at the upper quartile, while 111 and
    114 agree with each other. The estimated sales there are at those prices (average
    estimated sale price 0.88 to 1.11 of `fv` over the 21 balanced routes) and turn the
    listed stock one to two times a day, but only about 13% of the units are certain
    sales.
  - **The logic against what happened next (the user asked for this, not a bug
    hunt).** A replay over 2026-12-19 and 20, table and method in spec 07 section 2
    step 1. With `fv` alone a dip buy on 111 was still worth it a day later in 52% of
    362 cases, +1% at the median: the user's impression was right, for dips. Routes
    home to Blackwater held: 88%, +30% (at listed prices and at the estimated sale
    prices alike). Routes Blackwater to home were poor: 56%, +5%.
  - **Built.** Spec 07 section 2 step 1: the resale price is the lowest of `fv`, the
    last 24 hours' price (the forecast level) and the market price now (from `z`),
    flag `recent_price`, a second worked example. Replay with the rule: dips 97% and
    +26% on 69 signals, routes to Blackwater 97% and +36%, routes back 100% and +27%.
    The generator on the dataset: balanced 0 dips and 18 routes, aggressive 1 and 48.
    The replay is `scripts/flip-replay.py` (one listing's price, no depth, no selling
    time, two days); P16 is the real measurement.
    `opportunity.first_seen` (migration 0021, spec 02), carried from the replaced row
    by both writers; the Flips page has a "New" chip (since the visit before this one,
    kept in the browser) and a hidden column "Since" (spec 09). Help and what's new
    updated.
  - **Open, the user's call: are the Blackwater routes real?** The rule above removes
    only 6 of 24, and the replay says their prices hold. What is left rests on the estimated sales on Blackwater, which this
    data cannot confirm or refute: a standing premium of a third over both faction
    houses on a house every character can reach is what one would expect of asking
    prices that few pay, and equally of a small market people pay extra to use. An
    in-game test settles it: list a few units of two or three route items on Blackwater
    at the plan's price and see whether they sell in the time the plan says. P16
    (backtest) cannot settle it either, as it replays the same sales estimates.
    Possible rules if the test fails: confidence or the size cap from the certain
    sales only on Blackwater; a cap on the premium over the home house.
  - `tests/test_devdata_pages.py` picks another sku when the dataset has no item with
    two skus (CI allows no skipped database test): the new
    export has no item with two skus, and CI unpacks the branch, so `main` fails that
    test until this is merged.
  - Not run: the page checks `frontend/e2e/*.cjs` (the Flips page was looked at in a
    browser on the dev dataset, 1440 px, chip and column present). Backend: 1,106
    tests passed before the last edits, the touched files' tests after them.
- **2026-12-20, P15 session 4 (the fixes of the 59 findings, area K, the closing):
  done, merged and deployed. P15 is finished.** Branch
  `claude/epic-ride-sk7zbv`, PR 51 (merged 2026-12-20). The model check the phase file
  asks for passed (`get_session`). One lead and eight helpers, each in its own working
  copy with its own database; the account's 5-hour usage limit stopped them three times
  (2026-12-19 13:34 and about 18:30 UTC, and overnight), and no work was lost, because
  every fix is its own commit. Reports: `docs/plan/review-P15.md` ("Summary for the user
  (session 4)" at its top, the part "Session 4" at its end) and one file per helper in
  `docs/plan/review-P15-session4/`: **a** ledger, **b** login and sessions, **c** data
  endpoints, **d** alerts and Discord, **e** pages, **f** deploy and restore, **k**
  tests, **p** the page checks in a browser; `BRIEF.md` is the rules they followed.
  Each report has the tables Fixed / Recorded, not fixed / Spec corrected / To check.
  - **Done.** All 59 confirmed findings of areas G to L are fixed, each with a test that
    failed before the fix (101 fixes with what was found on the way). The user's
    answers Q1 to Q13 and Q18 are built ("User answers" above). Area K: 72 tests for
    the gaps the earlier sessions had named. The "to check" lists of session 3 are
    worked through, the six pages the review had not read are read (nine defects
    fixed). `docs/plan/review-P15-repro/` is deleted. Help articles and what's new
    (entry of 2026-12-20) follow the changes.
  - **Results on the final branch.** Backend: 1,106 tests, 1,105 passed and 1 expected
    failure (the spec 02 point below; 757 tests at the start of the session; run with
    the branch `dev-data` unpacked as CI does, so none is skipped); `ruff check`, `ruff
    format --check` and `mypy` clean. Frontend: 195 tests in 21 files (102 at the
    start), `typecheck` and `lint` clean, the build succeeds. In a browser (`p.md`):
    `flips.cjs`, `crafting.cjs`, `ledger.cjs`, `users.cjs`, `alerts.cjs`,
    `onboarding.cjs`, `phone.cjs`, `analytics.cjs` and the new `review-p15.cjs` (24
    checks of this session's fixes) pass; two layout defects on a phone found and
    fixed (p-1 the Dashboard's collector line was cut off, p-2 the net worth legend
    lay over the plot). `phone.cjs` now also fails on text that a box cuts off.
    **`analytics.cjs` no longer fails on its seed** (the P14 note below is settled:
    the "not enough history" item of `seed_screens` has 45 hourly points; with 48 it
    had three covered days when the seed ran between 11:00 and 12:00 realm time).
    `market.cjs`, `shell.cjs` and `measure.cjs` were not run (they need the dev
    dataset in the local stack). No expected value of a spec example was changed.
    Nothing was run on the VPS; there is no Docker here, so the shell scripts were
    tried with stubs.
  - **Acceptance criteria.** All met: the user read the summary on 2026-12-21 (said in
    the session). No fix of this session touched stored history: no replay.
  - **Deploy: done by the user on 2026-12-20** (steps 1 to 4 below; the user reported
    "everything worked" in the session, no output was pasted), **step 5 on 2026-12-23** (check 11: every burst of exceptions
    follows a pause; numbers in `FACTS.md` and the report). Left: the optional checks.
    Since this deploy
    Discord messages go to the admins' channel and to each user's own channel. What
    was deployed: migrations **0019** (`app_user.unlock_requested`,
    `session_epoch`) and **0020** (the built-in alert `retention_refused`);
    `PIPELINE_VERSION` stays 4. The next migration is 0022 (0021 came with PR 54). The api reads the columns
    of 0019 on every request, so pages answer 500 for the few seconds between the new
    api's start and the worker's migration. Nobody is logged out by the upgrade. The
    steps, from `/opt/fah` with `$DC` as in `docs/operations.md`:
    1. In Discord: one private channel for the admins and one per user, a webhook for
       each. In `deploy/.env` add `DISCORD_ADMIN_WEBHOOK_URL=...` and
       `DISCORD_USER_WEBHOOKS=login=webhook,login2=webhook2` (one line, no spaces) and
       remove `DISCORD_WEBHOOK_URL` (no longer read; **until the new lines are there, no
       message goes to Discord**, alerts stay in the app). `docs/operations.md`
       section 1, "Discord channels".
    2. `git pull`, `$DC build`, `bash deploy/restore.sh test` (must end "restore OK"),
       `$DC up -d`, `$DC ps`, `$DC exec worker fah status`.
    3. `$DC exec worker fah backup` once (the side file of the dump gets `born`, which
       lets a new server refuse to rotate copied dumps away).
    4. `$DC exec api fah discord-test` and `$DC exec api fah discord-test --user NAME`.
    5. After the weekly reset of 2026-12-23: check 11 of `scripts/p15-checks.sql` (the
       command is in the file's last part). Done.
    Optional checks on the server, none urgent: the table of ten in `f.md` ("For the
    lead"), and in `b.md` the check that a forged `X-Real-IP` header moves no login
    lock behind Caddy.
  - **What changed in operation** (all in `docs/operations.md`): Discord has no shared
    channel; a locked login is lifted with `fah users unlock NAME` (no restart);
    logout and disabling end a user's sessions on every device; a restore that fails
    or ends with a count mismatch holds every backup until a restore ends "restore OK"
    (`restore-unfinished.json`); a restore of an older dump moves the newer day files
    to `data/backups/replaced-<time>/`; the raw archive keeps an unprocessed body up
    to 14 days; `/api/health` is `ok: false` when any one stream is stale and names
    it in `stale_streams`; an alert that waited over two hours is not sent to Discord
    any more (it stays in the app); a refused hourly retention raises the alert
    "Retention refused".
  - **Decisions the lead made, for the user to overrule** (each one constant or a few
    lines): two hours for old alerts; `ok: false` for one stale stream; a count
    mismatch after a live restore holds the backups; "I bought this" fills in the
    plan's limit as the price each; a cycle row outside its buy window is listed for
    nobody; 14 days for unprocessed bodies.
  - **Recorded, not fixed** (17 points, the table "Recorded, not fixed" in the report's
    "Session 4" part, with a proposal and a phase each). For P16: a plan used up in a
    craft stays "open" in "Advice against outcome"; a cap on logins in progress; an
    age limit for `job_failed`; the tick on craft and sell rows (a question); four
    wording points on the pages; `schema: behind` in `/api/health`; a deadline for the
    icon download. For P17: the restore test when the copy no longer fits the disk
    (Q16, about February 2027); "never replace a day file by a much smaller one"; a
    restore that runs on after a lost SSH session; **spec 02 section 2 against the
    code** (an item in both streams of a house at two prices keeps both `book_level`
    rows; never seen live): fixed 2026-12-23, see the note of that day. No phase: the
    lock per name can be set again by whoever knows the name; `stats_job` picks an arbitrary row for a sku in
    both streams; the rest of G2-3; the off-site copy keeps day files moved aside; a
    ledger row from before this session whose unit price and total disagree makes the
    ledger's own export fail "Check" (only a hand-made CSV file or a direct API call
    could have written one; the query that finds such rows on the server is in `p.md`,
    "For the lead"). For P16 as well: four layout and wording points seen in the
    browser that are older than this session (`p.md`).
  - **Open questions for the user** (none blocks): Q14 (protect `main` on GitHub), Q15
    (a check of `/api/health` from outside the server), Q16 (the restore test from
    February 2027), Q17 (Wowhead vendor prices and confidence), Q19 (three in-game
    measurements) and S1 to S8 of session 2, all in the report. New in session 4:
    should a tick on a craft or sell row of the Dashboard clear like a buy's; should
    an admin who changes the own password in the admin panel stay logged in; is the
    cap on logins in progress wanted.
  - **For P16** (the report's "For P16 and P17" has the detail): the sales estimates
    are at pipeline version 4 since 2026-12-18 and did not change in this session;
    rule c has exceptions in the 12 hours after a pause of the snapshots (check 11:
    2.59% against 0.03%, `FACTS.md`), so the backtest should report the hours after a gap
    over 75 minutes on their own; the pairs of "Advice
    against outcome" miss trades edited and crafts logged before this deploy (every
    edit dropped the opportunity id, a craft from a craft plan had no advice row);
    `channels.Channels` replaced the single Discord channel in the alert engine's
    signatures.
- **2026-12-19, P15 session 3 (areas G to L and the carried-over points): the six
  areas are read, 59 confirmed findings wait for their fixes; 19 carried-over points
  fixed; session 4 is left.** Branch `claude/gracious-maxwell-y7iocg`, PR 50. The model was
  checked (Fable, also the seven reviewing and the two fixing subagents). Reports:
  `docs/plan/review-P15.md` ("Summary for the user (session 3)" at its top; "Session 3"
  at its end with the server checks, the state of every carried-over point, the
  questions Q1 to Q19 and the list for session 4) and
  `docs/plan/review-P15-session3.md` (the seven reviewers' sections and the two fixers'
  reports, with two designs: A-14 and "rebuild a refused hour"). No dependency added.
  Migrations **0017** (four indexes on the log tables) and **0018** (the partition
  function). `PIPELINE_VERSION` stays 4: no replay. Backend 757 tests (719 at the
  start), `ruff` and `mypy` clean; frontend: help tests only (no other frontend file
  changed).
  - **Why the session stopped here.** All nine subagents were stopped by the account's
    5-hour usage limit fifteen minutes after their start (2026-12-18 23:38 UTC); the
    user continued the session the next day and they were resumed at most four at a
    time. The lead's context was past half by then (the status file and the report of
    sessions 1 and 2 are long), so the fixes of the new findings were not started.
  - **The pasted server output** (`fah recipes load`, `scripts/p15-checks.sql` 1 to 9):
    recipes load from the live API (12 professions, 2,494 recipes; F-3 holds); six
    streams at version 4 (80 snapshots, 79 with flows); no re-posted lone listing
    counted as sold; no price of 0. **Check 7 did not come out as expected:** 270 of
    62,496 same-price fills (0.43%) left a later-posted listing whole. The counter is
    right; the cause is not known. `FACTS.md` and the diagnostics table above carry the
    measurement; rule c of spec 04 section 4 is unchanged; **the user has been asked
    (Q18) and has not answered yet.** Check 10 (new, read-only) shows the exceptions
    by gap length, realm hour and snapshot.
  - **(Lifted by session 4, once its pull request is deployed: j-3 and j-5 are fixed.)
    Until J's findings are fixed (j-3, j-5): before `deploy/restore.sh live`, copy
    `data/backups` elsewhere; on a new server, restore before the worker is started.**
    A failed live restore lets the restarted worker back up the half-restored database
    over the last three day files and delete the dump just used; the "new VPS"
    procedure of `docs/operations.md` as written starts the worker first.
  - **The log retention (C-8) keeps more than the two rules the user approved**,
    because readers need the rows (the alert reviewer's list, each point shown by a
    failing test): the two newest finished runs per job; the newest `ok` run per job,
    house, one-user flag and `from` flag (the "is a run due" tests of generation,
    crafting and recipes, and the hourly rollup's "since my last run"); the newest
    diagnostic per name, house and stream (`schema_drift` is read per stream); the
    newest event per rule ("Last fired" on the Alerts page) and each user's newest
    digest. `alert_state` is never deleted from. A new job that reads its own older
    rows must be added to `_PRUNE_SQL` in `db/jobs.py`. From 2027-03-15 check 1 of
    `scripts/p15-checks.sql` covers 90 days only.
  - **What changed in operation that the code alone does not tell.**
    - Recovery takes 3 archived snapshots per stream and poll (`poller.RECOVER_PER_POLL`);
      a backlog is worked off at 60 an hour per stream, all streams side by side. The
      raw prune (3 days, by date) does not know about a backlog: an archive-only backlog
      older than that can lose its oldest bodies at 05:00 (found, not fixed; session 4).
    - Every recovered snapshot writes a `pipeline` row in `job_run`.
    - A `Last-Modified` more than 5 minutes ahead of the server's clock is a poll error
      ("... is in the future"). On every stream at once it means the VPS clock is slow:
      `timedatectl`.
    - `fah items backfill` and `fah items tooltips` wait for the worker's metadata run
      and say so; while they work the worker skips its own (log line, no `job_run` row).
    - The hourly statistics run loads a week of hours for skus with one covered day in
      the last six (was two; E-8). **After the deploy compare `seconds.load` in the
      `stats` job's detail with the days before**; if the run got clearly slower, set
      `stats_job.CANDIDATE_PAST_DAYS` back to 2 (one sku class loses its volatility for
      a day, nothing else).
    - The maintenance writes a diagnostic `hourly_retention` every day (`ok` false when
      a piece was refused) and fills a house-day that has hours and no daily row before
      the retention (insert only). A refusal is shown on the System page as "check";
      no alert is sent for it yet.
    - Two earlier tests of `test_review_p15_collector.py` made recovery fail with a
      damaged normalized file, the input A-3's last fix now repairs; they make it fail
      with a constraint that refuses the snapshot instead. No expected value changed.
  - **`docs/plan/review-P15-repro/` is scratch material on purpose** (75 files, the
    reviewers' failing tests and scripts, one folder per area id). It is not linted and
    not part of the suite. A fix takes its test from there into the suite; session 4
    deletes the folder at its end.
  - **For the user on the VPS, after the pull request is merged:**
    1. `cd /opt/fah && git pull && docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build`
       (migrations 0017 and 0018 apply at the worker's start, under a second).
    2. When convenient, and paste the output into the next session:
       `sed -n '/^-- Added in session 3/,$p' scripts/p15-checks.sql | docker compose -f deploy/docker-compose.yml exec -T db psql -U fah -d fah`
    3. Optional, for the open point of H2 (is the opportunity list above 1,000 rows):
       `docker compose -f deploy/docker-compose.yml exec db psql -U fah -d fah -c "SELECT buy_house, strategy, count(*) FROM opportunity WHERE active GROUP BY 1, 2 ORDER BY 1, 3 DESC"`
       (read-only; finding h2-7 matters once a house holds more than 1,000 active rows).
  - **Resume (start the next session with "Continue phase P15") = session 4.** Read
    only the "Session 3" part of `docs/plan/review-P15.md` (from the heading "Session 3"
    to the end) and, per fixer, one section of `docs/plan/review-P15-session3.md`; do
    not read either file whole. In this order:
    1. The user's answers to Q1 to Q7 are given ("User answers" above). The pasted
       output of check 10 if there is one.
    2. The fixes of the 59 findings, a failing test first (each finding names its test
       in `docs/plan/review-P15-repro/<area>/`), split by files as the report's "For
       session 4" proposes: (a) ledger and trade form, with X-3; (b) the api's event
       loop (h1-2 first: it is the one a stranger can trigger), input checks and login,
       with X-4; (c) opportunity list, market endpoints, the chart bar across the
       maintenance gap; (d) alerts, `collector_stale` and its spec sentence, a built-in
       rule for a refused hourly retention; (e) the pages; (f) deploy and restore, the
       raw prune rule. Each fixer also takes its section's "spec to correct" list.
    3. Area K (tests): D1-3's three fee tests, the six analytics constants, the
       mutation lists of areas A and B, the two weak tests of area F, the worked
       examples of specs 01 to 03, 09 and 10.
    4. The "to check" lists of the seven sections and the frontend pages the review did
       not reach (named in the report).
    5. The closing: delete `docs/plan/review-P15-repro/`, the what's-new entry and the
       help articles of the changed pages, the final summary, tick P15, tell P16 what
       changed in the sales estimates (versions 3 and 4) and in the statistics.
    **At most three or four subagents at a time** (the usage limit), each told to write
    its report file as it goes and to commit after each fix.
- **2026-12-18, P15 session 2 (areas D, E, F and the carried-over points): 16 defects
  fixed, three decisions built; deploy before Monday 2026-12-21; session 3 is left.**
  Branch `claude/quirky-mendel-sio6wv`, PR 49. The model was checked (Fable, also the
  reviewing and fixing subagents). Report: `docs/plan/review-P15.md` ("Summary for the
  user (session 2)" at its top, then per area: files read, findings with their state,
  "Decisions for the user", "For session 3"). No dependency added, no migration.
  `PIPELINE_VERSION` is **4**. Backend 719 tests (668 at the start), `ruff` and `mypy`
  clean; frontend 102 tests, lint, types and build pass; page checks `flips.cjs`,
  `ledger.cjs`, `crafting.cjs` pass.
  - **The pasted server checks** (`scripts/p15-checks.sql`, queries 1 to 6): the replay
    to version 3 is complete on all six streams (78 snapshots, 77 with flows). Query 2's 114
    rows were a false alarm of the query (armor-set pieces link their set members
    before the sell price); four fetched from Wowhead match the stored prices; no
    `UPDATE` was needed; the query is rewritten. Smallest row ratio 0.734. Lone
    listings: 9.0% of the units and 5.6% of the gold counted as sold on auctions,
    1.5% of the gold re-posted. Figures in the report.
  - **Why the deploy has a date.** Until a house has skus with 9 covered days (about
    2026-12-25 on the VPS) the daily seasonal run writes no rows, and the old code
    took that as "not run": it and the full residual recompute repeated at every
    hourly run from 05:00 realm time. On a Monday the recompute covers every sku
    (inferred: about 6 minutes per house per hour; measured here 24 s against 1.3 s on
    3,000 skus). Fixed by marks in the `setting` row `stats_job:<house>` (`seasonal`,
    `full`, `snapshots`). The first run after the deploy from 05:00 on does both once.
  - **Two streams, one time.** Both streams of a house carry the same `Last-Modified`.
    Every "is a run due" test that compared the newest snapshot time with the last run
    missed the second stream when the worker processed the two in different poll
    rounds (dev sample: 1 of 36 house-hours). Now: generation and crafting compare the
    snapshot ids in the last ok run's `detail.streams` (`generate.unseen_streams`),
    alert rules keep a list per stream under `EVAL_KEY`, statistics keep
    `snapshots` in `stats_job:<house>`, and `sku_latest.rates_as_of` is not moved
    forward by the other stream's refresh. A new job of this kind must do the same.
  - **Opportunity rows carry the snapshot time of the house they buy on**, not of the
    house the run was for (a route 111 to 117 carries 111's time). "Units other users
    bought" and the new "own purchases from the current book" (`own_buys`) match on
    (buy house, sku, `snapshot_ts`). Age and "stale" in the API come from
    `generate.complete_to` (the older stream of the house).
  - **Budget.** `allocate(..., spent=held, paid=...)`: `held` is the cost basis of
    all open positions; `paid(o)` is what the user paid for units logged from a flip
    of the row's current book (at most the cost held in the sku), so a row just bought
    is charged only for the rest. `Plan.used = spent + charged`; `/api/plan` totals
    carry `held` and `used`. The plan cache stamp of the "others" counter now includes
    the user's trades. The class rule still counts the plan's rows only. Reagents
    bought for a craft are stock; the craft row stands for a further craft.
  - **Rule d (B-10)** applies to both kinds; a bid-only listing is not a second
    listing; a re-posted listing that could have run out is booked as expired.
    Counter `lone_reposts` in `snapshot.lifecycle` and in the diagnostics sums. A lone
    listing with no successor still counts as sold whatever it asked (spec 04 s8).
  - **Recipes (F-3).** `walk` raises `RecipeLoadError` when a profession or skill tier
    listed by the index is missing; nothing is stored then and the job fails visibly.
    A single missing recipe document is still skipped. **Not run against the live API
    in this session** (no credentials here): step 3 below is that check.
  - **Not done, recorded in the report:** D1-3 (three fee tests), tests for six
    analytics constants, the analytics guard against a price of 0 (the source is
    closed by A-13), E-7 (clock-change days, before 2027-03-28), E-8, F-8, D2-3
    (spec 07 s6b now describes it), the market chart's bar across the maintenance gap.
    Eight points are the user's to decide with P16 or P17 (report, "Decisions for the
    user": S1 to S8; S1, S2 and S5 change advice, the rest coppers or wording).
  - **How the session ran.** Four reviewing subagents, then one fixing subagent per
    area in its own working copy. Three fixers were stopped by a usage limit; their
    finished commits were read and taken over, E-2 and E-4 were completed in the main
    session. The work then moved into one of those working copies
    (`.claude/worktrees/...`, branch `p15-session2`, pushed to the session's branch).
  - **For the user on the VPS, after the pull request is merged, in this order, before
    Monday 2026-12-21:**
    1. `cd /opt/fah && git pull && docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build`
    2. `docker compose -f deploy/docker-compose.yml exec worker fah replay --all`
       (version 4; 5 to 10 minutes; safe to interrupt and run again).
    3. `docker compose -f deploy/docker-compose.yml exec worker fah recipes load`
       (about 4 minutes; it must end with the recipe counts, not with an error naming
       a missing profession or skill tier).
    4. `docker compose -f deploy/docker-compose.yml exec -T db psql -U fah -d fah < scripts/p15-checks.sql`
       and paste the output into the next session. Expected: query 2 no rows; query 3
       every snapshot at version 4; query 7 no newest-first violations; query 8 zeros;
       query 9 the lone listings that are left, by price band.
  - **Resume (start the next session with "Continue phase P15") = session 3.** In
    this order:
    1. Read the pasted output of step 4 and of `fah recipes load`. A profession or
       tier error there means F-3's refusal is too strict for the live index: read
       the error, compare with `backend/tests/fixtures/`, and ask before loosening.
    2. **Areas G to L** (ledger, API, frontend, alerts, tests, operations) with X-3,
       X-4, and step 4 of session 1's Resume note below (C-6, C-8's migration, C-11,
       the rest of A-3, A-9, A-14, the A-28 lock and the others listed there).
    3. From session 2 ("For session 3" in the report): the three fee tests of D1-3,
       tests for the six analytics constants, the E-6 guard, the chart bar across the
       maintenance gap, the "to check" lists of areas D, E and F.
    4. Put S1 to S8 before the user once, as a list for P16 and P17; none needs an
       answer for session 3.
- **2026-12-18, after the deploy of PR 47: `fah replay --all` stopped on the VPS with
  "an auction id appears more than once in the snapshot". Fixed the same day (PR 48);
  the replay is still to run.**
  - **What happened.** The fix of finding B-11 in PR 47 refused a snapshot with a
    repeated auction id as `schema_drift`, and `transition` raised on one. It rested on
    the dev dataset (no repeat in 72 snapshots), which the report and spec 01 called a
    measured fact; `FACTS.md` never had such a row. The replay stopped at
    111/auctions 2026-12-15 22:04, the first archived file with a repeat.
  - **Measured on the VPS** (a read-only scan of the 462 normalized files, output pasted
    by the user; now a row in `FACTS.md`): 5 of 231 house-auction snapshots repeat one
    auction id, never the same id in the next snapshot; 0 of 231 commodity snapshots.
    All five auctions carry a bid. Four pairs are identical, one differs in `bid` only
    (440 and 540). **No snapshot was refused** between the deploy and the scan
    (`schema_drift` empty); the last processed hour was 2026-12-18 19:03 UTC. After the
    stopped replay: 111/auctions has 9 snapshots at version 3, all others are at 2.
  - **The rule now** (spec 01 section 4): one row per id. Copies that are identical or
    differ in `bid` only become one row with the higher bid (no number is computed
    from `bid`); the dropped rows are counted in `duplicate_ids`. Copies that differ in
    anything else (never seen) stay `schema_drift`. The same is done when a normalized
    file is read back (`run.read_norm`: recovery and replay), because the files written
    before keep both rows. `transition` still raises on a repeated id; nothing hands
    it one. Checked: the dev archive with three planted repeats (as on the VPS, one
    with a different bid) replays to exactly the figures of the clean archive.
  - **Left as it is:** under version 2 the five auctions were in the state twice, so
    their end was counted twice (one unit each); the replay corrects that. Their
    price rows keep one listing too many for that hour (`qty`, `n_auctions`) unless
    the replay runs with `--metrics`; five rows, each off by one listing.
  - **If a snapshot is ever refused as drift:** its raw body stays 3 days, it has no
    normalized file, and the backlog is not read behind a newer processed snapshot,
    so its hour can only come back by hand. A way to rebuild a refused hour from the
    raw body is a proposal for session 3 (area L).
  - **For the user on the VPS, after this pull request is merged:** the same three
    commands as in the note below (deploy, `fah replay --all`, the check file).
    Query 1 of the check file now reports the five snapshots; that is expected.
  - **Lesson for the next sessions of this phase:** a count of zero on the 12-hour
    sample is not a fact. Before a fix turns such an observation into a refusal, ask
    for the same count on the VPS.
- **2026-12-18, P15 session 1 continued (the fixes of areas A, B, C; B-9 and B-10
  measured): B-1 and B-9 coded, 32 more findings fixed, 3 in part; C-8 decided (90
  days, to build); the replay on the VPS is the user's next step.** Branch `claude/wonderful-galileo-0fgimr`, PR 47. The
  model was checked (Fable, also the three fixing subagents). Report:
  `docs/plan/review-P15.md` (a new plain-words summary at its top; the state of every
  finding in its tables; a new section "B-9 and B-10, measured"). No dependency added,
  no migration. `PIPELINE_VERSION` is **3**. Backend 664 tests (573 before), `ruff` and
  `mypy` clean; frontend lint, types, tests and build pass.
  - **The user confirmed `RAW_RETENTION_DAYS=30` on the VPS.** Replay deadline about
    2027-01-13 (was 2026-12-29). "Data collection" has the line.
  - **How the fixes were made.** Lifecycle, replay and X-1 by the session itself; the
    collector and worker, the metadata and the database findings by three subagents in
    git worktrees, each with its own test database, each fix with a test that failed
    first; their commits were cherry-picked and the diffs of poller, worker, parse,
    backup, rollup, migrate and `restore.sh` read before the merge.
  - **What changed that the code alone does not tell.**
    - Live processing never recomputes an old snapshot; only `fah replay` stamps
      version 3. Until the replay runs, stored flows are a mix: old rule up to the
      deploy, new rule after. The System page shows the count per version.
    - `fah replay` of a range is safe now (B-8): it reads the 30 hours before the range
      to seed the state and rewrites only snapshots that have a state before them (or
      the stream's first ever). The output names how many were "read for the state only".
    - A snapshot with a repeated auction id was refused as `schema_drift` (B-11);
      corrected after the deploy, see the note above: such an auction is kept once.
    - A stream whose recovery fails shows `recovery failed: ...` as its `poll` error on
      every cycle; new snapshots are still fetched and archived as raw JSON, and are
      processed in order once the damaged archive file is repaired or removed (A-3).
    - `FAH_HOUSES` is checked at start: a house without a row in `house` stops the
      worker with the reason (A-10). The `.env` on the VPS is unchanged and valid.
    - A failing rollup or maintenance no longer blocks the cycle (A-5). `job_failed`
      needs two failed runs, so a failing daily maintenance alerts on the second day.
    - Metadata: a Blizzard row is never replaced by Wowhead's (A-21); after a 403 or
      429 the Wowhead client pauses (10 minutes, or the time named, at most an hour).
      Worth a look in the worker log after the deploy: `vendor search ... capped`,
      `sell price block not understood`, `wowhead: HTTP ..., paused`. Icons stored
      `missing` before the fix stay so; to see them:
      `SELECT source, count(*) FROM item WHERE icon_status='missing' GROUP BY 1;` and,
      if many, `UPDATE item SET icon_status = NULL WHERE icon_status = 'missing';`
      (the icon step of the following runs then tries them again).
    - Restore (`docs/operations.md` section 4 is updated): the whole dump is read
      before anything is dropped; an older dump gets nothing after its last snapshot;
      hourly files older than the dump's oldest piece are skipped; `restore.sh live`
      always starts the services again and prints `restore FAILED` on a failure.
    - `fah export-dev` exports six named columns of `bonus_suffix` (no tooltip HTML).
  - **B-9: the user said yes in this session and it is in the code** (spec 04
    section 4 rule c with a worked example, three tests, the D2 counters
    `same_price_fills` and `newest_first_violations`, the glossary entry "Estimated
    sales", the what's-new entry). It shares `PIPELINE_VERSION` 3 with B-1, because no
    snapshot was ever stamped 3 before it: one `fah replay --all` covers both. Checked
    on the dev database with the final code: sold 3,730,672, ambiguous 583,922,
    cancelled 1,580,452, expired 3,204,703 units, the measured figures. After the
    replay, `fah diagnostics` should show `newest_first_violations` at or near 0 of
    `same_price_fills`; a clear share would contradict `FACTS.md` C4 (stop and ask).
  - **C-8: the user decided 90 days in this session; it is not built yet.** To build
    in session 3 (areas J and L read the code that uses these tables): the daily
    maintenance deletes `job_run`, `diagnostic` and `alert_event` rows older than 90
    days, keeping the two newest finished runs per job and the newest diagnostic per
    (name, house). First check every reader of `alert_event` (rule cooldowns, the
    unique key of briefing and digest, the Alerts page) for a look back beyond 90
    days. A migration adds the index
    `alert_event (rule_id, fired_at DESC) WHERE rule_id IS NOT NULL`. Spec 02
    section 7 has the decision in its table row; spec 10 section 5 gets the step; a
    what's-new line and the Alerts help article say that the history goes back 90
    days. The collector started on 2026-12-15, so no row is that old before
    2027-03-15.
  - **For the user on the VPS, after the pull request is merged, in this order:**
    1. `cd /opt/fah && git pull && docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build`
    2. `docker compose -f deploy/docker-compose.yml exec worker fah replay --all`
       (about 0.6 s per snapshot: 5 to 10 minutes for the days held; the collector
       keeps fetching meanwhile and processes those snapshots afterwards; safe to
       interrupt and run again). The next hourly run rolls the replayed days up.
    3. `docker compose -f deploy/docker-compose.yml exec -T db psql -U fah -d fah < scripts/p15-checks.sql`
       and paste the output into the next session. It holds the two checks of session 1
       (duplicate ids, the Wowhead recipe price) and four new ones (snapshots per
       pipeline version, row-count ratios for A-12, lone-listing sales for B-10).
    If the worker was ever down for more than a day since 2026-12-15, also once:
    `docker compose -f deploy/docker-compose.yml exec worker fah rollup --from 2026-12-15`.
  - **Resume (steps 2 and 3 done by session 2; step 4 is in session 2's Resume note
    above).** Left, in this order:
    1. (Answered in this session: B-9 yes and coded, C-8 90 days and to build.)
    2. Read the pasted output of `scripts/p15-checks.sql`. Query 1 must return no row.
       A row of query 2 is an item stored with the crafted item's sell price before
       the fix: `UPDATE item SET fetched_at = now() - interval '31 days' WHERE item_id
       IN (...)` makes the next metadata run fetch it again (the queue takes
       `fetched_at` older than 30 days; NULL would not match). Query 3: every snapshot
       at version 3 after the replay. Query 4 gives the threshold for A-12 (dev
       dataset: smallest ratio 0.947). Queries 5 and 6 are the VPS figures for B-10.
    3. **Session 2: areas D, E, F** (costs, statistics, strategies). It takes X-2, X-5,
       B-3, A-13 and the B-10 rule: first read what one dear lone-listing "sale" does
       in the statistics and the strategies, then propose (candidate: a lone listing
       followed in the same snapshot by a new listing of the item at or below its
       price was re-posted, not sold; dev dataset: 38 of 103 listings, 57% of their
       gold). A rule change means `PIPELINE_VERSION` 4 and one more replay.
    4. **Session 3: areas G to L**, with X-3, X-4, the test gaps (area K) and what the
       report marks as a proposal: C-6 (corrected design in the report's table), C-8's
       migration, C-11's create half (migration), the rest of A-3, A-9, A-14, the
       A-28 lock, `collector_stale` global or per stream (spec 01 against spec 10),
       the heartbeat check `-mmin`, a limit on the recovery backlog per cycle,
       `_SIZED_TABLES`, the retention cutoff after a long outage, the house predicate
       of the rollup's delete, `fah restore` printing its new counters, the fixed
       scratch database name in `test_backup.py`, and X-1's check of `update_trade`,
       craft logging and CSV import.
- **2026-12-18, P15 session 1 (review of areas A, B, C): read and reported; five defects
  fixed; three answers needed from the user.** Branch `claude/dreamy-johnson-zzieum`. The
  model was checked (Fable, also every reviewing subagent). Report:
  `docs/plan/review-P15.md` (plain-words summary at its top; every finding with file,
  line, input and proposed fix). No dependency added, no migration, no user-visible
  change, `PIPELINE_VERSION` still 2.
  - **Fixed, each with a test that failed before** (`tests/test_review_p15.py`,
    `tests/test_rollup.py`): A-1 a snapshot whose rows all lose their price is schema
    drift (spec 01 section 4); A-2 `merge_rows` with an empty flows frame; B-7 the hourly
    rollup also covers every day that had a snapshot processed since its own last
    successful run (spec 03 section 6); C-1 `sku_latest` refresh with a sku in both
    streams of a house; C-2 hourly retention stops at the first piece it may not drop
    (spec 03 section 6). Spec lines corrected: spec 01 retries and the archive's default
    retention, spec 02 "week pieces".
  - **The user's answers (2026-12-18, same session):**
    1. **B-1: yes.** The `expirable` rule of spec 04 section 4 changes from
       `not (exp_lo > ts1 + EPS)` to `exp_lo <= ts1 - EPS`. Not yet coded: the
       continuation session measures B-9 (rule c ignores "newest listing sells first at
       equal price") and B-10 (a lone listing guards itself against the price rule)
       first, asks about those two, then changes spec 04 (the example "Bounds [15:00,
       16:00], gone at 15:00" becomes "not expirable"; both examples become tests, B-6),
       bumps `PIPELINE_VERSION` to 3 and gives the user `fah replay --all`. Dev dataset:
       units sold 2,511,361 → 3,886,168, ambiguous 2,575,308 → 1,200,501.
    2. **`RAW_RETENTION_DAYS`: the user asked whether to go back from 14; answer: yes,
       30, and the command was given** (`sed` on `deploy/.env`, then `docker compose ...
       up -d`). **Confirmed as run (continuation, 2026-12-18).** Reasons:
       spec 11 section 1 takes the backtest's books from this archive and P16 wants 21
       days on 2027-01-05, which 14 cannot give; the first day is deleted on
       **2026-12-30**; a replay after that no longer reaches the first days and blanks
       one hour of flows per stream at its start (B-8). Cost 1.25 GB (projection of
       option A: 69% of the disk at 3 months, 85% at 12 instead of 67% and 83%). It can
       go back to 14 after P16.
    3. **The P04 gate (B-2): PASS** on 2.96 days of VPS data, numbers under
       "Assumptions and diagnostics"; `FACTS.md` bucket meaning is now MEASURED. Read
       from the same output: (a) the ambiguous share is 29% to 60% of vanished quantity
       after three days; the P04 note expected it to fall once tracked auctions replace
       censored ones, and B-1 is why it did not; (b) the Wednesday maintenance gap was
       178.8 minutes, so flows were computed across it, 1.2 minutes under the
       180-minute limit (B-3); (c) `bounds_reset` 0.06% to 0.29% of new auctions, to
       look at. The lifetime histogram cannot show B-1 directly: hours are floored and
       the snapshot minute drifts, so "0 hours" mixes auctions seen once with auctions
       seen twice (B-4).
  - **Three checks on the VPS** (read-only; each should print 0 or no row). Run with
    `docker compose -f deploy/docker-compose.yml exec db psql -U fah -d fah -c "<query>"`:
    - B-11, a duplicated auction id was ever seen:
      `SELECT count(*) FROM diagnostic WHERE name = 'normalize_counters' AND (result->>'duplicate_ids')::int > 0`
    - B-8, a replay ever started in the middle of the history:
      `SELECT count(*) FROM snapshot WHERE lifecycle->>'state' = 'replay' AND lifecycle->>'mode' = 'first' AND prev_ts IS NOT NULL`
    - A-20, a Wowhead recipe item took the crafted item's sell price:
      `SELECT item_id, name, vendor_sell FROM item WHERE source = 'wowhead' AND tooltip LIKE '%/forever/item=%' AND position('whtt-sellprice' in tooltip) > position('/forever/item=' in tooltip)`
    If the worker was ever down for more than a day since 2026-12-15, also run
    `docker compose -f deploy/docker-compose.yml exec worker fah rollup --from 2026-12-15`
    once (B-7 left such days partial before this fix; the command is idempotent).
  - **Resume of session 1 (superseded by the continuation note above; kept for the
    record).** Done: areas A, B, C read and reported; the five fixes above. Left, in
    this order:
    1. Measure B-9 and B-10 on the dev dataset (how many units each moves) and put those
       two to the user with the numbers; B-1 is agreed. Then change spec 04 (examples
       become tests, B-6), bump `PIPELINE_VERSION`, give the replay command. **Replay by
       2026-12-29 unless the retention was raised.** Fix B-8 before any replay that is
       not `--all` on a complete archive.
    2. Fix with a failing test first, by date: **A-21** (a Blizzard 404 at the 30-day
       refresh overwrites a Blizzard item with Wowhead's; first wave about 2027-01-14),
       **X-1** (one user's logged buy hides an opportunity from all users), A-22 (one bad
       metadata response stops the whole job), A-3 (a failing recovery blocks a stream's
       fetch), A-5 and A-6 (worker loop), B-11 (duplicate ids), **C-4** and C-3, C-5, C-9
       (restore; C-4 before 2027-03-12), C-6 with C-7, C-8 (needs a retention figure
       from the user), then the rest of the report's "recorded" rows (A-4, A-7, A-8,
       A-10, A-11, A-23 to A-33, B-12, B-13, C-10, C-11).
    3. Proposals that are new behaviour, to put to the user: A-12 (a floor on the row
       count against the previous snapshot), C-8 (retention of `job_run`, `diagnostic`,
       `alert_event`).
    4. The "to check" items and the spec corrections listed per area in the report.
    5. Session 2: areas D, E, F (takes X-2, X-5, B-3, B-10's downstream use, A-13).
       Session 3: areas G to L (takes X-1 if not yet fixed, X-3, X-4, the test gaps
       listed under A and B for area K).
  - **For the next session.** The reviewers' reproduction scripts lived in the session's
    scratch directory and are gone; the report gives the input of each finding. After a
    container restart the local database is down: `scripts/dev-db.sh`, and
    `scripts/seed-dev.sh` for the dev dataset (`fah`), tests use `fah_test`. No test
    pins the direction of `EPS` (B-6): with the rule flipped the whole suite passes.
    Full suite at the end: 573 passed; `ruff`, `ruff format --check`, `mypy` clean.
- **2026-12-18, P14 session 4 (the other pages, phones): tasks 10, 11 and 12 done.** Branch
  `claude/ecstatic-ramanujan-kbuhvd`. No dependency added, no backend change, no formula,
  rounding or sufficiency rule changed. The session 3 Resume note is done.
  - **Built.** Task 10: `CardTitle` takes `info` and `infoTo` (the "i" beside a title);
    the grey paragraphs of Crafting, Recipe, Inventory, Alerts, Settings, System, Users,
    Help and the readiness card moved into it, a sentence that reports a value or a state
    stayed visible. Crafting's table is in a card. `SectionBar` on Inventory and Recipe.
    Login and the setup wizard needed no change (their texts are instructions). Task 11:
    `Table` has `cards` (`table.cards` in `index.css`), `TableCell` has `label`, `wide`,
    `lead`; every `DataTable` is a card list under 761 px with a sort select, column meta
    `wide`, `lead`, `desktopOnly`; a hand-written `<Table cards>` labels its cells from its
    column heads by itself. `components/FilterSheet.tsx` on Market, Flips and Crafting.
    `lib/phone.ts` (`PHONE`, `usePhone`) replaces the three 640 px constants. Task 12:
    `frontend/e2e/phone.cjs` (22 checks, seed `tests.seed_alerts`), 38 after screenshots,
    spec 09 section 2a rewritten as built, a "what's new" entry, a note in six help articles.
  - **Final measurement** (dev dataset, built app, `RUNS=7 node frontend/e2e/measure.cjs`,
    1440): JavaScript 982.7 kB (294.6 gzip), ECharts 1,117.1 kB (370.6 gzip) still in its own
    lazy chunk, CSS 50.5 kB (10.5 gzip), two font files 52.5 kB; Dashboard first paint
    144 ms, largest paint 332 ms, network idle 302 ms, 20 requests, 731 KiB. Before the
    redesign: 889.2 kB (267.4), CSS 33.1 kB (7.2), 116 ms, 232 ms, 247 ms, 15 requests,
    643 KiB. So the redesign costs 93 kB of JavaScript (27 gzip), 17 kB of CSS, the fonts and
    about 100 ms to the largest paint on this machine (timings vary a few tens of ms
    between runs; the Dashboard also draws more than before).
  - **Page checks.** Pass: alerts, ledger, crafting, flips, users, onboarding, market,
    shell, phone. `flips.cjs` changed for structure (the explain link is inside the "i"
    beside the eyebrow). **`analytics.cjs` fails on its seed, not on the page:** it expects
    sku 3 of `tests.seed_screens` ("not enough history") to have no z, but the seed run at
    about 10:30 UTC gave it one (z -1.03, a fair value). The item has 48 hourly points
    ending now, which touch three realm days at that hour; whether that should count as
    three covered days is a question about the seed or about the covered-day rule. Not
    changed here (no page code is involved); the review phase should decide. The other five
    checks of that file pass. **Settled in P15 session 4:** the seed gives the item 45
    hourly points; the rule is as spec 03 says (12 priced snapshots make a covered day).
  - **Things the next session must know.**
    - To add a table: `DataTable` is a phone card list by itself; give a long text column
      `meta: { wide: true }`, and `meta: { lead: true }` to the name column when it is not
      the first. A hand-written table takes `<Table cards>`, or stays a table when it has
      three narrow columns.
    - Filters go inside `<FilterSheet active={count}>`; it renders its children once
      (inline on a desktop, in a dialog on a phone), so ids stay unique.
    - An explanation goes into `CardTitle info`, not under the title.
    - All three "what's new" entries of the redesign carry 2026-12-18, so nobody who opened
      the first one today gets a new dot.
    - `Market.tsx`, `Flips.tsx`, `Crafting.tsx` and `DataTable.tsx` show a few lines
      re-wrapped in this session's diff (a formatter was run by mistake and its changes
      taken back by a merge; what is left is line breaks only).
  - **Known and left.** Inventory's positions table still scrolls inside its card at 1440
    (the advice column is wide; the "Sold" button is at the end of the scroll). The Net
    worth chart's legend overlaps its axis name "gold". The time zone select still has
    about 400 options without a search. Phone cards of the Users table stack its three
    buttons.
  - **Screenshots.** `docs/plan/screens/P14/after/` (19 pages, login included, at 1440 and 390; seed
    `tests.seed_alerts`; compare with `before/`). The user looks at them before P15 (phase
    rule).
  - **Deploy.** No migration, no new setting: the standard update command of "How to run".

- **2026-12-18, P14 session 3 (pages): tasks 7, 8 and 9 done.** Branch `claude/p14-pages`.
  No dependency added, no formula or rounding changed. Backend changes are the two the
  phase names: `GET /api/sparks` and the `views` setting (spec 09 section 1 has both).
  - **Built.** Dashboard as "Today's plan" (`components/DailyPlan.tsx`, `pages/Dashboard.tsx`):
    hero figures, action rows with tick boxes, profit, alerts, a system strip. Item page
    (`pages/Item.tsx`, new `pages/ItemChart.tsx` with `historyOption(points, res, marks)`
    and `PriceChart`): header, price chart with fair value, buy limit, list price, average
    cost, own trades and the last price, a section bar, plan cards, the other cards
    restyled. Market and Flips: `Sparkline` and `SparkCell` (`useSparks`, one request per
    house for the rows on screen), `SavedViews` (`lib/views.ts`), the best plan above the
    Flips table. `DataTable` takes `hidden` and `onHiddenChange` when the page keeps the
    column visibility (saved views need it).
  - **Things the next session must know.**
    - Ticks on the Dashboard live in the browser (`localStorage` key `fah.done.v1`, per
      user and realm day, `lib/done.ts`), not on the server: a tick is set when the trade
      form it opened is saved. Nothing in the spec asked for server storage.
    - A row's 7-day line shows a dash when its prices cover under a day of the week
      (`tooThin` in `lib/spark.ts`); the dev dataset (two hours of data) therefore shows
      dashes everywhere on Market. `seed_screens` and the seeds built on it show lines.
    - `Chart` drew its first frame from the option of its first render: data that arrived
      while echarts was still loading was lost until the next change. Fixed (the first
      draw takes the newest option); it showed as missing own-trade marks.
    - Table cells have 8 px side padding (was 10) so Market and Flips fit 1440 without
      scrolling inside their card. With gold in the thousands a table can still scroll
      inside its card; phones always do until task 11 turns tables into card lists.
    - Both "what's new" entries of the redesign carry the date 2026-12-18, so a user who
      opened the first one today gets no new dot for the second.
    - Page checks changed for structure only: `flips.cjs`, `crafting.cjs`, `ledger.cjs`,
      `users.cjs` (plan rows are `[data-testid=action-row]` inside `plan-buys`,
      `plan-crafts`, `plan-sells`; the budget is `plan-budget`; the break-even sentence is
      in the order book's "i"), `market.cjs` (item search through the top bar; houses by
      test id; two new checks: one `/api/sparks` request per page, and saved views save,
      apply, delete). All nine checks pass on their seeds (alerts, flips, crafting, ledger,
      users, onboarding, analytics, market, shell; `measure.cjs` is for session 4).
  - **Screenshots.** `docs/plan/screens/P14/pages/` (Dashboard, an open plan row, Item
    with a plan and position, Item with a weekly cycle, Item with little history, Market,
    the views menu, Flips; 1440 and 390; seed `tests.seed_alerts`). In full-page phone
    shots the fixed tab bar is drawn mid-page; on a real phone it sits at the bottom.
  - **Deploy mistake, 2026-12-18.** PR 43 and the session's summary gave the update
    command with the main compose file only; the user ran it and the public address
    refused connections until `up` was run again with both files. No data was touched.
    "How to run" now states the command; older hand-off notes that say "standard update"
    with one file predate the public domain.
  - **Resume: "Continue phase P14" = session 4.** Tasks left: **10** Crafting, Recipe,
    Inventory, Alerts, Settings, Help, Login, wizard, admin pages in the new system (they
    already use the new tokens and components; what is left is layout: page heads, cards
    around tables, chips, info popovers instead of paragraphs); **11** phone layout
    (tables to card lists under 761 px, filters in a sheet; Market, Flips, the Item page's
    order book, houses and statistics tables scroll inside their card today); **12**
    after screenshots of every page in `docs/plan/screens/P14/after/`, spec 09 section 2a
    checked against the build, the final measurement (`node frontend/e2e/measure.cjs`,
    compare with the session 2 numbers above). The user looks at
    `docs/plan/screens/P14/pages/` first (phase rule).

- **2026-12-18, P14 session 2 (foundation): tasks 3 to 6 done.** Branch
  `claude/p14-foundation`. No dependency was added (select, popover, dialog and tabs come
  from the `radix-ui` package that was already there; the search is our own component), so
  decision 4 needed no question. No number, formula or API changed; no backend change.
  - **Measurements before the redesign** (the phase file's rule; dev dataset, built app,
    `node frontend/e2e/measure.cjs`, median of 7 cold loads at 1440): JavaScript 889.2 kB
    (267.4 gzip) plus ECharts 1,117.1 kB (370.6 gzip) in its own lazy chunk, CSS 33.1 kB
    (7.2 gzip); Dashboard first paint 116 ms, largest paint 232 ms, network idle 247 ms,
    15 requests, 643 KiB transferred. **After session 2:** JavaScript 943.3 kB (284.5),
    ECharts unchanged, CSS 44.4 kB (9.5), two font files 52.5 kB; first paint 116 ms,
    largest paint 252 ms, network idle 239 ms, 18 requests, 717 KiB. Session 4 measures
    again.
  - **Task 3.** `frontend/src/index.css` holds the tokens of spec 09 section 2a, the type
    scale, radius, keyframes and the Geist faces (`src/assets/fonts/`, with the licence
    note; the other candidate fonts are deleted from `docs/plan/design/`). Every colour
    class was renamed to its token (`text-muted-foreground` to `text-muted`,
    `text-destructive` to `text-neg`, `text-ok` to `text-pos`, `bg-card` to `bg-surface`,
    `bg-primary` to `bg-accent`, and so on); the old names no longer exist, so a class
    copied from an older branch renders without colour. Restyled: button, card, table,
    input, badge (plus `Chip`), skeleton, `DataTable` (no frame; the column chooser is a
    popover), gold amount, item link (`size="lg"` is the 38 px tile), snapshot age,
    confidence meter (bars and the percentage; the words low, medium, high are gone),
    "est." and "not enough history". New in `src/components/ui/`: `select.tsx`,
    `popover.tsx` (`InfoPopover`), `dialog.tsx`, `tabs.tsx` (`Segmented`), `Checkbox` and
    `Textarea` in `input.tsx`. All 63 native selects and all tick boxes now use them; the
    trade, alert, wallet and import dialogs use `Dialog` through the old `Modal` name.
  - **Task 4.** `Layout.tsx`: the 232 px navigation with an Admin heading and the account
    card, the top bar with the search button and `DataAge`, the phone tab bar with "More"
    (a sheet), `PageHeader` (`eyebrow` is new) and `SectionBar` (not used by a page yet).
    `CommandPalette.tsx` is the Ctrl+K search. `src/lib/live.ts` polls the health and
    refetches the open page when a snapshot has been processed.
  - **Task 5.** `Chart.tsx` builds the theme from the tokens; chart options name colours
    with `tok()` and `areaFade()` from `src/lib/theme.ts`. `zoom` is a prop (wheel and
    drag on the x axis), not yet set by a page. The hard-coded colours of the Item,
    analytics, Recipe and Inventory charts became tokens; their layout is untouched.
  - **Task 6.** `src/lib/motion.ts` and `src/components/Motion.tsx` (`Tick`, `useFlash`,
    `Rise`, `withViewTransition`, `useReducedMotion`); the switch is one rule in
    `index.css` plus `reducedMotion()`. No page uses `Tick` or `useFlash` yet.
  - **Checks.** `src/lib/no-hard-colours.test.ts` is the acceptance criterion's test.
    New page check `frontend/e2e/shell.cjs` (9 checks, dev dataset). The eight older page
    checks pass on their seeds; they changed only where the structure did:
    `selectOption` and reading a select's value go through `frontend/e2e/helpers.cjs`
    (a select is a button with a list now), and `getByLabel('Page')` became exact (the
    search button's label also holds "pages"). 83 unit tests, lint, types and build pass.
  - **Screenshots.** `docs/plan/screens/P14/before/` (every page at 1440 and 390, taken
    before any change; the Recipe page is missing because the dev dataset has no
    recipes: session 3 takes it from `tests.seed_crafting` on `main`'s look if wanted)
    and `docs/plan/screens/P14/foundation/` (after this session). In full-page phone
    screenshots the fixed tab bar is drawn once, mid-page; that is the screenshot, not
    the page.
  - **Known and left for sessions 3 and 4:** the pages keep their old layouts in the new
    skin (grey paragraphs under titles, tables at phone width, the Item chart's bars);
    the Item header's facts overlap at 1440 when two "not enough history" pills sit side
    by side; the Dashboard's banner and health cards are unstyled leftovers. The time
    zone select lists about 400 options without type-ahead search beyond the first
    letters (the list component's own); a searchable one is worth it in session 4.
  - **How a later phase adds a page in this design:** `PageHeader`, then `Card`s on the
    `bg` page; numbers with `GoldAmount`, `ChangePct`, `Tick`; explanations in
    `InfoPopover`, never a paragraph under a title; `Chip` for strategy, tier, z and
    regime, `Badge` for states; controls from `components/ui/`; charts through `Chart`
    with `tok()` colours; `/dev/components` shows every piece.
  - **Resume (done by session 3 for tasks 7 to 9):** "Continue phase P14" = session 3 (pages). Tasks left: **7** Dashboard as
    "what to do today", **8** Item page, **9** Market and Flips (the 7-day line endpoint
    and saved views are the only backend work of the phase), **10** the other pages,
    **11** phone layout, **12** checks, after screenshots, spec, the final measurement.
    The user looks at `docs/plan/screens/P14/foundation/` first (phase rule).

- **2026-12-18, P14 session 1 (direction): tasks 1 and 2 done.** Branch
  `claude/vigilant-hopper-hy3p0z`. The user chose **modern fintech**; spec 09 has the design
  system as section 2a (tokens, type, spacing, components, shell, charts, motion,
  breakpoints), taken from `docs/plan/design/fintech/style.css`.
  - `docs/plan/design/`: three static mockups (`terminal/`, `fintech/`, `warcraft/`), each
    with `dashboard.html`, `item.html` and `style.css`, screenshots at 1440 and 390 in
    `shots/` (plus `compare-desktop.png` and `compare-phone.png`), `README.md`. Shared:
    `shared/mock.js` (dev-dataset numbers, stand-in item names, SVG chart drawing),
    `shared/base.css`, `shared/shoot.cjs` (screenshots; fails on sideways scroll at 390).
    Nothing under `frontend/` changed; no test, check or build is affected.
  - Fonts in `docs/plan/design/fonts/` (320 KB, all OFL 1.1, from `@fontsource`): Geist,
    Geist Mono, IBM Plex Sans and Mono, Cinzel, Alegreya Sans, JetBrains Mono (unused).
    **Session 2 moves only the chosen direction's files to `frontend/` and deletes the
    rest.** Alegreya Sans's latin subset has old-style figures only: the Warcraft mockup
    sets digits in Geist through a `unicode-range` face.
  - The mockups' charts are SVG; the app keeps ECharts (every mark has an ECharts
    equivalent, listed in the README). Item icons are placeholder tiles.
  - **Next: "Continue phase P14" = session 2 (foundation, tasks 3 to 6).** It starts with
    the measurement the phase file asks for (built JavaScript and CSS size, the Dashboard's
    load on the dev dataset) and asks before adding any dependency (decision 4). Fonts to
    move: `geist-latin-wght-normal.woff2` and `geist-mono-latin-wght-normal.woff2`; delete
    the other font files then. `faint` text is under 4.5 to 1 on `surface-2` and
    `surface-3` (spec 2a restricts it). The mockup's phone tab bar and its
    `navigator.webdriver` branch are mockup-only. The user has not yet looked at the phone
    screenshots one by one; the phone layout of spec 2a follows the fintech mockup.

- **2026-12-17, P13 second session (tasks 4 to 8).** Branch `claude/magical-hopper-xe547k`,
  built on the first session's branch (`claude/sharp-turing-38f4ok`, no PR), so it holds
  both. The first session's Resume note is done.
  - **Capacity (task 4):** the user's per-table sizes (22:00 UTC 2026-12-17):
    `sku_hour_202612` 757 MB for 4,145,313 rows (183 bytes a row with indexes, about 13 MB
    an hour), `sku_day` 106 MB for 325,406 rows, `sku_stats` 91 MB, `book_level` 50 MB,
    `item` 50 MB, `sku_latest` 31 MB, `craft_calc` 13 MB, `sku` 10 MB: the 169 MB outside
    `sku_hour` and `sku_day` is real tables rewritten in place, not bloat. `sku_hour` is
    now in **week pieces** (migration 0016; December keeps its monthly partition, the
    empty January one is dropped), `sku_day` goes to per-day backup files, and the
    retention is 70 / 14 (User answers). Projection in "Data collection". Retention test
    on a scratch database: `test_rollup.py::test_retention_job_on_week_pieces` (the
    daily job drops the week pieces wholly older than 30 days, keeps less than a week
    more, keeps every `sku_day` row, prunes the normalized archive). The proof on the
    VPS needs data older than 70 days: P17 (first drop about 2027-03-12, when the
    December partition ends 70 days back). Memory: the worker's `memory.peak` was 1,016 MB
    (limit raised to 1,500 MB in session 1); **P17: read `memory.peak` after the Monday
    2026-12-21 full recompute and a week of `docker stats`.**
  - **Performance (task 5):** autovacuum keeps up: `n_dead_tup` 0 on `sku_hour_202612`,
    `sku_day`, `sku_stats`, `book_level`, `sku_latest`; `opportunity` (41 live, 40 dead)
    is under autovacuum's threshold. The api now keeps response times per route (last
    500 calls, p50, p95, max) and `/api/system` reports them and the 7-day job durations
    (System page, Performance card). **The five slowest endpoints and three slowest jobs
    are read from that card a day after the deploy** (user, see the PR); nothing was over
    target in the session (dev dataset). P17 repeats it with the backtest.
  - **Security (task 6):** `/security-review` ran as a repository-wide review (subagent).
    Fixed: request body limits (Caddy 16 KB on `/api/login`, 6 MB on `/api/*`, the api
    refuses a `Content-Length` over 6 MB: an anonymous huge login body could OOM-kill the
    api and so clear every lockout); login looks up ASCII names only (Unicode look-alikes
    had their own lockout key); problem reports keep only same-site page paths; one
    Discord test message a minute per user; a trade naming another user's craft
    opportunity gets no advice from it; Caddy mounts `data/icons` only (not `backups/`);
    a root `.dockerignore`. Audits: `npm audit` 0; `pip-audit`: **orjson 3.13.0 (newest)
    has PYSEC-2026-4403 to -4406, no fixed release**: request bodies are now parsed by
    the standard library, API responses use `OPT_INDENT_2` (the overflows are in the
    compact format only); the worker still parses Blizzard and Wowhead bodies with
    orjson (trusted sources, no user input). **Upgrade orjson when a fix ships** (P17
    checks). Accepted and recorded: anyone can lock an account for up to 24 h (restart
    the api to clear); `/api/password` does not count wrong current passwords (a stolen
    cookie is needed first); a cookie stays valid 30 days after logout (stateless
    sessions); `/api/health` is public. Two-factor and the login limit: decided in
    session 1 (User answers).

    | Spec 10 section 8 item | Evidence |
    |---|---|
    | No secret in the repository | `git grep` clean; `.gitignore` has `.env`, `.env.*`, `data/` |
    | No secret in images | Dockerfiles copy only `backend/pyproject.toml`, `uv.lock`, `backend/src`, `frontend/`, the Caddyfile; `.dockerignore` added. **VPS:** `docker history` (operations.md section 9) |
    | No secret in logs | `Secret` masks its value (`config.py`), webhook paths redacted (`alerts/channels.py`), httpx at WARNING. **VPS:** grep of 24 h of logs |
    | `.env` mode 600 | `bootstrap.sh` creates it 600. **VPS:** `stat` |
    | Cookie flags, argon2, CSRF and origin check, rate limits per user | `test_login_paths` (HttpOnly, Secure, SameSite=Lax), `auth.py`, `app.py` csrf middleware, `routes.py` rate limits; tests pass |
    | Login limit | escalating lockout (`auth.LOCKOUT_STEPS`) + Caddy 10 a minute per address + body limits |
    | Forced password change holds through the API | `require_session` refuses every path but the password ones (`test_onboarding.py`); P12 page check |
    | No port open but 80 and 443 (public mode), nothing else on a public address | compose: only Caddy publishes. **VPS:** `ufw status`, `ss -tlnp` |
    | SSH by key only, Tailscale key expiry off | **found password login on**, switched off 2026-12-17 (user): `PasswordAuthentication no`, `PermitRootLogin prohibit-password`; key login works, a password-only login is refused; key expiry off (user) |
    | Dependencies pinned, audits clean or explained | `uv.lock`, `package-lock.json`; images pinned (task 7); orjson explained above |
    | Outbound hosts | code: Blizzard, Wowhead, Discord, GitHub (dev data); **VPS:** not measured (no egress filter) |

  - **Upgrades (task 7):** images pinned: `postgres:17.12-trixie` (same digest as
    `postgres:17` on 2026-12-17, so the VPS's glibc collation is unchanged; the user checks
    `SELECT version()`), `python:3.13.18-slim-trixie`; CI uses the same PostgreSQL. The
    migration test is `deploy/restore.sh test` before `up` (operations.md section 2);
    the PostgreSQL minor and major procedures are in operations.md section 7.
  - **Documentation (task 8):** `docs/operations.md` (update, backups and the off-site
    pull with a read-only `rrsync` account, restore, common failures, secret rotation,
    upgrades, the build-cache cap for an existing `daemon.json`, security re-checks).
  - Small changes: `fah restore --hourly-dir` is now `--backups-dir` (holds `hourly/` and
    `daily/`); help values `route_times_keep`, `lockout_steps`; the admin help article
    and what's new updated. Tests: 560 backend, 73 frontend; ruff, mypy, eslint, tsc
    clean. No page check run (one new card on the System page).
  - **Deployed 2026-12-17 about 23:30 UTC. VPS restore test passed** (user, `bash
    deploy/restore.sh test` on backup `fah-20261217T234053Z`): every count matches
    (`snapshot` 342, `sku_hour` 4,227,666, `sku_day` 326,953, `item` 9,949, `sku` 55,272,
    `app_user` 3, `schema_migrations` 16, ...), 3 hourly and 4 daily files loaded, 51 s,
    no migration pending. The deploy's first build failed with `CACHED ERROR` on Caddy's
    `COPY --from=caddy` (a cached layer gone after the Docker restart with the new cap);
    `$DC build --no-cache caddy` was the suggested fix. **If it recurs on later updates,
    raise the cap to 2 or 3 GB** (the Go builder stage is close to 1 GB).
    Measured backup sizes: dump **16.8 MB** (without `sku_hour` and `sku_day`); day files
    about **12.5 bytes a row** (half the dev estimate), so about 20 MB of hourly files a
    day (1.6 GB at 78 days, not 3.4) and the projection is about 2 GB better than in
    "Data collection". `sku_day`: 101,140 rows for 12-15 (partial), 112,964 for 12-16,
    112,849 for 12-17, so about 113,000 a day.
  - **VPS security evidence (user, 2026-12-17 evening):** `ufw` default deny, allowed in
    only on `tailscale0` and 80,443/tcp (v4 and v6); `ss -tlnp` on public addresses:
    docker-proxy 80 and 443 (Caddy), `sshd` 22 on `0.0.0.0` and `[::]` (dropped by `ufw`
    except on `tailscale0`), tailscaled on its own addresses only; `deploy/.env` `600
    root`; 0 secret-looking lines in 24 h of logs and in `docker history` of
    `fah-backend` and `fah-caddy`; `.env` has 70 and 14; `daemon.json` has the 1 GB cap;
    `PostgreSQL 17.12 (Debian 17.12-1.pgdg13+1)`. **Open: SSH had
    `PasswordAuthentication yes` and `PermitRootLogin yes`** (nothing ever turned them
    off; `bootstrap.sh` does not touch `sshd_config`). Reachable only over Tailscale, but
    the checklist says keys only. **Fixed the same evening** (user): the user's existing
    key added to root's `authorized_keys`, then `PasswordAuthentication no` and
    `PermitRootLogin prohibit-password`; a key login works and a password-only login is
    refused. Tailscale key expiry is off for the server. **The security checklist is
    complete.**
  - **Still waiting for the user:** the Performance card a day after the deploy (the five
    slowest routes and three slowest jobs); P17 reads it if it does not come before.
  - **P17 list from P13:** `sku_day` thinning or a bigger disk; the retention proof on
    the VPS (after about 2027-03-12); worker memory after the Monday recompute; orjson
    upgrade; a page check of the System page's Performance card (P14 restyles it).

- **2026-12-17, P13 first session.** Branch `claude/sharp-turing-38f4ok` (pushed, no PR
  yet: the PR goes up at the end of the phase).
  - **Resume (done by the second session):** Done: **1** backups
    (code, tests, a restore checked in the session; the VPS restore and the off-site
    pull are left, see below), **2** failure drills, **3** schema drift drill, the
    lockout part of **6**, and the build-cache cap of **4** in `bootstrap.sh`. Left:
    **4** capacity (the projection needs the VPS sizes, asked of the user in the
    session; add the backup files to it; decide the partition question below; the
    retention test on a scratch database: partition drop and archive pruning), **5**
    performance (the five slowest endpoints need a measurement: the api logs none
    today, consider timing per route in memory shown on `/api/system`; jobs from
    `job_run`; autovacuum from `pg_stat_user_tables` on `sku_hour` partitions and
    `opportunity`), the rest of **6** (`/security-review` on the repository, `uv` and
    `npm` audits, the spec 10 section 8 checklist item by item with VPS evidence:
    `docker history`, logs, `.env` mode, `ufw status`, `ss -tlnp`, SSH by key, the
    forced password change through the API), **7** (pin image versions: `postgres:17`
    to a minor tag, Caddy, Node, uv already pinned, Python now `3.13-slim-trixie`; the
    upgrade procedure; `deploy/restore.sh test` already applies pending migrations to a
    copy, which is the migration test; a PostgreSQL major-upgrade note: the backend
    image's `postgresql-client-17` must move with the server), **8**
    `docs/operations.md` (also the off-site pull: an `rsync -a` of `/opt/fah/data/backups/`
    from the user's computer over Tailscale on a schedule, Windows or Linux, plus a copy
    of `deploy/.env` kept apart; the build-cache cap for an existing `daemon.json`), then
    the what's new entry (a short one: backups, the stricter lockout), STATUS, the PR
    with the deploy commands.
  - **Backups (task 1):** spec 10 section 4 "As built". Measured on the dev dataset
    (14,197 `sku_hour` rows, 2,387 `sku_day`): dump 273 KB, hourly files about 23.5 bytes
    per `sku_hour` row, so the VPS (about 65,000 to 70,000 rows an hour) makes about 38 MB
    of hourly files a day and up to about 3.5 GB at 60 days of retention plus a month.
    The dump grows with `sku_day` (about 65,000 rows a day, kept forever): estimate it
    from the first VPS dump and project 11 copies; if it gets large (over about 300 MB),
    move `sku_day` into monthly files like `sku_hour` (left open). A backup run takes
    about 0.3 s on the dev dataset; time it on the VPS (`job_run` detail).
  - **Deviation:** the dump leaves out all `sku_hour` rows and writes them as per-day
    files, where spec 10 section 4 said "except the oldest `sku_hour` partitions already
    rolled up". Reason: a daily dump of the current month's partition would be up to
    about 9 GB in the database and about 1 GB per copy, eleven copies, and an off-site
    pull would copy it again every day; the per-day files are written once.
  - **Failure drills (task 2), all passed** (`tests/test_drills.py`, 16 tests, and
    `tests/drill_kill.py` with real SIGKILLs at 15 moments):

    | Drill | Result |
    |---|---|
    | database connection killed during the pipeline's write | transaction lost, next cycle (fresh connection) recovers from the archive; the stuck `running` job rows are now marked failed after 2 h (`jobs.close_abandoned`, at worker start and in maintenance) |
    | api pool after a database restart | **fixed**: the pool now checks a connection before use (`check_connection`); before, the first request on a dead connection failed |
    | worker killed after the raw file, after the normalized file, inside the store, between commit and state file | consistent each time; restart recovers; the last case costs one transition its flows (state `missing`), as designed |
    | SIGKILL of a real process at 0.3 to 8 s on a 200,000-row body (21 MB) | 15 runs, all consistent, kills landed in every step |
    | disk full when writing the archive | nothing stored, no partial file, the next cycle fetches the snapshot again |
    | Blizzard 401, 404, 429, 500 (after the client's own retries) | poll `failed`, nothing stored, next cycle normal |
    | truncated body (a 200 with cut-off JSON) | **fixed bug**: the body was archived, then recovery failed on every poll and `If-Modified-Since` kept the good body away, so the stream stopped for good. Now invalid JSON is not archived and is fetched again; an unreadable body already in the archive is recorded as drift and skipped |
    | corrupt state file | one transition without flows (`missing`), file rebuilt, the next one has flows |
    | month boundary with no partition (January and February dropped, no maintenance) | the pipeline creates the partition itself; flows continue across the boundary |
    | schema drift (task 3): `unit_price` renamed in commodities | rejected, raw body kept, no normalized file, one `schema_drift` diagnostic, built-in alert active for `111:commodities`, not re-recorded on later polls; the next good snapshot is processed with flows (two hours from the last good one) and the alert clears |

    The live drill (`fah poll-once` against Blizzard, killed) could not run: this
    session's environment has no Blizzard credential (token 401). The offline SIGKILL
    script runs the same code on a VPS-sized body.
  - **Capacity finding (task 4, not yet resolved):** `sku_hour` partitions are monthly
    and a partition is dropped only when it is wholly older than
    `HOURLY_RETENTION_DAYS`, so the database holds up to retention + 31 days (about 91
    days at 60), not 60. At 12.3 MB an hour that peaks near 27 GB, not the 17.6 GB in
    "Data collection". Options for session 2: lower the retention value to fit, or
    switch new partitions to weekly ones (a new `ensure_sku_hour_partition`; existing
    monthly partitions can stay, ranges must not overlap). Asked the user for the VPS
    `sizes` diagnostics, `df`, `docker system df`, `du` of `data/`, `docker stats` and
    the worker's `memory.peak`; their answer goes here.
  - **VPS numbers (user, 2026-12-17 evening),** from the daily `sizes` diagnostic (bytes,
    taken at maintenance, about 04:00 UTC):

    | Day | `sku_hour` | `sku_day` | database | norm archive | raw JSON | disk |
    |---|---|---|---|---|---|---|
    | 12-15 | 10.2 MB | - | 47.7 MB | 3.0 MB | 5.8 MB | 9.6% |
    | 12-16 | 244.4 MB | 65.2 MB | 452.8 MB | 48.0 MB | 95.4 MB | 12.8% |
    | 12-17 | 519.6 MB | 109.5 MB | 940.6 MB | 125.8 MB | 254.5 MB | 16.0% |

    Growth over the last day: `sku_hour` 275 MB (11.5 MB an hour, near the 12.3
    assumed), `sku_day` **44 MB** (the projection assumed about 10 MB a day: check
    whether that is bloat from the hourly rollup rewriting the current day, which
    vacuum reuses, or real growth), the database 488 MB of which about **169 MB is
    outside `sku_hour` and `sku_day`** (tables rewritten every hour, e.g. `book_level`,
    `sku_latest`, `sku_stats`, `opportunity`, `craft_calc`: expected to level off once
    vacuum reuses the space; confirm with per-table sizes and `n_dead_tup`), norm
    archive 78 MB a day (spec 70), raw JSON 159 MB a day (kept 3 days, about 0.5 GB).
    `df -h /`: 62 GB, 11 GB used (18%). `docker system df`: images 1.3 GB, volumes
    1.48 GB, **build cache 3.77 GB (3.1 GB reclaimable)**: the cap is not on the VPS
    yet. `data/`: raw 524 MB, state 57 MB, icons 9.3 MB, export 6.1 MB.
    `docker stats`: caddy 32 MiB, api 123 MiB, worker 311 MiB, db 912 MiB of 1.5 GiB.
    **Worker `memory.peak` 1,016 MB of the 1,200 MB limit** (since its last start, with
    no Monday recompute yet): over P07's 900 MB mark, so `mem_limit` is raised to
    `1500m` on this branch (sum of limits 3.5 GB on 4 GB plus 2 GB swap). Session 2:
    find what peaks (hourly statistics grow with history) and watch the Monday
    2026-12-21 run.
  - Tests: 557 backend; ruff, mypy clean. Frontend unchanged.

- **2026-12-17, P12 second session (tasks 6 to 10).** Branch
  `claude/ecstatic-franklin-gowsro`, built on the first session's branch (PR 37), so it
  holds both sessions; PR 37 can be closed in favour of this one. The first session's
  Resume note is done. Decisions: as confirmed in the first session (User answers).
  - **Help** (`/help`, nav entry for everyone, dot until "what's new" is opened): articles
    `getting-started`, `how-recommendations-work` (the old page, same URL), `dashboard`
    (with the worked plan), `market` (Item page at `#item-page`), `flips`, `crafting`,
    `inventory`, `alerts`, `glossary`, `faq`, `whats-new`, `admin`. **To add an
    article** (P16 adds the Model page's): write `frontend/src/help/<slug>.md`, list it in
    `frontend/src/help/index.ts` (`ARTICLES`, and `PAGE_HELP` for its page), give every
    number as `{{key}}` served by `fah.api.help.code_values` (or `APP_VALUES` in
    `lib/help.ts` for web-app constants). Tests fail on an unserved key, a broken help
    link or a navigation page without an article.
  - **Problem reports**: `POST /api/feedback` (5 per user an hour), `/help/report` (also a
    "Report a problem" link in the menu with the current page), admin list
    `/admin/feedback` (button on Users). Discord gets "Problem report: a new report arrived
    (N open)" with a link when `APP_URL` is set, through the alert queue (built-in event,
    so delivered by the api timer within five minutes).
  - **Worked example**: the dev dataset covers only 11 hours (2026-12-15 13:03 to
    2026-12-16 00:03 UTC), so it has no fair value and its only plans are vendor flips; the
    Dashboard article uses its Runecloth vendor flip on Alliance (39 at or below 3s 99c,
    vendor 4s, cost 86s 97c, expected 69s 3c, conservative 41s 41c) and explains "list at Y
    for D hours" in words. Replace it with a dip plan once a longer dev dataset is exported
    (P16 or P17).
  - Small code changes for the help values: `planner.HISTORY_FULL_DAYS` and
    `planner.UNKNOWN_DEPOSIT` (were literals 14 and 0.9), `analytics.Z_WORD` (1.5) in the
    web app. Behaviour unchanged.
  - Still typed by hand in the UI (not from the API): the Dashboard banner's "over 100
    minutes" (`rules.STALE_MINUTES`). The help text takes it from the code; the banner
    does not. Left for P14, which restyles that banner.
  - Tests: 530 backend, 73 frontend; ruff, mypy, eslint, tsc clean. Page checks:
    `onboarding.cjs` 14 of 14 (password, wizard, card, help search, every article with its
    values filled, what's new, a report reaching the admin); `users.cjs` still passes on
    the P09B seed. Screenshots in `docs/plan/screens/P12/`.
  - **Deploy** (both compose files, see "How to run"): migration 0015 runs on start-up and
    **flags every non-admin account**: tell the users their next login asks for a new
    password, then shows the setup wizard once ("Skip setup" ends it).
  - **Next session: "Execute phase P13"** (hardening), after this PR is merged.

- **2026-12-17, P12 first session (tasks 1 to 5).** Branch `claude/jolly-shannon-vsxyvj`.
  - **Resume (done by the second session):** done: **1** forced password change (migration
    0015, API gate, CLI, password page), **2** the `onboarding` setting and step rules
    (`fah.api.onboarding`, `GET /api/onboarding`), **3** the wizard (`/welcome`) and the
    Dashboard "Getting started" card, **4** readiness (`GET /api/readiness`, Dashboard
    "Price history" card, one-line notes on Flips, Crafting, Item), **5** phase numbers
    removed, with a test. Left: **6** help section: `/help` route and nav entry for
    everyone, article list, search over titles and glossary terms, the existing
    `HelpRecommendations` page moved in with `/help/how-recommendations-work` still
    working; install `react-markdown` (approved) and render `frontend/src/help/*.md`,
    values from code through placeholders (as `TIER_HELP` does; note `TIER_HELP` in
    `lib/analytics.ts` types its numbers in by hand: make it read
    `stats.TierThresholds`, e.g. through `/api/readiness` `rules`, or keep it and say
    so). **7** articles (getting started; how recommendations work; Dashboard and the
    daily plan; Market and Item; Flips; Crafting; Inventory and logging trades; Alerts
    and Discord; glossary; questions and answers; what's new), one worked plan example
    from the dev dataset. **Links already point at** `/help` (card, wizard),
    `/help/glossary#tier` (wizard) and `/help/faq#history` (readiness card and notes):
    keep those slugs and anchors or change the links. A help link to reopen the
    dismissed card: set `onboarding.dismissed` false (`useOnboardingWrite` in
    `components/onboarding/GettingStarted.tsx`) or render `<GettingStarted force />`.
    **8** "?" links on every page header and glossary links on the tier, confidence and
    "est." markers; test that every nav entry has an article. **9** what's new (dot on
    the Help entry until `onboarding.seen_news` is the newest date; add the CLAUDE.md
    line) and the problem report: the **`feedback` table already exists** (migration
    0015: `user_id`, `created_at`, `page` at most 200, `body` 1 to 4000, `resolved`);
    build `POST /api/feedback` (rate limited per user), the admin list, the one-line
    Discord message. **10** page checks and screenshots in `docs/plan/screens/P12/`:
    `frontend/e2e/onboarding.cjs` exists (8 checks, all pass: password page, 403s,
    wizard, settings written, card ticks, hide) and needs a fresh flagged user
    (`printf 'dave password 12\n' | uv run fah users add dave --stdin` after
    `tests.seed_users`; to rerun, reset dave and delete his `user_setting` and
    `wallet_log` rows). Add help search and a problem report reaching the admin panel.
  - **The older page checks (`frontend/e2e/*.cjs`) will now land on `/welcome`** after
    login, because no seeded user has finished the wizard. Before running them, mark
    the seeded users done (for example in the seed scripts:
    `users.write_settings(db, uid, {"onboarding": {"wizard_done": True, "dismissed":
    True, "confirmed": [], "seen_news": None}})`), or let each script press "Skip setup".
    Not done in this session.
  - **Accounts flagged by migration 0015: every non-admin account.**
    `password_changed_at` is written by the same update for an admin reset and a user's
    own change, so it cannot tell them apart. Admin accounts are not flagged. Every user
    also sees the wizard once (existing users included; "Skip setup" ends it).
  - **Readiness milestones** (days, from the constants): now 0; sales rates and tiers 2
    (`TierThresholds.min_covered_hours` 48 h, and `VOL_MIN_POINTS` 48); fair value 3
    (`FV_MIN_DAYS`); full window 7 (`FV_DAYS`); daily cycle 10, weekly cycle 21
    (`seasonality.MIN_DAILY_DAYS`, `MIN_WEEKLY_DAYS`). Days are counted for the house
    (first to newest processed snapshot); each item needs its own covered days. "Full
    confidence" (the backtest) has no constant yet: P16 should add a milestone when it
    defines its minimum history.
  - `fah users add|reset` take `--keep` (no forced change: for the owner's own account);
    `fah users list` shows "new pw due".
  - Tests: 521 backend (3 skipped without the dev dataset), 62 frontend; ruff, mypy,
    eslint, tsc clean. Not deployed: deploy after session 2 (the help links are 404
    until then).

- **2026-12-17, plan extended and renumbered (a planning session, no feature code).** New
  phase files P12 (onboarding and help), P14 (redesign), P15 (review), P17 (closing
  pass); P13 edited (prerequisite P12, tasks split with P17, two-factor and login-limit
  decision, Docker build-cache cap); the backtest file renamed to P16 (prerequisite P15,
  a task to fit the Model page into the design and the help) and the addon to P18. The
  master plan's table, timing and recommendations follow. The only code changes are the
  renumbered phase references: two comments in `fah.ledger.core` and `fah.api.ledger`,
  the navigation's "Coming in P16" and two lines of the help page.
  - **Next session: "Execute phase P12".** It starts by asking the five decisions.
  - **Dates that matter.** (Corrected by P15 session 1: the archive is kept **14** days
    since P13, so the date is **2026-12-30**, not 2027-01-14; see the P15 note.) The
    normalized archive that `fah replay` reads is kept 30 days
    on the VPS (`RAW_RETENTION_DAYS`), and the collector started on 2026-12-15: a pipeline
    defect found after about **2027-01-14** can no longer be repaired for the first
    hours. P15's sessions 1 and 2 (backend) do not depend on the redesign and may run
    before P14 is finished; or raise the retention. The same setting caps the backtest
    window (spec 11 section 1). 21 days of data exist from 2027-01-05 (P16); the
    retention proof of P17 needs about 2027-02-13.
  - **Findings about the app from this session** (the reasons behind P12 and P14): a new
    account lands on the Dashboard with budget 0, the balanced profile and no characters,
    and nothing asks for a password change; the one help page is not in the navigation;
    most lists are empty until history exists and only some pages say why; user-facing
    text shows phase numbers; the Market table cuts off its price column at 390; the Item
    page is about 2,600 px tall; the price chart's "listed" bars hide the price line.
  - P13 used to carry `docs/user-guide.md`: the in-app help of P12 replaces it.

- **2026-12-17, public domain live.** The user ran the move from `deploy/README.md`: a
  manual `pg_dump` and `.env` copy taken off the VPS first (P13's automated, tested backups
  are still to come); new `SESSION_SECRET`; `tailscale serve` off; `ufw allow 80,443/tcp`;
  `up` with both compose files. Checked: Let's Encrypt certificate obtained, the site
  loads, Caddy sees the browser's real public address, port 8000 unreachable, `ss -tlnp`
  shows only 80 and 443 (docker-proxy) and sshd (ufw admits 22 on `tailscale0` only).
  **Every `up` on the VPS now needs both files:**
  `docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.public.yml up -d --build`
  (`exec`, `logs`, `run` work with the main file alone). Users still to change their
  passwords; two-factor and a stricter login limit to reconsider in P13.
- **2026-12-17, public domain prepared (outside the phase plan, at the user's request).**
  New `deploy/docker-compose.public.yml` (Caddy on 80, 443, 443/udp; `SITE_ADDRESS` from
  the new `PUBLIC_DOMAIN`, required); the Caddyfile chooses the client-address source by
  `CLIENT_IP_MODE` (`tailscale` trusts `X-Forwarded-For` from private ranges, `public`
  trusts nothing) and has a plain-HTTP health site on 8081, which the compose health check
  now uses in both modes. Both Caddyfile modes validated with a locally built Caddy
  2.11.9 plus the rate-limit module; `docker compose config` checked for both file sets.
  Not deployed: with only the main file the running setup is unchanged (deploying it
  just rebuilds Caddy). The move: `deploy/README.md` "Public domain", after P13's tested
  backup. DNS must be A only (IPv6 through Docker's userland proxy would hide client
  addresses from the lockout). Every later `up` needs both compose files.

- **2026-12-17, P11 deployed.** PR 32 merged; webhook and `APP_URL` in `deploy/.env`;
  "send test message" said `sent` and the message arrived in Discord as
  `[admin] Test message from Forever AH Trader, sent by admin.` Worker stopped: after
  101 to 102 minutes without a snapshot the api timer sent one Discord message "6 alerts"
  (`collector_stale` for all six streams, batched), so alerting runs outside the worker
  as designed; worker started again right after (gap under 180 minutes, so the
  transition keeps its flows). Cosmetic: Discord shows streams as `111:auctions`; the
  app shows "Alliance auctions". Possible later polish in `fah.alerts.channels`.

- **2026-12-17, P11 second session (frontend).** Branch `claude/brave-cray-dv2qju`, built on
  the first session's branch `claude/wonderful-gates-m8vtgy`, so it holds both sessions.
  The first session's Resume note is done.
  - Built: Alerts page (`/alerts`, nav entry live), the rule dialog
    (`components/AlertRuleDialog.tsx`, pure helpers in `lib/alerts.ts` with 11 unit
    tests), "Alert me" on the Item page and a bell on every position row, the Settings
    Alerts card, Dashboard "Recent alerts" and the banner. Spec 09 section 4 "Pages".
  - Page checks: `frontend/e2e/alerts.cjs` (10 checks, all pass) on `tests.seed_alerts`;
    screenshots in `docs/plan/screens/P11/`. Tests: 504 backend, 51 frontend; ruff, mypy,
    eslint, tsc clean.
  - **Default thresholds** for opportunity alerts and the digest: conservative profit
    1 g and confidence 0.6 (unchanged from session 1). **Noise on the dev dataset:** one
    default opportunity rule for the admin with a 2,000 g budget fired **0** events. The
    dataset is 11 hours (2026-12-15 13:03 to 2026-12-16 00:03), every sku tier D, so only
    4 opportunities exist: two crafts at confidence 0.5 and two vendor flips at 0.37 g
    and 0.41 g conservative profit, all under the defaults. A per-day number needs real
    history; on the VPS after a week:
    `SELECT fired_at::date, kind, count(*) FROM alert_event GROUP BY 1, 2 ORDER BY 1, 2`.
    If opportunity alerts turn out noisy, raise the rule's `min_profit`, not the code
    default.
  - `scripts/seed-dev.sh` on an existing database `fah` keeps users, the ledger and the
    alert tables (`import-dev --force` empties only the market tables, by design). Clear
    them, or start from `scripts/dev-db.sh reset`, before measuring on the dev dataset.
  - **Deploy:** as in the first session's note below.

- **2026-12-16, P11 first session (backend).**
  - **Resume (done by the second session):** done: tasks **1** (rule engine, `fah.alerts.rules`, `engine`), **2**
    (channels: `fah.alerts.channels`, Discord with retry and batching, fake channel),
    **3** (built-ins on the api timer `fah.alerts.timer`; stale test simulates 100
    minutes), **4** (briefing, `engine.run_briefings`, from the api timer), **5** (digest,
    `engine.run_digests`, from the worker), and the task **6** endpoints
    (`fah.api.alerts`). Migration 0014, settings keys, `env.example`, specs 02, 09 and 10
    "As built". Left: **6** frontend: Alerts page (rules table with create, edit,
    enable, delete; event history paged by `before`; "send test message" showing
    `sent`/`failed`/`off`; admins: built-in rules and active ones), quick "alert me"
    actions on the Item page (price below/above with min or market, z below) and on
    Inventory positions (take profit `gain_pct`, stop loss `loss_pct`, falling);
    Settings page fields for the six alert keys (`quiet_hours`, `briefing_times`,
    `digest`, `digest_min_profit` in gold, `digest_min_confidence`, `discord`);
    **7** Dashboard: recent alerts (`GET /api/alerts/events?limit=5`) and a banner while
    `active` is non-empty (admins) or `stale` is true (everyone); nav entry "Alerts";
    frontend types; e2e script and screenshots in `docs/plan/screens/P11/` (seed a few
    rules and events, e.g. `tests/seed_alerts.py` on top of `tests.seed_ledger`); the
    hand-off numbers (events per day with the defaults on the dev dataset: run
    `engine.run_user_rules` with a default opportunity rule over the dev data); then
    the PR with the deploy commands below.
  - **Judgment calls (in spec 09 "As built"):** quiet hours and briefing times are in the
    user's `time_zone`, not realm time; quiet hours hold in-app events too; the briefing
    goes to enabled users seen within seven days; digest thresholds are user settings
    (`digest_min_profit` 1 g, `digest_min_confidence` 0.6), the same defaults as a new
    opportunity rule; `collector_stale` is per stream; `discord` user setting (default
    on) lets a user keep their events off the shared channel.
  - **Found:** httpx logs each request URL at INFO (visible with `fah -v`), which would
    print the webhook token; `fah.alerts.channels` adds a redacting log filter (tested).
  - **Deploy (after session 2):** add `DISCORD_WEBHOOK_URL=...` and
    `APP_URL=https://<the app's tailnet address>` to `deploy/.env` on the VPS (never in
    chat), standard update (migration 0014 runs at worker start), then Alerts, "send test
    message". Acceptance left for the VPS: the test message reaches Discord;
    `docker compose -f deploy/docker-compose.yml stop worker` for two hours gives a
    `collector_stale` message, then `start worker`.

- **2026-12-16, P10 VPS check passed.** Deployed (migration 0013, `fah rollup --from
  2026-12-15` for `close_min`); the user checked Inventory, the trade form, wallet and
  net worth, the Dashboard profit card and sell list, and "I bought this" on Flips: all
  fine.

- **2026-12-16, P10 second session (tasks 5 to 9; phase done).** The first session's
  Resume note is done. Built on top of PR 29's branch, so this branch holds both sessions:
  merge PR 29 first, or close it and merge this one.
  - **Missing piece found:** P09B decision (a), units other users logged as bought are
    subtracted from everyone else's recommendation, was not built in session 1 and not in
    its Resume list. Built now (`opportunities.taken_by_others`, `personal.take`,
    `Replanner.taken`): such units come off the cheap end of the book of the same house,
    sku and snapshot and the user's row is re-planned (`taken` on the row). Judgment,
    recorded in spec 07 section 6b: matched by (buy house, sku, snapshot) rather than the
    full deal key, since a dip buyer and a vendor flipper empty the same book; craft
    purchases are not tracked per reagent; the counter cache of other plans does not
    notice a new purchase (at most 15 minutes stale).
  - **Task 7:** `core.score_advice` (pure) and `GET /api/advice-scores`; the pairs P16
    needs are `trade_advice` (prediction) plus the ledger replay (realized), nothing new
    is stored. The prediction is scaled per unit to the units sold.
  - **Tasks 5, 6, 8, 9:** Inventory page, trade form dialog (`components/TradeForm.tsx`,
    pure helpers in `lib/ledger.ts`), "I bought this" / "I crafted this", Item page "My
    position" and the average cost line, Dashboard profit card and sell list; admin view
    `/admin/users/:id/inventory`. As built in spec 09 section 2.
  - Tests: 476 backend (new: score_advice, advice-scores API, `take`, the units-taken API
    test), 40 frontend; `frontend/e2e/ledger.cjs` 11 checks; screenshots in
    `docs/plan/screens/P10/`. `flips.cjs` (now expects "I bought this" enabled) and
    `users.cjs` pass; `crafting.cjs` and `analytics.cjs` were not re-run.
  - **Deploy:** standard update (migration 0013 from session 1), then
    `docker compose -f deploy/docker-compose.yml exec worker fah rollup --from 2026-12-15`
    to fill `close_min`. Then ask every user to enter their holdings (Inventory, Log
    trade, type Adjustment, quantity and the real total cost) and their wallet gold.
  - Open: the sell list on phones shows only item and house (the column chooser adds the
    rest); fine for now.

- **2026-12-16, P10 first session (tasks 1 to 4, the backend).**
  - **Resume:** done: tasks **1** (ledger core `fah.ledger.core`, migration 0013), **2**
    (endpoints `fah.api.ledger`, CSV `fah.ledger.csvio`), **3** (sell advisor
    `fah.strategy.advisor`, advice on `/api/positions`), **4** (positions count against
    the per-sku cap in `user_advice` and the allocator's re-plan; `sells` in `/api/plan`).
    Left: **5** (Inventory page), **6** (trade entry: "I bought this" on Flips and plan
    rows with `opp_id`, and `move_to` = sell house for routes; "crafted k" on a recipe via
    `POST /api/trades/craft`; "log trade" on the Item page), **7** (advice scoring: the
    pairs are stored, `trade_advice` at "I bought this", and `core.outcomes` gives the
    realized side per `opp_id`; still to do: an endpoint, e.g. `GET /api/advice-scores`,
    joining the two, and the Inventory table), **8** (Item page: position, trades, average
    cost line), **9** (Dashboard: profit today, 7 and 30 days from `/api/pnl`, net worth,
    the plan's `sells`), then screenshots in `docs/plan/screens/P10/` with a seeded ledger
    (write `tests/seed_ledger.py` on top of `tests.seed_crafting` and an e2e script) and
    the frontend `Trade` types. Acceptance tests already in: ledger and advisor tests,
    CSV round trip (`test_csv_round_trip_and_dry_run`), 500-trade reconciliation
    (`test_pnl_groups_reconcile_on_500_generated_trades`), no user data in `export-dev`
    (`test_export_has_no_user_data`; `alert` tables do not exist before P11).
  - **Design decisions (judgment, recorded in specs 02, 07, 09):** a `move` side with
    `to_house` (positions are per house; a route buys on one and sells on another); a
    `batch` column ties a craft's `craft_in` rows to its `craft_out`, so the product's cost
    follows edits of earlier reagent buys; a craft row edit keeps its side and a delete
    removes the whole craft; `adjust` with a negative quantity books `total - cost` (a
    write-off at 0); the wallet is a log of entries (`wallet_log`, `PUT /api/wallet`), not a
    `user_setting`, and the net worth series follows the ledger's cash flows from the
    entries; daily positions are priced at the new `sku_day.close_min`. Advisor: see spec
    07 section 5 "As built" (peak horizon choice, `no_history` valuation, the price at
    purchase taken from `sku_day.median_mkt`).
  - **CSV layout** (`fah.ledger.csvio` docstring is the reference): `ts, house_id, sku_id,
    item_id, item_name, side, qty, unit_price, total, cut, strategy, opp_id, batch,
    to_house, note, source`. Header required; `sku_id` or `item_id`; `unit_price` or
    `total`; empty `cut` on a sale is computed; `batch` is a label renumbered 1, 2, ... on
    export (so export, import into an empty ledger, export gives the same text). Import
    appends all rows or none; each row's errors are reported by line; the ledger check
    (e.g. selling more than held) runs once every row parses.
  - Every ledger write takes an advisory lock per user (`LEDGER_LOCK`) and replays the
    whole ledger; fine for thousands of trades. The net worth series replays once per day
    of the range (at most 400 days).
  - `GET /api/plan` now runs the advisor for the user's positions (`with_sells=False` for
    the counter of other plans).
  - **Deploy (after the PR merges, optional before the frontend):** standard update; the
    worker applies migration 0013. Then fill `close_min` on the days already rolled up:
    `docker compose -f deploy/docker-compose.yml exec worker fah rollup --from 2026-12-15`.
    Holdings and wallet entry wait for the Inventory page (next session), or use the API.
  - Tests: 473 backend (new `test_ledger.py` 19, `test_ledger_api.py` 7, `test_advisor.py`
    10, one each in `test_personal.py` and `test_devdata.py`; `test_rollup.py` checks
    `close_min`).

- **2026-12-16, P09B second session (tasks 4, 5, 6b, 7, 8, 9).** The first session's
  Resume note is done; the bridge (`users.generation_user_id`) is gone.
  - **Task 4, a deviation from the phase design (recorded under Deviations):** one run
    with the most permissive profile, filtered per user, cannot equal a stricter user's
    plan, because the limit price depends on `MIN_ROI` (spec 07 section 6b has the
    example; `tests/test_personal.py::test_why_one_permissive_run_is_not_enough`). So
    generation runs per house for every home house in use and **each of the three
    profiles**, without a budget (`opportunity.profile`; vendor flips once with NULL).
    The house's data is loaded once; only the pure `generate` step runs three times
    (P08 measured it at 2 to 3 s per house on 32,000 skus, so expect about +5 s per
    house per hour on the VPS; check the `opportunities` job seconds on the System page).
    The API selects the user's rows (profile, houses reachable from the home house) and
    re-plans those over the user's position cap through a batched `Replanner`
    (`fah.strategy.generate`), then runs the allocator. Proven equal to generation with
    the user's settings on the spec 07 example for every profile and seven budgets.
  - **Task 5:** crafting runs per crafting owner (a user with professions, or 0 for the
    shared run of everyone without); identical setups share one evaluation; rows keyed by
    `craft_calc.user_id` and `opportunity.user_id`. Craft opportunities are emitted with
    the aggressive profile and filtered per user (tier, `MIN_ROI`, `MIN_PROFIT`): exact,
    since the calculation does not depend on the profile. A settings save recalculates
    only that user's owner (`craft_job.run_user`, job detail has `user`, which
    `craft_due` ignores); `home_house` now also triggers it. The worker and `fah crafting`
    run every home house in use.
  - **Task 6b:** `others` on rows of `/api/opportunities`, `/api/plan`, the admin's plan
    view and `/api/crafting`; badge "in N other plans" in the UI. Active = enabled, seen
    within 7 days (new `app_user.last_seen_at`, written at most hourly by the session
    check) and a budget set. Other users' plans are cached in the API process (key: the
    active opportunities' count and max id, the user's settings; at most 15 minutes).
  - **Task 8:** CSRF: header `X-Requested-With: fah` required on every POST, PUT, PATCH,
    DELETE under `/api` (login included) and an `Origin` that, when present, matches
    `Host`. The Vite proxy now keeps `Host` (`changeOrigin: false`); Caddy does by
    default. Rate limits per user in memory: 600 requests a minute, 60 writes (429 with
    `Retry-After`). Spec 10 section 3 lists what the public-domain move needs.
  - **Task 9:** specs 02, 07 (new section 6b), 08 (section 4), 09, 10 updated; P10 gets a
    note: match "the same deal" by the key, not `opp_id`, and pass the user's position
    cost into the per-user sizing. P11 already had `user_id`.
  - Migration 0012: `opportunity.profile`, `opportunity.user_id`, `craft_calc.user_id`
    (primary key now user, house, recipe), `app_user.last_seen_at`. Today's rows are kept
    (flips get the admin's profile; crafts go to user 1 if the admin has professions).
    Until the first generation after the deploy, users with another profile than the
    admin's see no flips (one snapshot, up to an hour).
  - `home_faction` of `fah recipes load` still uses the first admin's home house (product
    resolution by faction is installation-wide; fine while everyone is Alliance).
  - A user who moves their home house to one nobody else uses sees flips there only
    after that house's next snapshot (generation follows the home houses in use).
  - `frontend/e2e/flips.cjs` "daily plan" check was stale since P09 (it counted the empty
    Crafts table's row); now counts the buy table only.
  - Tests: 435 backend (new `tests/test_personal.py`; per-user crafting in
    `test_craft_job.py`; two-user plans, counter, CSRF and rate limits in
    `test_users.py`), 33 frontend; `users.cjs` 10 checks (new: different plans and
    crafting rows, the counter, the CSRF refusal), `crafting.cjs` and `flips.cjs` pass.
    New screenshots: `crafting-bob`, `dashboard-bob-counter`.
  - **VPS check after the deploy:** log in as the admin and as a second user with
    another profile and budget; their Dashboard plans differ; a deal in both plans
    shows "in 1 other plan"; the `opportunities` job detail lists `homes` and per-profile
    `emitted`; the `crafting` job lists `runs` with owners.

- **2026-12-16, P09B first session (tasks 1, 2, 3, 6).**
  - **Resume (done by the second session, see above):** done: tasks 1
    (migration 0011, data model), 2 (per-user login, sessions, lockout per address and
    username, password change), 3 (settings, characters, watchlist, default house, plan,
    opportunity settings view and crafting `mine`/`able` follow the session user), 6
    (admin API and Users page with a read-only user view; `fah users`). Left: **4**
    (generation once per house with the most permissive settings and no budget; filter
    and re-size candidates per user in the API; spec 07 examples per profile), **5**
    (crafting per user: `craft_calc` and craft opportunities keyed by `user_id`; one shared
    run for users without professions), **6b** (the "in N other plans" counter; define
    "active" in spec 09), **7** (extend `frontend/e2e/users.cjs`: different crafting rows,
    the counter), **8** (CSRF on state-changing requests, rate limits per user, the public
    domain move written down in spec 10; cookies are already Secure, HttpOnly, Lax and
    passwords 12+), **9** (specs 07, 08 for tasks 4 and 5; check the P10 and P11 phase
    files for `user_id`; spec 02 already says P10/P11 tables carry it).
  - **Bridge until tasks 4 and 5:** the worker's generation and crafting jobs, `fah
    opportunities`, `fah crafting` and `home_faction` in `fah recipes load` use the
    settings of the first enabled admin (`users.generation_user_id`), as before the
    upgrade. Every user therefore sees the same opportunity rows and `craft_calc`; only
    the plan (budget, profile as the allocator's input), the settings view and the
    "I can craft" filter are per user. Saving characters or sourcing switches recalculates
    crafting at once only for that admin (`recalculated` false for others). Seen in the
    screenshot `admin-user-bob-desktop.png`: bob (conservative) gets the aggressive
    admin's vendor flip and craft rows in his plan.
  - **Upgrade:** migration 0011 makes user 1 `admin` with an empty hash and moves every
    user key, the `characters` JSON and the watchlist to it (test
    `test_upgrade_from_p09_keeps_everything`). The empty hash is filled from
    `APP_PASSWORD_HASH` at the API start, at every login and at `fah migrate`, and the
    account is renamed to `ADMIN_USERNAME` (default `admin`). The login-time bootstrap
    matters on the VPS: the worker applies migrations at its start, so the API can start
    before 0011 exists. `APP_PASSWORD_HASH` is no longer required by the API.
  - Fix after PR 26 (user report): the dashboard fetched the admin-only `/api/system`
    for every user, so non-admins saw an "admin only" toast. The coverage, disk and
    jobs cards now show (and fetch) for admins only; `users.cjs` checks that a user's
    dashboard makes no 403 call. The earlier page check missed it because it ignored
    every 403 in the console.
  - Session cookies from before the upgrade are invalid (new format): everyone logs in
    once more, now with a username.
  - Tests: 419 backend (`tests/test_users.py`, auth tests in `tests/test_api.py`), 33
    frontend, P09 crafting page checks still pass (one locator made unique: Settings now
    has two forms), 6 new P09B page checks. Screenshots in `docs/plan/screens/P09B/`.

- **2026-12-16, P09 follow-ups after PR 23 (PRs 24 and 25, user reports on the live page).**
  - **Empty columns:** the live Crafting page showed "no market" everywhere: fair values
    need 3 covered days (12 or more priced snapshots each, `FV_MIN_DAYS`), sales rates 48
    covered hours, and collection began 2026-12-15 13:26 UTC, so history-based numbers
    should appear around midday 2026-12-18 and craft opportunities (5 days seen) around
    2026-12-20. PR 24 added a note on the page while no recipe has a history-based price,
    and the requested option to price on today's snapshot: `details.today` per recipe
    (spec 08 section 3a, worked examples as tests), `basis=today` on `/api/crafting`, the
    "Prices from" select, the estimate on the recipe page. Display only: no opportunity,
    quantity or plan entry comes from it (hard rule: insufficient data means no
    recommendation). PR 24's spec and STATUS edits were lost in that session (the command
    that held them was refused) and were added in PR 25.
  - **Settings took effect only at the next snapshot:** saving `characters`,
    `allow_subcraft` or `cooldowns_ready` now recalculates at once from the API (advisory
    transaction lock `CRAFT_LOCK`, so the worker and the API never write `craft_calc`
    together).
  - **Cooldown reagents (user's choice):** never sub-crafted by default; with "My
    cooldowns are up" (`cooldowns_ready`) at most `cooldown_cap` crafts (spec 08 section 2,
    examples as tests); a cooldown recipe's own quantity is capped the same way (stop
    `cooldown`). The two sourcing switches moved from Settings to the Crafting page.
  - Tests: 401 backend, 32 frontend, 9 page checks. Screenshots `crafting-today`,
    `crafting-no-history`, `recipe-today` added to `docs/plan/screens/P09/`.
  - **Required skill (the user asked: "Build skill check").** Blizzard's item document of a
    recipe item has `preview_item.requirements.skill` (Pattern: Mooncloth 14526: Tailoring
    230; FACTS.md, fixture). `fah recipes load` now also pages the class-9 item search by
    id (1,972 items), queues the `<Prefix>: <recipe>` items for the metadata job, and
    migration 0010 adds `item.skill_profession_id`, `item.skill_level` (backfilled from
    `raw`) and view `recipe_skill`. A character is able when its skill reaches the
    required skill; an unknown side counts as able (spec 08 section 2b, examples as
    tests). Gates sub-crafts, the cooldown count `c`, opportunities (reject `skill too
    low`) and the "I can craft" filter (renamed from "My professions"); the table and the
    recipe page show "skill N" or, in red, "needs N, yours is lower". Trainer recipes and
    Wowhead-only recipe items stay unknown. **After the deploy run `fah recipes load` once**
    (queues about 1,900 recipe items; the metadata job fetches them over the next runs, so
    required skills appear gradually), then `fah crafting`. Tests: 410 backend, 33
    frontend, 10 page checks; screenshot `recipe-skill`.

- **2026-12-16, P09 second session (frontend: tasks 8 to 11; task 12 open).**
  The first session's Resume note is done. Built on branch `claude/vibrant-faraday-osykol`
  (it carries the first session's `claude/p09-crafting` commits; the PR goes from here).
  - **Settings (task 11):** setting `characters` = `[{name, house_id, professions: [{id,
    skill}]}]` replaces the flat `professions` key (never deployed, so nothing to migrate).
    The crafting job and `/api/crafting?mine=` use the union, highest skill per profession
    (`usersettings.professions_of`); `GET /api/settings` returns it as `professions` with
    `options.professions` (id, name) for the picker. The Settings page edits characters
    (name, house, professions with optional skill) and `allow_subcraft`. P09B moves
    `characters` into per-user tables. The user's three characters are not entered yet:
    the user does that on the Settings page after the deploy (see "User answers").
  - **Crafting page and recipe detail (task 8):** `/crafting` and `/crafting/:id` as spec 09
    "As built in P09". The house selector was left out: only the home house is calculated,
    so other houses would show an empty table (`?house=` still works).
  - **Flips and plan:** the Crafting tab is on; craft rows expand to the craft plan with
    the shopping list; `/api/opportunities` and `/api/plan` name the shopping lines. "Copy
    shopping list" expands craft rows into reagents and merges equal items.
  - **Item page (task 9):** Crafting card (made by, used in, and for a recipe item the
    recipes it teaches with payback: new `teaches` field on `/api/items/{id}/recipes`).
  - **Dashboard (task 10):** craft table under the buys; crafts share the budget as before.
  - Tests: 395 backend (3 skips need the dev dataset), 32 frontend unit tests, 7 page
    checks in `frontend/e2e/crafting.cjs`; screenshots in `docs/plan/screens/P09/`
    (synthetic data only).
  - **Open: task 12 sanity review.** Not possible here: no dev dataset in the session and
    the VPS has about a day of history, so no product has a fair value or a sales rate and
    every recipe reads `no_market`. When the VPS has tiers A to C (with the P08 review,
    about a week): take the top fifteen of `SELECT r.name, c.* FROM craft_calc c JOIN
    recipe r USING (recipe_id) WHERE house_id = 111 ORDER BY profit_total DESC NULLS LAST
    LIMIT 15`, check each reagent's unit cost against its Item page book and the product's
    `sold_per_day` and list price against its chart, and record the findings here.
  - **Deploy:** standard update (`git pull && docker compose -f deploy/docker-compose.yml
    up -d --build`, which applies migration 0009), then `docker compose -f
    deploy/docker-compose.yml exec worker fah recipes load` (about 4 minutes; it queues
    about 2,300 new items that the worker's metadata job fills under its hourly caps, or
    run `... exec worker fah items backfill`), then enter the characters on the Settings
    page. The crafting job then runs after each snapshot of the home house.

- **2026-12-16, P09 first session (backend: tasks 1, 2, 4, 5, 6, 7 and the settings keys
  of task 11).**
  **Resume (done by the second session):** start a new session with "Continue phase P09". Done and pushed on branch
  `claude/p09-crafting`. Task 3 was closed later in this session (see
  the vendor review below). Settings page (task 11): store characters, not a flat list: a
  setting `characters` = `[{name, house_id, professions: [{id, skill}]}]` (the user's
  three characters are in "User answers"), with the crafting job reading the union, so
  P09B only moves it into per-user tables. Left: task 8 Crafting page and recipe detail (`/crafting`, `/crafting/:id`: table with the
  filters of spec 08 section 5, detail with reagent table and make-or-buy from
  `details.reagents[].options`, cost curve from `details.curve`, shopping list copy,
  cooldown marker, payback), task 9 Item page "Made by" / "Used in" (`GET
  /api/items/{id}/recipes`), task 10 dashboard plan craft list (`/api/plan` already
  returns `crafts`), task 11 Settings page fields (`professions` as `[{id, skill}]`,
  `allow_subcraft`), task 12 sanity review, screenshots in `docs/plan/screens/P09/`
  (seed: `tests/craft_seed.py` has the spec 08 example as rows; a `tests/seed_crafting.py`
  for the page checks is still to write), then the PR and deploy notes.
  Built: migration `0009_crafting` (`profession`, `recipe` with `status`, `product_by`,
  `flags`; `recipe_reagent`; `craft_calc`), `fah.metadata.recipes` (walk, `parse_recipe`,
  overrides, `load`, `coverage`), `recipe_overrides.yaml` (empty), weekly refresh after the
  daily job in the worker, `fah.strategy.crafting` (`acquire`, `recipe_cost`, `evaluate`,
  `conservative`, `craft_opportunity`, `shopping_list`), `fah.strategy.craft_job` (job
  `crafting` after opportunity generation, home house), `fah.api.crafting`, crafts in
  `/api/plan` (they share the budget), settings `professions` and `allow_subcraft`.
  Flip generation no longer deactivates `craft` rows.
  Tests: 398 backend. Every row and output of the spec 08 worked example (cost, duration,
  deposit, loss, revenue, profit per k; best_qty 5, 893, 447, q 0.9305, totals 13.12, 8.35,
  17.73; conservative 2,843, 2,035, 808) passed first time; no expected value changed.
  **Live API (2026-12-16):** 12 professions plus the test profession (skipped), one skill
  tier each, 2,494 recipes. No recipe has `alliance_crafted_item` or `horde_crafted_item`;
  183 have no `crafted_item` (180 enchants, 3 tinkers: status `service`). 9 recipes have a
  range yield (bombs and dynamite, e.g. 1 to 4), 29 yield 5, 8 yield 200. 30 Forever
  tailoring recipes list Greater Astral or Nether Essence with quantity 0 (flag
  `zero_qty_reagent`; not counted as a cost). Checked on Wowhead (spells 1257406 Pristine
  Gown, 1257450 Nethergeld Shoulders): the essence is not a reagent there, and the products
  bind on pickup, so these recipes never sell anyway.
  **Cooldowns (user asked to check on Wowhead):** 14 overrides in
  `recipe_overrides.yaml` from the Forever spell tooltips (see FACTS.md); Forever's
  transmute cooldowns are much shorter than Classic's.
  **Coverage (task 2, dev database with every product and reagent backfilled):**

  | Profession | Recipes | Services | With product | Product and reagents named | Calculable |
  |---|---|---|---|---|---|
  | Alchemy | 196 | 0 | 196 (100.0%) | 181 (92.3%) | 196 |
  | Blacksmithing | 507 | 0 | 507 (100.0%) | 440 (86.8%) | 507 |
  | Cooking | 132 | 0 | 132 (100.0%) | 130 (98.5%) | 132 |
  | Enchanting | 262 | 180 | 82 (100.0%) | 61 (74.4%) | 82 |
  | Engineering | 275 | 3 | 272 (100.0%) | 252 (92.6%) | 272 |
  | First Aid | 32 | 0 | 32 (100.0%) | 32 (100.0%) | 32 |
  | Fishing | 3 | 0 | 3 (100.0%) | 3 (100.0%) | 3 |
  | Herbalism | 3 | 0 | 3 (100.0%) | 3 (100.0%) | 3 |
  | Leatherworking | 593 | 0 | 593 (100.0%) | 515 (86.8%) | 593 |
  | Mining | 17 | 0 | 17 (100.0%) | 17 (100.0%) | 17 |
  | Skinning | 3 | 0 | 3 (100.0%) | 3 (100.0%) | 3 |
  | Tailoring | 471 | 0 | 471 (100.0%) | 421 (89.4%) | 471 |

  Every profession has a product for 100% of its non-service recipes, so the Wowhead
  spell-tooltip fallback was not needed and not explored. No unresolved recipe matches a
  traded item; no override was needed. The "named" gaps are 263 items unknown to both
  Blizzard and Wowhead (253 products, 16 reagents in 99 recipes): content not in the game
  yet (ids 211xxx to 236xxx); those recipes show `no_market` or `incomplete`. Enchanting's
  74.4% is item metadata, not recipe coverage. The recipe load queued 2,277 new items;
  the backfill took about 25 minutes in the session (the VPS worker drains them under its
  hourly caps, or run `fah items backfill`).
  **Vendor review (task 3), waiting for the user:** `docs/plan/vendor-review-P09.md`
  lists 194 reagents (119 listed above three times the API list price, 75 not listed on
  house 111, mostly raid materials not released yet). The API's list price exists for
  nearly every item, so the rule flags many non-vendor goods; the user marks the real ones.
  Wowhead was tried for 20 likely ones: the item pages load, but the fetch drops the
  "Sold by" rows (no vendor, price or stock). Only zone-level "Vendor Locations" text
  showed for Rhapsody Malt, Pristine Scale and Drinkable Stratholme Holy Water. Light
  Feather showed nothing, although reagent vendors sell it in Classic, so "nothing shown"
  does not prove an item has no vendor. `vendor_items.yaml` stays unchanged until the user
  confirms.
  www.wowhead.com refuses requests from the session (CloudFront 403), so the "Sold by" tab
  must be read by the user. Drinkable Stratholme Holy Water (user's screenshot,
  2026-12-16): sold by three Argent Dawn quartermasters, unlimited, stack of 10, for 1 of
  a currency item (not gold) and with a reputation requirement, so it stays off the list
  (`vendor_items.yaml` is for items bought with gold, open to anyone).
  Rhapsody Malt (user's screenshot): Alliance innkeepers and general supplies in Dun
  Morogh, Loch Modan and the Hinterlands, unlimited, 47c to 52c by vendor (likely
  reputation discounts); added to `vendor_items.yaml` at the API price of 50c (loads
  cleanly: 32 items). Pristine Scale (user's screenshot): sold only by Mister Graphed,
  Agent of the Black Market (Riverglades), unlimited, for 45g each, against about 83s on
  the auction house; not a supply option, left off. Light Feather: no vendor in Forever
  (user's check), left off. **Task 3 closed:** the four Wowhead-suggested candidates were
  checked by the user; one added. The rest of the 194-row list was not gone through row by
  row; the user can still flag items from it.
  **Timing:** all 2,311 calculable recipes with synthetic 40-level books for every item
  and 100 sold a day: 0.4 s (0.7 s with sub-crafts over six professions); on the dev
  dataset the job takes 0.2 s in all.
  **Sanity review (task 12):** the dev dataset has no fair values (9 hours, tier D), so
  every recipe there is `no_market`; the review needs VPS history (tiers A to C), as P08's.
  **Decisions recorded in spec 08:** craft opportunities also need the product to pass
  spec 07's flip eligibility (tier allowed by the risk profile, 5 days seen, not a falling
  knife) and, when professions are set, the recipe's profession; `max_buy_price` of a
  craft row is the highest limit price of its shopping list; ties between sources go
  vendor, auction house, craft; a reagent needed directly and inside a sub-craft is costed
  from the bottom of its book twice (version 1).
  **Deploy (after the whole phase):** standard update (applies migration 0009), then
  `docker compose -f deploy/docker-compose.yml exec worker fah recipes load` and
  `... exec worker fah items backfill` (or let the worker drain the 2,300 new items).

- **2026-12-16, P08 third session (task 13, tooltips; phase done).**
  Built: migration `0008_tooltip` (`item.tooltip`, `tooltip_status`, `tooltip_at`;
  `bonus_suffix.tooltip`, `tooltip_at`; Wowhead-sourced items filled from `raw` by the
  migration), metadata step 3 `run_tooltips` (after suffixes, before icons, in the same
  Wowhead budget), the suffix step also stores the `?bonus=` tooltip and re-fetches keys
  named before 0008, `fah items tooltips` (one-off backfill), `fah.metadata.tooltip.sanitize`,
  `GET /api/sku/{id}/tooltip`, the hover card in `ItemLink` with CSS in `index.css`.
  Tests: 360 backend (sanitiser on scripts, event attributes, `href`, comments, a real
  tooltip; job for both sources, budget, failure retry, bonus re-fetch keeping the name;
  endpoint: suffixed, plain, other item, none), `flips.cjs` check 8 (hover shows the
  item's tooltip and a suffixed sku's `?bonus=` one; none for an item without).
  Screenshot `docs/plan/screens/P08/tooltip-1440.png` (fixture tooltip on a synthetic item).
  Added after the merge (user request): the Item page header shows the tooltip on hover
  of its icon and title (`ItemTooltipHover`); screenshot `tooltip-item-1440.png`.
  **Limitation:** one `?bonus=` tooltip per key, fetched for its sample item, so only skus
  of that item show the suffix stats; every other suffixed sku shows its item's tooltip
  and the line "Random suffix of X: its stats are not shown". A tooltip per suffixed sku
  would be about 40,000 Wowhead calls (11 h at one a second); ask the user before doing it.
  **Backfill size on the VPS:** about 4,600 Blizzard items plus the bonus keys already
  named (about 80 min with `fah items tooltips`); the worker alone would take about 8 h
  under its 600 an hour cap.
  **Deploy:** standard update (`git pull && docker compose -f deploy/docker-compose.yml up
  -d --build`, which applies migration 0008), then `docker compose -f
  deploy/docker-compose.yml exec worker fah items tooltips`; then set `budget` 3000000
  and `risk_profile` conservative on the Settings page.
  **Open acceptance item:** the twenty-opportunity sanity review (see the second session's
  entry) waits for a week of VPS history.

- **2026-12-16, P08 second session (tasks 8 to 12).**
  (Resume note done: task 13 followed in the third session.)
  Built: Flips page `/flips` (tabs All, Dip buy, Cross-house, Vendor flip, Cycle trade with
  counts; filters house, confidence, item name, all in the URL; columns as in the phase
  file; a row click expands the plan: sentence "buy up to N at or below X on H ... list at
  Y for D on H", expected and conservative profit, days to sell, sale chance, deposit,
  the conservative case, reasons (fair value and z, cheap units at or below the limit,
  units ahead, sold per day, regime, cycle and sell window), flags in words, travel note
  for routes; snapshot age per house in the header and a warning when a house the listed
  plans use is stale; "Copy shopping list"). Dashboard: daily plan card (totals,
  buy list with the same expandable plan and a "resized" marker for re-planned rows,
  skipped counts, shopping list; "set a budget" when the budget is 0). Item page:
  Opportunities card under the price chart; the order book draws the break-even of the
  cheapest unit and the buy limit of an opportunity on that house. Explain page
  `/help/how-recommendations-work`, linked from Flips, the plan and the Item card.
  `DataTable` gained `renderExpanded`, `getRowId` and `toolbar`. Planner `details` carry
  `units` (units at or below the limit). `GET /api/sku/{id}/book` returns `cut_bps` and
  `break_even` (`fees.break_even` of the lowest price).
  **"I bought this"** is shown disabled ("arrives in P10"): the trade form is P10's.
  **Checked:** 353 backend tests (db on PostgreSQL 16), 26 vitest, `frontend/e2e/flips.cjs`
  (7 checks on the synthetic house of `tests/seed_flips.py`: a dip and a vendor flip,
  budget 2,000 g, aggressive). Screenshots in `docs/plan/screens/P08/` (Flips, expanded
  plan, dashboard, item, help at 1440 and 390 px; items named "Synthetic ...").
  **Sanity review (task 11), not complete:** the dev dataset has 9 hours, so every sku is
  tier D and only vendor flips exist: generation emitted two. Both checked by hand and
  right: Runecloth on Alliance (39 listed at 2s 23c, next level 4s 83c, vendor pays 4s:
  profit 39 x 400 - 8,697 = 6,903, conservative floor(0.6 x 6,903) = 4,141, score 1.905)
  and Silk Cloth on Blackwater (130 at 1s 03c, vendor 1s 50c: 6,110 and 3,666). Generation
  on the dev dataset takes 0.6 s for all three houses. The twenty-opportunity review needs
  VPS history with tiers A to C (from about a week of data): run on the VPS
  `docker compose -f deploy/docker-compose.yml exec worker fah opportunities`, then take
  the top twenty of `/flips` and check each against its Item page (cheap against its week?
  quantity sane against sales per day?). Record it here; it is an open acceptance item.

- **2026-12-16, P08 first session (tasks 1 to 7 of 13).**
  **Resume:** start a new session with "Continue phase P08". Done and committed on
  branch `claude/cool-goldberg-l81t80`: task 1 fees, task 2 flip planner, task 3
  confidence and score, task 4 strategies, task 5 generation job, task 6 allocator,
  task 7 endpoints. Left: task 8 Flips page, 9 dashboard plan, 10 Item page
  (opportunities for the item and the break-even line on the book; use
  `/api/opportunities?sku=` and `fees.break_even`), 11 sanity review on the dev dataset
  (`fah opportunities` after `scripts/seed-dev.sh`; note the dev dataset has 9 hours, so
  every sku is tier D and only vendor flips can appear: say so in the review and check
  those, or the review waits for VPS data), 12 explain page, 13 tooltips; then
  screenshots, STATUS and the PR.
  Built: `fah.strategy.fees` (spec 05 complete; `sale_plan` chooses the duration),
  `settings` (`StrategySettings`, profiles, `from_rows` reads `risk_profile` and
  `budget` from `setting`), `planner` (`plan_flip` returns `FlipPlan` or `Reject(reason)`,
  `eligible`, `confidence`, `score`), `strategies` (`dip`, `route`, `vendor`, `cycle`,
  the `Opportunity` row, realm-time window helpers), `generate` (pure `generate` plus the
  db layer, `run_house`, `run_generation` in the worker after the statistics job,
  `replan` for the allocator, `prune` in daily maintenance), `allocator`, API module
  `fah.api.opportunities`; migration `0007_opportunity`; CLI `fah opportunities`.
  Tests: 350 backend (db tests on PostgreSQL 16): every spec 05 table row, the break-even
  and deposit properties, the spec 07 worked example at every step with its confidence
  0.4371 and score 0.0853 (all passed first time, no expected value changed), the vendor
  example, eligibility per rule, budget, position, max-cost, falling knife, days to sell,
  conservative loss, empty and single-unit books, cycle windows across DST, allocator
  walk, sku-once, class cap and re-plan, generation replace and prune, both endpoints.
  **Timing:** generation on a synthetic house of 32,000 skus all tiers allowed (book of
  96,000 levels, aggressive profile, 2 cores): 3.0 to 4.6 s for house 111 (load 0.5 to
  0.8, generate 2 to 3, write 0.5), 2.3 s for 117; peak RSS 171 MB. Target one minute.
  Not yet measured with 7 days of `sku_hour` (the 7-day sold sums); expect seconds.
  **Houses:** dip and cycle on the home house; vendor flips on the home house and
  Blackwater; routes home to Blackwater and back; nothing on the other faction's house
  (spec 07 section 4 "As built"). A run for a house deactivates every active row whose
  buy or sell house is that house.
  **Added to P07's output:** `sku_stats.forecast.level` (spec 02 section 3), the level `l`
  cycle trades price from; written by the next hourly statistics run after deploy.
  **Today on the VPS** every sku is tier D (rates need 48 covered hours, tiers A to C
  need history): expect only vendor flips until tiers appear; the conservative profile
  needs tier A.
  **FACTS.md C2 settled (2026-12-16):** the user read the deposits in game (5%, 20%, 60%
  for 2 h, 8 h, 24 h); the code was already right, no change.

- **2026-12-16, P07 (code done; tasks 6 to 8 in the second session).** Built: endpoints
  `GET /api/sku/{id}/seasonality` and `/forecast` (module `fah.api.analytics`); `sku_stats`
  joined into market rows (filters `max_z`, `tier`, `cycle`; sorts `fv`, `z`, `tier`,
  `seas_amp`) and into sku detail (`analytics`). Item page: tier, z and regime chips, fair
  and conservative value, fair value line and band on the price chart, the 7x24 heat map
  with the windows outlined, consistency and the tradable badge, the forecast fan with a
  table, or the "no forecast skill" note and the naive band. Market page: columns fair
  value, z, tier and cycle swing, presets "Cheap against fair value" and "Strong weekly
  cycle", a Tier filter. As built: spec 09 section 2 "As built in P07".
  **Checked:** 279 backend tests (db tests on PostgreSQL 16; new `tests/test_api_analytics.py`
  includes the two-days-of-data sku: no fv, z, regime, seasonality), 20 vitest tests,
  `frontend/e2e/analytics.cjs` (6 checks on the synthetic house) and `market.cjs` (all
  P06 checks, dev dataset). `fah stats --all` on the dev dataset: 3.0 to 3.4 s per house
  (all tier D with 9 hours, no profiles). Screenshots in `docs/plan/screens/P07/` from
  `tests/seed_screens.py` (items named "Synthetic ..."): weekly cycle (raid evenings
  Wednesday and Sunday), daily cycle only, not enough history, and the Market page with
  both presets, at 1440 and 390 px.
  **Fixed after CI failed on PR 20:** PostgreSQL returns `timestamptz` in the session's
  zone; CI and the official Docker image use `Etc/UTC`, which polars refuses to compare
  with the `UTC` columns, so the statistics job crashed there (it passed locally, where the
  dev database used `UTC`). `as_of` is now made UTC in `build_grid` and `run_house`, and
  `scripts/dev-db.sh` runs PostgreSQL with `timezone=Etc/UTC` like production.
  **Fixed (P06 bug):** `DataTable`'s `initialHidden` was handed to TanStack as visibility
  (true = visible), so the iLvl column and the phone layout's hidden columns were shown.
  **Note for the forecast:** a sku with only two days still gets a forecast when its
  pooling group (house, tier, class) has 200 residuals (spec 06 section 5 as written);
  without skill the page shows the naive band. The naive band's median can lean with a
  trend, because its quantiles come from past naive residuals; the page makes no
  directional statement there.
  **Deploy:** standard update, then `docker compose -f deploy/docker-compose.yml exec
  worker fah stats --all`. Check: an Item page shows chips (tier D everywhere for a few
  days is expected: rates need 48 covered hours) and the Market presets load.
  **VPS deploy 2026-12-16 (user):** `fah stats --all` with about 2 days of history:
  house 111 339 s (31,975 skus, full residuals 331 s, 927,953 cache rows), house 114
  321 s (29,104 skus, 315 s, 814,521 rows), house 117 81 s (6,930 skus, 79 s, 169,695
  rows). Every sku tier D, no seasonal profiles; 54,308 forecasts from pooled residuals.
  Worker `memory.peak` 610 MB (limit `1200m`). **Watch it** after the Mondays
  2026-12-21, 12-28 and 2027-01-04; above 900 MB, raise `mem_limit` to `1500m` or
  recompute the residuals in smaller batches. The Monday full recompute (about 12 min
  for the three houses) holds polling for that time; the daily A/B recompute and the
  hourly run take seconds.
  First session's notes (tasks 1 to 5, commits on branch `claude/vigilant-allen-3s5c2c`):
  pure functions `fah.analytics.series`, `stats`, `seasonality`, `forecast`, `quality`
  with every spec 06 example, the synthetic seasonality tests and leak tests (42 tests);
  migration `0006_analytics` (`sku_stats`, `seasonal_profile`, new `seasonal_summary`);
  `fah.analytics.stats_job` (hourly run per house after each new snapshot, wired into
  the worker after the rates refresh; daily seasonality and residual recompute; weekly
  `forecast_quality` diagnostic); residual cache as Parquet per house; CLI `fah stats`,
  `fah model-quality`; `tests/synth_house.py` seeds a synthetic house; db test
  `tests/test_stats_job.py` (includes the two-days-of-data sku: no statistic shown).
  **Measured** (synthetic VPS-sized house in the session, 2 cores via `taskset`: 24,000
  skus of which 17,578 listed now, 4,000 with 40 days of history, 4.8 M `sku_hour` rows):
  hourly run 8 s (load 1.3, `sales_rates` 1.9, fair value 0.2, forecast 4.1, write 0.7),
  peak RSS 860 MB; daily run with seasonality (4,000 profiles, 15 s) and the A/B residual
  recompute (2,890 skus, 29 s) 50 s; Monday's full recompute of every sku 168 s, peak
  RSS 1.37 GB; `model-quality` 1.4 s. Targets (hourly 2 min, daily 15 min) met. Peak
  memory was 2.9 GB before the cache got compact types: **watch the worker's memory on
  the VPS** (`docker stats`) after the first Monday run. Residual cache 100 MB per house
  of that size. Synthetic band coverage 78% to 82% for every tier and horizon (factor 1).
  **Tier thresholds:** unchanged defaults (`stats.TierThresholds`); not yet user
  settings, only a dataclass passed to `liquidity` (spec says "settings": P08 or the
  rest of P07 may expose them).
  **Deviations and decisions** are recorded in spec 06 section 7 and spec 02 section 3
  (residual cache storage, `seasonal_summary`, `forecast.naive`, 7-day profile segments
  in the recompute, skill and calibration method).
  **Real-data checks wait for history:** collection started 2026-12-15. Weekly profiles
  need 21 covered days (from about 2027-01-05), daily ones 10 (about 2026-12-25), slopes
  14 days, own residuals about 3 days of forecasts, the skill window 7 days of resolved
  forecasts. Task 9 and the 70% to 90% tier A coverage check: from about 2027-01-12.

- **2026-12-16, item tooltips decided (P08 task 13, nothing built).** The user wants item
  tooltips on the site and chose stored Wowhead tooltip HTML with our own CSS over
  Wowhead's `tooltips.js` (third-party script in the browser, global CSS that restyled our
  page in a test, links must use Wowhead URLs). State today: `item.raw` holds the full
  tooltip document only for the 3,216 Wowhead-sourced items; the 4,589 Blizzard items hold
  Blizzard's document (no tooltip HTML), and `bonus_suffix` keeps only the suffix name, not
  the `?bonus=` tooltip. To do (spec 01 section 5 "Tooltips", spec 09 section 2): fetch and
  store the tooltip HTML for every item and one per bonus key (about 4,700 extra Wowhead
  calls: about 80 min as a one-off backfill, about 8 h under the worker's 600/h cap),
  serve it with the item, and render it in the item-link component with CSS for the
  `q0`-`q5`, `q`, `whtt-sellprice` and `money*` classes. A test render of items 19019 and
  14176?bonus=12742 matched Wowhead's own tooltip with about 20 lines of CSS. Untrusted
  HTML: sanitise before inserting (allow only tables, `b`, `br`, `span`, `div`, `a`,
  `class`). Scheduled as the last task of P08 (user, 2026-12-16).

- **2026-12-16, snapshot gap investigated (no phase).** Three-hour gap in all six streams on Wednesday 2026-12-16: last snapshot 01:03 UTC, next 04:02 UTC. The worker ran normally (20 to 50 `poll` jobs an hour, all `ok`, every stream answered 304 Not Modified, no errors, no restart; daily maintenance at 04:01 UTC took 2.9 s). Blizzard published nothing during that time; their page listed WoW Forever EU maintenance 16/12/2026 03:00 to 04:00 (time zone not shown). Missed snapshots cannot be fetched later. Consequences for later phases: (1) expect a gap of about 2 to 3 hours every Wednesday morning; (2) the flows computed across a gap cover the whole gap (here 3 h), so P07 sales rates and hour-of-week bins must weight by the real interval (`snapshot.ts - prev_ts`), not treat it as one hour, and must not read the missing hours as zero sales; (3) after maintenance the publishing minute can move (:03 to :02:30 here); `next_poll_at` already follows the newest snapshot.

- **2026-12-15, P06 (done).**
  **VPS check 2026-12-16 (user):** deployed; three items the user knows opened on the
  Item page, lowest price matches the game within the snapshot age. All P06 acceptance
  criteria met. (Item names were not reported.)
  Built: migration `0005_market_ui` (`sku_latest`, `watchlist`, `pg_trgm` and the GIN
  name index, `sales_rates` rewritten for speed), `fah.analytics.latest`
  (`refresh_stream` in the pipeline, `refresh_rates` / `run_rates` as worker job `rates`
  after each poll), `fah.api.market` (search, market, market/classes, sku detail,
  history, book, houses, watchlist), `fah.strategy.fees` (`cut`, `proceeds`, spec 05
  section 1 with its table as tests), CLI `fah latest`, `Server-Timing` on every API
  response. Frontend: Market page, Item page, `ItemSearch`, `ChangePct`, the "est."
  popover with the spec 04 section 8 biases. `import-dev` now rebuilds `book_level` from
  the newest normalized snapshots and fills `sku_latest`, so the dev stack has a book.
  **`sku_latest` definition:** spec 02 section 2 (columns, the 90-minute comparison rule,
  how prices and rates are refreshed).
  **Deviation (performance):** the phase put the whole `sku_latest` refresh in the
  pipeline. On a VPS-sized synthetic house (45,000 skus, 7 days, 7.56 M `sku_hour` rows)
  that took 14.5 s for the auctions stream, almost all in `sales_rates`, whose
  first-row subquery ran per transition row (18 s per house). Now: `sales_rates` looks
  the first row up once per sku (same results, 5 s); the pipeline refreshes prices and
  comparison prices only (1.2 s and 0.3 s) and carries the rates over; the worker
  refreshes rates once per house after a poll with a newer snapshot (4.1 s per house).
  On the VPS, watch `fah status` (pipeline seconds now include `latest`) and the
  `rates` job durations on the System page; expect a few seconds each on 2 cores.
  **Measured response times:** dev dataset (1,166 `sku_latest` rows): market 5 to 9 ms,
  history 4 ms, sku detail under 25 ms. Synthetic VPS-sized house: market 17 to 97 ms
  (target 300), history 5 to 9 ms (target 200), search 55 ms. **No index added** beyond
  `sku_latest (house_id, kind)` and the trigram index (spec 02 section 6).
  **Checked in the session:** 231 backend tests (db tests on PostgreSQL 16), including
  every P06 endpoint (filters, sort, paging limits, unknown ids, empty results) and
  `tests/test_devdata_pages.py`, which compares the item page numbers with direct SQL
  for three dev-dataset skus picked by role (the most listed commodity, a gear sku with a
  sibling variant, the sku with the fewest hourly rows). CI fetches branch `dev-data`
  into `data/export/dev` so this test runs there too (the db job allows no skips). 13
  frontend tests. `frontend/e2e/market.cjs`: 12 page checks pass. Screenshots in
  `docs/plan/screens/P06/` at 1440 and 390 px.
  **Fixed from P05:** item icons were requested as `/icons/{icon}` but the files are
  `{icon}.jpg`; every icon would have shown the placeholder (`iconUrl` in `ItemLink`).
  `screens.cjs` now keeps `=` inside page URLs and answers `/icons/**` with the
  placeholder (icons are not in the dev dataset).
  **Dev dataset is thin for P06:** 9 covered hours, so every rate, 24 h and 7 d change
  shows "not enough history" in the screenshots, and only 5 skus carry a bonus key.
  Republishing it from the VPS (`deploy/publish-dev-data.sh`) once a few days are
  collected would give P07 real rates to work with.
  Things the next sessions must know:
  - Market rows are listed skus only. A sku that sold out is absent from `sku_latest`
    but its Item page still works (`last_seen`, history).
  - Items named only by Wowhead (most random-suffix gear) have no class or subclass, so
    the class filter never matches them; filter by type `gear` and name instead.
  - The `tier` market parameter of the original spec 09 row is P07's (with fair value
    and z); P06 added `kind`, `subclass` and `watch` instead.
  - Shared frontend pieces added: `ItemSearch`, `ChangePct`, `iconUrl`, `formatRate`,
    `formatDays`, `SALES_BIASES`; P06 query hooks in `src/lib/queries.ts`. The Item page
    has dashed `data-slot="P07".."P10"` notes where later sections go.

- **2026-12-15, P05 (done).**
  **VPS check 2026-12-16 00:25 UTC (user):** deployed, logged in over
  `https://fah.<tailnet>.ts.net`; the Dashboard shows six streams, all 21 minutes old
  (snapshots 00:03/00:04 UTC, 11 each in 24 h, flows on), collector healthy, 0 failed
  jobs, disk 20% used (46.8 GB free of 61.7 GB), database 379.4 MB, archive 113.8 MB.
  Item coverage on the VPS: 99.81% of listed quantity named, 7,871 items, 51,786 skus,
  88.4% of skus named (the open P03 number; the Wowhead backlog was still draining).
  `docker stats --no-stream`: caddy 13 MiB, api 80 MiB, worker 88 MiB, db 438 MiB;
  **total about 619 MiB**, well under 3 GB. All P05 acceptance criteria met.
  Built: `fah.api` (`app.create_app`, `auth`, `common`, `routes`, `usersettings`), CLI
  `fah api` and `fah set-password`; endpoints health, login, logout, session, houses,
  settings, diagnostics, jobs, system (spec 09 updated with what each returns). Frontend
  in `frontend/`: Vite, React 19, TypeScript 6, Tailwind 4, shadcn/ui-style primitives
  in `src/components/ui/`, TanStack Query 5 and Table 8, React Router 7, ECharts 6
  (lazy chunk), sonner toasts. Pages Login, Dashboard, Settings, System, hidden
  `/dev/components`; the navigation lists Market to Model as disabled ("soon").
  Deploy: `api` and `caddy` services, `Dockerfile.caddy` (Node build stage, Caddy
  2.11.9 with `caddy-ratelimit` v0.1.0), `Caddyfile`, `tailscale serve` in
  `bootstrap.sh`. CI has a frontend job.
  **Hostname decision:** HTTPS by `tailscale serve` at `https://fah.<tailnet>.ts.net`,
  forwarding to Caddy on `127.0.0.1:8080` (spec 10 section 3). No firewall change.
  **Checked in the session:** 205 backend tests (db tests on PostgreSQL 16) and 10
  frontend tests; the real `deploy/Caddyfile` validated with a locally built Caddy and run
  against the dev stack: security headers, SPA fallback, immutable `/assets`, `/api`
  proxy with `X-Real-IP` from `X-Forwarded-For`, API lockout after 5 failures, Caddy's
  own 429 on the 11th login post in a minute, and every page under the CSP without a
  console error. Screenshots of real seeded data (dev dataset, 60 snapshots) are in
  `docs/plan/screens/P05/`. The API process idles at about 92 MB RSS.
  **Not checked:** the Docker images were not built here (Docker Hub limits in cloud
  sessions, see P02); their parts were (npm ci and build, xcaddy build, `caddy
  validate`, `docker compose config`). The first build on the VPS compiles Caddy (a
  few minutes, about 1 GB of Go cache in the build stage; it is discarded).
  Things the next sessions must know:
  - Shared components to reuse (all in `frontend/src/components/`): `GoldAmount`
    (copper in, `signed` for profit), `ItemLink` (sku id, name, quality, icon file name,
    suffix; links to `/item/:skuId`), `SnapshotAge` (pass `snapshot_ts`), `ConfidenceMeter`,
    `Estimated`, `NotEnoughHistory`, `DataTable` (client mode, or `server` for paged
    endpoints: map TanStack sort ids to the endpoint's `sort` names), `Chart` (ECharts
    option in, theme applied), `PageHeader` in `Layout.tsx`. Format helpers
    (`formatGold`, `parseGold`, `formatTime`, ...) in `src/lib/format.ts`; API types in
    `src/lib/api.ts`; query hooks in `src/lib/queries.ts`. Add a page by adding a route
    in `App.tsx` and removing `phase` from its `NAV` entry in `Layout.tsx`.
  - Routes return `JSON(...)` (`fah.api.common`) rather than dicts so times keep the `Z`
    form; use `Page`/`page_params`/`paged` for list endpoints and `ApiError` for errors.
    New private routes go on `routes.private`; the auth test covers them automatically.
  - Item icons: the frontend shows `/icon-placeholder.svg` when an item has no icon or
    the file fails to load; production serves `/icons/<file>` from `data/icons`.
  - Icon files are not in the dev dataset, so local screenshots show placeholders.
  - `book_level` is not in the dev dataset either, so the Dashboard's coverage card falls
    back to the share of skus named.
  - Major versions pinned on purpose: TypeScript 6.0 (typescript-eslint does not support
    7 yet), TanStack Table 8 and React Router 7 (9 and 8 changed their APIs).

- **2026-12-15, P04 (code done; VPS validation pending).**
  Built: `fah.pipeline.lifecycle` (`transition`, `expiry_bounds`, `tighten`,
  `LifecycleParams`), `fah.pipeline.state` (state files with the snapshot time in the
  Parquet metadata), the pipeline's step 4 and 6 (`PIPELINE_VERSION = 2`), migration
  `0004_lifecycle` (`snapshot.lifecycle`, `sku_day`, `sales_rates()`),
  `fah.pipeline.replay`, `fah.analytics.rollup` (hourly job in the worker, retention guard
  in maintenance), `fah.analytics.diagnostics` (daily record in maintenance), `fah.devdata`,
  `deploy/publish-dev-data.sh`, the deploy key in `bootstrap.sh`, CLI `replay`, `rollup`,
  `diagnostics`, `export-dev`, `import-dev`; `fah status` shows pipeline and lifecycle
  seconds per stream.
  **In-game checks:** see "User answers". C1 needed one follow-up: the buy window lets
  the buyer pick a higher price, but the purchase still fills from the cheapest units up
  to it, so rule c stands. At the user's choice the commodity tolerance is a parameter
  (`COMMODITY_TOL`, default 0) and D2 decides on VPS data whether it changes.
  **Measured in the cloud session** (live snapshots 20:04 and 21:04 UTC 2026-12-15 of all
  six streams into a scratch database; one real transition):
  - Timing per snapshot, house 111 auctions (232,846 rows): whole pipeline 2.5 s, of which
    lifecycle 0.20 s, state write 0.02 s; commodities 1.0 s (lifecycle 0.12 s). Peak RSS of
    `fah poll-once` 447 MB. The 111 auctions stream has grown from 167,303 rows (P01) to
    232,846.
  - Replay: 1.2 s for two 111 auctions snapshots (about 0.6 s each); replayed rows were
    identical to live. Expect a few minutes for a three-day archive.
  - First transition class shares by quantity (111 auctions): sold 28.5%, cancelled 1.8%,
    ambiguous 41.4%, expired 28.3%. The high ambiguous share is the first transition's:
    every auction of the first snapshot is censored with bucket-wide bounds, so MEDIUM and
    SHORT ones are expirable. It should fall as tracked auctions replace censored ones;
    check it in the VPS diagnostics.
  - Dev export of 2 hours with `--top 400`: 1.1 MB, of which normalized snapshots cut to
    the exported skus about 0.95 MB for 12 snapshots. Projection for 21 days and 48 h:
    about 16 MB `sku_hour` plus 23 MB snapshots, about 40 MB. If the real export exceeds
    50 MB, use `--top 300` and record it.
  **Still to do on the VPS (task 11), in this order:** deploy; `fah replay --all`;
  `fah diagnostics` after three days of data (gate: D1 anomalies and D2 violations under
  5%; if not, stop and ask the user, do not tune); sanity check ten liquid commodities
  (days of supply = listed quantity / `sold_per_day` from `sales_rates`, plausible between
  an hour and a few weeks); `fah status` timing for 111/auctions (target under 20 s);
  deploy key added on GitHub, then `deploy/publish-dev-data.sh` (under 50 MB). Record all
  numbers here. Until replay runs, the first snapshot after the deploy has no flows (no
  state file yet), and older snapshots keep version 1 without flows.
  **Dev dataset published 2026-12-15 22:25 UTC** to branch `dev-data` (the first push
  failed on git's "dubious ownership" check, fixed in PR 9 by copying with `cp -R`):
  4.7 MB, 60 snapshots (13:03 to 22:04 UTC, all six streams), 60 normalized snapshots,
  651 skus, 11,841 `sku_hour` rows, 1,200 `sku_day` rows. Checked in a session:
  `fah import-dev` into an empty database works; all snapshots are pipeline version 2 and
  54 of 60 have flows (each stream's first has none), so the user's `fah replay --all`
  ran. Sales rates are still NULL (9 covered hours, 48 needed). Republish when later
  phases want more history.
  **VPS timing (acceptance met), `fah status` 2026-12-15 23:25 UTC, 23:04 snapshots, first
  live transitions after the replay (all six streams `flows`):** 111 auctions (245,796
  rows) lifecycle 0.40 s, whole pipeline 5.82 s; 114 auctions 0.33 s / 5.05 s; 111
  commodities 0.15 s / 1.95 s; 114 commodities 0.15 s / 1.97 s; 117 auctions 0.09 s /
  1.07 s; 117 commodities 0.12 s / 0.68 s. Limit 20 s.
  Disk on `/data` went from 13.7% used (22:26) to 20.0% (23:25), about 4.1 GB, while the
  database (371 to 398 MB) and the archive (107 to 119 MB) grew by tens of MB. Cause: the
  P05 image build. `docker system df` showed 7.2 GB of build cache (6.6 GB reclaimable;
  images 1.3 GB, volumes 0.8 GB); it lives under `/var/lib/containerd`, not
  `/var/lib/docker`. Advised `docker builder prune -f` and a BuildKit GC cap in
  `/etc/docker/daemon.json` (`builder.gc.defaultKeepStorage` 3 GB). P13 should put that cap
  into `bootstrap.sh` and the disk projection: every `--build` otherwise grows the cache.
  **Still open for P04:** `fah diagnostics` after three days (gate) and the ten-commodity
  sanity check.
  Things the next sessions must know:
  - Flows exist only where `snapshot.flows_done`; the first snapshot of a stream, any
    transition over 180 minutes and any transition after a lost or stale state file have
    NULL flows. `sales_rates` counts only `flows_done` transitions as covered hours.
  - A replay holds a PostgreSQL advisory lock per stream (`run.stream_lock_key`); the live
    pipeline returns `paused` and recovery picks the snapshot up on the next poll.
  - `sku_hour` rows for skus that left the book have `qty = 0`, `n_auctions = 0`,
    `n_bid_only = 0` and NULL prices; they exist only when a flow is non-zero.
  - Hourly retention is live: a `sku_hour` partition is dropped when wholly older than
    `HOURLY_RETENTION_DAYS` and every house-day in it has `sku_day` rows; refusals are in
    the maintenance job detail (`hourly_retention.refused`).
  - `sku_day` has no `sold_certain_qty` or `ambiguous_qty` (spec 02); sell-through over
    days must come from `sku_hour` (as `sales_rates` does).

- **2026-12-15, P03 (code done; VPS report pending).**
  Built: migration `0003_metadata`; `fah.metadata.parse` (pure parsers for Blizzard item
  and media, Wowhead tooltip, suffix title), `fah.metadata.wowhead` (1 request/s, generic
  User-Agent, two retries), `fah.metadata.icons`, `fah.metadata.job` (queue, items, suffix
  names, icons, `Budget`), `fah.metadata.vendor` + `vendor_items.yaml` (31 entries),
  `fah.metadata.coverage` (report and D3), `fah items backfill|show|coverage`. The worker
  runs the job after each poll until 30 s before the next one, capped at 2,000 Blizzard and
  600 Wowhead calls per UTC hour (`worker.HourlyCaps`), and loads the vendor list at start.
  D3 runs in the daily maintenance job.
  **Coverage (session backfill, live 17:03 UTC snapshots of all three houses, dev
  database, 2026-12-15 18:33 UTC):** 7,805 items, 45,301 skus, 8,941,037 units listed.
  Named: 100.00% of skus and of listed quantity (0 unknown). Vendor sell price: 99.99% of
  skus, 100.00% of quantity. By source: Blizzard 4,589 items / 6,046 skus / 8,721,227
  units; Wowhead 3,216 items / 39,255 skus / 219,810 units. **Blizzard has no document for
  most random-suffix gear** (41% of items, 87% of skus, but only 2.5% of listed
  quantity); those items have no class, subclass, item level or list price, only what the
  tooltip gives. Wowhead failed for 0 of 3,216 fallback requests (the stop-at-half rule
  was never near). D3: no item id in both streams of any house. Icons: all 7,805 items,
  2,102 distinct files, 8.3 MB in `data/icons/`. Suffixes: 103 of 103 bonus keys named,
  39,113 of 39,113 bonus skus. The full backfill took about 75 minutes at full speed
  (about 11,700 Blizzard and 3,300 Wowhead calls with vendor search).
  **The VPS number is still open:** after deploy the user runs `fah items coverage` after
  about an hour and the result goes here. Expect the first hour to cover the most-listed
  items: the worker's Wowhead cap (600/h) means the about 3,200 Wowhead items take about
  six hours, and the 2,000 Blizzard calls/h about 2.5 hours for items plus media calls for
  icons. Blizzard-known items keep flowing when the Wowhead calls run out
  (`items_deferred`, retried next hour).
  **Suffix names: automatic.** Wowhead's tooltip applies `?bonus=ID`, and the suffix
  depends on the bonus only, so one call per bonus key (103 keys across the three houses)
  names all 39,113 bonus skus (`bonus_suffix` table). No `suffixes.yaml` was created.
  Caveat: the names are Wowhead's for Forever's bonus ids and were not checked in game
  (12742 reads "of Frost Protection" but the tooltip shows +Stamina); one look at a
  suffixed item in game would settle it.
  **Vendor prices: trustworthy, no overrides.** The API's `purchase_price` is for a bundle
  of `purchase_quantity` (vials come in fives). Ten entries checked against Wowhead:

  | Item | id | list price / qty | unit price | API sell | Wowhead sell | unit / sell |
  |---|---|---|---|---|---|---|
  | Ice Cold Milk | 1179 | 125 / 5 | 25 | 6 | 6 | 4.17 |
  | Coarse Thread | 2320 | 10 / 1 | 10 | 2 | 2 | 5.00 |
  | Black Dye | 2325 | 1000 / 1 | 1000 | 250 | 250 | 4.00 |
  | Mild Spices | 2678 | 10 / 5 | 2 | 1 | 1 | 2.00 |
  | Weak Flux | 2880 | 100 / 1 | 100 | 25 | 25 | 4.00 |
  | Empty Vial | 3371 | 20 / 5 | 4 | 1 | 1 | 4.00 |
  | Leaded Vial | 3372 | 200 / 5 | 40 | 10 | 10 | 4.00 |
  | Salt | 4289 | 50 / 1 | 50 | 12 | 12 | 4.17 |
  | Silken Thread | 4291 | 500 / 1 | 500 | 125 | 125 | 4.00 |
  | Crystal Vial | 8925 | 2500 / 5 | 500 | 125 | 125 | 4.00 |

  Wowhead tooltips show no buy price, so the check is indirect: the sell prices agree
  exactly, and the unit price is about 4x the sell price on all 31 entries (2.0 to 5.17,
  the outliers being 1- to 2-copper items where rounding dominates). Without the division
  by `purchase_quantity` a vial would be 20x. Not checked: the in-game buy price itself
  and reputation discounts. Left out of the list until checked in game: Coal, Flask of
  Oil, Orange Dye, Pink Dye.
  **Pipeline timing:** unchanged by design (the job runs between polls, never alongside).
  Measured worst case, a full-speed backfill running in parallel: 111 auctions 2.8 s at
  18:04 against 2.0 s at 17:03 without it; other streams within 0.1 s.
  Other things the next sessions must know:
  - Blizzard icons are named by file data id (`data/icons/133849.jpg`), Wowhead ones by
    name; `item.icon_status` `missing` means show `data/icons/placeholder.jpg`.
  - `max_stack` is known only for Wowhead items; Blizzard items have `is_stackable`.
  - Vendor items are stored in `item` even if never listed (`first_seen` = load time).
  - Recipe tooltips carry the crafted item's tooltip too (P09 can read reagents there).

- **2026-12-15, P02 (done).**
  **Update 2026-12-15 13:50 UTC:** VPS reinstalled (Debian 13 BIOS image), bootstrap run,
  collector live, `fah status` clean, retention set (see "Data collection"). The first
  bootstrap run failed on the dpkg lock held by unattended-upgrades (fixed in PR 4: every
  `apt-get` waits up to 15 minutes). Still open: the user reports `fah status` after a few
  hours (expect consecutive snapshots, no gaps) and does C3.
  **Update 2026-12-15 16:15 UTC:** snapshot cadence measured (FACTS.md, D4): hourly at
  :03, nothing in between. The worker now polls every 20 s from a minute before a stream's
  next snapshot is due (newest ts + 1 h) until it arrives or 10 minutes pass, and every 3
  minutes otherwise (`poller.next_poll_at`, spec 01 section 2). New data reaches the
  database about 30 s after Blizzard publishes it instead of up to 3 minutes. Each fast
  cycle writes a `poll` row to `job_run` (about 3 to 5 extra rows an hour).
  Seen on the VPS at 17:00-17:05 UTC: 20-s steps from 17:02:31, all six 17:03 snapshots
  stored by 17:04:18, back to 3 minutes after.
  **Closed 2026-12-15 17:18 UTC:** `fah status` on the VPS shows five consecutive hourly
  snapshots per stream (13:03 to 17:03 UTC, 30 in all), no errors, disk 10.4% used,
  database 122 MB. C3 passed (exact match at 17:03, FACTS.md section 3). All acceptance
  criteria met.
  Things the next sessions must know:
  - Modules: `fah.pipeline.normalize` (spec 03 s1, raises `SchemaDriftError`),
    `fah.pipeline.metrics` (`book_levels`, `sku_metrics`, `buy_cost`, `buy_up_to`),
    `fah.pipeline.run` (`ingest`, `recover`, `PIPELINE_VERSION = 1`),
    `fah.collector.archive`, `fah.collector.poller` (`poll_all`, `collector_stale`),
    `fah.collector.maintenance` (`run_daily`, `daily_due`), `fah.worker`, `fah.status`,
    `fah.db.jobs` (`job` context manager for `job_run`, `record_diagnostic`).
  - Market price: the 1.5 sigma outlier test runs in float and is redone in exact
    integers for any sku within 1e-9 of the boundary (test `test_outlier_boundary_is_exact`).
  - Recovery: each poll first processes archived snapshots newer than the last processed
    one (norm Parquet, else raw JSON unless a `schema_drift` diagnostic exists for it).
    `If-Modified-Since` is the newest archived time, so a drifted body is not refetched.
  - The worker opens a fresh database connection every 3-minute cycle; SIGTERM finishes
    the stream in hand. Heartbeat file `data/state/worker.heartbeat` drives the compose
    health check.
  - `normalize_counters` diagnostics are written only when a snapshot has unknown keys,
    duplicate ids or auctions with quantity > 1. `modifiers` and `context` counts are in
    each `pipeline` job's detail (`normalize.with_modifiers`, `with_context`).
  - Hourly retention is a guard only: `apply_hourly_retention` refuses to drop anything
    until P04 builds and verifies `sku_day`.
  - Docker in a cloud session: `dockerd` starts, but builds need the proxy CA (the
    scratch Dockerfile copied `/root/.ccr/ca-bundle.crt`) and Docker Hub rate-limits
    `postgres:17`; the worker image was verified against the local PostgreSQL 16 instead.
    The committed Dockerfile is unchanged by this.

- **2026-12-15, P01 done.** Skeleton, `fah.config`, `fah.blizzard` (token cache, retries,
  rate limit, conditional GET), `fah migrate` with `0001_base`, `scripts/dev-db.sh`,
  `fah verify`, fixtures, CI. Every API row of FACTS.md section 2 is now `MEASURED` or
  left `COMMUNITY` with a reason; nothing contradicted the file. Things P02 must know:
  - **Publish minute:** :03 UTC in both runs (11:03 and 12:03). All houses within 11 s;
    117 first, 111 last. Both streams of one house share `Last-Modified`.
  - **House index path:** `/data/wow/ruleset/2/auctions/` and `/auctions/index` both
    work; `/auctions` without the slash is 404. Ruleset id 1 and 2 give identical data.
  - **Payload sizes** are in "Data collection" above; a large house is about 27 MB of
    JSON per hour (larger than FACTS' earlier 23 MB). Downloads take under 1 s.
  - **API surprises:** the ruleset index has no names (use `/data/wow/ruleset/{id}`);
    the auctions payload carries top-level `id`, `name`, `ruleset` and a `commodities`
    link besides `auctions`; commodity rows cap at `quantity` 10,000; item `context`
    is on about 28% of auction rows (spec 03's normalizer must accept and ignore or keep
    it); the profession index contains `2933 Test Profession [DNT]` (P09 must skip it);
    an item 404 has an empty body; names on `/ruleset/{id}` are plain strings while most
    other names are locale maps (`fah.verify.pick_name` handles both).
  - **Credentials:** the Blizzard client is saved as a network secret for
    `oauth.battle.net` on the user's *Default* cloud environment (this session could not
    move). A personal environment `forever-ah-eu-f` was also created for this repository
    (allowed hosts: oauth.battle.net, eu.api.blizzard.com, nether.wowhead.com,
    wow.zamimg.com); it does not hold the credential yet. Future sessions: either use
    Default, or pick `forever-ah-eu-f` and enter the credential there once.
  - The dev database (`scripts/dev-db.sh`) can stop when the container idles; just run
    the script again.

- **2026-12-15, planning.** Every worked example in specs 03 to 09 was recomputed twice,
  by the author's reference scripts and by an independent reviewer working from the
  prose alone; all values agree. The examples are authoritative: if code disagrees with
  one, the code is wrong. Where a formula could be read two ways the spec now states the
  reading (one cut rule in spec 05 section 1, arithmetic conventions in spec 07
  section 1, day and median conventions in spec 06). Nothing has been measured against
  the live API yet; that is P01.

## Deviations from the plan

- P18 (sessions A2 to C): built in one session before any evening of play, at the user's wish. So
  the fixtures of a real evening and the addon for every user moved to the new session C2.
  Corrected in the specs, because the first text could not hold: spec 12: merchant visits (`after`,
  `rise`, `fall`; a price proves no sale), the cost of a cancellation, `cast` and `made` in either
  order, the last moment of mailbox and bank, `/fah`; spec 13: which posting a letter belongs to
  (3.3, 3.4; the newest auction first, as check C4 measured, an id corrected also across visits,
  both ids of a mixed-up pair moved), crafts (3.6), merchants (3.7), units that a booking lacks
  (3.8), trades logged by hand (3.9), plans (3.10, with the `move` to the other house), "Undo" and
  "Put back" (4), the page and its texts (6), the limits of a file (1). Spec 02 has the three
  tables, spec 09 the page `/inventory/import`, "Copy for TSM", the trial, and that a purchase for
  the other house and its move are edited and deleted together, spec 10 the body limits, retention
  and backup, spec 07 section 6 the short sell list, spec 11 section 6 what one sale is for the
  sales check: all sales of a user, a house, an item and a price on one day count as one, because
  the letters of an evening are many and a sale typed by hand is one. Of spec 13 section 7
  everything is built except the auctions followed one by one through the archive, the sales check
  from the records and the use of what the report shows (session D).
- P16 (session 2), each written into its spec: unsold stock of a backtest is worth at most
  its fair value, not the lowest listing (spec 11 section 2 said "liquidation, spec 09");
  runs carry a simulator version and older ones are hidden; the track record is kept per
  home house and profile, not only per strategy and tier, is stored by an admin's command
  and never by itself, and switches a strategy off only with 30 finished trades; vendor
  flips get no factor; confidence is cut to 1.0; crafts get the factor when they are read
  (specs 07 and 08); tuning compares realized plus unrealized gain, leaves crafts out and
  measures `STALE_FILL` without vendor flips; the sales check uses the 24 hours before the
  logged time instead of the same interval, a price within 10%, and all users' sales of 60
  days together (spec 11 section 6 said "the user's own").
- P16 (session 1): units the backtest bought are taken off the recorded book, the price
  now and the 24-hour level are computed at every snapshot and not once a day, the column
  `window` is `span`, `--certain` is new (specs 11 and 02 corrected). The run on the VPS
  uses `docker compose run --rm`, not `exec`.
- P15 (session 4): **Discord has no shared channel any more** (the user, 2026-12-19):
  `DISCORD_ADMIN_WEBHOOK_URL` for built-in alerts and `DISCORD_USER_WEBHOOKS`
  (login=webhook pairs) for each user's messages; `DISCORD_WEBHOOK_URL` is not read
  (specs 09 section 4 and 10). A new feature inside a review phase, at the user's
  request. Also against the specs as they stood, each corrected in its spec: logout
  and disabling end sessions on the server and twenty wrong passwords a day lock a
  name (spec 09 section 1); dips and cycle trades for the home house only (spec 07
  section 4); units logged on a deal count for others up to its quantity (spec 07
  section 6b); NULLs sort last in both directions, `sku_history` without `from`
  answers the whole history, daily beyond the hourly retention (spec 09 section 1);
  the collector is stale per stream, also in the poller, `/api/health` and `fah
  status` (spec 01); an unprocessed raw body is kept up to 14 days, a live restore
  holds the backups until "restore OK" and moves replaced day files aside (spec 10);
  a waiting alert is not sent to Discord after two hours, the digest respects quiet
  hours, the built-in alert `retention_refused` (specs 09 section 4, 10 section 5);
  `gap_minutes` is rounded half up to whole minutes (spec 04 section 4, a sentence for
  what the code always did). Migration numbers 0021 to 0023 were set aside for fixers
  and not used: the next migration is 0022 (0021 came with PR 54).
- P15 (session 3): the phase takes four sessions, not three (usage limit, context).
  The log retention keeps more rows than the two rules the user approved (hand-off
  note; spec 02 section 7 and spec 10 section 5 say which). Spec 01: a `Last-Modified`
  in the future is refused, recovery handles three archived snapshots per stream and
  poll, an undecodable body is drift, a damaged normalized file is rebuilt from the raw
  body, a response has a total deadline of 120 s, one metadata run at a time. Spec 06:
  a stored price of 0 or less is no price, the daily run is due at 05:00 on the realm's
  clock on clock-change days, the hourly load for `vol`. Spec 10 section 1: when the
  heartbeat is written. No expected value of an existing example changed. `FACTS.md`:
  "newest first at equal price" carries its measured exceptions. The reviewers'
  reproductions are in the repository until session 4 (`docs/plan/review-P15-repro/`).
- P15 (session 2): spec 04 section 4 has a rule d (a re-posted lone listing is not a
  sale; agreed by the user, B-10) with a worked example; `PIPELINE_VERSION` 4. Spec 01
  section 4: a snapshot under 50% of the previous one's rows is schema drift (A-12).
  Spec 03 section 1: a price of 0 is no price. Spec 07 section 6: the stock held
  counts against the budget (agreed by the user), with two examples; section 6b says
  that a plan failing only at full size is not offered at a budget's size (D2-3, as
  built) and that a row carries the snapshot time of its buy house; section 7 and
  specs 02 and 09: "due" and data age per stream. Spec 06: the daily runs are marked
  when they finish; the tier thresholds are constants (the text said settings). Spec
  02 section 3: `sku_stats` also holds skus sold out this hour (the text said
  "listed"). Spec 08: stop reason `max_crafts`, a yield of 0 is refused, a missing
  profession or tier fails the load. No expected value of an existing example changed.
- P15 (after the deploy of PR 47): spec 01 section 4 on a repeated auction id says "one
  row per id is kept" (was "raises `schema_drift`", written in PR 47 on the evidence of
  the dev dataset alone and contradicted by the VPS archive); `FACTS.md` has the
  measurement. Two tests of PR 47 that pinned the refusal were rewritten to the
  measured rule.
- P15 (session 1, continued): spec 04 section 4 `expirable` is `exp_lo <= ts - EPS`
  (was `not (exp_lo > ts + EPS)`; agreed by the user, finding B-1), with five examples
  and a worked example for short auctions; the bracketed words of the section 6 example
  were corrected ("the window's other 8 hours are transitions without flows", was "8
  snapshots missed"; no value changed); section 7: a replay reads 30 hours before its
  range for the state only (was "the next one starts fresh"); a repeated auction id is
  `schema_drift` (spec 01 section 4). `POST /api/trades` refuses an opportunity of
  another sku or buy house (specs 07 section 6b, 09). Spec 01: poll steps while a
  recovery cannot finish, client error types, `FAH_HOUSES` check, the metadata rules
  as fixed (A-20 to A-33), the locale order as coded (`en_GB`, then `en_US`). Spec 02:
  indexes, keys and cascades as the migrations have them, migration order refusal.
  Spec 03 section 6 and spec 10: guarded worker steps, backup naming, what restore
  loads and skips, the 10 s lock wait of a retention drop. Not done as planned: C-6
  (the session-1 proposal was wrong, corrected design in the report), C-8 (decided by
  the user at 90 days, to build in session 3). Spec 04 section 4 rule c also gained the equal-price clause for commodities
  (B-9, agreed by the user): no later-posted listing of the sku at the same price is
  left with units.
- P15 (session 1): a snapshot whose rows all lose their price is schema drift (spec 01
  section 4 named only an empty list); the hourly rollup also recomputes older days that
  had a snapshot processed since its own last successful run, and hourly retention drops
  pieces oldest first only (spec 03 section 6); spec 01 section 2 now states the retries
  as coded (four tries, waits 2, 5, 15 s, statuses 429/500/502/503/504, `Retry-After` up
  to 300 s) and the archive's default retention as 14 days; the phase file's "Timing"
  date corrected to 2026-12-30. Open spec questions (B-1, B-9, B-10) wait for the user.
- P13 (second session): `sku_hour` in week pieces (migration 0016; spec 02 said monthly);
  `sku_day` out of the dump into per-day files, hourly files kept retention + 8 days
  (spec 10 said `sku_day` always in the dump and hourly files retention + 31 days);
  retention 70 / 14 and build cache 1 GB (user); API responses indented and request
  bodies parsed by the standard library (orjson advisories); request body limits;
  ASCII-only login lookup; specs 02 and 10 updated.
- P13 (first session): backups write `sku_hour` as per-day files and leave all its rows
  out of the dump (spec 10 said "except the oldest partitions"); the backup is its own
  job `backup` after maintenance; `fah backup`, `fah restore` and `deploy/restore.sh`;
  `postgresql-client-17` in the backend image (base `python:3.13-slim-trixie`) and in
  CI. Pipeline: invalid JSON in a 200 is not archived (fetched again). The api pool
  checks connections; abandoned `running` job rows are closed after 2 h. Login lockouts
  escalate and alert the admins (`login_lockout` event). Specs 09 and 10 updated.

- P12 (second session): `GET /api/help/values` (not in the phase design) carries every
  number of the help text, so the Markdown never types one; the feedback Discord line
  goes through the alert queue as a built-in `feedback` event; the report is also linked
  from the menu of every page; the dev dataset's worked example is a vendor flip (see
  hand-off). Seeds mark their accounts through the wizard (`tests.seed_onboarded`).
- P12 (first session): migration 0015 also creates the `feedback` table of task 9; the
  password change refuses the given password as the new one (422); `fah users --keep`;
  `options.profiles` in `GET /api/settings`; the readiness response carries `rules`; the
  readiness card has no "full confidence" line until P16 has a constant (specs 02 and 09
  updated).

- P14 session 4: on a phone the Item page's order book and statistics stay tables (they
  fit) instead of card lists, and the order book hides auctions and cumulative quantity
  there. Spec 09 section 2a says so.
- P14 session 3: the Dashboard's title is "Today's plan"; its per-stream data health table
  is a list behind "Streams" in the system strip, and the collector, coverage, disk and
  jobs cards are one line there. The plan's "Budget" figure is "of N" beside the capital
  used. The Market and Item pages have no search box of their own (the top bar's search
  replaces it). On the Item page the median price, hourly volatility and covered days
  moved from the header to Statistics, and the forecast table has no "At" column. Flips
  hides Return and Score until the user shows them. A 7-day line needs a day of prices.
  Spec 09 (pages table, sections 1 and 2a) says all of this.
- P14 session 2: the confidence meter shows the percentage instead of the words low,
  medium, high, and one accent colour instead of red, amber, green (spec 09 section 2a;
  glossary updated). Chart lines are smoothed monotonically, which spec 2a did not say.
  The phone's "More" is a sheet with the remaining navigation, not a page. Skeletons do
  not pulse (nothing loops). Spec 09 section 2a updated for all four.
- 2026-12-17: four phases added (P12 onboarding and help, P14 redesign, P15 review, P17
  closing pass), hardening moved in front of the backtest, the backtest renumbered P12 to
  P16 and the addon P14 to P18, all at the user's request (master plan section 4).
- 2026-12-17: public-domain mode prepared before P13 (spec 10 sections 1, 3, 8); plain
  DNS rather than Tailscale-only; Caddy health check moved to a port-8081 health site.
- P11: `alert_rule.user_id` NULL for built-in rules (seeded rows), new table
  `alert_state`, `alert_event` gains `user_id`, `kind`, `subject`, `attempts`, `sent_at`
  (spec 02); briefing times and quiet hours in the user's time zone (spec 09); new env
  `APP_URL`, `ALERT_TIMER` (spec 10, `env.example`).

- P10: trade side `move` with `to_house`, column `trade.batch`, tables `wallet_log` and
  `trade_advice`, `sku_day.close_min` (specs 02, 03, 09 updated); the wallet is a log, not
  a setting; extra endpoints `POST /api/trades/craft`, `GET /api/networth`,
  `GET/PUT /api/wallet`, `GET /api/trades/export`, `?user=` for the admin.

- P09B (second session): generation per house runs once per risk profile (three runs of
  the pure step, no budget), not once with the most permissive profile; per-user
  selection and sizing in the API (spec 07 section 6b, with the reason). Crafts follow
  the phase design (permissive, filtered per user). CSRF by a required request header
  plus an Origin check rather than a token (no server-side state; spec 09 section 1).
  `app_user.last_seen_at` defines "active" (the phase proposed "logged in within 7
  days"; sessions last 30 days, so the last login says little).
- P09B: `app_user.password_changed_at` and `character.position` (display order) beyond
  the phase design; the admin's own account cannot be disabled or demoted, and the last
  enabled admin stays (API and `fah users`); the System and Users routes render the
  not-found page for non-admins; `fah users enable` added; usernames 1 to 32 of
  `A-Z a-z 0-9 . _ -`. Specs 02, 09, 10 updated.

- P09: per-craft estimate at today's lowest listing (spec 08 section 3a), at the user's
  request; display only, not a recommendation.
- P09: cooldown recipes in sub-crafts gated by `cooldowns_ready` and `cooldown_cap`;
  recipe quantity capped by the cooldown; sourcing switches on the Crafting page; saving
  those settings recalculates crafting at once (specs 08 and 09 updated).
- P09: setting `characters` (name, house, professions) instead of a flat `professions`
  list (the user's request: several characters); `teaches` on `/api/items/{id}/recipes`;
  the Crafting page has no house selector (only the home house is calculated); copied
  shopping lists merge equal items and list vendor reagents after `# Vendor` (specs 08 and
  09 updated).
- P09: recipe statuses `service` (enchants, tinkers) and `no_reagents`, `excluded`; column
  `recipe.flags` (`zero_qty_reagent`), `product_by`, `loaded_at`; extra endpoint
  `GET /api/items/{id}/recipes` and filters `profitable`, `min_sold`, `q` on
  `/api/crafting` (specs 02, 08, 09 updated). Craft opportunities need flip eligibility
  of the product (spec 08 section 4 updated).

- P08: "Copy shopping list" adds a `# House` line before each house's items when the rows
  buy on more than one house (the phase asked for plain `Item; qty; max price` lines).
- P08: "I bought this" is shown disabled until P10 builds the trade form.
- P10: units bought by other users are matched by (buy house, sku, snapshot), not by the
  deal key the phase note named (spec 07 section 6b says why); crafts are not adjusted.
- P10: advice scores are computed from `trade_advice` and the ledger on request, not
  stored as separate pairs.
- P08: a suffixed sku of an item other than its bonus key's sample item shows its item's
  plain tooltip and names the suffix (stats not shown); see the P08 third-session entry.
- P08: the order book's "break-even line" is `break_even` of the cheapest listed unit
  (what you must list at to get back what it costs), plus the buy limit of an
  opportunity on that house.

- P07: the heat map shows the browser's time zone when it differs from realm time by
  whole hours (spec 09: the UI shows the user's time zone); bins stay realm time in the
  data. Extra market filters `max_z`, `tier`, `cycle` and a `seas_amp` sort for the
  presets (spec 09 updated).
- P07: test helpers `tests/seed_screens.py` (synthetic house for screenshots, not a test)
  and `SkuSpec.week` (weekday evening offsets) in `tests/synth_house.py`.
- P05: HTTPS by `tailscale serve`, not Caddy's own certificate; Caddy listens on HTTP and
  is published on `127.0.0.1:8080` only, so the phase file's "open ports 80 and 443" does
  not apply (spec 10 section 3 updated).
- P05: Caddy is a custom build with `mholt/caddy-ratelimit` (stock `caddy:2` has no rate
  limiter); `CADDY_PORT` added (spec 10 updated).
- P05: extra endpoints `/api/system`, `/api/jobs`, `/api/session`, `/api/logout` (spec
  09 updated). Spec 02 section 5 now shows the `diagnostic`, `job_run` and `setting`
  columns as P01 created them (its sketch had differed since P01).
- P05: new dependencies `argon2-cffi`, `itsdangerous`, `psycopg-pool`, `uvicorn`; new
  settings `APP_PASSWORD_HASH`, `COOKIE_SECURE`, `SERVE_ICONS` (env.example).

- P04: new parameter `COMMODITY_TOL` (default 0) beside spec 04's `ITEM_TOL`; price
  factors are basis points in code. Spec 04 updated.
- P04: `snapshot.lifecycle` JSONB holds each transition's diagnostic counters; the daily
  diagnostics aggregate it (spec 02 and 04 updated). Daily rows `D1`, `D2`, `D4`,
  `lifecycle` per stream and `lifecycle_gate`.
- P04: replay keeps the stored price metrics unless `--metrics`, skips snapshots whose
  normalized file is gone (the next one starts fresh) and rolls up the touched days;
  `--all` added (spec 04 updated).
- P04: `sku_day` recompute deletes rows whose hours are gone, except on days already cut
  by retention (spec 03 updated).
- P04: dev export cuts the 48 h of normalized snapshots to the exported skus (the full
  snapshots would be about 140 MB); watchlist and statistics are not in the export yet
  because they do not exist; `publish-dev-data.sh` force-pushes one fresh commit to
  `dev-data` each time (spec 10 updated). `bootstrap.sh` also installs `openssh-client`.

- P03: new dependency `pyyaml` (and `types-pyyaml` for mypy) for `vendor_items.yaml`.
- P03: the metadata queue is the `item` table (status, `retry_at`, `fetched_at`), not a
  separate `metadata_queue` table. Suffix names are cached per bonus key in a new table
  `bonus_suffix` (spec 02 updated); no `suffixes.yaml` was needed (a URL form works).
- P03: `item` gained `is_stackable`, `icon_status`, `retry_at`; vendor items are resolved
  through Blizzard's item search and stored in `item` even if never listed (their
  `first_seen` is the load time). Specs 01 and 02 updated.
- P03: a new `--vendors` flag on `fah items backfill`; the worker loads the vendor list at
  start. httpx request logging is now WARNING unless `-v` (it would log every call).

- P02: Tailscale replaces the public ports 22, 80, 443 of spec 10 (user request);
  `bootstrap.sh` installs it and the firewall admits only `tailscale0`. Spec 10 updated.
- P02: new dependency `zstandard` (Python 3.13 has no zstd; spec 01 asks for `.json.zst`).
- P02: `book_level` has a `kind` column and `qty BIGINT` (spec 02 updated); `item` has the
  minimal columns listed in spec 02 section 2 notes, P03 adds the rest.
- P02: measured volumes replace spec 02's estimates (spec 02 section 7 and spec 01
  section 3 updated). `sku_hour` is about 3x the estimate; retention must follow the disk.
- P02: `fah maintenance` (run the daily job now) added to the CLI besides the three listed.

- P01: local `db` tests run on PostgreSQL 16 in cloud sessions (17 is not packaged in
  the container's apt sources); CI and production use 17. The migrations are plain SQL
  valid on both.
- P01: the skill-tier fixture is trimmed to its first 3 categories and 10 recipes each
  (the full response is 279 KB, over the 200 KB fixture limit, because it carries every
  locale).
- P01: `schema_migrations` has `name` and `checksum` columns besides `version` and
  `applied_at` (spec 02 updated).
- P02: the poll interval is no longer a fixed 3 minutes; it drops to 20 s around the
  expected hourly snapshot (user request after the D4 measurement; specs 01 and 10
  updated).
- Market page: the Quality filter offers Poor to Legendary only; Artifact and Heirloom
  (retail-only qualities) were removed (user request). Spec 01 and FACTS.md updated.
