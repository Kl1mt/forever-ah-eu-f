"""Walks the JSON of the opportunity, plan and crafting endpoints on the seeded fixtures:
floats under money-like keys and time strings without a Z are printed (run with -s)."""

from __future__ import annotations

import re
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.craft_seed import PRODUCT, RECIPE
from tests.test_api_crafting import ctx  # noqa: F401
from tests.test_users import two  # noqa: F401

pytestmark = pytest.mark.db
MONEY = re.compile(r"price|cost|profit|value|copper|^fv|proceeds|revenue|budget|total$|net|break_even|capital|held|used|vendor|deposit|cut$|paid|basis")
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


def walk(node: Any, path: str, out: set[str]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, f"{path}.{k}", out)
    elif isinstance(node, list):
        for v in node:
            walk(v, path + "[]", out)
    elif isinstance(node, float):
        leaf = path.rsplit(".", 1)[-1].replace("[]", "")
        if MONEY.search(leaf):
            out.add(f"float under a money-like key {path} = {node}")
    elif isinstance(node, str) and TIME.match(node) and not node.endswith("Z"):
        out.add(f"time without Z {path} = {node}")


def test_opportunity_and_plan_shapes(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    a, b, _ = two
    assert b.put("/api/settings", json={"budget": 300_000, "risk_profile": "conservative"}).status_code == 200
    out: set[str] = set()
    for url in ("/api/opportunities", "/api/plan", "/api/sku/1", "/api/sku/1/houses", "/api/market"):
        r = b.get(url)
        assert r.status_code == 200, r.text
        walk(r.json(), url, out)
    print("\n".join(sorted(out)) or "no flags")
    keys = sorted(b.get("/api/opportunities").json()["rows"][0])
    print("row keys", keys)
    print("details", b.get("/api/opportunities").json()["rows"][0]["details"])


def test_crafting_shapes(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
    out: set[str] = set()
    for url in ("/api/crafting", "/api/crafting?basis=today&profitable=true", f"/api/recipes/{RECIPE}",
                f"/api/items/{PRODUCT}/recipes", "/api/opportunities", "/api/plan"):
        r = c.get(url)
        assert r.status_code == 200, r.text
        walk(r.json(), url, out)
        print(url, len(r.content))
    print("\n".join(sorted(out)) or "no flags")
