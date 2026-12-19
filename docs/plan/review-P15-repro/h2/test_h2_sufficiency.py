"""H2: what the sku endpoints send for a sku with too little history (sku 2: two days)
and for one that never sells (sku 4). Printed; run with -s."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_api_analytics import client  # noqa: F401

pytestmark = pytest.mark.db
STAT_KEYS = ("fv", "fv_cons", "vol", "z", "slope_7d", "slope_14d", "sold_per_day", "gold_per_day",
             "sell_through", "days_of_supply", "avg_sale_price", "tier", "seas_kind", "seas_amp")


def test_print(client: TestClient) -> None:
    for sku in (2, 4, 1):
        d = client.get(f"/api/sku/{sku}").json()
        a = d["analytics"] or {}
        print(f"\nsku {sku} analytics:", {k: a.get(k) for k in STAT_KEYS}, "insufficient", a.get("insufficient"),
              "days_seen", a.get("days_seen"), "regime", a.get("regime"), "tradable", a.get("tradable"))
        lt = d["latest"] or {}
        print("  latest:", {k: lt.get(k) for k in ("covered_hours", "sold_per_day", "gold_per_day", "avg_sale_price",
                                                   "sell_through", "days_supply", "chg_24h", "chg_7d")})
        print("  stats:", [{k: s[k] for k in ("days", "covered_hours", "sold_qty", "sold_per_day", "sufficient")} for s in d["stats"]])
        row = next(r for r in client.get("/api/market?limit=200").json()["items"] if r["sku_id"] == sku)
        print("  market row:", {k: row.get(k) for k in ("fv", "z", "tier", "regime", "slope_7d", "seas_kind", "seas_amp",
                                                        "tradable", "insufficient", "sold_per_day", "days_supply")})
        f = client.get(f"/api/sku/{sku}/forecast").json()
        print("  forecast:", {"insufficient": f["insufficient"], "any_skill": f["any_skill"],
                              "horizons": [(h["h"], bool(h["model"]), bool(h["naive"]), h["skill"]) for h in f["horizons"]]})
        s = client.get(f"/api/sku/{sku}/seasonality").json()
        print("  seasonality:", {k: s[k] for k in ("kind", "amp", "consistency", "tradable", "buy_how")}, "effects", len(s["effects"]))
