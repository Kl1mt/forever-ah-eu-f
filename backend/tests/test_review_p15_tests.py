"""Tests written in P15 session 4 for area K of the review ("the tests"): rules and
worked examples of the specs that no test pinned and that have no test file of their own.
Each names the spec sentence it holds. Nothing here needed a change of the code."""

from __future__ import annotations

import contextlib
import logging
import signal
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah import worker
from fah.analytics import diagnostics
from fah.collector import maintenance, poller
from fah.config import Secret, Settings
from fah.db.migrate import migrate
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
        lc = {"mode": "flows"}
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
    rows = dict(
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
        worker.BlizzardClient,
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
def test_daily_slot_is_five_on_the_realm_clock(now: tuple[int, ...], slot: tuple[int, ...]) -> None:
    """Spec 10 section 2: "run daily jobs at 05:00 realm time". (P15, area A: no test of
    `daily_slot` on a clock-change day.) The slot is the most recent 05:00 in
    Europe/Paris at or before `now`, also on the two days a year with 25 or 23 hours."""
    got = maintenance.daily_slot(datetime(*now, tzinfo=UTC))  # type: ignore[misc]
    assert got == datetime(*slot, tzinfo=UTC)  # type: ignore[misc]
    assert got.astimezone(maintenance.REALM_TZ).hour == 5


# -- spec 01: limits whose tests read the constant they test ------------------------------


def test_metadata_takes_nothing_new_from_30_s_before_the_poll() -> None:
    """Spec 01 section 5: the worker's metadata job "takes no new item, bonus key,
    tooltip or icon from 30 s before the poll". (The suite passed with 5 s.) 25 s
    before the poll nothing is asked, not even the budget; 35 s before it the job gets
    the time up to 30 s before the poll."""
    seen: list[datetime] = []

    class Caps(worker.HourlyCaps):
        def budget(self, now: datetime, deadline: datetime) -> worker.metadata.Budget:
            seen.append(deadline)
            return worker.metadata.Budget(blizzard=0, wowhead=0, deadline=deadline)  # spent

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
