"""The worker: one process, one loop (spec 10 section 1).

Every 3 minutes: poll every stream and run the pipeline for each new snapshot, one at
a time; then the daily job when due. SIGTERM or SIGINT finishes the snapshot in hand
and exits.
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType

from fah.blizzard import BlizzardClient
from fah.collector import maintenance
from fah.collector.poller import poll_all
from fah.config import Settings
from fah.db import connect
from fah.db.migrate import migrate

log = logging.getLogger(__name__)

POLL_INTERVAL_S = 180


def heartbeat_path(settings: Settings) -> Path:
    return settings.data_dir / "state" / "worker.heartbeat"


class Worker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.stop = threading.Event()

    def _on_signal(self, signum: int, _frame: FrameType | None) -> None:
        log.info("signal %d received: finishing the current snapshot, then exiting", signum)
        self.stop.set()

    def _beat(self) -> None:
        p = heartbeat_path(self.settings)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(datetime.now(UTC).isoformat())

    def run(self, *, once: bool = False) -> int:
        s = self.settings
        s.require_blizzard()
        signal.signal(signal.SIGTERM, self._on_signal)
        signal.signal(signal.SIGINT, self._on_signal)
        with connect(s) as conn:
            applied = migrate(conn)
        if applied:
            log.info("applied migrations %s", applied)
        root = s.data_dir / "raw"
        with BlizzardClient.from_settings(s) as client:
            while not self.stop.is_set():
                started = time.monotonic()
                self._beat()
                try:
                    # A fresh connection per cycle: a database restart costs one cycle.
                    with connect(s) as conn:
                        poll_all(
                            conn,
                            client,
                            root=root,
                            ruleset_id=s.ruleset_id,
                            houses=s.houses,
                            should_stop=self.stop.is_set,
                        )
                        if not self.stop.is_set() and maintenance.daily_due(
                            conn, datetime.now(UTC)
                        ):
                            maintenance.run_daily(conn, s)
                except Exception:
                    # Failures are logged in job_run; the loop must survive them.
                    log.exception("worker cycle failed")
                self._beat()
                if once:
                    break
                self.stop.wait(max(0.0, POLL_INTERVAL_S - (time.monotonic() - started)))
        log.info("worker stopped")
        return 0
