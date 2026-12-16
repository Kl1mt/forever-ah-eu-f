"""The crafting calculation job (spec 08 sections 3 and 4; P09 task 6)."""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.api import usersettings
from fah.db import users
from fah.db.migrate import migrate
from fah.strategy import craft_job
from tests.craft_seed import PRODUCT, R1, R2, R3, RECIPE, SUB_RECIPE, seed_example

NOW = datetime(2026, 12, 16, 12, 3, tzinfo=UTC)


def setting(db: psycopg.Connection, key: str, value: object, user_id: int = 1) -> None:
    """Store a setting: user keys (P09B) for `user_id`, others installation-wide."""
    if key in usersettings.DEFAULTS:
        users.write_settings(db, user_id, {key: value})
        return
    db.execute(
        "INSERT INTO setting (key, value) VALUES (%s, %s)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, Jsonb(value)),
    )


@pytest.mark.db
def test_job_writes_calc_and_opportunity(db: psycopg.Connection) -> None:
    migrate(db)
    seed_example(db, NOW)
    setting(db, "min_profit", 500)
    detail = craft_job.run_house(db, 111, NOW)
    assert detail["recipes"] == 2 and detail["profitable"] == 1 and detail["emitted"] == 1
    row = db.execute(
        "SELECT cost_one, revenue_one, profit_one, best_qty, profit_total, profit_per_day,"
        " complete, details FROM craft_calc WHERE house_id = 111 AND recipe_id = %s",
        (RECIPE,),
    ).fetchone()
    assert row is not None
    assert row[:7] == (350, 570, 220, 5, 893, 447, True)
    d = row[7]
    assert d["product"]["price"] == 599 and d["stop"] == "incomplete"
    shop = {s["item_id"]: s for s in d["shopping"]}
    assert shop[R1] == {"item_id": R1, "source": "ah", "qty": 15, "cost": 1700, "limit": 120}
    assert shop[R2]["source"] == "vendor" and shop[R2]["qty"] == 5
    sub = db.execute(
        "SELECT best_qty, details->'flags' FROM craft_calc WHERE recipe_id = %s", (SUB_RECIPE,)
    ).fetchone()
    assert sub == (0, ["no_market"])
    assert d["today"] == {"price": 599, "revenue_one": 570, "profit_one": 220}
    # a no_market recipe still gets today's estimate: R1 listed from 100 -> 99, cut 4,
    # proceeds 95; two Synthetic Sand from a vendor at 30 cost 60
    today = db.execute(
        "SELECT details->'today' FROM craft_calc WHERE recipe_id = %s", (SUB_RECIPE,)
    ).fetchone()
    assert today == ({"price": 99, "revenue_one": 95, "profit_one": 35},)
    opp = db.execute(
        "SELECT strategy, recipe_id, qty, buy_cost, sell_price, exp_profit, cons_profit,"
        " max_buy_price, details->>'units' FROM opportunity WHERE active"
    ).fetchall()
    assert opp == [("craft", RECIPE, 5, 1950, 599, 893, 808, 120, "5")]
    # a second run replaces the rows and the opportunity
    craft_job.run_house(db, 111, NOW)
    assert db.execute("SELECT count(*) FROM opportunity WHERE active").fetchone() == (1,)
    assert db.execute("SELECT count(*) FROM craft_calc").fetchone() == (2,)


@pytest.mark.db
def test_subcraft_with_profession(db: psycopg.Connection) -> None:
    migrate(db)
    seed_example(db, NOW)
    setting(
        db,
        "characters",
        [{"name": "A", "house_id": 111, "professions": [{"id": 164, "skill": 300}]}],
    )
    craft_job.run_house(db, 111, NOW)
    d = db.execute("SELECT details FROM craft_calc WHERE recipe_id = %s", (RECIPE,)).fetchone()
    assert d is not None
    r1 = d[0]["reagents"][0]
    # R1 is smelted from 2 x R3 at 30: 60 each, so the walk reaches the market-share cap
    # of 12 crafts (36 R1, more than the book's 15)
    assert r1["source"] == "craft" and r1["recipe_id"] == SUB_RECIPE
    assert d[0]["stop"] == "market_share" and r1["qty"] == 36
    assert r1["options"] == {"craft": 2160}
    assert {s["item_id"] for s in d[0]["shopping"]} == {R2, R3}
    setting(db, "allow_subcraft", False)
    craft_job.run_house(db, 111, NOW)
    d = db.execute("SELECT details FROM craft_calc WHERE recipe_id = %s", (RECIPE,)).fetchone()
    assert d is not None and d[0]["reagents"][0]["source"] == "ah"


@pytest.mark.db
def test_profession_filter_on_opportunities(db: psycopg.Connection) -> None:
    migrate(db)
    seed_example(db, NOW)
    setting(db, "min_profit", 500)
    setting(db, "characters", [{"name": "A", "house_id": 111, "professions": [{"id": 171}]}])
    detail = craft_job.run_house(db, 111, NOW)
    assert detail["emitted"] == 0
    assert detail["stops"]["reject: profession not set"] == 1
    assert PRODUCT and R3  # names used by the seed


@pytest.mark.db
def test_flip_generation_keeps_craft_rows(db: psycopg.Connection) -> None:
    from fah.strategy import generate

    migrate(db)
    seed_example(db, NOW)
    setting(db, "min_profit", 500)
    craft_job.run_house(db, 111, NOW)
    generate.write(db, 111, NOW, NOW, [])
    assert db.execute(
        "SELECT count(*) FROM opportunity WHERE active AND strategy = 'craft'"
    ).fetchone() == (1,)
    assert craft_job.craft_due(db, 111)


@pytest.mark.db
def test_cooldown_recipes(db: psycopg.Connection) -> None:
    """Sub-crafts through a cooldown recipe only with cooldowns_ready and within the cap;
    a cooldown recipe's own quantity is capped."""
    migrate(db)
    seed_example(db, NOW)
    smith = {"name": "A", "house_id": 111, "professions": [{"id": 164}]}
    setting(db, "characters", [smith])

    def r1_source() -> str:
        craft_job.run_house(db, 111, NOW)
        d = db.execute("SELECT details FROM craft_calc WHERE recipe_id = %s", (RECIPE,)).fetchone()
        assert d is not None
        return str(d[0]["reagents"][0]["source"])

    db.execute("UPDATE recipe SET cooldown_s = 600 WHERE recipe_id = %s", (SUB_RECIPE,))
    assert r1_source() == "ah"  # cooldowns not up
    setting(db, "cooldowns_ready", True)
    assert r1_source() == "craft"  # 10 minutes: 289 crafts in two days, enough
    db.execute("UPDATE recipe SET cooldown_s = 342000 WHERE recipe_id = %s", (SUB_RECIPE,))
    assert r1_source() == "ah"  # 4 days: one craft, three R1 needed
    db.execute("UPDATE recipe SET cooldown_s = 342000 WHERE recipe_id = %s", (RECIPE,))
    craft_job.run_house(db, 111, NOW)
    row = db.execute(
        "SELECT best_qty, details->>'stop' FROM craft_calc WHERE recipe_id = %s", (RECIPE,)
    ).fetchone()
    assert row == (1, "cooldown")


def recipe_item(db: psycopg.Connection, item_id: int, name: str, skill: int) -> None:
    db.execute(
        "INSERT INTO item (item_id, name, status, class_id, source, skill_profession_id,"
        " skill_level) VALUES (%s, %s, 'ok', 9, 'blizzard', 164, %s)",
        (item_id, name, skill),
    )


@pytest.mark.db
def test_skill_check(db: psycopg.Connection) -> None:
    """Spec 08 section 2b: sub-crafts and the cooldown cap count only characters with the
    skill the recipe item names; an opportunity needs one able character."""
    migrate(db)
    seed_example(db, NOW)
    recipe_item(db, 990101, "Plans: Smelt Synthetic Ore", 250)
    recipe_item(db, 990102, "Plans: Smelt Synthetic Ore", 240)  # a second copy: lowest
    recipe_item(db, 990103, "Plans: Synthetic Blade", 280)
    assert db.execute(
        "SELECT recipe_id, required_skill FROM recipe_skill ORDER BY recipe_id"
    ).fetchall() == [(RECIPE, 280), (SUB_RECIPE, 240)]
    recipes = {r.recipe_id: r for r in craft_job.load_recipes(db)}
    assert recipes[SUB_RECIPE].required_skill == 240

    def run(skills: list[int | None]) -> tuple[str, int]:
        chars = [
            {"name": f"C{i}", "house_id": 111, "professions": [{"id": 164, "skill": s}]}
            for i, s in enumerate(skills)
        ]
        setting(db, "characters", chars)
        craft_job.run_house(db, 111, NOW)
        d = db.execute("SELECT details FROM craft_calc WHERE recipe_id = %s", (RECIPE,)).fetchone()
        assert d is not None
        n = db.execute(
            "SELECT count(*) FROM opportunity WHERE active AND strategy = 'craft'"
        ).fetchone()
        assert n is not None
        return str(d[0]["reagents"][0]["source"]), int(n[0])

    assert run([300])[0] == "craft"
    assert run([239])[0] == "ah"  # too low to smelt
    assert run([240])[0] == "craft"
    assert run([None])[0] == "craft"  # skill not entered
    assert run([239, 260])[0] == "craft"  # the alt can
    # the blade itself needs 280: with nobody at 280 no opportunity is emitted
    setting(db, "min_profit", 500)
    setting(db, "allow_subcraft", False)
    assert run([300])[1] == 1
    assert run([270])[1] == 0
    detail = craft_job.run_house(db, 111, NOW)
    assert detail["stops"]["reject: skill too low"] == 1
    cs = craft_job.load_craft_settings(db)
    assert cs.skills == {164: [270]}
    assert cs.able_for(164, 280) is False and cs.able_for(164, None) is True
    assert cs.able_for(197, 1) is None
