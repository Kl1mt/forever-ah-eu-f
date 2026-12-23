# P15 review report

The review of everything built in P01 to P14 against the specs and `FACTS.md`
(`docs/plan/phases/P15-review.md`). Four sessions; this file grows with each. Session 3's
finding tables are in `docs/plan/review-P15-session3.md`, session 4's fixes, one report per
fixer, in `docs/plan/review-P15-session4/`.

| Session | Date | Areas | State |
|---|---|---|---|
| 1 | 2026-12-18 | A collection and metadata, B lifecycle and sales, C database | read; 5 defects fixed; open findings below |
| 1, continued | 2026-12-18 | the fixes of A, B, C; B-9 and B-10 measured | B-1 and B-9 coded; 32 more findings fixed, 3 in part; C-8 decided (90 days), to build in session 3 |
| 2 | 2026-12-18 | D fees, strategies, plan and per-user feed; E statistics, seasonality, forecast; F recipes and crafting; carried over A-12, A-13, B-3, B-10, X-2, X-5 | read; 16 defects fixed and 3 decisions of the user built, each with tests; open findings and decisions below |
| 3 | 2026-12-18 and 19 | G ledger, sell advisor and alerts; H login and data endpoints; I frontend logic; J deploy; L hard rules; the points carried over from sessions 1 and 2 (C-8 among them) | read: 59 confirmed findings, none fixed yet (`docs/plan/review-P15-session3.md`); 19 carried-over points fixed, each with a test; 19 questions for the user |
| 4 | 2026-12-19 and 20 | the fixes of the 59 findings; the user's answers Q1 to Q13 and Q18 built; K tests; the closing | all 59 fixed, each with a test; 101 fixes in all with what was found on the way; 72 tests added for the gaps of area K; 17 points recorded for later; reports per fixer in `docs/plan/review-P15-session4/` |

## Summary for the user (session 4)

**What was done.** The 59 defects that session 3 found are fixed, each with a test that
failed before its fix. Your answers to the questions Q1 to Q13 and Q18 are built. On
the way the fixers found and fixed about forty smaller defects in the same files, and
read the six pages the review had not reached. Six fixers worked side by side, each on
its own group of files in its own working copy, one commit per fix; a seventh closed the
gaps in the tests (area K). I merged their work, read the login and session code myself,
and ran the whole suite on the result. At the end an eighth helper ran every page in a
real browser: all page checks pass, and two layout defects on a phone that the fixes
had caused were found and fixed (a cut-off line on the Dashboard, the legend of the net
worth chart lying over the plot).

The account's usage limit stopped the helpers three times (four minutes after their
start, in the evening, and overnight). Nothing was lost: only committed work counts, and every
helper commits after each fix.

**Your check 10 (where "the newest listing sells first" fails).** 407 of 73,334 cases
(0.55%). They are not spread evenly: 193 of the 407 are in ten snapshots, eight of them
on Wednesday 16 December between 05:02 and 08:02 UTC, the hours right after the weekly
maintenance, and two on 19 December at 00:02 UTC. In the evening hours it is 19 of
30,308 (0.06%). This fits a realm restart after which older listings are no longer
taken newest first; it is not proven. You decided to keep the sales rule. Check 11 is
new and shows whether each burst follows a pause of the snapshots: run it after the
reset of 23 December. *(Run on 23 December: yes, every burst follows a pause. 2.59% in
the 12 hours after one, 0.03% otherwise; the end of "Check 10" below.)*

**What changes for you, most important first.**

1. *Login and sessions.* Anyone, without an account, could freeze the whole app for 30
   seconds by trying a password while somebody else loaded a page. That is fixed (no
   request waits on another any more). Twenty wrong passwords for one name in a day now
   lock it for a day, so slow guessing no longer gets 384 tries a day. `fah users unlock
   <name>` lifts a lock without a restart. Logging out, and disabling an account, end
   every session of that user on the server; a copied cookie stops working. The current
   password in Settings can no longer be guessed without limit.
2. *Wrong numbers.* `12,5` typed as a gold amount was saved as 125 gold: it is refused
   now, with a hint to use a point. The Flips list was cut to the 1,000 best stored rows
   before your own filter and budget were applied; it is built from all your rows now.
   A purchase logged with too high a quantity removed the deal for every other user: it
   counts up to the size of the plan. Every edit of a trade dropped the plan it came
   from and moved its time to the full minute. A craft logged from a craft plan was
   never scored. The Inventory totals counted unlisted items at cost without saying so.
3. *Your data on the server.* A live restore that failed could let the worker overwrite
   the last three days of backup files and delete the dump just used. Now no backup is
   written until a restore has ended with "restore OK", a restore of an older backup
   moves the replaced files into a dated folder (Q13), and the new-server procedure
   restores before anything starts. The warning I gave you after session 3 ("copy
   `data/backups` elsewhere first") is no longer needed once this is deployed. A
   downloaded snapshot that is not processed yet is kept up to 14 days instead of 3.
4. *Discord.* As you decided: no shared channel. System alerts go to an admin channel
   (`DISCORD_ADMIN_WEBHOOK_URL`), each user's alerts, digest and daily plan to that
   user's own channel (`DISCORD_USER_WEBHOOKS`, login=webhook pairs in `.env`). A user
   without a channel gets them in the app only, and the pages say so. **Until you set
   the two variables, no Discord message is sent at all** (the old variable is no longer
   read; the worker and the api say so in their log at each start).
5. *Alerts.* The daily plan message leaves the limits out when the data is stale (Q7).
   The digest respects quiet hours (Q10), no longer misses the second half of an hour,
   and arrives whole. A rule turned off and on starts afresh. The Dashboard and `fah
   status` say "stale" when one stream has stopped, not only when all have. A refused
   clean-up of old hourly history now raises an alert.
6. *Pages.* "I bought this" starts with the price each (Q11). A Dashboard tick is for
   one offer (Q12). The import's "Check" names rows that are already in the ledger
   (Q8). You stay on your page when the server restarts. The chart's bars are units per
   hour, so the hour after maintenance is no longer three times too tall. The full list
   is in the app under "What's new".
7. *Inputs that answered "internal error".* A dozen odd inputs (a NUL character, a
   huge offset or item id, deeply nested JSON, an amount beyond any real one in a CSV
   file) now get a clear refusal instead of an HTTP 500, and a date without a time zone
   is read as UTC.

**Where I chose, because a fixer asked. Say so if you want it otherwise.**

- A Discord message that could not be sent within two hours is not sent late; it stays
  in the app.
- After a live restore that ends with a count mismatch, backups are held until you
  restore again or delete `data/backups/restore-unfinished.json` (one rule: no backup
  before "restore OK").
- "I bought this" opens with the plan's limit as the price each, the price the row
  shows. The limit is the plan's highest price, so quantity times limit can be a little
  above the plan's cost; the form names the plan's cost under its title.
- A cycle trade outside its buy hours is not listed for anyone.
- `/api/health` says `ok: false` when any one stream is stale. Nothing restarts
  because of it.

**Recorded, not fixed (17 points, none urgent).** The list with reasons is under
"Session 4" below. The ones you may notice: a plan whose units went into a craft stays
"open" in "Advice against outcome"; a job that ran once and failed twice keeps its
alert; an unexpected server error shows its internal name ("internal error (KeyError)")
on the page; a failed save can show two messages; the restore test will stop fitting on
the disk about February 2027 (Q16).

**Questions still open (none blocks).** Q14 a branch rule for `main` on GitHub; Q15 a
check of the server from outside; Q16 the restore test and the disk; Q17 vendor prices
read from Wowhead; Q19 three measurements in the game; S1 to S8 with P16 and P17. New:
should a tick on a craft row or a sell row of the Dashboard also clear at the next
snapshot; should an admin who changes their own password in the admin panel stay logged
in; should logins in progress be capped (a flood of logins can keep the server's worker
threads busy).

**What you do on the server.** The steps are in `docs/plan/STATUS.md` ("Hand-off
notes", session 4) and in the pull request: create the Discord channels and put the two
variables into `deploy/.env`, update, run `fah backup` once, send the two test messages.
No replay is needed: the stored sales history is unchanged (pipeline version 4).

## Summary for the user (session 3)

**What was looked at.** The output you pasted after the deploy of session 2; then the six
areas that were left: the ledger and the sell advisor, the alerts, the login and the
users, the data the pages ask for, the logic of the pages themselves, the server setup,
and a sweep of the whole repository for breaches of the hard rules. Seven reviewers read
the code against specs 09 and 10. Two fixers worked through what sessions 1 and 2 had
left open.

**This session did not finish the phase.** The account's usage limit stopped all nine
helpers fifteen minutes in; they were continued twelve hours later, a few at a time. The
reviews are complete and the carried-over points are fixed. **The 59 defects the six
reviews found are not fixed yet**, and the review of the tests (area K) has not started.
Both go to one more session.

**The server checks.**

- The recipe refresh works against Blizzard's live API: 12 professions, 2,494 recipes,
  no missing page. This was the open check of session 2.
- All six streams are at pipeline version 4. No re-posted lone listing is counted as
  sold any more. No price of zero is stored.
- "At the same price the newest listing sells first" holds for 99.6% of the cases on
  the server, not for all: 270 of 62,496 partial purchases left a newer listing at the
  same price untouched. The 12-hour sample had none. I do not know the cause. The sales
  rule built on it stays right in almost every case, so I left it; the measurement is in
  `FACTS.md`. Check 10 in `scripts/p15-checks.sql` shows whether the exceptions cluster.

**Fixed in this session (19 points, each with a test that failed before).**

- *The logs are kept 90 days*, as you decided. The alert history, the job runs and the
  diagnostics older than that are deleted once a day. The review found that the two
  keep rules you approved would have deleted rows that jobs still read, so the delete
  spares more: the newest successful run of each job and house, the newest result of
  each diagnostic per data stream, the last firing of each rule and each user's newest
  digest.
- *A stream no longer stalls on a damaged archive file*; an unreadable download is
  recorded once and skipped, a damaged processed file is rebuilt from the download.
- *A time stamp from Blizzard that lies in the future* is refused instead of stopping
  the stream until that time.
- *After an outage the streams catch up side by side*, three stored snapshots per
  stream and round, instead of one stream after the other.
- *One request to Blizzard cannot hold the worker for ever* (120 seconds in all).
- *The worker is no longer reported unhealthy during the Monday recompute.*
- *`fah items backfill` and the worker's own item run no longer run at once.*
- *Statistics:* a stored price of 0 cannot fail a house's run; on the two clock-change
  days the daily run comes at 05:00 realm time; a new item gets its volatility a day
  earlier.
- *Database:* two workers creating the same weekly piece no longer collide; the hourly
  retention counts from the newest snapshot, so a long outage cannot drop history the
  statistics still read; a day without daily rows is filled before its hours are
  dropped; the hourly rollup's delete uses an index; the size figures cover all 33
  tables; `fah restore` says what it skipped.

**What the six reviews found: 59 defects, each with a failing test, none fixed yet.**
The ones that matter:

- *The API can freeze for 30 seconds.* A login that arrives while the four database
  connections are busy blocks every request, then fails. Seen in 5 of 18 logins during
  another user's page load on the dev data. No account is needed to cause it.
- *Editing a trade can change its profit.* The form cuts the time to the minute, which
  can reorder the purchase lots (1,850 c of realised profit became 850 c) and removes
  the trade's link to the advice it came from.
- *One user's typo hides a deal from everyone.* 1,050 units logged against a 60-unit
  deal take it off every other user's list until the next snapshot.
- *A failed live restore damages the backups.* The worker starts again and backs up the
  half-restored database over the last three day files and the dump just used. And the
  "new server" procedure as written starts the worker before the restore, with the same
  effect. **Until this is fixed: copy `data/backups` elsewhere before a live restore,
  and on a new server restore before the worker starts.**
- *The login lock can be paced around* (four wrong passwords per 15 minutes: 384 guesses
  a day without a lock; the spec says about 20), and the password-change form counts no
  wrong attempts.
- *A gold amount typed with a decimal comma is read wrongly*: `1,5` becomes 15 g, `12,5`
  becomes 125 g.
- *The opportunity list is cut at 1,000 rows before your own filters.* Above 1,000
  active rows the tab counts and the list disagree, and a profile can get an empty plan.
  Whether the server is above 1,000 is not known.
- *Alerts:* a rule switched off while its condition held never fires again; one failed
  message makes Discord get the others up to five times; the morning message can give
  limits from two-day-old data without saying so.
- *Saving the Settings page* writes back everything as it was when the page opened and
  so deletes views saved elsewhere in between.
- *After a failed session check* the next person to log in on that browser can see the
  previous user's data from the page cache.
- *From about late February 2027 the chart's "All" range would be empty* for items
  whose hourly rows have been dropped.

**Found right.** All 64 routes sit behind a session, the admin check, the cross-site
protection and the forced password change as the spec says. Each user's ledger, rules
and alerts are private. The cost-basis arithmetic matches the spec, also on 300 random
ledgers. No secret is in the working tree or in any of the 336 commits. No float money,
no time-zone breach and no source of data other than Blizzard and Wowhead was found in
the backend. Text typed by a user cannot ping or link in Discord. The public dev dataset
cannot contain accounts, ledgers, settings or the webhook.

**Not verified here.** Docker does not run in this environment: nothing was built or
started, Caddy was read and not run, and the deploy findings rest on the real scripts
with stubbed system commands. Query times were checked on small data only. Nothing ran
in a real browser. The frontend review did not reach the item, market, help and system
pages. The effect of the statistics change on the hourly run's duration on the server
is not measured (compare the `stats` job's time after the deploy).

**Your decisions.** They are listed under "Questions for the user" below, each with what
I would do. Seven of them decide how a fix is built; the next session needs those.

**What you do.** Deploy as usual (two small migrations apply themselves), run check 10
when convenient, and start a new session with "Continue phase P15". Commands in
`STATUS.md` and in the pull request.

## Summary for the user (session 2)

**What was looked at.** The output of the server checks you pasted, then three areas:
D (fees, profit, strategies, sizing, the daily plan, per-user filtering), E (statistics,
seasonality, forecast) and F (recipes and crafting), plus the points session 1 left for
this one. Four reviewers read the code against specs 05 to 08; every defect below was
reproduced by a test that failed before its fix.

**The server checks.**

- The recompute after session 1 is complete: all six streams at pipeline version 3,
  78 snapshots, 77 with sales.
- Check 2 listed 114 items "stored with a wrong vendor price". It was the check that
  was wrong, not the prices: all 114 are armor-set pieces, whose tooltip names the other
  set pieces before the price. Four of them fetched again from Wowhead match what is
  stored. Nothing to correct; the check is rewritten and one set piece is now a test.
- A snapshot never held under 73% of the rows of the one before (86% within an hour).
- Lone listings (the only listing of an item, which then disappears) carry 9.0% of the
  units and 5.6% of the gold counted as sold on the auctions side. 1.5% of the gold
  (117,491 g of 7,710,300 g in three days) was followed in the same hour by a new
  listing at the same or a lower price: a re-post, not a sale. The four dearest "sales"
  of the three days are the same rare sword (8,701 g, 4,500 g, 3,501 g and 3,500 g on
  two houses). Four buyers at those prices in two days are unlikely; listing it again
  is the likelier reading.

**Your three decisions, all built.**

1. *A download with under half the rows of the hour before is refused* (kept, not
   processed, reported). A safety net; it has never fired.
2. *A lone listing that is re-posted does not count as sold.* Pipeline version 4. On
   the dev sample: 38 fewer auctions sold, 15,917 g less sold value (1.5%), 65 re-posts.
3. *The stock you hold counts against the budget.* With 15 g of a 20 g budget in
   stock the plan spent another 7.3 g; now it spends at most the 5 g left. A purchase
   you have just logged is not counted twice while its row is still shown.

**Defects found and fixed (16, each with a test).**

- *Statistics would have run heavy every hour.* In a house's first weeks the daily
  seasonal run writes nothing, so the job took it as "not done" and repeated it, with
  the full recompute, every hour from 05:00. On Mondays that recompute covers every
  item: an estimated six minutes per house per hour on the server (measured here: 24
  seconds against 1.3 on a house of 3,000 items). The server is in this state until
  about 25 December. Fixed; **deploy before Monday 21 December.**
- *The second data stream of an hour could be ignored.* Each house has two streams with
  the same time stamp. When the worker processed them in two rounds, plans, crafting,
  alerts, statistics and sales rates had already run for "this hour" and skipped the
  second stream until the next hour. Seen once in 36 house-hours on the dev sample.
- *Old data shown as fresh.* The age badge took the newer of the two streams. With one
  stream stuck for six hours, plans built on the old book were shown as five minutes old.
- *Routes ignored what other users bought.* Units another user logged came off the dip
  row but not off the cross-house row that buys from the same book.
- *Editing a sale kept the old cut.* Changing a sale from 10 g to 20 g left the cut at
  50 s where it is 1 g, so the profit was 50 s too high; a change of house likewise.
- *Sell advice ignored the competition setting* (no effect today, it is at its default)
  and did not say when the deposit of an item is unknown.
- *Crafting:* a recipe's page showed "in today's recommendations" for a recipe your
  profile does not allow; results of a house nobody calls home any more were kept; a
  recipe refresh that met a missing page at Blizzard emptied the whole recipe list and
  reported success; a settings save during the hourly run could be overwritten; a
  recipe with yield 0 stopped the run for the remaining houses; two smaller ones.
- *A price of 0 counted as a price* (never seen in the data; now "no price").

**Found right.** Cut, proceeds, break-even and deposit against brute force; 200,000
random sale plans against a second implementation, no difference; 13,594 random flip
plans; every worked example of specs 05 to 08 has a test with the spec's values;
statistics against a slow reference written from the spec, including both clock-change
weeks; no analytics function reads past its `as_of`; maintenance gaps do not distort
the sales rates (sums over covered minutes).

**Open, none blocking. Your call when P16 and P17 come up** (details under "Decisions
for the user" below):

- How long to post: the formula favours 2-hour postings more than its own sales model
  justifies (about a third of the items on the dev sample).
- Crafting prices a reagent that is needed directly and inside a sub-craft twice from
  the cheap end of the book, so cost can be too low and the shopping list can ask for
  more units than exist.
- One dear sale lifts an item's "gold per day" and with it the tier. The re-post rule
  removes the commonest case; a cap is proposed.
- The 15% cut and fivefold deposit on Blackwater come from community sources. One
  posting and one sale there would measure them.

**Not verified here.** The recipe refresh against Blizzard's live API (this session has
no credentials): `fah recipes load` on the server confirms it. The six-minute estimate
above is inferred from the smaller measurement.

**What you do.** Deploy, recompute (version 4), reload the recipes, run the check file
and paste the output into the next session ("Continue phase P15"). Commands in
`STATUS.md` and in the pull request.

## Summary for the user (session 1, continued the same day)

**Both questions are answered (2026-12-18). B-9: yes, and it is in the code. C-8: 90
days, to build in session 3.**

1. **B-9: at the same price, the newest commodity listing sells first** (`FACTS.md` C4,
   measured in the game). The sales rule ignores it: when an older listing vanishes
   while a newer one at the same price still has all its units, the rule says "sold".
   It cannot have been bought, so it was cancelled or ran out. I checked the game rule
   on the 12-hour sample first: of 2,196 partly bought listings that had a neighbour at
   the same price, **none** left a newer neighbour untouched (489 left an older one
   untouched, as the rule says). With the correction, units counted as sold fall by
   155,496 of 3,886,168 (4.0%; 0.7% of the gold value), and 616,579 units move from
   "ambiguous" to "expired". Only commodities change; 833 listings go from sold to
   cancelled. **You said yes; the rule, three tests and the spec text are in.** A replay
   of the sample with the final code gives exactly these figures, so one replay on the
   VPS covers B-1 and B-9.
2. **C-8: how long to keep the job log, the diagnostics and the alert history.** They
   are kept for ever today (about 350 MB a year, and two pages get slower with them).
   No job of the tool reads more than 14 days back. **Proposal: 90 days**, always
   keeping the two newest finished runs of every job and the newest diagnostic of
   every kind; the alert history on the Alerts page would then go back 90 days. **You
   said 90 days.** It is built in session 3, together with the review of the alert
   and operations code that reads these tables; no row is 90 days old before
   2027-03-15, so the wait loses nothing.

**Done in this session, each with a test that failed before.**
- **B-1 is in the code.** An auction "could have expired" only when its earliest
  possible end lies at least 10 minutes before the snapshot at which it is gone. The
  examples of the spec are tests now. A replay of the sample with the new code gives
  exactly the figures measured in session 1 (units sold 2.51 → 3.89 million).
  `PIPELINE_VERSION` is 3; the System page shows how many snapshots are at which version.
- **A replay of any range is safe now (B-8).** It reads the 30 hours before its range
  only to rebuild what was listed and leaves the stored rows of those hours alone. The
  first hour of a replayed range is no longer blanked.
- **X-1.** One user's logged purchase can no longer hide an opportunity from the other
  users, and "I bought this" refuses a deal that is for another item or house.
- **Collection and worker (9):** a failing or paused recovery no longer stops a
  stream's fetch (the new snapshot is archived and processed later); a failing rollup
  or maintenance no longer blocks the rest of the hour's work; a full disk no longer
  ends the worker loop; a database URL is never printed; `FAH_HOUSES` is checked at
  start; three smaller ones in the Blizzard client and the daily caps.
- **Item metadata (12, one more in part):** a Blizzard item is never overwritten by
  Wowhead's thinner record (**A-21**, which would have started about 2027-01-14); one
  bad answer fails one item and not the whole job; icons that failed once are tried
  again; Wowhead is left alone after a 403 or 429; the tooltip filter lets through only
  Wowhead's own style names.
- **Lifecycle (3 besides B-1 and B-8):** an auction that a snapshot lists twice is
  counted once (corrected after the deploy, see B-11); two counters and a 64-bit sum.
- **Backup and restore (6, one more in part):** restoring an older backup no longer
  loads newer market rows into it; restore works after the first retention drop
  (**C-4**, which would have failed every restore from 2027-03-12) and always starts
  the services again; a backup that fails half way is never "latest"; a damaged dump is
  refused before the old database is dropped.
- Also: the public dev-data export no longer carries Wowhead's tooltip HTML (it would
  have at the next export), and specs 01, 02, 03, 04, 07, 09 and 10 are corrected
  where they said something else than the code does.

Tests: 573 → 664, `ruff` and `mypy` clean; frontend lint, types, tests and build pass.

**Looked at, not fixed.**
- **C-6** (retention drops hourly data when a day has *any* daily row, not a complete
  one). The fix I proposed in session 1 was wrong: on a restored database it destroyed
  daily rows in a reproduction. A corrected design is written down (about 35 lines);
  it is not urgent, the first drop is on 2027-03-12.
- **B-10** (a lone listing at a fantasy price that vanishes counts as a sale at that
  price). Measured: 103 of 31,342 single-item auctions in the sample, but 2.6% of the
  gold value of all sales, at a median price of 169 g against 1.9 g for the rest. 38 of
  the 103 were followed in the same snapshot by a new listing of the same item at or
  below the price, which is what a re-post looks like, and those carry 57% of the gold.
  One axe "sold" four times in seven hours at 800 to 900 g as the only listing. Session
  2 proposes the rule once the VPS figures are in (they are part of the check file).
- **A-12** (a snapshot with a fraction of the usual rows is accepted) needs a threshold.
  The sample's smallest hour-to-hour ratio is 0.947; the check file measures the VPS.
- About a dozen smaller ones, each with a proposal in the tables below, for session 3.

**What you run on the VPS, after merging the pull request** (the commands are in `STATUS.md`,
hand-off note of this session): deploy, `fah replay --all` (about 5 minutes for the
three days held), then `scripts/p15-checks.sql`, and paste its output into the next
session. The archive is kept 30 days now, so the replay has time until about 2027-01-13.

## Summary for the user (session 1)

(Kept as written. Since then: B-1 is coded, the archive is kept 30 days, and most of
the "recorded" findings are fixed; the tables below have the state of each.)

**One rule of the sales inference needs your answer (finding B-1).** Spec 04 section 4
decides whether a vanished auction "could have expired". As written, an auction that
disappears at the first snapshot at which it could possibly have run out is treated as
"may have expired", so no sale is counted. For a 2-hour auction that snapshot is the very
next one after the tool first sees it, and the one after that is past its end. So **a sale
of a 2-hour auction is never counted** (only partial buys of a commodity stack are), and
8-hour and 24-hour auctions lose one of their hours the same way. In the 12-hour sample,
47% of all 2-hour auctions vanish exactly at that snapshot, where an expiry is only
possible if the seller posted in the first seconds after a snapshot. With the rule turned
the other way (an auction counts as "could have expired" only when its earliest possible
end is at least 10 minutes before the snapshot) the sample's units counted as sold rise
from 2.51 million to 3.89 million (+55%), and the "ambiguous" pile halves. The change
alters one worked example of the spec, so it is not made without you. It needs a replay
of the stored history (about 10 to 20 minutes; nothing is lost if it is interrupted).

Two smaller questions about the same rules came up (B-9: at equal price the newest
commodity listing sells first, which the rule ignores; B-10: a lone listing at a fantasy
price that is cancelled counts as a sale at that price). Both need a measurement before
I can put a number on them; the continuation session measures them first, so that one
answer from you and one replay cover all three.

**Two dates.**
- The archive a replay reads is kept **14 days** on the VPS, not 30 as the phase file
  said. The first hours (2026-12-15) are deleted in the night to **2026-12-30**. Either
  the replay runs by 2026-12-29, or `RAW_RETENTION_DAYS` is raised first. The backtest
  (P16) wants 21 days of that same archive on 2027-01-05, so raising it to 30 now is the
  safe choice either way (about 1.25 GB more disk). A replay that starts after the
  first deletion also blanks one hour of sales per stream at its start (B-8).
- A defect in the metadata refresh (A-21) first bites about **2027-01-14** and a defect
  in restore (C-4) on **2027-03-12**. Both are recorded with their fix; neither has done
  harm yet.

**Fixed in this session, each with a test that failed before:**
1. A snapshot whose every row lost its price (for example Blizzard renaming `buyout`)
   was stored as an empty market: all prices gone, everything booked as vanished. It is
   now refused as schema drift, like an empty list (A-1).
2. A stream that is empty in two snapshots in a row crashed the pipeline, and the crash
   then blocked that stream for good (A-2).
3. After an outage, days recovered from the archive were never rolled up into daily
   rows, and the retention guard would still have let the hourly rows go (B-7).
   `fah rollup` run by hand in between no longer hides such a day.
4. An item listed in both the auction and the commodity stream of one house froze the
   "latest prices" table of that stream (C-1).
5. Retention could drop a newer piece of hourly history while keeping an older one; a
   later rollup could then delete that week's daily rows (C-2).

Also three stale lines in specs 01 and 02.

**Recorded, not fixed yet (the continuation session):** 9 confirmed defects in
collection and the worker loop, 13 in item metadata, 4 in lifecycle and replay, 9 in
backup, restore and retention, and 5 found on the way in later areas (one of them lets
one user's logged purchase hide an opportunity from every other user: X-1). As far as
this session can tell none of them has damaged stored history yet; three one-line
queries for the VPS (in `STATUS.md`) confirm it. The list with the proposed fix of each
is below.

**What was checked and found right:** money is integer copper everywhere, times are
`timestamptz`, realm days use Europe/Paris; price metrics, the outlier rule, rounding;
every lifecycle example of spec 04 by hand; the lifecycle code against a second
implementation written from the spec text (15,000 random cases, no difference); replay
equal to live processing; the collector's exactly-once handling and crash points; no secret in logs; every SQL statement built from bound
parameters; every per-user table filtered by user; partition bounds and pruning; the
`FACTS.md` entries the lifecycle depends on, measured on 738,554 auction pairs of the
sample (no price change, no quantity increase, no `time_left` increase, no id reuse).

**Your answers (2026-12-18).** B-1: yes, the rule changes as proposed; it is coded in
the continuation session together with the replay. Retention: recommended back to 30
days until the backtest is done. The P04 gate (B-2) was run on the VPS and **passed**
(0 of 8.6 million new auctions without a feasible duration; 13 of 70,699 partial fills
behind a cheaper listing). The same output fits B-1: after three days 29% to 60% of
the vanished quantity is still "ambiguous", where the P04 notes expected that share to
fall after the first hours.

## Method and words

One area at a time; five reviewers (subagents on the same model, each given the spec
and the files, not a conclusion) plus my own reading of the pipeline. A finding is
*confirmed* by a failing test in the repository (**T**) or by a reproduction script run
in the session (**R**; the scripts are not in the repository, the input is given here so
the fix can start from a failing test). Anything only read is **to check**.

Severity: **numbers** (wrong numbers), **data** (damaged stored data), **security**,
**robustness**, **clarity**. State: **fixed**, **recorded** (confirmed, in `STATUS.md`
with a proposed session), **to check**, **decision** (the user's).

Baseline before the session: 563 tests passed, 3 skipped (no dev dataset yet). After:
573 passed with the dev dataset present (seven new tests), `ruff` and `mypy` clean.

## Area A: Blizzard client, collector, archive, normalising, price metrics, item metadata

**Read.** Specs 01 and 03, `FACTS.md`. `blizzard/client.py`, `collector/` (poller,
archive, maintenance), `worker.py`, `config.py`, `db/__init__.py`, `pipeline/normalize.py`,
`metrics.py`, `run.py`, `state.py`, `metadata/` (job, parse, wowhead, vendor, icons,
tooltip), their tests and fixtures.

### A.1 Collection, archive, normalising

| Id | Severity | Where | What happens | Conf. | State |
|---|---|---|---|---|---|
| A-1 | data | `pipeline/normalize.py:117-120,176-188` | Auctions whose `buyout` key is missing or renamed: every row is dropped for lack of a price and the snapshot is processed as an empty market (202 skus get quantity 0, 300 units booked as ambiguous, `book_level` wiped). Spec 01 s4 refused only an empty list. | T | fixed: `SchemaDriftError` when no row survives and the previous snapshot had rows; spec 01 s4 |
| A-2 | robustness | `pipeline/run.py:214` | `merge_rows` with an empty flows frame (a stream empty in two snapshots in a row) raised; with A-3 the stream then stopped. | T | fixed |
| A-3 | robustness | `collector/poller.py:107-113`, `pipeline/run.py:558-606` | `recover()` runs before the fetch. If it raises (damaged normalized file, damaged `.zst`, a quantity sum over `INT`, a house not in the table), the GET never happens, every cycle: later snapshots of that stream are lost for good. | R | **fixed** (T) in its effect: a recovery that fails or is paused no longer stops the fetch; the new body is archived only and the stream's `poll` error says `recovery failed: ...` until the archived snapshot is repaired. Left as a proposal: fall back to the raw body when the normalized file cannot be read, and record an undecodable `.zst` as drift (about 15 lines in `run.recover`) |
| A-4 | robustness | `poller.py:109-134`, `run.py:604-605` | A snapshot paused by a running replay is skipped for good if the replay ends during the next GET. | R | **fixed** (T): after a paused recovery the new body is archived only and processed in order later |
| A-5 | robustness | `worker.py:170-171,193-197` | Rollup and maintenance are the only unguarded steps of the cycle. A failing maintenance is retried every 3 minutes (five `VACUUM`s each) and blocks backup and metadata; a failing rollup skips statistics, opportunities, alerts and backup. | R | **fixed** (T): both are guarded like the other steps; the daily steps are tried once per 05:00 slot. Note: `job_failed` needs two failed runs, so a failing maintenance alerts on the second day |
| A-6 | robustness | `worker.py:153,213` | `_beat()` is outside the `try`: an `OSError` (disk full) ends the worker loop before it polls or prunes. | R | **fixed** (T) |
| A-7 | security (low) | `db/__init__.py:13` | A malformed `DATABASE_URL` (password with `%` or a space) is printed in the error text. | R | **fixed** (T): `ConfigError` with the reason, without the URL |
| A-8 | robustness | `blizzard/client.py:32,272-283` | `httpx.DecodingError` and JSON errors leave the client as other exception types; the metadata job catches only `BlizzardError` (see A-22). Only 500/502/503/504 of the 5xx are retried (spec 01 said "5xx"; spec corrected to the code). | R | **fixed** (T): both leave the client as `BlizzardError`; spec fixed |
| A-9 | robustness | `poller.py:120-127` | No check for a `Last-Modified` in the future: one bad header stalls the stream until that time, and `collector_stale` shows a negative age. | read | not fixed, proposal: a guard needs `poll_all` to take a `now` (with the wall clock it breaks `test_drills.py::test_month_boundary_without_a_partition`); never observed |
| A-10 | robustness | `config.py:80-87` | `FAH_HOUSES` is not validated: `","` polls nothing, an unknown house fails at the first insert (and then A-3). | R | **fixed** (T): checked at start; a house without a row in `house` stops the worker with the reason |
| A-11 | robustness | `client.py:171-177` | A failed token refresh inside the 10-minute margin fails the request although the cached token is still valid. | R | **fixed** (T) |
| A-12 | data (proposal) | `normalize.py` drift check | A valid response with a fraction of the rows (300 → 1 in the test: 8,143 units booked as ambiguous) is accepted. The spec has no rule for a collapse. | R | **fixed** in session 2 (T): under 50% of the previous snapshot's rows is drift; see "Carried over from session 1" |
| A-13 | numbers | `normalize.py` | A commodity `unit_price` of 0 passes as a real price (an auction `buyout` of 0 means "no buyout"). | read | **fixed** in session 2 (T): a price of 0 is no price |
| A-14 | data | `poller.py` `ingest()` | The body is archived only after a database step: with the database down for over an hour snapshots are lost although the disk is fine. | read | not fixed, proposal: an archive pass that needs no database (the body is written first, recorded when the database is back) |

Checked in the continuation: the worker's waits now end at once on `SIGTERM` (fixed;
`Retry-After` itself stays as specified). Still open, each a proposal for session 3
(area L): the heartbeat check `-mmin -10` in the compose file against the 12-minute
Monday recompute (proposal: `-mmin -20`); recovery works through one stream's whole
backlog before the next stream is fetched (a limit per cycle); recovered snapshots
write no `pipeline` row in `job_run`; no total deadline on a response.

**Spec.** Corrected: spec 01 s2 retries (four tries, waits 2, 5, 15 s, the five status
codes, `Retry-After` up to 300 s); spec 01 s3 `RAW_RETENTION_DAYS` default 14 (said 60);
spec 01 s4 (A-1). Corrected in the continuation: the poll steps (backlog first, a body
that is not JSON is not archived, what happens while recovery cannot finish), the
client's error types, `FAH_HOUSES`, the retry "from the normalized file when it exists,
else the raw body" (spec 01 s3, spec 03 s5), the worker's guarded steps (spec 10).
Still open (session 3, area J): `collector_stale` is global in spec 01, the poller,
`/api/health` and `fah status`, and per stream in spec 10 and the alerts.

**Test gaps (area K).** `Worker.run` itself is untested (`test_drills._cycle` imitates
it); no test of a failing recovery or of "paused, then a newer snapshot"; the drift drill
covers one required commodities key; no DST case for `daily_slot`; the auctions fixture
has no bid-only row and only `SHORT`.

**Checked and right.** Token cache, refresh and 401 handling; no secret in logs or
`repr`; the limiter; HTTP dates to UTC; a truncated body is refetched; 304, unchanged and
backwards `Last-Modified`; `If-Modified-Since` from the newest of processed and
archived; all seven rows of the poll schedule table and its edges; `daily_slot` on both
DST days; atomic archive writes and round trip; prune never deletes early; exactly-once
processing (`FOR UPDATE` and the unique key); every crash point leaves a consistent
state; the advisory lock is released. Metrics: the market-price walk, the exact outlier
test, half-up mean, median, depth; all normalising rules of spec 03 s1.

### A.2 Item metadata

All reproduced with mock transports (R) unless marked.

| Id | Severity | Where | What happens | State |
|---|---|---|---|---|
| A-20 | numbers | `metadata/parse.py:114,121-131` | The first `whtt-sellprice` block anywhere in a Wowhead tooltip is taken. A recipe item with no sell price of its own would get the crafted item's (fixture 6271 with its own block removed gives 160). Not shown that Wowhead renders such a tooltip. | **fixed** (T) on the evidence of one fixture: only the item's own sell-price div counts; the embedded tooltip of the crafted item (it starts with that item's name as a link in a quality span, fixture 6271) is not read. The VPS query stays, as query 2 of `scripts/p15-checks.sql`: a row it returns was stored with the wrong price before the fix. Session 2: the query returned 114 rows on the VPS, all false alarms of the query (armor-set pieces); nothing stored was wrong, the query is corrected |
| A-21 | data | `metadata/job.py:206-224` | A Blizzard 404 at the 30-day refresh sends an item that came from Blizzard to Wowhead, and `store_item` overwrites every column (class, level, skill; `vendor_list_price` NULL). | **fixed** (T): a `source='blizzard'` row is kept as it is and asked again after 7 days; Wowhead is not asked |
| A-22 | robustness | `job.py:207-211,250,453,456`; `parse.py:61-64,81,92,106,145`; `icons.py:28-29` | One bad response (quality as a string, an empty 200, level 70000, NUL in a tooltip, an unsafe icon name) raises out of the run; the item stays first in the queue, so the whole metadata job fails every run. | **fixed** (T): a document that cannot be read or stored fails its own item (retry after an hour) and the run goes on |
| A-23 | robustness | `worker.py:85-89` | The daily caps are charged only when a run succeeds; failed runs can spend five times the cap. | **fixed** (T) |
| A-24 | data | `icons.py:41-46`, `job.py:453-460` | A passing icon download failure is stored as `missing` for good (no retry rule). | **fixed** (T): `missing` only when the host has no such icon; a failure that may pass leaves the status NULL for the next run. Icons stored `missing` before the fix stay so (queries in `STATUS.md`) |
| A-25 | robustness | `job.py:450-452` | A media document that fails every time blocks every icon behind it. | **fixed** (T) |
| A-26 | robustness | `job.py:123,201-202,258-263` | Failing items return to the head of the queue each hour and can use the whole Blizzard budget. | **fixed** (T): items not yet tried come before items that wait for a retry |
| A-27 | robustness | `metadata/wowhead.py:24,82-94` | `Retry-After` is ignored; a 429 costs three requests per budgeted call; no back-off after 403. | **fixed** (T): no retry after 403, 429 or a `Retry-After`; the client pauses (10 minutes when no time is named, at most an hour) |
| A-28 | robustness | worker and `fah items backfill` | Two metadata runs at once have no lock; they share the icon `.tmp` name (a 0-byte icon is possible). | in part: each download has a temporary file of its own (T). No lock between the worker and `fah items backfill` or `fah items tooltips` yet; proposal: the command waits for the worker's run (session 3, area L) |
| A-29 | data | `job.py:277,344-347,351` | Bonus suffixes: `tooltip_at` is set on a failed re-fetch (never retried); the sample is always `min(item_id)`; a re-fetch with no suffix overwrites a good name with `none`. | **fixed** (T) |
| A-30 | security (low) | `metadata/tooltip.py:24,41-45` | The tooltip sanitiser keeps any `class` value, so a hostile tooltip could use the app's utility classes (`fixed inset-0 z-50`) to cover the page. No script can pass (200,000 fuzz inputs). | **fixed** (T): only `q`, `q0` to `q9`, `whtt-*`, `money*`, `toycolor` |
| A-31 | numbers | `metadata/vendor.py:57` | A vendor price of 0 in the YAML is accepted. | **fixed** (T) |
| A-32 | robustness | `vendor.py:104-121` | A 404 on a later search page ends the listing quietly; `resultCountCapped` is not read. | **fixed** (T): a later page that is not a 200, or more than 20 pages, is a load error; `resultCountCapped` is a warning in the log until one is seen on the live API |
| A-33 | numbers | `parse.py:115,128-131` | A sell-price block that is only partly understood gives a silent partial sum, or the whole item becomes `unknown`. | **fixed** (T): a block not understood in full gives no price and a warning |

`devdata.py` exported `bonus_suffix` with `SELECT *`, so the next export would have
carried Wowhead's tooltip HTML to the public `dev-data` branch (the published export
predates the column): **fixed** (T), six named columns.

Seen and left: `Max Stack` is read from the whole tooltip (the embedded one included);
an API vendor price of 0 is accepted. After the deploy the worker log is worth a look
for `vendor search ... capped`, `sell price block not understood` and
`wowhead: HTTP ..., paused`.

**Spec (01, metadata part).** All eight points of session 1 are corrected with the
fixes (the sell-price div, the locale order `en_GB` then `en_US` as the code has it
since P02, NULL for "a vendor pays nothing" at a Wowhead item, the icon retry rule,
Wowhead after an unreadable Blizzard 200 only for rows that did not come from Blizzard,
what a "call" is and that a running call can delay the poll, the bonus tooltip retry).

**Checked and right.** Integer copper throughout; `purchase_price` is never read as "a
vendor sells this"; unit prices half up; vendor YAML errors; the sanitiser; icon path
traversal is blocked; coverage figures with zero denominators.

## Area B: listing lifecycle, inferred sales, replay

**Read.** Spec 04, `FACTS.md` (auction facts), `STATUS.md` P04 hand-off.
`pipeline/lifecycle.py`, `run.py`, `state.py`, `replay.py`, `analytics/rollup.py`,
`analytics/diagnostics.py`, `sales_rates` (migration 0005), the `replay` command, their
tests. Measurements on the dev dataset (72 snapshots, 12 hours, six streams).

| Id | Severity | Where | What happens | Conf. | State |
|---|---|---|---|---|---|
| B-1 | numbers, in stored history | spec 04 s4; `lifecycle.py` (`expirable`) | See below. | T (scratch) and measured | **fixed** (T): `expirable = exp_lo <= ts1 - EPS`; spec 04 s4 with five examples and a worked example for short auctions, all tests; `PIPELINE_VERSION` 3. `fah replay --all` on the dev database gives exactly the measured figures |
| B-2 | (gate) | `STATUS.md` P04 hand-off | The three-day D1/D2 gate (`fah diagnostics --days 3` on the VPS) was never run; `FACTS.md` entries the lifecycle uses are still marked from the 12-hour sample. On the sample itself they hold (738,554 surviving pairs: 0 item or bonus changes, 0 price changes, 0 quantity increases, 3,036 decreases, 0 `time_left` increases, 0 duplicate ids; no id ever reappears). | measured | **closed 2026-12-18: gate PASS** on 2.96 days of VPS data (D1 0 of 8,615,501; D2 13 of 70,699, 0.02%); `FACTS.md` bucket meaning now MEASURED. `bounds_reset` 0.06% to 0.29% of new auctions is to check |
| B-3 | clarity | spec 04 s5, `max_gap` 180 min | The weekly maintenance gap is 179 minutes (01:03 to 04:02), so flows across it switch on or off by a minute of jitter. When on, three hours of flows land in one `sku_hour` row. Seen on the VPS: the gap of 2026-12-16 was 178.8 minutes, flows on. | read, VPS | **answered** in session 2: the statistics sum over covered minutes; one chart bar recorded for session 3 |
| B-4 | clarity | `lifecycle.py:408` | Lifetime hours of expired auctions use floor; snapshot jitter (59 min 58 s) splits them between D−1 and D−2. `_near_duration` already absorbs both. | read | no action |
| B-5 | numbers (low) | `sales_rates`, "since first row" | The first row is `min(sku_hour.ts)`; after hourly retention (70 days) a sku absent for 63 days and then relisted looks new, so its covered hours shrink. | read | recorded (marginal; revisit with P16) |
| B-6 | test gap | spec 04 s4 | No test pins the direction of the `EPS` rule or the two `expirable` examples: with the rule flipped, all 54 tests of lifecycle, replay, pipeline, sales rates, rollup, dev data and drills pass. "Every example is a unit test" is not met here. | T | **fixed** for `expirable`: five example cases and two end-to-end cases (a 2-hour and an 8-hour auction sold at their earliest end) fail with the old rule. The other mutations listed under "Test gaps" stay for area K |
| B-7 | data | `analytics/rollup.py` `rollup_recent` | The hourly rollup covered yesterday and today only. After an outage the poller's recovery processes archived snapshots of earlier days; their `sku_day` rows stayed partial or missing (reproduced: Monday 11 sold in `sku_day`, 61 in `sku_hour`), and the retention guard only asks that a row exists. | T | fixed: also every day that had a snapshot processed since the hourly job's own last successful run (not before its first; a `fah rollup` by hand does not count). Cost: after a replay the next hourly run rolls the replayed days up once more |
| B-8 | data | spec 04 s7; `pipeline/replay.py` | A replay rewrites its first snapshot as a "first" one: flows NULL, `flows_done` false, its sold-out rows deleted. For `--all` on a complete archive that is the true first snapshot. For any `--from` range, and for `--all` once the archive has been pruned, it blanks one transition of live flows per stream, again at each later replay (reproduced: hour 00:03 sold 10 → NULL, a sold-out row deleted, `sku_day` sold 12 → 2). The spec says so ("the next one starts fresh"). | R | **fixed** (T): a replay reads the 30 hours before its range only to seed the state and rewrites a snapshot only when it has a state before it, or is the stream's first ever; three tests (a range equals live, the first files gone, a file missing in the middle); spec 04 s7 |
| B-9 | numbers (rule) | spec 04 s4 rule c; `FACTS.md` C4 (measured) | At equal price the most recently posted commodity listing sells first. A vanished listing at the same price as an untouched, more recently posted survivor cannot have sold, yet with tolerance 0 and `<=` it is `sold_likely` (two listings at 100, one vanishes, the newer keeps its 10 units: 10 sold). `first_seen_ts` is in the state. | R | **fixed** (T), agreed by the user 2026-12-18: a vanished commodity listing is not a plausible sale while a listing of the sku at its price that was first seen later is still there; spec 04 s4 rule c with a worked example; D2 counts `same_price_fills` and `newest_first_violations`. Measured, see "B-9 and B-10, measured"; `fah replay --all` on the dev database gives exactly those figures |
| B-10 | numbers (rule) | spec 04 s4 rule b | The market price that guards against overpriced "sales" is taken from the previous book, which contains the vanished listing itself. For a lone listing it is its own price, so the guard cannot fire: one listing at 999,999 g cancelled while `VERY_LONG` is booked as 1 sold for 9,999,990,000 copper. Spec s8 names only "a seller who cancels the cheapest listing". Random-suffix gear is often a lone listing. | R | **fixed** in session 2 (T): rule d, a re-posted lone listing is not a sale; `PIPELINE_VERSION` 4 |
| B-11 | data (if it ever happens) | `lifecycle.py:281-282`, `normalize.py:219` | A duplicated auction id in a snapshot (counted by the normalizer, rows kept) doubles its state rows at every transition: 8,193 rows and 8,192 units "sold" after 12 hours for a 1-unit fill. `FACTS.md`: ids are unique (measured; 0 in the sample). | R | **fixed, in two steps.** First fix (PR 47): refuse such a snapshot as `schema_drift`. That was wrong: it rested on the sample (0 repeats in 72 snapshots), which the report and spec 01 called a measured fact. On the VPS `fah replay --all` stopped at the first such file, and the live collector would have refused about one auctions snapshot in 46. Measured there (2026-12-18, now in `FACTS.md`): 5 of 231 auction snapshots repeat one id, always an auction with a bid; four pairs identical, one differs in `bid` only. **Second fix (T):** one row per id is kept (the higher bid), in the normalizer and wherever a normalized file is read back; copies that differ in anything else stay `schema_drift`. No snapshot was refused in between |
| B-12 | robustness (unreal input) | `lifecycle.py:366-377` | Flow sums run on `Int32` and are cast afterwards: three vanished auctions of 10⁹ units wrap `sold_qty` negative. Needs over 2.1 billion units of one sku in one hour. | R | **fixed** (T) |
| B-13 | clarity | `lifecycle.py:282` | A survivor whose sku or price changed is taken at the new value without a trace (`FACTS.md`: "price never changes" is community knowledge; 0 changes in 738,554 pairs). | R | **fixed** (T): `price_changed`, `sku_changed` in the transition counters and the D2 report |

Checked in the continuation: `diagnostics.report` pools D1 and D2 over the six streams,
but the daily `diagnostic` rows are per stream and carry their own `ok`, so a small
anomalous stream is seen: no defect. Open: a replay with `RAW_RETENTION_DAYS` above
`HOURLY_RETENTION_DAYS` + 7 (`_rewrite` never creates a `sku_hour` piece; today 30
against 77, so it cannot happen). Whether a ranged replay ever ran on the VPS no longer
matters after `fah replay --all` with the fixed code.

**Spec.** Spec 04 s6 said "160 transitions of 60 minutes with flows (8 snapshots
missed)": eight missed snapshots cannot give that (eight in a row leave 159 and a gap,
eight single ones leave 168 covered hours); the numbers are those of "8 transitions
without flows", which is what the test builds. **Changed in the continuation: the words
in brackets only** ("the window's other 8 hours are transitions without flows"); no
value of the example changed. Spec 04 s8 now names the two remaining biases (a lone
listing, B-10; an expiry inside the 10 minutes of `EPS`). Spec 03
s6 `avg_qty` is a mean over rows: a sold-out hour counts as 0 only when the sku had
flows that hour (session 2: who reads it).

**Test gaps (area K).** Mutations of `lifecycle.py` that leave all 47 tests of
lifecycle, pipeline, replay and drills green: `EPS` 0 or `expirable` with `>=`; the
price guard off or with `<`; rule c with `<`; D2 with `<=`; gap minutes floored; the
75-minute D1 limit; never resetting crossed bounds; the upper feasibility bound with
`<=`; a quantity increase counted as new. `tighten()` is called by tests only (two
"spec example" tests exercise it and not the production survivor code). No test for:
replay with a missing normalized file, the gate's fail path, a rollup on a DST day,
`sales_rates` with two streams (the last three were run by hand and are right).

**Checked and right.** `transition` against an independent implementation written from
the spec text: 15,000 random cases (both kinds, NULL prices, partial fills, gaps from
1 minute to 4 hours including 10,829 / 10,830 s, snapshots off the hour), no difference
in state, flows or counters; units balance per sku, no negative flow, the classes
partition the vanished auctions, the result does not depend on row order. Every worked
example of spec 04 s3, s4 and s6. Basis-point comparisons in exact integers. The state
file (written after the commit; a crash in between costs one hour and double counts
nothing). `sales_rates`: covered hours per stream, "since the first row", the window,
the 48-hour floor, half-up average. Rollup: DST days give 23 and 25 rows, median half
up. Replay equals live on a random market with gaps, with and without `--metrics`.

### B-1 in detail

**The rule.** Spec 04 s4: `expirable = not (exp_lo > ts1 + EPS)`, `EPS` = 10 minutes,
where `exp_lo` is the earliest moment the auction can end and `ts1` the snapshot at
which it is gone. Its example: "Bounds [15:00, 16:00], gone at 15:00: expirable".

**Why it is wrong in the model.** `exp_lo` is "last snapshot without the auction, plus
the posting duration". The auction was posted *after* that snapshot, so it ends *after*
`exp_lo`. Gone at a snapshot taken at `exp_lo` therefore cannot be an expiry, except by
the few seconds of snapshot jitter. The rule adds 10 minutes on the side of "could have
expired" and so declares the whole case expirable.

**What it does.** A 2-hour auction absent at 10:00 and first seen at 11:00 has bounds
[12:00, 13:00]. Gone at 12:00: "expirable", so class `ambiguous` (or `expired` when the
price is not a plausible sale). Gone at 13:00: past its end. There is no snapshot at
which a full sale of a 2-hour auction is counted. An 8-hour or 24-hour auction has one
such blind snapshot out of 8 or 24.

**Measured on the dev dataset.**
- 2-hour auctions whose whole life fits the data: about 47% are seen exactly once, i.e.
  vanish at the blind snapshot (house 111 commodities: 12,953 once, 14,793 twice, 65
  three times). Third sightings: 176 of about 72,000 (0.24%); ninth sightings of 8-hour
  auctions: 15 of about 21,000. So the duration model itself is right.
- Among plausibly priced listings 53% of the "possible expiry" vanishes are at the blind
  snapshot; among overpriced ones 11%. Buyers, not timers.
- Units by class, spec rule against `expirable = exp_lo <= ts1 − EPS`: sold (likely and
  certain) 2,511,361 → 3,886,168; ambiguous 2,575,308 → 1,200,501; cancelled 1,101,483 →
  1,424,956; expired 2,911,597 → 2,588,124; sold_certain 207,766 in both.

**Simulated** (the second reviewer, independently: 6,000 auctions through the
production `transition`, half of them sold at a uniform time, snapshot jitter ±8 s).
Share of the true sales by class, spec rule → proposed rule:

| Auction length | `sold_likely` | `ambiguous` | never seen |
|---|---|---|---|
| 2 h | 0% → 52% | 76% → 25% | 24% |
| 8 h | 77% → 88% | 17% → 6% | 6% |
| 24 h | 92% | 6% | 3% |

(24 h was simulated with the spec rule only.) With the proposed rule 5 of about 2,985
true expiries were counted as sold.

**On the VPS** (`fah diagnostics --days 3`, 2026-12-18): ambiguous is 29% to 60% of
the vanished quantity per stream after three days, where the P04 hand-off expected the
share to fall after the first transition. (The lifetime histogram of that output cannot
separate the blind snapshot: hours are floored and the snapshot minute drifts, B-4.)

**Agreed by the user on 2026-12-18.** `expirable = exp_lo <= ts1 − EPS`: an auction
could have expired only if its earliest end lies at least 10 minutes before the snapshot. `EPS` stays, on the
other side: it now absorbs snapshot jitter in favour of "not expired". Cost: an auction
that really ends inside the jitter window (seconds to a few minutes out of 60) and is
plausibly priced is counted as sold.

**What changes.** One spec example ("gone at 15:00: expirable" becomes "not expirable";
the worked commodity example of s4 is unchanged); the two examples become unit tests
(B-6); `PIPELINE_VERSION` 2 → 3; `fah replay --all` on the VPS recomputes the flows of
every hour still in the normalized archive (about 0.6 s per snapshot measured in P04:
10 to 20 minutes for 14 days, six streams), then the daily rows of those days. Every
sales rate, time-to-sell and opportunity score built on sold units moves with it;
P16's calibration has not run yet, so nothing calibrated is lost.

## B-9 and B-10, measured (continuation)

Dev dataset, 72 snapshots, six streams, with B-1 applied.

**The game rule first (C4).** A commodity purchase takes the cheapest listings, and at
equal price the most recently posted. On the data: 3,036 partial fills of commodity
listings (207,766 units). 2,196 of them had at least one other listing of the same item
at the same price that was still there afterwards. Fills that left a strictly *newer*
same-price listing untouched: **0**. Fills that left a strictly *older* one untouched:
489. Per house (fills with a newer one untouched / with an older one untouched):
111: 0 / 144 of 800; 114: 0 / 146 of 777; 117: 0 / 199 of 619. `FACTS.md` C4 was
measured in the game; the sample agrees without exception.

**B-9, the rule.** A vanished commodity listing is a plausible sale only if no listing
of the same item at the same price that was first seen *later* is still there with
units. Otherwise it was not bought: `cancelled`, or `expired` when it could have run
out. Auctions (single items) are not touched: a buyer picks any of them.

| Units | B-1 only | B-1 and B-9 |
|---|---|---|
| sold (likely and certain) | 3,886,168 | 3,730,672 (−155,496, −4.0%) |
| ambiguous | 1,200,501 | 583,922 |
| cancelled | 1,424,956 | 1,580,452 |
| expired | 2,588,124 | 3,204,703 |

Value of the units no longer counted as sold: 137,139,860 copper (0.7% of the sold
value). Listings that change class: 833 from sold to cancelled, 1,790 from ambiguous to
expired; all commodities. The large move from ambiguous to expired is the useful part:
those listings could have run out, and the rule now knows they were not bought.

**Agreed by the user on 2026-12-18 and coded.** The change also adds two counters to
the daily D2 diagnostic (`same_price_fills`, `newest_first_violations`), so the game
rule stays under watch on live data. A replay of the dev database with the final code:
sold 3,730,672, ambiguous 583,922, cancelled 1,580,452, expired 3,204,703, sold value
19,676,500,468 copper, the figures of the table.

**B-10, a lone listing.** The price guard compares a vanished listing with the market
price of the book before, and for the only listing of an item that is its own price.

| | Lone listing | All single-item auctions |
|---|---|---|
| listings counted as sold | 103 | 31,342 |
| value | 276,885,748 copper (2.6%) | 10,546,310,676 copper |
| median price | 169 g | 1.9 g |

Of the 103: 38 were followed in the same snapshot by a new listing of the same item at
or below the price (15,917 g of the 27,689 g: 57%), 16 by a new listing above it, 49 by
none. One item ("Forest Defender's Axe", house 114) was "sold" four times in seven
hours at 800 to 900 g while it was the only listing each time. Commodities: 19 lone
listings, 1,592 units. Only 1 of 97 such items had other auctions in the sample priced
above three times their median, so a reference price from history would catch almost
nothing on 12 hours of data; the re-post test catches the larger part of the gold.

Candidate rule for session 2 (not coded): a lone listing that vanishes and is followed
in the same snapshot by a new listing of the same item at or below its price was
cancelled and re-posted, not sold. Session 2 first reads what the statistics and the
strategies do with one dear "sale" (areas E and F) and the VPS figures over three days
(`scripts/p15-checks.sql`, queries 5 and 6).

## Area C: database (migrations, indexes, queries, partitions, retention)

**Read.** Spec 02, spec 10 (backup, retention), all migrations 0001 to 0016,
`db/migrate.py`, `db/backup.py`, `db/partitions`, `analytics/rollup.py` (retention),
`analytics/latest.py`, `deploy/restore.sh`, and every SQL statement in the backend
(`api/`, `analytics/`, `strategy/`, `ledger/`, `alerts/`, `collector/`), with `EXPLAIN`
on a database filled to a synthetic year.

| Id | Severity | Where | What happens | Conf. | State |
|---|---|---|---|---|---|
| C-1 | robustness | `analytics/latest.py` `_REFRESH_SQL` | A sku in both streams of a house (different `ts`) broke the primary key of `sku_latest`: that stream's rows froze and `refresh_all` raised. | T | fixed: `qty > 0` and `ON CONFLICT DO NOTHING` |
| C-2 | data | `rollup.py` `apply_hourly_retention` | After refusing a piece the loop went on and could drop a newer one. `_protected_days` guards only the days before the oldest remaining piece, so a later wide rollup would delete that week's `sku_day` rows. | T | fixed: stop at the first refused piece |
| C-3 | data | `db/backup.py:495-498` | Restoring a dump that is not the newest loads day files newer than the dump: `sku_hour` and `sku_day` run past `snapshot`, and the restored sequence hands out snapshot ids those rows already carry (`sales_rates` joins on `snapshot_id`). | R | **fixed** (T): nothing after the dump's last snapshot is loaded; later hours are deleted and the last two realm days rolled up again |
| C-4 | robustness | `backup.py:123-128`, `deploy/restore.sh:50-52` | Hourly backup files are kept retention + 8 days; restore loads them all and compares counts. From the first retention drop (**2027-03-12**) every restore reports FAILED, and `restore.sh` (`set -e`) then leaves worker and api stopped. | R | **fixed** (T): hourly files of days before the dump's oldest piece are skipped; `restore.sh` starts the services again whatever the result and prints `restore FAILED` |
| C-5 | robustness | `backup.py:358` | The dump is renamed into place before the day files and the side file are written: a failure in between leaves a dump without side file as "latest". | R | **fixed** (T): the dump gets its name last; a failed run removes its dump and side file |
| C-6 | data | `rollup.py` retention guard | The guard checks that a house-day has *any* `sku_day` row, not that the day is complete (spec 02 s7: "verified complete"; spec 03 s6: "has rows"). With B-7 fixed the known way to a partial day is closed. Since C-2, one house-day without a row holds back every later drop until `fah rollup` is run; whether anything alerts on the refusal is to check. | R | **not fixed: the proposed fix was wrong.** Rolling a piece's days up right before the drop contradicts two existing tests and, on a restored database (daily rows present, hourly rows of old days absent by design), it deleted `sku_day` rows in a reproduction. Corrected proposal (about 35 lines): `rollup_range(..., keep=...)` that never deletes a day it has no hours for, called only for the days the guard finds missing; and a `diagnostic` row `hourly_retention` with `ok = not refused`, because a refusal alerts nobody today. Not urgent: the first drop is on 2027-03-12 |
| C-7 | robustness | retention guard query | Scans all of `sku_day` once per candidate piece (660 ms at 2.4 M rows, grows for ever). | R | **fixed** (T): the pairs of the piece first, then one index probe each |
| C-8 | robustness | `job_run`, `diagnostic`, `alert_event` | No retention (about 490,000 rows and an estimated 350 MB a year); on a synthetic year the `job_failed` window query takes 446 ms and the System page's `DISTINCT ON` 378 ms. Spec 02 s7 has no row for them. | R | **decided by the user 2026-12-18: 90 days**, always keeping the two newest finished runs per job and the newest `diagnostic` per (name, house). To build in session 3: the delete in the daily maintenance after a check of every reader of `alert_event`; a migration adds `alert_event (rule_id, fired_at DESC) WHERE rule_id IS NOT NULL`. Readers found so far: the longest automatic look back is 14 days (`job_run`) and 7 days (`diagnostic`) |
| C-9 | data | `backup.py` restore `--replace` | The target database is dropped before the dump is known to be readable (a truncated dump leaves an empty database). | R | **fixed** (T): the whole dump is read first (`pg_restore --file=/dev/null`; `--list` reads only the table of contents and passes a dump cut short in its data) |
| C-10 | robustness (low) | `db/migrate.py:57-65` | `schema_migrations` is created before the lock (two first runs at once: one errors); a new file with a lower number than an applied one is applied. | R | **fixed** (T): the lock comes first; a file numbered below an applied one is refused with the reason |
| C-11 | robustness (low) | `ensure_sku_hour_partition` | Two creators at once: `DuplicateTable`; no `lock_timeout` on create or drop. | R | in part. Drop: **fixed** (T), it waits 10 s for its lock and otherwise leaves the piece for the next run. Create: needs a migration (the function gets `SET lock_timeout`, `CREATE TABLE IF NOT EXISTS` and a handler for `duplicate_table`); proposal for session 3 |

Checked in the continuation. **Fixed** (T): leftover `.tmp` files of a killed backup
are removed by the next run; a damaged day file ends the restore with an error that
names it. Open, each a proposal for session 3 (area L) unless marked:
- `_SIZED_TABLES` lacks `opportunity` (and the other tables added since P07), so the
  size figures and the projection miss them. VPS: `SELECT count(*),
  pg_size_pretty(pg_total_relation_size('opportunity')) FROM opportunity;`
- The retention cutoff is by wall clock: after a long outage it would drop pieces the
  statistics still read. Proposal: `cutoff = min(now, newest snapshot ts) - retention`.
- The hourly rollup's `DELETE FROM sku_day` has no house predicate (646 ms sequential
  scan at 2.4 M rows).
- `SELECT count(*) FROM sku_hour` in `status.py:54-56` is read by the `fah status`
  command only, not by a page: left.
- `fah restore` does not print `hourly_skipped`, `after_dump_files`, `after_dump_rows`;
  `docs/operations.md` does not yet describe the new restore behaviour.
- After restoring an older dump the day files of later days stay in the backup folder.
- `test_backup.py` uses the fixed scratch database name `fah_restore_test` (two test
  runs at once collide).
- `partition_bounds` parses display text (`DateStyle`); `sku_hour.qty` is `INT`,
  `book_level.qty` `BIGINT`: left, no failing input found.

**Spec 02 and 10.** Corrected in session 1: the `sku_hour` comment said "monthly".
Corrected in the continuation: the indexes of `opportunity`, `alert_event`, `job_run`
and `diagnostic` as the migrations have them; the `watchlist` key; migration 0010's
columns and view; the two `ON DELETE CASCADE`; that `gold_per_day REAL` is exact only
to 16.7 million copper a day; a storage row for `job_run`, `diagnostic` and
`alert_event` ("kept for ever", C-8); spec 10 s4 (one rule for the backup, what restore
loads and skips) and s5 (week pieces of the coming eight days). Still to check: "up to
77 days" of hourly history is untrue until 2027-03-12 (the December monthly partition:
up to 86).

**Checked and right.** All money `BIGINT`, all times `timestamptz`; every `ON CONFLICT`
target has its index; week-piece bounds (UTC Monday, month clip, year end, DST); 0016 on
a filled database loses nothing and re-runs clean; a missing partition never loses a
snapshot; the retention cutoff keeps 70 days; day files are cut consistently; dump
rotation; one transaction per migration and the checksum refusal; seeds; cascades on
user deletion; all dynamic SQL from whitelists or bound parameters; per-user filters on
every per-user table; replace-all writes in one transaction; the four advisory lock keys
are distinct; no read after `as_of` in the live paths; partition pruning measured for
`sales_rates`, the `sku_latest` refresh, the statistics load and the rollup.

## Session 2: method

Four reviewers (subagents on the same model, each given the spec and the files, not a
conclusion): D1 fees and profit, D2 strategies and the per-user feed, E statistics, F
crafting. Fixes were written in separate working copies, one fixer per area, and read
by me before they went onto the branch. Three fixers were stopped by a usage limit;
their finished commits were taken over after reading, the unfinished part of area E
(E-2, E-4) was completed and checked by me (both tests fail on the old code), and D1-3
was not started. The whole suite was run on the combined branch afterwards.

Baseline at the start of the session: 668 tests passed. After: 719 passed with the dev
dataset present (51 new tests), `ruff` and `mypy` clean; frontend 102 tests (99 before),
`eslint`, `tsc` and the build clean; page checks `flips.cjs`, `ledger.cjs` and
`crafting.cjs` pass on their seeds.

## The server checks of 2026-12-18 (pasted by the user)

| Check | Result | Consequence |
|---|---|---|
| 1 duplicate ids | 5 snapshots | as expected (session 1) |
| 2 vendor prices from an embedded tooltip | 114 rows | **false alarm of the query.** All 114 are armor-set pieces: the tooltip links the other set pieces (item links in quality spans) before the sell price, which the query took for an embedded tooltip. Four fetched from Wowhead agree with the stored price and with the parser: 16680 → 13,535 c, 273920 → 27,585 c, 10329 → 3,151 c, 286980 → 447 c. No `UPDATE`. The query now uses the parser's own marker; fixture `wowhead_16680.json` and two tests pin a set piece. The fixture showed that the tooltip sanitiser dropped Wowhead's `indent` class (set lists lost their indentation): allowed, with a style |
| 3 replay | six streams at version 3, 78 snapshots, 77 with flows | B-1 and B-9 are in the stored history |
| 4 row ratio (A-12) | smallest 0.734 to 0.786 per stream; 0.856 to 0.896 between snapshots at most an hour apart | threshold 0.5 chosen by the user |
| 5 lone listings (B-10), auctions, 3 days | 1,439,193 units and 7,710,300 g counted as likely sold; lone listings 129,260 units (9.0%) and 429,526 g (5.6%); of these with no reference price 58,317 units / 186,895 g, above three times the reference 1,897 / 14,786 g, followed by a new listing at or below their price 8,151 / 117,491 g. Commodities: lone 41,654 units, 5,329 g; re-posted 172 units, 2,599 g | the re-post rule (below) |
| 6 dearest "sales" | Teebu's Blazing Longsword 8,701 g and 3,500 g on 114, 4,500 g and 3,501 g on 111 | four "sales" of one rare sword in two days: re-listing is the likelier reading; see E-3 |

Added to `scripts/p15-checks.sql`: query 7 (the C4 counters on live data: partial
fills, same-price fills, newest-first violations), 8 (prices of 0 in `sku_hour` and
`book_level`), 9 (lone listings by price band and by what followed).

## Carried over from session 1

| Id | State now |
|---|---|
| A-12 | **fixed** (T). The user chose "refuse under half". `normalize(..., prev_n_rows, prev_gap_min)` raises `SchemaDriftError` when the snapshot holds under 50% of the rows of the stream's previous snapshot and that one is at most `max_gap` (180 minutes) older; after a longer gap any size is accepted, so a market that really shrank is taken an hour or a maintenance later. Seven cases and a database test; spec 01 s4 |
| A-13 | **fixed** (T). A commodity `unit_price` of 0 is dropped as "no price" (`dropped_no_price`); an auction whose `buyout // quantity` is 0 has no unit price. Spec 03 s1. Check 8 looks for zeros already stored |
| A-20 | check 2 was a false alarm, see above; nothing stored was wrong |
| B-3 | **answered.** Sales reach the statistics as sums over covered minutes (`sales_rates`) and as day sums, so the 179-minute maintenance pair counts once and correctly: 2 units an hour for 7 days gives 48.000 a day with and without the gap (R). No hour-binned sales statistic exists in `analytics/`. One exposure outside the area: `api/market.py:509-514` returns `sold_qty` per row without `gap_minutes`, so the chart's bar after maintenance holds three hours. Recorded for session 3 (area H/I) |
| B-10 | **fixed** (T), rule d of spec 04 s4, chosen by the user: a vanished listing that was the only priced listing of its sku, followed in the same snapshot by a new listing of the sku at or below its unit price, was re-posted. It is booked as cancelled (or expired when it could have run out), both kinds; a bid-only listing is not a second listing. `PIPELINE_VERSION` 4, counter `lone_reposts` in the snapshot diagnostics. Dev sample replayed: auctions sold 31,342 → 31,304 listings, sold value −15,917 g (−1.5%); commodities −464 units, −108 g; 56 and 9 re-posts. What stays: a lone listing with no successor still counts as sold whatever its price (spec 04 s8) |
| X-2 | = E-2, **fixed** |
| X-5 | = E-5: the rows are wanted; spec 02 corrected |

## Area D: fees, profit, strategies, sizing, daily plan, per-user filtering

**Read.** Specs 05 and 07 (and 08 s3 for revenue). `strategy/fees.py`, `planner.py`,
`strategies.py`, `advisor.py`, `settings.py`, `generate.py`, `allocator.py`,
`personal.py`, `api/opportunities.py`; the fee call sites in `crafting.py`,
`craft_job.py`, `ledger/core.py`, `api/ledger.py`, `api/market.py`, `api/help.py`; the
trade form and `lib/ledger.ts`; `sales_rates` and the path from `sku_hour` to the tier;
their tests.

| Id | Severity | Where | What happens | Conf. | State |
|---|---|---|---|---|---|
| D1-1 | numbers (stored) | `pages/Inventory.tsx` (edit form), `lib/ledger.ts`, `ledger/core.py:188` | The edit form was prefilled with the stored cut and sent it back; the server computes a cut only when none is sent. A sale of 100,000 c edited to 200,000 c kept the cut of 5,000 c (10,000 c is right); moved to Blackwater it kept 5,000 c where 15% is 30,000 c | T | **fixed**: the API marks a cut that equals the computed one (`cut_computed`); the form then leaves the field empty, so the cut follows the edit. A cut the user typed is kept |
| D1-2 | numbers (none while `COMPETITION` is 1.5) | `strategy/advisor.py:64-73` | The sell advisor called `fees.sale_plan` without the competition setting the planner and crafting pass. At 3.0: advisor net 9,264 c (q 0.851) where the plan gives 8,652 c (q 0.614) | T | **fixed** |
| D1-3 | robustness (tests) | `tests/` | The suite passes under four mutations: deposit multiplier 1 on every house, competition never passed, 5% cut on every house in the ledger API, 500/1 for every house in generation. The code is right today (two passing checks: route to 117 deposit 20,250 c = 225 x 30 x 60% x 5; Blackwater sale of 20,000 c, cut 3,000 c) | R | **recorded** for session 3 (area K): three tests |
| D1-4 | clarity | `advisor.py:146-234` | No `deposit_unknown` flag when `vendor_sell` is NULL (spec 05 s3: "callers set the flag"): "fair, net 9,500" with no mark | T | **fixed**: flag set; the chips on the Dashboard and Inventory explain it |
| D2-1 | robustness (old advice shown as fresh) | `strategy/generate.py`, `craft_job.py`, `alerts/engine.py`, `api/opportunities.py`, `api/crafting.py` | A house's "snapshot" was the newest of its two streams. (a) One stream stuck: commodity dips from a 6-hour-old book, page says 5 minutes, not stale. (b) The streams of one hour processed in two poll rounds: generation, crafting and alert rules had run for that time and skipped the second stream until the next hour (dev sample: 1 of 36 house-hours) | T | **fixed**: a run records the snapshot of each stream it read and is due when either is new; age and "stale" follow the older stream (`complete_to`); specs 02, 07, 09 |
| D2-2 | numbers, across users | `generate.py` (row time), `api/opportunities.py` | Every row of a run carried the snapshot time of the house the run was for. The route 111 → 117 carried 117's time, so units another user bought from 111's book came off the dip but not off the route (dip 15, route still 20). Two entries for one book overwrote each other instead of adding | T | **fixed**: a row carries the time of the house it buys on; taken units are summed per book |
| D2-3 | numbers (a row missing, never a wrong one) | `strategies.py:94-95`, `generate.py:393-396`, `personal.py:42-57` | Only plans that pass without a budget are stored. A plan that fails the conservative-profit test at full size but passes at the size a user's budget allows is not offered to that user. 25 of 60,000 random books | T (scratch) | **recorded**: spec 07 s6b now says so; candidate for P17 |
| D2-4 | numbers (rule) | `api/opportunities.py` (plan) | The plan did not count the stock held: `allocate` has `spent`, nothing passed it. Budget 200,000 c, 150,000 c in stock: 73,000 c planned on top | T | **fixed**, the user's decision: `spent` is the cost of all open positions; a purchase logged from a row of the current book is not charged twice (`paid`); totals carry `held` and `used`; spec 07 s6, help |

**Also tested now (gaps, no defect):** the position cap where the share of the budget
falls just under a whole copper (0.35 x 180), and "stale from 75 minutes" at 74 and 76
minutes (the only test used a snapshot days old).

**To check (read only, not confirmed).** A user who chooses Blackwater as home adds
dips on 117 to every other user's feed (the reach rule of s6b allows it literally).
`api/opportunities.py` applies `LIMIT 1000` before the per-user craft filter and
sizing, so counts are of the cut list. Units logged as bought have no upper bound: a
typo of 1,050 against a 60-unit deal removes it for everyone until the next snapshot.
Vendor flips take `item.vendor_sell` at confidence 1.0 whatever its source. Generation
does not compare `sku_stats.as_of` with the snapshot (after a failed statistics run it
uses the older statistics and counts as done). A cycle row that needs sizing is dropped
when requested after its buy window. Suffixed gear takes the base item's vendor price
for the deposit. `advisor.peak_candidates` truncates the forecast price (`int(v)`), not
half up. The class rule of the plan counts the plan's rows, not the stock held.

## Area E: statistics, seasonality, forecast

**Read.** Spec 06, spec 02 s2-3, spec 04 s5, 6, 8. All nine modules of `analytics/`,
`api/analytics.py`, `api/timing.py`, `sales_rates` (migration 0005), the worker's
calls, `generate.load_stats`, ten test files, `tests/synth_house.py`.

| Id | Severity | Where | What happens | Conf. | State |
|---|---|---|---|---|---|
| E-1 | numbers (an hour late) | `analytics/stats_job.py` (`stats_due`), `analytics/latest.py` (`rates_due`) | "Due" compared the newest snapshot time with the last run's `as_of`; both streams of a house carry the same time. A stream processed a poll round after the other got no statistics that hour: no forecast, z and days of supply from the previous hour under the new time, no row for newly listed skus; the 7-day rates in `sku_latest` likewise | T | **fixed**: the run stores the snapshot ids it read (`setting` row `stats_job:<house>`); `rates_as_of` is not moved forward by a refresh of the other stream |
| E-2 (= X-2) | robustness (load) | `stats_job.py` (`seasonal_due`) | The daily seasonal run was known as done by the rows it wrote. With no sku old enough (9 covered days: the VPS until about 2026-12-25) it writes none, so it and the full residual recompute ran again at every hourly run from 05:00; on Mondays the recompute covers every sku. Measured on 3,000 skus: 24 s a run against 1.3 s; inferred about 6 minutes per 45,000-sku house per run (spec: 5 minutes for the whole job) | T | **fixed**: `daily_due` reads marks `seasonal` and `full`, written when each part has finished |
| E-3 | numbers (rule) | `sales_rates`, `stats.liquidity` | One dear lone "sale" is summed without a cap. Unmoved: fair value, volatility, z, slopes, seasonality, forecast (listing prices only), so limit and sell prices stay. Moved: `gold_per_day`, `avg_sale_price`, sell-through of a thin sku, and through the gold threshold the tier. 5 real sales a day at 1 g plus one lone 8,701 g: 5 → 1,248 g a day, tier C → B; 20 a day at 1 g: B → A. The four sword "sales" of check 6, modelled as one sku over 3 days: 1.33 a day, 6,734 g a day, tier C | R | **partly fixed** by B-10 rule d (the re-posted ones). **Decision** for the rest, see below |
| E-4 | robustness | `stats_job.py` | The seasonal rows are stored before the recompute starts. A run that died during the recompute was retried with "seasonal done" and skipped the recompute: Monday's recompute of every sku lost for a week | T | **fixed** with E-2: the recompute has its own mark, written after its rows are saved |
| E-5 (= X-5) | clarity | `stats_job.py`, spec 02 s3 | A sku that sold out this hour keeps a `sku_stats` row (16 of 1,179 on the dev sample) with days of supply 0 and the z of the last price. The sell advisor and the ledger read such rows; the market table joins from `sku_latest` and does not show them | R | **spec corrected** (02 s3 said "listed"); no code change |
| E-6 | numbers (hypothetical) | `stats_job.build_grid`, `stats.daily_medians`, `forecast.band` | A newest price of 0 gives z = −inf without a flag and −inf residuals for 28 days; at 10 of 100 residuals the quantile is NaN and `fc.band` raises, failing the house's run. No zero in the dev data (lowest price 8 c) | R | source closed by A-13; the guard in analytics is **recorded** for session 3 (4 lines) |
| E-7 | numbers (small) | `seasonality.py:126-133`, `stats_job.py` | On the two clock-change days a year one consistency cycle has its sell window an hour off, and the daily run falls at 04:00 or 06:00 realm time. The bins themselves are right (23 and 25 slots) | R | **recorded**; before 2027-03-28 |
| E-8 | numbers (tiny) | `stats_job.py:440-458` | A sku with exactly two covered days and 48 points gets `vol` NULL where the spec's reference gives 0.02; without a fair value nothing uses it | R | **recorded** |
| E-9 | clarity | spec 06 s3 | "Thresholds are settings": no setting exists | read | **spec corrected** |

**Rules no test pins** (six mutations left all 48 analytics tests passing): `SHRINK_K`
2 → 50, `MIN_CYCLES` 3 → 1, `seas.DAYS` 30 → 37, `stats.SEEN_DAYS` 30 → 60,
`NOW_MAX_AGE` 2 h → 9 h, `quality.MIN_EVAL` 100 → 1. Recorded for session 3 (area K).

**To check.** `stats_job.py` reads the tier positionally from a right join (aligned in
30 trials up to 1 M rows; polars promises no order). `.unique("sku_id")` picks an
arbitrary row only for an item in both streams. A sku with two days of history gets a
168-hour band from the pooled residuals of other skus with no marker (follows the spec).

## Area F: recipes and crafting

**Read.** Spec 08. `metadata/recipes.py`, `strategy/crafting.py`, `craft_job.py`,
`api/crafting.py` and its helpers, their tests (51). The dev database holds no recipes,
so every case is synthetic.

| Id | Severity | Where | What happens | Conf. | State |
|---|---|---|---|---|---|
| F-1 | numbers (advice outside the profile) | `api/crafting.py` (`recipe_detail`) | The recipe page showed the owner's craft opportunity without the user's profile filter: a tier C product "in today's recommendations: craft 5" for a balanced user whose list and plan did not have it | T | **fixed** |
| F-2 | robustness | `craft_job.py`, `worker.py` | Results and active craft opportunities stayed on a house nobody calls home any more (cleanup ran only in a house's own run) | T | **fixed**: `drop_unused_houses` after the loop |
| F-3 | data | `metadata/recipes.py` (`walk`), `craft_job.py` | A 404 on a listed profession or skill-tier document read as "no tiers": the store replaced everything (30 recipes → 0), emptied the results, reported "ok" and waited 7 days; the last craft opportunities stayed active | T | **fixed**: a listed profession or tier that is missing raises `RecipeLoadError` (nothing stored); with no usable recipe the house's results are cleaned. A single recipe document that is missing is still skipped. Not run against the live API in this session |
| F-4 | robustness | `craft_job.py` | The worker's run could delete the result of a settings save made while it calculated (the owner list was read before, the lock covered only the write) | T | **fixed**: owners and fingerprints are read again under the lock |
| F-5 | clarity | `crafting.py`, spec 08 s5, `lib/crafting.ts` | Stop reason `max_crafts` was in neither the spec nor the labels ("Stops at 1,000 crafts: .") | T | **fixed** |
| F-6 | robustness | `recipes.py`, `crafting.py:116` | A yield of 0 was accepted and divided by: `ZeroDivisionError` out of the calculation, and the worker skipped the remaining home houses | T | **fixed**: refused at load (`no_product`; an override with it is an error) |
| F-7 | clarity | `api/crafting.py` (search) | `%` and `_` in the search were wildcards (`q=%` returned everything). A bound parameter, not an injection | T | **fixed** |
| F-8 | numbers (no recipe affected) | `recipes.py:220-228,251` | Faction-specific products follow the first admin's home house. 0 of 2,494 recipes have one | read | **recorded** |

**To check.** The cooldown cap holds per acquire call, not over a whole tree (needs a
real tree that uses a cooldown product twice). Whether transmutes share one cooldown
(FACTS is silent; an in-game check). A character's house is ignored: a Horde
alchemist's skill counts on 111 (the spec says "union of characters"). Vendor items
are global (faction vendors). The default home house is a setting in the job and the
constant 111 in the API. `details.reagents[].unit_cost` is a float (a displayed
average). Weak tests: `test_craft_job.py:120` cannot fail, `test_crafting.py:158`
asserts only `> 0`.

## Decisions for the user (none blocks; proposed for P16 or P17)

| # | Spec | What looks wrong | Effect | Proposal |
|---|---|---|---|---|
| S1 | 05 s5 | `expected_days = (D/1440)/q` is not the time to sale of the spec's own model: with re-listing the mean time is `days_to_sell` for every duration. The holding cost differs between durations only through counting the whole last posting, which favours short postings | dev estimate: 2 h chosen for 405 of 1,163 sku-house rows (35%), all at q about 0.24 | P16 measures real time-to-sale first; then one formula for all durations |
| S2 | 05 s5 | The clip of q at 0.02 caps a 2-hour posting's expected days at 4.17 whatever `days_to_sell` is: 1 unit at 50 g that sells once in 15 days is advised "2 h, about 4.2 d" | advice on slow items is too optimistic; the planner limits days to sell, the advisor does not | with S1 |
| S3 | 08 s3 | `revenue_one = proceeds(s) * expected_yield` is the form spec 05 s1 forbids (`n * proceeds(s)`): yield 5 at 19 c gives 95 c where `proceeds(95)` is 91 c | coppers | P17 |
| S4 | 05 s3 | Non-stackables are one auction each, so the deposit's floor and 1-copper minimum apply per auction; the spec applies them once per `n` | coppers on cheap gear | measure one posting in game, then decide |
| S5 | 08 s2 | A reagent needed directly and inside a sub-craft is priced twice from the cheap end of the book ("slightly optimistic" in the spec): 3 units at 4 c, 2 needed directly and 2 in the sub-craft: cost 16 c and a list of "4 units at 4 c" where 3 exist; with 50 more at 60 c the true cost is 72 c | cost too low and a shopping list that cannot be filled, for users with sub-crafts on (the default) | P17: walk one shared book per reagent |
| S6 | 06 s3 | The tier's gold threshold reads `gold_per_day`, which one dear sale moves (E-3) | a wrong tier B or A for a thin item | test the threshold on `sold_per_day x min(avg_sale_price, fv)`; decide with P16's calibration |
| S7 | FACTS | Blackwater's 15% cut and fivefold deposit are COMMUNITY facts (the in-game check C2 was on a faction house) | every Blackwater profit | one posting and one sale on Blackwater, noted in FACTS |
| S8 | 07 s1 | The reason given for the epsilon (0.2 x 30 x 2) is exact in binary; a case that needs it is 0.35 x 180 | none (now tested) | reword with P17 |

## For session 3

Besides areas G to L and C-8: the three fee tests of D1-3; tests for the six analytics
constants; the analytics guard of E-6; the market chart's bar across the maintenance
gap (B-3); the "to check" lists of D, E and F above; E-7 before the clock change of
2027-03-28. After the deploy: the output of `scripts/p15-checks.sql` (check 2 should be
empty, 7 should show no newest-first violations, 8 no zeros, 9 the price bands of the
lone listings that are left) and of `fah recipes load` (F-3 on the live API).

## Found on the way in later areas

From the SQL reading; sessions 2 and 3 take them up in their area. All reproduced (R).

| Id | Area | Severity | Where | What happens | Proposed fix |
|---|---|---|---|---|---|
| X-1 | F, G | numbers, across users | `api/opportunities.py:182-198`; `api/ledger.py:192-223,278-306` | `taken_by_others` joins trade → trade_advice → opportunity without `t.sku_id = o.sku_id AND t.house_id = o.buy_house`, and `create_trade` accepts any non-craft `opp_id`. One user's logged buy of any item with opportunity id X removes X from every other user's feed. | **Fixed in the continuation (T):** the two join conditions; `POST /api/trades` answers 400 for a non-craft opportunity of another sku or, for a buy, another house (specs 07 s6b, 09). `update_trade`, craft logging and CSV import: to check in session 3 (area G) |
| X-2 | E | robustness | `analytics/stats_job.py:140-150` | `seasonal_due` reads `max(as_of)` of `seasonal_summary`; a run that writes no rows is due again every hour (a house's first 10 days: the VPS now). `stats_due` may share the pattern. | Its own marker. **fixed** in session 2 (E-2) |
| X-3 | G | robustness | `ledger/store.py:205-232` | `close_min_lookup` has no `house_id` predicate: a scan of all of `sku_day` (144 ms at 3.5 M rows against 0.8 ms with it). | `house_id = ANY(...)` |
| X-4 | H | robustness | `api/market.py:473-505` | `sku_history` with a `from`/`to` without time zone: `TypeError`, HTTP 500. | Read as UTC, or 400 |
| X-5 | E | numbers (low) | `stats_job.py:426-427` | The newest-snapshot rows lack `qty > 0`: sold-out skus get `sku_stats` rows (spec 02 s3: listed only). | Add the filter. spec 02 corrected in session 2 (E-5): the rows are wanted |

To check there: `.unique("sku_id")` picks an arbitrary row when a sku is in both
streams; `recipes.py:443-452` joins without house or time; `item_search` orders without
a unique tie-break; `create_user` race (500 instead of 409); `create_rule`
count-then-insert race; `ILIKE` wildcards not escaped in the crafting search.

## Session 3 (2026-12-18 and 19): areas G to L, the carried-over fixes

**The reviewers' sections, finding by finding, are in `docs/plan/review-P15-session3.md`;
the failing tests and scripts behind them in `docs/plan/review-P15-repro/`.** This part
holds the server checks, the state of what was carried over, the counts, the questions
and the list for session 4.

### Method

Seven reviewers (G1 ledger and sell advisor, G2 alerts, h1 login and users, H2 data
endpoints, i frontend logic, J deploy, L hard rules) and two fixers for the carried-over
points (`opsa` collector, pipeline, statistics job; `opsb` database, retention, restore),
all subagents on the same model, each with the spec and the files and no conclusion to
confirm. The reviewers changed nothing; the fixers worked in their own working copies,
a failing test first, one commit per item; I read the retention's delete and the
statistics change before taking the commits over. All nine were stopped by the account's
usage limit about fifteen minutes after their start and were continued the next day, at
most four at a time. Baseline 719 backend tests; after the fixes 757, `ruff`, `ruff
format --check` and `mypy` clean; the frontend's help tests pass (no other frontend file
changed).

### The server checks of 2026-12-18 (after the deploy of session 2, pasted by the user)

| Check | Result | Consequence |
|---|---|---|
| `fah recipes load` | 12 professions, 2,494 recipes (2,311 ok, 183 service), 14 overrides; two HTTP 500 answers retried with success | F-3's refusal of a missing profession or tier holds on the live index; the open check of session 2 is closed |
| 1 duplicate ids | 5 snapshots | as measured before |
| 2 vendor prices from an embedded tooltip | no row | the corrected query is right |
| 3 replay | six streams at version 4, 80 snapshots, 79 with flows | rule d (B-10) is in the stored history |
| 4 row ratio | smallest 0.734 to 0.786 per stream, 0.856 to 0.896 within an hour | unchanged; the threshold 0.5 has room |
| 5 lone listings, auctions, 3 days | likely sold 1,403,004 units and 7,436,150 g; lone listings 119,915 units (8.5%) and 306,251 g (4.1%; 5.6% before rule d); re-posted 0 | rule d works; what is left has no successor at or below its price |
| 6 dearest lone "sales" | Teebu's Blazing Longsword 4,500 g, 3,501 g (111) and 3,500 g (114) remain; the 8,701 g one is gone | three "sales" of one rare sword in two days with no listing after them: decision S6 (a cap), not a rule of the lifecycle |
| 7 newest first (C4) | 270 violations in 62,496 same-price fills (0.43%): 111 137 of 26,839, 114 97 of 25,423, 117 36 of 10,234 | see below |
| 8 prices of zero | 0 and 0 | A-13 has nothing stored to repair |
| 9 lone listings by price, whole history | lone 367,603 g of 8,763,961 g (4.2%); none followed by a new listing below or at the price; followed by one above it: 17,456 listings, 61,633 g; from 1,000 g up 6 of 38 listings and 14,841 g of 86,234 g | the 17% of the top band is S6's case |

**Check 7.** The counter is right (`lifecycle.py`, the D2 block: a partial fill of a
listing while another survivor of the sku at the same price, first seen at a later
snapshot, kept its whole quantity). "First seen later" means "posted later" without
exception, so these are 270 real cases in which the newest listing at a price was not
taken first. The dev sample had 0 in 2,196, where a uniform 0.43% would give 9; so they
are not spread evenly over items and hours. Two candidates, neither verified: a buyer's
own listing is skipped (a flipper who holds the newest listing at a price and buys
through that price), or Blizzard's snapshot is minutes out of date for some listings
(the fill happened before the newer listing was posted). Rule c of spec 04 section 4
(B-9) errs in at most about this share of the cases it decides and is kept. `FACTS.md`
has the measurement. Check 10 (new) gives the violations by gap length, by realm hour
and the ten snapshots with most. An in-game check would settle the first candidate:
with your own listing the newest at the lowest price, does a purchase skip it?

### Carried over from sessions 1 and 2

| Id | State now |
|---|---|
| C-8 | **fixed** (T): `db.jobs.prune_logs` in the daily maintenance, `LOG_RETENTION_DAYS` 90, migration 0017 (four indexes: three by time for the delete, one `(rule_id, fired_at DESC)` for "Last fired"). The delete keeps more than the two rules decided, because readers need it: the two newest finished runs per job; the newest `ok` run per job, house, one-user flag and `from` flag (the "is a run due" tests and the hourly rollup read it); the newest diagnostic per name, house and stream (`schema_drift` is read per stream; a missing house is a house of its own); the newest event per rule ("Last fired") and the newest digest per user. `alert_state` is not touched. An event that waited 90 days for Discord is deleted unsent. 508,256 synthetic rows: the delete uses the indexes. Specs 02 s7 and 10 s5 |
| C-6 | **in part** (T): before the retention the maintenance fills a house-day that has hours and no daily row (insert only: it never deletes a daily row, the fault of the first proposal), and writes a diagnostic `hourly_retention` (`ok` false when a piece was refused). The guard still tests "has rows", not "complete". A refusal still alerts nobody: a diagnostic with `ok` false only shows as "check" on the System page; a built-in rule belongs to the alert fixes of session 4 |
| C-11 create | **fixed** (T): migration 0018, the function waits 10 s for its lock and two creators of one piece both succeed |
| A-3 rest | **fixed** (T): an undecodable archived body is one `schema_drift` and skipped; a damaged normalized file is rebuilt from the raw body while that is there. Two earlier tests made recovery fail with exactly that input; their trigger was changed (a constraint that refuses the snapshot), no expected value |
| A-9 | **fixed** (T): a `Last-Modified` more than 5 minutes ahead of the clock is an error of that poll; `poll_all` takes the clock |
| A-14 | **design, not built** (about 35 lines and a changed worker loop; an outage over 3 days would still lose bodies to the prune). In the session 3 file |
| A-28 | **fixed** (T): one metadata run at a time (advisory lock); the commands wait and say so, the worker skips its step for that cycle |
| heartbeat | **fixed** (T): the worker beats before each chunk of the recompute; the check stays at 10 minutes |
| recovery backlog | **fixed** (T): 3 archived snapshots per stream and poll |
| recovered snapshots in `job_run`; no total deadline | both confirmed and **fixed** (T): a `pipeline` row per recovered snapshot; a response must arrive within 120 s in all |
| retention cutoff by wall clock | **fixed** (T) for the hourly pieces: counted from the newest processed snapshot. The archive and the logs stay by the clock on purpose (a broken server must not fill its disk) |
| rollup delete without house | **fixed** (T) |
| `_SIZED_TABLES` | **fixed** (T): read from the catalogue, 33 tables |
| `fah restore` output, `docs/operations.md` | **fixed** |
| day files after restoring an older dump | **confirmed, not fixed in code**: the next restore reports FAILED and loads rows of the replaced state. A procedure is in `docs/operations.md` section 4 (run on dummy files). Automatic clean-up is a question for the user (it removes the only copy of those days for the newer dumps) |
| scratch database name in `test_backup.py` | **fixed** |
| "up to 77 days" | true as written; no change |
| E-6 | **fixed** (T): the statistics job reads a stored price of 0 or less as no price, in its two loaders |
| E-7 | **fixed** (T) in both halves; what is left is a choice for the spec (a sell or buy hour that is the skipped or doubled hour): at most one cycle of about 4 or 29 moves |
| E-8 | **fixed** (T): `CANDIDATE_PAST_DAYS` 2 to 1; the hourly run reads a week of hours for more thin skus. Not measured on the server |
| rebuild a refused hour | **design, not built**. In the session 3 file |
| `collector_stale` | **read, to fix in session 4**: spec 01 line 93 is the wrong sentence; the poller, `/api/health` and `fah status` report healthy while one stream is stuck, snapshots are unprocessed or only an unconfigured house is fresh; the alert engine (per stream) is right |
| X-1, the other paths | **refuted** (g1-9): edit, craft logging and CSV import cannot take units from another user's deal; they store unchecked ids only |
| to-check list of area D | four confirmed as findings (h2-7 `LIMIT 1000`, h2-8 Blackwater dips, h2-9 the cycle row, h2-11 `item_search`), one confirmed as g1-1 (units without an upper bound), `peak_candidates` confirmed but without effect (l-0: the stored forecast is already whole coppers); vendor confidence 1.0 is the spec's rule |
| X-3, X-4, the chart bar across the maintenance gap (B-3) | **open, session 4** (fix notes for X-4 and the bar are in section H2) |
| D1-3, the six analytics constants, the test gaps of A, B, E, F | **open, session 4** (area K) |

Found by the fixers on the way, not fixed (in the session 3 file): raw bodies are pruned
by date whether processed or not, so the 05:00 prune can fall into a backlog that is
being worked off; an alert that could not be sent is sent whenever the webhook comes
back, however old; the token request and the Wowhead client have no total deadline.

### Areas G to L: 59 confirmed findings

| Area | numbers | data | security | robustness | clarity | all |
|---|---|---|---|---|---|---|
| G1 ledger, inventory, sell advisor | 4 | 2 | 1 | 6 | 2 | 15 |
| G2 alerts | | | | 4 | 2 | 6 |
| h1 login, users, admin | | | 2 | 2 | | 4 |
| H2 data endpoints | 1 | | | 6 | 5 | 12 |
| i frontend logic | 2 | 3 | 1 | 3 | 2 | 11 |
| J deploy and operations | | 2 | 1 | 2 | 3 | 8 |
| L hard rules | 1 | | | | 2 | 3 |
| | 8 | 7 | 5 | 23 | 16 | 59 |

State of all 59: **recorded for session 4**, none fixed. Five were found from two sides
and are one fix each (the trade edit's time and opportunity id, the "Move" type, the
decimal comma, the 31 days). Area K (tests) is not started.

### Questions for the user

The first seven decide how a fix is built. "I would" is the reviewer's proposal read
against the spec, not a decision.

| # | Question | I would |
|---|---|---|
| Q1 | A gold amount typed as `12,5`: refuse it, or read it as 12.5? Today it becomes 125 g (g1-14, i-1) | refuse it with "use a point": a comma is also the thousands sign (`1,234`) |
| Q2 | Units logged against a deal count against it for every user (g1-1). Cap at the deal's stored quantity, or at the quantity that user was shown after sizing? | the deal's stored quantity: one rule for everyone |
| Q3 | The login lock (h1-1): four wrong passwords per 15 minutes never lock (384 a day); the spec says "about 20". Change the code or the sentence? | the code: count wrong passwords over a day as well |
| Q4 | Anyone who knows a login name can keep it locked with five requests a day; the right password is refused during the lock and only an api restart ends it (h1). Accept? | keep the lock per name (it is what stops guessing), and add a command for the admin that lifts a lock |
| Q5 | Logout only deletes the browser's cookie; a copied cookie works for its 30 days, and old cookies work again after an account is disabled and enabled (h1). Should the server end sessions? | yes: logout, disable and a password change end every session of that user |
| Q6 | A user whose home is a faction house gets Blackwater dips only because another user chose Blackwater as home (h2-8). Offer them to everyone, to nobody, or by a setting? | to nobody without a setting; the routes between houses stay as they are |
| Q7 | The morning message when the data is old (G2-5): warn, or leave the limits out? | leave the limits out and say why, from the same age at which the pages say "stale" |
| Q8 | A CSV file imported twice doubles the ledger; "Check" says the rows are fine both times (G1). Should "Check" say that rows are already there? | yes |
| Q9 | Built-in alerts (stale collector, full disk, failed job) are posted to the Discord channel all users read (G2). Wanted? Your answer of 2026-12-16 was "to the admin only" | in the app for admins only; nothing in the shared channel |
| Q10 | Should the digest respect quiet hours (G2)? | yes |
| Q11 | "I bought this" fills the form with the total, not the price each (i). Change? | the price each, as the row shows it |
| Q12 | Should a tick on the Dashboard clear when the plan offers the same item again that day (i)? | yes |
| Q13 | After a live restore of an older dump, should the restore move the day files of the replaced state aside by itself (`opsb`, about 45 lines)? | yes, into a dated folder, never delete |
| Q14 | Protect `main` on GitHub so the server's deploy key can only push `dev-data` (J)? | yes (a setting on GitHub, yours to make) |
| Q15 | Nothing outside the server watches it: if the server or the api is down no alert can be sent (J). An outside check of `/api/health`? | a free uptime monitor on `/api/health`; your choice of service |
| Q16 | The restore test builds a full copy inside the live database and stops fitting the disk about late February 2027 (J, computed) | decide with P17's disk decision |
| Q17 | Should a vendor price read from Wowhead (118 of 668 dev items) lower a vendor flip's confidence (H2)? | leave it; P17 |
| Q18 | Check 7: keep rule c of spec 04 section 4 although "newest first" has 0.43% exceptions? | keep it; run check 10; one in-game check (your own newest listing: is it skipped?) |
| Q19 | Three measurements that would turn COMMUNITY facts into MEASURED ones (L): one sale mail on a faction house (the 5% cut), one posting and one sale on Blackwater (S7), and the `price_changed` and `sku_changed` sums of `fah diagnostics` on the server | when convenient |
| S1 to S8 | the eight decisions of session 2 above ("Decisions for the user") | with P16 and P17, as proposed there |

**Answered by the user on 2026-12-19:** Q1 to Q4, Q6 and Q7 as proposed (for Q6: no
setting is built in this phase, so a user sees dips on the home house only). Q5: yes,
logout and disabling end the user's sessions on the server; logging out on one device
then logs the user out on all, which the user accepted. Q8 to Q19 are not answered.

### For session 4

1. Q8 to Q13 where a fix depends on one (Q1 to Q7 are answered).
2. Fix the 59 findings, a failing test first: each has one in `docs/plan/review-P15-repro/`.
   Suggested split, by files so that fixers do not collide: (a) the ledger and the trade
   form (G1, with i-2, i-3, i-4, X-3); (b) the api's event loop and input checks, the
   login (h1, the robustness findings of H2 and G1, X-4); (c) the opportunity list, the
   market endpoints and the chart (the rest of H2, the bar across the maintenance gap);
   (d) the alerts (G2, l-3, a built-in rule for a refused hourly retention,
   `collector_stale` with its spec sentence); (e) the pages (i, l-1, l-2); (f) deploy and
   restore (J, Q13, the raw prune rule). The reviewers' "spec to correct" lists go with
   the fixes.
3. Area K: the three fee tests of D1-3, tests for the six analytics constants, the
   mutations listed under areas A and B, the weak tests of area F, the worked examples
   of specs 01 to 03, 09 and 10 against the tests.
4. The "to check" lists of the seven sections; the parts of the frontend the review did
   not reach (`Item.tsx`, `ItemAnalytics.tsx`, `ItemChart.tsx`, `Market.tsx`, `Help.tsx`,
   `System.tsx`).
5. At the end: delete `docs/plan/review-P15-repro/`, write the closing summary, tick P15.

Run at most three or four subagents at a time: eight or nine at once used up the
account's 5-hour limit in fifteen minutes, twice in this phase.

## Session 4 (2026-12-19 and 20): the fixes of areas G to L, area K, the closing

**The fixers' reports, fix by fix with the test and the commit, are in
`docs/plan/review-P15-session4/` (`a.md` to `f.md`, `k.md`, `p.md`; `BRIEF.md` is the set of
rules every fixer worked by).** This part holds the method, the measurement of check
10, the state of every finding, what is recorded for later and what the next phases
must know.

### Method

Six fixers, one helper for the tests and one for the page checks, all subagents on the
same model as the reviewers (the one the phase file names, checked at the start), each
in its own git working copy with its own test
database, split by files so that two never edit the same function: **a** ledger, trade
form, Inventory page; **b** login, sessions, the API's event loop, input checks; **c**
the data endpoints and the item chart; **d** alerts, the Discord channels, the
collector's health; **e** the pages; **f** deploy, restore, the archive prune; **k**
tests only; **p** the pages in a browser, after all the others were merged. Each took a finding's failing test out of `docs/plan/review-P15-repro/` into
the suite, saw it fail for the finding's reason, fixed, and committed that one fix. A
fixer that needed a decision recorded it instead of deciding. I merged each branch as
it grew (no merge had a conflict), read the login lock and the session code line by
line, wrote the parts of the operations guide that fell between two fixers, and ran the
whole suite, `ruff`, `mypy` and the frontend's checks and build on the merged branch.

Baseline 757 backend tests (754 passed, 3 skipped without the dev dataset) and 102
frontend tests. No dependency added. `PIPELINE_VERSION` stays 4: nothing stored changes,
no replay. Migrations **0019** (two columns of `app_user`: the unlock flag and the
session counter) and **0020** (the built-in alert `retention_refused`).

### Check 10, pasted by the user on 2026-12-19

| | same-price fills | violations | share |
|---|---|---|---|
| all 279 transitions of the three houses | 73,334 | 407 | 0.55% |
| snapshots at most 75 minutes apart (273) | 71,943 | 407 | 0.57% |
| across a pause over 75 minutes (6) | 1,391 | 0 | 0 |
| realm hours 06 to 09 | 10,490 | 215 | 2.05% |
| realm hours 01 to 03 | 9,188 | 83 | 0.90% |
| realm hours 10 to 15 | 18,563 | 76 | 0.41% |
| realm hours 04 and 05 | 4,785 | 14 | 0.29% |
| realm hours 16 to 00 | 30,308 | 19 | 0.06% |

The ten snapshots with the most hold 193 of the 407: houses 111, 114 and 117 on
Wednesday 2026-12-16 from 05:02 to 08:02 UTC (164; the first, house 111 at 05:02, has
45 in 352 fills, 12.8%) and houses 111 and 114 on 2026-12-19 at 00:02 UTC (29). The
weekly maintenance of 16 December paused the snapshots from 01:03 to 04:02 UTC
(`FACTS.md`); the snapshot that ended the pause had no violation, the four after it
have the burst, and the count falls through the day. Reading: after the realm restart
the listings posted before it are no longer taken newest first, and the effect fades as
they sell or expire. Not verified. What would verify it: check 11 a shows whether the
three transitions with a gap of 75 to 135 minutes lie just before the burst of 19
December, and the reset of 23 December should show the same shape. The second candidate of session
3 (a buyer's own listing is skipped) is not excluded; it would give a rate that follows
trade, not restarts. Rule c of spec 04 section 4 is kept (the user, Q18). For P16: in
the hours after a restart rule c errs in roughly 1 to 13% of the cases it decides (the
first snapshot against the hours 06 to 09 as a whole), in the evening in under 0.1%; whether those hours need a special case is P16's
to measure (check 11 b gives the two rates).

**Check 11, pasted by the user on 2026-12-23 (after the weekly reset).** Both
predictions above came true: the 120-minute pause that ended on 2026-12-18 at 23:02 UTC
lies just before the burst of 19 December, and the reset of 23 December repeated the
shape. Share of the partial fills with another listing at their price that left a newer
one whole, by snapshot after the pause (three houses together):

| Pause ended (UTC) | Length | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-16 04:02 | 179 min | 0% | 10.7% | 8.0% | 3.9% | 3.7% | 1.9% | 1.5% | 1.8% | 0.8% |
| 2026-12-18 23:02 | 120 min | 0% | 4.3% | 2.9% | 1.8% | 1.1% | 0.8% | 0.9% | 1.4% | 0.5% |
| 2026-12-23 03:14 | 132 min | 0% | 11.5% | 7.2% | 5.3% | 3.8% | 3.3% | 2.0% | 1.6% | 1.5% |

| Snapshots | Number | Such fills | Exceptions | Share |
|---|---|---|---|---|
| up to 12 hours after a pause | 102 | 25,726 | 666 | 2.59% |
| all others | 471 | 126,354 | 37 | 0.03% |

So 95% of all exceptions lie in the 12 hours after a pause, and "a buyer's own listing is
skipped" can explain at most the other 37. The restart as the reason is an inference
from the shape. No change proposed: rule c as a whole moved 0.7% of the gold counted as
sold (B-9), and the exceptions are a small share of what it decides, in 102 of 573
snapshots.

### The 59 findings of session 3

| Area | findings | fixed | by | what is left of them |
|---|---|---|---|---|
| G1 ledger, inventory, sell advisor | 15 | 15 | a (g1-1: c; g1-14: e) | g1-9 for the CSV import: nothing to fix (it stores an id nobody else can use) |
| G2 alerts | 6 | 6 | d | G2-3: a process killed between Discord's answer and the commit can repeat one destination's batch (left: the other choice loses a message) |
| h1 login, users, admin | 4 | 4 | b | none |
| H2 data endpoints | 12 | 12 | c (h2-3, h2-4, h2-6: b) | none |
| i frontend logic | 11 | 11 | e (i-2, i-3, i-4, i-8: a) | none |
| J deploy and operations | 8 | 8 | f | j-4: how the restore test goes on when the copy no longer fits (Q16); j-7: `/api/health` could say that the schema is behind; j-8: a restore container that runs on after a lost SSH session (a check on the server) |
| L hard rules | 3 | 3 | a (l-3: d) | none |
| | 59 | 59 | | |

### Carried over and decided

| Point | State |
|---|---|
| Q1 decimal comma | **fixed** (e): refused with "use a point" in every form that takes gold |
| Q2 units logged against a deal | **fixed** (c): counted for other users up to `opportunity.qty` per user and opportunity |
| Q3 the login lock | **fixed** (b): the 20th wrong password within 24 hours locks for 24 hours; the spec's "about 20 guesses a day" holds |
| Q4 lifting a lock | **fixed** (b): `fah users unlock <name>` sets a flag the api takes at that name's next login; no restart |
| Q5 sessions | **fixed** (b): a counter per user in the cookie's fingerprint; logout and disabling count it up; nobody is logged out by the upgrade |
| Q6 dips on another house | **fixed** (c): dips and cycle trades for the home house only; spec 07 corrected |
| Q7 the morning message on stale data | **fixed** (d): no limits, and the reason |
| Q8 a CSV imported twice | **fixed** (a): "Check" counts the rows already in the ledger |
| Q9 Discord | **built** (d): the admins' webhook, one webhook per user from `.env`, delivery per destination, `fah discord-test [--user NAME]`; `DISCORD_WEBHOOK_URL` is no longer read |
| Q10 digest and quiet hours | **fixed** (d) |
| Q11 "I bought this" | **fixed** (a): the price each (the plan's limit) |
| Q12 the Dashboard tick | **fixed** (e) for buys; craft and sell rows keep their tick for the realm day (a new question) |
| Q13 the day files after a restore of an older dump | **fixed** (f): moved to `data/backups/replaced-<time>/`, never deleted |
| Q18 rule c | **kept** (the user); check 11 added |
| X-3 `close_min_lookup` without a house | **fixed** (a): 529 ms to 19 ms on 3.5 million synthetic rows |
| X-4 `sku_history` with a time without zone | **fixed** (c): read as UTC; every time leaves the API with a `Z` |
| B-3 the chart bar across the maintenance gap | **fixed** (c): `gap_minutes` in the hourly rows, the bar is units per hour |
| C-6 a refused retention alerts nobody | **fixed** (d): the built-in alert `retention_refused`, migration 0020. The guard still tests "has rows", not "complete" |
| `collector_stale` | **fixed** (d): the poller, `/api/health` and `fah status` use the alert's rule per stream; spec 01 corrected |
| the raw prune falls into a backlog | **fixed** (f): an unprocessed body is kept, at most 14 days |
| an old alert is sent whenever the webhook comes back | **fixed** (d): not after two hours |
| no total deadline for the token and the tooltip request | **fixed** (f): 120 s and 20 s. The icon download has the same gap (recorded) |
| the "to check" lists of the seven sections | **worked through** by the fixer of each section: 18 confirmed and fixed, the others found right or recorded; the server-only checks of J are a list for the user (STATUS) |
| the six pages the review had not reached | **read** (e): nine defects fixed, a "read and found right" list per page in `e.md` |
| A-14, "rebuild a refused hour" | **designs, not built** (session 3 file); proposed P17 |

### Recorded, not fixed

Seventeen rows; none is urgent.

| From | Point | Proposal | Phase |
|---|---|---|---|
| a | A plan whose units were used up in a craft stays "open" with sold 0 in "Advice against outcome" | count "used in a craft" per opportunity, about 15 lines; first decide what the row should say | P16 |
| b | A flood of logins can keep the forty worker threads busy (each login runs argon2) | at most about ten logins in progress, then 503 | P16 |
| b | The lock per name (Q4) lets whoever knows a name lock it again after an unlock | only if it happens: let a browser that logged in before try during a lock | none now |
| c | `stats_job.py:489` `.unique("sku_id")` picks an arbitrary row for a sku in both streams | none: `FACTS.md` says no item is in both | none now |
| d | `job_failed` of a job that ran once and failed twice stays active for good | an age of 14 days | P16 |
| d | G2-3, the rest (above) | leave | none |
| e | A tick on a craft row or a sell row stays for the realm day | ask the user (one line each) | P16 |
| e | Seen on the unread pages, no test written: the text of an HTTP 500 names the exception class; a failed write shows two messages in eight places; a failed read leaves a placeholder; the forecast card has no "computed" time | reword the 500 on the server; `meta: OWN_ERROR` for the eight | P16 |
| f | j-4: the restore test when the copy no longer fits on the disk (about February 2027) | Q16: a test of the newest days only, the test on the user's computer, or a larger disk | P17 |
| f | "Never replace a day file by one with fewer rows" was not built (a correct backup can have fewer rows) | refuse only under half the rows | P17 |
| f | `/api/health` could say `schema: behind` | about 10 lines and one on the System page | P16 |
| f | A restore container may run on after a lost SSH session | check 7 of the server list first | P17 |
| f | After a restore of an older dump the off-site copy keeps the day files that were moved aside on the server | the guide has a command that lists them | none now |
| f | The icon download has no total deadline | `read_in_time`, 20 s | P16 |
| k | Spec 02 section 2: an item in both streams at two prices keeps both `book_level` rows (see area K below) | skip by sku | P17; fixed 2026-12-23 |
| p | A ledger row stored before this session with a unit price and a total that disagree (only a hand-made CSV file or a direct API call could write one) makes the export of that ledger fail "Check" | first the query in `p.md` on the server (no rows: nothing to do); else the export writes the total per unit | none now |
| p | Seen in the browser, older than this session: the "Sold" button of the Inventory table is cut at 1440 px; the axis name "gold" sits under the chart's legend; a snapshot under a minute old reads "just now old"; the Alerts page is empty without a word while the server does not answer | wording and layout, a few lines each | P16 |

### Area K: tests

Fixer k added 72 test functions in 26 files and changed no source file
(`docs/plan/review-P15-session4/k.md`). Method per gap: change the source by hand, see
the suite still pass (the gap), write the test, see it fail under the change and pass
on the real code, undo the change.

| Gap left by sessions 1 to 3 | Now |
|---|---|
| D1-3: four changes to the fee code passed the suite (the deposit multiplier, the competition setting, the cut per house in the ledger API, 500/1 in generation) | each fails a test with the values of spec 05 |
| six analytics constants of spec 06 unpinned (`SHRINK_K` and the others) | each pinned at its boundary; so are the other limits of spec 06 (level window, 199 and 200 pooled residuals, 28 days of slots, slope) |
| area B: changes to `lifecycle.py` that passed (`EPS`, `expirable`, the price guard, rule c, D2, gap minutes, the 75-minute limit of D1, crossed bounds, the feasibility bound) | each fails a test built on an example of spec 04 section 4 |
| area F: two tests that could not fail | they assert the spec's values (confidence 0.45, score 0.7458) and the stored opportunity |
| area A: `Worker.run` untested, no clock-change case for the daily slot, one required key in the drift drill | one worker cycle with its real steps; the daily slot on both clock-change days; every required key |
| the worked examples of specs 01, 02, 03, 09 and 10 never checked against the tests | a table per spec in `k.md` (example, test); the examples without a test have one |
| two tests that failed now and then | the lock test of A-28 gives its lock back before closing (k); the Discord log test no longer depends on test order (d) |

Four tests that could not fail were found; two are replaced, two have a stronger
neighbour and are listed in `k.md`.

**One finding of area K, recorded and not fixed.** Spec 02 section 2: "if an item ever
appears in both streams of a house at the same `ts`, the second stream's `sku_hour` and
`book_level` rows for it are skipped". The code skips the `sku_hour` row but keeps the
second stream's price levels when their prices differ from the first stream's (the key
of `book_level` is house, sku and price). Input: commodities with item 700 at 40
copper, then auctions with item 700 at 55: both levels are stored. It has never
happened on the live data (`FACTS.md`: no item is in both streams), and a fix is in the
pipeline, so it is not made in this session. The test is in the suite as an expected
failure (`test_pipeline_run.py::test_an_item_in_both_streams_at_two_prices_keeps_one_stream_s_book`).
**Fixed 2026-12-23 (skip by sku, chosen by the user; see `STATUS.md`).**
Proposed here: P17, skip by sku (a few lines; no stored row changes as long as the case
never occurred, which `conflicts` in the pipeline's job detail shows).

### Results

On the merged branch: backend 1,106 tests (1,105 passed, 1 expected failure: the spec
02 finding above; the three tests that need the dev dataset ran too, with the branch
`dev-data` unpacked as CI does), against 757 at the start;
`ruff check`, `ruff format --check` (163 files) and `mypy` clean. Frontend: 195 tests
in 21 files (102 at the start), `typecheck` and `lint` clean, the build succeeds. No
expected value of a spec example was changed. Existing tests whose input or shape
changed are named in the fixers' reports under "For the lead" (`test_collector_stale`
reads the streams with the same 101.0 minutes; `test_csv_round_trip_and_dry_run` no
longer feeds a unit price of 0 with a total; the alert tests follow the new
signatures).

**In a browser** (`p.md`; Chromium against the seeded local stack, each script on a
fresh seed): `flips.cjs` 8 checks, `crafting.cjs` 10, `ledger.cjs` 11, `users.cjs` 10,
`alerts.cjs` 10, `onboarding.cjs` 14, `phone.cjs` 22, `analytics.cjs` 6 and the new
`review-p15.cjs` 24 all pass. Two expectations followed the new behaviour (the text
for an account without a Discord channel; the wait for help values, which took the
"…" of "of which … at cost" for a value still loading). `review-p15.cjs` walks
through what this session changed: a wrong and a right login, every page by its link,
the chart's "units per hour", `12,5` refused and `12.5` saved, "I bought this" with
the price each on the Dashboard and on Flips, a trade edited twice keeping its second
and its place, "Check" on the page's own export, the pages without a Discord channel,
a phone at 390 px, a server that answers 502 for a while, and a logout that ends the
copied cookie and the phone's session. Found and fixed:

| id | Defect | Fix |
|---|---|---|
| p-1 | Dashboard at 390 px: the new line "stale: 4 of 6 streams without a new snapshot for 100 min" was 461 px wide and its end was cut off | the line wraps; `phone.cjs` and `review-p15.cjs` now fail on any text a box cuts off (`clipped` in `helpers.cjs`), on all 17 pages |
| p-2 | Inventory at 390 px: with the new name "of which at cost (no price)" the net worth chart's legend broke into a second row over the plot | the legend stays on one row and pages with arrows (looked at; a canvas has no test) |
| seed | `tests.seed_ledger` wrote two rows with a unit price of 0 beside a total, which no form can write since g1-11; "Check" on the page's own export failed | the seed writes the price the form stores |
| p-3 | `analytics.cjs` failed when its seed ran between 11:00 and 12:00 realm time: the "not enough history" item had 48 points on three realm days and got a fair value (the P14 note in STATUS) | 45 points; the rule is as spec 03 says |

Not run in a browser: `market.cjs`, `shell.cjs` and `measure.cjs` (they need the dev
dataset loaded into the local stack; nothing of this session touched the Market
page's layout beyond what `review-p15.cjs` clicks through).

### For P16 and P17

- **The sales estimates changed twice in this phase, and the stored history was replayed
  both times** (all six streams are at pipeline version 4 since 2026-12-18). Version 3
  (session 1): an auction "could have expired" only when its earliest possible end lies
  at least 10 minutes before the snapshot at which it is gone (B-1; on the 12-hour
  sample units sold rose from 2.51 to 3.89 million), and a commodity listing cannot
  have sold while a newer one at its price is untouched (B-9, rule c: 4.0% fewer units
  sold, 0.7% of the gold). Version 4 (session 2): a lone listing that is re-posted at
  the same or a lower price in the same snapshot is not sold (B-10, rule d: 1.5% of the
  gold on the auctions side). Anything calibrated before 2026-12-18 would be measured
  on other numbers; nothing was.
- **Rule c has exceptions in the 12 hours after a pause of the snapshots** (checks 10 and
  11 above: 2.59% against 0.03%). The backtest should report the hours after a gap over
  75 minutes on their own (`gap_minutes` of the snapshot), not only Wednesday's: the
  pause of 2026-12-18 was not the weekly one.
- **Statistics** (session 2 and 3): a stored price of 0 is no price; a house's first
  days no longer re-run the seasonal job every hour; `CANDIDATE_PAST_DAYS` is 1; the
  daily run comes at 05:00 realm time on clock-change days. Decisions S1 to S8 of
  session 2 ("Decisions for the user") wait for P16 and P17.
- **Advice against outcome** (the pairs the backtest reads): until this session every
  edit of a trade dropped its opportunity id, and a craft logged from a craft plan had
  no advice row. Trades edited and crafts logged before the deploy of session 4 are
  missing from the pairs. "I bought this" used to prefill the plan's cost as a total; a
  user who changed only the quantity logged too high a price each.
- **The opportunity list** is built from all of a user's rows; dips and cycle trades are
  for the home house only; a cycle row outside its buy window is not listed; units
  logged against a deal count for others up to the deal's quantity.
- **Discord**: `channels.Channels` (the admins' channel and one per login) replaced the
  single channel; `engine.run_user_rules`, `run_briefings`, `run_digests` and
  `deliver_pending` take it.
- **P17 reviews the backtest the same way**: `BRIEF.md` in the session 4 folder is the
  set of rules that worked for fixers; "one commit per fix" is what made the
  interruptions by the usage limit harmless.

