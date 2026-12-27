"""Tests written in P15 session 4 for area K of the review ("the tests"): rules and
worked examples of the specs that no test pinned and that have no test file of their own.
Each names the spec sentence it holds. Nothing here needed a change of the code."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
import yaml
from psycopg.types.json import Jsonb

from fah import devdata, worker
from fah.alerts import timer as alert_timer
from fah.analytics import diagnostics, latest
from fah.blizzard import BlizzardClient
from fah.collector import maintenance, poller
from fah.config import Secret, Settings
from fah.db.migrate import migrate
from fah.metadata import job as metadata
from tests.test_drills import Blizzard, url  # noqa: F401 - the fake API and a migrated database

# -- spec 04 section 5: the gate ----------------------------------------------------------

GATE_NOW = datetime(2026, 12, 18, 12, 5, tzinfo=UTC)


@pytest.mark.db
@pytest.mark.parametrize(
    ("d1", "d2", "status"),
    [(5, 5, "pass"), (6, 0, "fail"), (0, 6, "fail")],
    ids=["both at 5%", "D1 at 6%", "D2 at 6%"],
)
def test_the_lifecycle_gate_fails_above_5_percent(
    db: psycopg.Connection, d1: int, d2: int, status: str
) -> None:
    """Spec 04 section 5: "If D1 anomalies exceed 5% or D2 exceeds 5% over three days of
    data, the assumptions are wrong". (P15, area B: no test of the fail path.) Three days
    of hourly snapshots of one stream; the counters of 100 first sightings and 100
    partial fills sit in one of them. D4 counts the gaps over 75 minutes."""
    migrate(db)
    for i in range(72):
        ts = GATE_NOW - timedelta(hours=i, minutes=2)
        gap = {1: 75, 2: 76}.get(i, 60)
        lc: dict[str, object] = {"mode": "flows"}
        if i == 0:
            lc |= {"d1_eligible": 100, "d1_anomalies": d1, "partial_fills": 100}
            lc |= {"d2_violations": d2}
        db.execute(
            "INSERT INTO snapshot (house_id, kind, ts, prev_ts, lifecycle)"
            " VALUES (111, 'commodities', %s, %s, %s)",
            (ts, ts - timedelta(minutes=gap), Jsonb(lc)),
        )
    rep = diagnostics.report(db, now=GATE_NOW)
    gate = rep["gate"]
    assert (gate["status"], gate["threshold"], gate["enough_data"]) == (status, 0.05, True)
    assert (gate["d1_anomaly_share"], gate["d2_violation_share"]) == (d1 / 100, d2 / 100)
    d4 = rep["streams"]["111/commodities"]["D4"]
    assert (d4["transitions"], d4["over_75_min"], d4["max_gap_min"]) == (72, 1, 76.0)
    # the daily job stores the gate with its verdict, and the day's D1 and D2 per stream
    diagnostics.record_daily(db, now=GATE_NOW)
    rows: dict[str, bool] = dict(
        db.execute(
            "SELECT name, ok FROM diagnostic WHERE name IN ('lifecycle_gate', 'D1', 'D2')"
        ).fetchall()
    )
    assert rows == {"lifecycle_gate": status == "pass", "D1": d1 <= 5, "D2": d2 <= 5}


# -- spec 10 section 2: the worker's cycle and its daily slot -----------------------------


@pytest.mark.db
def test_one_worker_cycle_with_the_real_steps(
    url: str,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """P15, area A: `Worker.run` was tested with every step replaced by a recorder, which
    accepts any arguments. Here the loop runs once with its real steps; only what needs
    the network is replaced (the Blizzard client by the drills' fake, the vendor list,
    the recipe refresh, the metadata run). Both streams are processed and every job of
    the cycle ends `ok`, in the order of spec 10 section 2."""
    settings = Settings(
        blizzard_client_id="id",
        blizzard_client_secret=Secret("not-a-secret"),
        database_url=Secret(url),
        data_dir=tmp_path,
        houses=(111,),
    )
    fake = Blizzard(datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5))
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    monkeypatch.setattr(
        BlizzardClient,
        "from_settings",
        classmethod(lambda cls, s, **kw: contextlib.nullcontext(fake)),
    )
    monkeypatch.setattr(worker.Worker, "_load_vendors", lambda self, client: None)
    monkeypatch.setattr(worker.Worker, "_refresh_recipes", lambda self, conn, client: None)
    monkeypatch.setattr(worker, "run_metadata", lambda *a, **kw: None)
    with caplog.at_level(logging.WARNING):
        assert worker.Worker(settings).run(once=True) == 0
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []
    with psycopg.connect(url) as c:
        streams = c.execute(
            "SELECT kind, n_rows, flows_done FROM snapshot ORDER BY kind"
        ).fetchall()
        runs = c.execute("SELECT job, status FROM job_run ORDER BY job_run_id").fetchall()
    assert streams == [("auctions", 300, False), ("commodities", 300, False)]
    # the pipeline for each new snapshot, the hourly jobs after it, then the daily ones
    # (due on a new database); no crafting row: no recipe is loaded
    assert runs == [
        ("poll", "ok"),
        ("pipeline", "ok"),
        ("pipeline", "ok"),
        ("rates", "ok"),
        ("rollup", "ok"),
        ("stats", "ok"),
        ("model_quality", "ok"),
        ("opportunities", "ok"),
        ("alerts", "ok"),
        ("maintenance", "ok"),
        ("backup", "ok"),
    ]
    assert worker.heartbeat_path(settings).exists()


PARIS_5 = [  # now (UTC), the slot (UTC)
    # winter: 05:00 in Paris is 04:00 UTC
    ((2026, 12, 16, 4, 30), (2026, 12, 16, 4, 0)),
    ((2026, 12, 16, 4, 0), (2026, 12, 16, 4, 0)),
    ((2026, 12, 16, 3, 59), (2026, 12, 15, 4, 0)),
    # summer: 03:00 UTC
    ((2027, 6, 1, 3, 0), (2027, 6, 1, 3, 0)),
    ((2027, 6, 1, 2, 59), (2027, 5, 31, 3, 0)),
    # 2026-10-25, clocks go back at 01:00 UTC: 05:00 is 04:00 UTC, 25 hours after the 24th's
    ((2026, 10, 25, 3, 30), (2026, 10, 24, 3, 0)),
    ((2026, 10, 25, 4, 0), (2026, 10, 25, 4, 0)),
    # 2027-03-28, clocks go forward at 01:00 UTC: 05:00 is 03:00 UTC, 23 hours after the 27th's
    ((2027, 3, 28, 2, 59), (2027, 3, 27, 4, 0)),
    ((2027, 3, 28, 3, 0), (2027, 3, 28, 3, 0)),
]


@pytest.mark.parametrize(("now", "slot"), PARIS_5)
def test_daily_slot_is_five_on_the_realm_clock(
    now: tuple[int, int, int, int, int], slot: tuple[int, int, int, int, int]
) -> None:
    """Spec 10 section 2: "run daily jobs at 05:00 realm time". (P15, area A: no test of
    `daily_slot` on a clock-change day.) The slot is the most recent 05:00 in
    Europe/Paris at or before `now`, also on the two days a year with 25 or 23 hours."""
    got = maintenance.daily_slot(datetime(*now, tzinfo=UTC))
    assert got == datetime(*slot, tzinfo=UTC)
    assert got.astimezone(maintenance.REALM_TZ).hour == 5


# -- spec 01: limits whose tests read the constant they test ------------------------------


def test_metadata_takes_nothing_new_from_30_s_before_the_poll() -> None:
    """Spec 01 section 5: the worker's metadata job "takes no new item, bonus key,
    tooltip or icon from 30 s before the poll". (The suite passed with 5 s.) 25 s
    before the poll nothing is asked, not even the budget; 35 s before it the job gets
    the time up to 30 s before the poll."""
    seen: list[datetime] = []

    class Caps(worker.HourlyCaps):
        def budget(self, now: datetime, deadline: datetime) -> metadata.Budget:
            seen.append(deadline)
            return metadata.Budget(blizzard=0, wowhead=0, deadline=deadline)  # spent

    def go(seconds: int) -> datetime:
        poll = datetime.now(UTC) + timedelta(seconds=seconds)
        worker.run_metadata(None, None, None, None, Settings(), Caps(), poll, lambda: False)  # type: ignore[arg-type]
        return poll

    go(25)
    assert seen == []
    poll = go(35)
    assert seen == [poll - timedelta(seconds=30)]


def test_poller_limits_have_the_values_of_spec_01() -> None:
    """Spec 01 section 2: "at most 3 snapshots a poll" (step 0) and "a `Last-Modified`
    more than 5 minutes ahead of the worker's clock" (step 3). The tests of the two
    rules (`test_review_p15_opsa.py`, the backlog and A-9) read these constants, so
    they hold for any value; the suite passed with 2 and 4 snapshots and with 1 and 50
    minutes. With this the rules are tested at the spec's values."""
    assert poller.RECOVER_PER_POLL == 3
    assert poller.CLOCK_TOLERANCE.total_seconds() == 5 * 60


# -- spec 02 -----------------------------------------------------------------------------


@pytest.mark.db
@pytest.mark.parametrize(
    ("now", "pieces"),
    [
        # Saturday: eight days reach Sunday the 10th, inside the piece of Monday the 4th
        (datetime(2027, 1, 2, 12, tzinfo=UTC), ["20270101", "20270104"]),
        # Sunday: eight days reach Monday the 11th, the next piece
        (datetime(2027, 1, 3, 12, tzinfo=UTC), ["20270101", "20270104", "20270111"]),
    ],
)
def test_maintenance_makes_the_pieces_of_the_coming_eight_days(
    db: psycopg.Connection, now: datetime, pieces: list[str]
) -> None:
    """Spec 02 section 2: "The daily maintenance job creates the partitions of the
    coming eight days", week pieces from a UTC Monday to the next, clipped to the month.
    (The test of the job runs in December 2026, where one monthly partition holds any
    number of days; the suite passed with 1 day and with 15.)"""
    migrate(db)
    made = maintenance.ensure_partitions(db, now)
    assert list(dict.fromkeys(made)) == [f"sku_hour_{p}" for p in pieces]
    for p in pieces:
        assert db.execute("SELECT to_regclass(%s)", (f"sku_hour_{p}",)).fetchone() != (None,)


@pytest.mark.db
def test_comparison_prices_come_from_the_nearest_row_within_90_minutes(
    db: psycopg.Connection,
) -> None:
    """Spec 02 section 2: "`mkt_24h_ago` / `mkt_7d_ago` are the `mkt_price` of the sku's
    `sku_hour` row nearest to `ts - 24 h` / `ts - 7 d` among rows with a market price
    within 90 minutes of that time (earlier row on a tie), NULL otherwise." (The test
    of `sku_latest` has a row exactly 24 hours back and one 2 hours off; the suite
    passed with 60 and with 119 minutes and with the later row on a tie.)"""
    migrate(db)
    ts = datetime(2026, 12, 18, 12, 3, tzinfo=UTC)
    day, week = ts - timedelta(hours=24), ts - timedelta(days=7)

    def minutes(n: int) -> timedelta:
        return timedelta(minutes=n)

    # per sku: the older rows (time, market price), and the two prices expected
    cases: list[tuple[list[tuple[datetime, int | None]], int | None, int | None]] = [
        ([(day - minutes(90), 100), (week + minutes(90), 111)], 100, 111),
        ([(day - minutes(91), 200), (week + minutes(91), 211)], None, None),
        ([(day + minutes(90), 300), (week - minutes(90), 311)], 300, 311),
        ([(day + minutes(91), 400), (week - minutes(91), 411)], None, None),
        ([(day - minutes(30), 500), (day + minutes(30), 600)], 500, None),  # a tie
        ([(day - minutes(40), 700), (day + minutes(20), 800)], 800, None),  # the nearest
        ([(day, None), (day - minutes(60), 900)], 900, None),  # a row without a price
    ]
    times = sorted({t for rows, _, _ in cases for t, _ in rows} | {ts})
    db.execute("SELECT ensure_sku_hour_partitions(%s, %s)", (times[0], ts))
    snap = {}
    for t in times:
        row = db.execute(
            "INSERT INTO snapshot (house_id, kind, ts, processed_at, pipeline_version)"
            " VALUES (111, 'commodities', %s, %s, 4) RETURNING snapshot_id",
            (t, t),
        ).fetchone()
        assert row is not None
        snap[t] = row[0]
    expected = {}
    for n, (rows, d1, d7) in enumerate(cases):
        db.execute("INSERT INTO item (item_id) VALUES (%s)", (9000 + n,))
        sku = db.execute(
            "INSERT INTO sku (item_id, bonus_key) VALUES (%s, '') RETURNING sku_id", (9000 + n,)
        ).fetchone()
        assert sku is not None
        expected[sku[0]] = (d1, d7)
        for t, mkt in [*rows, (ts, 1000)]:
            db.execute(
                "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
                " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct)"
                " VALUES (111, %s, %s, %s, %s, %s, %s, 5, 1, 0, 5, 5, 5)",
                (sku[0], t, snap[t], mkt, mkt, mkt),
            )
    assert latest.refresh_stream(db, 111, "commodities") == len(cases)
    got = db.execute("SELECT sku_id, mkt_24h_ago, mkt_7d_ago FROM sku_latest").fetchall()
    assert {r[0]: (r[1], r[2]) for r in got} == expected


def test_the_database_runs_with_the_settings_of_spec_02() -> None:
    """Spec 02 section 7: "PostgreSQL settings for the 4 GB VPS: `shared_buffers=768MB`,
    `effective_cache_size=2GB`, `work_mem=32MB`, `maintenance_work_mem=256MB`,
    `max_connections=30`, `wal_compression=on`." (No test read the compose file for
    them.)"""
    repo = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((repo / "deploy" / "docker-compose.yml").read_text())
    command = compose["services"]["db"]["command"]
    assert command[0] == "postgres" and command[1::2] == ["-c"] * 6
    assert command[2::2] == [
        "shared_buffers=768MB",
        "effective_cache_size=2GB",
        "work_mem=32MB",
        "maintenance_work_mem=256MB",
        "max_connections=30",
        "wal_compression=on",
    ]


# -- spec 10 -----------------------------------------------------------------------------


def _compose(name: str = "docker-compose.yml") -> dict[str, Any]:
    repo = Path(__file__).resolve().parents[2]
    doc: dict[str, Any] = yaml.safe_load((repo / "deploy" / name).read_text())
    return doc


def test_the_services_are_as_spec_10_lists_them() -> None:
    """Spec 10 section 1: four services with memory limits of 1.5 GB (`db`, `worker`),
    400 MB (`api`) and 100 MB (`caddy`); "All services `restart: unless-stopped`, with
    health checks, and log rotation (`max-size: 10m`, `max-file: 3`)"; the worker's
    health check wants a heartbeat of the last 10 minutes; "any published port binds to
    `127.0.0.1` or the Tailscale address, never `0.0.0.0`. PostgreSQL is not
    published"; the public mode "publishes Caddy's 80 and 443 on all addresses, nothing
    else". (No test read the compose files for these.)"""
    services = _compose()["services"]
    assert set(services) == {"db", "worker", "api", "caddy"}
    limits = {name: s["mem_limit"] for name, s in services.items()}
    assert limits == {"db": "1536m", "worker": "1500m", "api": "400m", "caddy": "100m"}
    for s in services.values():
        assert s["restart"] == "unless-stopped"
        assert s["healthcheck"]["test"]
        assert s["logging"]["options"] == {"max-size": "10m", "max-file": "3"}
    assert services["db"]["image"] == "postgres:17.12-trixie"
    assert "worker.heartbeat -mmin -10 " in services["worker"]["healthcheck"]["test"][1]
    ports = {name: s.get("ports", []) for name, s in services.items()}
    assert ports == {
        "db": [],
        "worker": [],
        "api": [],
        "caddy": ["127.0.0.1:${CADDY_PORT:-8080}:80"],
    }
    public = _compose("docker-compose.public.yml")["services"]
    assert set(public) == {"caddy"}
    assert public["caddy"]["ports"] == ["80:80", "443:443", "443:443/udp"]


def test_the_alert_timer_runs_30_s_after_start_and_then_every_300_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec 10 section 5: the api evaluates the built-in alerts "on a five-minute
    timer"; as built, "first 30 s after start, then every 300 s". (No test ran the
    timer's loop; the suite passed with 60 s and with 600 s.) The loop waits 30 s, runs,
    waits 300 s, runs, and ends when it is told to stop during the third wait."""
    waits: list[float] = []
    runs: list[int] = []

    async def wait_for(stopped: Any, timeout: float) -> bool:
        stopped.close()  # the unawaited `stop.wait()`
        waits.append(timeout)
        if len(waits) == 3:
            return True
        raise TimeoutError

    def tick(pool: Any, settings: Settings) -> dict[str, Any]:
        runs.append(1)
        return {}

    monkeypatch.setattr(asyncio, "wait_for", wait_for)
    monkeypatch.setattr(alert_timer, "tick", tick)
    asyncio.run(alert_timer.run(None, Settings(), asyncio.Event()))  # type: ignore[arg-type]
    assert waits == [30.0, 300.0, 300.0]
    assert runs == [1, 1]


def test_the_dev_dataset_limits_have_the_values_of_spec_10() -> None:
    """Spec 10 section 6: "48 hours of normalized snapshots cut to those skus ...
    under 250 MB" (50 MB until P16, 200 MB until 2026-12-27). The round-trip test compares the
    size with the constant and has two hours of snapshots, so both limits passed the suite with
    other values (80 MB, 72 hours)."""
    assert devdata.SIZE_LIMIT == 250 * 1024 * 1024
    assert devdata.NORM_HOURS == 48
    script = (Path(__file__).parents[2] / "deploy/publish-dev-data.sh").read_text()
    assert "LIMIT=$((250 * 1024 * 1024))" in script
