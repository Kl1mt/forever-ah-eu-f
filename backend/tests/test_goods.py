"""The goods that are held for the crafts of the plan (spec 07 section 6, "The goods of a craft
count once"). The shopping lists are those of the real calculation (`crafting.recipe_cost`)."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import pytest

from fah.strategy.allocator import Pick, Plan, allocate
from fah.strategy.crafting import Market, RecipeDef, recipe_cost, shopping_list, units
from fah.strategy.goods import Goods
from fah.strategy.reagents import supply
from fah.strategy.strategies import Opportunity

HOUSE = 111
ORE, BAR, CRYSTAL, LEATHER, THREAD, CLOTH, BOLT, STONE, PLATE = range(101, 110)
Needs = Sequence[tuple[int, int]]
Held = Mapping[int, int]


def recipe(rid: int, product: int, needs: Needs, gives: tuple[int, int] = (1, 1)) -> RecipeDef:
    return RecipeDef(rid, 1, f"R{rid}", product, *gives, tuple(needs))


SMELT = recipe(901, BAR, [(ORE, 1)])
WEAVE = recipe(902, BOLT, [(CLOTH, 5)])


class Shop:
    """A market with one price per item, and the recipes by which the user makes reagents."""

    def __init__(
        self,
        prices: Mapping[int, int],
        subs: Sequence[RecipeDef] = (SMELT,),
        vendor: Mapping[int, int] | None = None,
    ) -> None:
        self.prices = {THREAD: 10, **prices}
        self.vendor = {THREAD: 10} if vendor is None else vendor
        self.makers: dict[int, list[RecipeDef]] = {}
        for r in subs:
            self.makers.setdefault(r.product, []).append(r)
        self.recipes = {r.recipe_id: r for r in subs}
        books = {i: ((p, 10**6),) for i, p in prices.items()}
        self.market = Market(books, self.vendor, self.makers, True)

    def craft(self, sku: int, needs: Needs, qty: int, score: float, **details: Any) -> Opportunity:
        """`qty` crafts of a recipe for the product `sku` (its id, too), with its list. Every
        craft earns a tenth of its cost. `cost`: what the market asks for all of them now."""
        r = self.recipes[sku] = recipe(sku, sku, needs)
        cost = recipe_cost(self.market, r, qty)
        assert cost.complete and cost.cost
        lines = shopping_list(cost.parts)
        if (now := details.pop("cost", None)) is not None:
            lines = [{**line, "cost": line["cost"] * now // cost.cost} for line in lines]
        total = sum(line["cost"] for line in lines)
        hours = details.pop("hours", 0)
        details |= {"recipe_id": sku, "units": units(qty, 1), "shopping": lines}
        details["cooldown_s"] = hours * 3600 or None
        return row("craft", sku, qty, total, score, details)

    def goods(self, held: Held, **more: Any) -> Goods:
        """The stock. `fresh`: the units bought from a flip of now; `aside`: for something else."""
        for key in ("fresh", "aside"):
            more[key] = {HOUSE: more.get(key) or {}}
        return Goods({HOUSE: dict(held)}, self.recipes, self.makers, {}, self.vendor, **more)

    def cost(self, held: Held) -> int:
        return sum(n * self.prices[i] for i, n in held.items())

    def plan(
        self,
        opps: Sequence[Opportunity],
        budget: int,
        held: Held,
        classes: Mapping[int, int] | None = None,
        other: int = 0,
        **more: Any,
    ) -> Plan:
        """The plan with the goods `held`, bought at the prices of the market, and `other` stock.
        Every product is a class of its own, unless `classes` says something else."""
        paid: Mapping[int, int] = more.pop("paid", {})
        return allocate(
            opps,
            budget,
            classes.get if classes else lambda sku: sku,
            spent=other + self.cost(held),
            paid=lambda o: paid.get(o.sku_id, 0),
            goods=self.goods(held, **more),
        )


def row(
    strategy: str, sku: int, qty: int, cost: int, score: float, details: dict[str, Any]
) -> Opportunity:
    return Opportunity(
        strategy=strategy,
        buy_house=HOUSE,
        sell_house=HOUSE,
        sku_id=sku,
        qty=qty,
        max_buy_price=0,
        buy_cost=cost,
        sell_price=0,
        exp_profit=cost // 10,
        cons_profit=cost // 20,
        roi=0.1,
        days_to_sell=1.0,
        confidence=1.0,
        score=score,
        details=details,
    )


def flip(sku: int, qty: int, cost: int, score: float) -> Opportunity:
    return row("dip", sku, qty, cost, score, {})


def rows(plan: Plan) -> list[tuple[int, int]]:
    return [(p.opp.sku_id, p.opp.qty) for p in plan.buys]


def lacks(p: Pick) -> dict[int, int]:
    """The units that are to be bought for a craft."""
    assert p.need is not None
    out = Counter[int]()
    for line, n in zip(p.opp.details["shopping"], p.need.missing, strict=True):
        assert 0 <= n <= line["qty"]
        out[line["item_id"]] += n
    return dict(+out)


def goods_of(p: Pick) -> dict[int, int]:
    assert p.need is not None
    return dict(p.need.goods)


SHOP = Shop({ORE: 30, BAR: 95, CRYSTAL: 1_400, LEATHER: 50, CLOTH: 20})


# -- what a craft still needs ------------------------------------------------------------


def test_reagents_that_are_held_count_once() -> None:
    """20 crafts of 2 leather and 2 thread for 2,400, and 2 of a crystal and a bar (of ore) for
    2,860. The budget of 6,000 has room for both, but not for both and their reagents."""
    boots = SHOP.craft(1, [(LEATHER, 2), (THREAD, 2)], 20, 0.5)
    arcanite = SHOP.craft(2, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47)
    opps = [boots, arcanite]
    assert [o.buy_cost for o in opps] == [2_400, 2_860]
    first = SHOP.plan(opps, 6_000, {})
    assert (rows(first), first.used) == ([(1, 20), (2, 2)], 5_260)
    assert [(p.charge, goods_of(p)) for p in first.buys] == [(2_400, {}), (2_860, {})]
    # the plan is the same and uses the same gold while the user works through the list
    for held in (
        {LEATHER: 40},
        {LEATHER: 25, CRYSTAL: 1},
        {LEATHER: 40, THREAD: 40, CRYSTAL: 2},
        {LEATHER: 40, THREAD: 40, CRYSTAL: 2, ORE: 2},
    ):
        got = SHOP.plan(opps, 6_000, held)
        assert (rows(got), got.used, got.capital) == ([(1, 20), (2, 2)], 5_260, 5_260)
        assert [p.replanned for p in got.buys] == [False, False]
    assert got.charged == 0 and got.spent == 5_260
    assert [goods_of(p) for p in got.buys] == [{LEATHER: 40, THREAD: 40}, {CRYSTAL: 2, ORE: 2}]
    assert [(p.charge, lacks(p)) for p in got.buys] == [(0, {}), (0, {})]
    half = SHOP.plan(opps, 6_000, {LEATHER: 25, CRYSTAL: 1}).buys
    assert [lacks(p) for p in half] == [{LEATHER: 15, THREAD: 40}, {CRYSTAL: 1, ORE: 2}]
    assert [p.charge for p in half] == [1_150, 1_460]
    # more than the crafts need counts as any stock does: 3,000 held and 400 for the thread
    # leave 2,600, too little for the second craft
    got = SHOP.plan(opps, 6_000, {LEATHER: 60})
    assert (rows(got), got.used) == ([(1, 20)], 3_400)


def test_a_unit_that_is_held_counts_for_one_craft() -> None:
    boots = SHOP.craft(1, [(LEATHER, 2)], 10, 0.5)
    gloves = SHOP.craft(2, [(LEATHER, 1), (CLOTH, 1)], 10, 0.4)
    plan = SHOP.plan([boots, gloves], 10_000, {LEATHER: 25})
    assert [goods_of(p) for p in plan.buys] == [{LEATHER: 20}, {LEATHER: 5}]
    assert plan.charged == 5 * 50 + 10 * 20
    assert plan.used == 1_000 + 700


def test_what_is_made_of_the_list_stands_for_it() -> None:
    """The list names ore. Bars that are there need not be made, so their ore is not bought."""
    rods = SHOP.craft(1, [(BAR, 3)], 4, 0.5)
    assert [(s["item_id"], s["qty"]) for s in rods.details["shopping"]] == [(ORE, 12)]
    for held, missing in (({ORE: 5}, 7), ({BAR: 5}, 7), ({BAR: 5, ORE: 4}, 3), ({BAR: 20}, 0)):
        need = SHOP.goods(held).need(rods)
        assert (need.missing, need.cost) == ((missing,), missing * 30)
        # only what the list names, as in the first walk
        own = SHOP.goods(held).need(rods, own=True)
        assert own.missing == (12 - held.get(ORE, 0),)
    assert SHOP.goods({BAR: 20}).need(rods).goods == {BAR: 12}


def test_raw_goods_help_a_ready_made_reagent_only_when_they_are_complete() -> None:
    """Enchanted leather is cheaper to buy than to make of leather and a crystal. Ten leather
    alone save nothing: the crystals are missing."""
    enchant = recipe(903, PLATE, [(LEATHER, 1), (CRYSTAL, 1)])
    shop = Shop({LEATHER: 1_119, CRYSTAL: 12_500, PLATE: 12_789}, [enchant])
    boots = shop.craft(1, [(PLATE, 1)], 10, 0.5)
    assert (boots.details["shopping"][0]["item_id"], boots.buy_cost) == (PLATE, 127_890)
    need = shop.goods({LEATHER: 10}).need(boots)
    assert (need.cost, need.goods) == (127_890, {})  # the leather is free for others
    need = shop.goods({LEATHER: 10, CRYSTAL: 3}).need(boots)
    assert (need.missing, need.cost) == ((7,), 7 * 12_789)
    assert need.goods == {LEATHER: 3, CRYSTAL: 3}


def test_goods_of_one_line_are_not_given_to_another_reagent() -> None:
    """The list buys 2 bars ready made and 6 ore for 3 plates. Four ore would make a bar, but
    they were bought for the plates."""
    smelt, press = recipe(903, BAR, [(ORE, 4)]), recipe(904, PLATE, [(ORE, 2)])
    shop = Shop({ORE: 271, BAR: 329, PLATE: 907}, [smelt, press])
    armour = shop.craft(1, [(BAR, 2), (PLATE, 3)], 1, 0.5)
    assert (armour.buy_cost, len(armour.details["shopping"])) == (2 * 329 + 6 * 271, 2)
    for ore in range(7):
        assert shop.goods({ORE: ore}).need(armour).cost == 2_284 - 271 * ore
    # with four more than the plates take, one bar is made of them
    assert shop.goods({ORE: 10}).need(armour).cost == 329


def test_a_reagent_that_is_made_in_varying_numbers() -> None:
    """Bombs come 1 to 4 at a time. The list counts with the average, so the whole list is
    enough: nothing more is asked for."""
    bomb = recipe(903, PLATE, [(STONE, 4), (CLOTH, 2)], (1, 4))
    shop = Shop({STONE: 200, CLOTH: 100}, [bomb])
    device = shop.craft(1, [(PLATE, 1)], 50, 0.5)
    listed = {s["item_id"]: s["qty"] for s in device.details["shopping"]}
    assert listed == {STONE: 80, CLOTH: 40}
    assert shop.goods(listed).need(device).cost == 0
    assert shop.goods({STONE: 80}).need(device).cost == 40 * 100


def test_a_leftover_of_the_other_recipe_changes_nothing() -> None:
    """Gold bars are smelted of ore or transmuted of iron. One iron bar in the bags does not
    make the ten ore, or the crystals that are there, be asked for again."""
    subs = [recipe(903, BAR, [(ORE, 1)]), recipe(904, BAR, [(STONE, 1)])]
    shop = Shop({ORE: 1_000, CRYSTAL: 9_000}, subs)
    ring = shop.craft(1, [(BAR, 1), (CRYSTAL, 1)], 10, 0.5)
    for held in ({CRYSTAL: 10}, {CRYSTAL: 10, STONE: 1}):
        assert shop.goods(held).need(ring).cost == 10 * 1_000
    assert shop.goods({CRYSTAL: 10, STONE: 1, ORE: 4}).need(ring).cost == 6 * 1_000


def test_missing_units_cost_the_average_of_the_list() -> None:
    """Rounded half up. Of an item on two lines the cheaper one is bought first, so the dearer
    one is missing."""
    goods = Goods({HOUSE: {ORE: 1}}, {1: recipe(1, 1, [(ORE, 1)])}, {}, {}, {})

    def need(*lines: tuple[int, int]) -> tuple[int, tuple[int, ...]]:
        shopping = [{"item_id": ORE, "qty": n, "cost": cost} for n, cost in lines]
        total = sum(cost for _, cost in lines)
        details = {"recipe_id": 1, "units": 1, "shopping": shopping}
        got = goods.need(row("craft", 1, sum(n for n, _ in lines), total, 0.5, details))
        return got.cost, got.missing

    assert need((2, 61)) == (31, (1,))  # 30.5
    assert need((3, 100)) == (67, (2,))  # 66.67
    assert need((2, 200), (3, 90)) == (200 + 60, (2, 2))
    assert need((3, 90), (2, 200)) == (60 + 200, (2, 2))


# -- crafts for which the budget has no room ---------------------------------------------


def test_a_craft_without_room_is_made_of_what_is_held() -> None:
    """The stock ties up the whole budget: nothing is bought, and the crafts that the goods
    allow are made instead of selling the goods."""
    opps = [
        SHOP.craft(1, [(LEATHER, 2), (THREAD, 1)], 20, 0.5),
        SHOP.craft(2, [(LEATHER, 1)], 10, 0.9),
    ]
    held = {LEATHER: 30, THREAD: 30}
    got = SHOP.plan(opps, 1_000, held)
    # the better one first, then 10 of the 20 with the leather that is left
    assert rows(got) == [(2, 10), (1, 10)]
    assert [p.replanned for p in got.buys] == [False, True]
    assert (got.used, got.charged, got.capital) == (1_800, 0, 500 + 1_100)
    assert got.skipped == {}
    # too few to be worth it (`MIN_PROFIT`): 10 of them earn 110
    assert rows(SHOP.plan(opps, 1_000, held, min_profit=110)) == [(2, 10), (1, 10)]
    got = SHOP.plan(opps, 1_000, held, min_profit=111)
    assert (rows(got), got.skipped) == ([(2, 10)], {"does not fit": 1})
    # only vendors sell the thread that is missing: it is bought while the budget allows
    held = {LEATHER: 30}
    got = SHOP.plan(opps, 1_600, held)
    assert (rows(got), got.used, lacks(got.buys[1])) == ([(2, 10), (1, 10)], 1_600, {THREAD: 10})
    assert rows(SHOP.plan(opps, 1_540, held)) == [(2, 10), (1, 4)]
    assert rows(SHOP.plan(opps, 1_500, held)) == [(2, 10)]


def test_goods_that_vendors_sell_are_no_reason_to_make_a_craft() -> None:
    """A craft of thread alone does not fit. It stays out with some leather or thread in the
    bags as it did without; else it would take the thread that another craft was given."""
    string = SHOP.craft(1, [(THREAD, 10)], 20, 0.5)
    for held in ({}, {LEATHER: 5}, {THREAD: 30}):
        plan = SHOP.plan([string], 2_600, held)
        assert rows(plan) == [] and plan.skipped == {"does not fit": 1}


def test_goods_go_to_the_craft_they_were_bought_for() -> None:
    """The boots have the better score, but 2,000 are over the half of 3,900 that an item class
    may hold, so the gloves are planned. Their leather does not bring the boots back."""
    boots = SHOP.craft(1, [(LEATHER, 2)], 20, 0.9)
    gloves = SHOP.craft(2, [(LEATHER, 1), (CLOTH, 2)], 20, 0.5)
    for held in ({}, {LEATHER: 20}, {LEATHER: 20, CLOTH: 40}):
        plan = SHOP.plan([boots, gloves], 3_900, held)
        assert (rows(plan), plan.used) == ([(2, 20)], 1_800)
        assert plan.skipped == {"does not fit": 1}
    # leather that the gloves leave over: the boots are made of it
    plan = SHOP.plan([boots, gloves], 3_900, {LEATHER: 26, CLOTH: 40})
    assert (rows(plan), plan.used) == ([(1, 3), (2, 20)], 2_100)


def test_raw_goods_stay_with_the_craft_whose_list_names_them() -> None:
    """The bags have the better score, and their bolts could be woven of the cloth that was
    bought for the bandages. But their list buys the bolts, so the bandages keep the cloth."""
    shop = Shop({CLOTH: 510, BOLT: 2_000}, [WEAVE])
    bags = shop.craft(1, [(BOLT, 5)], 8, 0.9)
    bandages = shop.craft(2, [(CLOTH, 2)], 90, 0.6)
    assert (bags.buy_cost, bandages.buy_cost) == (80_000, 91_800)
    for held in ({}, {CLOTH: 180}, {BOLT: 40}, {CLOTH: 180, BOLT: 40}):
        plan = shop.plan([bags, bandages], 190_000, held, other=15_000)
        assert (rows(plan), plan.used) == ([(1, 8), (2, 90)], 186_800)
    # with nothing to do for the bandages the cloth is woven
    plan = shop.plan([bags], 190_000, {CLOTH: 180})
    assert (rows(plan), plan.charged) == ([(1, 8)], 80_000 - 36 * 2_000)
    # half of the cloth is there, and the other half is 800 more than there is room for
    bags = shop.craft(1, [(BOLT, 5)], 8, 1.3)
    plan = shop.plan([bags, bandages], 190_000, {CLOTH: 90}, other=19_000)
    assert (rows(plan), plan.used) == ([(1, 8), (2, 90)], 190_800)


def test_a_stock_over_the_budget_leaves_complete_crafts_alone() -> None:
    """All the goods of the gloves are there. The bags have the better score and use the same
    leather, but never had room. A stock 1 copper over the budget must not give it to them."""
    bags = SHOP.craft(1, [(LEATHER, 3), (CRYSTAL, 1)], 10, 0.9)
    gloves = SHOP.craft(2, [(LEATHER, 2), (CLOTH, 5)], 10, 0.5)
    held = {LEATHER: 20, CLOTH: 50, CRYSTAL: 2}
    for budget in (4_801, 4_800, 4_799, 3_000):
        plan = SHOP.plan([bags, gloves], budget, held)
        assert (rows(plan), plan.used) == ([(2, 10)], 4_800)


# -- crafts that are begun ---------------------------------------------------------------


def test_what_is_begun_comes_before_what_is_new() -> None:
    """Gloves and bags cost 2,000 each, and there is room for one of them. The bags earn more on
    their gold. With half of the cloth there, though, the gloves earn more on what is still to
    be spent: 0.5 x 2,000 / 1,000 = 1.0 against 0.9."""
    bags = SHOP.craft(1, [(LEATHER, 2)], 20, 0.9)
    gloves = SHOP.craft(2, [(CLOTH, 5)], 20, 0.5)

    def plan(cloth: int) -> list[tuple[int, int]]:
        return rows(SHOP.plan([bags, gloves], 10_000, {CLOTH: cloth}, other=6_900))

    assert plan(0) == [(1, 20)]
    assert plan(44) == [(1, 20), (2, 8)]  # 0.5 x 2,000 / 1,120 = 0.89
    assert plan(45) == [(2, 20)]  # 0.5 x 2,000 / 1,100 = 0.91
    assert plan(50) == plan(100) == [(2, 20)]
    # with room for both the rows of the page keep their places
    assert rows(SHOP.plan([bags, gloves], 10_000, {CLOTH: 50}, other=5_000)) == [(1, 20), (2, 20)]


def test_a_begun_craft_stays_when_its_product_is_cheap_to_buy() -> None:
    """A product is bought once. A flip of the boots does not replace the boots whose leather
    is there."""
    boots = SHOP.craft(1, [(LEATHER, 2)], 20, 0.5)
    offer = flip(1, 5, 900, 0.8)
    for leather, strategy in ((0, "dip"), (20, "craft"), (40, "craft")):
        plan = SHOP.plan([boots, offer], 10_000, {LEATHER: leather})
        assert [p.opp.strategy for p in plan.buys] == [strategy]


def test_a_craft_keeps_its_goods_when_a_flip_takes_the_room_of_its_class() -> None:
    """All the goods of 23 gloves are there: 4,600 of the 5,000 that one item class may hold. A
    new flip of the class has the better score and costs 460. Shoulders of the same goods would
    fit beside it, and most of the cloth would be left over."""
    gloves = SHOP.craft(1, [(LEATHER, 2), (CLOTH, 5)], 23, 0.37)
    shoulders = SHOP.craft(2, [(LEATHER, 4), (CLOTH, 1)], 8, 0.16)
    offer = flip(3, 1, 460, 0.38)

    def plan(cons_profit: int) -> tuple[list[tuple[int, int]], dict[int, int]]:
        opps = [replace(gloves, cons_profit=cons_profit), shoulders, offer]
        goods = SHOP.goods({LEATHER: 46, CLOTH: 115})
        got = allocate(opps, 10_000, lambda sku: 1, spent=4_600, goods=goods)
        return rows(got), goods.left[HOUSE]

    assert plan(230) == plan(170) == ([(1, 23)], {LEATHER: 0, CLOTH: 0})
    # unless the others earn more: 88 and 23, and of the goods left over 7 gloves with 46
    assert plan(150) == ([(3, 1), (1, 7), (2, 8)], {LEATHER: 0, CLOTH: 72})


def test_what_goods_are_unused() -> None:
    """Those that no craft has, except what is there for something else or was bought from a flip
    of now."""
    gloves = SHOP.craft(1, [(LEATHER, 2), (CLOTH, 5)], 1, 0.5)
    goods = SHOP.goods({LEATHER: 9, CLOTH: 30, ORE: 7}, aside={LEATHER: 4}, fresh={CLOTH: 10})
    price = {LEATHER: 50, CLOTH: 20}
    assert goods.unused(price) == 5 * 50 + 20 * 20
    goods.take(gloves, goods.need(gloves))
    assert goods.unused(price) == 3 * 50 + 15 * 20


def test_a_craft_that_is_begun_is_finished() -> None:
    """The boots cost 6,000. With half of the leather there they may go beyond the budget of
    20,000, by 5% of it at most: 3,000 are missing, and 2,000 are left."""
    boots = SHOP.craft(1, [(LEATHER, 2)], 60, 0.5)

    def plan(leather: int, other: int) -> tuple[list[tuple[int, int]], int]:
        got = SHOP.plan([boots], 20_000, {LEATHER: leather}, other=other)
        return rows(got), got.used

    assert plan(60, 15_000) == ([(1, 60)], 21_000)
    # more than that, or less than half of the goods: as often as the leather allows
    assert plan(60, 15_001) == ([(1, 30)], 18_001)
    assert plan(59, 15_000) == ([(1, 29)], 17_950)
    assert plan(59, 14_000) == ([(1, 60)], 20_000)
    # a stock that is over the budget itself has used up a part of the 5%
    assert plan(100, 15_000) == ([(1, 60)], 21_000)
    assert plan(100, 15_001) == ([(1, 50)], 20_001)
    assert plan(120, 25_000) == ([(1, 60)], 31_000)


def test_the_five_percent_are_for_all_crafts_together() -> None:
    boots = SHOP.craft(1, [(LEATHER, 2)], 20, 0.5)
    gloves = SHOP.craft(2, [(CLOTH, 5)], 20, 0.4)
    held = {LEATHER: 20, CLOTH: 50}
    # each of them lacks 1,000: the first takes the 500 that are left and 500 of the 1,000
    plan = SHOP.plan([boots, gloves], 20_000, held, other=17_500)
    assert (rows(plan), plan.used) == ([(1, 20), (2, 10)], 20_500)
    # what is over the budget for them does not cut a flip that was bought and logged
    goods = flip(3, 5, 900, 0.3)
    plan = SHOP.plan([boots, gloves, goods], 20_000, held, other=17_500, paid={3: 900})
    assert rows(plan) == [(1, 20), (2, 10), (3, 5)]


def test_goods_of_a_craft_that_leaves_the_plan_are_used_by_another() -> None:
    """The bags are begun, but there is no gold for the crystal and no bag without it. Two pairs
    of gloves are made of the leather."""
    bags = SHOP.craft(1, [(LEATHER, 40), (CRYSTAL, 1)], 1, 0.9)
    gloves = SHOP.craft(2, [(LEATHER, 20)], 5, 0.5)
    plan = SHOP.plan([bags, gloves], 10_000, {LEATHER: 40}, other=8_000)
    assert (rows(plan), plan.charged) == ([(2, 2)], 0)


def transmutes() -> list[Opportunity]:
    """Arcanite, a tenth dearer now: 3,146 for two. And one that earns less for the cooldown."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47, cost=3_146)
    essence = SHOP.craft(2, [(LEATHER, 1)], 2, 0.3, hours=23)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    return [arcanite, essence]


def test_a_begun_transmute_keeps_its_cooldown() -> None:
    """Its reagents were cheaper: now they cost more than the half of 6,000 that an item class
    may hold. The other transmute does not get the cooldown, and the crystals stay."""
    opps = transmutes()
    assert rows(SHOP.plan(opps, 6_000, {})) == [(2, 2)]
    got = SHOP.plan(opps, 6_000, {CRYSTAL: 2, BAR: 1, ORE: 1})
    assert rows(got) == [(1, 2)] and got.charged == 0
    assert got.skipped == {"share a cooldown with a craft in the plan": 1}


def test_a_begun_transmute_gives_way_for_more_than_a_sale_would_cost() -> None:
    """Two Arcanite of 1,430 each earn 143, and the other transmute earns 150 in the same time.
    The auction house would take 5% of the crystals and bars that are there."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47)
    air = SHOP.craft(2, [(CLOTH, 75)], 2, 0.4, hours=47)
    assert (arcanite.cons_profit, air.cons_profit) == (143, 150)
    for o in (arcanite, air):
        o.details["cooldown_group"] = "transmute"

    def plan(held: Held) -> list[tuple[int, int]]:
        return rows(SHOP.plan([arcanite, air], 20_000, held, cut_bps={HOUSE: 500}))

    assert plan({}) == [(2, 2)]
    assert plan({ORE: 2}) == [(2, 2)]  # 3 of the 60
    assert plan({CRYSTAL: 1}) == plan({CRYSTAL: 2, ORE: 2}) == [(1, 2)]  # 70 and 143
    assert plan({CRYSTAL: 1, CLOTH: 75}) == [(2, 2)]  # 75 on both sides: 143 + 70, 150 + 75


def test_goods_of_a_transmute_that_is_not_made_change_nothing() -> None:
    """The transmutes stand at the place of the best of them. All the leather of the worse one is
    there. That does not bring Arcanite forward, for which the budget has no room."""
    opps = [*transmutes(), flip(3, 5, 3_000, 0.5)]
    for leather in (0, 1, 2):
        plan = SHOP.plan(opps, 20_000, {LEATHER: leather}, other=16_800)
        assert (rows(plan), plan.used) == ([(3, 5), (2, 2)], 16_800 + 3_100)
    # its own crystal does
    plan = SHOP.plan(opps, 20_000, {CRYSTAL: 1}, other=16_800)
    assert rows(plan) == [(1, 2)]


def test_a_transmute_is_made_once_at_least_before_another_takes_the_cooldown() -> None:
    """Goods for one cast are there, and no room for those of the second: one of two casts is
    half of the craft, one of three a third."""
    arcanite, essence = transmutes()
    three = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 3, 0.4, hours=47)
    three.details["cooldown_group"] = "transmute"
    for o in (arcanite, three):
        got = SHOP.plan([o, essence], 2_000, {CRYSTAL: 1, BAR: 1}, other=400)
        assert (rows(got), got.used) == ([(1, 1)], 400 + 1_495)
        assert got.skipped == {"share a cooldown with a craft in the plan": 1}
        # a single cast is worth it, whatever it earns
        got = SHOP.plan([o, essence], 2_000, {CRYSTAL: 1, BAR: 1}, other=400, min_profit=10_000)
        assert rows(got) == [(1, 1)]
        # the bars alone make nothing
        assert rows(SHOP.plan([o, essence], 2_000, {BAR: 2}, other=400)) == [(2, 2)]


# -- goods that are there for something else ---------------------------------------------


def test_what_was_bought_from_a_flip_of_the_plan_is_for_sale() -> None:
    """15 crystals are bought from the row of a flip. The row stays and has been paid, so the
    Arcanite of the plan does not count them as well: nothing is left for the goods of row 3."""
    shop = Shop({CRYSTAL: 14_000, BAR: 1_000}, [])
    arcanite = shop.craft(1, [(CRYSTAL, 1), (BAR, 1)], 10, 0.9)
    opps = [arcanite, flip(CRYSTAL, 15, 210_000, 0.8), flip(3, 5, 130_000, 0.3)]
    first = shop.plan(opps, 560_000, {}, other=100_000)
    assert (rows(first), first.used) == ([(1, 10), (CRYSTAL, 15)], 460_000)
    bought = {"fresh": {CRYSTAL: 15}, "paid": {CRYSTAL: 210_000}}
    for held in ({CRYSTAL: 15}, {CRYSTAL: 20}, {CRYSTAL: 25, BAR: 10}):
        plan = shop.plan(opps, 560_000, held, other=100_000, **bought)
        assert (rows(plan), plan.used) == (rows(first), 460_000)
        assert goods_of(plan.buys[0]).get(CRYSTAL, 0) == held[CRYSTAL] - 15
    # an hour later the row is gone, and the craft that is in the plan anyway uses the crystals
    plan = shop.plan([opps[0], opps[2]], 560_000, {CRYSTAL: 15}, aside={CRYSTAL: 15})
    assert (goods_of(plan.buys[0]), plan.buys[0].charge) == ({CRYSTAL: 10}, 10_000)


def test_goods_for_something_else_bring_no_craft_into_the_plan() -> None:
    """12 ore were bought for 360 to be sold again. They would make 4 rods, for which the budget
    has no room, so the ore is sold as it was meant to be."""
    rods = SHOP.craft(1, [(BAR, 3)], 4, 0.5)

    def plan(aside: int, other: int, *more: Opportunity) -> tuple[list[tuple[int, int]], int]:
        opps, held = [rods, *more], {ORE: 12}
        got = SHOP.plan(opps, 1_000, held, other=other, aside={ORE: aside} if aside else {})
        return rows(got), got.charged

    assert plan(0, 281) == ([(1, 4)], 0)
    assert plan(12, 281) == ([], 0)
    # with room for the whole craft it is in the plan, and uses them
    assert plan(12, 280) == ([(1, 4)], 0)
    # of 7 ore that are free 2 rods are made, when there is no room for the other 5 (150 of the
    # 99 that are left and the 50 beyond the budget)
    assert plan(5, 541) == ([(1, 2)], 0)
    assert plan(5, 540) == ([(1, 4)], 0)
    # but it does not come first for them: the bags leave no room for it
    bags = SHOP.craft(2, [(LEATHER, 7)], 1, 0.6)
    assert plan(12, 280, bags) == ([(2, 1)], 350)
    assert plan(0, 280, bags) == ([(2, 1), (1, 4)], 350)


def test_the_goods_of_a_craft_that_waits_are_not_used_up() -> None:
    """A crystal and a bar are there for the Arcanite of tomorrow. The blade of the same goods,
    which the budget has no room for, is made of what is held besides."""
    blade = SHOP.craft(3, [(CRYSTAL, 1), (BAR, 1)], 5, 0.5)
    held, arcanite = {CRYSTAL: 3, BAR: 1, ORE: 3}, {CRYSTAL: 1, BAR: 1}
    assert rows(SHOP.plan([blade], 1_000, held)) == [(3, 3)]
    assert rows(SHOP.plan([blade], 1_000, held, aside=arcanite)) == [(3, 2)]
    assert rows(SHOP.plan([blade], 1_000, arcanite, aside=arcanite)) == []


# -- random markets ----------------------------------------------------------------------


def random_market(rng: random.Random) -> tuple[Shop, list[Opportunity]]:
    """Goods, up to three reagents that the user can make of them and of each other, which the
    lists make or buy ready made, and crafts of all these, some of them with a cooldown."""
    goods = [ORE, CRYSTAL, LEATHER, CLOTH, STONE]
    prices = {i: rng.randint(5, 400) for i in goods}
    subs = []
    for rid, product in ((901, BAR), (902, BOLT), (903, PLATE)):
        if made := rng.random() < 0.7:
            parts = rng.sample(goods, rng.randint(1, 2))
            subs.append(recipe(rid, product, [(i, rng.randint(1, 4)) for i in parts]))
        if not made or rng.random() < 0.5:
            prices[product] = rng.randint(20, 1_500)
        goods.append(product)
    shop = Shop(prices, subs)
    crafts = []
    for sku in range(1, rng.randint(3, 8)):
        needs = [(i, rng.randint(1, 3)) for i in rng.sample([*goods, THREAD], rng.randint(1, 4))]
        hours = rng.choice((0, 0, 0, 23))
        o = shop.craft(sku, needs, rng.randint(1, 20), rng.random(), hours=hours)
        o.details["cooldown_group"] = rng.choice((None, "transmute")) if hours else None
        crafts.append(o)
    return shop, crafts


def random_offers(rng: random.Random, shop: Shop, crafts: list[Opportunity]) -> dict[str, Any]:
    """The crafts and three flips, two of them of goods that the crafts need, with a budget for
    a part of them or for all, and classes. What `Shop.plan` takes."""
    flips = [flip(20, 5, rng.randint(50, 3_000), rng.random())]
    for item in rng.sample([i for i in shop.prices if i != THREAD], 2):
        n = rng.randint(1, 20)
        flips.append(flip(item, n, n * shop.prices[item], rng.random()))
    opps = [*crafts, *flips]
    budget = int(sum(o.buy_cost for o in opps) * rng.uniform(0.2, 1.3))
    return {"opps": opps, "budget": budget, "classes": {o.sku_id: rng.randint(1, 3) for o in opps}}


@pytest.mark.parametrize("before", [False, True])
def test_following_the_plan_does_not_change_it(before: bool) -> None:
    """Whatever part of its lists has been bought at the prices of the plan, and whichever of
    its flips: the plan keeps its rows and the gold it uses. Reagents that were there `before`
    can serve several lists. With them it may change, in about one look of a hundred."""
    rng = random.Random(28)
    seen = Counter[str]()
    while seen["markets"] < 600:
        shop, crafts = random_market(rng)
        offers = random_offers(rng, shop, crafts)
        reagents = [i for i in shop.prices if i != THREAD]
        old = {i: rng.randint(1, 40) for i in rng.sample(reagents, rng.randint(1, 3))}
        stock = old if before else {}
        first = shop.plan(held=stock, **offers)
        if not any(p.need for p in first.buys):
            continue
        seen["markets"] += 1
        assert first.used <= max(offers["budget"] * 1.05, shop.cost(stock))
        check_goods(shop, first, stock)
        for _ in range(3):
            held, fresh, paid, other = Counter(stock), Counter[int](), {}, 0
            for p in first.buys:
                if p.need:
                    for item, n in lacks(p).items():
                        held[item] += rng.choice((0, n // 2, n, n))
                elif rng.random() < 0.5:
                    paid[p.opp.sku_id] = p.opp.buy_cost
                    if p.opp.sku_id in reagents:
                        fresh[p.opp.sku_id] += p.opp.qty
                    else:
                        other += p.opp.buy_cost
            held += fresh
            then = shop.plan(held=held, other=other, fresh=fresh, paid=paid, **offers)
            same = (rows(then), then.used) == (rows(first), first.used)
            assert same or before
            seen["changed"] += not same
            check_goods(shop, then, held - fresh)
        seen["cut"] += any(p.replanned and p.need for p in first.buys)
        seen["tight"] += bool(first.skipped)
    assert seen["changed"] < 600 * 3 / 50
    assert seen["tight"] > 300 and (seen["cut"] > 10 or not before), seen


def check_goods(shop: Shop, plan: Plan, held: Held) -> None:
    """No unit is given twice, what is asked for is what the missing units cost, and a craft
    with nothing left to buy but vendors' goods can be made."""
    left = Counter(held)
    for p in plan.buys:
        if not p.need:
            continue
        left.subtract(p.need.goods)
        assert min(left.values(), default=0) >= 0
        assert p.charge == sum(n * shop.prices[i] for i, n in lacks(p).items())
        if lacks(p).keys() <= shop.vendor.keys():
            r = shop.recipes[p.opp.details["recipe_id"]]
            goods = Counter(p.need.goods) + Counter(lacks(p))
            assert not supply(r, p.opp.qty, goods, (), shop.makers, {}).short


@pytest.mark.parametrize(("dearer", "most"), [(1.03, 0.002), (1.1, 0.01)])
def test_goods_that_cost_more_than_the_plan_says(dearer: float, most: float) -> None:
    """The user buys line by line, always pays more than the list says, and the budget is just
    enough for the plan. It never asks for goods that go more than 5% beyond the budget, and of
    those that it asked for `most` is the part that no craft uses in the end."""
    rng = random.Random(5)
    spent = unused = over = 0
    for _ in range(400):
        shop, crafts = random_market(rng)
        offers = random_offers(rng, shop, crafts)
        offers["budget"] = shop.plan(held={}, **offers).used
        plan, held, other = shop.plan(held={}, **offers), Counter[int](), 0
        while todo := [(i, n) for p in plan.buys if p.need for i, n in lacks(p).items()]:
            item, n = rng.choice(todo)
            n = rng.choice((n, (n + 1) // 2))
            held[item] += n
            other += int(n * shop.prices[item] * (dearer - 1))
            plan = shop.plan(held=held, other=other, **offers)
            assert not plan.charged or plan.used <= offers["budget"] * 1.05
            over += plan.used > offers["budget"]
        used = sum((Counter(goods_of(p)) for p in plan.buys if p.need), Counter[int]())
        unused += shop.cost(held - used)
        spent += shop.cost(held)
    assert over and unused < spent * most, (over, unused, spent)
