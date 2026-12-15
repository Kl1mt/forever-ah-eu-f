"""Spec 10 section 6: export and import of the dev dataset."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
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
