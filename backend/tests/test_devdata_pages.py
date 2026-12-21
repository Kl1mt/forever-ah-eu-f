"""P06 acceptance: the numbers on an item page match direct SQL on the dev dataset.

Needs the published dev dataset in `data/export/dev` (`scripts/seed-dev.sh` fetches it;
CI fetches branch `dev-data`) and a database; skipped otherwise. Three skus chosen by
role, so a republished dataset still works: the most listed commodity on 111, a gear
sku whose item has another sku, and the sku with the fewest hourly rows.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah.api.app import create_app, make_pool
from fah.devdata import import_dev
from fah.strategy.fees import proceeds
from tests.test_api import BASE, CSRF, PASSWORD, _settings

pytestmark = pytest.mark.db

DEV = Path(__file__).resolve().parents[2] / "data" / "export" / "dev"
ROLES = ("commodity", "variant", "thin")

_PICK = {
    "commodity": "SELECT l.sku_id, l.house_id FROM sku_latest l WHERE l.kind = 'commodities'"
    " ORDER BY (l.house_id = 111) DESC, l.qty DESC, l.sku_id LIMIT 1",
    # a sku of an item with several skus; the dataset holds the most traded skus of the
    # day it was exported and may have no such item (the export of 2026-12-21), then a sku
    # with a suffix, then any: CI allows no skipped database test
    "variant": "SELECT h.sku_id, h.house_id FROM sku_hour h JOIN sku s USING (sku_id)"
    " GROUP BY 1, 2, s.item_id, s.bonus_key"
    " ORDER BY ((SELECT count(*) FROM sku x WHERE x.item_id = s.item_id) > 1) DESC,"
    " (s.bonus_key <> '') DESC, count(*) DESC, 1, 2 LIMIT 1",
    "thin": "SELECT sku_id, house_id FROM sku_hour GROUP BY 1, 2 ORDER BY count(*), 1, 2 LIMIT 1",
}


@pytest.fixture
def dev_api(db: psycopg.Connection, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    if not (DEV / "sku_hour.parquet").is_file():
        pytest.skip("dev dataset not in data/export/dev (run scripts/seed-dev.sh)")
    import_dev(db, tmp_path, DEV)
    settings = _settings(tmp_path, db_url)
    pool: ConnectionPool = make_pool(settings, open_now=True)
    try:
        with TestClient(create_app(settings, pool=pool), base_url=BASE, headers=CSRF) as client:
            assert (
                client.post(
                    "/api/login", json={"username": "admin", "password": PASSWORD}
                ).status_code
                == 200
            )
            yield client
    finally:
        pool.close()


def _one(db: psycopg.Connection, sql: str, *args: Any) -> Any:
    row = db.execute(sql, args).fetchone()
    assert row is not None
    return row


@pytest.mark.parametrize("role", ROLES)
def test_item_page_numbers_match_sql(
    dev_api: TestClient, db: psycopg.Connection, role: str
) -> None:
    sku, house = _one(db, _PICK[role])
    page = dev_api.get(f"/api/sku/{sku}?house={house}").json()
    # The newest snapshot of the sku's stream, and the sku's row in it.
    kind, ts = _one(
        db,
        "SELECT sn.kind, max(sn.ts) FROM snapshot sn WHERE sn.house_id = %s AND sn.kind ="
        " (SELECT s2.kind FROM sku_hour h JOIN snapshot s2 USING (snapshot_id)"
        "  WHERE h.house_id = %s AND h.sku_id = %s LIMIT 1) GROUP BY 1",
        house, house, sku,
    )  # fmt: skip
    assert page["kind"] == kind
    assert page["snapshot_ts"] == ts.isoformat().replace("+00:00", "Z")
    row = db.execute(
        "SELECT min_price, mkt_price, median_price, qty, n_auctions FROM sku_hour"
        " WHERE house_id = %s AND sku_id = %s AND ts = %s AND qty > 0",
        (house, sku, ts),
    ).fetchone()
    latest = page["latest"]
    if row is None:
        assert latest is None
    else:
        assert latest is not None
        got = tuple(latest[k] for k in ("min_price", "mkt_price", "median_price", "qty"))
        assert got == row[:4]
        assert latest["n_auctions"] == row[4]
    # Book: the levels sum to the listed quantity and start at the lowest price.
    book = dev_api.get(f"/api/sku/{sku}/book?house={house}&limit=200").json()
    qty, n, low = _one(
        db,
        "SELECT coalesce(sum(qty), 0), count(*), min(unit_price) FROM book_level"
        " WHERE house_id = %s AND sku_id = %s",
        house, sku,
    )  # fmt: skip
    assert (book["total_qty"], book["total"], book["min_price"]) == (qty, n, low)
    if row is not None:
        assert book["total_qty"] == row[3] and book["min_price"] == row[0]
    # Statistics: flow sums over seven days.
    sold, value, expired, cancelled, hours = _one(
        db,
        "SELECT coalesce(sum(sold_qty), 0), coalesce(sum(sold_value), 0),"
        " sum(expired_qty), sum(cancelled_qty), count(*) FROM sku_hour"
        " WHERE house_id = %s AND sku_id = %s AND ts > %s - interval '7 days' AND ts <= %s",
        house, sku, ts, ts,
    )  # fmt: skip
    s7 = page["stats"][0]
    assert (s7["sold_qty"], s7["sold_value"], s7["expired_qty"], s7["cancelled_qty"]) == (
        sold,
        value,
        expired,
        cancelled,
    )
    assert s7["n_hours"] == hours
    assert s7["sufficient"] is (s7["covered_hours"] >= 48)
    # History: every sku_hour row of the house, oldest first.
    hist = dev_api.get(f"/api/sku/{sku}/history?house={house}").json()
    mkts = [
        r[0]
        for r in db.execute(
            "SELECT mkt_price FROM sku_hour WHERE house_id = %s AND sku_id = %s ORDER BY ts",
            (house, sku),
        )
    ]
    assert [p["mkt_price"] for p in hist["points"]] == mkts
    # Houses: each house's market price and its net of that house's cut.
    houses = dev_api.get(f"/api/sku/{sku}/houses").json()["items"]
    for h in houses:
        want = db.execute(
            "SELECT l.mkt_price, x.cut_bps FROM house x LEFT JOIN sku_latest l"
            " ON l.house_id = x.house_id AND l.sku_id = %s WHERE x.house_id = %s",
            (sku, h["house_id"]),
        ).fetchone()
        assert want is not None
        assert h["mkt_price"] == want[0]
        if want[0] is not None:
            assert h["net_mkt_price"] == proceeds(want[0], want[1])
