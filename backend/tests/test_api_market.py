"""P06 endpoints and `sku_latest` (spec 09 section 1, spec 02 section 2)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah.analytics.latest import refresh_all
from fah.api.app import create_app, make_pool
from fah.db.migrate import migrate
from tests.test_api import BASE, CSRF, PASSWORD, _settings

pytestmark = pytest.mark.db

T = datetime(2026, 12, 20, 12, 3, tzinfo=UTC)  # newest snapshot
HOURS = 60

# sku_id: (item_id, bonus_key, suffix, name, quality, class_id, subclass_id, commodity)
SKUS = {
    1: (100, "", None, "Runecloth", 1, 7, 5, True),
    2: (101, "", None, "Thorium Ore", 1, 7, 7, True),
    3: (200, "12724", "of the Falcon", "Severing Axe", 2, 2, 1, False),
    4: (200, "13003", "of the Bear", "Severing Axe", 2, 2, 1, False),
    5: (300, "", None, "Lonely Ring", 3, 4, 0, False),
    6: (400, "", None, "Unlisted Thing", 1, 15, 0, True),
}


def _snap(
    db: psycopg.Connection, house: int, kind: str, ts: datetime, prev: datetime | None
) -> int:
    row = db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, prev_ts, n_rows, processed_at,"
        " pipeline_version, flows_done) VALUES (%s, %s, %s, %s, 10, %s, 2, %s)"
        " RETURNING snapshot_id",
        (house, kind, ts, prev, ts, prev is not None),
    ).fetchone()
    assert row is not None
    return int(row[0])


def _hour(
    db: psycopg.Connection,
    house: int,
    sku: int,
    ts: datetime,
    sid: int,
    mkt: int | None,
    qty: int,
    sold: int = 0,
    expired: int = 0,
) -> None:
    db.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
        " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct,"
        " sold_qty, sold_value, sold_certain_qty, ambiguous_qty, cancelled_qty, expired_qty,"
        " new_qty, gap_minutes) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, 0, %s, %s, %s,"
        " %s, %s, 0, 0, 0, %s, 0, 60)",
        (
            house, sku, ts, sid, mkt and mkt - 10, mkt, mkt, qty, qty, qty, qty,
            sold, sold * (mkt or 0), expired,
        ),
    )  # fmt: skip


def seed(db: psycopg.Connection) -> None:
    """60 hourly snapshots on houses 111 and 114 (both streams); sku 1 listed every hour
    (mkt 10,000 + 10 per hour, 2 sold per hour), sku 2 at the newest snapshot and 26 h
    before (outside the 90-minute window), skus 3 and 4 two variants on 111, sku 5 only
    in the newest snapshot, sku 6 never listed."""
    for sku, (item, bonus, suffix, name, quality, cls, sub, com) in SKUS.items():
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
            " subclass_id, class_name, subclass_name, vendor_sell) VALUES"
            " (%s, %s, %s, 'ok', %s, %s, %s, %s, %s, 5) ON CONFLICT DO NOTHING",
            (item, name, com, quality, cls, sub, f"class {cls}", f"sub {sub}"),
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key, suffix_name) VALUES (%s, %s, %s, %s)",
            (sku, item, bonus, suffix),
        )
    db.execute("SELECT ensure_sku_hour_partition(%s)", (T,))
    db.execute("SELECT ensure_sku_hour_partition(%s)", (T - timedelta(hours=HOURS),))
    for house in (111, 114):
        prev: dict[str, datetime | None] = {"auctions": None, "commodities": None}
        for k in range(HOURS, -1, -1):
            ts = T - timedelta(hours=k)
            sid = {kind: _snap(db, house, kind, ts, prev[kind]) for kind in prev}
            prev = {kind: ts for kind in prev}
            i = HOURS - k  # 0 .. 60
            mult = 1 if house == 111 else 2
            _hour(db, house, 1, ts, sid["commodities"], (10_000 + 10 * i) * mult, 500,
                  sold=2 if i else 0, expired=1 if i else 0)  # fmt: skip
            if k in (0, 26):
                _hour(db, house, 2, ts, sid["commodities"], 2_000 if k else 2_200, 50)
            if house == 111:
                _hour(db, house, 3, ts, sid["auctions"], 50_000, 1)
                if k % 2 == 0:
                    _hour(db, house, 4, ts, sid["auctions"], 70_000, 2)
            if house == 111 and k == 0:
                _hour(db, house, 5, ts, sid["auctions"], 99_999, 1)
    for price, qty in ((10_480, 3), (10_490, 7), (11_000, 490)):
        db.execute("INSERT INTO book_level VALUES (111, 'commodities', 1, %s, %s, 1)", (price, qty))
    refresh_all(db)


@pytest.fixture
def mapi(db: psycopg.Connection, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    migrate(db)
    seed(db)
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


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, r.text
    return r.json()


# ---------------------------------------------------------------- sku_latest


def test_sku_latest_rows_and_comparison_prices(mapi: TestClient, db: psycopg.Connection) -> None:
    rows = {
        r[0]: r[1:]
        for r in db.execute(
            "SELECT sku_id, mkt_price, mkt_24h_ago, mkt_7d_ago, covered_hours, sold_per_day,"
            " kind FROM sku_latest WHERE house_id = 111"
        ).fetchall()
    }
    assert set(rows) == {1, 2, 3, 4, 5}  # 6 never listed
    # sku 1: 24 hours before the newest hour (i = 60) is i = 36; 7 days is out of range.
    assert rows[1][:3] == (10_600, 10_360, None)
    assert rows[1][3] == 60.0  # 60 transitions with flows
    assert rows[1][4] == pytest.approx(2 * 60 / 60 * 24)  # 120 sold in 60 h = 48 per day
    assert rows[1][5] == "commodities"
    # sku 2: the older row is 26 h back, 2 hours from the target: no comparison.
    assert rows[2][1] is None
    assert rows[3][5] == "auctions"


def test_refresh_replaces_the_stream(db: psycopg.Connection, mapi: TestClient) -> None:
    sid = _snap(db, 111, "commodities", T + timedelta(hours=1), T)
    _hour(db, 111, 2, T + timedelta(hours=1), sid, 2_100, 40)
    refresh_all(db)
    skus = {
        r[0]
        for r in db.execute(
            "SELECT sku_id FROM sku_latest WHERE house_id = 111 AND kind = 'commodities'"
        )
    }
    assert skus == {2}  # sku 1 is not in the newest commodities snapshot
    assert db.execute("SELECT count(*) FROM sku_latest WHERE kind = 'auctions'").fetchone() == (3,)


# ---------------------------------------------------------------- market


def test_market_default_house_sort_and_paging(mapi: TestClient) -> None:
    body = _get(mapi, "/api/market")
    assert body["house_id"] == 111 and body["total"] == 5
    assert body["snapshot_ts"] == "2026-12-20T12:03:00Z"
    # default sort: value listed (mkt x qty) descending
    assert [r["sku_id"] for r in body["items"]] == [1, 4, 2, 5, 3]
    r1 = body["items"][0]
    assert r1["name"] == "Runecloth" and r1["min_price"] == 10_590 and r1["qty"] == 500
    assert r1["chg_24h"] == pytest.approx((10_600 - 10_360) / 10_360)
    assert r1["chg_7d"] is None
    assert r1["days_supply"] == pytest.approx(500 / 48)
    page = _get(mapi, "/api/market?sort=name&order=asc&limit=2&offset=2")
    assert [r["name"] for r in page["items"]] == ["Severing Axe", "Severing Axe"]
    assert page["total"] == 5 and page["limit"] == 2 and page["offset"] == 2
    asc = _get(mapi, "/api/market?sort=mkt_price&order=asc")
    assert [r["mkt_price"] for r in asc["items"]] == [2_200, 10_600, 50_000, 70_000, 99_999]
    # NULLs last in both directions for sold per day
    desc = _get(mapi, "/api/market?sort=sold_per_day")
    assert desc["items"][0]["sku_id"] == 1
    asc = _get(mapi, "/api/market?sort=sold_per_day&order=asc")["items"]
    assert asc[0]["sold_per_day"] is not None and asc[-1]["sold_per_day"] is None
    assert _get(mapi, "/api/market?house=114")["total"] == 2


def test_market_filters(mapi: TestClient) -> None:
    def ids(q: str) -> list[int]:
        return sorted(r["sku_id"] for r in _get(mapi, "/api/market?" + q)["items"])

    assert ids("kind=commodity") == [1, 2]
    assert ids("kind=gear") == [3, 4, 5]
    assert ids("class=2") == [3, 4]
    assert ids("class=7&subclass=7") == [2]
    assert ids("quality=3") == [5]
    assert ids("q=axe") == [3, 4]
    assert ids("q=falcon") == [3]  # suffix names match too
    assert ids("q=100") == [1]  # digits match the item id
    assert ids("q=50%25") == []  # % is literal
    assert ids("min_sold=40") == [1]
    assert ids("watch=true") == []
    assert ids("q=nothing-like-this") == []


def test_market_bad_params(mapi: TestClient) -> None:
    assert _get(mapi, "/api/market?sort=bogus", 400)["error"].startswith("sort must be")
    _get(mapi, "/api/market?limit=201", 422)
    _get(mapi, "/api/market?limit=0", 422)
    _get(mapi, "/api/market?offset=-1", 422)
    _get(mapi, "/api/market?kind=pets", 422)
    assert "house must be" in _get(mapi, "/api/market?house=999", 400)["error"]
    assert _get(mapi, "/api/market?offset=50")["items"] == []


def test_market_classes(mapi: TestClient) -> None:
    body = _get(mapi, "/api/market/classes")
    by_id = {c["class_id"]: c for c in body["items"]}
    assert set(by_id) == {2, 4, 7}
    assert by_id[7]["n"] == 2 and len(by_id[7]["subclasses"]) == 2


# ---------------------------------------------------------------- search


def test_item_search(mapi: TestClient) -> None:
    body = _get(mapi, "/api/items/search?q=axe")
    assert [i["item_id"] for i in body["items"]] == [200]
    assert body["items"][0]["n_skus"] == 2
    assert body["items"][0]["sku_id"] == 4  # the most listed variant on the home house
    assert _get(mapi, "/api/items/search?q=101")["items"][0]["name"] == "Thorium Ore"
    assert _get(mapi, "/api/items/search?q=runeclth")["items"][0]["item_id"] == 100  # trigram
    exact = _get(mapi, "/api/items/search?q=Runecloth")["items"]
    assert exact[0]["item_id"] == 100
    assert _get(mapi, "/api/items/search?q=zzzzqqq")["items"] == []
    _get(mapi, "/api/items/search?q=", 422)
    _get(mapi, "/api/items/search", 422)
    _get(mapi, "/api/items/search?q=%20", 400)
    _get(mapi, "/api/items/search?q=a&limit=51", 422)


# ---------------------------------------------------------------- sku detail


def test_sku_detail(mapi: TestClient) -> None:
    body = _get(mapi, "/api/sku/1")
    assert body["sku"]["name"] == "Runecloth" and body["sku"]["vendor_sell"] == 5
    assert body["sku"]["vendor_refuses"] is False
    assert body["house"]["cut_bps"] == 500
    assert body["latest"]["mkt_price"] == 10_600
    assert body["snapshot_ts"] == "2026-12-20T12:03:00Z"
    s7, s30 = body["stats"]
    assert s7["days"] == 7 and s7["sufficient"]
    assert s7["sold_qty"] == 120 and s7["expired_qty"] == 60 and s7["n_hours"] == 61
    assert s7["sold_per_day"] == pytest.approx(48.0)
    assert s7["sell_through"] == pytest.approx(120 / 180)
    assert s30["covered_hours"] == 60.0
    assert [v["sku_id"] for v in body["variants"]] == [1]
    assert not body["watched"]


def test_sku_with_one_snapshot_and_unlisted(mapi: TestClient) -> None:
    one = _get(mapi, "/api/sku/5")
    assert one["latest"]["qty"] == 1 and one["latest"]["chg_24h"] is None
    assert one["stats"][0]["sufficient"] is False and one["stats"][0]["sold_per_day"] is None
    hist = _get(mapi, "/api/sku/5/history")
    assert len(hist["points"]) == 1
    none = _get(mapi, "/api/sku/6")
    assert none["latest"] is None and none["last_seen"] is None and none["kind"] is None
    assert _get(mapi, "/api/sku/6/history")["points"] == []
    assert _get(mapi, "/api/sku/6/book")["items"] == []
    gone = _get(mapi, "/api/sku/5?house=114")
    assert gone["latest"] is None and gone["stats"] != []


def test_sku_variants(mapi: TestClient) -> None:
    body = _get(mapi, "/api/sku/3")
    assert [(v["sku_id"], v["suffix_name"]) for v in body["variants"]] == [
        (4, "of the Bear"),
        (3, "of the Falcon"),
    ]


def test_unknown_sku_is_404(mapi: TestClient) -> None:
    for path in ("", "/history", "/book", "/houses"):
        assert _get(mapi, f"/api/sku/999999{path}", 404) == {"error": "no sku 999999"}
    _get(mapi, "/api/sku/abc", 422)


# ---------------------------------------------------------------- 7-day lines


def test_sparks_buckets_and_houses(mapi: TestClient) -> None:
    body = _get(mapi, "/api/sparks?skus=1,2,6,1")
    assert body["house_id"] == 111 and body["days"] == 7 and body["bucket_hours"] == 4
    s = body["series"]
    assert set(s) == {"1", "2"}  # sku 6 was never listed
    # sku 1: 61 hourly prices; the last bucket holds the 4 newest (10,570 to 10,600)
    assert s["1"][-1] == [41, 10_585]
    assert [b for b, _ in s["1"]] == list(range(26, 42))  # 60 h back: buckets 26 to 41
    assert s["1"][0] == [26, 10_000]  # the oldest hour alone in its bucket
    assert s["2"] == [[35, 2_000], [41, 2_200]]
    assert _get(mapi, "/api/sparks?skus=1&house=114")["series"]["1"][-1] == [41, 21_170]


def test_sparks_bad_params(mapi: TestClient) -> None:
    _get(mapi, "/api/sparks", 422)
    _get(mapi, "/api/sparks?skus=a", 400)
    _get(mapi, "/api/sparks?skus=,", 400)
    _get(mapi, "/api/sparks?skus=" + ",".join(map(str, range(1, 202))), 400)
    _get(mapi, "/api/sparks?skus=1&house=5", 400)


# ---------------------------------------------------------------- history


def test_history_hour_and_range(mapi: TestClient) -> None:
    body = _get(mapi, "/api/sku/1/history")
    assert body["res"] == "hour" and body["bucket_hours"] == 1
    pts = body["points"]
    assert len(pts) == 61 and pts[-1]["mkt_price"] == 10_600 and pts[-1]["sold_qty"] == 2
    frm = (T - timedelta(hours=5)).isoformat().replace("+00:00", "Z")
    part = _get(mapi, f"/api/sku/1/history?from={frm}")["points"]
    assert len(part) == 6
    _get(mapi, f"/api/sku/1/history?from={frm}&to={frm}", 400)
    _get(mapi, "/api/sku/1/history?res=week", 422)


def test_history_downsamples_long_ranges(mapi: TestClient) -> None:
    frm = (T - timedelta(hours=4000)).isoformat().replace("+00:00", "Z")
    body = _get(mapi, f"/api/sku/1/history?from={frm}&res=hour")
    assert body["bucket_hours"] == 2
    assert 30 <= len(body["points"]) <= 31
    total = sum(p["sold_qty"] or 0 for p in body["points"])
    assert total == 120  # flows are summed, not averaged


def test_history_day(mapi: TestClient, db: psycopg.Connection) -> None:
    from fah.analytics.rollup import rollup_range

    rollup_range(db, "2026-12-17", "2026-12-20")
    body = _get(mapi, "/api/sku/1/history?res=day")
    assert body["res"] == "day" and body["bucket_hours"] == 24
    days = [p["day"] for p in body["points"]]
    assert days == ["2026-12-18", "2026-12-19", "2026-12-20"]
    assert sum(p["sold_qty"] for p in body["points"]) == 120


# ---------------------------------------------------------------- book, houses


def test_book_levels_cumulative(mapi: TestClient) -> None:
    body = _get(mapi, "/api/sku/1/book")
    assert body["total"] == 3 and body["total_qty"] == 500 and body["min_price"] == 10_480
    # proceeds(11,031) = 11,031 - 551 = 10,480; proceeds(11,030) = 10,479 (spec 05 s. 2)
    assert body["cut_bps"] == 500 and body["break_even"] == 11_031
    lv = body["items"]
    assert [(x["unit_price"], x["cum_qty"]) for x in lv] == [
        (10_480, 3),
        (10_490, 10),
        (11_000, 500),
    ]
    assert lv[1]["cum_cost"] == 3 * 10_480 + 7 * 10_490
    desc = _get(mapi, "/api/sku/1/book?order=desc&limit=1")["items"]
    assert desc[0]["unit_price"] == 11_000 and desc[0]["cum_qty"] == 500
    assert _get(mapi, "/api/sku/1/book?offset=1&limit=1")["items"][0]["cum_qty"] == 10
    _get(mapi, "/api/sku/1/book?limit=201", 422)
    _get(mapi, "/api/sku/1/book?sort=qty", 422)


def test_houses_net_of_cut(mapi: TestClient) -> None:
    body = _get(mapi, "/api/sku/1/houses")
    by = {r["house_id"]: r for r in body["items"]}
    assert set(by) == {111, 114, 117}
    assert by[111]["mkt_price"] == 10_600 and by[111]["net_mkt_price"] == 10_070
    assert by[114]["mkt_price"] == 21_200 and by[114]["net_mkt_price"] == 20_140
    assert by[111]["net_min_price"] == 10_590 - 10_590 * 500 // 10_000
    assert by[117]["mkt_price"] is None and by[117]["net_mkt_price"] is None
    assert by[117]["cut_bps"] == 1500


# ---------------------------------------------------------------- watchlist


def test_watchlist(mapi: TestClient) -> None:
    assert _get(mapi, "/api/watchlist")["items"] == []
    r = mapi.put("/api/watchlist", json={"sku_id": 1, "note": "farm"})
    assert r.status_code == 200 and r.json()["house_id"] == 111
    assert mapi.put("/api/watchlist", json={"sku_id": 3, "house_id": 114}).status_code == 200
    assert mapi.put("/api/watchlist", json={"sku_id": 1, "note": "again"}).status_code == 200
    body = _get(mapi, "/api/watchlist")
    assert body["total"] == 2
    w1 = next(x for x in body["items"] if x["sku_id"] == 1)
    assert w1["note"] == "again" and w1["mkt_price"] == 10_600
    assert _get(mapi, "/api/watchlist?house=114")["items"][0]["mkt_price"] is None
    assert [x["sku_id"] for x in _get(mapi, "/api/market?watch=true")["items"]] == [1]
    assert _get(mapi, "/api/sku/1")["watched"] is True
    assert mapi.put("/api/watchlist", json={"sku_id": 999999}).status_code == 404
    assert mapi.put("/api/watchlist", json={"sku_id": "1"}).status_code == 422
    assert mapi.put("/api/watchlist", json={"sku_id": 1, "house_id": 999}).status_code == 400
    assert mapi.put("/api/watchlist", content=b"[").status_code == 400
    assert mapi.delete("/api/watchlist?sku_id=1").status_code == 200
    assert mapi.delete("/api/watchlist?sku_id=1").status_code == 404
    assert mapi.delete("/api/watchlist?sku_id=3&house=114").status_code == 200
    assert _get(mapi, "/api/watchlist")["total"] == 0
    _get(mapi, "/api/watchlist?sort=bogus", 400)


def test_stream_refresh_keeps_rates_until_the_rates_job(
    db: psycopg.Connection, mapi: TestClient
) -> None:
    from fah.analytics.latest import rates_due, refresh_stream, run_rates

    assert not rates_due(db, 111)
    nxt = T + timedelta(hours=1)
    sid = _snap(db, 111, "commodities", nxt, T)
    _hour(db, 111, 1, nxt, sid, 10_610, 498, sold=2)
    refresh_stream(db, 111, "commodities")
    row = db.execute(
        "SELECT ts, sold_per_day, rates_as_of FROM sku_latest WHERE house_id = 111 AND sku_id = 1"
    ).fetchone()
    assert row == (nxt, pytest.approx(48.0), T)  # new prices, the previous rates
    assert rates_due(db, 111) and not rates_due(db, 114)
    done = run_rates(db, (111, 114, 117))
    assert done["111"] == 4 and set(done) == {"111", "111_ms"}
    row = db.execute(
        "SELECT sold_per_day, covered_hours, rates_as_of FROM sku_latest"
        " WHERE house_id = 111 AND sku_id = 1"
    ).fetchone()
    assert row == (pytest.approx(122 / 61 * 24), 61.0, nxt)
    job = db.execute("SELECT status FROM job_run WHERE job = 'rates'").fetchall()
    assert job == [("ok",)]
    assert run_rates(db, (111, 114, 117)) == {}
