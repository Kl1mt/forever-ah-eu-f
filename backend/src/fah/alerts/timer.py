"""The api service's alert timer (spec 10 section 5).

Every five minutes, in the `api` process and not in the worker: the built-in rules
(`collector_stale`, `disk`, `schema_drift`, `job_failed`), the daily briefings, and
delivery of waiting events. A stopped or crashed worker therefore cannot silence the
alert that reports it.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from psycopg_pool import ConnectionPool

from fah.alerts import engine
from fah.alerts.channels import Channel
from fah.config import Settings

log = logging.getLogger(__name__)

INTERVAL_S = 300.0
FIRST_S = 30.0  # first run after start-up, once the database is reachable


def tick(
    pool: ConnectionPool,
    settings: Settings,
    now: datetime | None = None,
    channel: Channel | None = None,
) -> dict[str, Any]:
    """One run of the timer. `channel` replaces Discord (tests)."""
    now = now or datetime.now(UTC)
    webhook = channel is not None or bool(settings.discord_webhook_url)
    with pool.connection(timeout=10) as conn:
        out = engine.run_builtin(conn, settings, now, webhook=webhook)
        out["briefings"] = engine.run_briefings(conn, settings.houses, now, webhook=webhook)
        if webhook:
            out["delivered"] = engine.deliver_pending(
                conn, channel or engine.channel_for(settings), settings
            )
    return out


async def run(pool: ConnectionPool, settings: Settings, stop: asyncio.Event) -> None:
    delay = FIRST_S
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=delay)
            return
        except TimeoutError:
            pass
        delay = INTERVAL_S
        try:
            out = await asyncio.to_thread(tick, pool, settings)
            if out.get("fired") or out.get("briefings"):
                log.info("alert timer: %s", out)
        except Exception:  # the timer must survive a database outage
            log.exception("alert timer run failed")
