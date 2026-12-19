"""Runs the heavy data endpoints on the private dev copy with 70 days of synthetic hourly
history; every SELECT the API sends is first run under EXPLAIN (ANALYZE, BUFFERS) with the
same parameters. Prints per endpoint each statement's time, and how it reads sku_hour:
number of partitions touched, node types, rows read."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")

import psycopg
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah.api import auth
from fah.api.app import _configure, create_app
from fah.config import Secret, Settings

URL = "postgresql://postgres@127.0.0.1:54329/fah_dev_h2"
PASSWORD = "correct horse battery staple"
LOG: list[dict[str, Any]] = []
ON = {"v": False}


def nodes(plan: dict[str, Any], out: list[dict[str, Any]]) -> None:
    out.append(plan)
    for p in plan.get("Plans", []):
        nodes(p, out)


class ExplainCursor(psycopg.Cursor[Any]):
    def execute(self, query: Any, params: Any = None, **kw: Any) -> Any:
        text = query if isinstance(query, str) else str(query)
        if ON["v"] and text.lstrip().upper().startswith(("SELECT", "WITH")):
            try:
                super().execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + text, params, **kw)
                row = self.fetchone()
                doc = (next(iter(row.values())) if isinstance(row, dict) else row[0])[0]
                ns: list[dict[str, Any]] = []
                nodes(doc["Plan"], ns)
                hour = [n for n in ns if str(n.get("Relation Name", "")).startswith("sku_hour")]
                LOG.append(
                    {
                        "sql": " ".join(text.split())[:150],
                        "ms": doc["Execution Time"] + doc["Planning Time"],
                        "plan_ms": doc["Planning Time"],
                        "parts": len({n["Relation Name"] for n in hour if n.get("Actual Loops", 0) > 0}),
                        "types": sorted({n["Node Type"] for n in hour if n.get("Actual Loops", 0) > 0}),
                        "seq": sorted({n["Relation Name"] for n in ns if n["Node Type"] == "Seq Scan"
                                       and n.get("Actual Loops", 0) > 0}),
                        "rows": sum(int(n.get("Actual Rows", 0) * n.get("Actual Loops", 1)
                                        + n.get("Rows Removed by Filter", 0) * n.get("Actual Loops", 1)) for n in hour),
                        "read": doc["Plan"].get("Shared Read Blocks", 0) + doc["Plan"].get("Shared Hit Blocks", 0),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                LOG.append({"sql": " ".join(text.split())[:150], "error": f"{type(exc).__name__}: {exc}"[:200]})
        return super().execute(query, params, **kw)


def main() -> None:
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("UPDATE app_user SET password_hash = %s, must_change_password = false WHERE username = 'admin'",
                     (auth.hash_password(PASSWORD),))
    settings = Settings(database_url=Secret(URL), data_dir=Path(tempfile.mkdtemp(prefix="h2-")),
                        app_password_hash=Secret(auth.hash_password(PASSWORD)), session_secret=Secret("s" * 48))
    pool = ConnectionPool(URL, min_size=1, max_size=2, kwargs={"autocommit": True, "cursor_factory": ExplainCursor},
                          configure=_configure, open=True)
    app = create_app(settings, pool=pool)
    app.state.rate = auth.RateLimit(10**9)
    with TestClient(app, base_url="https://testserver", headers={"X-Requested-With": "fah"}) as c:
        assert c.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
        top = c.get("/api/market?limit=200").json()["items"]
        sku = top[0]["sku_id"]
        gear = c.get("/api/market?limit=1&kind=gear").json()["items"][0]["sku_id"]
        ids = ",".join(str(r["sku_id"]) for r in top)
        urls = sys.argv[1:] or [
            "/api/market?limit=200", "/api/market?q=ore&sort=sold_per_day", "/api/market/classes",
            "/api/items/search?q=ore", "/api/items/search?q=" + "x" * 100,
            f"/api/sku/{sku}", f"/api/sku/{gear}", "/api/sku/1", f"/api/sku/{sku}?house=114",
            f"/api/sku/{sku}/history", f"/api/sku/{sku}/history?res=hour",
            f"/api/sku/{sku}/history?from=2026-12-09T00:00:00Z", f"/api/sku/{sku}/history?res=day",
            f"/api/sku/{sku}/history?from=2020-01-01T00:00:00Z&res=hour",
            f"/api/sku/{sku}/book", f"/api/sku/{sku}/houses", f"/api/sparks?skus={ids}",
            f"/api/sku/{sku}/seasonality", f"/api/sku/{sku}/forecast", f"/api/sku/{sku}/tooltip",
            "/api/watchlist", "/api/opportunities", "/api/plan", "/api/crafting", "/api/houses",
        ]
        for u in urls:
            LOG.clear()
            ON["v"] = True
            r = c.get(u.replace("SKU", str(sku)))
            ON["v"] = False
            shown = u if len(u) < 90 else u[:80] + "..."
            total = sum(x.get("ms", 0) for x in LOG)
            print(f"\n{r.status_code} {shown}  statements {len(LOG)}, explain total {total:.1f} ms, {len(r.content)} bytes")
            for x in LOG:
                if "error" in x:
                    print("   ERROR", x["error"], "|", x["sql"][:90])
                elif x["parts"] or x["ms"] > 3:
                    print(f"   {x['ms']:8.1f} ms (plan {x['plan_ms']:.1f}) sku_hour parts {x['parts']:2d} {x['types']} rows {x['rows']}"
                          f" buffers {x['read']} seq {x['seq']} | {x['sql'][:110]}")
    pool.close()


main()
