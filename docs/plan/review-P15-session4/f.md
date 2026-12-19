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
| j-5 | A backup refuses to run when the backup folder holds the backups of another database. Each side file now carries `born`, the time the database was set up; a restored database keeps it, a new one has its own. So a worker started on the empty database of a new server can no longer rotate the copied dumps away or become `latest`. The "new VPS" procedure in `docs/operations.md` now starts nothing before the restore: `ENV_FROM=/root/fah.env START=no bash bootstrap.sh`, backups in, `up -d db`, `restore.sh live <dump by name>`. | `test_j5_a_new_database_does_not_back_up_over_the_backups_of_another`, `test_j5_side_files_without_the_set_up_time_decide_nothing`, `test_j5_bootstrap_for_a_restore_starts_nothing_and_takes_the_saved_env`, `test_bootstrap_first_run_as_before` | (2) |
| Q13 (session 3, item 8) | After a live restore of a dump that is not the newest, the restore moves the day files of the later days into `data/backups/replaced-<UTC time>/` by itself and deletes nothing. The files of the dump's own last days (one hourly, two daily) are copied there and written again from the restored database. A test restore and a restore of the newest dump move nothing. The dumps made after the restored one go to the folder's `db/` with their side files, so the backup after the restore does not rotate a newer dump of the same day away. With the files copied back, the newer dump restores as before. | `test_q13_a_live_restore_of_an_older_dump_moves_the_later_day_files_aside`, `test_q13_a_test_restore_and_the_newest_dump_move_nothing`, `test_q13_the_backup_after_the_restore_does_not_rotate_the_newer_dump_away` | (3), (10) |
| Q13, second half (found while building it) | A finished day's file is written again when one of its snapshots was processed since the last successful backup. Before, a day older than three days kept the file of its first backup, so a day that the worker recovered from the archive later (after a restore or an outage) was missing in the backup, and the restore check of that backup failed. | `test_q13_a_day_recovered_after_its_file_was_written_is_written_again` | (3) |
| Raw prune (session 3) | The 05:00 prune keeps a raw body or a normalized file that the worker has not processed yet (a snapshot newer than its stream's newest processed one), also past its 3 days. The upper limit is 14 days by the file's date: a server that stays broken holds at most 14 days of raw bodies, 2.2 GB at 159 MB a day instead of 0.5 GB. The maintenance job's detail counts the files kept this way under `prune_waiting`. | `test_the_prune_keeps_a_body_that_was_not_processed_yet`, `test_the_disk_stays_bounded_while_nothing_is_processed`, `test_the_daily_maintenance_leaves_the_backlog_of_a_stream_in_the_archive` | (4) |
| Total deadlines (session 3) | The Blizzard token request must arrive whole within 120 s, like an auction request; a Wowhead tooltip within 20 s. A response that trickles past that is cut off and retried like a timeout. Before, both had only a limit for the silence between two pieces, so a slow server could hold the worker's cycle without end. | `test_a_trickling_token_response_is_cut_off`, `test_a_trickling_tooltip_response_is_cut_off`, `test_a_tooltip_in_time_is_read_as_before` | (5) |
| j-1 | A second run of `bootstrap.sh` on a server in public-domain mode keeps it public: with `PUBLIC_DOMAIN` in `deploy/.env` it uses both compose files for `up` and `ps`, leaves `tailscale serve` off, and prints the two-file commands and the public address. | `test_j1_a_second_bootstrap_run_keeps_a_public_server_public` | (6) |
| j-6 | `bootstrap.sh` asks about public SSH only while the firewall is off or has a rule for port 22. With SSH already closed no answer opens it again. The rules for ports 80 and 443 are never deleted. | `test_j6_a_second_bootstrap_run_never_opens_ssh_that_was_closed`, `test_j6_the_question_about_public_ssh_is_still_asked_while_port_22_is_open` | (6) |
| j-4 (parts 1 and 2) | `fah restore --drop-after` (what `restore.sh test` runs) drops its copy also when the restore stops on an error; it never drops a database it did not make or was not told to replace. Before it starts, a restore beside the live database compares the live database's size with the free disk and refuses when the copy would take the disk past 80% (`--no-disk-check` overrides). | `test_j4_a_test_restore_that_fails_drops_its_copy`, `test_j4_drop_after_leaves_a_database_the_command_did_not_make`, `test_j4_a_copy_fits_while_the_disk_stays_at_80_percent_or_less`, `test_j4_a_test_restore_is_refused_when_its_copy_does_not_fit_on_the_disk` | (7) |
| j-2 | The guide's section 6 rotates the database password to one made with `openssl rand -hex 24` and says why: letters and digits only, because the password becomes part of an address. The example `'new one'` is gone. | `test_j2_the_guide_rotates_the_database_password_to_one_that_fits_in_an_address` | (8) |
| j-7 | The guide's section 2 says that only the worker runs the migrations, that the api does not wait for them, and how a failed migration shows (`$DC ps`, the worker's log). | `test_j7_the_guide_says_that_only_the_worker_runs_the_migrations` | (8) |
| To check: "The collector is stale" row | The row of the failures table starts with `$DC ps`, says that `fah status` works only while the worker runs, and has `$DC restart worker` for a worker that hangs. | `test_the_guide_has_a_row_for_a_worker_that_is_not_running` | (8) |
| To check: a cut day file | A day file that is cut short ends the restore with an error that names it ("... cannot be loaded: the file is cut short"). Before, it loaded with fewer rows and no error. The session 3 proposal (`copy_stream` to a null sink) does not raise on a cut frame in the installed zstandard 0.26; the loader now asks the decompressor whether the frame ended. | `test_a_day_file_cut_short_ends_the_restore_with_its_name` | (9) |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|
| j-4 (part 3) | How the restore test goes on when the copy no longer fits on the 62 GB disk (about February 2027) is the user's decision; the question was asked in session 3 and has no answer yet. Until then the test refuses with a clear message instead of filling the disk. | One of: a test that loads only the newest N hourly days (the count check then compares those days); the test on the user's own computer, which holds the backups; a larger disk. The first is about 40 lines in `db/backup.py` and needs no new hardware. | P16, before February 2027 |

## Spec corrected

- `docs/spec/10-ops.md` section 4: "starts them again whatever the result" now goes on
  with the note file `restore-unfinished.json`, what the backup does while it exists and
  how it ends.
- `docs/spec/10-ops.md` section 2: `bootstrap.sh` has `ENV_FROM` and `START=no`.
- `docs/spec/10-ops.md` section 4: the side file carries `born` and what the backup does
  with it.
- `docs/spec/10-ops.md` section 4: "The files left out stay in the folder ... Until
  restore does it itself they are moved away by hand" is now "the restore moves them to
  `data/backups/replaced-<UTC stamp>/` ... never deleted"; and the rule for writing a
  finished day again has its third case (a snapshot processed since the last backup).
- `docs/operations.md` section 4: the manual clean-up after a live restore of an older
  dump is gone; the section says what the restore does, when to delete the folder and
  how to go back.
- `docs/spec/01-data-sources.md` section 3: "Kept 3 days" and "Kept
  `RAW_RETENTION_DAYS`" get a third bullet: a file not processed yet stays, at most 14
  days. `docs/spec/02-data-model.md` section 7 (the table row of raw JSON and the
  sentence on what is counted from the clock) and `docs/spec/10-ops.md` section 5 say
  the same in a clause.
- `docs/spec/01-data-sources.md` section 1 (the Blizzard client) and section 5 step 2
  (Wowhead): one sentence each for the deadline of a whole response.
- `docs/spec/10-ops.md` section 2 (from the section's list): "Updating later: ... `-f
  deploy/docker-compose.yml up -d --build`" is now marked as the Tailscale-mode command,
  with the two-file form for the public mode and why; and a paragraph on what a later
  run of `bootstrap.sh` does.
- `docs/spec/10-ops.md` section 4: `restore.sh test` drops the copy also after an
  error; the disk check with two worked examples (both are unit tests).
- The rest of the section's list, all in `docs/spec/10-ops.md`:
  - section 1, table: `caddy:2` is now `caddy:2.11.9`, built with
    `mholt/caddy-ratelimit` at `v0.1.0` (read in `deploy/Dockerfile.caddy`).
  - section 5: "`GET /api/health` reports per stream: latest snapshot time, age, last
    error" is now "... the latest snapshot time, its age and its processing state; no
    error text, because the endpoint needs no login" (read in `api/routes.py`).
  - section 6: the dev export's contents. "plus every sku on the watchlist, statistics"
    and "Watchlist and statistics join the export when P06 and P07 create them" are
    gone; it now lists what `devdata.py` writes and says "No watchlist, no statistics,
    no account data".
  - section 4: "nothing on the VPS holds credentials for another system" is now "for
    the backups, nothing ...", with the deploy key named as the one exception. The same
    words in `docs/operations.md` section 3.
- `docs/operations.md:28-29` (`RAW_RETENTION_DAYS=14`): already corrected in session 3
  (it says 30, 14 before). Nothing to do.

## To check: results

## For what's new

## For the lead
