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


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "raw"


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


def test_ingest_fixtures(mdb: psycopg.Connection, root: Path) -> None:
    r1 = _ingest(mdb, root, "auctions", AUC)
    r2 = _ingest(mdb, root, "commodities", COM)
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
    # The pipeline refreshed sku_latest (P06): one row per listed sku of each stream.
    latest = mdb.execute(
        "SELECT l.kind, count(*) = count(h.sku_id) FROM sku_latest l LEFT JOIN sku_hour h"
        " ON h.house_id = l.house_id AND h.sku_id = l.sku_id AND h.ts = l.ts AND h.qty > 0"
        " GROUP BY 1 ORDER BY 1"
    ).fetchall()
    assert latest == [("auctions", True), ("commodities", True)]
    assert archive.list_snapshots(root, "norm", 111, "auctions")[0].ts == TS


def test_same_snapshot_twice_changes_nothing(mdb: psycopg.Connection, root: Path) -> None:
    _ingest(mdb, root, "auctions", AUC)
    before = _dump(mdb)
    assert _ingest(mdb, root, "auctions", AUC).status == "already_done"
    # also through process_frame directly (recovery's path)
    frame = archive.read_norm(archive.list_snapshots(root, "norm", 111, "auctions")[0].path)
    res = run.SnapshotResult(house=111, kind="auctions", ts=TS, status="processed")
    run.process_frame(mdb, house=111, kind="auctions", ts=TS, frame=frame, fetched_at=TS,
                      n_bytes=None, norm_path=None, result=res,
                      data_dir=root.parent)  # fmt: skip
    assert res.status == "already_done"
    assert _dump(mdb) == before
    assert run.recover(mdb, root, 111, "auctions") == []


def test_known_skus_use_up_no_ids(mdb: psycopg.Connection, root: Path) -> None:
    """`sku_id` is a 32-bit serial: a snapshot draws one id per new sku and none for the
    skus that are known, or the ids run out."""

    def last_id() -> int:
        row = mdb.execute("SELECT last_value FROM sku_sku_id_seq").fetchone()
        assert row is not None
        return int(row[0])

    first = _ingest(mdb, root, "auctions", AUC)
    before = mdb.execute("SELECT * FROM sku ORDER BY 1").fetchall()
    assert first.new_skus == len(before) == last_id()

    again = _ingest(mdb, root, "auctions", AUC, TS + timedelta(hours=1))
    assert (again.status, again.new_skus, last_id()) == ("processed", 0, len(before))
    assert mdb.execute("SELECT * FROM sku ORDER BY 1").fetchall() == before

    rows = orjson.loads(AUC)["auctions"]
    known = rows[0]["item"]
    # a new variant of a known item: the key is the pair, not the item
    fresh = {**rows[0], "id": 1, "item": {"id": known["id"], "bonus_lists": [999_999]}}
    body = orjson.dumps({"auctions": [*rows, fresh]})
    third = _ingest(mdb, root, "auctions", body, TS + timedelta(hours=2))
    assert (third.new_skus, third.new_items) == (1, 0)
    assert mdb.execute("SELECT * FROM sku WHERE bonus_key = '999999'").fetchall() == [
        (len(before) + 1, known["id"], "999999", None, TS + timedelta(hours=2))
    ]
    assert last_id() == len(before) + 1


def test_crash_between_archive_and_commit_is_recovered(
    mdb: psycopg.Connection, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*a: Any, **kw: Any) -> Any:
        raise RuntimeError("killed")

    monkeypatch.setattr(run, "store", crash)
    with pytest.raises(RuntimeError):
        _ingest(mdb, root, "commodities", COM)
    monkeypatch.undo()
    assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (0,)
    assert mdb.execute("SELECT count(*) FROM sku_hour").fetchone() == (0,)

    results = run.recover(mdb, root, 111, "commodities")
    assert [r.status for r in results] == ["processed"]
    snap = mdb.execute("SELECT ts, bytes, n_rows FROM snapshot").fetchone()
    assert snap == (TS, len(COM), 300)

    # crash before the normalized file was written: recovered from the raw body
    ts2 = TS + timedelta(hours=1)
    archive.write_raw_json(root, 111, "commodities", ts2, COM)
    results = run.recover(mdb, root, 111, "commodities")
    assert [(r.ts, r.status) for r in results] == [(ts2, "processed")]
    prev = mdb.execute("SELECT prev_ts FROM snapshot WHERE ts = %s", (ts2,)).fetchone()
    assert prev == (TS,)


def test_drift_is_recorded_and_not_retried(mdb: psycopg.Connection, root: Path) -> None:
    _ingest(mdb, root, "auctions", AUC)
    ts2 = TS + timedelta(hours=1)
    empty = orjson.dumps({"auctions": []})
    res = _ingest(mdb, root, "auctions", empty, ts2)
    assert res.status == "drift" and "empty" in (res.error or "")
    assert run.drift_recorded(mdb, 111, "auctions", ts2)
    assert archive.list_snapshots(root, "json", 111, "auctions")[-1].ts == ts2
    assert run.recover(mdb, root, 111, "auctions") == []
    assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (1,)


# -- lifecycle flows (P04) ------------------------------------------------------------


def _com(rows: list[tuple[int, int, int, int, str]]) -> bytes:
    """rows: (auction id, item id, unit price, quantity, time_left)"""
    return orjson.dumps(
        {
            "auctions": [
                {"id": a, "item": {"id": i}, "quantity": q, "unit_price": p, "time_left": t}
                for a, i, p, q, t in rows
            ]
        }
    )


def _flows(conn: psycopg.Connection, item_id: int, ts: datetime) -> tuple[Any, ...] | None:
    return conn.execute(
        "SELECT h.qty, h.min_price, h.sold_qty, h.sold_value, h.sold_certain_qty,"
        " h.ambiguous_qty, h.cancelled_qty, h.expired_qty, h.new_qty, h.gap_minutes"
        " FROM sku_hour h JOIN sku s USING (sku_id) WHERE s.item_id = %s AND h.ts = %s",
        (item_id, ts),
    ).fetchone()


def test_flows_between_two_snapshots(mdb: psycopg.Connection, root: Path) -> None:
    from fah.pipeline import state as state_files

    p = _com(
        [
            (1, 2589, 100, 10, "LONG"),
            (2, 2589, 105, 20, "LONG"),
            (4, 2589, 120, 7, "LONG"),
            (10, 2592, 50, 5, "LONG"),
        ]
    )
    c = _com([(2, 2589, 105, 12, "LONG"), (7, 2589, 99, 4, "LONG")])
    ts2 = TS + timedelta(hours=1)
    r1 = _ingest(mdb, root, "commodities", p)
    assert r1.lifecycle["mode"] == "first"
    assert _flows(mdb, 2589, TS) == (37, 100, None, None, None, None, None, None, None, None)
    r2 = _ingest(mdb, root, "commodities", c, ts2)
    assert r2.status == "processed" and r2.lifecycle["state"] == "ok"
    assert _flows(mdb, 2589, ts2) == (16, 99, 18, 1840, 8, 0, 7, 0, 4, 60)
    # sold out: a row with qty 0 and no prices
    assert _flows(mdb, 2592, ts2) == (0, None, 5, 250, 0, 0, 0, 0, 0, 60)
    snap = mdb.execute(
        "SELECT flows_done, lifecycle->>'mode', pipeline_version FROM snapshot WHERE ts = %s",
        (ts2,),
    ).fetchone()
    assert snap == (True, "flows", run.PIPELINE_VERSION)

    stored = state_files.read_state(state_files.state_path(root.parent, 111, "commodities"))
    assert stored is not None and stored.ts == ts2

    from fah.analytics import diagnostics

    rep = diagnostics.report(mdb, days=1, now=ts2)
    s = rep["streams"]["111/commodities"]
    assert s["D1"] == {
        "eligible": 1, "anomalies": 0, "anomaly_share": 0.0,
        "first_time_left": {"LONG": 1}, "short_share": 0.0,
        "expired_lifetime_hours": {}, "expired_near_duration_share": None,
    }  # fmt: skip
    assert s["D2"] == {
        "partial_fills": 1, "violations": 0, "violation_share": 0.0,
        "same_price_fills": 0, "newest_first_violations": 0,
        "newest_first_violation_share": None,
    }  # fmt: skip
    assert s["D4"]["transitions"] == 1 and s["D4"]["over_75_min"] == 0
    assert s["classes"]["qty"] == {"sold_likely": 15, "cancelled": 7, "ambiguous": 0, "expired": 0}
    assert rep["gate"]["status"] == "pass" and not rep["gate"]["enough_data"]
    assert "GATE: PASS" in diagnostics.render(rep)
    assert diagnostics.record_daily(mdb, ts2)["streams"] == 1
    names = mdb.execute("SELECT name FROM diagnostic ORDER BY name").fetchall()
    assert [n for (n,) in names] == ["D1", "D2", "D4", "lifecycle", "lifecycle_gate"]
    assert sorted(stored.frame["auction_id"].to_list()) == [2, 7]

    # state lost: rebuilt as censored, no flows for that transition
    state_files.state_path(root.parent, 111, "commodities").unlink()
    ts3 = ts2 + timedelta(hours=1)
    r3 = _ingest(mdb, root, "commodities", c, ts3)
    assert r3.lifecycle["state"] == "missing" and r3.lifecycle["mode"] == "first"
    assert _flows(mdb, 2589, ts3) == (16, 99, None, None, None, None, None, None, None, None)
    stored = state_files.read_state(state_files.state_path(root.parent, 111, "commodities"))
    assert stored is not None and stored.ts == ts3
    assert stored.frame["censored"].all()


def _auc(rows: list[tuple[int, int, int | None, int | None, str]]) -> bytes:
    """rows: (auction id, item id, buyout, bid, time_left); one unit each"""
    out = []
    for a, i, buyout, bid, t in rows:
        row: dict[str, Any] = {"id": a, "item": {"id": i}, "quantity": 1, "time_left": t}
        if buyout is not None:
            row["buyout"] = buyout
        if bid is not None:
            row["bid"] = bid
        out.append(row)
    return orjson.dumps({"auctions": out})


def test_auction_stream_with_a_bid_only_row_and_every_time_left(
    mdb: psycopg.Connection, root: Path
) -> None:
    """P15, area A: the recorded auctions fixture has no bid-only row and SHORT only, so
    nothing took such rows through the pipeline. Spec 03 section 2: a row without a
    buyout is counted in `n_bid_only` and takes no part in a price metric or the book.
    Spec 04: its state row has no price and it is never a sale (section 4 rule a); the
    buckets of section 1 give the bounds; `ITEM_TOL` applies to the single items."""
    from fah.pipeline import state as state_files

    p = _auc(
        [
            (1, 100, 1080, None, "LONG"),
            (2, 100, 1040, 900, "LONG"),  # a buyout and a bid
            (3, 100, None, 500, "VERY_LONG"),  # bid only
            (4, 200, 300, None, "SHORT"),
            (6, 300, 50, None, "MEDIUM"),
        ]
    )
    c = _auc(
        [
            (2, 100, 1040, 900, "LONG"),
            (5, 100, 2000, None, "MEDIUM"),  # new
            (6, 300, 50, None, "MEDIUM"),
        ]
    )
    ts2 = TS + timedelta(hours=1)
    assert _ingest(mdb, root, "auctions", p).status == "processed"

    def hour(item: int, ts: datetime) -> tuple[Any, ...] | None:
        return mdb.execute(
            "SELECT h.qty, h.n_auctions, h.n_bid_only, h.min_price, h.sold_qty, h.sold_value,"
            " h.ambiguous_qty, h.cancelled_qty, h.expired_qty, h.new_qty"
            " FROM sku_hour h JOIN sku s USING (sku_id) WHERE s.item_id = %s AND h.ts = %s",
            (item, ts),
        ).fetchone()

    assert hour(100, TS) == (2, 2, 1, 1040, None, None, None, None, None, None)
    book = mdb.execute(
        "SELECT b.unit_price, b.qty FROM book_level b JOIN sku s USING (sku_id)"
        " WHERE s.item_id = 100 ORDER BY 1"
    ).fetchall()
    assert book == [(1040, 1), (1080, 1)]  # the bid-only row is not a level

    stored = state_files.read_state(state_files.state_path(root.parent, 111, "auctions"))
    assert stored is not None
    rows = {r["auction_id"]: r for r in stored.frame.iter_rows(named=True)}
    m, h = timedelta(minutes=1), timedelta(hours=1)
    assert {a: (r["unit_price"], r["time_left"]) for a, r in rows.items()} == {
        1: (1080, 2),
        2: (1040, 2),
        3: (None, 3),
        4: (300, 0),
        6: (50, 1),
    }
    assert {a: (r["exp_lo"] - TS, r["exp_hi"] - TS) for a, r in rows.items()} == {
        1: (2 * h, 12 * h),
        2: (2 * h, 12 * h),
        3: (12 * h, 24 * h),
        4: (0 * m, 30 * m),
        6: (30 * m, 2 * h),
    }

    assert _ingest(mdb, root, "auctions", c, ts2).status == "processed"
    # 1 is gone, not expirable, and 1,080 <= 1,040 x 1.05 = 1,092 (a commodity would
    # need 1,080 <= 1,040): sold. 3 is gone and had no buyout: cancelled, never sold.
    # 5 is new.
    assert hour(100, ts2) == (2, 2, 0, 1040, 1, 1080, 0, 1, 0, 1)
    # 4 could have run out since 12:03 (SHORT): ambiguous; its sku is sold out
    assert hour(200, ts2) == (0, 0, 0, None, 0, 0, 1, 0, 0, 0)
    stored = state_files.read_state(state_files.state_path(root.parent, 111, "auctions"))
    assert stored is not None
    rows = {r["auction_id"]: r for r in stored.frame.iter_rows(named=True)}
    assert sorted(rows) == [2, 5, 6]
    # 6, MEDIUM again an hour later: [13:33, 14:03]; 5, new and MEDIUM: a 2-hour auction
    # posted after 12:03, so it ends in [14:03, 15:03]
    assert (rows[6]["exp_lo"] - TS, rows[6]["exp_hi"] - TS) == (90 * m, 2 * h)
    assert (rows[5]["exp_lo"] - TS, rows[5]["exp_hi"] - TS, rows[5]["censored"]) == (
        2 * h,
        3 * h,
        False,
    )


def test_stale_state_is_not_used(root: Path) -> None:
    from fah.pipeline import state as state_files
    from fah.pipeline.lifecycle import empty_state

    path = state_files.state_path(root.parent, 111, "auctions")
    state_files.write_state(path, empty_state(), TS)
    assert run.load_state(root.parent, 111, "auctions", TS)[1] == "ok"
    assert run.load_state(root.parent, 111, "auctions", TS + timedelta(hours=1))[1] == "stale"
    assert run.load_state(root.parent, 111, "auctions", None)[1] == "first"
    path.write_bytes(b"garbage")
    assert run.load_state(root.parent, 111, "auctions", TS)[1] == "missing"


def test_replay_lock_pauses_live_processing(
    mdb: psycopg.Connection, db_url: str, root: Path
) -> None:
    with psycopg.connect(db_url, autocommit=True) as other:
        assert run.try_lock_stream(other, 111, "commodities")
        res = _ingest(mdb, root, "commodities", COM)
        assert res.status == "paused"
        assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (0,)
        assert run.recover(mdb, root, 111, "commodities")[-1].status == "paused"
        run.unlock_stream(other, 111, "commodities")
    assert [r.status for r in run.recover(mdb, root, 111, "commodities")] == ["processed"]


def _both_streams(conn: psycopg.Connection, root: Path, auction_price: int) -> tuple[Any, Any]:
    """Item 700 in the commodities stream at 40 and, at the same time, in the auctions
    stream at `auction_price`; items 701 and 702 in one stream each."""
    com = _com([(1, 700, 40, 5, "LONG"), (2, 701, 9, 1, "LONG")])
    auc = _auc([(11, 700, auction_price, None, "LONG"), (12, 702, 80, None, "LONG")])
    return _ingest(conn, root, "commodities", com), _ingest(conn, root, "auctions", auc)


def _levels(conn: psycopg.Connection) -> list[tuple[Any, ...]]:
    return conn.execute(
        "SELECT b.kind, s.item_id, b.unit_price FROM book_level b JOIN sku s USING (sku_id)"
        " ORDER BY 1, 2, 3"
    ).fetchall()


def test_an_item_in_both_streams_is_stored_once_and_counted(
    mdb: psycopg.Connection, root: Path
) -> None:
    """Spec 02 section 2: "If an item ever appears in both streams of a house at the
    same `ts`, the second stream's `sku_hour` and `book_level` rows for it are skipped
    and counted (per sku) in the pipeline job's `conflicts`." (P15, area K: the only
    test had no such item.) Here the two streams list it at the same price."""
    r1, r2 = _both_streams(mdb, root, auction_price=40)
    assert (r1.status, r1.conflicts, r2.status, r2.conflicts) == ("processed", 0, "processed", 1)
    hours = mdb.execute(
        "SELECT s.item_id, h.min_price, h.qty FROM sku_hour h JOIN sku s USING (sku_id)"
        " WHERE h.ts = %s ORDER BY 1",
        (TS,),
    ).fetchall()
    assert hours == [(700, 40, 5), (701, 9, 1), (702, 80, 1)]
    assert _levels(mdb) == [
        ("auctions", 702, 80),
        ("commodities", 700, 40),
        ("commodities", 701, 9),
    ]


def test_an_item_in_both_streams_at_two_prices_keeps_one_stream_s_book(
    mdb: psycopg.Connection, root: Path
) -> None:
    """The same sentence of spec 02 section 2, with the item at another price in the
    second stream: its `book_level` rows are skipped too, by item and not by price level.
    Never seen on the live data (an item is in one stream of a house)."""
    _both_streams(mdb, root, auction_price=55)
    assert _levels(mdb) == [
        ("auctions", 702, 80),
        ("commodities", 700, 40),
        ("commodities", 701, 9),
    ]


def test_an_item_that_changed_streams_keeps_its_new_stream_s_book(
    mdb: psycopg.Connection, root: Path
) -> None:
    """Spec 02 section 2: only an item the other stream lists is skipped. Item 700 left
    the commodities stream (its `sku_hour` row there has `qty = 0` and the flows) and is
    listed in the auctions stream of the same hour: its price levels are stored."""
    _ingest(mdb, root, "commodities", _com([(1, 700, 40, 5, "LONG"), (2, 701, 9, 1, "LONG")]))
    later = TS + timedelta(hours=1)
    _ingest(mdb, root, "commodities", _com([(2, 701, 9, 1, "LONG")]), later)
    gone = mdb.execute(
        "SELECT h.qty FROM sku_hour h JOIN sku s USING (sku_id)"
        " WHERE s.item_id = 700 AND h.ts = %s",
        (later,),
    ).fetchall()
    assert gone == [(0,)]
    res = _ingest(mdb, root, "auctions", _auc([(11, 700, 55, None, "LONG")]), later)
    assert res.conflicts == 1
    assert _levels(mdb) == [("auctions", 700, 55), ("commodities", 701, 9)]
