# P13 — Hardening, backups, security review

**Goal.** The system can run unattended for months: it recovers from failures, its data
is backed up and restorable, its disk use is bounded, and its security has been checked.

**Prerequisites.** P12 merged.

**Read.** `docs/spec/10-ops.md`, `docs/spec/02-data-model.md` (section 7),
`docs/spec/01-data-sources.md` (sections 2 to 4), STATUS.md in full.

## Tasks

1. **Backups** (spec 10 section 4): the daily dump job, rotation, `deploy/restore.sh`.
   Test a restore into a scratch database in the session and have the user do one on the
   VPS. Document an off-site copy (`rclone` or `scp`) and set it up if the user wants it.
2. **Failure drills**, each as an automated test or a scripted check with the result
   recorded: the database restarts mid-pipeline; the worker is killed mid-snapshot; the
   disk is full when writing the archive; Blizzard returns 401, 404, 429, 500 and a
   truncated body; the state file is corrupt; a month boundary with no partition created.
   The system must end each drill consistent and resume by itself.
3. **Schema drift drill**: feed a snapshot with a renamed field; confirm it is rejected,
   kept for inspection, alerted, and that collection resumes when the format returns.
4. **Capacity**: from the measured table sizes, project disk use for 3, 6 and 12 months
   and adjust retention; confirm the retention job really frees space (partition drop,
   archive pruning). Check memory limits against a week of `docker stats` (user reports).
5. **Performance pass**: the slowest five API endpoints and the slowest three jobs
   measured on the VPS; fix anything over its target; confirm autovacuum keeps up on
   `sku_hour` and `opportunity`.
6. **Security review** against spec 10 section 8; run `/security-review` on the
   repository; dependency audits; confirm no secret in images (`docker history`) or logs.
7. **Upgrades**: a documented procedure and a test for applying migrations on a copy of
   production data; pin image versions; a note on PostgreSQL major upgrades.
8. **Documentation**: `docs/operations.md` (install, update, backup, restore, common
   failures and what to do, how to rotate the Blizzard secret and the app password) and
   `docs/user-guide.md` (a walkthrough of each page and how to read a recommendation).
9. **Clean-up**: remove dead code and placeholder slots, make sure every spec matches the
   code, close or record every open item in STATUS.md.

## Acceptance criteria

- A restore from backup works on the VPS (user confirms the restored row counts).
- Every failure drill is recorded as passed.
- Disk projection and the retention values are in STATUS.md.
- The security checklist is ticked item by item with evidence.
- Both documents exist and match the system.

## Out of scope

New features.

## Deploy

Standard update commands, then the restore test.

## Hand-off

Known limitations, the maintenance tasks a human should do and how often (for example
rerun the backtest monthly, review `vendor_items.yaml` after content patches).
