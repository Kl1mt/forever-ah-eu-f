"""Spec 10 section 6: export and import of the dev dataset."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import polars as pl
import psycopg
import pytest

from fah import devdata
from fah.analytics import rollup
from fah.collector import archive
from fah.db.migrate import migrate
from fah.pipeline import run
from tests.conftest import FIXTURES

pytestmark = pytest.mark.db

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
COM = orjson.loads((FIXTURES / "commodities_111.json").read_bytes())


def _dump(conn: psycopg.Connection, skus: list[int]) -> dict[str, Any]:
    return {
        "sku_hour": conn.execute(
            "SELECT * FROM sku_hour WHERE sku_id = ANY(%s) ORDER BY 1, 2, 3", (skus,)
        ).fetchall(),
        "sku_day": conn.execute(
            "SELECT * FROM sku_day WHERE sku_id = ANY(%s) ORDER BY 1, 2, 3", (skus,)
        ).fetchall(),
        "snapshot": conn.execute(
            "SELECT snapshot_id, ts, prev_ts, flows_done, lifecycle FROM snapshot ORDER BY 1"
        ).fetchall(),
        "item": conn.execute(
            "SELECT item_id, name, is_commodity, first_seen FROM item WHERE item_id IN"
            " (SELECT item_id FROM sku WHERE sku_id = ANY(%s)) ORDER BY 1",
            (skus,),
        ).fetchall(),
    }


def test_export_import_round_trip(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    data = tmp_path / "data"
    for step in range(2):
        ts = TS + timedelta(hours=step)
        rows = COM["auctions"][step * 7 :]
        body = orjson.dumps({"auctions": rows})
        run.ingest(db, data / "raw", house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
    rollup.rollup_range(db, TS.date(), TS.date())
    now = TS + timedelta(hours=2)

    m = devdata.export_dev(db, data, days=21, top=5, now=now)
    assert m["rows"]["sku"] == 5 and m["norm_snapshots"] == 2
    assert m["bytes"] < devdata.SIZE_LIMIT
    skus = [r[0] for r in db.execute("SELECT sku_id FROM sku ORDER BY 1").fetchall()]
    chosen = devdata.top_skus(db, now - timedelta(days=21), 5)["sku_id"].to_list()
    before = _dump(db, chosen)
    assert len(before["sku_hour"]) > 0 and len(skus) > 5

    db.execute("DROP SCHEMA public CASCADE")
    db.execute("CREATE SCHEMA public")
    fresh = tmp_path / "fresh"
    counts = devdata.import_dev(db, fresh, data / "export" / "dev")
    assert counts["norm_files"] == 2
    assert _dump(db, chosen) == before
    norm = archive.list_snapshots(fresh / "raw", "norm", 111, "commodities")
    assert [s.ts for s in norm] == [TS, TS + timedelta(hours=1)]
    with pytest.raises(RuntimeError):
        devdata.import_dev(db, fresh, data / "export" / "dev")
    assert devdata.import_dev(db, fresh, data / "export" / "dev", force=True)["sku"] == 5


def test_export_has_no_user_data(db: psycopg.Connection, tmp_path: Path) -> None:
    """P10 acceptance: no `trade`, `setting`, `watchlist` or `alert` rows in the export, and
    nothing that the in-game addon recorded (P18)."""
    migrate(db)
    data = tmp_path / "data"
    body = orjson.dumps({"auctions": COM["auctions"]})
    run.ingest(db, data / "raw", house=111, kind="commodities", ts=TS, body=body, fetched_at=TS)
    sku = db.execute("SELECT min(sku_id) FROM sku").fetchone()[0]  # type: ignore[index]
    marker = "secret-user-note-7f3a"
    db.execute(
        "INSERT INTO trade (user_id, ts, house_id, sku_id, side, qty, unit_price, total, note)"
        " VALUES (1, %s, 111, %s, 'buy', 1, 5, 5, %s)",
        (TS, sku, marker),
    )
    db.execute(
        "INSERT INTO setting (key, value) VALUES ('x_marker', to_jsonb(%s::text))", (marker,)
    )
    db.execute(
        "INSERT INTO watchlist (user_id, sku_id, house_id, note) VALUES (1, %s, 111, %s)",
        (sku, marker),
    )
    db.execute("INSERT INTO wallet_log (user_id, ts, copper) VALUES (1, %s, 123456789)", (TS,))
    db.execute(
        "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include)"
        " VALUES ('Player-1-0000000A', 1, %s, 'Alliance', 111, true)",
        (marker,),
    )
    db.execute(
        "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, payload)"
        " VALUES (1, 'AAAA0001-1-1', 'Player-1-0000000A', %s, 'letter',"
        " jsonb_build_object('name', %s::text))",
        (TS, marker),
    )
    db.execute(
        "INSERT INTO addon_trade (trade_id, user_id, record_id, booking)"
        " SELECT trade_id, 1, %s, 1 FROM trade",
        (marker,),
    )
    devdata.export_dev(db, data, days=21, top=5, now=TS + timedelta(hours=1))
    out = data / "export" / "dev"
    names = {p.stem for p in out.glob("*.parquet")}
    assert names == {
        "item",
        "sku",
        "bonus_suffix",
        "vendor_item",
        "snapshot",
        "sku_hour",
        "sku_day",
    }
    assert not any(
        n.startswith(("trade", "setting", "watchlist", "alert", "wallet", "user", "addon"))
        for n in names
    )
    for p in out.rglob("*"):
        if p.is_file():
            assert marker.encode() not in p.read_bytes(), p


def test_export_has_no_tooltip_html(db: psycopg.Connection, tmp_path: Path) -> None:
    """P15: the export goes to a public branch; Wowhead's tooltip HTML stays out of it,
    for a bonus suffix as for an item."""
    migrate(db)
    data = tmp_path / "data"
    body = orjson.dumps({"auctions": COM["auctions"]})
    run.ingest(db, data / "raw", house=111, kind="commodities", ts=TS, body=body, fetched_at=TS)
    marker = "<table><tr><td>wowhead-tooltip-5c1e</td></tr></table>"
    db.execute(
        "INSERT INTO bonus_suffix (bonus_key, suffix_name, status, source, sample_item_id,"
        " tooltip, tooltip_at) VALUES ('1707', 'of the Monkey', 'ok', 'wowhead', 1, %s, %s)",
        (marker, TS),
    )
    devdata.export_dev(db, data, days=21, top=5, now=TS + timedelta(hours=1))
    out = data / "export" / "dev"
    assert pl.read_parquet(out / "bonus_suffix.parquet").columns == [
        "bonus_key",
        "suffix_name",
        "status",
        "source",
        "sample_item_id",
        "fetched_at",
    ]
    for p in out.rglob("*"):
        if p.is_file():
            assert b"wowhead-tooltip-5c1e" not in p.read_bytes(), p


def test_raw_days_widens_the_window_of_books(db: psycopg.Connection, tmp_path: Path) -> None:
    """P16: the backtest replays more order books than the default 48 hours."""
    migrate(db)
    data = tmp_path / "data"
    body = orjson.dumps({"auctions": COM["auctions"]})
    for days in (0, 3, 5):
        ts = TS + timedelta(days=days)
        run.ingest(db, data / "raw", house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
    now = TS + timedelta(days=5, hours=1)
    m = devdata.export_dev(db, data, top=5, now=now)
    assert (m["norm_snapshots"], m["norm_hours"]) == (1, 48)
    m = devdata.export_dev(db, data, top=5, raw_days=3, now=now)
    assert (m["norm_snapshots"], m["norm_hours"]) == (2, 72)
    m = devdata.export_dev(db, data, top=5, raw_days=14, now=now)
    assert m["norm_snapshots"] == 3
