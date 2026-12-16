"""P07 task 6: statistics in the market table and sku detail, the seasonality and
forecast endpoints (spec 09 section 1), on a synthetic house."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah.analytics import rollup, stats_job
from fah.analytics.latest import refresh_all
from fah.api.app import create_app, make_pool
from fah.db.migrate import migrate
from tests import conftest
from tests.synth_house import SkuSpec, seed
from tests.test_api import BASE, CSRF, PASSWORD, _settings

pytestmark = pytest.mark.db

END = datetime(2026, 12, 21, 4, 3, tzinfo=UTC)  # Monday 05:03 realm time
SKUS = [
    SkuSpec(1, 40, 2_000_000, amp=0.10, sold_per_hour=2),  # tier A, weekly cycle
    SkuSpec(2, 2, 50_000, sold_per_hour=1),  # two days: no statistics
    SkuSpec(3, 14, 80_000, amp=0.05, drift=-0.01, sold_per_hour=1),  # daily cycle
    SkuSpec(4, 40, 3_000, noise=0.01, p_missing=0.1),  # flat, never sells
]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """Seeded once for the module: the job run takes a few seconds."""
    db_url = conftest.require_db_url()
    tmp = tmp_path_factory.mktemp("p07api")
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(db)
        for s in SKUS:
            db.execute(
                "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
                " subclass_id, class_name, subclass_name) VALUES"
                " (%s, %s, true, 'ok', 1, 7, 5, 'Trade Goods', 'Cloth')",
                (1000 + s.sku_id, f"Synth {s.sku_id}"),
            )
            db.execute(
                "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, '')",
                (s.sku_id, 1000 + s.sku_id),
            )
        seed(db, END, 41 * 24, SKUS)
        rollup.rollup_range(db, (END - timedelta(days=42)).date(), END.date(), pad_days=1)
        stats_job.run_house(db, 111, tmp)
        refresh_all(db)
    settings = _settings(tmp, db_url)
    pool: ConnectionPool = make_pool(settings, open_now=True)
    try:
        with TestClient(create_app(settings, pool=pool), base_url=BASE, headers=CSRF) as c:
            assert (
                c.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code
                == 200
            )
            yield c
    finally:
        pool.close()


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, r.text
    return r.json()


def test_market_rows_carry_statistics(client: TestClient) -> None:
    rows = {r["sku_id"]: r for r in _get(client, "/api/market?house=111")["items"]}
    assert set(rows) == {1, 2, 3, 4}
    a = rows[1]
    assert a["tier"] == "A" and a["seas_kind"] == "weekly" and a["tradable"] is True
    assert abs(a["fv"] - 2_000_000) / 2_000_000 < 0.03
    assert a["fv_cons"] < a["fv"] and isinstance(a["z"], float)
    assert a["regime"] == "flat" and a["insufficient"] == []
    two = rows[2]  # two days of data: no statistic shown
    assert two["fv"] is None and two["z"] is None and two["regime"] is None
    assert two["tier"] == "D" and two["tradable"] is False
    assert "fv" in two["insufficient"]
    assert rows[3]["regime"] in ("flat", "falling") and rows[3]["seas_kind"] == "daily"


def test_market_presets_filters_and_sorts(client: TestClient) -> None:
    def ids(q: str) -> list[int]:
        return [r["sku_id"] for r in _get(client, f"/api/market?house=111&{q}")["items"]]

    assert ids("cycle=weekly") == [1]
    assert ids("cycle=any&sort=seas_amp") == [1]  # sku 3's 0.10 amplitude is under the cut
    assert ids("tier=AB") == [1, 3]  # sku 3: 24 a day at 8 g
    assert set(ids("tier=CD")) == {2, 4}
    assert ids("max_z=-100") == []
    z = {r["sku_id"]: r["z"] for r in _get(client, "/api/market?house=111")["items"]}
    lo = min(v for v in z.values() if v is not None)
    assert 2 not in ids(f"max_z={lo + 1}")  # NULL z never passes
    # rows without the statistic sort last in both directions
    assert ids("sort=fv&order=asc")[-1] == 2
    assert ids("sort=fv&order=desc")[-1] == 2
    assert ids("sort=z&order=asc")[-1] == 2
    assert ids("sort=tier&order=asc")[0] == 1
    _get(client, "/api/market?house=111&tier=E", 422)
    _get(client, "/api/market?house=111&cycle=monthly", 422)


def test_sku_detail_analytics(client: TestClient) -> None:
    a = _get(client, "/api/sku/1?house=111")["analytics"]
    assert a["tier"] == "A" and a["regime"] == "flat" and a["seas_kind"] == "weekly"
    assert a["tradable"] is True and a["insufficient"] == []
    assert set(a["forecast_skill"]) == {"6", "24", "72", "168"}
    two = _get(client, "/api/sku/2?house=111")["analytics"]
    assert two["fv"] is None and two["z"] is None and two["regime"] is None
    assert {"fv", "vol", "z", "seasonality"} <= set(two["insufficient"])
    assert _get(client, "/api/sku/1?house=114")["analytics"] is None  # not on that house


def test_seasonality_endpoint(client: TestClient) -> None:
    w = _get(client, "/api/sku/1/seasonality?house=111")
    assert w["kind"] == "weekly" and w["cycle_hours"] == 168
    assert len(w["effects"]) == 168 and len(w["n"]) == 168
    assert abs(sum(w["effects"])) < 1e-3  # effects sum to zero
    assert 0 <= w["buy_how"] < 168 and 0 <= w["sell_how"] < 168
    assert 0.17 <= w["amp"] <= 0.21 and w["consistency"] > 0.9 and w["tradable"] is True
    d = _get(client, "/api/sku/3/seasonality?house=111")
    assert d["kind"] == "daily" and d["cycle_hours"] == 24 and 0 <= d["buy_how"] < 24
    assert d["tradable"] is False
    none = _get(client, "/api/sku/2/seasonality?house=111")
    assert none["kind"] is None and none["effects"] == [] and none["amp"] is None
    assert none["min_days"] == {"daily": 10, "weekly": 21}
    _get(client, "/api/sku/999/seasonality?house=111", 404)


def test_forecast_endpoint(client: TestClient) -> None:
    f = _get(client, "/api/sku/1/forecast?house=111")
    assert [x["h"] for x in f["horizons"]] == [6, 24, 72, 168]
    first = f["horizons"][0]
    as_of = datetime.fromisoformat(f["as_of"])
    assert datetime.fromisoformat(first["target_ts"]) == as_of + timedelta(hours=6)
    m, n = first["model"], first["naive"]
    assert m["p10"] < m["p25"] < m["p50"] < m["p75"] < m["p90"]
    assert n["p10"] < n["p90"]
    assert first["skill"] is False and f["any_skill"] is False  # no skill measured yet
    assert f["insufficient"] is False
    # two days: the level needs 12 points in 24 h and the quantiles pool residuals over
    # (house, tier D, class), which sku 4 fills (spec 06 section 5), so it has a forecast
    two = _get(client, "/api/sku/2/forecast?house=111")
    assert len(two["horizons"]) == 4 and two["any_skill"] is False
    other = _get(client, "/api/sku/1/forecast?house=114")
    assert other["as_of"] is None and other["horizons"] == [] and other["insufficient"] is True
