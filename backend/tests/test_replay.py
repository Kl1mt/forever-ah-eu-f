"""Spec 04 section 7: replaying archived snapshots gives the same rows as live."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import polars as pl
import psycopg
import pytest

from fah.collector import archive
from fah.db.migrate import migrate
from fah.pipeline import replay, run
from fah.pipeline import state as state_files
from fah.pipeline.normalize import Kind, SchemaDriftError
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


def _live(db: psycopg.Connection, root: Path, steps: int) -> dict[str, list[Any]]:
    for step in range(steps):
        ts = TS + timedelta(hours=step)
        body = orjson.dumps(COM) if step == 0 else _evolve(COM, step)
        run.ingest(db, root, house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
    return _dump(db)


def _wreck(db: psycopg.Connection, since: datetime) -> None:
    """Flows as an older pipeline version left them, from `since` on."""
    db.execute(
        "UPDATE sku_hour SET sold_qty = 0, sold_value = 0, sold_certain_qty = 0,"
        " ambiguous_qty = 0, cancelled_qty = 0, expired_qty = 0 WHERE ts >= %s"
        " AND sold_qty IS NOT NULL",
        (since,),
    )
    db.execute("UPDATE snapshot SET pipeline_version = 1 WHERE ts >= %s", (since,))


def test_replay_of_a_range_equals_live(db: psycopg.Connection, tmp_path: Path) -> None:
    """Spec 04 section 7: a range is replayed from a state built from the snapshots
    before it, so its first snapshot keeps its flows (B-8: it was rewritten as a first
    snapshot, flows NULL and sold-out rows deleted, at every ranged replay)."""
    migrate(db)
    live = _live(db, tmp_path / "raw", 4)
    start = TS + timedelta(hours=2)
    _wreck(db, start)
    rr = replay.replay_stream(db, tmp_path, 111, "commodities", start=start)
    assert (rr.n_snapshots, rr.n_seeded, rr.n_missing, rr.state_written) == (2, 2, 0, True)
    assert rr.first_ts == start
    assert _dump(db) == live


def test_replay_when_the_first_files_are_gone(db: psycopg.Connection, tmp_path: Path) -> None:
    """B-8: after retention has deleted the oldest normalized files, the first snapshot
    that still has one only seeds the state. Its stored rows came from a state the
    replay cannot rebuild and stay as they are."""
    migrate(db)
    root = tmp_path / "raw"
    live = _live(db, root, 4)
    archive.snapshot_path(root, "norm", 111, "commodities", TS).unlink()
    rr = replay.replay_stream(db, tmp_path, 111, "commodities")
    assert (rr.n_snapshots, rr.n_seeded, rr.n_missing, rr.state_written) == (2, 1, 1, True)
    after = _dump(db)
    kept = TS + timedelta(hours=1)
    assert [r for r in after["sku_hour"] if r[2] <= kept] == [
        r for r in live["sku_hour"] if r[2] <= kept
    ]
    assert after["snapshot"][:2] == live["snapshot"][:2]
    assert [r[6] for r in after["snapshot"]] == [False, True, True, True]  # flows_done
    assert [r[5] for r in after["snapshot"]] == [run.PIPELINE_VERSION] * 4


def test_replay_after_a_missing_file_in_the_middle(db: psycopg.Connection, tmp_path: Path) -> None:
    """The snapshot after a missing file seeds the state and keeps its rows; the state
    file is not replaced by one built from a single snapshot."""
    migrate(db)
    root = tmp_path / "raw"
    live = _live(db, root, 4)
    state_before = state_files.read_state(state_files.state_path(tmp_path, 111, "commodities"))
    archive.snapshot_path(root, "norm", 111, "commodities", TS + timedelta(hours=2)).unlink()
    rr = replay.replay_stream(db, tmp_path, 111, "commodities")
    assert (rr.n_snapshots, rr.n_seeded, rr.n_missing, rr.state_written) == (2, 1, 1, False)
    assert _dump(db) == live  # steps 0 and 1 recomputed alike, 2 missing, 3 kept
    state_after = state_files.read_state(state_files.state_path(tmp_path, 111, "commodities"))
    assert state_before is not None and state_after is not None
    assert state_after.frame.equals(state_before.frame)


def test_replay_of_a_file_with_a_repeated_id(db: psycopg.Connection, tmp_path: Path) -> None:
    """B-11: normalized files written before P15 can hold one auction twice (5 of 462 on
    the VPS). The replay reads it once, so the result is that of the clean file."""
    migrate(db)
    live = _live(db, tmp_path / "raw", 4)
    path = archive.snapshot_path(
        tmp_path / "raw", "norm", 111, "commodities", TS + timedelta(hours=1)
    )
    frame = archive.read_norm(path)
    pl.concat([frame, frame.head(1)]).write_parquet(path)
    _wreck(db, TS)
    rr = replay.replay_stream(db, tmp_path, 111, "commodities")
    assert (rr.n_snapshots, rr.n_missing, rr.state_written) == (4, 0, True)
    assert _dump(db) == live


def test_replay_names_a_file_whose_copies_of_an_id_differ(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    """Never seen on real data: the same id with two quantities. The replay stops and
    names the stream and the file."""
    migrate(db)
    _live(db, tmp_path / "raw", 2)
    path = archive.snapshot_path(
        tmp_path / "raw", "norm", 111, "commodities", TS + timedelta(hours=1)
    )
    frame = archive.read_norm(path)
    pl.concat([frame, frame.head(1).with_columns(qty=pl.col("qty") + 1)]).write_parquet(path)
    with pytest.raises(SchemaDriftError, match=r"replay 111/commodities .*\.parquet"):
        replay.replay_stream(db, tmp_path, 111, "commodities")
