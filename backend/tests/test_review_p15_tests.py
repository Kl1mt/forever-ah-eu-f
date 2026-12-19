"""Tests written in P15 session 4 for area K of the review ("the tests"): rules and
worked examples of the specs that no test pinned and that have no test file of their own.
Each names the spec sentence it holds. Nothing here needed a change of the code."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.analytics import diagnostics
from fah.db.migrate import migrate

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
