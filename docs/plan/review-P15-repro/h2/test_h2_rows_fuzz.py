"""H2: the opportunity, plan and crafting endpoints with rows present and odd parameters;
prints every answer that is not 2xx or 4xx, and which answers carry `snapshot_ts`."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.craft_seed import PRODUCT, RECIPE
from tests.test_api_crafting import ctx  # noqa: F401
from tests.test_users import two  # noqa: F401

pytestmark = pytest.mark.db
BIG = str(10**30)


def _run(c: TestClient, urls: list[str]) -> list[str]:
    bad = []
    for u in urls:
        try:
            r = c.get(u)
            if r.status_code >= 500:
                bad.append(f"{r.status_code} {u} {r.text[:80]}")
        except Exception as exc:  # noqa: BLE001  (the test client re-raises server errors)
            bad.append(f"500 {u} raised {type(exc).__name__}: {str(exc)[:80]}")
    return bad


def test_opportunities_with_rows(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    a, b, _ = two
    assert b.put("/api/settings", json={"budget": 1, "risk_profile": "conservative"}).status_code == 200
    assert a.put("/api/settings", json={"budget": 9_000_000_000_000_000}).status_code in (200, 422)
    urls = [f"/api/opportunities?{q}" for q in (
        "", "sku=1", f"sku={BIG}", "sku=-1", "house=117", "min_conf=0", "min_conf=1", "strategy=dip",
        "strategy=cycle", "strategy=craft", "min_conf=1e-320", "sku=1&house=111&strategy=dip&min_conf=0.1",
    )] + ["/api/plan"]
    bad = _run(a, urls) + _run(b, urls)
    keys = {u: ("snapshot_ts" in a.get(u).json()) for u in ("/api/opportunities", "/api/plan")}
    print("snapshot_ts present:", keys)
    assert not bad, bad


def test_crafting_with_rows(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
    urls = [f"/api/crafting?{q}" for q in (
        "", "min_sold=inf", "min_sold=1e308", "min_sold=0", "profitable=true&basis=today", "mine=true",
        "q=%25", "q=_", "q=%5C", "q=" + "a" * 100, "profession=-1", f"profession={BIG}", "house=117",
        "house=114", "basis=today", "q=blade&min_sold=1&profitable=true&mine=false&basis=fair",
    )] + [f"/api/recipes/{RECIPE}?house={h}" for h in (111, 114, 117)] + [
        f"/api/items/{PRODUCT}/recipes?house={h}" for h in (111, 114, 117)
    ] + [f"/api/recipes/{BIG}", "/api/recipes/-1", "/api/items/-1/recipes", "/api/items/0/recipes"]
    bad = _run(c, urls)
    for u in ("/api/crafting", f"/api/recipes/{RECIPE}", f"/api/items/{PRODUCT}/recipes"):
        body = c.get(u).json()
        print(u, "snapshot_ts" in body, [k for k in body if "snap" in k or "computed" in k])
    assert not bad, bad
