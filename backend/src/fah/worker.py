"""The worker: one process, one loop (spec 10 section 1).

Every 3 minutes, and every 20 s around the time the next hourly snapshot is expected
(`poller.next_poll_at`): poll every stream and run the pipeline for each new snapshot,
one at a time; then the daily job when due. SIGTERM or SIGINT finishes the snapshot in hand
and exits.
"""

from __future__ import annotations

import logging
import signal
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import FrameType

import httpx
import psycopg

from fah.alerts import engine as alerts
from fah.analytics import latest, rollup, stats_job
from fah.blizzard import BlizzardClient
from fah.collector import maintenance
from fah.collector.poller import SLOW_INTERVAL, newest_snapshots, next_poll_at, poll_all
from fah.config import ConfigError, Settings
from fah.db import backup, connect
from fah.db.jobs import close_abandoned, job
from fah.db.migrate import migrate
from fah.metadata import job as metadata
from fah.metadata.wowhead import WowheadClient
from fah.strategy import craft_job, generate

log = logging.getLogger(__name__)


# Metadata calls per clock hour (P03 task 6) and the gap kept before the next poll.
BLIZZARD_PER_HOUR = 2000
WOWHEAD_PER_HOUR = 600
METADATA_MARGIN = timedelta(seconds=30)


class HourlyCaps:
    """Calls left in the current UTC hour."""

    def __init__(self, blizzard: int = BLIZZARD_PER_HOUR, wowhead: int = WOWHEAD_PER_HOUR):
        self.caps = (blizzard, wowhead)
        self.hour: datetime | None = None
        self.used = [0, 0]

    def budget(self, now: datetime, deadline: datetime) -> metadata.Budget:
        hour = now.replace(minute=0, second=0, microsecond=0)
        if hour != self.hour:
            self.hour, self.used = hour, [0, 0]
        return metadata.Budget(
            blizzard=self.caps[0] - self.used[0],
            wowhead=self.caps[1] - self.used[1],
            deadline=deadline,
        )

    def spend(self, detail: dict[str, int]) -> None:
        self.used[0] += detail.get("blizzard_calls", 0)
        self.used[1] += detail.get("wowhead_calls", 0)


def run_metadata(
    conn: psycopg.Connection,
    client: BlizzardClient,
    wowhead: WowheadClient,
    http: httpx.Client,
    settings: Settings,
    caps: HourlyCaps,
    deadline: datetime,
    should_stop: Callable[[], bool],
) -> None:
    """Drain the metadata queue until the deadline or the hourly caps. Runs only in the
    gap before the next poll, so the pipeline is never delayed."""
    now = datetime.now(UTC)
    if deadline - now < METADATA_MARGIN:
        return
    budget = caps.budget(now, deadline - METADATA_MARGIN)
    if budget.blizzard <= 0:
        return
    left = (budget.blizzard, budget.wowhead)
    with metadata.lock(conn, wait=False) as mine:
        if not mine:  # `fah items backfill` or `fah items tooltips`, run by hand
            log.info("metadata run skipped: a `fah items` command is at work")
            return
        try:
            with job(conn, "metadata") as jr:
                jr.detail = metadata.run(
                    conn, client, wowhead, http, settings.data_dir / "icons", budget, should_stop
                )
        except Exception:
            # A failed run made its calls too, and has no result: charge what left the
            # budget, or every failing cycle starts with the full hourly caps again.
            spent = {
                "blizzard_calls": left[0] - budget.blizzard,
                "wowhead_calls": left[1] - budget.wowhead,
            }
            caps.spend(spent)
            raise
    caps.spend(jr.detail)


def check_houses(conn: psycopg.Connection, houses: tuple[int, ...]) -> None:
    """Every configured house must be a row of `house`: a snapshot of any other can
    never be stored (its insert fails on the foreign key), on every poll."""
    known = {int(r[0]) for r in conn.execute("SELECT house_id FROM house").fetchall()}
    unknown = sorted(set(houses) - known)
    if unknown:
        raise ConfigError(
            f"FAH_HOUSES names {unknown}, but the house table only has {sorted(known)}"
        )


def heartbeat_path(settings: Settings) -> Path:
    return settings.data_dir / "state" / "worker.heartbeat"


class Worker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.stop = threading.Event()
        self._daily_tried: datetime | None = None  # the daily slot last attempted

    def _on_signal(self, signum: int, _frame: FrameType | None) -> None:
        log.info("signal %d received: finishing the current snapshot, then exiting", signum)
        self.stop.set()

    def _sleep(self, seconds: float) -> None:
        """The Blizzard client's waits (backoff, `Retry-After` up to 300 s, the rate
        limit). Unlike `time.sleep` they end at once when the worker is told to stop."""
        self.stop.wait(seconds)

    def _beat(self) -> None:
        """Write the heartbeat file. A failure (a full disk) is logged and the cycle
        goes on: the loop must still poll, and prune to free the disk. The container's
        health check then reports the missing heartbeat."""
        try:
            p = heartbeat_path(self.settings)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(datetime.now(UTC).isoformat())
        except OSError:
            log.exception("heartbeat not written")

    def _load_vendors(self, client: BlizzardClient) -> None:
        """Load `vendor_items.yaml` at start; a bad list is logged, not fatal."""
        from fah.metadata import vendor

        try:
            with connect(self.settings) as conn:
                vendor.load(conn, client)
        except Exception:
            log.exception("vendor list not loaded")

    def _refresh_recipes(self, conn: psycopg.Connection, client: BlizzardClient) -> None:
        """Weekly, after the daily job (spec 08 section 1): about 2,500 calls, 4 minutes."""
        from fah.metadata import recipes

        if self.stop.is_set() or not recipes.recipes_due(conn):
            return
        try:
            with job(conn, "recipes") as jr:
                jr.detail = recipes.load(conn, lambda p: client.get_json(p, recipes.STATIC))
        except Exception:  # recorded in job_run; the cycle goes on
            log.exception("recipe refresh failed")

    def _daily(self, conn: psycopg.Connection, client: BlizzardClient) -> None:
        """The daily job when due, then the weekly recipe refresh. One try per daily
        slot: a failed run is in `job_run` with its error and is not repeated every
        cycle; the next slot (or a restarted worker) tries again."""
        now = datetime.now(UTC)
        slot = maintenance.daily_slot(now)
        if slot == self._daily_tried or not maintenance.daily_due(conn, now):
            return
        self._daily_tried = slot
        try:
            maintenance.run_daily(conn, self.settings)
        except Exception:  # recorded in job_run; the cycle goes on
            log.exception("daily maintenance failed")
        self._refresh_recipes(conn, client)

    def run(self, *, once: bool = False) -> int:
        s = self.settings
        s.require_blizzard()
        signal.signal(signal.SIGTERM, self._on_signal)
        signal.signal(signal.SIGINT, self._on_signal)
        with connect(s) as conn:
            applied = migrate(conn)
            close_abandoned(conn)
            check_houses(conn, s.houses)
        if applied:
            log.info("applied migrations %s", applied)
        root = s.data_dir / "raw"
        caps = HourlyCaps()
        with (
            BlizzardClient.from_settings(s, sleep=self._sleep) as client,
            WowheadClient() as wowhead,
            httpx.Client(timeout=20.0, follow_redirects=True) as http,
        ):
            self._load_vendors(client)
            while not self.stop.is_set():
                started = datetime.now(UTC)
                next_at = started + SLOW_INTERVAL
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
                        if not self.stop.is_set():
                            try:
                                latest.run_rates(conn, s.houses)
                            except Exception:  # recorded in job_run; the cycle goes on
                                log.exception("sales rates refresh failed")
                        if not self.stop.is_set() and rollup.rollup_due(conn, datetime.now(UTC)):
                            try:
                                rollup.run_rollup(conn)
                            except Exception:  # recorded in job_run; the cycle goes on
                                log.exception("rollup failed")
                        if not self.stop.is_set():
                            try:
                                stats_job.run_stats(
                                    conn, s.houses, s.data_dir / "state", beat=self._beat
                                )
                            except Exception:  # recorded in job_run; the cycle goes on
                                log.exception("statistics run failed")
                        if not self.stop.is_set():
                            try:
                                generate.run_generation(conn, s.houses)
                            except Exception:  # recorded in job_run; the cycle goes on
                                log.exception("opportunity generation failed")
                        if not self.stop.is_set():
                            try:
                                for home in generate.home_houses(conn):
                                    craft_job.run_crafting(conn, home)
                                craft_job.drop_unused_houses(conn)
                            except Exception:  # recorded in job_run; the cycle goes on
                                log.exception("crafting calculation failed")
                        if not self.stop.is_set():
                            try:
                                alerts.after_snapshot(conn, s, datetime.now(UTC))
                            except Exception:  # recorded in job_run; the cycle goes on
                                log.exception("alert evaluation failed")
                        if not self.stop.is_set():
                            self._daily(conn, client)
                        if not self.stop.is_set() and backup.backup_due(
                            conn, datetime.now(UTC), maintenance.daily_slot(datetime.now(UTC))
                        ):
                            try:
                                backup.run_backup(conn, s)
                            except Exception:  # recorded in job_run; retried in an hour
                                log.exception("backup failed")
                        next_at = next_poll_at(started, newest_snapshots(conn, s.houses))
                        if not self.stop.is_set():
                            run_metadata(
                                conn, client, wowhead, http, s, caps, next_at, self.stop.is_set
                            )
                except Exception:
                    # Failures are logged in job_run; the loop must survive them.
                    log.exception("worker cycle failed")
                self._beat()
                if once:
                    break
                log.info("next poll at %s", next_at.isoformat(timespec="seconds"))
                wait = next_at - datetime.now(UTC)
                self.stop.wait(max(timedelta(0), wait).total_seconds())
        log.info("worker stopped")
        return 0
