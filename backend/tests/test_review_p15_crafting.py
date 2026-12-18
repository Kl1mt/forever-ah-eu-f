"""Regression tests for the recipe and crafting findings of the P15 review (area F of
docs/plan/review-P15.md)."""

# ruff: noqa: F811 - the API fixture `ctx` is imported, then named as a test argument

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.strategy import craft_job
from tests.craft_seed import RECIPE
from tests.test_api_crafting import _get, ctx  # noqa: F401 - fixture

NOW = datetime.now(UTC).replace(microsecond=0)
Ctx = tuple[TestClient, psycopg.Connection]


# ---------------------------------------------------------------- F-1


@pytest.mark.db
def test_recipe_page_opportunity_follows_the_users_profile(ctx: Ctx) -> None:
    """F-1: the recipe page showed the owner's craft opportunity without the user's
    profile filter (spec 08 section 4), so a tier C product was "in today's
    recommendations" for a balanced user whose feed and plan did not list it."""
    c, conn = ctx
    conn.execute("UPDATE sku_stats SET tier = 'C'")
    craft_job.run_house(conn, 111, NOW)
    assert _get(c, "/api/settings")["settings"]["risk_profile"] == "balanced"  # tiers A and B
    assert _get(c, "/api/opportunities?strategy=craft")["rows"] == []
    assert _get(c, "/api/plan")["crafts"] == []
    assert _get(c, f"/api/recipes/{RECIPE}")["opportunity"] is None
    # a profile that allows tier C lists it in the feed and on the page alike
    assert c.put("/api/settings", json={"risk_profile": "aggressive"}).status_code == 200
    [row] = _get(c, "/api/opportunities?strategy=craft")["rows"]
    assert _get(c, f"/api/recipes/{RECIPE}")["opportunity"]["opp_id"] == row["opp_id"]
