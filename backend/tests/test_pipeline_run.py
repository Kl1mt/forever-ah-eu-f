from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import psycopg
import pytest

from fah.collector import archive
from fah.db.migrate import migrate
from fah.pipeline import run
from fah.pipeline.metrics import sku_metrics
from fah.pipeline.normalize import normalize
from tests.conftest import FIXTURES

pytestmark = pytest.mark.db

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
AUC = (FIXTURES / "auctions_111.json").read_bytes()
COM = (FIXTURES / "commodities_111.json").read_bytes()


@pytest.fixture
def mdb(db: psycopg.Connection) -> psycopg.Connection:
    migrate(db)
    return db


def _dump(conn: psycopg.Connection) -> dict[str, list[Any]]:
    q = {
        "snapshot": "SELECT house_id, kind, ts, prev_ts, n_rows, bytes, pipeline_version"
        " FROM snapshot ORDER BY 1, 2, 3",
        "sku_hour": "SELECT * FROM sku_hour ORDER BY 1, 2, 3",
        "book_level": "SELECT * FROM book_level ORDER BY 1, 2, 3, 4",
        "sku": "SELECT * FROM sku ORDER BY 1",
        "item": "SELECT item_id, is_commodity, status FROM item ORDER BY 1",
    }
    return {k: conn.execute(v).fetchall() for k, v in q.items()}


def _ingest(conn: psycopg.Connection, root: Path, kind: Any, body: bytes, ts: datetime = TS) -> Any:
    return run.ingest(conn, root, house=111, kind=kind, ts=ts, body=body, fetched_at=ts)


def test_ingest_fixtures(mdb: psycopg.Connection, tmp_path: Path) -> None:
    r1 = _ingest(mdb, tmp_path, "auctions", AUC)
    r2 = _ingest(mdb, tmp_path, "commodities", COM)
    assert (r1.status, r2.status) == ("processed", "processed")
    assert r1.conflicts == r2.conflicts == 0

    frame, _ = normalize(AUC, "auctions")
    expected = sku_metrics(frame)
    n_auc_skus = frame.select("item_id", "bonus_key").n_unique()
    assert r1.n_skus == n_auc_skus == expected.height

    d = _dump(mdb)
    assert len(d["snapshot"]) == 2
    assert d["snapshot"][0][4] == 300 and d["snapshot"][0][5] == len(AUC)
    assert len(d["sku_hour"]) == r1.n_skus + r2.n_skus
    # empty bonus key stays '' (not NULL)
    assert mdb.execute("SELECT count(*) FROM sku WHERE bonus_key IS NULL").fetchone() == (0,)

    # one sku compared field by field with the pure computation
    row = expected.filter(expected["item_id"] == 15640).row(0, named=True)
    got = mdb.execute(
        "SELECT h.min_price, h.mkt_price, h.median_price, h.qty, h.n_auctions"
        " FROM sku_hour h JOIN sku s USING (sku_id)"
        " WHERE s.item_id = 15640 AND s.bonus_key = %s",
        (row["bonus_key"],),
    ).fetchone()
    assert got == (
        row["min_price"], row["mkt_price"], row["median_price"], row["qty"], row["n_auctions"],
    )  # fmt: skip
    commodity = mdb.execute("SELECT is_commodity FROM item WHERE item_id = 11176").fetchone()
    assert commodity == (True,)
    levels = mdb.execute("SELECT kind, count(*) FROM book_level GROUP BY 1 ORDER BY 1").fetchall()
    assert [k for k, _ in levels] == ["auctions", "commodities"]
    assert archive.list_snapshots(tmp_path, "norm", 111, "auctions")[0].ts == TS


def test_same_snapshot_twice_changes_nothing(mdb: psycopg.Connection, tmp_path: Path) -> None:
    _ingest(mdb, tmp_path, "auctions", AUC)
    before = _dump(mdb)
    assert _ingest(mdb, tmp_path, "auctions", AUC).status == "already_done"
    # also bypassing the early check: the transaction itself refuses a second copy
    frame = archive.read_norm(archive.list_snapshots(tmp_path, "norm", 111, "auctions")[0].path)
    res = run.SnapshotResult(house=111, kind="auctions", ts=TS, status="processed")
    run.process_frame(mdb, house=111, kind="auctions", ts=TS, frame=frame, fetched_at=TS,
                      n_bytes=None, norm_path=None, result=res)  # fmt: skip
    assert res.status == "already_done"
    assert _dump(mdb) == before
    assert run.recover(mdb, tmp_path, 111, "auctions") == []


def test_crash_between_archive_and_commit_is_recovered(
    mdb: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*a: Any, **kw: Any) -> Any:
        raise RuntimeError("killed")

    monkeypatch.setattr(run, "store", crash)
    with pytest.raises(RuntimeError):
        _ingest(mdb, tmp_path, "commodities", COM)
    monkeypatch.undo()
    assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (0,)
    assert mdb.execute("SELECT count(*) FROM sku_hour").fetchone() == (0,)

    results = run.recover(mdb, tmp_path, 111, "commodities")
    assert [r.status for r in results] == ["processed"]
    snap = mdb.execute("SELECT ts, bytes, n_rows FROM snapshot").fetchone()
    assert snap == (TS, len(COM), 300)

    # crash before the normalized file was written: recovered from the raw body
    ts2 = TS + timedelta(hours=1)
    archive.write_raw_json(tmp_path, 111, "commodities", ts2, COM)
    results = run.recover(mdb, tmp_path, 111, "commodities")
    assert [(r.ts, r.status) for r in results] == [(ts2, "processed")]
    prev = mdb.execute("SELECT prev_ts FROM snapshot WHERE ts = %s", (ts2,)).fetchone()
    assert prev == (TS,)


def test_drift_is_recorded_and_not_retried(mdb: psycopg.Connection, tmp_path: Path) -> None:
    _ingest(mdb, tmp_path, "auctions", AUC)
    ts2 = TS + timedelta(hours=1)
    empty = orjson.dumps({"auctions": []})
    res = _ingest(mdb, tmp_path, "auctions", empty, ts2)
    assert res.status == "drift" and "empty" in (res.error or "")
    assert run.drift_recorded(mdb, 111, "auctions", ts2)
    assert archive.list_snapshots(tmp_path, "json", 111, "auctions")[-1].ts == ts2
    assert run.recover(mdb, tmp_path, 111, "auctions") == []
    assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (1,)
