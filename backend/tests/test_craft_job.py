"""The crafting calculation job (spec 08 sections 3 and 4; P09 task 6)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.api import usersettings
from fah.db import users
from fah.db.migrate import migrate
from fah.strategy import craft_job
from fah.strategy.crafting import RecipeDef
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
    assert detail["recipes"] == 2
    # nobody has professions: only the shared run (owner 0)
    [run] = detail["runs"]
    assert run["owners"] == [0] and run["profitable"] == 1 and run["emitted"] == 1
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
        " max_buy_price, details->>'units', user_id, profile FROM opportunity WHERE active"
    ).fetchall()
    assert opp == [("craft", RECIPE, 5, 1950, 599, 893, 808, 120, "5", 0, None)]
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
    d = db.execute(
        "SELECT details FROM craft_calc WHERE recipe_id = %s AND user_id = 1", (RECIPE,)
    ).fetchone()
    assert d is not None
    r1 = d[0]["reagents"][0]
    # the shared run (users without professions) has no sub-crafts
    d0 = db.execute(
        "SELECT details FROM craft_calc WHERE recipe_id = %s AND user_id = 0", (RECIPE,)
    ).fetchone()
    assert d0 is not None and d0[0]["reagents"][0]["source"] == "ah"
    # R1 is smelted from 2 x R3 at 30: 60 each, so the walk reaches the market-share cap
    # of 12 crafts (36 R1, more than the book's 15)
    assert r1["source"] == "craft" and r1["recipe_id"] == SUB_RECIPE
    assert d[0]["stop"] == "market_share" and r1["qty"] == 36
    assert r1["options"] == {"craft": 2160}
    assert {s["item_id"] for s in d[0]["shopping"]} == {R2, R3}
    setting(db, "allow_subcraft", False)
    craft_job.run_house(db, 111, NOW)
    d = db.execute(
        "SELECT details FROM craft_calc WHERE recipe_id = %s AND user_id = 1", (RECIPE,)
    ).fetchone()
    assert d is not None and d[0]["reagents"][0]["source"] == "ah"


@pytest.mark.db
def test_profession_filter_on_opportunities(db: psycopg.Connection) -> None:
    migrate(db)
    seed_example(db, NOW)
    setting(db, "min_profit", 500)
    setting(db, "characters", [{"name": "A", "house_id": 111, "professions": [{"id": 171}]}])
    detail = craft_job.run_house(db, 111, NOW)
    runs = {tuple(r["owners"]): r for r in detail["runs"]}
    assert runs[(1,)]["emitted"] == 0 and runs[(0,)]["emitted"] == 1
    assert runs[(1,)]["stops"]["reject: profession not set"] == 1
    # The one opportunity is the shared run's (owner 0): the product, from R1 bought on
    # the auction house and R2 from the vendor. Without the profession nothing is
    # sub-crafted, so R3 is not on the list. (P15, area F: this line could not fail.)
    rows = db.execute(
        "SELECT o.user_id, o.recipe_id, s.item_id, o.details->'shopping'"
        " FROM opportunity o JOIN sku s USING (sku_id) WHERE o.active"
    ).fetchall()
    assert [r[:3] for r in rows] == [(0, RECIPE, PRODUCT)]
    assert {s["item_id"]: s["source"] for s in rows[0][3]} == {R1: "ah", R2: "vendor"}
    assert R3 not in {s["item_id"] for s in rows[0][3]}
    # the user's own run still lists the recipe; it only writes no opportunity
    assert db.execute(
        "SELECT best_qty, profit_total FROM craft_calc WHERE user_id = 1 AND recipe_id = %s",
        (RECIPE,),
    ).fetchone() == (5, 893)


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


def test_a_recipe_whose_cooldown_runs_makes_no_reagent() -> None:
    """A reagent that can be smelted, or transmuted once an hour: the transmute counts only when
    the user says that the cooldowns are up, with one craft now and one per hour after it."""
    cs = craft_job.CraftSettings({171: 300, 186: 300}, skills={171: [300], 186: [300]})
    smelt = RecipeDef(1, 186, "Smelt", 9, 1, 1, ((8, 1),))
    transmute = RecipeDef(2, 171, "Transmute", 9, 1, 1, ((7, 1),), cooldown_s=3_600)
    recipes = [transmute, smelt]
    assert craft_job.sub_crafts(recipes, cs, 2) == ({9: [smelt]}, {})
    ready = replace(cs, cooldowns_ready=True)
    assert craft_job.sub_crafts(recipes, ready, 2) == ({9: [transmute, smelt]}, {2: 49})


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
        d = db.execute(
            "SELECT details FROM craft_calc WHERE recipe_id = %s AND user_id = 1", (RECIPE,)
        ).fetchone()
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
        "SELECT best_qty, details->>'stop' FROM craft_calc WHERE recipe_id = %s AND user_id = 1",
        (RECIPE,),
    ).fetchone()
    assert row == (1, "cooldown")


@pytest.mark.db
def test_a_craft_is_not_sold_for_more_than_a_vendor_asks(
    db: psycopg.Connection,
) -> None:
    """Spec 01 section 6."""
    migrate(db)
    seed_example(db, NOW)
    setting(db, "min_profit", 500)

    def run() -> tuple[int, list[str]]:
        craft_job.run_house(db, 111, NOW)
        n = db.execute(
            "SELECT count(*) FROM opportunity WHERE active AND recipe_id = %s", (RECIPE,)
        ).fetchone()
        d = db.execute("SELECT details FROM craft_calc WHERE recipe_id = %s", (RECIPE,)).fetchone()
        assert n is not None and d is not None
        return n[0], d[0]["flags"]

    assert run() == (1, [])
    db.execute("INSERT INTO vendor_item (item_id, price) VALUES (%s, 600)", (PRODUCT,))
    assert run() == (1, ["vendor_sold"])  # planned at 599
    db.execute("UPDATE vendor_item SET price = 599 WHERE item_id = %s", (PRODUCT,))
    assert run() == (0, ["vendor_sold"])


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
        d = db.execute(
            "SELECT details FROM craft_calc WHERE recipe_id = %s AND user_id = 1", (RECIPE,)
        ).fetchone()
        assert d is not None
        n = db.execute(
            "SELECT count(*) FROM opportunity WHERE active AND strategy = 'craft' AND user_id = 1"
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
    runs = {tuple(r["owners"]): r for r in detail["runs"]}
    assert runs[(1,)]["stops"]["reject: skill too low"] == 1
    cs = craft_job.load_craft_settings(db, 1)
    assert cs.skills == {164: [270]}
    assert cs.able_for(164, 280) is False and cs.able_for(164, None) is True
    assert cs.able_for(197, 1) is None


@pytest.mark.db
def test_crafting_per_user(db: psycopg.Connection) -> None:
    """P09B task 5: one evaluation per distinct crafting setup; users without professions
    share owner 0; rows of owners no longer calculated on the house are removed."""
    migrate(db)
    seed_example(db, NOW)
    setting(db, "min_profit", 500)
    smith = [{"name": "A", "house_id": 111, "professions": [{"id": 164, "skill": 300}]}]
    for name in ("bob", "carol", "dave"):
        users.create_user(db, name, "x")
    setting(db, "characters", smith, user_id=1)
    setting(db, "characters", smith, user_id=2)  # bob: the same setup as the admin
    setting(db, "characters", smith, user_id=4)
    setting(db, "home_house", 114, user_id=4)  # dave crafts on 114, not here
    detail = craft_job.run_house(db, 111, NOW)
    assert sorted(r["owners"] for r in detail["runs"]) == [[0], [1, 2]]

    def source(owner: int) -> str | None:
        d = db.execute(
            "SELECT details FROM craft_calc WHERE house_id = 111 AND recipe_id = %s"
            " AND user_id = %s",
            (RECIPE, owner),
        ).fetchone()
        return None if d is None else str(d[0]["reagents"][0]["source"])

    assert (source(0), source(1), source(2), source(4)) == ("ah", "craft", "craft", None)
    owners = db.execute(
        "SELECT user_id FROM opportunity WHERE active AND strategy = 'craft' ORDER BY 1"
    ).fetchall()
    assert owners == [(0,), (1,), (2,)]
    # bob drops his professions: his rows go at the next full run; a one-user run of the
    # admin leaves everyone else alone
    setting(db, "characters", [], user_id=2)
    craft_job.run_user(db, 1)
    assert source(2) == "craft"
    assert craft_job.craft_due(db, 111)  # a one-user run is not the house's run
    craft_job.run_house(db, 111, NOW)
    assert (source(0), source(1), source(2)) == ("ah", "craft", None)
    assert craft_job.craft_owner(craft_job.load_craft_settings(db, 2), 2) == 0
    assert craft_job.craft_owner(craft_job.load_craft_settings(db, 1), 1) == 1


@pytest.mark.db
def test_a_character_crafts_on_its_own_house(db: psycopg.Connection) -> None:
    """Spec 08 section 2: goods do not cross the factions by mail, so a smith on the Horde makes
    nothing for the Alliance. Characters entered for Blackwater can trade on every house."""
    migrate(db)
    seed_example(db, NOW)
    recipe_item(db, 990101, "Plans: Synthetic Blade", 280)

    def smith(name: str, house: int, skill: int = 300) -> dict[str, object]:
        return {"name": name, "house_id": house, "professions": [{"id": 164, "skill": skill}]}

    def able(*chars: dict[str, object], home: int = 111) -> tuple[list[int | None], int | None]:
        setting(db, "characters", list(chars))
        setting(db, "home_house", home)
        cs = craft_job.load_craft_settings(db, 1)
        craft_job.run_house(db, 111, NOW)
        row = db.execute(
            "SELECT (details->>'characters')::int FROM opportunity"
            " WHERE active AND strategy = 'craft' AND user_id = 1"
        ).fetchone()
        return cs.skills.get(164, []), None if row is None else row[0]

    setting(db, "min_profit", 1)
    here, there, neutral = smith("A", 111), smith("H", 114, 290), smith("N", 117, 285)
    assert able(here, there) == ([300], 1)
    assert able(here, there, neutral) == ([300, 285], 2)
    assert able(smith("A", 111, 200), there) == ([200], None)  # the able one is elsewhere
    assert able(here, there, neutral, home=117) == ([300, 290, 285], None)  # 117 is not run here
    assert able(here, there, home=114) == ([290], None)
    # nobody on this house: as with no character entered, the shared run
    assert able(there) == ([], None)
    assert craft_job.craft_owner(craft_job.load_craft_settings(db, 1), 1) == 0
