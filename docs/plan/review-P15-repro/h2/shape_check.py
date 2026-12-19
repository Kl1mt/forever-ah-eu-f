"""Walks the JSON of the data endpoints on the dev copy: flags floats under money-like
keys and time strings without a Z."""
from __future__ import annotations

import re
import sys

sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")
from devclient import client

MONEY = re.compile(r"price|cost|profit|value|copper|^fv|proceeds|revenue|budget|total$|net_|break_even|capital|held|used|vendor")
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
flags: dict[str, set[str]] = {}


def walk(url: str, node, path: str = "") -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            walk(url, v, f"{path}.{k}")
    elif isinstance(node, list):
        for v in node[:50]:
            walk(url, v, path + "[]")
    elif isinstance(node, float):
        leaf = path.rsplit(".", 1)[-1].replace("[]", "")
        if MONEY.search(leaf):
            flags.setdefault(url.split("?")[0], set()).add(f"float money {path}={node}")
    elif isinstance(node, str) and TIME.match(node) and not node.endswith("Z"):
        flags.setdefault(url.split("?")[0], set()).add(f"time without Z {path}={node}")


with client() as c:
    sku = c.get("/api/market?limit=1").json()["items"][0]["sku_id"]
    gear = c.get("/api/market?limit=1&kind=gear").json()["items"][0]["sku_id"]
    urls = ["/api/market?limit=200", "/api/market?limit=200&house=117", "/api/items/search?q=ore", "/api/houses",
            "/api/market/classes", f"/api/sku/{sku}", f"/api/sku/{gear}", f"/api/sku/{sku}/history",
            f"/api/sku/{sku}/history?res=day", f"/api/sku/{sku}/history?res=hour&from=2026-10-01T00:00:00Z",
            f"/api/sku/{sku}/book?limit=200", f"/api/sku/{sku}/houses", f"/api/sparks?skus={sku},{gear}",
            "/api/watchlist", f"/api/sku/{sku}/seasonality", f"/api/sku/{sku}/forecast", f"/api/sku/{sku}/tooltip",
            "/api/opportunities", "/api/plan", "/api/crafting", "/api/help/values", f"/api/items/2589/recipes"]
    for u in urls:
        r = c.get(u)
        print(r.status_code, u, len(r.content), r.headers.get("server-timing"))
        if r.status_code == 200:
            walk(u, r.json())
    for u, fs in flags.items():
        for f in sorted(fs)[:12]:
            print("FLAG", u, f)
