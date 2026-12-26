"""P08 task 7: `/api/opportunities` and `/api/plan`."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fah.api.app import create_app, make_pool
from fah.backtest import track
from fah.strategy import generate
from tests import conftest
from tests.backtest_runs import group, store_run
from tests.test_api import BASE, CSRF, PASSWORD, _settings
from tests.test_generate import NOW, _seed

pytestmark = pytest.mark.db


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[tuple[TestClient, psycopg.Connection]]:
    db_url = conftest.require_db_url()
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        _seed(db)
        generate.run_house(db, 111, NOW)
        pool: ConnectionPool = make_pool(_settings(tmp_path, db_url), open_now=True)
        try:
            with TestClient(
                create_app(_settings(tmp_path, db_url), pool=pool), base_url=BASE, headers=CSRF
            ) as c:
                assert (
                    c.post(
                        "/api/login", json={"username": "admin", "password": PASSWORD}
                    ).status_code
                    == 200
                )
                yield c, db
        finally:
            pool.close()


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, r.text
    return r.json()


def _trade_blackwater(c: TestClient, on: bool = True) -> None:
    assert c.put("/api/settings", json={"trade_blackwater": on}).status_code == 200


def test_blackwater_is_left_out_until_the_user_trades_there(
    ctx: tuple[TestClient, psycopg.Connection],
) -> None:
    """Setting `trade_blackwater` (spec 07 section 4), off by default: no route, no vendor
    flip on 117, in the list, the plan and the Item page's rows; no new run is needed."""
    c, db = ctx
    db.execute("INSERT INTO book_level VALUES (117, 'auctions', 5, 100, 40, 1)")
    generate.run_house(db, 117, NOW)
    c.put("/api/settings", json={"budget": 10_000_000})

    def houses(url: str, key: str) -> set[tuple[str, int, int]]:
        return {(r["strategy"], r["buy_house"], r["sell_house"]) for r in _get(c, url)[key]}

    home = {("dip", 111, 111), ("vendor", 111, 111)}
    away = {("route", 111, 117), ("vendor", 117, 117)}
    d = _get(c, "/api/opportunities")
    assert d["settings"]["trade_blackwater"] is False and d["houses"] == [111]
    assert d["counts"] == {"dip": 1, "vendor": 1}
    assert houses("/api/opportunities", "rows") == home
    assert houses("/api/plan", "buys") <= home
    assert _get(c, "/api/opportunities?sku=6")["rows"] == []
    assert _get(c, "/api/opportunities?house=117")["rows"] == []
    _trade_blackwater(c)
    d = _get(c, "/api/opportunities")
    assert d["settings"]["trade_blackwater"] is True and d["houses"] == [111, 117]
    assert houses("/api/opportunities", "rows") == home | away
    assert ("route", 111, 117) in houses("/api/plan", "buys")
    _trade_blackwater(c, False)
    assert houses("/api/opportunities", "rows") == home
    # Blackwater as the home house needs no switch
    c.put("/api/settings", json={"home_house": 117})
    assert _get(c, "/api/opportunities")["houses"] == [117]
    _trade_blackwater(c)  # and means nothing there
    d = _get(c, "/api/opportunities")
    assert d["houses"] == [117] and d["settings"]["trade_blackwater"] is False
    assert houses("/api/opportunities", "rows") == {("vendor", 117, 117)}
    assert c.put("/api/settings", json={"trade_blackwater": 1}).status_code == 422


def test_opportunities_list_and_filters(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
    _trade_blackwater(c)
    d = _get(c, "/api/opportunities")
    assert d["counts"] == {"dip": 1, "route": 1, "vendor": 1}
    assert [r["strategy"] for r in d["rows"]] == sorted(
        [r["strategy"] for r in d["rows"]],
        key=lambda s: -next(x["score"] for x in d["rows"] if x["strategy"] == s),
    )
    dip = next(r for r in d["rows"] if r["strategy"] == "dip")
    assert dip["name"] == "Item 1" and dip["qty"] == 60 and dip["max_buy_price"] == 826
    assert dip["details"]["duration"] in (120, 480, 1440)
    assert d["settings"]["profile"] == "balanced" and d["settings"]["budget"] is None
    snaps = {s["house_id"]: s for s in d["snapshots"]}
    assert snaps[111]["stale"] is (snaps[111]["age_minutes"] >= 75)
    assert [r["sku_id"] for r in _get(c, "/api/opportunities?strategy=vendor")["rows"]] == [5]
    assert [r["sku_id"] for r in _get(c, "/api/opportunities?sku=6")["rows"]] == [6]
    assert _get(c, "/api/opportunities?house=117")["rows"][0]["strategy"] == "route"
    assert _get(c, "/api/opportunities?min_conf=1.0")["rows"][0]["strategy"] == "vendor"
    _get(c, "/api/opportunities?strategy=snipe", 400)
    _get(c, "/api/opportunities?house=999", 400)


def test_plan_needs_budget(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
    d = _get(c, "/api/plan")
    assert d["needs_budget"] is True and d["buys"] == []
    assert d["crafts"] == [] and d["sells"] == []
    assert d["addon_ts"] is None  # P18: with records of the addon in test_ledger_api.py


def test_plan_fits_budget_and_class_cap(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, db = ctx
    db.execute(
        "UPDATE user_setting SET value = %s WHERE user_id = 1 AND key = 'budget'", (Jsonb(100_000),)
    )
    d = _get(c, "/api/plan")
    assert d["needs_budget"] is False
    t = d["totals"]
    # every seeded item is class 7: the class holds at most half the budget
    assert t["capital"] <= 50_000
    assert t["capital"] == sum(b["buy_cost"] for b in d["buys"])
    assert t["exp_profit"] == sum(b["exp_profit"] for b in d["buys"])
    assert len({b["sku_id"] for b in d["buys"]}) == len(d["buys"])
    for b in d["buys"]:
        assert b["name"].startswith("Item ")
        assert b["qty"] > 0 and b["buy_cost"] <= b["qty"] * b["max_buy_price"]
    # the best-scoring opportunity is taken first, re-planned when it does not fit
    first = d["buys"][0]
    assert first["replanned"] or first["buy_cost"] <= 50_000


# -- P16: the track record on the rows, the Model page's endpoints --------------------------


def test_rows_carry_the_track_record_of_the_users_profile(
    ctx: tuple[TestClient, psycopg.Connection],
) -> None:
    c, db = ctx
    _trade_blackwater(c)
    assert all(r["track"] is None for r in _get(c, "/api/opportunities")["rows"])
    store_run(
        db, [group("dip", "A", 60, 45, 0.3), group("route", "A", 9, 9, 0.5)], prelim=True,
        blackwater=True,
    )  # fmt: skip
    store_run(db, [group("dip", "A", 1, 1, 0.3)])  # a run without Blackwater is not theirs
    store_run(db, [group("dip", "A", 99, 0, 0.1)], profile="aggressive")
    rows = {r["strategy"]: r for r in _get(c, "/api/opportunities")["rows"]}
    tier = rows["dip"]["details"]["tier"]
    assert tier == "A"
    assert rows["dip"]["track"] == {
        "closed": 60, "hits": 45, "open": 2, "overdue": 0, "enough": True, "days": 8.0,
        "preliminary": True,
    }  # fmt: skip
    assert rows["route"]["track"]["enough"] is False
    assert rows["vendor"]["track"] is None  # no vendor group in that run
    c.put("/api/settings", json={"budget": 10_000_000})
    plan = _get(c, "/api/plan")
    assert {r["strategy"]: r["track"] and r["track"]["closed"] for r in plan["buys"]}["dip"] == 60


def test_a_strategy_switched_off_is_not_generated(
    ctx: tuple[TestClient, psycopg.Connection],
) -> None:
    c, db = ctx
    _trade_blackwater(c)
    before = {r["strategy"]: r["confidence"] for r in _get(c, "/api/opportunities")["rows"]}
    groups = [group("dip", "A", 40, 12, -0.02), group("route", "A", 60, 27, 0.3)]
    store_run(db, groups, blackwater=True)
    assert track.apply(db, 111) == [] and track.apply(db, 111, True) == ["balanced"]
    generate.run_house(db, 111, NOW)
    after = {r["strategy"]: r["confidence"] for r in _get(c, "/api/opportunities")["rows"]}
    assert set(before) == {"dip", "route", "vendor"} and set(after) == {"route", "vendor"}
    assert after["route"] == pytest.approx(before["route"] * 0.75)  # 27 of 60: 0.45 / 0.6
    q = _get(c, "/api/model-quality")
    assert q["track"]["applied"]["balanced"]["factors"]["dip:A"]["off"] is True
    assert q["track"]["newest"]["balanced"]["preliminary"] is False


def test_backtests_are_listed_and_served(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, db = ctx
    assert _get(c, "/api/backtests") == {"rows": [], "outdated": 0}
    q = _get(c, "/api/model-quality")
    assert q["forecast"]["houses"] == [] and q["sales_check"]["enough"] is False
    assert q["parameters"]["min_roi"]["conservative"] == 0.25
    total = {"trades": 4, "closed": 3, "profit": 5}
    a = store_run(db, [], total=total, equity=[[str(i), i, 0] for i in range(1300)])
    old = store_run(db, [], simulator=1)
    b = store_run(db, [], changed={"competition": 2.0})
    d = _get(c, "/api/backtests")
    assert [(r["run_id"], r["standard"]) for r in d["rows"]] == [(b, False), (a, True)]
    assert d["outdated"] == 1 and d["rows"][1]["total"] == total
    r = _get(c, f"/api/backtests/{a}")
    equity = r["metrics"]["equity"]
    assert equity[0][1] == 0 and equity[-1][1] == 1299 and len(equity) == 434
    assert r["min_trades"] == 30 and r["metrics"]["calibration"]["duration"] == []
    _get(c, f"/api/backtests/{old}", 404)
    _get(c, "/api/backtests/999", 404)
    _get(c, "/api/backtests/0", 422)
