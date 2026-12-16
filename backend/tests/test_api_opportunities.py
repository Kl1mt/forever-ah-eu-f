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
from fah.strategy import generate
from tests import conftest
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


def test_opportunities_list_and_filters(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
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
