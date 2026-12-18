# P15 review report

The review of everything built in P01 to P14 against the specs and `FACTS.md`
(`docs/plan/phases/P15-review.md`). Three sessions; this file grows with each.

| Session | Date | Areas | State |
|---|---|---|---|
| 1 | 2026-12-18 | A collection and metadata, B lifecycle and sales, C database | read; 5 defects fixed; open findings below |
| 2 | | D costs, E statistics, F strategies | not started |
| 3 | | G ledger, H API, I frontend, J alerts, K tests, L operations | not started |

## Summary for the user (session 1)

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
| A-3 | robustness | `collector/poller.py:107-113`, `pipeline/run.py:558-606` | `recover()` runs before the fetch. If it raises (damaged normalized file, damaged `.zst`, a quantity sum over `INT`, a house not in the table), the GET never happens, every cycle: later snapshots of that stream are lost for good. | R | recorded. Fix: catch a failing recovery, still fetch and archive; after N attempts record the snapshot as drift |
| A-4 | robustness | `poller.py:109-134`, `run.py:604-605` | A snapshot paused by a running replay is skipped for good if the replay ends during the next GET. | R | recorded. Fix: when recovery ended "paused", only archive the new body |
| A-5 | robustness | `worker.py:170-171,193-197` | Rollup and maintenance are the only unguarded steps of the cycle. A failing maintenance is retried every 3 minutes (five `VACUUM`s each) and blocks backup and metadata; a failing rollup skips statistics, opportunities, alerts and backup. | R | recorded. Fix: guard both like the other steps; maintenance once per day slot |
| A-6 | robustness | `worker.py:153,213` | `_beat()` is outside the `try`: an `OSError` (disk full) ends the worker loop before it polls or prunes. | R | recorded |
| A-7 | security (low) | `db/__init__.py:13` | A malformed `DATABASE_URL` (password with `%` or a space) is printed in the error text. | R | recorded. Fix: print the reason without the URL |
| A-8 | robustness | `blizzard/client.py:32,272-283` | `httpx.DecodingError` and JSON errors leave the client as other exception types; the metadata job catches only `BlizzardError` (see A-22). Only 500/502/503/504 of the 5xx are retried (spec 01 said "5xx"; spec corrected to the code). | R | recorded (the exception types); spec fixed |
| A-9 | robustness | `poller.py:120-127` | No check for a `Last-Modified` in the future: one bad header stalls the stream until that time, and `collector_stale` shows a negative age. | read | to check (never observed) |
| A-10 | robustness | `config.py:80-87` | `FAH_HOUSES` is not validated: `","` polls nothing, an unknown house fails at the first insert (and then A-3). | R | recorded |
| A-11 | robustness | `client.py:171-177` | A failed token refresh inside the 10-minute margin fails the request although the cached token is still valid. | R | recorded |
| A-12 | data (proposal) | `normalize.py` drift check | A valid response with a fraction of the rows (300 → 1 in the test: 8,143 units booked as ambiguous) is accepted. The spec has no rule for a collapse. | R | recorded as a proposal: a row-count floor against the previous snapshot is new behaviour and needs a threshold from measurements |
| A-13 | numbers | `normalize.py` | A commodity `unit_price` of 0 passes as a real price (an auction `buyout` of 0 means "no buyout"). | read | to check in session 2 (never seen in fixtures) |
| A-14 | data | `poller.py` `ingest()` | The body is archived only after a database step: with the database down for over an hour snapshots are lost although the disk is fine. | read | to check |

Also to check (read only): `Retry-After` is honoured up to 300 s three times per request
and `time.sleep` does not see `SIGTERM`; the heartbeat check (`-mmin -10`) against the
12-minute Monday recompute; recovery works through one stream's whole backlog before the
next stream is fetched; recovered snapshots write no `pipeline` row in `job_run`; no
total deadline on a response.

**Spec.** Corrected: spec 01 s2 retries (four tries, waits 2, 5, 15 s, the five status
codes, `Retry-After` up to 300 s); spec 01 s3 `RAW_RETENTION_DAYS` default 14 (said 60);
spec 01 s4 (A-1). Still to correct: `collector_stale` is global in spec 01, the poller
and `/api/health` and per stream in spec 10 and the alerts; "a 200 that is not JSON is
not archived" is written only in `STATUS.md`; a retry after a failure reads the
normalized file, not "the same body from the raw archive".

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
| A-20 | numbers | `metadata/parse.py:114,121-131` | The first `whtt-sellprice` block anywhere in a Wowhead tooltip is taken. A recipe item with no sell price of its own would get the crafted item's (fixture 6271 with its own block removed gives 160). Not shown that Wowhead renders such a tooltip. | to check on the VPS: `SELECT item_id, name, vendor_sell FROM item WHERE source='wowhead' AND tooltip LIKE '%/forever/item=%' AND position('whtt-sellprice' in tooltip) > position('/forever/item=' in tooltip);` |
| A-21 | data | `metadata/job.py:206-224` | A Blizzard 404 at the 30-day refresh sends an item that came from Blizzard to Wowhead, and `store_item` overwrites every column (class, level, skill; `vendor_list_price` NULL). | recorded; **fix before about 2027-01-14** (first refresh wave). Fix: an existing `source='blizzard'` row that gets a 404 is marked for retry, Wowhead is not asked |
| A-22 | robustness | `job.py:207-211,250,453,456`; `parse.py:61-64,81,92,106,145`; `icons.py:28-29` | One bad response (quality as a string, an empty 200, level 70000, NUL in a tooltip, an unsafe icon name) raises out of the run; the item stays first in the queue, so the whole metadata job fails every run. | recorded. Fix: per-item `try`, mark for retry |
| A-23 | robustness | `worker.py:85-89` | The daily caps are charged only when a run succeeds; failed runs can spend five times the cap. | recorded. Fix: `finally` |
| A-24 | data | `icons.py:41-46`, `job.py:453-460` | A passing icon download failure is stored as `missing` for good (no retry rule). | recorded |
| A-25 | robustness | `job.py:450-452` | A media document that fails every time blocks every icon behind it. | recorded |
| A-26 | robustness | `job.py:123,201-202,258-263` | Failing items return to the head of the queue each hour and can use the whole Blizzard budget. | recorded |
| A-27 | robustness | `metadata/wowhead.py:24,82-94` | `Retry-After` is ignored; a 429 costs three requests per budgeted call; no back-off after 403. | recorded |
| A-28 | robustness | worker and `fah items backfill` | Two metadata runs at once have no lock; they share the icon `.tmp` name (a 0-byte icon is possible). | recorded |
| A-29 | data | `job.py:277,344-347,351` | Bonus suffixes: `tooltip_at` is set on a failed re-fetch (never retried); the sample is always `min(item_id)`; a re-fetch with no suffix overwrites a good name with `none`. | recorded |
| A-30 | security (low) | `metadata/tooltip.py:24,41-45` | The tooltip sanitiser keeps any `class` value, so a hostile tooltip could use the app's utility classes (`fixed inset-0 z-50`) to cover the page. No script can pass (200,000 fuzz inputs). | recorded. Fix: allow only `q\d?`, `whtt-*`, `money*`, `toycolor` |
| A-31 | numbers | `metadata/vendor.py:57` | A vendor price of 0 in the YAML is accepted. | recorded |
| A-32 | robustness | `vendor.py:104-121` | A 404 on a later search page ends the listing quietly; `resultCountCapped` is not read. | recorded |
| A-33 | numbers | `parse.py:115,128-131` | A sell-price block that is only partly understood gives a silent partial sum, or the whole item becomes `unknown`. | recorded |

To check: `devdata.py:103` exports `bonus_suffix` including Wowhead tooltip HTML to the
public `dev-data` branch.

**Spec (01, metadata part), to correct with the fixes:** "only the first sell-price div
counts" is unsound (A-20); the spec says locale `en_US` then `en_GB`, the code asks
`en_GB` first and has no third fallback; a Wowhead item can never store a sell price of
0; `icon_status` has no retry rule; Wowhead is also asked after an unparseable Blizzard
200; "never delayed" is overstated; the caps count calls, not requests; the bonus
tooltip retry is unspecified.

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
| B-1 | numbers, in stored history | spec 04 s4; `lifecycle.py` (`expirable`) | See below. | T (scratch) and measured | **agreed by the user 2026-12-18**; to code with a replay |
| B-2 | (gate) | `STATUS.md` P04 hand-off | The three-day D1/D2 gate (`fah diagnostics --days 3` on the VPS) was never run; `FACTS.md` entries the lifecycle uses are still marked from the 12-hour sample. On the sample itself they hold (738,554 surviving pairs: 0 item or bonus changes, 0 price changes, 0 quantity increases, 3,036 decreases, 0 `time_left` increases, 0 duplicate ids; no id ever reappears). | measured | **closed 2026-12-18: gate PASS** on 2.96 days of VPS data (D1 0 of 8,615,501; D2 13 of 70,699, 0.02%); `FACTS.md` bucket meaning now MEASURED. `bounds_reset` 0.06% to 0.29% of new auctions is to check |
| B-3 | clarity | spec 04 s5, `max_gap` 180 min | The weekly maintenance gap is 179 minutes (01:03 to 04:02), so flows across it switch on or off by a minute of jitter. When on, three hours of flows land in one `sku_hour` row. Seen on the VPS: the gap of 2026-12-16 was 178.8 minutes, flows on. | read, VPS | to check in session 2: every hour-binned statistic must divide by `gap_minutes` |
| B-4 | clarity | `lifecycle.py:408` | Lifetime hours of expired auctions use floor; snapshot jitter (59 min 58 s) splits them between D−1 and D−2. `_near_duration` already absorbs both. | read | no action |
| B-5 | numbers (low) | `sales_rates`, "since first row" | The first row is `min(sku_hour.ts)`; after hourly retention (70 days) a sku absent for 63 days and then relisted looks new, so its covered hours shrink. | read | recorded (marginal; revisit with P16) |
| B-6 | test gap | spec 04 s4 | No test pins the direction of the `EPS` rule or the two `expirable` examples: with the rule flipped, all 54 tests of lifecycle, replay, pipeline, sales rates, rollup, dev data and drills pass. "Every example is a unit test" is not met here. | T | recorded: the tests come with the answer to B-1 |
| B-7 | data | `analytics/rollup.py` `rollup_recent` | The hourly rollup covered yesterday and today only. After an outage the poller's recovery processes archived snapshots of earlier days; their `sku_day` rows stayed partial or missing (reproduced: Monday 11 sold in `sku_day`, 61 in `sku_hour`), and the retention guard only asks that a row exists. | T | fixed: also every day that had a snapshot processed since the hourly job's own last successful run (not before its first; a `fah rollup` by hand does not count). Cost: after a replay the next hourly run rolls the replayed days up once more |
| B-8 | data | spec 04 s7; `pipeline/replay.py` | A replay rewrites its first snapshot as a "first" one: flows NULL, `flows_done` false, its sold-out rows deleted. For `--all` on a complete archive that is the true first snapshot. For any `--from` range, and for `--all` once the archive has been pruned, it blanks one transition of live flows per stream, again at each later replay (reproduced: hour 00:03 sold 10 → NULL, a sold-out row deleted, `sku_day` sold 12 → 2). The spec says so ("the next one starts fresh"). | R | recorded. Fix: when the first replayable snapshot has a predecessor in `snapshot`, use it only to seed the state and leave its stored rows alone. Until then: replay only with `--all` and before the first prune (2026-12-30) |
| B-9 | numbers (rule) | spec 04 s4 rule c; `FACTS.md` C4 (measured) | At equal price the most recently posted commodity listing sells first. A vanished listing at the same price as an untouched, more recently posted survivor cannot have sold, yet with tolerance 0 and `<=` it is `sold_likely` (two listings at 100, one vanishes, the newer keeps its 10 units: 10 sold). `first_seen_ts` is in the state. | R | **decision**, after a measurement of how many units it moves on the dev dataset |
| B-10 | numbers (rule) | spec 04 s4 rule b | The market price that guards against overpriced "sales" is taken from the previous book, which contains the vanished listing itself. For a lone listing it is its own price, so the guard cannot fire: one listing at 999,999 g cancelled while `VERY_LONG` is booked as 1 sold for 9,999,990,000 copper. Spec s8 names only "a seller who cancels the cheapest listing". Random-suffix gear is often a lone listing. | R | recorded. Session 2 checks what the statistics and strategies do with such a sale before a rule is proposed (a reference price from history is the candidate) |
| B-11 | data (if it ever happens) | `lifecycle.py:281-282`, `normalize.py:219` | A duplicated auction id in a snapshot (counted by the normalizer, rows kept) doubles its state rows at every transition: 8,193 rows and 8,192 units "sold" after 12 hours for a 1-unit fill. `FACTS.md`: ids are unique (measured; 0 in the sample). | R | recorded. Fix: refuse the snapshot as schema drift when `duplicate_ids > 0` (a measured fact is contradicted). VPS check in `STATUS.md` |
| B-12 | robustness (unreal input) | `lifecycle.py:366-377` | Flow sums run on `Int32` and are cast afterwards: three vanished auctions of 10⁹ units wrap `sold_qty` negative. Needs over 2.1 billion units of one sku in one hour. | R | recorded. Fix: cast before `sum()` |
| B-13 | clarity | `lifecycle.py:282` | A survivor whose sku or price changed is taken at the new value without a trace (`FACTS.md`: "price never changes" is community knowledge; 0 changes in 738,554 pairs). | R | recorded. Fix: counters `price_changed`, `sku_changed` like `qty_increase` |

To check: whether a ranged replay ever ran on the VPS (B-8; query in `STATUS.md`); a
replay with `RAW_RETENTION_DAYS` above `HOURLY_RETENTION_DAYS` + 7 (`_rewrite` never
creates a `sku_hour` piece); `diagnostics.report` pools D1 and D2 over the six streams,
so a small anomalous stream is diluted.

**Spec.** To put to the user with B-1: spec 04 s6, "160 transitions of 60 minutes with
flows (8 snapshots missed)": eight missed snapshots cannot give that (eight in a row
leave 159 and a gap, eight single ones leave 168 covered hours); the numbers are those
of "8 transitions without flows", which is what the test builds, so only the words in
brackets are wrong. Spec 04 s8 says "a real sale in an auction's last hour is missed";
as specified it is the last one to two hours and all of a 2-hour auction (B-1). Spec 03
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
| C-3 | data | `db/backup.py:495-498` | Restoring a dump that is not the newest loads day files newer than the dump: `sku_hour` and `sku_day` run past `snapshot`, and the restored sequence hands out snapshot ids those rows already carry (`sales_rates` joins on `snapshot_id`). | R | recorded. Fix: skip day files after the dump's `max(snapshot.ts)`, then roll up the last two days |
| C-4 | robustness | `backup.py:123-128`, `deploy/restore.sh:50-52` | Hourly backup files are kept retention + 8 days; restore loads them all and compares counts. From the first retention drop (**2027-03-12**) every restore reports FAILED, and `restore.sh` (`set -e`) then leaves worker and api stopped. | R | recorded; fix before 2027-03-12. Fix: skip files older than the oldest restored piece; `restore.sh` always starts the services again |
| C-5 | robustness | `backup.py:358` | The dump is renamed into place before the day files and the side file are written: a failure in between leaves a dump without side file as "latest". | R | recorded. Fix: rename last |
| C-6 | data | `rollup.py` retention guard | The guard checks that a house-day has *any* `sku_day` row, not that the day is complete (spec 02 s7: "verified complete"; spec 03 s6: "has rows"). With B-7 fixed the known way to a partial day is closed. Since C-2, one house-day without a row holds back every later drop until `fah rollup` is run; whether anything alerts on the refusal is to check. | R | recorded. Fix: roll up the piece's realm days right before dropping it (which also clears a refusal by itself); make the two specs agree |
| C-7 | robustness | retention guard query | Scans all of `sku_day` once per candidate piece (660 ms at 2.4 M rows, grows for ever). | R | recorded |
| C-8 | robustness | `job_run`, `diagnostic`, `alert_event` | No retention (about 490,000 rows and an estimated 350 MB a year); on a synthetic year the `job_failed` window query takes 446 ms and the System page's `DISTINCT ON` 378 ms. Spec 02 s7 has no row for them. | R | recorded. Needs a retention figure (proposal: 90 days) |
| C-9 | data | `backup.py` restore `--replace` | The target database is dropped before the dump is known to be readable (a truncated dump leaves an empty database). | R | recorded. Fix: `pg_restore --list` first |
| C-10 | robustness (low) | `db/migrate.py:57-65` | `schema_migrations` is created before the lock (two first runs at once: one errors); a new file with a lower number than an applied one is applied. | R | recorded |
| C-11 | robustness (low) | `ensure_sku_hour_partition` | Two creators at once: `DuplicateTable`; no `lock_timeout` on create or drop. | R | recorded |

To check: the `opportunity` table is missing from the size figures and the projection;
backup run time (`count(*)` of `sku_hour`, a scan per exported day); `partition_bounds`
parses display text (depends on `DateStyle`); retention by wall clock after a long
outage; leftover `.tmp` files; a corrupt day file ends in a traceback; `sku_hour.qty` is
`INT`, `book_level.qty` `BIGINT`; `SELECT count(*) FROM sku_hour` in `api/status.py:54-56`
(110 M rows at full retention); `alert_event.rule_id` has no index.

**Spec 02 and 10.** Corrected: the `sku_hour` comment said "monthly". Still to correct:
s6 lists an `opportunity` index that does not exist; the `watchlist` key is
`(user_id, sku_id, house_id)`; `item.skill_profession_id`, `skill_level` and the view
`recipe_skill` (migration 0010) are not listed; the `ON DELETE CASCADE` of
`alert_event.user_id` and `trade_advice.user_id` is not listed; "up to 77 days" is
untrue until 2027-03-12 (the December monthly partition: up to 86); spec 10 s4 has two
rules that contradict; spec 10 s5 "creates next month's partition" is stale;
`gold_per_day REAL` is exact only to 16.7 M copper.

**Checked and right.** All money `BIGINT`, all times `timestamptz`; every `ON CONFLICT`
target has its index; week-piece bounds (UTC Monday, month clip, year end, DST); 0016 on
a filled database loses nothing and re-runs clean; a missing partition never loses a
snapshot; the retention cutoff keeps 70 days; day files are cut consistently; dump
rotation; one transaction per migration and the checksum refusal; seeds; cascades on
user deletion; all dynamic SQL from whitelists or bound parameters; per-user filters on
every per-user table; replace-all writes in one transaction; the four advisory lock keys
are distinct; no read after `as_of` in the live paths; partition pruning measured for
`sales_rates`, the `sku_latest` refresh, the statistics load and the rollup.

## Found on the way in later areas

From the SQL reading; sessions 2 and 3 take them up in their area. All reproduced (R).

| Id | Area | Severity | Where | What happens | Proposed fix |
|---|---|---|---|---|---|
| X-1 | F, G | numbers, across users | `api/opportunities.py:182-198`; `api/ledger.py:192-223,278-306` | `taken_by_others` joins trade → trade_advice → opportunity without `t.sku_id = o.sku_id AND t.house_id = o.buy_house`, and `create_trade` accepts any non-craft `opp_id`. One user's logged buy of any item with opportunity id X removes X from every other user's feed. | Add the two join conditions; refuse an `opp_id` whose sku or house differs. Check `update_trade`, craft logging and CSV import for the same |
| X-2 | E | robustness | `analytics/stats_job.py:140-150` | `seasonal_due` reads `max(as_of)` of `seasonal_summary`; a run that writes no rows is due again every hour (a house's first 10 days: the VPS now). `stats_due` may share the pattern. | Its own marker |
| X-3 | G | robustness | `ledger/store.py:205-232` | `close_min_lookup` has no `house_id` predicate: a scan of all of `sku_day` (144 ms at 3.5 M rows against 0.8 ms with it). | `house_id = ANY(...)` |
| X-4 | H | robustness | `api/market.py:473-505` | `sku_history` with a `from`/`to` without time zone: `TypeError`, HTTP 500. | Read as UTC, or 400 |
| X-5 | E | numbers (low) | `stats_job.py:426-427` | The newest-snapshot rows lack `qty > 0`: sold-out skus get `sku_stats` rows (spec 02 s3: listed only). | Add the filter |

To check there: `.unique("sku_id")` picks an arbitrary row when a sku is in both
streams; `recipes.py:443-452` joins without house or time; `item_search` orders without
a unique tie-break; `create_user` race (500 instead of 409); `create_rule`
count-then-insert race; `ILIKE` wildcards not escaped in the crafting search.
