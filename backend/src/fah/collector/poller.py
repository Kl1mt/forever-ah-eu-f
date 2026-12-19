"""Poll the six streams (spec 01 section 2) and hand new snapshots to the pipeline."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import orjson
import psycopg
from psycopg.types.json import Jsonb

from fah.alerts.rules import STALE_MINUTES, stale_streams
from fah.blizzard.client import ApiResponse
from fah.collector import archive
from fah.db.jobs import job
from fah.pipeline import run
from fah.pipeline.normalize import KINDS, Kind

log = logging.getLogger(__name__)

NAMESPACE = "dynamic-forever"
STALE_AFTER = timedelta(minutes=STALE_MINUTES)  # one limit for the alert and the health
PAUSED = "paused"  # `run.SnapshotResult.status` of a snapshot that waits for a replay
WAITING = "waiting"  # ... of the next archived snapshot when this poll's share is done

# Poll timing (spec 01 section 2). Blizzard rebuilds each house once an hour (FACTS.md,
# D4), so the next snapshot of a stream is expected one hour after its newest one. From
# FAST_LEAD before that until FAST_TAIL after it the worker polls every FAST_INTERVAL;
# otherwise every SLOW_INTERVAL, which also catches a snapshot published off schedule.
SLOW_INTERVAL = timedelta(seconds=180)
FAST_INTERVAL = timedelta(seconds=20)
FAST_LEAD = timedelta(seconds=60)
FAST_TAIL = timedelta(minutes=10)
SNAPSHOT_PERIOD = timedelta(hours=1)

# A snapshot can be fetched 2 to 25 s after its `Last-Modified` (FACTS.md, D4), so that
# time is never ahead of a right clock. Five minutes allow for a clock that is off (an
# unsynchronized one drifts seconds a day) and cost nothing: a time that far ahead still
# lies in the same hour slot and before the stream's next snapshot. Beyond it the
# header is taken as wrong and the response refused (P15, finding A-9): stored, it
# would be sent as `If-Modified-Since` and hide every snapshot until the clock reached it.
CLOCK_TOLERANCE = timedelta(minutes=5)

# Archived snapshots a stream's recovery processes per poll; the rest waits for the next
# polls (P15). A snapshot takes about 10 s on the big houses, so with all six streams
# behind a cycle takes about 3 minutes, the slow poll interval: no stream is fetched
# later than in a quiet hour, however long the backlog (after a restore, up to 14 days).
RECOVER_PER_POLL = 3


class Client(Protocol):
    def get(
        self, path: str, namespace: str, *, if_modified_since: datetime | None = None
    ) -> ApiResponse: ...


def stream_path(ruleset_id: int, house: int, kind: Kind) -> str:
    base = f"/data/wow/ruleset/{ruleset_id}/auctions/{house}"
    return base + "/commodities" if kind == "commodities" else base


def streams(houses: tuple[int, ...]) -> list[tuple[int, Kind]]:
    return [(h, k) for h in houses for k in KINDS]


def last_known_ts(conn: psycopg.Connection, root: Path, house: int, kind: Kind) -> datetime | None:
    """The stream's newest snapshot time we already hold: processed, or archived (a
    body that drifted, or one waiting for recovery). Sent as `If-Modified-Since`."""
    last = run.last_processed(conn, house, kind)
    raws = archive.list_snapshots(root, "json", house, kind, after=last[0] if last else None)
    if raws:
        return raws[-1].ts
    return last[0] if last else None


@dataclass
class PollOutcome:
    house: int
    kind: str
    status: str  # not_modified | unchanged | processed | drift | error | ...
    ts: datetime | None = None
    error: str | None = None
    results: list[run.SnapshotResult] = field(default_factory=list)

    def as_detail(self) -> dict[str, Any]:
        return {
            "stream": f"{self.house}/{self.kind}",
            "status": self.status,
            "ts": self.ts.isoformat() if self.ts else None,
            "error": self.error,
        }


def _process_logged(
    conn: psycopg.Connection, fn: Callable[[], run.SnapshotResult]
) -> run.SnapshotResult:
    with job(conn, "pipeline") as jr:
        result = fn()
        jr.detail = result.as_detail()
        if result.status == "drift":
            jr.status = "failed"
    log.info(
        "pipeline %s/%s %s: %s, %d rows, %d skus, %.1f s",
        result.house, result.kind, result.ts.isoformat(), result.status, result.n_rows,
        result.n_skus, sum(result.timings.values()),
    )  # fmt: skip
    return result


def _recover(
    conn: psycopg.Connection, root: Path, house: int, kind: Kind, out: PollOutcome
) -> str | None:
    """Process the stream's archived backlog: a crash between archive and commit left
    files the database does not have. Returns None when the backlog is done, else why
    it is not: `PAUSED` (a replay holds the stream), `WAITING` (`RECOVER_PER_POLL`
    snapshots were processed and more are left) or the error of a failed recovery."""
    try:
        backlog = run.recover(
            conn,
            root,
            house,
            kind,
            limit=RECOVER_PER_POLL,
            logged=lambda step: _process_logged(conn, step),
        )
        for res in backlog:
            if res.status == WAITING:
                log.info(
                    "%s/%s: the backlog from %s on waits for the next poll", house, kind, res.ts
                )
                return WAITING
            out.results.append(res)
            log.info("recovered %s/%s %s: %s", house, kind, res.ts, res.status)
    except Exception as exc:
        log.exception("recovery of %s/%s failed", house, kind)
        return f"recovery failed: {type(exc).__name__}: {exc}"[:500]
    if out.results and out.results[-1].status == PAUSED:
        return PAUSED
    return None


def _archive_only(root: Path, house: int, kind: Kind, ts: datetime, body: bytes) -> None:
    """Keep a new body for the next poll's recovery without processing it. As in
    `run.ingest`, a body that is not JSON is not archived, so it is fetched again."""
    try:
        orjson.loads(body)
    except orjson.JSONDecodeError as exc:
        raise run.UnreadableBodyError(f"body is not valid JSON ({len(body)} bytes): {exc}") from exc
    archive.write_raw_json(root, house, kind, ts, body)


def poll_stream(
    conn: psycopg.Connection,
    client: Client,
    root: Path,
    *,
    ruleset_id: int,
    house: int,
    kind: Kind,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PollOutcome:
    """The archived backlog first, then the fetch. A backlog that is not done (a
    failing recovery, a replay holding the stream, or more snapshots than one poll
    takes) does not stop the fetch, since Blizzard serves a snapshot for an hour only,
    but the new body is then only archived: snapshots are processed in time order, and
    recovery never goes back to one older than the newest processed (the replay may
    end during the GET)."""
    out = PollOutcome(house=house, kind=kind, status="not_modified")
    backlog = _recover(conn, root, house, kind, out)
    _fetch(
        conn, client, root, out,
        ruleset_id=ruleset_id, house=house, kind=kind, now=now, archive_only=backlog is not None,
    )  # fmt: skip
    if backlog not in (None, PAUSED, WAITING):
        out.error = backlog if out.error is None else f"{backlog}; then {out.error}"
        out.status = "error"
    return out


def _fetch(
    conn: psycopg.Connection,
    client: Client,
    root: Path,
    out: PollOutcome,
    *,
    ruleset_id: int,
    house: int,
    kind: Kind,
    now: Callable[[], datetime],
    archive_only: bool,
) -> None:
    try:
        known = last_known_ts(conn, root, house, kind)
        resp = client.get(stream_path(ruleset_id, house, kind), NAMESPACE, if_modified_since=known)
        fetched_at = now()
        if resp.status == 304:
            return
        if resp.status != 200:
            out.status, out.error = "error", f"HTTP {resp.status}"
            return
        ts = resp.last_modified
        if ts is None:
            out.status, out.error = "error", "200 without Last-Modified"
            return
        if ts > fetched_at + CLOCK_TOLERANCE:
            out.status = "error"
            out.error = (
                f"Last-Modified {ts.isoformat()} is in the future"
                f" (fetched at {fetched_at.isoformat(timespec='seconds')})"
            )
            return
        out.ts = ts
        if known is not None and ts <= known:
            out.status = "unchanged"
            return
        body = resp.body
        if archive_only:
            _archive_only(root, house, kind, ts, body)
            out.status = PAUSED  # it waits in the archive
            return
        res = _process_logged(
            conn,
            lambda: run.ingest(
                conn, root, house=house, kind=kind, ts=ts, body=body, fetched_at=fetched_at
            ),
        )
        out.results.append(res)
        out.status = res.status
        out.error = res.error
    except Exception as exc:
        log.exception("poll of %s/%s failed", house, kind)
        out.status, out.error = "error", f"{type(exc).__name__}: {exc}"[:500]


@dataclass(frozen=True)
class StaleState:
    stale: bool  # any stream of the configured houses is stale
    # each stale stream "house:kind" -> the age in minutes of its newest processed
    # snapshot, None when it has none
    streams: Mapping[str, float | None]
    newest_ts: datetime | None  # the newest processed snapshot of those streams


def newest_processed(
    conn: psycopg.Connection, houses: tuple[int, ...]
) -> dict[str, datetime | None]:
    """ "house:kind" -> time of the newest processed snapshot, for every stream of the
    configured houses (None: the stream has none)."""
    newest: dict[str, datetime | None] = {f"{h}:{k}": None for h, k in streams(houses)}
    for h, k, ts in conn.execute(
        "SELECT house_id, kind, max(ts) FROM snapshot WHERE house_id = ANY(%s)"
        " AND processed_at IS NOT NULL GROUP BY house_id, kind",
        (list(houses),),
    ):
        newest[f"{h}:{k}"] = ts
    return newest


def collector_stale(
    conn: psycopg.Connection, houses: tuple[int, ...], now: datetime | None = None
) -> StaleState:
    """`collector_stale` (spec 01 section 2): a stream of a configured house is stale
    when its newest processed snapshot is 100 minutes old or older, or when it has none.
    The collector is stale while any stream is. The same rule as the built-in alert
    (`rules.stale_streams`): a snapshot that was fetched but not processed, or one of a
    house that is not configured, makes nothing fresh."""
    newest = newest_processed(conn, houses)
    stale = stale_streams(newest, now or datetime.now(UTC))
    ages = {k: None if v is None else round(v, 1) for k, v in stale.items()}
    return StaleState(bool(stale), ages, max((t for t in newest.values() if t), default=None))


def next_poll_at(started: datetime, newest: Sequence[datetime | None]) -> datetime:
    """When the next poll cycle should start, given when this one started and the
    newest snapshot time of each stream (None: no snapshot yet)."""
    at = started + SLOW_INTERVAL
    for ts in newest:
        if ts is None:
            continue
        expected = ts + SNAPSHOT_PERIOD
        fast = max(started + FAST_INTERVAL, expected - FAST_LEAD)
        if fast <= expected + FAST_TAIL:
            at = min(at, fast)
    return at


def newest_snapshots(conn: psycopg.Connection, houses: tuple[int, ...]) -> list[datetime | None]:
    """Newest stored snapshot time of every stream, in `streams(houses)` order."""
    rows = conn.execute(
        "SELECT house_id, kind, max(ts) FROM snapshot WHERE house_id = ANY(%s)"
        " GROUP BY house_id, kind",
        (list(houses),),
    ).fetchall()
    found = {(h, k): ts for h, k, ts in rows}
    return [found.get(s) for s in streams(houses)]


def poll_all(
    conn: psycopg.Connection,
    client: Client,
    *,
    root: Path,
    ruleset_id: int,
    houses: tuple[int, ...],
    should_stop: Callable[[], bool] = lambda: False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> list[PollOutcome]:
    """One poll cycle over every stream, logged as a `poll` job. Stops between
    streams when `should_stop()` turns true (a snapshot in progress is finished).
    `now` is the clock a response's `Last-Modified` is held against."""
    outcomes: list[PollOutcome] = []
    with job(conn, "poll") as jr:
        for house, kind in streams(houses):
            if should_stop():
                break
            outcomes.append(
                poll_stream(
                    conn, client, root, ruleset_id=ruleset_id, house=house, kind=kind, now=now
                )
            )
        stale = collector_stale(conn, houses)
        jr.detail = {
            "streams": [o.as_detail() for o in outcomes],
            "stale": stale.stale,
            "stale_streams": sorted(stale.streams),
        }
        if any(o.status in ("error", "drift") for o in outcomes):
            jr.status = "failed"
    conn.execute(
        "INSERT INTO setting (key, value, updated_at) VALUES ('collector', %s, now())"
        " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
        (
            Jsonb(
                {
                    "last_poll_at": datetime.now(UTC).isoformat(),
                    "stale": stale.stale,
                    "stale_streams": sorted(stale.streams),
                    "newest_ts": stale.newest_ts.isoformat() if stale.newest_ts else None,
                    "streams": [o.as_detail() for o in outcomes],
                }
            ),
        ),
    )
    return outcomes
