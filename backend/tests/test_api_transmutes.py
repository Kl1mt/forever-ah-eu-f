"""The transmutes from the plan to the ledger and back: what "I crafted this" logs, what the
plan keeps of the stock and who waits for the cooldown (spec 07 section 6, spec 08 section 4,
spec 09 section 3)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from fah.api import auth, opportunities
from fah.api.app import create_app, make_pool
from fah.db import users
from fah.db.migrate import migrate
from fah.ledger import core
from fah.strategy import cooldowns, craft_job
from tests import conftest
from tests.test_api import BASE, CSRF, PASSWORD, _settings
from tests.test_craft_job import setting
from tests.transmute_seed import (
    ALCHEMY,
    ARCANITE,
    ARCANITE_BAR,
    BAR,
    CRYSTAL,
    MINING,
    ORE,
    RECIPE_ITEM,
    SMELT,
    TO_WATER,
    UNDEATH,
    WATER,
    alchemist,
    seed_transmutes,
    teach_arcanite,
)

pytestmark = pytest.mark.db
NOW = datetime.now(UTC).replace(microsecond=0)
OTHER_PW = "the other one's password"


class Trader:
    """One signed-in user of the seeded house."""

    def __init__(self, client: TestClient, db: psycopg.Connection, uid: int, skus: dict[int, int]):
        self.http, self.db, self.uid, self.skus = client, db, uid, skus

    def set(self, **values: Any) -> None:
        for key, value in values.items():
            setting(self.db, key, value, self.uid)
        craft_job.run_house(self.db, 111, NOW)

    def get(self, url: str, status: int = 200) -> Any:
        r = self.http.get(url)
        assert r.status_code == status, (url, r.text)
        return r.json()

    def buy(self, item: int, qty: int, price: int, ago: float = 1, house: int = 111) -> int:
        body = {"house_id": house, "sku_id": self.skus[item], "side": "buy", "qty": qty}
        r = self.http.post("/api/trades", json={**body, "unit_price": price, "ts": iso(ago)})
        assert r.status_code == 201, r.text
        return int(r.json()["trade_ids"][0])

    def craft(self, recipe: int, crafts: int = 1, status: int = 201, **more: Any) -> Any:
        body = {"recipe_id": recipe, "crafts": crafts, "house_id": 111, **more}
        r = self.http.post("/api/trades/craft", json=body)
        assert r.status_code == status, r.text
        return r.json()

    def held(self) -> dict[int, tuple[int, int]]:
        """Item id -> units and what one cost, on every house."""
        return {
            p["item_id"]: (p["qty"], p["avg_cost"]) for p in self.get("/api/positions")["items"]
        }

    def trades(self) -> list[dict[str, Any]]:
        return list(self.get("/api/trades?limit=200")["items"])


def planned(t: Trader) -> dict[int, int]:
    """Recipe id -> crafts of the daily plan."""
    return {r["recipe_id"]: r["qty"] for r in t.get("/api/plan")["crafts"]}


def iso(ago: float) -> str:
    return (NOW - timedelta(hours=ago)).isoformat()


@pytest.fixture
def pair(tmp_path: Path) -> Iterator[tuple[Trader, Trader]]:
    db_url = conftest.require_db_url()
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(db)
        skus = seed_transmutes(db, NOW)
        other = users.create_user(db, "bob", auth.hash_password(OTHER_PW))
        settings = _settings(tmp_path, db_url)
        pool = make_pool(settings, open_now=True)
        try:
            app = create_app(settings, pool=pool)
            with (
                TestClient(app, base_url=BASE, headers=CSRF) as a,
                TestClient(app, base_url=BASE, headers=CSRF) as b,
            ):
                for c, name, pw in ((a, "admin", PASSWORD), (b, "bob", OTHER_PW)):
                    r = c.post("/api/login", json={"username": name, "password": pw})
                    assert r.status_code == 200, r.text
                yield Trader(a, db, 1, skus), Trader(b, db, other.user_id, skus)
        finally:
            pool.close()


@pytest.fixture
def me(pair: tuple[Trader, Trader]) -> Trader:
    return pair[0]


# -- "I crafted this" -------------------------------------------------------------------


def test_the_smelting_is_logged_with_the_transmute(me: Trader) -> None:
    """The plan sends the user for ore, so the bars were smelted, not bought (spec 09
    section 3)."""
    me.set(characters=[alchemist("Aldra", 300, MINING), alchemist("Brim")])
    me.buy(ORE, 5, 3_000)
    me.buy(CRYSTAL, 2, 142_000)
    got = me.craft(ARCANITE, 2)
    assert got["made"] == [
        {
            "recipe_id": SMELT,
            "recipe": "Smelt Thorium",
            "crafts": 2,
            "batch": got["batch"] - 1,
            "item_id": BAR,
            "name": "Thorium Bar",
            "qty": 2,
            "used": [{"item_id": ORE, "name": "Thorium Ore", "qty": 2}],
        }
    ]
    # the bars cost what the ore did, and the transmute what bars and crystals did
    assert me.held() == {ORE: (3, 3_000), ARCANITE_BAR: (2, 145_000)}
    rows = [(t["side"], t["item_id"], t["qty"], t["batch"]) for t in reversed(me.trades())][2:]
    smelt, main = got["batch"] - 1, got["batch"]
    assert rows == [
        ("craft_in", ORE, 2, smelt),
        ("craft_out", BAR, 2, smelt),
        ("craft_in", BAR, 2, main),
        ("craft_in", CRYSTAL, 2, main),
        ("craft_out", ARCANITE_BAR, 2, main),
    ]
    # the cooldown is known by the craft's own reagents
    assert me.get(f"/api/recipes/{ARCANITE}")["cooldown"]["waiting"] == 2


def test_bars_that_are_held_are_not_smelted_again(me: Trader) -> None:
    me.set(characters=[alchemist("Aldra", 300, MINING), alchemist("Brim")])
    me.buy(ORE, 5, 3_000)
    me.buy(BAR, 1, 9_400)
    me.buy(CRYSTAL, 3, 142_000)
    [smelt] = me.craft(ARCANITE, 2)["made"]
    assert (smelt["crafts"], smelt["used"][0]["qty"]) == (1, 1)
    assert me.held()[ORE] == (4, 3_000) and BAR not in me.held()
    me.buy(BAR, 1, 9_400)
    assert me.craft(ARCANITE)["made"] == []


def test_the_transmute_takes_its_smelting_along_when_it_is_deleted(me: Trader) -> None:
    """A craft logged by mistake never happened, nor did what was logged for it alone (spec 09
    section 3)."""
    me.set(characters=[alchemist("Aldra", 300, MINING)])
    ore, crystal = me.buy(ORE, 5, 3_000), me.buy(CRYSTAL, 2, 142_000)
    before = me.held()
    first = me.craft(ARCANITE)
    out = first["trade_ids"][-1]
    assert me.http.delete(f"/api/trades/{out}").json()["deleted"] == sorted(first["trade_ids"])
    assert me.held() == before
    assert [t["trade_id"] for t in me.trades()] == [crystal, ore]

    # the smelting alone cannot go: its bar is in the transmute
    second = me.craft(ARCANITE)
    r = me.http.delete(f"/api/trades/{second['trade_ids'][0]}")
    assert r.status_code == 400

    # and it stays when its goods went elsewhere: two bars of one ore, the second was sold
    assert me.http.delete(f"/api/trades/{second['trade_ids'][-1]}").status_code == 200
    me.db.execute("UPDATE recipe SET yield_min = 2, yield_max = 2 WHERE recipe_id = %s", (SMELT,))
    third = me.craft(ARCANITE, ts=iso(0.5))
    assert me.held()[BAR] == (1, 1_500)
    sale = {"house_id": 111, "sku_id": me.skus[BAR], "side": "sell", "qty": 1}
    sold = me.http.post("/api/trades", json={**sale, "unit_price": 9_400})
    assert sold.status_code == 201, sold.text
    assert me.http.delete(f"/api/trades/{third['trade_ids'][-1]}").status_code == 200
    assert me.held() == {ORE: (4, 3_000), BAR: (1, 1_500), CRYSTAL: (2, 142_000)}


def test_what_cannot_be_made_is_refused_with_the_way_out(me: Trader) -> None:
    me.set(characters=[alchemist("Aldra")])
    me.buy(ORE, 1, 3_000)
    me.buy(CRYSTAL, 2, 142_000)
    said = me.craft(ARCANITE, status=400)["error"]  # nobody here can smelt
    assert "Thorium Bar: need 1, hold 0" in said and "Log their purchase first" in said
    assert "log that craft first" in said
    assert len(me.trades()) == 2

    me.set(characters=[alchemist("Aldra", 300, MINING)])
    said = me.craft(ARCANITE, 2, status=400)["error"]  # one ore makes one of two bars
    assert "Thorium Bar: need 2, hold 0" in said and "Arcane" not in said
    assert len(me.trades()) == 2  # nothing of it was logged

    # logged later than the craft: it is there today, and was not then
    said = me.craft(ARCANITE, ts=iso(5), status=400)["error"]
    assert "Arcane Crystal: need 1, held 0 then, 2 now" in said
    assert "not held yet at the time of the craft" in said and "earlier time" in said
    assert "Log their purchase first" in said  # the bar, which is not there today either
    me.craft(ARCANITE, ts=iso(0.5))


# -- the skill --------------------------------------------------------------------------


def test_a_transmute_knows_the_skill_it_needs(me: Trader) -> None:
    """Blizzard calls the recipe "Transmute: Arcanite" and the item that teaches it "Recipe:
    Transmute Arcanite" (spec 08 section 2b)."""
    me.set(characters=[alchemist("Young", 150)], budget=10_000_000, min_profit=1)
    page = me.get(f"/api/recipes/{ARCANITE}")
    assert page["recipe"]["required_skill"] is None and page["able"] is True  # not known yet
    assert planned(me) == {ARCANITE: 1}

    teach_arcanite(me.db)
    me.set()
    page = me.get(f"/api/recipes/{ARCANITE}")
    assert page["recipe"]["required_skill"] == 275 and page["able"] is False
    assert page["opportunity"] is None and ARCANITE not in planned(me)
    assert page["payback"]["item_id"] == RECIPE_ITEM and page["payback"]["min_price"] == 1_500_000
    [taught] = me.get(f"/api/items/{RECIPE_ITEM}/recipes")["teaches"]
    assert (taught["recipe_id"], taught["min_price"]) == (ARCANITE, 1_500_000)

    me.set(characters=[alchemist("Young", 150), alchemist("Aldra")])
    assert planned(me) == {ARCANITE: 1}  # one of the two
    assert me.get(f"/api/recipes/{ARCANITE}")["cooldown"]["characters"] == 1


# -- what the plan keeps of the stock ---------------------------------------------------


def offered(t: Trader) -> dict[int, int]:
    """Item id -> units under "Sell", on all houses."""
    out: Counter[int] = Counter()
    for r in t.get("/api/plan")["sells"]:
        out[r["item_id"]] += r["qty"]
    return dict(out)


def kept(t: Trader) -> dict[int, tuple[int, int, list[tuple[str, int]]]]:
    """Item id -> units kept, units held and for which crafts."""
    return {
        r["item_id"]: (r["qty"], r["held"], [(c["recipe"], c["qty"]) for c in r["crafts"]])
        for r in t.get("/api/plan")["kept"]
    }


T_ARCANITE, T_WATER = "Transmute: Arcanite", "Transmute: Undeath to Water"


def bars(t: Trader, tier: str) -> None:
    t.db.execute("UPDATE sku_stats SET tier = %s WHERE sku_id = %s", (tier, t.skus[BAR]))


@pytest.fixture
def two_alchemists(me: Trader) -> Trader:
    """One of them can smelt. Bars sell too rarely to smelt them for sale."""
    bars(me, "D")
    me.set(
        characters=[alchemist("Aldra", 300, MINING), alchemist("Brim")],
        budget=10_000_000,
        min_profit=1,
    )
    return me


def test_the_plan_does_not_sell_what_its_craft_needs(two_alchemists: Trader) -> None:
    """Spec 07 section 6: the user bought what the plan said, and the plan offered it for sale
    below its cost while it still said "Craft 2"."""
    t = two_alchemists
    assert planned(t) == {ARCANITE: 2} and kept(t) == {}
    t.buy(BAR, 2, 9_400)
    t.buy(CRYSTAL, 2, 142_000)
    assert planned(t) == {ARCANITE: 2}
    assert offered(t) == {}
    assert kept(t) == {
        BAR: (2, 2, [(T_ARCANITE, 2)]),
        CRYSTAL: (2, 2, [(T_ARCANITE, 2)]),
    }
    [bar, crystal] = t.get("/api/plan")["kept"]
    assert bar["name"] == "Thorium Bar" and bar["house_id"] == 111
    assert bar["crafts"][0] | {"qty": 0} == {
        "recipe_id": ARCANITE,
        "recipe": T_ARCANITE,
        "qty": 0,
        "crafts": 2,
        "ready_at": None,
    }
    assert crystal["sku_id"] == t.skus[CRYSTAL]
    # the page of all that is held advises on everything, as before
    assert {p["item_id"]: p["qty"] for p in t.get("/api/positions")["items"]} == {
        BAR: 2,
        CRYSTAL: 2,
    }


def test_what_is_held_beyond_the_craft_is_for_sale(two_alchemists: Trader) -> None:
    """The smaller quantity at the cost of the units that leave first."""
    t = two_alchemists
    t.buy(BAR, 5, 9_000, ago=3)
    t.buy(BAR, 2, 9_400, ago=2)
    t.buy(CRYSTAL, 1, 142_000)
    t.buy(UNDEATH, 4, 19_000)  # the other transmute of the group is not in the plan
    assert offered(t) == {BAR: 5, UNDEATH: 4}
    assert kept(t) == {BAR: (2, 7, [(T_ARCANITE, 2)]), CRYSTAL: (1, 1, [(T_ARCANITE, 1)])}
    [bar] = [r for r in t.get("/api/plan")["sells"] if r["item_id"] == BAR]
    assert (bar["cost_basis"], bar["avg_cost"]) == (45_000, 9_000)


def test_reagents_wait_for_the_cooldown(two_alchemists: Trader) -> None:
    """The craft is out of the plan while its cooldown runs, and its reagents are kept for one
    cast of each alchemist."""
    t = two_alchemists
    t.buy(BAR, 5, 9_400, ago=5)
    t.buy(CRYSTAL, 7, 142_000, ago=5)
    t.craft(ARCANITE, ts=iso(4))
    assert planned(t) == {ARCANITE: 1}  # the other alchemist
    assert (offered(t), kept(t)[CRYSTAL][:2]) == ({ARCANITE_BAR: 1, BAR: 2, CRYSTAL: 4}, (2, 6))
    t.craft(ARCANITE, ts=iso(3))
    assert planned(t) == {}
    assert offered(t) == {ARCANITE_BAR: 2, BAR: 1, CRYSTAL: 3}
    assert kept(t) == {BAR: (2, 3, [(T_ARCANITE, 2)]), CRYSTAL: (2, 5, [(T_ARCANITE, 2)])}
    ready = {c["ready_at"] for r in t.get("/api/plan")["kept"] for c in r["crafts"]}
    assert [datetime.fromisoformat(s) for s in ready] == [NOW + timedelta(hours=43)]


def test_the_ore_is_kept_for_the_bars_that_are_missing(two_alchemists: Trader) -> None:
    """The shopping list names ore, the recipe bars: what is held decides."""
    t = two_alchemists
    t.buy(ORE, 6, 3_000)
    assert offered(t) == {ORE: 4} and kept(t) == {ORE: (2, 6, [(T_ARCANITE, 2)])}
    t.buy(BAR, 1, 9_400)
    assert offered(t) == {ORE: 5}
    t.buy(BAR, 1, 9_400)
    assert offered(t) == {ORE: 6} and set(kept(t)) == {BAR}
    # nobody can smelt: the ore is no reagent
    t.set(characters=[alchemist("Aldra"), alchemist("Brim")])
    assert offered(t) == {ORE: 6}


def test_two_crafts_do_not_keep_the_same_units(two_alchemists: Trader) -> None:
    """Ore for the bars of the transmute and ore for bars to sell: a unit is kept once."""
    t = two_alchemists
    bars(t, "A")
    t.set()
    crafts = planned(t)
    assert crafts[ARCANITE] == 2 and crafts[SMELT] == 80
    t.buy(ORE, 81, 3_000)
    assert offered(t) == {}
    assert kept(t) == {ORE: (81, 81, [("Smelt Thorium", 80), (T_ARCANITE, 1)])}
    t.buy(ORE, 9, 3_000)
    assert offered(t) == {ORE: 8}
    assert kept(t) == {ORE: (82, 90, [("Smelt Thorium", 80), (T_ARCANITE, 2)])}


def test_nothing_is_kept_without_a_reason(pair: tuple[Trader, Trader]) -> None:
    me, other = pair
    me.set(characters=[alchemist("Aldra")], budget=10_000_000, min_profit=1)
    # the other one is no alchemist: no craft, so all of it is for sale
    tailor = {"name": "Cobb", "house_id": 111, "professions": [{"id": 197, "skill": 300}]}
    other.set(characters=[tailor], budget=10_000_000)
    for t in pair:
        t.buy(BAR, 1, 9_400)
        t.buy(CRYSTAL, 1, 142_000)
    assert offered(me) == {} and planned(other) == {}
    assert offered(other) == {BAR: 1, CRYSTAL: 1} and kept(other) == {}
    # another house, or no budget and so no plan
    me.buy(CRYSTAL, 2, 142_000, house=114)
    assert offered(me) == {CRYSTAL: 2}
    me.set(budget=0)
    assert offered(me) == {BAR: 1, CRYSTAL: 3} and kept(me) == {}


# -- the goods of a craft count once for the budget -------------------------------------


def rest_of(t: Trader) -> tuple[int, dict[int, int | None]]:
    """Of the one craft of the plan: what is still to be paid, and the units that each line of
    its shopping list lacks."""
    [row] = t.get("/api/plan")["crafts"]
    return row["to_buy"], {x["item_id"]: x.get("missing") for x in row["details"]["shopping"]}


def budget_of(t: Trader) -> tuple[int, int]:
    """What the stock cost, and the budget in use with the rows of the plan."""
    totals = t.get("/api/plan")["totals"]
    return totals["held"], totals["used"]


@pytest.fixture
def tight(two_alchemists: Trader) -> Trader:
    """60 g of budget, 10 g of them in four Essences of Water that nobody needs here. Two
    Arcanite cost 29 g: 2 ore at 30 s and 2 crystals at 14 g 20 s."""
    t = two_alchemists
    t.set(budget=600_000)
    t.buy(WATER, 4, 25_000, ago=3)
    return t


def test_a_craft_stays_in_the_plan_when_its_reagents_are_bought(tight: Trader) -> None:
    """Spec 07 section 6: the reagents were in the stock and in the cost of the craft, 29 g
    twice. The plan had no room for Arcanite any more, took the other transmute and offered the
    crystals for sale below their cost."""
    t = tight
    assert planned(t) == {ARCANITE: 2} and budget_of(t) == (100_000, 390_000)
    assert rest_of(t) == (290_000, {ORE: None, CRYSTAL: None})
    t.buy(CRYSTAL, 2, 142_000)
    assert planned(t) == {ARCANITE: 2} and budget_of(t) == (384_000, 390_000)
    assert rest_of(t) == (6_000, {ORE: 2, CRYSTAL: 0})
    t.buy(ORE, 2, 3_000)
    assert planned(t) == {ARCANITE: 2} and budget_of(t) == (390_000, 390_000)
    assert rest_of(t) == (0, {ORE: 0, CRYSTAL: 0})
    assert offered(t) == {WATER: 4} and set(kept(t)) == {ORE, CRYSTAL}
    # what they are worth now does not matter: nothing is left to buy
    t.db.execute("UPDATE book_level SET unit_price = 150000 WHERE sku_id = %s", (t.skus[CRYSTAL],))
    t.set()
    assert t.get("/api/plan")["crafts"][0]["buy_cost"] == 306_000
    assert planned(t) == {ARCANITE: 2} and budget_of(t) == (390_000, 390_000)
    # bars instead of the ore on the list
    t.buy(BAR, 2, 9_400)
    assert planned(t) == {ARCANITE: 2} and budget_of(t) == (408_800, 408_800)
    assert offered(t) == {WATER: 4, ORE: 2}


def test_a_craft_of_goods_that_are_held_needs_no_budget(tight: Trader) -> None:
    """The stock ties up more than the budget. The plan buys nothing, and it makes what it can of
    the goods instead of selling them below their cost."""
    t = tight
    t.buy(CRYSTAL, 2, 142_000)
    t.buy(BAR, 1, 9_400)
    t.set(budget=300_000)
    plan = t.get("/api/plan")
    assert [(r["recipe_id"], r["qty"], r["replanned"]) for r in plan["crafts"]] == [
        (ARCANITE, 1, True)
    ]
    assert plan["crafts"][0]["buy_cost"] == 145_000 and plan["buys"] == []
    assert rest_of(t) == (0, {ORE: 0, CRYSTAL: 0})  # the bar is held, not the ore of the list
    assert budget_of(t) == (393_400, 393_400)
    # the other transmute, not Arcanite
    assert plan["skipped"] == {"share a cooldown with a craft in the plan": 1}
    assert offered(t) == {WATER: 4}
    assert kept(t) == {BAR: (1, 1, [(T_ARCANITE, 1)]), CRYSTAL: (2, 2, [(T_ARCANITE, 2)])}
    t.buy(BAR, 1, 9_400)
    plan = t.get("/api/plan")
    assert [(r["qty"], r["replanned"]) for r in plan["crafts"]] == [(2, False)]
    # nothing to make it of: the other transmute costs 4 g, and there is no budget for it
    t.craft(ARCANITE, 2)
    assert planned(t) == {} and offered(t) == {WATER: 4, ARCANITE_BAR: 2}


def test_a_craft_that_is_cut_to_the_goods_keeps_the_others_too(two_alchemists: Trader) -> None:
    """Arcanite as if it had no cooldown. The budget has no room for all the crafts that pay: two
    are made of the bars, and the crystals that wait for more bars are not sold."""
    t = two_alchemists
    t.db.execute("UPDATE recipe SET cooldown_s = NULL")
    t.set()
    whole = planned(t)[ARCANITE]
    assert whole > 5
    t.buy(BAR, 2, 9_400)
    t.buy(CRYSTAL, 5, 142_000)
    t.set(budget=800_000)
    plan = t.get("/api/plan")
    [row] = [r for r in plan["crafts"] if r["recipe_id"] == ARCANITE]
    assert (row["qty"], row["replanned"], row["buy_cost"]) == (2, True, 290_000)
    assert budget_of(t) == (728_800, 728_800)
    assert offered(t) == {}
    assert kept(t) == {BAR: (2, 2, [(T_ARCANITE, 2)]), CRYSTAL: (5, 5, [(T_ARCANITE, 5)])}
    assert {c["crafts"] for r in plan["kept"] for c in r["crafts"]} == {whole}


def flip_of(t: Trader, item: int, qty: int, price: int, resale: int) -> int:
    """A deal on offer since the last snapshot: `qty` of an item at `price`. Its id."""
    cost, profit = qty * price, qty * (resale - price)
    row = t.db.execute(
        "INSERT INTO opportunity (profile, generated_at, snapshot_ts, strategy, buy_house,"
        " sell_house, sku_id, qty, max_buy_price, buy_cost, sell_price, exp_profit, cons_profit,"
        " roi, days_to_sell, confidence, score) VALUES ('balanced', %s, %s, 'dip', 111, 111, %s,"
        " %s, %s, %s, %s, %s, %s, %s, 1, 1, 9) RETURNING opp_id",
        (NOW, NOW, t.skus[item], qty, price, cost, resale, profit, profit, profit / cost),
    ).fetchone()
    assert row is not None
    return int(row[0])


def next_prices(t: Trader) -> None:
    """The next snapshot: the same prices, and the deals of the last one are over."""
    t.db.execute("UPDATE opportunity SET active = false WHERE strategy <> 'craft'")
    t.db.execute("UPDATE snapshot SET ts = clock_timestamp()")
    t.set()


def test_what_was_bought_to_be_sold_again_stays_for_sale(two_alchemists: Trader) -> None:
    """Spec 07 section 6: the flip and Arcanite need crystals. Those of the flip are for sale,
    and Arcanite still asks for its own two, so the budget in use stays as it was."""
    t = two_alchemists
    t.set(budget=4_000_000, max_position_pct=1.0)
    deal = flip_of(t, CRYSTAL, 10, 130_000, 160_000)
    assert planned(t) == {ARCANITE: 2} and budget_of(t) == (0, 1_300_000 + 290_000)
    row = {"house_id": 111, "sku_id": t.skus[CRYSTAL], "side": "buy", "qty": 10}
    r = t.http.post("/api/trades", json={**row, "unit_price": 130_000, "opp_id": deal})
    assert r.status_code == 201, r.text
    assert budget_of(t) == (1_300_000, 1_590_000)
    assert rest_of(t) == (290_000, {ORE: None, CRYSTAL: None}) and offered(t) == {CRYSTAL: 10}
    # an hour later the deal is over, and Arcanite, which fits anyway, uses two of them
    next_prices(t)
    assert budget_of(t) == (1_300_000, 1_306_000)
    assert rest_of(t) == (6_000, {ORE: 2, CRYSTAL: 0}) and offered(t) == {CRYSTAL: 8}
    # without room for Arcanite they do not bring it into the plan
    t.set(budget=1_500_000)
    assert planned(t) == {TO_WATER: 2} and offered(t) == {CRYSTAL: 10}


def test_a_recipe_that_is_gone_since_the_crafts_were_calculated(two_alchemists: Trader) -> None:
    """The recipes are read again between two calculations. The goods of one that is gone are
    for sale, whether its craft is in the plan or waits, and the plan can still be shown."""
    t = two_alchemists
    t.buy(BAR, 4, 9_400)
    t.buy(CRYSTAL, 4, 142_000)
    assert planned(t) == {ARCANITE: 2} and offered(t) == {BAR: 2, CRYSTAL: 2}
    t.db.execute("UPDATE recipe SET status = 'excluded' WHERE recipe_id = %s", (ARCANITE,))
    assert planned(t) == {ARCANITE: 2} and offered(t) == {BAR: 4, CRYSTAL: 4}
    t.db.execute("UPDATE recipe SET status = 'ok' WHERE recipe_id = %s", (ARCANITE,))
    t.craft(ARCANITE, 2)
    assert offered(t) == {ARCANITE_BAR: 2}
    t.db.execute("UPDATE recipe SET status = 'excluded' WHERE recipe_id = %s", (ARCANITE,))
    assert offered(t) == {ARCANITE_BAR: 2, BAR: 2, CRYSTAL: 2}


def test_the_goods_that_are_there_decide_between_two_transmutes(two_alchemists: Trader) -> None:
    """Water for 9 g 20 s: per hour of the cooldown its transmute earns 4% more than Arcanite.
    The reagents of two Arcanite are there, and selling them would cost 5% of 29 g: that is more.
    So Arcanite is made, and while the cooldown runs the reagents of the next two wait for it."""
    t = two_alchemists
    t.db.execute(
        "UPDATE sku_stats SET fv = 92000, fv_cons = 92000 WHERE sku_id = %s", (t.skus[WATER],)
    )
    t.db.execute("UPDATE book_level SET unit_price = 92000 WHERE sku_id = %s", (t.skus[WATER],))
    t.set()
    assert planned(t) == {TO_WATER: 2}
    t.buy(BAR, 4, 9_400)
    t.buy(CRYSTAL, 4, 142_000)
    assert planned(t) == {ARCANITE: 2}
    t.craft(ARCANITE, 2)
    assert planned(t) == {} and offered(t) == {ARCANITE_BAR: 2}
    assert kept(t) == {BAR: (2, 2, [(T_ARCANITE, 2)]), CRYSTAL: (2, 2, [(T_ARCANITE, 2)])}


def recipe_without_cooldown(t: Trader) -> int:
    """Arcanite Bars of a crystal and an essence for 162,000, as often as one likes."""
    rid = 990
    t.db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, source, status, product_by, raw)"
        " VALUES (%s, %s, 'Reforge', %s, 1, 1, 'blizzard', 'ok', 'api', '{}')",
        (rid, ALCHEMY, ARCANITE_BAR),
    )
    for item in (CRYSTAL, UNDEATH):
        t.db.execute("INSERT INTO recipe_reagent VALUES (%s, %s, 1)", (rid, item))
    return rid


def test_the_goods_of_a_transmute_that_waits_do_not_become_another_craft(me: Trader) -> None:
    """Both cooldowns run, and the reagents of the next Arcanite are there. The budget has no
    room for the other craft of crystals, so it is made only of what is held besides."""
    t = me
    bars(t, "D")
    reforge = recipe_without_cooldown(t)
    t.db.execute("DELETE FROM recipe WHERE recipe_id = %s", (TO_WATER,))
    t.set(characters=[alchemist("Aldra"), alchemist("Brim")], budget=10_000_000, min_profit=1)
    t.buy(BAR, 4, 9_400, ago=3)
    t.buy(CRYSTAL, 5, 142_000, ago=3)
    t.buy(UNDEATH, 3, 20_000, ago=3)
    t.craft(ARCANITE, 2, ts=iso(1))
    assert planned(t)[reforge] > 3 and ARCANITE not in planned(t)
    t.set(budget=500_000)
    assert planned(t) == {reforge: 1}
    assert offered(t) == {ARCANITE_BAR: 2}
    uses = kept(t)
    assert uses[BAR] == (2, 2, [(T_ARCANITE, 2)]) and uses[CRYSTAL][:2] == (3, 3)


def test_a_craft_that_was_logged_is_off_the_plan_until_the_next_prices(me: Trader) -> None:
    """The user made what the plan said and logged it. The plan asked for it again, and bought
    its reagents a second time. A craft with a cooldown waits by itself."""
    t = me
    bars(t, "D")
    reforge = recipe_without_cooldown(t)
    t.db.execute("DELETE FROM recipe WHERE recipe_id IN (%s, %s)", (TO_WATER, ARCANITE))
    t.set(characters=[alchemist("Aldra")], budget=10_000_000, min_profit=1)
    whole = planned(t)[reforge]
    assert whole > 3
    t.buy(CRYSTAL, whole, 142_000)
    t.buy(UNDEATH, whole, 20_000)
    assert planned(t) == {reforge: whole} and rest_of(t)[0] == 0
    first = t.craft(reforge, 2)["trade_ids"]
    [row] = t.get("/api/plan")["crafts"]
    assert (row["qty"], row["buy_cost"], row["to_buy"]) == (whole - 2, (whole - 2) * 162_000, 0)
    rest = t.craft(reforge, whole - 2)["trade_ids"]
    assert planned(t) == {} and offered(t) == {ARCANITE_BAR: whole}
    # the recipe itself pays as before, for whoever asks
    assert t.get(f"/api/recipes/{reforge}")["opportunity"]["qty"] == whole
    # logged by mistake: it is in the plan again
    assert t.http.delete(f"/api/trades/{rest[-1]}").status_code == 200
    assert planned(t) == {reforge: whole - 2}
    # on another house it does not count, nor what was made for another craft
    t.buy(CRYSTAL, 1, 142_000, house=117)
    t.buy(UNDEATH, 1, 20_000, house=117)
    t.craft(reforge, house_id=117)
    assert planned(t) == {reforge: whole - 2}
    t.db.execute("UPDATE trade SET made_for = batch WHERE trade_id = %s", (first[-1],))
    assert planned(t) == {reforge: whole}
    t.db.execute("UPDATE trade SET made_for = NULL")
    assert planned(t) == {reforge: whole - 2}
    # the next prices are of a market that has seen it; every row counts from its own
    next_prices(t)
    assert planned(t) == {reforge: whole}
    t.db.execute(
        "INSERT INTO opportunity SELECT (jsonb_populate_record(o, jsonb_build_object("
        "'opp_id', opp_id + 1000, 'recipe_id', 991, 'sku_id', %s::int,"
        " 'snapshot_ts', snapshot_ts - interval '3 hours'))).*"
        " FROM opportunity o WHERE active AND recipe_id = %s",
        (t.skus[ORE], reforge),
    )
    assert planned(t) == {reforge: whole, 991: whole}


def test_every_edit_of_a_trade_is_seen_by_the_counter_of_other_plans(me: Trader) -> None:
    """The plans of others are remembered until something changes that they are made of. The goods
    of the stock are, so more than the number and the sum of the trades counts."""
    t = me
    ore = t.buy(ORE, 2, 3_000)
    stamps = [opportunities._stamp(t.db, t.uid)]
    for change in (
        "UPDATE trade SET house_id = 114 WHERE trade_id = %s",
        "UPDATE trade SET qty = 3 WHERE trade_id = %s",
        "UPDATE trade SET ts = now() WHERE trade_id = %s",
        "UPDATE trade SET note = 'mine' WHERE trade_id = %s",
    ):
        t.db.execute(change, (ore,))
        stamps.append(opportunities._stamp(t.db, t.uid))
    assert len(set(stamps)) == len(stamps)
    assert opportunities._stamp(t.db, t.uid) == stamps[-1]


# -- who waits, and what the market takes -----------------------------------------------


def addon_cast(
    t: Trader, who: str, ago: float, house: int = 111, learned: float | None = None
) -> None:
    """The addon of `who` saw a Transmute: Arcanite that nobody has booked, and wrote down what it
    takes `learned` hours ago (else with it)."""
    t.db.execute(
        "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include)"
        " VALUES (%s, %s, %s, %s, %s, true) ON CONFLICT DO NOTHING",
        (f"P-{who}", t.uid, who, "Alliance" if house == 111 else "Horde", house),
    )
    need = [[BAR, 1], [CRYSTAL, 1]]
    recipe = {"spell": 17187, "ability": 1, "item": ARCANITE_BAR, "makes": 1, "need": need}
    for n, (kind, data) in enumerate({"recipe": recipe, "cast": {"spell": 17187}}.items()):
        t.db.execute(
            "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, payload)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (
                t.uid,
                f"{who}-{ago}-{n}",
                f"P-{who}",
                NOW - timedelta(hours=ago if kind == "cast" or learned is None else learned),
                kind,
                Jsonb(data),
            ),
        )


def test_a_cast_the_addon_saw_and_one_logged_by_hand(two_alchemists: Trader) -> None:
    """Spec 08 section 4: Aldra's Arcanite is known from the addon and not booked, Brim's water
    was written down. Both wait; the plan said that one could craft."""
    t = two_alchemists
    addon_cast(t, "Aldra", 11)
    [one] = t.get("/api/plan")["cooldowns"]
    assert (planned(t), one["waiting"], one["by"]) == ({ARCANITE: 1}, 1, "addon")
    t.buy(UNDEATH, 1, 20_000, ago=2)
    t.craft(TO_WATER, ts=iso(1))
    [both] = t.get("/api/plan")["cooldowns"]
    assert (planned(t), both["waiting"], both["by"]) == ({}, 2, "both")
    assert datetime.fromisoformat(both["ready_at"]) == NOW + timedelta(hours=22)


def test_no_more_than_the_market_takes_in_two_days(me: Trader) -> None:
    """Three alchemists and a market for one bar in two days: the plan said "Craft 1" to each
    of them in turn."""
    t = me
    bars(t, "D")
    t.db.execute(  # 20% of two days of sales is one bar; no other transmute pays
        "UPDATE sku_stats SET sold_per_day = 2.6 WHERE sku_id = %s", (t.skus[ARCANITE_BAR],)
    )
    t.db.execute("DELETE FROM recipe WHERE recipe_id = %s", (TO_WATER,))
    t.set(
        characters=[alchemist(n) for n in ("Aldra", "Brim", "Cade")],
        budget=10_000_000,
        min_profit=1,
    )
    assert planned(t) == {ARCANITE: 1} and t.get("/api/plan")["full"] == []
    t.buy(BAR, 3, 9_400, ago=50)
    t.buy(CRYSTAL, 3, 142_000, ago=50)
    t.craft(ARCANITE, ts=iso(3))
    p = t.get("/api/plan")
    assert planned(t) == {} and p["cooldowns"][0]["waiting"] == 1
    [full] = p["full"]
    assert (full["recipe"], full["made"]) == (T_ARCANITE, 1)
    until = NOW + timedelta(hours=45)  # the craft of 3 hours ago is two days old then
    assert datetime.fromisoformat(full["until"]) == until
    page = t.get(f"/api/recipes/{ARCANITE}")
    assert page["opportunity"] is None
    assert datetime.fromisoformat(page["cooldown"]["full_until"]) == until
    assert page["cooldown"]["made"] == 1
    # the next one's reagents are kept until then, those of a third are for sale
    assert offered(t) == {ARCANITE_BAR: 1, BAR: 1, CRYSTAL: 1}
    assert {c["ready_at"] for r in p["kept"] for c in r["crafts"]} == {full["until"]}
    t.db.execute("UPDATE trade SET ts = ts - interval '45 hours' WHERE batch IS NOT NULL")
    assert planned(t) == {ARCANITE: 1} and t.get("/api/plan")["full"] == []


def test_the_recipe_page_lists_the_reagents_of_what_it_recommends(two_alchemists: Trader) -> None:
    """The list of the calculation is for the four crafts of two days."""
    t = two_alchemists
    page = t.get(f"/api/recipes/{ARCANITE}")
    calculated = {s["item_id"]: s["qty"] for s in page["calc"]["details"]["shopping"]}
    advised = {s["item_id"]: s["qty"] for s in page["opportunity"]["shopping"]}
    assert (page["calc"]["best_qty"], calculated) == (4, {ORE: 4, CRYSTAL: 4})
    assert (page["opportunity"]["qty"], advised) == (2, {ORE: 2, CRYSTAL: 2})
    [row] = t.get("/api/plan")["crafts"]
    assert {s["item_id"]: s["cost"] for s in row["details"]["shopping"]} == {
        s["item_id"]: s["cost"] for s in page["opportunity"]["shopping"]
    }


# -- the advice against the outcome -----------------------------------------------------


def test_the_prediction_of_a_craft_counts_its_units(me: Trader) -> None:
    """Spec 09, `/api/advice-scores`: one craft of five bars, all sold."""
    t = me
    t.db.execute("UPDATE recipe SET yield_min = 5, yield_max = 5 WHERE recipe_id = %s", (ARCANITE,))
    t.set(characters=[alchemist("Aldra")], budget=10_000_000, min_profit=1)
    t.buy(BAR, 1, 9_400)
    t.buy(CRYSTAL, 1, 142_000)
    [row] = [r for r in t.get("/api/plan")["crafts"] if r["recipe_id"] == ARCANITE]
    assert (row["qty"], row["details"]["units"]) == (1, 5)
    t.craft(ARCANITE, opp_id=row["opp_id"])
    for sold, predicted in ((2, core.share(row["exp_profit"], 2, 5)), (3, row["exp_profit"])):
        sale = {"house_id": 111, "sku_id": t.skus[ARCANITE_BAR], "side": "sell", "qty": sold}
        assert t.http.post("/api/trades", json={**sale, "unit_price": 300_000}).status_code == 201
        [score] = t.get("/api/advice-scores")["items"]
        assert score["pred_profit"] == predicted
    assert score["done"] is True


# -- characters of both factions ---------------------------------------------------------


def test_an_alchemist_of_the_other_faction_makes_nothing_here(me: Trader) -> None:
    """Spec 08 section 2: one alchemist on the Alliance's house, one on the Horde's."""
    t = me
    both = [alchemist("Aldra"), alchemist("Horim", house=114)]
    t.set(characters=both, budget=10_000_000, min_profit=1)
    [row] = [r for r in t.get("/api/plan")["crafts"] if r["recipe_id"] == ARCANITE]
    assert (row["qty"], row["cooldown"]["characters"]) == (1, 1)
    # the Horde's transmute holds nobody here, however it is known; one on Blackwater does
    addon_cast(t, "Horim", 5, house=114)
    t.buy(UNDEATH, 1, 20_000, ago=4, house=114)
    t.craft(TO_WATER, house_id=114, ts=iso(3))
    assert planned(t) == {ARCANITE: 1}
    assert t.get(f"/api/recipes/{ARCANITE}")["cooldown"]["waiting"] == 0
    t.buy(UNDEATH, 1, 20_000, ago=4, house=117)
    t.craft(TO_WATER, house_id=117, ts=iso(2))
    assert planned(t) == {}
    # at home on Blackwater, where both factions trade, all count
    t.db.execute("UPDATE user_setting SET value = '117' WHERE key = 'home_house'")
    done = cooldowns.load(t.db, t.uid, 117, NOW, 2)
    assert len(done.waits["transmute"].ends) == 3


def test_settings_name_the_professions_of_the_home_house(me: Trader) -> None:
    t = me
    chars = [alchemist("Aldra", 200), alchemist("Horim", 300, MINING, house=114)]

    def used(**values: Any) -> dict[int, int]:
        body = t.http.put("/api/settings", json=values).json()
        assert t.get("/api/settings")["professions"] == body["professions"]
        return {p["id"]: p["skill"] for p in body["professions"]}

    assert used(characters=chars, home_house=111) == {ALCHEMY: 200}
    assert used(home_house=114) == {ALCHEMY: 300, MINING: 300}
    assert used(characters=[{**chars[0], "house_id": 117}, chars[1]]) == {
        ALCHEMY: 300,
        MINING: 300,
    }
    assert used(home_house=111) == {ALCHEMY: 200}
    assert used(characters=[chars[1]]) == {}


def test_the_smelting_of_the_other_faction_is_not_logged_here(me: Trader) -> None:
    t = me
    t.set(characters=[alchemist("Aldra"), alchemist("Horim", 300, MINING, house=114)])
    t.buy(ORE, 1, 3_000)
    t.buy(CRYSTAL, 1, 142_000)
    refused = t.craft(ARCANITE, status=400)
    assert "Thorium Bar" in refused["error"]


# -- who waits ---------------------------------------------------------------------------


def waits(t: Trader) -> tuple[int, int] | None:
    """Of the big transmutes in the plan: who waits, of how many."""
    found = [(c["waiting"], c["characters"]) for c in t.get("/api/plan")["cooldowns"]]
    return found[0] if found else None


def test_what_another_user_made_holds_nobody_here(pair: tuple[Trader, Trader]) -> None:
    a, b = pair
    for t in pair:
        t.set(characters=[alchemist("Aldra")], budget=10_000_000, min_profit=1)
        assert planned(t) == {ARCANITE: 1}
    b.buy(BAR, 1, 9_400)
    b.buy(CRYSTAL, 1, 142_000)
    b.craft(ARCANITE)
    assert (planned(a), waits(a)) == ({ARCANITE: 1}, None)
    assert (planned(b), waits(b)) == ({}, (1, 1))
    addon_cast(a, "Aldra", 2)
    assert (planned(a), waits(a)) == ({}, (1, 1))
    a.db.execute("DELETE FROM trade")
    assert (planned(b), waits(b)) == ({ARCANITE: 1}, None)  # the addon's cast is not theirs


def test_a_craft_of_30_hours_ago_still_holds(two_alchemists: Trader) -> None:
    """More than a day, less than the 47 hours of Arcanite; and both of one entry."""
    t = two_alchemists
    t.buy(BAR, 3, 9_400, ago=60)
    t.buy(CRYSTAL, 3, 142_000, ago=60)
    t.craft(ARCANITE, ts=iso(30))
    assert (planned(t), waits(t)) == ({ARCANITE: 1}, (1, 2))
    for trade in t.trades():
        if trade["side"] == "craft_out":
            assert t.http.delete(f"/api/trades/{trade['trade_id']}").status_code == 200
    assert (planned(t), waits(t)) == ({ARCANITE: 2}, None)
    t.craft(ARCANITE, 2, ts=iso(30))
    assert (planned(t), waits(t)) == ({}, (2, 2))


def test_a_cast_whose_recipe_was_written_down_long_before(two_alchemists: Trader) -> None:
    """The addon notes what a recipe takes once a session: here 60 hours ago, longer than any
    cooldown lasts and than the two days that count for the market."""
    addon_cast(two_alchemists, "Aldra", 40, learned=60)
    assert (planned(two_alchemists), waits(two_alchemists)) == ({ARCANITE: 1}, (1, 2))


def test_recipes_of_one_cooldown_that_not_everybody_can_make(me: Trader) -> None:
    """Arcanite needs 275, the water nothing we know of: one of the two can make the first, both
    the second. The page counts by the one that most can make."""
    t = me
    teach_arcanite(t.db)
    chars = [alchemist("Aldra", 300), alchemist("Emmo", 150)]
    t.set(characters=chars, budget=10_000_000, min_profit=1)
    assert planned(t) == {ARCANITE: 1}
    crafts = t.get("/api/opportunities?strategy=craft")["rows"]
    able = {r["recipe_id"]: r["cooldown"]["characters"] for r in crafts}
    assert able == {ARCANITE: 1, TO_WATER: 2}
    t.buy(BAR, 1, 9_400)
    t.buy(CRYSTAL, 1, 142_000)
    t.craft(ARCANITE)
    for first in (ARCANITE, TO_WATER):  # whichever has the better score and is read first
        t.db.execute("UPDATE opportunity SET score = (recipe_id = %s)::int + 1", (first,))
        assert (planned(t), waits(t)) == ({TO_WATER: 1}, (1, 2))
    # the recipe's own page counts its own
    page = t.get(f"/api/recipes/{ARCANITE}")
    assert (page["opportunity"], page["cooldown"]["characters"]) == (None, 1)


def test_the_recipe_page_says_who_waits(two_alchemists: Trader) -> None:
    t = two_alchemists
    t.buy(BAR, 2, 9_400)
    t.buy(CRYSTAL, 2, 142_000)
    advised = []
    for logged in range(3):
        page = t.get(f"/api/recipes/{ARCANITE}")
        view = page["cooldown"]
        advised.append(page["opportunity"] and page["opportunity"]["qty"])
        assert (view["characters"], view["waiting"], view["made"]) == (2, logged, logged)
        assert view["by"] == ("ledger" if logged else None)
        assert (view["ready_at"] is None) == (logged == 0)
        if logged < 2:
            t.craft(ARCANITE)
    assert advised == [2, 1, None]
