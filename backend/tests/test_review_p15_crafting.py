"""Regression tests for the recipe and crafting findings of the P15 review (area F of
docs/plan/review-P15.md)."""

# ruff: noqa: F811 - the API fixture `ctx` is imported, then named as a test argument

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah import worker
from fah.db import users
from fah.db.jobs import job
from fah.db.migrate import migrate
from fah.metadata import recipes as rl
from fah.strategy import craft_job, generate
from fah.strategy.generate import home_houses as real_home_houses
from tests.craft_seed import RECIPE, seed_example
from tests.test_api_crafting import _get, ctx  # noqa: F401 - fixture
from tests.test_craft_job import setting
from tests.test_recipes_load import fake_api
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


# ---------------------------------------------------------------- F-3


@pytest.mark.db
@pytest.mark.parametrize(
    "missing", ["/data/wow/profession/164", "/data/wow/profession/164/skill-tier/2938"]
)
def test_a_listed_document_that_is_missing_stops_the_refresh(
    db: psycopg.Connection, tmp_path: Path, missing: str
) -> None:
    """F-3: a 404 on a profession or skill-tier document that the API lists was read as
    "no tiers": the refresh replaced every recipe by nothing, dropped the craft results
    and ended `ok`, so the next try was a week later."""
    migrate(db)
    ov = tmp_path / "o.yaml"
    ov.write_text("recipes: {}\n")
    api = fake_api()
    n = rl.load(db, api.get, ov)["recipes"]
    db.execute(
        "INSERT INTO craft_calc (user_id, house_id, recipe_id, computed_at, complete)"
        " VALUES (0, 111, 1631, now(), true)"
    )
    del api[missing]  # the API answers 404
    with pytest.raises(rl.RecipeLoadError, match="listed but not found"), job(db, "recipes") as jr:
        jr.detail = rl.load(db, api.get, ov)
    # the recipes of the last good load and their results stay
    assert n > 0 and db.execute("SELECT count(*) FROM recipe").fetchone() == (n,)
    assert db.execute("SELECT count(*) FROM craft_calc").fetchone() == (1,)
    assert rl.recipes_due(db)  # a failed run: tried again at the next daily slot


@pytest.mark.db
def test_craft_opportunities_end_when_no_recipe_is_left(ctx: Ctx) -> None:
    """F-3 (follow-on): with no calculable recipe left after a refresh, the worker's
    crafting step returned before the run, so the craft opportunities of the last run
    stayed active."""
    c, conn = ctx
    assert len(_get(c, "/api/opportunities?strategy=craft")["rows"]) == 1
    rl.store(conn, {}, [])  # a refresh that found no recipe
    assert craft_rows(conn, 111) == (0, 1)
    craft_job.run_crafting(conn, 111, force=True)  # the worker, at the next snapshot
    assert craft_rows(conn, 111) == (0, 0)
    assert _get(c, "/api/opportunities?strategy=craft")["rows"] == []


# ---------------------------------------------------------------- F-4

SMITH = [{"name": "A", "house_id": 111, "professions": [{"id": 164, "skill": 300}]}]


def save_during_the_calculation(
    monkeypatch: pytest.MonkeyPatch, db: psycopg.Connection, save: Callable[[], int]
) -> None:
    """Run the worker's full run of house 111; while it calculates, `save()` stores a
    setting of the user it returns and the API recalculates that user at once."""
    real = craft_job.calculate
    saved: list[int] = []

    def calculate(*a: Any, **kw: Any) -> craft_job.Result:
        res = real(*a, **kw)
        if not saved:
            saved.append(save())
            monkeypatch.setattr(craft_job, "calculate", real)  # the API's own process
            craft_job.run_user(db, saved[0])
            monkeypatch.setattr(craft_job, "calculate", calculate)
        return res

    monkeypatch.setattr(craft_job, "calculate", calculate)
    craft_job.run_house(db, 111, NOW)
    assert saved


def r1_source(db: psycopg.Connection, owner: int) -> str | None:
    """How the owner's stored row of the example recipe gets its first reagent."""
    row = db.execute(
        "SELECT details->'reagents'->0->>'source' FROM craft_calc"
        " WHERE house_id = 111 AND recipe_id = %s AND user_id = %s",
        (RECIPE, owner),
    ).fetchone()
    return None if row is None else str(row[0])


@pytest.mark.db
def test_rows_of_a_user_who_becomes_an_owner_during_the_run_stay(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-4: the worker read the owners, calculated for seconds, then cleaned up with that
    list: a user who entered a first profession in between lost the rows the save had
    just written, and the Crafting page was empty until the next snapshot."""
    migrate(db)
    seed_example(db, NOW)
    users.create_user(db, "bob", "x")

    def save() -> int:
        setting(db, "characters", SMITH, user_id=2)
        return 2

    save_during_the_calculation(monkeypatch, db, save)
    assert r1_source(db, 2) == "craft"  # bob smelts the ore himself


@pytest.mark.db
def test_a_newer_result_is_not_overwritten_by_the_workers_run(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-4: the worker also wrote what it had calculated with the settings read at its
    start over the result of a save made in between (here: sub-crafts switched off)."""
    migrate(db)
    seed_example(db, NOW)
    setting(db, "characters", SMITH)

    def save() -> int:
        setting(db, "allow_subcraft", False)
        return 1

    save_during_the_calculation(monkeypatch, db, save)
    assert r1_source(db, 1) == "ah"  # the save's result, not the run's older "craft"
    assert r1_source(db, 0) == "ah"  # the shared run is written as before
