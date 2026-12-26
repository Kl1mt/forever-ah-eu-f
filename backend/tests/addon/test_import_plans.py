"""P18: which plan a purchase or a craft may have followed (spec 13 section 3.10)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from random import Random
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.addon import plans
from fah.addon.model import (
    BLACKWATER,
    DAY,
    HORDE,
    Hand,
    Interpretation,
    LedgerChange,
    NewRow,
    Opened,
    Plan,
    Proposal,
    Row,
    Why,
)
from fah.db import users
from fah.db.migrate import migrate
from fah.strategy import generate
from fah.strategy.strategies import Opportunity
from tests import conftest
from tests.addon.records import ALDA, BAG, CLOTH, HOUR, LEATHER, ORK, T0, World, entry

pytestmark = pytest.mark.db

ME, BOB = 1, 2
RECIPE = 1100
SMITH = [{"name": "Main", "house_id": 111, "professions": [{"id": 164, "skill": 300}]}]


@pytest.fixture(scope="module")
def tables() -> Iterator[psycopg.Connection]:
    with psycopg.connect(conftest.require_db_url(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(conn)
        assert users.create_user(conn, "bob", "").user_id == BOB
        yield conn


@pytest.fixture
def db(tables: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """What a test writes is gone after it."""
    with tables.transaction(force_rollback=True):
        yield tables


def plan(db: psycopg.Connection, before: int = HOUR, **columns: Any) -> Plan:
    """Stores a plan that was made so many seconds before `T0`: 10 cloth at up to 1,000 each."""
    made = datetime.fromtimestamp(T0 - before, UTC)
    row: dict[str, Any] = {
        "generated_at": made,
        "snapshot_ts": made,
        "strategy": "dip",
        "buy_house": 111,
        "sell_house": 111,
        "sku_id": CLOTH,
        "qty": 10,
        "max_buy_price": 1_000,
        "buy_cost": 10_000,
        "sell_price": 3_200,
        "exp_profit": 20_000,
        "cons_profit": 15_000,
        "roi": 2.0,
        "days_to_sell": 1.0,
        "confidence": 0.8,
        "score": 5.0,
        "active": False,  # a newer snapshot has replaced it
        "profile": "balanced",
    } | columns
    names, places = ", ".join(row), ", ".join(["%s"] * len(row))
    got = db.execute(
        f"INSERT INTO opportunity ({names}) VALUES ({places}) RETURNING opp_id",  # noqa: S608
        list(row.values()),
    ).fetchone()
    assert got is not None
    away = row["strategy"] != "craft" and row["sell_house"] != row["buy_house"]
    return Plan(got[0], row["strategy"], row["sell_house"] if away else None)


def flip(strategy: str, buy: int, sell: int, sku: int, score: float = 1.0) -> Opportunity:
    money = 1_000, 10_000, 3_200, 20_000, 15_000
    return Opportunity(strategy, buy, sell, sku, 10, *money, 2.0, 1.0, 0.8, score)


def craft_plan(
    db: psycopg.Connection, before: int = HOUR, *, tier: str = "A", owner: int = 0, **columns: Any
) -> Plan:
    """Of the shared run, for users without professions, unless `owner` says something else."""
    craft: dict[str, Any] = {
        "strategy": "craft",
        "sku_id": BAG,
        "recipe_id": RECIPE,
        "profile": None,
        "user_id": owner,
        "details": Jsonb({"tier": tier}),
    }
    return plan(db, before, **craft | columns)


def bought(
    t: int = 0, qty: int = 10, total: int = 10_000, *, house: int | None = 111, n: int = 1
) -> Proposal:
    return entry("purchase", n, Row(T0 + t, house, CLOTH, "buy", qty, total))


def crafted(t: int = 0, *, n: int = 9, guid: str = ALDA, ability: int | None = RECIPE) -> Proposal:
    house = HORDE if guid == ORK else 111
    used = Row(T0 + t, house, CLOTH, "craft_in", 6, 0, craft="a")
    made = Row(T0 + t, house, BAG, "craft_out", 1, 0, craft="a")
    return entry("craft", n, used, made, guid=guid, ability=ability, crafts=1)


def offered(
    db: psycopg.Connection,
    *entries: Proposal,
    uid: int = ME,
    first: LedgerChange | None = None,
) -> list[Plan | None]:
    """The plan that the page would offer for each of these entries."""
    found = Interpretation(proposals=list(entries))
    opened = Opened(World().source(), found, first, None, (), (), None, "")
    got = plans.fitting(db, uid, opened)
    assert set(got) <= {p.key for p in entries}
    return [got.get(p.key) for p in entries]


# --- purchases ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "fits"),
    [(2 * HOUR, False), (2 * HOUR - 1, True), (0, True), (-1, False)],
    ids=["two hours old", "a second younger", "of the same second", "made after the purchase"],
)
def test_a_plan_from_the_two_hours_before_a_purchase(
    db: psycopg.Connection, before: int, fits: bool
) -> None:
    dip = plan(db, before)
    assert offered(db, bought()) == [dip if fits else None]


def test_the_newest_plan_counts(db: psycopg.Connection) -> None:
    plan(db, 100 * 60)
    newest = plan(db, 40 * 60, strategy="vendor", profile=None)
    plan(db, 70 * 60)
    assert offered(db, bought()) == [newest]
    twin = plan(db, 40 * 60)
    assert offered(db, bought()) == [twin]


def test_one_unit_must_not_cost_more_than_the_limit(db: psycopg.Connection) -> None:
    dearer = plan(db, 90 * 60, max_buy_price=1_001)
    limit = plan(db, 30 * 60, max_buy_price=1_000)
    assert offered(db, bought(qty=3, total=3_000)) == [limit]
    assert offered(db, bought(qty=3, total=3_001)) == [dearer]
    assert offered(db, bought(qty=3, total=3_004)) == [None]


BW = {"trade_blackwater": True}
AGGRESSIVE = {"risk_profile": "aggressive"}


@pytest.mark.parametrize(
    ("columns", "settings", "house", "seen"),
    [
        ({"sku_id": LEATHER}, {}, 111, False),
        ({"profile": "aggressive"}, {}, 111, False),
        ({"profile": "aggressive"}, AGGRESSIVE, 111, True),
        ({"profile": "balanced"}, AGGRESSIVE, 111, False),
        ({"strategy": "vendor", "profile": None}, AGGRESSIVE, 111, True),
        ({"strategy": "craft", "profile": None, "user_id": 0}, {}, 111, False),
        ({"strategy": "route"}, {}, 114, False),
        ({"buy_house": 114, "sell_house": 114}, {}, 114, False),
        ({"buy_house": 114, "sell_house": 114}, {"home_house": 114}, 114, True),
        ({"strategy": "route", "sell_house": BLACKWATER}, {}, 111, False),
        ({"strategy": "route", "sell_house": BLACKWATER}, BW, 111, True),
        ({"strategy": "route", "buy_house": BLACKWATER}, {}, BLACKWATER, False),
        ({"strategy": "route", "buy_house": BLACKWATER}, BW, BLACKWATER, True),
        ({"buy_house": BLACKWATER, "sell_house": BLACKWATER}, BW, BLACKWATER, False),
        (
            {"strategy": "cycle", "buy_house": BLACKWATER, "sell_house": BLACKWATER},
            BW,
            BLACKWATER,
            False,
        ),
    ],
    ids=[
        "another item",
        "another risk profile",
        "the user's own risk profile",
        "the profile the user had left",
        "a plan for every profile",
        "a craft plan of the same item",
        "bought on another house than the plan says",
        "a house of the other faction",
        "the home house of a Horde player",
        "sold on Blackwater, where this user does not trade",
        "sold on Blackwater, where this user trades",
        "bought on Blackwater, where this user does not trade",
        "bought on Blackwater, where this user trades",
        "a dip on Blackwater, for users who live there",
        "a cycle on Blackwater, for users who live there",
    ],
)
def test_only_plans_that_the_user_could_see(
    db: psycopg.Connection,
    columns: dict[str, Any],
    settings: dict[str, Any],
    house: int,
    seen: bool,
) -> None:
    users.write_settings(db, ME, settings)
    users.write_settings(db, BOB, {"home_house": BLACKWATER, "risk_profile": "conservative"})
    there = plan(db, **columns)
    assert offered(db, bought(house=house)) == [there if seen else None]


def test_the_best_of_the_active_plans_counts_as_on_the_dashboard(db: psycopg.Connection) -> None:
    """The plans for Blackwater are made after those for the home house, so they are always the
    newer ones. Taken for that, they would carry goods away that the user sells at home."""
    users.write_settings(db, ME, BW)
    plan(db, 40 * 60, score=9.0)
    dip = plan(db, 31 * 60, score=0.42)
    plan(db, 30 * 60, strategy="route", sell_house=BLACKWATER, score=0.25)
    assert offered(db, bought()) == [dip]
    plan(db, 10 * 60, score=0.24)
    route = plan(db, 10 * 60, strategy="route", sell_house=BLACKWATER, score=0.25)
    assert offered(db, bought()) == [route]


def test_a_plan_that_had_ended_counts_only_if_none_was_active(db: psycopg.Connection) -> None:
    """The user may have seen it before it ended."""
    users.write_settings(db, ME, BW)
    route = plan(db, 85 * 60, strategy="route", sell_house=BLACKWATER, score=1.29)
    dip = plan(db, 85 * 60, score=0.42)
    craft_plan(db, 60 * 60)  # crafts have runs of their own
    assert offered(db, bought()) == [route]
    plan(db, 40 * 60, buy_house=BLACKWATER, sell_house=BLACKWATER, sku_id=LEATHER)
    assert offered(db, bought()) == [dip]  # a run for Blackwater that no longer had the route
    plan(db, 20 * 60, sku_id=LEATHER)
    assert offered(db, bought()) == [dip]  # one for the home house without the dip: it ended last
    vendor = plan(db, 10 * 60, strategy="vendor", profile=None, score=0.01)
    assert offered(db, bought()) == [vendor]


def test_which_plans_were_active_follows_from_the_later_ones(db: psycopg.Connection) -> None:
    """Random runs, stored as the worker stores them, with a purchase a minute after each. What
    the table called active then is what counts for it later, when the table says it no more."""
    users.write_settings(db, ME, BW)
    rng = Random(5)
    seen: dict[int, tuple[int, float, int, datetime, Plan]] = {}  # the last run that had it first
    expected: list[Plan | None] = []
    for n in range(400):
        house = rng.choice((111, 114, BLACKWATER))
        kinds = [("dip", house, house), ("vendor", house, house)]
        for home in (111, 114) if house == BLACKWATER else (house,):
            kinds += [("route", home, BLACKWATER), ("route", BLACKWATER, home)]
        flips = [flip(*kind, CLOTH, rng.randint(1, 9)) for kind in kinds if rng.random() < 0.3]
        flips.append(flip("vendor", house, house, LEATHER))  # one that finds nothing leaves no row
        made = datetime.fromtimestamp(T0 + 600 * n, UTC)
        rows = [(None if o.strategy == "vendor" else "balanced", o) for o in flips]
        generate.write(db, house, made, made, rows)
        for opp_id, strategy, sell, score, since in db.execute(
            "SELECT opp_id, strategy, sell_house, score, generated_at FROM opportunity"
            " WHERE active AND buy_house = 111 AND sku_id = %s",
            (CLOTH,),
        ):
            there = Plan(opp_id, strategy, None if sell == 111 else sell)
            seen[opp_id] = (n, score, opp_id, since, there)
        first = made + timedelta(seconds=60) - plans.PURCHASE
        young = [row for row in seen.values() if row[3] > first]
        expected.append(max(young)[4] if young else None)
    assert offered(db, *(bought(600 * n + 60, n=n) for n in range(400))) == expected
    assert {p and p.strategy for p in expected} == {"dip", "vendor", "route", None}


def test_goods_go_only_where_their_character_can_carry_them(db: psycopg.Connection) -> None:
    users.write_settings(db, ME, BW)
    route = plan(db, strategy="route", buy_house=BLACKWATER, sell_house=111)
    row = bought(house=BLACKWATER).rows[0]
    assert offered(db, entry("purchase", 1, row), entry("purchase", 2, row, guid=ORK)) == [
        route,
        None,
    ]


# --- crafts ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "fits"),
    [(24 * HOUR, False), (24 * HOUR - 1, True), (0, True), (-1, False)],
    ids=["a day old", "a second younger", "of the same second", "made after the craft"],
)
def test_a_plan_from_the_24_hours_before_a_craft(
    db: psycopg.Connection, before: int, fits: bool
) -> None:
    there = craft_plan(db, before)
    assert offered(db, crafted()) == [there if fits else None]


def test_the_newest_plan_of_the_same_recipe_counts(db: psycopg.Connection) -> None:
    craft_plan(db, 20 * HOUR)
    newest = craft_plan(db, 3 * HOUR)
    craft_plan(db, 5 * HOUR)
    craft_plan(db, HOUR, recipe_id=RECIPE + 1)
    others = crafted(n=10, ability=RECIPE + 2), crafted(n=11, ability=None)
    assert offered(db, crafted(), *others) == [newest, None, None]


def test_the_number_of_a_recipe_can_be_any_that_the_file_says(db: psycopg.Connection) -> None:
    """The reader lets more through than the column of the recipes holds."""
    there = craft_plan(db)
    assert offered(db, crafted(ability=10**11), crafted(n=10)) == [None, there]


def test_units_and_money_can_be_as_much_as_the_letters_of_a_purchase_add_up_to(
    db: psycopg.Connection,
) -> None:
    """Many letters are one purchase, and then neither their money nor what the plan would have
    paid for their units has to fit into the columns of a trade."""
    there = plan(db, max_buy_price=10**9)
    entries = [
        bought(qty=10**10, total=10**19, n=1),
        bought(qty=10**10, total=10**19 + 1, n=2),
        bought(qty=1, total=10**20, n=3),
    ]
    assert offered(db, *entries) == [there, None, None]


def test_the_crafts_of_a_user_with_professions_are_their_own(db: psycopg.Connection) -> None:
    mine = craft_plan(db, 3 * HOUR, owner=ME)
    craft_plan(db, 2 * HOUR, owner=BOB)
    shared = craft_plan(db, HOUR, owner=0)
    assert offered(db, crafted()) == [shared]  # without professions: what everybody sees
    users.write_settings(db, ME, {"characters": SMITH})
    assert offered(db, crafted()) == [mine]


def test_a_craft_plan_that_the_risk_profile_refuses_was_not_seen(db: psycopg.Connection) -> None:
    """Crafts are stored as the most daring profile sees them (spec 08 section 4)."""
    seen = craft_plan(db, 4 * HOUR, tier="B")
    craft_plan(db, 3 * HOUR, tier="C")
    craft_plan(db, 2 * HOUR, tier="A", exp_profit=9_999)  # less than MIN_PROFIT
    assert offered(db, crafted()) == [seen]
    users.write_settings(db, ME, AGGRESSIVE)
    daring = craft_plan(db, HOUR, tier="C")
    assert offered(db, crafted()) == [daring]


def test_a_craft_plan_counts_on_the_houses_of_the_user_wherever_the_craft_was(
    db: psycopg.Connection,
) -> None:
    here = craft_plan(db, 3 * HOUR)
    craft_plan(db, 2 * HOUR, buy_house=114, sell_house=114)  # of users who live there
    assert offered(db, crafted(), crafted(n=10, guid=ORK)) == [here, here]


def test_no_plan_for_a_craft_of_units_without_a_known_purchase(db: psycopg.Connection) -> None:
    there = craft_plan(db)
    craft, other = crafted(), crafted(n=10)

    def ticked(*rows: tuple[Proposal, Why]) -> LedgerChange:
        used = Row(T0 - 1, 111, CLOTH, "adjust", 6, 0)
        return LedgerChange(rows=[NewRow(used, p.key, why, ()) for p, why in rows])

    lacks = ticked((craft, "unknown"), (other, "vendor"), (other, "move"))
    assert offered(db, craft, other, first=lacks) == [None, there]
    assert offered(db, craft, other, first=None) == [there, there]  # the ledger refuses


# --- both --------------------------------------------------------------------------------


@pytest.mark.parametrize("answer", ["take", "mine", None])
def test_no_plan_for_an_entry_that_a_trade_logged_by_hand_may_be(
    db: psycopg.Connection, answer: Any
) -> None:
    plan(db)
    craft_plan(db)
    hand = Hand((7,), answer)
    assert offered(db, replace(bought(), hand=hand), replace(crafted(), hand=hand)) == [None, None]


def test_no_plan_while_the_house_or_the_item_is_asked(db: psycopg.Connection) -> None:
    plan(db)
    item = entry("purchase", 2, Row(T0, 111, None, "buy", 10, 10_000), name="Tunic of the Owl")
    assert offered(db, bought(house=None), item) == [None, None]


def test_nothing_but_purchases_and_crafts_follows_a_plan(db: psycopg.Connection) -> None:
    plan(db)
    craft_plan(db)
    sale = entry("sale", 1, Row(T0, 111, CLOTH, "sell", 10, 10_000, 500))
    merchant = entry("merchant", 2, Row(T0, None, CLOTH, "vendor_sell", 10, 10_000))
    lost = entry("lost", 3, Row(T0, 111, CLOTH, "deposit_lost", 10, 100))
    correction = entry("correction", 4)
    assert offered(db, sale, merchant, lost, correction) == [None] * 4
    assert offered(db) == []


def test_every_entry_gets_its_own_plan_however_far_apart_they_are(db: psycopg.Connection) -> None:
    times = [-60 * DAY, -60 * DAY + 2 * HOUR, -30 * DAY, -4 * HOUR, 0]
    dips = [plan(db, 60 - t) for t in times]
    assert offered(db, *(bought(t, n=n) for n, t in enumerate(times))) == dips
    recipes = [craft_plan(db, 60 - t) for t in times]
    assert offered(db, *(crafted(t, n=n) for n, t in enumerate(times))) == recipes


def test_entries_that_share_a_query_have_each_a_time_of_their_own(db: psycopg.Connection) -> None:
    """The query reads all plans of the time that its entries span."""
    dips = bought(-HOUR, n=1), bought(0, n=2)
    old = plan(db, 2 * HOUR)  # two hours before the second one
    assert offered(db, *dips) == [old, None]
    late = plan(db, HOUR - 1)  # a second after the first one
    assert offered(db, *dips) == [old, late]
    crafts = crafted(-HOUR, n=3), crafted(0, n=4)
    old = craft_plan(db, 24 * HOUR)
    assert offered(db, *crafts) == [old, None]
    late = craft_plan(db, HOUR - 1)
    assert offered(db, *crafts) == [old, late]


def test_entries_share_a_query_until_a_pause_that_would_read_plans_for_nothing() -> None:
    evening = [bought(t, n=t) for t in (0, 60, 3 * HOUR, 6 * HOUR, 6 * HOUR + 60)]
    groups = plans._together(evening, plans.PURCHASE)
    assert [[p.ts - T0 for p in group] for group in groups] == [
        [0, 60, 3 * HOUR],
        [6 * HOUR, 6 * HOUR + 60],
    ]
