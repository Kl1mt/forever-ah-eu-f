"""Spec 09 section 1 against the answers on the dev copy: snapshot_ts, paging fields,
status codes of an unknown sort and an unknown house."""
import sys
sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")
from devclient import client
with client() as c:
    sku = c.get("/api/market?limit=1").json()["items"][0]["sku_id"]
    for u in ["/api/market", "/api/market/classes", "/api/items/search?q=ore", f"/api/sku/{sku}", f"/api/sku/{sku}/history",
              f"/api/sku/{sku}/book", f"/api/sku/{sku}/houses", f"/api/sparks?skus={sku}", "/api/watchlist",
              f"/api/sku/{sku}/seasonality", f"/api/sku/{sku}/forecast", "/api/opportunities", "/api/plan", "/api/crafting",
              "/api/houses"]:
        b = c.get(u).json()
        print(f"{u:40s} snapshot_ts={'snapshot_ts' in b!s:5s} paging={all(k in b for k in ('items', 'total', 'limit', 'offset'))!s:5s}"
              f" keys={[k for k in b if k in ('snapshot', 'snapshots', 'as_of', 'computed_at', 'rows', 'items')]}")
    for u in ["/api/watchlist?house=999", f"/api/sku/{sku}/book?sort=qty", "/api/market?sort=qty2", "/api/market?house=999",
              "/api/opportunities?limit=5&offset=0&sort=score", "/api/crafting?limit=1", "/api/market?limit=201",
              "/api/items/search?q=ore&limit=51", f"/api/sku/{sku}/history?from=2026-12-15T10:00:00%2B02:00"]:
        r = c.get(u)
        extra = ""
        if "history" in u:
            extra = str({k: r.json()[k] for k in ("from", "to", "res")})
        if "limit=5" in u or "limit=1" == u[-7:]:
            extra = f"rows={len(r.json().get('rows', []))}"
        print(r.status_code, u, extra, r.text[:70].replace("\n", " ") if r.status_code >= 400 else "")
