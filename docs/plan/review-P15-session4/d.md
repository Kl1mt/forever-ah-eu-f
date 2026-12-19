# P15 session 4, fixer d: alerts, the Discord channels, the health of the collector

Written as the work goes; every fix is committed with this file.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| G2-1 | A rule that is turned off and on again starts afresh: it fires at the next evaluation if its condition holds then. The same for the rules of an account that was disabled and is enabled again. Sending the same on/off value twice changes nothing. | `test_review_p15_g2.py::test_a_rule_turned_off_while_holding_rearms`, `::test_the_rules_of_a_disabled_account_rearm` | e2b5dd3 |
| G2-2 | The digest looks at the newest processed snapshot of each stream of the home house. When the second stream of an hour is processed in a later poll cycle and brings a new opportunity, a digest lists it then, not an hour later. | `test_review_p15_g2.py::test_the_digest_follows_the_second_stream_of_an_hour` | ef7f3ce |
| G2-3 | When Discord accepts one message of a run and refuses the next, the alerts of the accepted message are marked as sent and are not posted again. The run stops at the first message that fails; only its alerts count a try. A run with Discord down now waits for one message (about 33 s), not for all of them. | `test_review_p15_g2.py::test_a_batch_cut_in_two_messages_is_not_sent_twice`, `::test_delivery_stops_at_the_first_message_that_fails` | 2872e3a |
| G2-4 | A digest or a daily plan that is longer than Discord's 2,000 characters is split between two of its rows and sent whole, in two messages. Nothing is cut off. An alert that fits into one message is never torn apart. | `test_review_p15_g2.py::test_a_digest_of_ten_opportunities_is_sent_whole`, `::test_long_text_is_split_between_events_and_rows` | 2872e3a |
| G2-6 | An error text or an account name with `_` or `*` in it reads the same in Discord and in the app. The app no longer swallows `__` and `**` that belong to the text ("Foo.__init__()" stays), and Discord no longer underlines an account name like `__bob__` in the test message and the lockout line. | `test_review_p15_g2.py::test_plain_text_keeps_underscores_and_stars_of_the_payload`, `::test_an_account_name_is_escaped_in_every_discord_text` | 51a16a2 |
| l-3 | The Discord line of a new opportunity says what to do for its kind. A vendor flip: "buy up to 20 at or below 12c, sell to a vendor for 13c each". A craft: "craft 20, reagents up to 1s 80c in all, list at 13c" (the payload of a craft now carries the reagent cost). The "Buy" part of the daily plan sends a vendor flip to the vendor too. | `test_review_p15_g2.py::test_a_vendor_flip_and_a_craft_are_not_told_to_buy_and_list`, `::test_the_daily_plan_sends_a_vendor_flip_to_the_vendor` | 79ff8e8 |
| G2-5 (answer Q7) | The daily plan message gives no limit that is built on stale data. A house is stale from 75 minutes, the age at which the pages say so; a buy or craft is left out when its buy or its sell house is stale, a sale when its house is. One line per stale house says why ("No limits for Alliance: its market data is 2 days old."). | `test_review_p15_g2.py::test_the_daily_plan_leaves_out_limits_built_on_stale_data`, `::test_a_briefing_from_old_snapshots_says_so` | 780ae42 |
| Answer Q10 | The digest respects the quiet hours as the rules do. During them no digest is stored or sent; the first digest after them lists what came meanwhile and is still there. | `test_review_p15_g2.py::test_the_digest_waits_for_the_end_of_the_quiet_hours` | 52f4372 |
| Discord channels (answer Q9), backend | There is no shared Discord channel any more. Built-in alerts (a stale collector, a failed job, the disk, a login lockout, a problem report) go to the admins' channel (`DISCORD_ADMIN_WEBHOOK_URL`) and nowhere else. A user's rule alerts, digest, daily plan and test message go to that user's own channel (`DISCORD_USER_WEBHOOKS`, `login=webhook` pairs, the name matched as the login matches it). Without a channel for the destination an alert is not queued: it stays in the app. Each destination is sent as its own batch in its own transaction, so one webhook that fails holds back nobody else. `DISCORD_WEBHOOK_URL` is no longer used; the worker and the api say so once at start when it is the only one set. `fah discord-test [--user NAME]` sends a test message to the admins' channel or to one user's. | `test_alerts_channels.py` (19 tests) | 653230c |
| Discord channels (answer Q9), pages and specs | The Alerts page says per account whether a Discord channel is set up. Without one it says "No Discord channel is set up for your account. Ask the admin."; Settings and the setup wizard show the same sentence in place of the Discord switch. The test message goes to the caller's own channel. Spec 09 section 4, spec 10, `deploy/env.example` and the help articles describe the two kinds of channel. | `frontend/src/lib/alerts.test.ts` ("the Discord channel of an account"), `test_alerts_channels.py::test_the_test_message_goes_to_the_callers_own_channel`, `::test_each_alert_goes_to_its_own_channel_and_nowhere_else` | this commit |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|

## Spec corrected

- `docs/spec/09-app.md` section 4, "Parameters": "Changing a rule's params clears its state." now also says that turning a rule off or on clears it, and that the rules of a disabled account lose their state.
- `docs/spec/09-app.md` section 4, "Briefing" bullet: "a `digest` event per home-house snapshot" is now "per new processed snapshot of a stream of the home house", with what its subject is.
- `docs/spec/09-app.md` section 4, "Discord" bullet: "split only at Discord's 2,000 characters" now says where the split falls (between events, or between the rows of one long event), that the events of an accepted message are marked at once, and that a run stops at the first failed message.
- `docs/spec/09-app.md` section 4, "Briefing": new rule with examples: no limits for a stale house, one line that says why.
- `docs/spec/09-app.md` section 4, "Quiet hours hold": the digest is held the same way; the briefing is not.
- `docs/spec/09-app.md` section 4: "Channels" and the bullets "Discord", "Endpoints" and "Pages" are rewritten for the two kinds of channel (the admins' webhook, one webhook per user from `DISCORD_USER_WEBHOOKS`), with the format of the variable, how names are matched, what happens without a channel, the unused `DISCORD_WEBHOOK_URL`, delivery per destination and `fah discord-test`. This also settles the "Spec to correct" item on lines 583-585 (built-in events on Discord): they go to the admins' channel only. Smaller wordings in sections 1 and 2 (login lockout, feedback, the Settings row, the example sentence) no longer say "shared channel".
- `docs/spec/10-ops.md`: the list of `.env` variables in section 1 names the two new variables; section 5 says where built-in alerts go, names `fah discord-test` and the start warning, and that every webhook is a `Secret`.

## To check: results

## For what's new

- An alert rule that you turn off and on again starts afresh: if its condition holds at the next snapshot, it alerts you. Before, it could stay silent because it remembered an old alert.
- The digest of new opportunities no longer misses the ones that the second half of an hour's market data brings; they are listed at once instead of an hour later.
- A long digest in Discord (nine or ten opportunities) arrives whole, in two messages. Before, the last items were cut off.
- When Discord has a hiccup in the middle of several messages, the ones that arrived are no longer posted a second time.
- In the alert history, error messages and account names with underscores or stars are shown as they are (before, `__init__` was shown as `init`).
- Discord messages about a vendor flip now say "sell to a vendor", and messages about a craft say "craft N, reagents up to ...". Before, both said "buy ... list at ...", which was wrong for these two.
- The daily plan message no longer gives buy, craft or sell limits when the market data is stale. It says which house has old data and how old it is. Before, a plan built on prices of two days ago arrived as if it were fresh. (Help article "Alerts and Discord" updated.)
- The digest now waits during your quiet hours, like your alerts. The first digest after them lists what came meanwhile. (Help article and the quiet-hours hint in Settings updated.)
- **Discord: everyone gets an own channel.** There is no shared Discord channel any more. Your alerts, the daily plan and the digest go to a channel of your own, which the admin sets up. System alerts (a stale collector, a failed job, a login lockout, a problem report) go to a separate channel for admins. If no channel is set up for your account, the Alerts page, Settings and the setup say so, and your alerts show in the app only. "Send test message" goes to your own channel. (Help articles "Alerts and Discord", "Admin", "Getting started" and the FAQ updated.)

## For the lead

- **Edit outside my files (G2-6):** `backend/src/fah/api/routes.py`, `_lockout_alert`: the account name in the lockout line goes through `channels.escape` (one import line, one changed expression).

- **Edit outside my files (Q10):** `frontend/src/pages/Settings.tsx`, the quiet-hours hint of the Alerts card: one sentence now names the digest.
- **Edits outside my files (Discord channels):** `backend/src/fah/api/routes.py` `_lockout_alert` and `backend/src/fah/api/help.py` `post_feedback`: the line that decides whether the built-in alert is queued for Discord is now `engine.channels_of(st).admin is not None` (one line each, in place of the old two or three), and the docstring above each no longer says "shared channel". `backend/src/fah/api/usersettings.py`: one comment. `backend/src/fah/cli.py`: `_cmd_worker` and `_cmd_api` log the Discord notice (two lines each, plus the helper `_discord_notice`), and the new command `discord-test`. `backend/tests/seed_alerts.py`: one call follows the new signature.
- **Signatures changed:** `engine.run_user_rules`, `run_briefings`, `run_digests` take `channels=` (a `channels.Channels`) in place of `webhook=`; `deliver_pending` and `timer.tick` take a `Channels` in place of one channel; `app.state.alert_channel` (the test hook) is now `app.state.alert_channels`. `engine.run_builtin` keeps `webhook=` (is there an admins' channel).
- **Not mine, seen after the fast-forward to `claude/epic-ride-sk7zbv`:** `uv run mypy` reports `tests/test_review_p15_g1.py:87: Need type annotation for "got"` (fixer a's test file). I did not touch it.
- **Edits outside my files (Discord pages):** `frontend/src/pages/Settings.tsx` and `frontend/src/components/onboarding/Wizard.tsx`: the Discord checkbox is now the new component `components/DiscordSwitch.tsx` (one line each, plus the import). `frontend/src/pages/Help.tsx`: one sentence of the report card ("shared" became "the admins'"). Help articles `admin.md`, `faq.md`, `getting-started.md`: one sentence each that named the shared channel. `docs/spec/09-app.md` sections 1 and 2: four short wordings (login lockout, feedback row, Settings row, an example sentence).
