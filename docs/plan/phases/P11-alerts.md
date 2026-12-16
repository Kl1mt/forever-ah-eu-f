# P11 — Alerts, Discord, daily plan

**Goal.** The tool tells you when something needs your attention, and you can trust that
silence means the collector is running.

**Prerequisites.** P10 merged. The user has a Discord webhook URL (or chooses in-app
alerts only); it goes into `deploy/.env` on the VPS, never into chat or the repository.
P09B merged: alert rules and the daily plan are per user (`user_id`). Since P09B a user's
own webhook may be a per-user secret setting instead of `deploy/.env`: decide in P11
with the owner.

**Read.** `docs/spec/09-app.md` (section 4 and P11 rows), `docs/spec/10-ops.md`
(section 5), `docs/spec/02-data-model.md` (section 5).

## Tasks

1. **Rule engine** (`fah.alerts`): rule kinds of spec 09 section 4 as pure predicates
   over the current state; the fire-once-until-reset logic; quiet hours; evaluation after
   each processed snapshot and, for the built-in rules, on a five-minute timer.
   Tests: each kind fires, does not repeat, re-arms after the condition clears; quiet
   hours hold user rules and pass built-in ones.
2. **Channels**: in-app events; Discord webhook sender with retry, batching of more than
   five events, a message format with item name, house, prices in gold, the limit price
   and a link to the item page. A fake channel for tests. The webhook URL is never
   logged.
3. **Built-in alerts**: `collector_stale`, `disk`, `schema_drift`, `job_failed`. Test the
   stale alert by simulating 100 minutes without a snapshot.
4. **Daily plan message** (spec 09 "Briefing") at the configured times.
5. **New-snapshot digest** (optional setting, off by default): after each snapshot of the
   home house, one message with new opportunities above the user's thresholds.
6. **Endpoints and Alerts page**: create, edit, enable, delete rules; event history; a
   "send test message" button; quick "alert me" actions on item pages (price below or
   above, z below) and on positions (take profit, stop loss).
7. **Dashboard**: recent alerts; a banner while any built-in alert is active.

## Acceptance criteria

- Rule and channel tests pass; no test sends to a real webhook.
- A live test message reaches the user's Discord from the VPS (user confirms).
- Stopping the worker on the VPS for two hours produces a `collector_stale` alert on
  Discord — only possible if alerting runs outside the stopped process: the `api`
  service evaluates the built-in rules on its own timer. Verify this design in a test
  and state it in spec 10.
- Screenshots in `docs/plan/screens/P11/`.

## Out of scope

Other channels (the interface allows adding them later).

## Deploy

Add `DISCORD_WEBHOOK_URL` to `deploy/.env`, standard update commands, press "send test
message".

## Hand-off

Default thresholds chosen for opportunity alerts; how noisy the alerts were on the dev
dataset (events per day with the defaults).
