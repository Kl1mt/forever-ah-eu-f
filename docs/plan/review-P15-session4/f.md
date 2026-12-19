# P15 session 4, fixer f: deploy and operations

Area J of `docs/plan/review-P15-session3.md` (bootstrap, restore, backups, the operations
guide), the raw archive prune, the total deadlines of two HTTP clients, and the user's
answer to Q13. Tests are in `backend/tests/test_review_p15_deploy.py` unless a row names
another file.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| j-3 | A live restore writes `data/backups/restore-unfinished.json` just before it drops the database and removes it only when it ended with `restore OK`. While the file is there, no backup is written and nothing is rotated: the `backup` job fails with a text that says what to do. So the worker that `restore.sh` starts after a failed restore can no longer replace the day files or delete the dump that was restored from. A count mismatch holds the backup too, until the user restores again or deletes the file. | `test_j3_no_backup_of_a_database_whose_live_restore_failed`, `test_j3_a_live_restore_with_a_count_mismatch_holds_the_backup_until_the_user_decides`, `test_j3_a_test_restore_never_holds_the_backup`, `test_j3_restore_sh_says_that_the_backup_is_held` | (1) |
| j-8 | `restore.sh live` prints `restored` only when the restore ended by itself with exit 0. Cut off by a signal it prints `restore FAILED` and exits 1. | `test_j8_restore_sh_cut_off_by_a_signal_does_not_say_restored` | (1) |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|

## Spec corrected

- `docs/spec/10-ops.md` section 4: "starts them again whatever the result" now goes on
  with the note file `restore-unfinished.json`, what the backup does while it exists and
  how it ends.

## To check: results

## For what's new

## For the lead
