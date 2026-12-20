"""P15 session 3: what sessions 1 and 2 left open in the collector, the worker, the
pipeline and the statistics job. Each test failed before its fix."""

from __future__ import annotations

import argparse
import math
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import polars as pl
import psycopg
import pytest

from fah import cli, worker
from fah.analytics import forecast as fc
from fah.analytics import rollup, stats_job
from fah.analytics import seasonality as seas
from fah.analytics.series import realm_bins, slot_of
from fah.blizzard.client import RESPONSE_DEADLINE_SECONDS, BlizzardClient, BlizzardError
from fah.collector import archive, poller
from fah.config import Secret, Settings
from fah.db.migrate import migrate
from fah.metadata import job as metadata
from tests.synth_house import SkuSpec, seed
from tests.test_review_p15_collector import (  # noqa: F401 - `cycle`, `root`, `url`: fixtures
    BODIES,
    HOUR,
    TS,
    Blizzard,
    _archived,
    _auction_rows,
    _cycle,
    cycle,
    root,
    url,
)

REAL_RUN_STATS = stats_job.run_stats  # the `cycle` fixture replaces it with a recorder
MONDAY = datetime(2026, 12, 21, 4, 3, tzinfo=UTC)  # 05:03 realm time: the full recompute

# ---------------------------------------------------------------- the heartbeat


@pytest.mark.db
def test_heartbeat_is_written_during_the_monday_recompute(
    cycle: tuple[worker.Worker, list[str]],  # noqa: F811
    url: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The worker wrote its heartbeat at the start and the end of a cycle only. The
    Monday recompute of the residuals (12 minutes on the VPS with two days of history,
    more with every day) ran without one, and the container's health check (a
    heartbeat of the last 10 minutes) reported a working worker as unhealthy."""
    w, _calls = cycle
    with psycopg.connect(url, autocommit=True) as db:
        seed(db, MONDAY, 41 * 24, [SkuSpec(i, 40, 2_000_000, sold_per_hour=2) for i in (1, 2, 3)])
        rollup.rollup_range(db, (MONDAY - timedelta(days=42)).date(), MONDAY.date(), pad_days=1)
    beats: list[str] = []
    real_walk = fc.walk_forward

    def walk(*args: Any, **kw: Any) -> Any:  # once per chunk of the recompute
        beats.append(worker.heartbeat_path(w.settings).read_text())
        return real_walk(*args, **kw)

    monkeypatch.setattr(stats_job, "CHUNK", 1)
    monkeypatch.setattr(fc, "walk_forward", walk)
    monkeypatch.setattr(stats_job, "run_stats", REAL_RUN_STATS)
    assert w.run(once=True) == 0
    assert len(beats) == 3  # three skus, three chunks
    assert len(set(beats)) == 3  # and a heartbeat of its own before each


# ---------------------------------------------------------------- A-3, the rest


def _drifts(url: str) -> list[tuple[Any, ...]]:  # noqa: F811 - not the fixture
    with psycopg.connect(url) as c:
        return c.execute(
            "SELECT house_id, result->>'kind', result->>'ts', result->>'error' FROM diagnostic"
            " WHERE name = 'schema_drift' ORDER BY diagnostic_id"
        ).fetchall()


@pytest.mark.db
def test_a3_undecodable_raw_body_is_skipped_as_drift(url: str, root: Path) -> None:  # noqa: F811
    """An archived body whose `.zst` cannot be decoded made recovery raise on every
    poll: the stream stayed in error and its new snapshots were archived, never
    processed. It is one lost snapshot: recorded once as drift, then skipped."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    bad = archive.snapshot_path(root, "json", 111, "auctions", t1)
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(b"not a zstd frame" * 10)

    client.ts = t2
    assert _cycle(url, client, root) == ["processed", "processed"]
    # the next snapshot follows the last processed one (a gap of 2 h still has flows)
    assert _auction_rows(url) == [(TS, None, False), (t2, TS, True)]
    drift = _drifts(url)
    assert [d[:3] for d in drift] == [(111, "auctions", t1.isoformat())]
    assert "cannot be decoded" in drift[0][3]
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    assert len(_drifts(url)) == 1  # recorded once, not on every poll


@pytest.mark.db
def test_a3_damaged_normalized_file_falls_back_to_the_raw_body(url: str, root: Path) -> None:  # noqa: F811
    """A normalized file that cannot be read made recovery raise on every poll although
    the raw body lay next to it: the operator had to delete the file by hand. Recovery
    now normalizes the raw body again, which also rewrites the file."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    archive.write_raw_json(root, 111, "auctions", t1, BODIES["auctions"])
    norm = archive.snapshot_path(root, "norm", 111, "auctions", t1)
    norm.parent.mkdir(parents=True, exist_ok=True)
    norm.write_bytes(b"not a parquet file")

    client.ts = t2
    assert _cycle(url, client, root) == ["processed", "processed"]
    assert _auction_rows(url) == [(TS, None, False), (t1, TS, True), (t2, t1, True)]
    assert archive.read_norm(norm).height > 0  # the file is whole again
    assert _drifts(url) == []


# ---------------------------------------------------------------- A-9


@pytest.mark.db
def test_a9_last_modified_in_the_future_is_refused(url: str, root: Path) -> None:  # noqa: F811
    """A `Last-Modified` hours ahead was stored as the snapshot's time. It was then sent
    as `If-Modified-Since`, so the stream answered 304 or "unchanged" until the clock
    reached it: every real snapshot of those hours was ignored."""
    client = Blizzard(TS)
    clock = [TS + timedelta(seconds=30)]

    def poll() -> poller.PollOutcome:
        with psycopg.connect(url, autocommit=True) as conn:
            return poller.poll_stream(
                conn, client, root, ruleset_id=2, house=111, kind="auctions", now=lambda: clock[0]
            )

    assert poll().status == "processed"
    clock[0] += HOUR
    client.ts = TS + 5 * HOUR  # one bad header
    out = poll()
    assert (out.status, out.ts) == ("error", None)
    assert out.error is not None and "in the future" in out.error
    assert _archived(root) == [TS]  # nothing kept under a time that never was
    assert _auction_rows(url) == [(TS, None, False)]

    client.ts = TS + HOUR  # the header is right again: the stream is not stalled
    assert poll().status == "processed"
    assert _auction_rows(url) == [(TS, None, False), (TS + HOUR, TS, True)]

    # clocks differ a little: a time up to the tolerance ahead of ours is taken
    clock[0] += HOUR
    client.ts = clock[0] + poller.CLOCK_TOLERANCE
    assert poll().status == "processed"
    client.ts = clock[0] + poller.CLOCK_TOLERANCE + timedelta(seconds=1)
    assert poll().status == "error"


@pytest.mark.db
def test_a9_poll_all_takes_the_clock(url: str, root: Path) -> None:  # noqa: F811
    """`poll_all` read the wall clock only, so the guard could not be tested (or a drill
    run) with snapshot times of another day."""
    client = Blizzard(TS + 400 * 24 * HOUR)  # far ahead of the wall clock
    with psycopg.connect(url, autocommit=True) as conn:
        out = poller.poll_all(conn, client, root=root, ruleset_id=2, houses=(111,))
        assert [o.status for o in out] == ["error", "error"]
        out = poller.poll_all(
            conn, client, root=root, ruleset_id=2, houses=(111,), now=lambda: client.ts
        )
        assert [o.status for o in out] == ["processed", "processed"]


# ---------------------------------------------------------------- the recovery backlog


@pytest.mark.db
def test_recovery_backlog_is_worked_off_a_few_snapshots_a_cycle(url: str, root: Path) -> None:  # noqa: F811
    """Recovery went through a stream's whole archived backlog before the next stream
    was fetched. After a restore (up to 14 days of archive a stream, about 10 s a
    snapshot on the big houses) the last stream was first fetched hours later, and its
    snapshots of those hours were gone."""
    n = poller.RECOVER_PER_POLL
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    times = [TS + i * HOUR for i in range(2 * n + 3)]  # TS, then 2n+1 archived, then a new one
    for ts in times[1:-1]:
        archive.write_raw_json(root, 111, "auctions", ts, BODIES["auctions"])
    new = client.ts = times[-1]

    def done() -> list[datetime]:
        return [r[0] for r in _auction_rows(url)]

    # the first n of the backlog; the other stream is fetched and processed in the same
    # cycle, and the new auctions body is kept for its turn
    assert _cycle(url, client, root) == ["paused", "processed"]
    assert done() == times[: n + 1]
    assert _archived(root)[-1] == new
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    assert done() == times[: 2 * n + 1]
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    assert done() == times  # the rest, the new one last
    rows = _auction_rows(url)
    assert [r[1] for r in rows] == [None, *times[:-1]]  # each follows the one before it
    assert all(r[2] for r in rows[1:])  # so every transition has its flows


# ---------------------------------------------------------------- recovered snapshots in job_run


@pytest.mark.db
def test_recovered_snapshot_writes_a_pipeline_row(url: str, root: Path) -> None:  # noqa: F811
    """Only a body processed straight from the fetch was logged as a `pipeline` job. A
    snapshot processed from the archive (after a crash, a replay, a backlog) left no
    row: no timings, no counters, and a drift found there was no failed job."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    archive.write_raw_json(root, 111, "auctions", t1, BODIES["auctions"])
    bad = archive.snapshot_path(root, "json", 111, "auctions", t2)
    bad.write_bytes(b"not a zstd frame" * 10)
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    with psycopg.connect(url) as c:
        rows = c.execute(
            "SELECT detail->>'ts', detail->>'status', status, detail->'timings' ? 'store'"
            " FROM job_run WHERE job = 'pipeline' AND detail->>'kind' = 'auctions'"
            " ORDER BY job_run_id"
        ).fetchall()
    assert rows == [
        (TS.isoformat(), "processed", "ok", True),
        (t1.isoformat(), "processed", "ok", True),
        (t2.isoformat(), "drift", "failed", False),
    ]


# ---------------------------------------------------------------- a deadline for a response


def test_trickling_response_is_cut_off() -> None:
    """The read timeout (120 s) is the longest silence between two pieces of a body, not
    a limit for the body: a server that sent a few bytes every 100 s held the request,
    and with it the poll cycle and every other stream, for as long as it liked."""
    clock = [0.0]

    def body() -> Any:
        for _ in range(600):  # 60,000 s
            clock[0] += 100.0
            yield b" "
        yield b"{}"

    def handler(request: httpx.Request) -> httpx.Response:
        if "token" in str(request.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 86400})
        return httpx.Response(200, content=body())

    client = BlizzardClient(
        "id",
        Secret("not-a-secret"),
        transport=httpx.MockTransport(handler),
        clock=lambda: clock[0],
        sleep=lambda s: None,
    )
    with pytest.raises(BlizzardError, match="ReadTimeout after 4 tries"):
        client.get("/data/wow/ruleset/2/auctions/111", "dynamic-forever")
    # four tries, each cut off at the first piece after the deadline (its second, at 200 s)
    assert RESPONSE_DEADLINE_SECONDS == 120.0
    assert clock[0] == 4 * 200.0


# ---------------------------------------------------------------- A-28


def _hold_metadata_lock(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_lock(%s, 0)", (metadata.METADATA_LOCK,))


def _release_metadata_lock(conn: psycopg.Connection) -> None:
    """Give the lock back before the connection is closed. PostgreSQL frees the locks
    of a closed session a moment after the close returns, so a try from another
    connection right after it could still find the lock held (the test below failed
    now and then on a busy machine, P15 session 4)."""
    row = conn.execute("SELECT pg_advisory_unlock(%s, 0)", (metadata.METADATA_LOCK,)).fetchone()
    assert row == (True,)


@pytest.mark.db
def test_a28_worker_skips_its_metadata_run_while_a_command_holds_the_lock(
    url: str,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`fah items backfill` run by hand and the worker's own metadata run worked on the
    same queue at once: the same items fetched twice, the same rows written by both."""
    settings = Settings(database_url=Secret(url), data_dir=tmp_path, houses=(111,))
    ran: list[str] = []

    def run(*a: Any, **kw: Any) -> dict[str, int]:
        ran.append("run")
        return {}

    monkeypatch.setattr(metadata, "run", run)
    caps = worker.HourlyCaps()
    deadline = datetime.now(UTC) + timedelta(minutes=10)
    with (
        psycopg.connect(url, autocommit=True) as command,
        psycopg.connect(url, autocommit=True) as conn,
    ):
        _hold_metadata_lock(command)
        worker.run_metadata(conn, None, None, None, settings, caps, deadline, lambda: False)  # type: ignore[arg-type]
        assert ran == []  # skipped, and not a job that ran
        assert conn.execute("SELECT count(*) FROM job_run WHERE job = 'metadata'").fetchone() == (
            0,
        )
        _release_metadata_lock(command)  # the command is done:
        command.close()  # the next cycle's run is the worker's again
        worker.run_metadata(conn, None, None, None, settings, caps, deadline, lambda: False)  # type: ignore[arg-type]
        assert ran == ["run"]


@pytest.mark.db
def test_a28_items_command_waits_for_the_running_metadata_run(
    url: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The other way round: the command started while the worker's run was at work."""
    ran = threading.Event()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(metadata, "run_suffixes", lambda *a, **kw: None)
    monkeypatch.setattr(metadata, "run_tooltips", lambda *a, **kw: ran.set())
    with psycopg.connect(url, autocommit=True) as worker_conn:
        _hold_metadata_lock(worker_conn)
        command = threading.Thread(
            target=cli._cmd_items_tooltips, args=(argparse.Namespace(max_wowhead=10),)
        )
        command.start()
        assert not ran.wait(1.5)  # it waits for the lock
        assert "waiting" in capsys.readouterr().out  # and says so
    command.join(10)  # the worker's run ended (its connection closed)
    assert ran.is_set() and not command.is_alive()


# ---------------------------------------------------------------- E-6


@pytest.mark.db
def test_e6_stored_price_of_zero_is_no_price(db: psycopg.Connection, tmp_path: Path) -> None:
    """A price of 0 is no price since P15 (finding A-13), but rows stored before could
    hold one. Its logarithm is -inf: z = -inf without a flag, -inf residuals for 28
    days and, with enough of them, a NaN quantile that made `forecast.band` raise and
    failed the statistics of the whole house."""
    migrate(db)
    seed(db, MONDAY, 41 * 24, [SkuSpec(i, 40, 2_000_000, sold_per_hour=2) for i in (1, 2, 3)])
    rollup.rollup_range(db, (MONDAY - timedelta(days=42)).date(), MONDAY.date(), pad_days=1)
    # sku 1: the newest hour and every fifth before it; sku 2: the median of four days
    db.execute(
        "UPDATE sku_hour SET mkt_price = 0 WHERE sku_id = 1"
        " AND (extract(epoch FROM %s - ts) / 3600)::int %% 5 = 0",
        (MONDAY,),
    )
    db.execute(
        "UPDATE sku_day SET median_mkt = 0 WHERE sku_id = 2 AND day >= %s",
        ((MONDAY - timedelta(days=4)).date(),),
    )
    detail = stats_job.run_house(db, 111, tmp_path)  # Monday: the full recompute too
    assert detail["skus"] == 3
    rows = db.execute(
        "SELECT sku_id, fv, vol, z, slope_7d, slope_14d, flags->'insufficient'"
        " FROM sku_stats ORDER BY sku_id"
    ).fetchall()
    assert [r[0] for r in rows] == [1, 2, 3]
    for r in (rows[0], rows[2]):  # sku 1 from its real prices, sku 3 untouched
        assert all(v is not None and math.isfinite(v) for v in r[1:6]), r
        assert abs(r[3]) < 5 and not {"fv", "vol", "z"} & set(r[6])
    # sku 2 has three days with a median left in the week: no fair value, and it says so
    assert rows[1][1] is None and rows[1][3] is None
    assert {"fv", "z"} <= set(rows[1][6])
    cache = stats_job.load_cache(tmp_path, 111)
    assert cache.filter(pl.col("r").is_infinite() | pl.col("rn").is_infinite()).height == 0


# ---------------------------------------------------------------- E-7


@pytest.mark.db
@pytest.mark.parametrize(
    ("at", "due"),
    [
        # 2027-03-28: 02:00 CET becomes 03:00 CEST, so 05:00 realm time is 03:00 UTC
        (datetime(2027, 3, 28, 2, 59, tzinfo=UTC), False),  # 04:59 realm time
        (datetime(2027, 3, 28, 3, 0, tzinfo=UTC), True),  # 05:00 (the run waited for 06:00)
        # 2027-10-31: 03:00 CEST becomes 02:00 CET, so 05:00 realm time is 04:00 UTC
        (datetime(2027, 10, 31, 3, 30, tzinfo=UTC), False),  # 04:30 (the run came at 04:00)
        (datetime(2027, 10, 31, 4, 0, tzinfo=UTC), True),  # 05:00
        (datetime(2027, 6, 15, 2, 59, tzinfo=UTC), False),  # a summer day: 04:59
        (datetime(2027, 6, 15, 3, 0, tzinfo=UTC), True),
    ],
)
def test_e7_daily_run_is_due_at_five_realm_time_on_clock_change_days(
    db: psycopg.Connection, at: datetime, due: bool
) -> None:
    """The daily run was due 5 elapsed hours after the realm midnight: 06:00 realm time
    on the 23-hour day and 04:00 on the 25-hour day, where the spec says 05:00."""
    migrate(db)
    assert stats_job.daily_due(db, 111, at, "seasonal") is due


@pytest.mark.parametrize(
    ("last", "high"),
    [
        (datetime(2027, 4, 2, 22, tzinfo=UTC), (12, 13)),  # across 2027-03-28 (23 hours)
        (datetime(2027, 11, 5, 23, tzinfo=UTC), (13, 14)),  # across 2027-10-31 (25 hours)
    ],
)
def test_e7_sell_window_of_the_cycle_across_a_clock_change(
    last: datetime, high: tuple[int, int]
) -> None:
    """A daily cycle: buy window from 00:00, sell window from 12:00 realm time. The sell
    window was found 12 elapsed hours after the buy start: 13:00 on the 23-hour day,
    11:00 on the 25-hour day. With the price high in two of the window's three hours,
    that one cycle looked at one high hour instead of two and counted as a miss."""
    slots = np.arange(slot_of(last) - 10 * 24 + 1, slot_of(last) + 1)
    _how, hod, _day = realm_bins(slots)
    y = np.where(np.isin(hod, high), 1.0, 0.0)
    assert seas._consistency(y, hod, 0, 0, 12, 24, 0.5) == 1.0


# ---------------------------------------------------------------- E-8


@pytest.mark.db
def test_e8_volatility_of_a_sku_with_two_covered_days(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    """`vol` needs 48 hourly points on covered days of the last 7 (spec 06 section 1),
    not a fair value. The job loaded a sku's week of hours only when two covered days
    lay before today; with yesterday and today alone it saw 26 hours and stored NULL."""
    migrate(db)
    end = datetime(2026, 12, 20, 22, 3, tzinfo=UTC)  # Sunday 23:03 realm time
    seed(db, end, 20 * 24, [SkuSpec(1, 20, 2_000_000), SkuSpec(2, 2, 50_000, noise=0.0)])
    rollup.rollup_range(db, (end - timedelta(days=21)).date(), end.date(), pad_days=1)
    points = db.execute(
        "SELECT (ts AT TIME ZONE 'Europe/Paris')::date, count(*) FROM sku_hour"
        " WHERE sku_id = 2 GROUP BY 1 ORDER BY 1"
    ).fetchall()
    assert [n for _day, n in points] == [24, 24]  # yesterday and today, each covered
    stats_job.run_house(db, 111, tmp_path, seasonal=False, full="none")
    fv, vol, flags = db.execute(
        "SELECT fv, vol, flags->'insufficient' FROM sku_stats WHERE sku_id = 2"
    ).fetchone()  # type: ignore[misc]
    assert vol == 0.02  # a flat price: the floor
    assert fv is None and "fv" in flags and "vol" not in flags  # two days are no fair value
