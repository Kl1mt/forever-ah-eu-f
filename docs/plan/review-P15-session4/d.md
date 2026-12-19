# P15 session 4, fixer d: alerts, the Discord channels, the health of the collector

Written as the work goes; every fix is committed with this file.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| G2-1 | A rule that is turned off and on again starts afresh: it fires at the next evaluation if its condition holds then. The same for the rules of an account that was disabled and is enabled again. Sending the same on/off value twice changes nothing. | `test_review_p15_g2.py::test_a_rule_turned_off_while_holding_rearms`, `::test_the_rules_of_a_disabled_account_rearm` | e2b5dd3 |
| G2-2 | The digest looks at the newest processed snapshot of each stream of the home house. When the second stream of an hour is processed in a later poll cycle and brings a new opportunity, a digest lists it then, not an hour later. | `test_review_p15_g2.py::test_the_digest_follows_the_second_stream_of_an_hour` | this commit |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|

## Spec corrected

- `docs/spec/09-app.md` section 4, "Parameters": "Changing a rule's params clears its state." now also says that turning a rule off or on clears it, and that the rules of a disabled account lose their state.
- `docs/spec/09-app.md` section 4, "Briefing" bullet: "a `digest` event per home-house snapshot" is now "per new processed snapshot of a stream of the home house", with what its subject is.

## To check: results

## For what's new

- An alert rule that you turn off and on again starts afresh: if its condition holds at the next snapshot, it alerts you. Before, it could stay silent because it remembered an old alert.
- The digest of new opportunities no longer misses the ones that the second half of an hour's market data brings; they are listed at once instead of an hour later.

## For the lead
