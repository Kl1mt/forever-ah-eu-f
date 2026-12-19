"""What a starting worker does that concerns backups, with the network steps left out.

worker.py:186-189 (start): migrate, close_abandoned.
worker.py:247 (`_daily`): the daily maintenance when due.
worker.py:249-255: `backup.backup_due(...)` then `backup.run_backup(conn, s)`.
`poll_all` and the analytics jobs (they need Blizzard, and do not decide whether a backup runs)
are not called. REPRO_HOURS_LATER moves `now` forward: the restore happens that long after
the backup was made (a backup is retried an hour after the last try, backup.RETRY_AFTER).
"""
import os
from datetime import UTC, datetime, timedelta

from fah.collector import maintenance
from fah.config import load_settings
from fah.db import backup, connect
from fah.db.jobs import close_abandoned
from fah.db.migrate import migrate

s = load_settings()
now = datetime.now(UTC) + timedelta(hours=float(os.environ.get("REPRO_HOURS_LATER", "0")))
with connect(s) as conn:
    migrate(conn)
    close_abandoned(conn)
with connect(s) as conn:
    if maintenance.daily_due(conn, now):
        try:
            maintenance.run_daily(conn, s, now)
            print("[worker] daily maintenance ran")
        except Exception as exc:  # the worker logs it and goes on
            print("[worker] daily maintenance failed:", exc)
    due = backup.backup_due(conn, now, maintenance.daily_slot(now))
    print(f"[worker] first cycle at {now:%Y-%m-%d %H:%M} UTC: backup due = {due}")
    if due:
        d = backup.run_backup(conn, s, now)
        print("[worker] backup written:", d["dump"], "| hourly files written:", d["hourly_written"],
              "| daily files written:", d["daily_written"], "| dumps removed:", d["dumps_removed"])
