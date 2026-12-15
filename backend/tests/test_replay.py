"""Spec 04 section 7: replaying archived snapshots gives the same rows as live."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import psycopg
import pytest

from fah.db.migrate import migrate
from fah.pipeline import replay, run
from fah.pipeline import state as state_files
from fah.pipeline.normalize import Kind
from tests.conftest import FIXTURES

pytestmark = pytest.mark.db

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
COM = orjson.loads((FIXTURES / "commodities_111.json").read_bytes())
AUC = orjson.loads((FIXTURES / "auctions_111.json").read_bytes())


def _evolve(payload: dict[str, Any], step: int) -> bytes:
    """A later snapshot of the fixture: every third row gone, every fifth row partly
    bought (commodities), every second row one bucket shorter, new rows added."""
    rows = []
    for i, row in enumerate(payload["auctions"]):
        if (i + step) % 3 == 0:
            continue
        row = dict(row)
        if "unit_price" in row and (i + step) % 5 == 0 and row["quantity"] > 1:
            row["quantity"] -= 1
        if i % 2 == 0:
            order = ["SHORT", "MEDIUM", "LONG", "VERY_LONG"]
            row["time_left"] = order[max(0, order.index(row["time_left"]) - 1)]
        rows.append(row)
    for j in range(step * 7):
        new = dict(payload["auctions"][j])
        new["id"] = 10**9 + step * 1000 + j
        rows.append(new)
    return orjson.dumps({**payload, "auctions": rows})


def _dump(conn: psycopg.Connection) -> dict[str, list[Any]]:
    return {
        "sku_hour": conn.execute("SELECT * FROM sku_hour ORDER BY 1, 2, 3").fetchall(),
        "snapshot": conn.execute(
            "SELECT snapshot_id, house_id, kind, ts, prev_ts, pipeline_version, flows_done,"
            " lifecycle - 'state' FROM snapshot ORDER BY 1"
        ).fetchall(),
    }


@pytest.mark.parametrize("metrics", [False, True])
def test_replay_equals_live(db: psycopg.Connection, tmp_path: Path, metrics: bool) -> None:
    migrate(db)
    root = tmp_path / "raw"
    pairs: list[tuple[Kind, Any]] = [("commodities", COM), ("auctions", AUC)]
    for kind, payload in pairs:
        for step in range(3):
            ts = TS + timedelta(hours=step)
            body = orjson.dumps(payload) if step == 0 else _evolve(payload, step)
            res = run.ingest(db, root, house=111, kind=kind, ts=ts, body=body, fetched_at=ts)
            assert res.status == "processed"
    live = _dump(db)
    assert sum(1 for r in live["snapshot"] if r[6]) == 4  # flows on steps 1 and 2
    live_state = {
        k: state_files.read_state(state_files.state_path(tmp_path, 111, k))
        for k in ("commodities", "auctions")
    }

    # wreck the flows as a version-1 database would have them, and drop the state
    db.execute(
        "UPDATE sku_hour SET sold_qty = NULL, sold_value = NULL, sold_certain_qty = NULL,"
        " ambiguous_qty = NULL, cancelled_qty = NULL, expired_qty = NULL, new_qty = NULL,"
        " gap_minutes = NULL"
    )
    db.execute("DELETE FROM sku_hour WHERE n_auctions = 0 AND n_bid_only = 0")
    db.execute("UPDATE snapshot SET pipeline_version = 1, flows_done = false, lifecycle = NULL")
    for k in ("commodities", "auctions"):
        state_files.state_path(tmp_path, 111, k).unlink()

    for kind in ("commodities", "auctions"):
        rr = replay.replay_stream(db, tmp_path, 111, kind, metrics=metrics)
        assert (rr.n_snapshots, rr.n_missing, rr.state_written) == (3, 0, True)
    assert _dump(db) == live
    for k, before in live_state.items():
        after = state_files.read_state(state_files.state_path(tmp_path, 111, k))
        assert before is not None and after is not None
        assert after.ts == before.ts and after.frame.equals(before.frame)


def test_replay_range_starts_fresh(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    root = tmp_path / "raw"
    for step in range(3):
        ts = TS + timedelta(hours=step)
        body = orjson.dumps(COM) if step == 0 else _evolve(COM, step)
        run.ingest(db, root, house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
    rr = replay.replay_stream(db, tmp_path, 111, "commodities", start=TS + timedelta(hours=1))
    assert rr.n_snapshots == 2
    flows = db.execute("SELECT ts, flows_done FROM snapshot ORDER BY ts").fetchall()
    assert [f for _, f in flows] == [False, False, True]
