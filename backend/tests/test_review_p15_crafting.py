"""Regression tests for the recipe and crafting findings of the P15 review (area F of
docs/plan/review-P15.md)."""

# ruff: noqa: F811 - the API fixture `ctx` is imported, then named as a test argument

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah import worker
from fah.strategy import craft_job, generate
from fah.strategy.generate import home_houses as real_home_houses
from tests.craft_seed import RECIPE, seed_example
from tests.test_api_crafting import _get, ctx  # noqa: F401 - fixture
from tests.test_craft_job import setting
from tests.test_review_p15_collector import cycle, url  # noqa: F401 - fixtures

NOW = datetime.now(UTC).replace(microsecond=0)
Ctx = tuple[TestClient, psycopg.Connection]


def craft_rows(conn: psycopg.Connection, house: int) -> tuple[int, int]:
    """`craft_calc` rows and active craft opportunities on a house."""
    row = conn.execute(
        "SELECT (SELECT count(*) FROM craft_calc WHERE house_id = %s),"
        " (SELECT count(*) FROM opportunity WHERE active AND strategy = 'craft'"
        "  AND buy_house = %s)",
        (house, house),
    ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1])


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


# ---------------------------------------------------------------- F-2


@pytest.mark.db
def test_rows_of_a_house_nobody_calls_home_are_dropped(
    cycle: tuple[worker.Worker, list[str]], url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-2: the worker calculates only the home houses in use, so the house the last user
    left never had a next full run: its `craft_calc` rows and its active craft
    opportunity stayed for good and were still served."""
    w, _ = cycle
    monkeypatch.setattr(generate, "home_houses", real_home_houses)
    with psycopg.connect(url, autocommit=True) as conn:
        seed_example(conn, NOW)
        setting(conn, "min_profit", 500)
        craft_job.run_house(conn, 111, NOW)
        assert craft_rows(conn, 111) == (2, 1)
        assert w.run(once=True) == 0
        assert craft_rows(conn, 111) == (2, 1)  # still the home house: kept
        setting(conn, "home_house", 114)  # the only user moves to the Horde house
        assert generate.home_houses(conn) == [114]
        assert w.run(once=True) == 0  # the worker's next cycle
        assert craft_rows(conn, 111) == (0, 0)
