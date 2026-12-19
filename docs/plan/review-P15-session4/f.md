# P15 session 4, fixer f: deploy and operations

Area J of `docs/plan/review-P15-session3.md` (bootstrap, restore, backups, the operations
guide), the raw archive prune, the total deadlines of two HTTP clients, and the user's
answer to Q13. Tests are in `backend/tests/test_review_p15_deploy.py` unless a row names
another file.

## Fixed

| Id | What holds now | Test | Commit |
|---|---|---|---|
| j-3 | A live restore writes `data/backups/restore-unfinished.json` just before it drops the database and removes it only when it ended with `restore OK`. While the file is there, no backup is written and nothing is rotated: the `backup` job fails with a text that says what to do. So the worker that `restore.sh` starts after a failed restore can no longer replace the day files or delete the dump that was restored from. A count mismatch holds the backup too, until the user restores again or deletes the file. | `test_j3_no_backup_of_a_database_whose_live_restore_failed`, `test_j3_a_live_restore_with_a_count_mismatch_holds_the_backup_until_the_user_decides`, `test_j3_a_test_restore_never_holds_the_backup`, `test_j3_restore_sh_says_that_the_backup_is_held` | 5c6485b |
| j-8 | `restore.sh live` prints `restored` only when the restore ended by itself with exit 0. Cut off by a signal it prints `restore FAILED` and exits 1. | `test_j8_restore_sh_cut_off_by_a_signal_does_not_say_restored` | 5c6485b |
| j-5 | A backup refuses to run when the backup folder holds the backups of another database. Each side file now carries `born`, the time the database was set up; a restored database keeps it, a new one has its own. So a worker started on the empty database of a new server can no longer rotate the copied dumps away or become `latest`. The "new VPS" procedure in `docs/operations.md` now starts nothing before the restore: `ENV_FROM=/root/fah.env START=no bash bootstrap.sh`, backups in, `up -d db`, `restore.sh live <dump by name>`. | `test_j5_a_new_database_does_not_back_up_over_the_backups_of_another`, `test_j5_side_files_without_the_set_up_time_decide_nothing`, `test_j5_bootstrap_for_a_restore_starts_nothing_and_takes_the_saved_env`, `test_bootstrap_first_run_as_before` | 44afaef |
| Q13 (session 3, item 8) | After a live restore of a dump that is not the newest, the restore moves the day files of the later days into `data/backups/replaced-<UTC time>/` by itself and deletes nothing. The files of the dump's own last days (one hourly, two daily) are copied there and written again from the restored database. A test restore and a restore of the newest dump move nothing. The dumps made after the restored one go to the folder's `db/` with their side files, so the backup after the restore does not rotate a newer dump of the same day away. With the files copied back, the newer dump restores as before. | `test_q13_a_live_restore_of_an_older_dump_moves_the_later_day_files_aside`, `test_q13_a_test_restore_and_the_newest_dump_move_nothing`, `test_q13_the_backup_after_the_restore_does_not_rotate_the_newer_dump_away` | d39ada6, a73d764 |
| Q13, second half (found while building it) | A finished day's file is written again when one of its snapshots was processed since the last successful backup. Before, a day older than three days kept the file of its first backup, so a day that the worker recovered from the archive later (after a restore or an outage) was missing in the backup, and the restore check of that backup failed. | `test_q13_a_day_recovered_after_its_file_was_written_is_written_again` | d39ada6 |
| Raw prune (session 3) | The 05:00 prune keeps a raw body or a normalized file that the worker has not processed yet (a snapshot newer than its stream's newest processed one), also past its 3 days. The upper limit is 14 days by the file's date: a server that stays broken holds at most 14 days of raw bodies, 2.2 GB at 159 MB a day instead of 0.5 GB. The maintenance job's detail counts the files kept this way under `prune_waiting`. | `test_the_prune_keeps_a_body_that_was_not_processed_yet`, `test_the_disk_stays_bounded_while_nothing_is_processed`, `test_the_daily_maintenance_leaves_the_backlog_of_a_stream_in_the_archive` | 96914ff |
| Total deadlines (session 3) | The Blizzard token request must arrive whole within 120 s, like an auction request; a Wowhead tooltip within 20 s. A response that trickles past that is cut off and retried like a timeout. Before, both had only a limit for the silence between two pieces, so a slow server could hold the worker's cycle without end. | `test_a_trickling_token_response_is_cut_off`, `test_a_trickling_tooltip_response_is_cut_off`, `test_a_tooltip_in_time_is_read_as_before` | 3cafe0c |
| j-1 | A second run of `bootstrap.sh` on a server in public-domain mode keeps it public: with `PUBLIC_DOMAIN` in `deploy/.env` it uses both compose files for `up` and `ps`, leaves `tailscale serve` off, and prints the two-file commands and the public address. | `test_j1_a_second_bootstrap_run_keeps_a_public_server_public` | 508ee24 |
| j-6 | `bootstrap.sh` asks about public SSH only while the firewall is off or has a rule for port 22. With SSH already closed no answer opens it again. The rules for ports 80 and 443 are never deleted. | `test_j6_a_second_bootstrap_run_never_opens_ssh_that_was_closed`, `test_j6_the_question_about_public_ssh_is_still_asked_while_port_22_is_open` | 508ee24 |
| j-4 (parts 1 and 2) | `fah restore --drop-after` (what `restore.sh test` runs) drops its copy also when the restore stops on an error; it never drops a database it did not make or was not told to replace. Before it starts, a restore beside the live database compares the live database's size with the free disk and refuses when the copy would take the disk past 80% (`--no-disk-check` overrides). | `test_j4_a_test_restore_that_fails_drops_its_copy`, `test_j4_drop_after_leaves_a_database_the_command_did_not_make`, `test_j4_a_copy_fits_while_the_disk_stays_at_80_percent_or_less`, `test_j4_a_test_restore_is_refused_when_its_copy_does_not_fit_on_the_disk` | 8366062 |
| j-2 | The guide's section 6 rotates the database password to one made with `openssl rand -hex 24` and says why: letters and digits only, because the password becomes part of an address. The example `'new one'` is gone. | `test_j2_the_guide_rotates_the_database_password_to_one_that_fits_in_an_address` | 93269b6 |
| j-7 | The guide's section 2 says that only the worker runs the migrations, that the api does not wait for them, and how a failed migration shows (`$DC ps`, the worker's log). | `test_j7_the_guide_says_that_only_the_worker_runs_the_migrations` | 93269b6 |
| To check: "The collector is stale" row | The row of the failures table starts with `$DC ps`, says that `fah status` works only while the worker runs, and has `$DC restart worker` for a worker that hangs. | `test_the_guide_has_a_row_for_a_worker_that_is_not_running` | 93269b6 |
| To check: a cut day file | A day file that is cut short ends the restore with an error that names it ("... cannot be loaded: the file is cut short"). Before, it loaded with fewer rows and no error. The session 3 proposal (`copy_stream` to a null sink) does not raise on a cut frame in the installed zstandard 0.26; the loader now asks the decompressor whether the frame ended. | `test_a_day_file_cut_short_ends_the_restore_with_its_name` | cb5b20d |

## Recorded, not fixed

| Id | Why not | Proposal | Proposed phase |
|---|---|---|---|
| j-4 (part 3) | How the restore test goes on when the copy no longer fits on the 62 GB disk (about February 2027) is the user's decision; the question was asked in session 3 and has no answer yet. Until then the test refuses with a clear message instead of filling the disk. | One of: a test that loads only the newest N hourly days (the count check then compares those days); the test on the user's own computer, which holds the backups; a larger disk. The first is about 40 lines in `db/backup.py` and needs no new hardware. | P16, before February 2027 |
| j-3 (third proposal of the review) | "Never replace a finished day's file by one with fewer rows" was not built. The backup would have to count the rows of every file it is about to replace, and a correct backup can have fewer rows (after a replay that removes rows). The hold after a failed restore and the `born` check close the two ways the review found by which a wrong database got backed up. | If wanted: refuse only when the new file has under half the rows of the old one, and name the file in the error. About 25 lines in `db/backup.py`. | P16, if the user wants it |
| j-7 (optional part) | `/api/health` saying `schema: behind` when the database lacks a migration the code ships, and the System page showing it, is in the api area and the frontend, which are not mine. The guide now says how a failed migration shows. | About 10 lines in `api/routes.py` plus one line on the System page. | P16 |
| j-8 (what is left) | When the SSH session is lost, the restore container may run on while the script's exit starts worker and api beside it. No Docker here to see it. Nothing is lost if it does: the hold of j-3 stays until a restore ends with `restore OK`, and the guide says what to do after a lost session. It was not built because it adds a `docker` call that the existing tests of `restore.sh` do not allow, and it should be seen on the VPS first (check 7 under "For the lead"). | Name the restore container (`--name fah-restore`) and remove it by that name before the services are started. 3 lines in `deploy/restore.sh`, and the two existing tests then expect one more call. | P16, after check 7 |
| Q13 on the off-site copy (found while writing the guide) | The pull to the user's computer never deletes. After a live restore of an older dump, the files moved aside on the server stay in `hourly/` and `daily/` on the computer. Most are replaced at the next pull, when the worker has recovered those days. A day that never comes back keeps its old file there, and a restore from that copy (new VPS) would end with a count MISMATCH. The guide's section 4 now has a command that lists those files, to delete by hand. Not built: the tool has no reach on the user's computer, and the clean way changes the backup format. | Each dump's side file lists the day files that belong to it; a restore loads only those and names the others. About 30 lines in `db/backup.py`; old side files without the list load everything, as today. | P16 |
| Icon download (not named in the review) | `metadata/icons.py` fetches an icon with a plain `http.get`: the same missing limit for a whole response as the two clients fixed here. Left alone because the finding names only the token and the tooltip. | Use `read_in_time` there too, 20 s. About 5 lines and one test. | P16 |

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

No Docker daemon runs here, so nothing of this list could be run against real
containers. For each item: what was done here, and what is left for the VPS (the numbers
are the checks under "For the lead").

| Item of the list | Result |
|---|---|
| Order of an update | Read, not run. The guide's section 2 now says that only the worker migrates, that the api does not wait, and how a failed migration shows. How long the window is with a slow migration is still open: check 3. |
| "The collector is stale" row | A defect of the guide. Fixed (table above). |
| A live restore over a lost SSH session | Partly fixed. A restore that is cut off can no longer end in a backup of the half-restored database (j-3), the script no longer says `restored` (j-8), and the guide says to use `tmux` and what to do after a lost session. Whether the restore container runs on after the session is gone is still open: check 7. The backend image has no init process and `fah restore` is the container's first process, so it probably does. Recorded above. |
| Caddy's 100 MB limit | Not checked: needs the running site. Check 5. |
| Nothing outside the VPS watches it | Not a defect of the code: it is the user's open question from session 3 (a check from outside). Nothing built. |
| A cut day file is not always an error | A defect. Fixed (table above). The proposed call does not raise in this version of the library; another one does. |
| What grows on the disk without a limit | Two changes. A `fah_restore` left by a failed test is fixed (j-4). New: `data/backups/replaced-<time>/` after a live restore of an older dump (never deleted by the tool; the guide's section 4 and the `disk` row say so), and the raw archive, which may now hold up to 14 days of bodies while a stream is not processed (2.2 GB instead of 0.5 GB). Old images and the build cache: check 6. |
| Host (reboots) | Not checked: needs the VPS. Check 8. |
| The published ports also listen on IPv6 | As designed, says the review. Nothing to do. Check 9 shows it. |

## For what's new

No page of the web app changed, so no help article changed. What the person who runs
the server will notice:

- After a live restore that did not end with "restore OK", the server writes no backup
  until you restore again or say that the database is right. The backup job fails every
  hour with a text that says so, and the usual alert comes.
- After a live restore of an older backup, the files of the state you replaced are moved
  to a dated folder in `data/backups/`. Nothing is deleted. You remove the folder when
  you no longer need it.
- Moving to a new server: the install script can now take your saved settings and start
  nothing, so that you restore first. The guide has the new steps.
- The restore test always removes its copy, also after an error. It refuses to start
  when the copy would fill the disk past 80%.
- A snapshot that was downloaded but not processed yet is kept up to 14 days instead of
  3, so a longer outage loses nothing.
- Running the install script a second time keeps a public server public and never opens
  SSH again.

## For the lead

**Is the warning in STATUS still needed?** No, in both halves.

- "Before `deploy/restore.sh live`, copy `data/backups` elsewhere": not needed. A restore
  that fails, is cut off or ends with a count mismatch holds every backup, so nothing in
  the folder is replaced or rotated. A restore of an older dump moves files aside and
  deletes none.
- "On a new server, restore before the worker is started": the procedure now does that
  by itself (`START=no`). If the stack is started first anyway, the backup refuses
  instead of rotating the copied dumps away.
- One condition: the second point works from the first backup that the new code writes
  on the present server (the side file gets `born` then). That happens by itself at the
  next daily backup. The deploy commands below do it at once.

**Deploy commands for this part** (after `git pull` and `$DC up -d --build`):

```bash
$DC ps                              # four services, each "Up ... (healthy)"
$DC exec worker fah backup          # writes a dump whose side file has "born"
```

**Checks for the user on the VPS** (`$DC` as in `docs/operations.md`, from `/opt/fah`):

| # | Command | What it should print |
|---|---|---|
| 1 | `grep -o '"born":"[^"]*"' data/backups/db/*.json \| tail -1` | One line with the time the database was set up (November 2026). No line: `fah backup` did not run with the new code. |
| 2 | `bash deploy/restore.sh test`, then `$DC exec db psql -U fah -d fah -Atc "SELECT count(*) FROM pg_database WHERE datname = 'fah_restore'"` | `restore OK: every count matches`, then `database fah_restore dropped again`; the query prints `0`. If it prints "not enough free disk for a copy of the database", the disk is fuller than the projection said: tell the lead. |
| 3 | After the next update that has a migration: `$DC ps`, then `$DC logs --since 10m worker \| grep "applied migration"` | The worker "Up", not "Restarting". One line per migration; the time between the first and the last line is the window in which the new api ran on a schema still being changed. |
| 4 | `ufw status` | Shows how the rules are written on this server. The script now asks about SSH only when a line starts with `22/tcp` and has `ALLOW`. If SSH was closed, no such line may be there. |
| 5 | While a page loads in the browser: `docker stats --no-stream $($DC ps -q caddy)`; then `docker inspect --format '{{.State.OOMKilled}} {{.RestartCount}}' $($DC ps -q caddy)` | Memory well under `100MiB`; then `false 0`. `true`, or a count above 0, means the 100 MB limit is too low. |
| 6 | `cat /etc/docker/daemon.json`; after two builds `docker system df` | The file holds `"defaultKeepStorage": "1GB"`. The line "Build Cache" stays near 1 GB. The line "Images" shows under RECLAIMABLE what `docker image prune -f` would free. |
| 7 | In a plain SSH window (no `tmux`): `bash deploy/restore.sh test`, close the window after ten seconds, log in again: `docker ps --no-trunc \| grep 'fah restore'`. When that prints nothing any more, the query of check 2. | A line means the restore runs on after a lost session (then the proposal recorded under j-8 is wanted). The query prints `0`: the copy was dropped all the same. This uses the test copy only; the live database is not touched. |
| 8 | `ls /run/reboot-required* 2>/dev/null; uname -r; ls /boot/vmlinuz-* \| tail -1` | If the first prints a file, or the two versions differ, a reboot is due. After `reboot` at a quiet hour and two minutes: `$DC ps` shows all four "Up ... (healthy)". That also shows that the services come up in any start order. |
| 9 | `ss -ltn \| grep -E ':(80\|443) '` | Lines for `0.0.0.0` and for `[::]`: the ports also listen on IPv6, as designed. |
| 10 | The day after the deploy, after 05:00 UTC: `$DC exec db psql -U fah -d fah -Atc "SELECT detail->'prune_waiting' FROM job_run WHERE job = 'maintenance' ORDER BY started_at DESC LIMIT 1"` | `{"json": 0, "norm": 0}`. A number above 0 means that bodies wait to be processed: look at the Jobs list. |

**Decisions needed.**

1. A live restore that ends with a count mismatch holds the backup until the user
   restores again or deletes `restore-unfinished.json`. I chose this so that there is one
   rule ("no backup until `restore OK`"). The other way: hold only after an error, and
   let a mismatch be backed up. Say if you want that.
2. The upper limit for unprocessed bodies is 14 days (2.2 GB of raw JSON at most). A
   constant in `collector/archive.py`; say if it should be a setting or another number.
3. j-4 part 3: how the restore test goes on from about February 2027 (session 3 asked;
   no answer yet). Until then it refuses with a clear message.
4. Still open from session 3, not code: a branch rule for `main` (the deploy key on the
   VPS can write to it), and a check from outside the VPS.
5. The four rows under "Recorded, not fixed" that are proposals.

**Edits outside my files.**

- `docs/spec/01-data-sources.md` section 1 (one sentence: the token request has the
  120 s limit) and section 5 step 2 (one sentence: a tooltip must arrive within 20 s).
  My task names only the archive sentences of that file; these two follow from the
  deadline fix, which changes behaviour the spec describes.
- Nothing else. `config.py`, `api/`, `alerts/`, the frontend and STATUS are untouched.

**Added at the coordinator's request** (text for fixer b's work, in `docs/operations.md`).

- Section 5: the row "Everyone locked out of login" is now two rows: one user locked out
  (`fah users unlock <name>`, and how the lock grows), and everyone locked out (restart
  the api).
- Section 6: a bullet "Log a user out everywhere" (`fah users disable`, then `enable`; a
  logout in the app does the same).
- Section 2: a sentence on a migration that adds something the new api reads (0019): the
  new api cannot answer until the worker has applied it, a few seconds.
- `fah users unlock` and migration 0019 are fixer b's and are not in my branch. I wrote
  the text as given and could not run it. After the merge, check that the command has
  that name.
- For the deploy commands of this phase: `$DC up -d` starts the new api while the worker
  still applies 0019, so the pages show an error for a few seconds. `$DC up -d worker`
  first and `$DC up -d` after the worker's log says "applied migrations" would avoid
  that for a migration that only adds columns. Not run here (no Docker), so it is not in
  the guide.

**Existing tests whose expectation changed.** None.

**For the next phase.**

- New names: `fah restore --no-disk-check`; `bootstrap.sh` reads `START=no` and
  `ENV_FROM=<file>`; the maintenance job's detail has `prune_waiting`; the result of a
  restore has `set_aside_files`, `set_aside_dir` and `backup_held`; a backup's side file
  has `born`; `data/backups/` can hold `restore-unfinished.json` and `replaced-<time>/`.
- The `backup` job can fail with two new texts: "no backup written: the live restore of
  ... did not end with 'restore OK'" and "data/backups/ holds the backups of another
  database". Both say what to do.
- `bootstrap.sh` no longer deletes the firewall rules for ports 80 and 443 when the user
  closes public SSH (Docker's published ports do not go through ufw; the rules do no
  harm). After closing it prints "public SSH is closed".
- Every phase's deploy commands should end with `$DC ps` or `$DC exec worker fah status`
  (j-7): a failed migration shows there and nowhere else for 100 minutes.
- The off-site copy (`rsync` of `data/backups/` in the guide's section 3) now also takes
  `replaced-<time>/` folders along. That is wanted: they hold the only copy of the newer
  dumps.
- `tests/test_review_p15_opsa.py::test_a28_worker_skips_its_metadata_run_while_a_command_holds_the_lock`
  fails now and then when the machine is busy (once in a group run, once in the whole
  suite) and passes alone (six runs of six). Not my file, and my branch does not touch
  the code it tests (`worker.py`, `metadata/job.py`). The cause is in the test: it closes
  the connection that holds the lock and at once tries the lock from another connection.
  PostgreSQL frees a closed session's locks a moment later, so the try can still fail
  (its last line then sees an empty list). A fix for the owner of that file: release the
  lock with `pg_advisory_unlock` before closing.
- `shellcheck` is not installed here; `bash -n` passes for `deploy/restore.sh` and
  `deploy/bootstrap.sh`, and both are run by tests with stand-in commands.
