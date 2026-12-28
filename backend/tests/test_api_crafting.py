"""P09 task 7: `/api/crafting`, `/api/recipes/{id}`, `/api/items/{id}/recipes`, the plan's
craft list."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fah.api.app import create_app, make_pool
from fah.db.migrate import migrate
from fah.strategy import cooldowns, craft_job
from tests import conftest
from tests.craft_seed import PRODUCT, R1, R2, RECIPE, SUB, SUB_RECIPE, seed_example
from tests.test_api import BASE, CSRF, PASSWORD, _settings
from tests.test_craft_job import setting

pytestmark = pytest.mark.db
NOW = datetime.now(UTC).replace(microsecond=0)


@pytest.fixture
def ctx(tmp_path: Path) -> Iterator[tuple[TestClient, psycopg.Connection]]:
    db_url = conftest.require_db_url()
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(db)
        seed_example(db, NOW)
        setting(db, "min_profit", 500)
        craft_job.run_house(db, 111, NOW)
        pool: ConnectionPool = make_pool(_settings(tmp_path, db_url), open_now=True)
        try:
            with TestClient(
                create_app(_settings(tmp_path, db_url), pool=pool), base_url=BASE, headers=CSRF
            ) as c:
                assert (
                    c.post(
                        "/api/login", json={"username": "admin", "password": PASSWORD}
                    ).status_code
                    == 200
                )
                yield c, db
        finally:
            pool.close()


def _hours(ago: float) -> datetime:
    return NOW - timedelta(hours=ago)


def _iso(ago: float) -> str:
    return _hours(ago).isoformat()


def _time(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, r.text
    return r.json()


def test_recipe_table(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, db = ctx
    d = _get(c, "/api/crafting")
    assert d["house"] == 111 and [p["name"] for p in d["professions"]] == ["Blacksmithing"]
    rows = {r["recipe_id"]: r for r in d["rows"]}
    blade = rows[RECIPE]
    assert blade["name"] == "Synthetic Blade" and blade["profession"] == "Blacksmithing"
    assert (blade["cost_one"], blade["profit_one"], blade["best_qty"], blade["profit_total"]) == (
        350,
        220,
        5,
        893,
    )
    assert blade["sell_price"] == 599 and blade["sold_per_day"] == 30 and blade["tier"] == "A"
    assert rows[SUB_RECIPE]["flags"] == ["no_market"]
    assert d["rows"][0]["recipe_id"] == RECIPE  # by total profit
    assert [r["recipe_id"] for r in _get(c, "/api/crafting?profitable=true")["rows"]] == [RECIPE]
    assert _get(c, "/api/crafting?mine=true")["rows"] == []
    # today's prices: the no-market smelt recipe has a profit and counts as profitable
    today = _get(c, "/api/crafting?basis=today&profitable=true")["rows"]
    assert [(r["recipe_id"], r["today_price"], r["today_profit"]) for r in today] == [
        (RECIPE, 599, 220),
        (SUB_RECIPE, 99, 35),
    ]
    setting(db, "characters", [{"name": "A", "house_id": 111, "professions": [{"id": 164}]}])
    assert _get(c, "/api/crafting")["rows"] == []  # the user's own run has not run yet
    craft_job.run_house(db, 111, NOW)
    assert len(_get(c, "/api/crafting?mine=true")["rows"]) == 2
    assert len(_get(c, "/api/crafting?profession=171")["rows"]) == 0
    assert [r["recipe_id"] for r in _get(c, "/api/crafting?q=smelt")["rows"]] == [SUB_RECIPE]
    assert [r["recipe_id"] for r in _get(c, "/api/crafting?min_sold=10")["rows"]] == [RECIPE]
    _get(c, "/api/crafting?house=999", 400)
    assert rows[SUB_RECIPE]["today_revenue"] == 95
    _get(c, "/api/crafting?basis=week", 422)


def test_recipe_detail(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
    d = _get(c, f"/api/recipes/{RECIPE}")
    assert d["recipe"]["name"] == "Synthetic Blade" and d["product"]["name"] == "Synthetic Blade"
    reag = {g["item_id"]: g for g in d["reagents"]}
    assert reag[R1]["qty"] == 3 and reag[R1]["item"]["min_price"] == 100
    assert [m["recipe_id"] for m in reag[R1]["made_by"]] == [SUB_RECIPE]
    assert reag[R2]["item"]["vendor_price"] == 50
    calc = d["calc"]
    assert calc["best_qty"] == 5 and len(calc["details"]["curve"]) == 6
    assert {s["item_id"]: s["qty"] for s in calc["details"]["shopping"]} == {R1: 15, R2: 5}
    assert d["opportunity"]["qty"] == 5 and d["opportunity"]["cons_profit"] == 808
    pb = d["payback"]
    assert pb["name"] == "Recipe: Synthetic Blade" and pb["min_price"] == 5000
    assert pb["crafts_to_pay_back"] == 23  # ceil(5000 / 220)
    assert str(PRODUCT) in d["items"]
    _get(c, "/api/recipes/1", 404)


def test_item_recipes(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, _ = ctx
    d = _get(c, f"/api/items/{R1}/recipes")
    assert [r["recipe_id"] for r in d["made_by"]] == [SUB_RECIPE]
    assert [(r["recipe_id"], r["qty"]) for r in d["used_in"]] == [(RECIPE, 3)]
    assert d["used_in"][0]["product_name"] == "Synthetic Blade"
    assert d["used_in"][0]["profit_total"] == 893
    p = _get(c, f"/api/items/{PRODUCT}/recipes")
    assert [r["recipe_id"] for r in p["made_by"]] == [RECIPE] and p["used_in"] == []
    assert d["teaches"] == [] and p["teaches"] == []
    # the recipe item "Recipe: Synthetic Blade" teaches the recipe: 5,000 / 220 -> 23 crafts
    t = _get(c, f"/api/items/{SUB}/recipes")["teaches"]
    assert [(x["recipe_id"], x["min_price"], x["crafts_to_pay_back"]) for x in t] == [
        (RECIPE, 5000, 23)
    ]


def test_plan_lists_crafts(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    c, db = ctx
    setting(db, "budget", 1_000_000)
    d = _get(c, "/api/plan")
    assert d["buys"] == [] and [r["recipe_id"] for r in d["crafts"]] == [RECIPE]
    assert d["totals"]["capital"] == 1950
    o = _get(c, "/api/opportunities?strategy=craft")
    assert o["counts"] == {"craft": 1} and o["rows"][0]["details"]["recipe"] == "Synthetic Blade"
    shop = {s["item_id"]: s for s in o["rows"][0]["details"]["shopping"]}
    assert shop[R1]["name"] == "Synthetic Ore" and shop[R1]["sku_id"] is not None
    assert shop[R2]["name"] == "Synthetic Flux" and shop[R2]["source"] == "vendor"
    assert d["crafts"][0]["details"]["shopping"][0]["name"] is not None


def test_the_plan_uses_a_shared_cooldown_once(
    ctx: tuple[TestClient, psycopg.Connection], monkeypatch: pytest.MonkeyPatch
) -> None:
    """From the recipe to the plan: the group is on the recipe page and in the stored row,
    and a second craft of the same group is left out of the plan, not out of Flips."""
    c, db = ctx
    monkeypatch.setattr(craft_job, "cooldown_groups", lambda: {RECIPE: "transmute"})
    db.execute("UPDATE recipe SET cooldown_s = 82800 WHERE recipe_id = %s", (RECIPE,))
    craft_job.run_house(db, 111, NOW)
    assert "shared_cooldown" in _get(c, f"/api/recipes/{RECIPE}")["calc"]["details"]["flags"]
    db.execute(
        "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
        " sku_id, recipe_id, qty, max_buy_price, buy_cost, sell_price, exp_profit, cons_profit,"
        " roi, days_to_sell, confidence, score, details, user_id)"
        " SELECT generated_at, snapshot_ts, strategy, buy_house, sell_house,"
        " (SELECT sku_id FROM sku WHERE item_id = %s), recipe_id + 1000, qty, max_buy_price,"
        " buy_cost, sell_price, exp_profit, cons_profit / 2, roi, days_to_sell, confidence,"
        " score * 2, details, user_id FROM opportunity WHERE active AND strategy = 'craft'",
        (SUB,),
    )
    setting(db, "budget", 1_000_000)
    assert _get(c, "/api/opportunities?strategy=craft")["counts"] == {"craft": 2}
    d = _get(c, "/api/plan")
    assert [r["recipe_id"] for r in d["crafts"]] == [RECIPE]  # half the score, twice the profit
    assert d["skipped"] == {"share a cooldown with a craft in the plan": 1}


def test_the_plan_names_the_crafts_the_cooldown_allows_now(
    ctx: tuple[TestClient, psycopg.Connection],
) -> None:
    """Spec 08 section 4: with 47 hours two smiths can make 4 in two days (section 2), which is
    what the Crafting page calculates. The advice is one each, everywhere."""
    c, db = ctx
    setting(db, "budget", 1_000_000)
    setting(db, "min_profit", 1)
    setting(db, "allow_subcraft", False)

    def advised(cooldown_s: int | None, smiths: int) -> tuple[int, int, dict[int, int]]:
        """The best quantity of the recipe's page, the crafts of the plan and their reagents."""
        db.execute("UPDATE recipe SET cooldown_s = %s WHERE recipe_id = %s", (cooldown_s, RECIPE))
        smith = {"house_id": 111, "professions": [{"id": 164, "skill": 300}]}
        setting(db, "characters", [{"name": f"S{n}", **smith} for n in range(smiths)])
        craft_job.run_house(db, 111, NOW)
        page = _get(c, f"/api/recipes/{RECIPE}")
        [flip] = _get(c, "/api/opportunities?strategy=craft")["rows"]
        d = _get(c, "/api/plan")
        [row] = d["crafts"]
        shopping = row["details"]["shopping"]
        assert d["totals"]["capital"] == row["buy_cost"] == sum(s["cost"] for s in shopping)
        assert row["details"]["units"] == row["qty"]
        for k in ("qty", "buy_cost", "exp_profit", "cons_profit"):
            assert flip[k] == page["opportunity"][k] == row[k]
        return page["calc"]["best_qty"], row["qty"], {s["item_id"]: s["qty"] for s in shopping}

    assert advised(169_200, 0) == (2, 1, {R1: 3, R2: 1})  # no character entered: one
    assert advised(169_200, 1) == (2, 1, {R1: 3, R2: 1})
    assert advised(169_200, 2) == (4, 2, {R1: 6, R2: 2})
    assert advised(None, 2) == (5, 5, {R1: 15, R2: 5})  # no cooldown: nothing is cut


def _plan(c: TestClient) -> tuple[list[int], list[dict[str, Any]]]:
    d = _get(c, "/api/plan")
    return [r["qty"] for r in d["crafts"]], d["cooldowns"]


def test_a_logged_craft_holds_its_cooldown(
    ctx: tuple[TestClient, psycopg.Connection], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 08 section 4, "Who is waiting", with two smiths and 47 hours: from "I crafted this"
    to the plan, Flips and the recipe's page."""
    c, db = ctx
    monkeypatch.setattr(craft_job, "cooldown_groups", lambda: {RECIPE: "transmute"})
    monkeypatch.setattr(cooldowns, "cooldown_groups", lambda: {RECIPE: "transmute"})
    setting(db, "budget", 1_000_000)
    setting(db, "min_profit", 1)
    setting(db, "allow_subcraft", False)
    db.execute("UPDATE recipe SET cooldown_s = 169200 WHERE recipe_id = %s", (RECIPE,))
    smith = {"house_id": 111, "professions": [{"id": 164, "skill": 300}]}
    setting(db, "characters", [{"name": n, **smith} for n in ("One", "Two")])
    craft_job.run_house(db, 111, NOW)
    free = {
        "characters": 2,
        "waiting": 0,
        "ready_at": None,
        "cast_at": None,
        "recipe": None,
        "shared": True,
        "by": None,
        "made": 0,
        "full_until": None,
    }
    assert _plan(c) == ([2], [])
    assert _get(c, "/api/plan")["crafts"][0]["cooldown"] == free
    assert _get(c, f"/api/recipes/{RECIPE}")["cooldown"] == free

    ore = _get(c, "/api/opportunities?strategy=craft")["rows"][0]["details"]["shopping"]
    sku = next(s["sku_id"] for s in ore if s["item_id"] == R1)
    buy = {"house_id": 111, "sku_id": sku, "side": "buy", "qty": 60, "unit_price": 100}
    assert c.post("/api/trades", json={**buy, "ts": _iso(100)}).status_code == 201

    def log(hours: float) -> list[int]:
        body = {"recipe_id": RECIPE, "crafts": 1, "house_id": 111, "ts": _iso(hours)}
        r = c.post("/api/trades/craft", json=body)
        assert r.status_code == 201, r.text
        return list(r.json()["trade_ids"])

    log(47.1)  # over
    assert _plan(c) == ([2], [])

    log(10)
    qty, [one] = _plan(c)
    assert (qty, one["characters"], one["waiting"]) == ([1], 2, 1)
    assert (one["recipe"], one["shared"]) == ("Synthetic Blade", True)
    assert (_time(one["ready_at"]), _time(one["cast_at"])) == (_hours(10 - 47), _hours(10))
    assert _get(c, "/api/plan")["crafts"][0]["cooldown"] == one

    last = log(3)
    qty, [both] = _plan(c)
    assert (qty, both["waiting"], _time(both["ready_at"])) == ([], 2, _hours(10 - 47))
    assert _get(c, "/api/opportunities?strategy=craft")["rows"] == []
    page = _get(c, f"/api/recipes/{RECIPE}")
    assert page["opportunity"] is None and page["cooldown"] == both
    assert page["calc"]["best_qty"] == 4  # the page calculates with the cooldown ready

    assert c.delete(f"/api/trades/{last[-1]}").status_code == 200  # logged by mistake
    assert _plan(c)[0] == [1]


def test_a_cast_the_addon_saw_holds_its_cooldown(
    ctx: tuple[TestClient, psycopg.Connection],
) -> None:
    """Before it is booked, and not of a character the user left out of the import."""
    c, db = ctx
    setting(db, "budget", 1_000_000)
    setting(db, "min_profit", 1)
    db.execute("UPDATE recipe SET cooldown_s = 169200 WHERE recipe_id = %s", (RECIPE,))
    craft_job.run_house(db, 111, NOW)
    [uid] = db.execute("SELECT user_id FROM app_user").fetchone() or [None]
    db.execute(
        "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include)"
        " VALUES ('P-1', %s, 'One', 'Alliance', 111, true)",
        (uid,),
    )

    def record(n: int, hours: float, kind: str, **data: Any) -> None:
        db.execute(
            "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, payload)"
            " VALUES (%s, %s, 'P-1', %s, %s, %s)",
            (uid, f"db-1-{n}", _hours(hours), kind, Jsonb(data)),
        )

    record(1, 5, "recipe", spell=7, ability=1, item=PRODUCT, makes=1, need=[[R1, 3], [R2, 1]])
    record(2, 5, "recipe", spell=8, ability=RECIPE, item=PRODUCT, makes=1, need=[[SUB, 1]])
    record(3, 4, "cast", spell=8)  # the same product of something else
    record(4, 4, "cast", spell=9)  # a spell without a recipe
    assert _plan(c) == ([1], [])
    record(5, 4, "cast", spell=7)
    qty, [one] = _plan(c)
    assert (qty, one["waiting"], _time(one["ready_at"])) == ([], 1, _hours(4 - 47))
    db.execute("UPDATE addon_character SET include = false")
    assert _plan(c) == ([1], [])


def test_settings_save_recalculates(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    """Saving characters or allow_subcraft recalculates at once, not at the next snapshot."""
    c, _ = ctx

    def r1_source() -> str:
        return str(_get(c, f"/api/recipes/{RECIPE}")["calc"]["details"]["reagents"][0]["source"])

    assert r1_source() == "ah"  # no characters yet: no sub-crafts
    chars = [{"name": "Smith", "house_id": 111, "professions": [{"id": 164, "skill": None}]}]
    r = c.put("/api/settings", json={"characters": chars})
    assert r.status_code == 200 and r.json()["recalculated"] is True
    assert r1_source() == "craft"  # smelting R1 from vendor sand beats the book
    r = c.put("/api/settings", json={"allow_subcraft": False})
    assert r.json()["recalculated"] is True and r1_source() == "ah"
    assert c.put("/api/settings", json={"budget": 5}).json()["recalculated"] is False


def test_skill_on_table_and_detail(ctx: tuple[TestClient, psycopg.Connection]) -> None:
    """Spec 08 section 2b: `required_skill` and `able` on rows; `mine` drops recipes no
    character has the skill for."""
    c, db = ctx
    db.execute(
        "INSERT INTO item (item_id, name, status, class_id, source, skill_profession_id,"
        " skill_level) VALUES (990201, 'Plans: Synthetic Blade', 'ok', 9, 'blizzard', 164, 280)"
    )
    rows = {r["recipe_id"]: r for r in _get(c, "/api/crafting")["rows"]}
    assert rows[RECIPE]["required_skill"] == 280 and rows[RECIPE]["able"] is None
    assert rows[SUB_RECIPE]["required_skill"] is None
    smith = {"name": "A", "house_id": 111, "professions": [{"id": 164, "skill": 270}]}
    setting(db, "characters", [smith])
    craft_job.run_house(db, 111, NOW)
    rows = {r["recipe_id"]: r for r in _get(c, "/api/crafting")["rows"]}
    assert rows[RECIPE]["able"] is False and rows[SUB_RECIPE]["able"] is True
    assert [r["recipe_id"] for r in _get(c, "/api/crafting?mine=true")["rows"]] == [SUB_RECIPE]
    d = _get(c, f"/api/recipes/{RECIPE}")
    assert d["recipe"]["required_skill"] == 280 and d["able"] is False and d["mine"] is True
