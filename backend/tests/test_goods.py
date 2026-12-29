"""The goods that are held for the crafts of the plan (spec 07 section 6, "The goods of a craft
count once"). The shopping lists are those of the real calculation (`crafting.recipe_cost`)."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import pytest

from fah.strategy.allocator import Pick, Plan, allocate, cooldown_key
from fah.strategy.crafting import Market, RecipeDef, recipe_cost, shopping_list, units
from fah.strategy.goods import Crafted, Done, Goods, Need, Rest, Row
from fah.strategy.reagents import supply
from fah.strategy.strategies import Opportunity

HOUSE, OTHER = 111, 114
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
        craft earns a tenth of its cost. `gives`: the units of one craft; `cost`: what the market
        asks for all of them now."""
        r = self.recipes[sku] = recipe(sku, sku, needs, details.pop("gives", (1, 1)))
        cost = recipe_cost(self.market, r, qty)
        assert cost.complete and cost.cost
        lines = shopping_list(cost.parts)
        if (now := details.pop("cost", None)) is not None:
            lines = [{**line, "cost": line["cost"] * now // cost.cost} for line in lines]
        total = sum(line["cost"] for line in lines)
        hours = details.pop("hours", 0)
        details |= {"recipe_id": sku, "units": units(qty, r.expected_yield), "shopping": lines}
        details["cooldown_s"] = hours * 3600 or None
        return row("craft", sku, qty, total, score, details)

    def goods(self, held: Held, **more: Any) -> Goods:
        """The stock. `fresh`: the units bought from a flip of now; `aside`: to be sold again."""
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


SHOP = Shop({ORE: 30, BAR: 95, CRYSTAL: 1_400, LEATHER: 50, CLOTH: 20, STONE: 40})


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


def test_of_two_deals_with_the_same_score_the_same_one_stays() -> None:
    """There is room for one of them, and buying ore for a ring does not change which one it is. The
    score of a deal is taken as it is: as numbers 0.8 * 43 / 43 is less than 0.8 * 48 / 48."""
    shop = Shop({ORE: 1})
    opps = [
        flip(1, 1, 43, 0.8),
        flip(2, 1, 48, 0.8),
        flip(3, 1, 50, 2),
        shop.craft(4, [(ORE, 1)], 1, 0),
    ]
    kept = [(3, 1), (1, 1), (4, 1)]
    assert rows(allocate(opps, 100, lambda sku: sku)) == kept
    assert rows(shop.plan(opps, 100, {})) == rows(shop.plan(opps, 100, {ORE: 1})) == kept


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
    # two steps: a plate of two bars, and the bars of ore
    shop = Shop({ORE: 30}, [SMELT, recipe(904, PLATE, [(BAR, 2)])])
    armour = shop.craft(1, [(PLATE, 1)], 10, 0.5)
    for held, missing in (({PLATE: 4}, 12), ({BAR: 6}, 14), ({PLATE: 4, BAR: 6, ORE: 1}, 5)):
        assert shop.goods(held).need(armour).missing == (missing,)
    # ten bars are cheap to buy, the twenty for the plates are smelted
    books = {ORE: ((30, 10**6),), BAR: ((25, 10), (270, 10**6))}
    shop.market = Market(books, shop.vendor, shop.makers, True)
    armour = shop.craft(1, [(PLATE, 1), (BAR, 1)], 10, 0.5)
    assert [(s["item_id"], s["qty"]) for s in armour.details["shopping"]] == [(ORE, 20), (BAR, 10)]
    assert shop.goods({BAR: 12}).need(armour).missing == (18, 0)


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
    assert shop.goods({PLATE: 25}).need(device).missing == (40, 20)


def test_a_leftover_of_the_other_recipe_changes_nothing() -> None:
    """Gold bars are smelted of ore or transmuted of iron. One iron bar in the bags does not
    make the ten ore, or the crystals that are there, be asked for again."""
    subs = [recipe(903, BAR, [(ORE, 1)]), recipe(904, BAR, [(STONE, 1)])]
    shop = Shop({ORE: 1_000, CRYSTAL: 9_000}, subs)
    ring = shop.craft(1, [(BAR, 1), (CRYSTAL, 1)], 10, 0.5)
    for held in ({CRYSTAL: 10}, {CRYSTAL: 10, STONE: 1}):
        assert shop.goods(held).need(ring).cost == 10 * 1_000
    assert shop.goods({CRYSTAL: 10, STONE: 1, ORE: 4}).need(ring).cost == 6 * 1_000
    # the list was made by the other recipe: bars that are there save its iron
    shop = Shop({ORE: 1_000, STONE: 900}, subs)
    ring = shop.craft(1, [(BAR, 1)], 10, 0.5)
    assert shop.goods({BAR: 4}).need(ring).cost == 6 * 900


def test_a_reagent_of_a_reagent_that_comes_two_at_a_time() -> None:
    """Two crafts of a plate and a bar: four bars of two ore. With a plate there three bars are
    still needed, and one ore makes only two."""
    subs = [recipe(903, BAR, [(ORE, 1)], (2, 2)), recipe(904, PLATE, [(BAR, 1)])]
    shop = Shop({ORE: 30}, subs)
    armour = shop.craft(1, [(PLATE, 1), (BAR, 1)], 2, 0.5)
    assert [(s["item_id"], s["qty"]) for s in armour.details["shopping"]] == [(ORE, 2)]
    assert shop.goods({PLATE: 1}).need(armour).missing == (2,)


def test_a_craft_is_cut_to_whole_batches_of_a_reagent() -> None:
    """Plates come five at a time of 4 ore and 2 bars. The list of 20 crafts names 48 bars and 16
    ore, that of 7 crafts 17 and 6; but the second batch for 7 takes 18 and 8."""
    shop = Shop({ORE: 30, BAR: 50}, [recipe(903, PLATE, [(ORE, 4), (BAR, 2)], (5, 5))])
    armour = shop.craft(1, [(BAR, 2), (PLATE, 1)], 20, 0.5)
    for held, crafts in (({BAR: 17, ORE: 6}, 5), ({BAR: 18, ORE: 8}, 7)):
        [row] = shop.plan([armour], 100_000, held, other=100_000).buys
        assert (row.opp.qty, row.replanned, row.charge) == (crafts, True, 0)


def test_a_list_that_names_more_than_the_recipe_takes() -> None:
    """The recipe was changed since the prices: the list is still what the row buys."""
    boots = SHOP.craft(1, [(LEATHER, 2), (CLOTH, 5)], 10, 0.5)
    SHOP.recipes[1] = recipe(1, 1, [(LEATHER, 2)])
    assert SHOP.goods({LEATHER: 20}).need(boots).cost == 50 * 20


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
    assert need((3, 101)) == (67, (2,))  # 67.33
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


def test_what_a_craft_costs_that_is_cut_is_what_its_list_says() -> None:
    """Thread is cheaper at the auction house (8) than at the vendor's (10). The list of the 7
    pairs names 140 of it, and 20 leather are there: 1,120 of the 1,200 that are left."""
    shop = Shop({LEATHER: 50, THREAD: 8})
    boots = shop.craft(1, [(LEATHER, 2), (THREAD, 20)], 10, 0.5)
    [p] = shop.plan([boots], 10_000, {LEATHER: 14}, other=8_100).buys
    assert (p.opp.qty, lacks(p), p.charge) == (7, {THREAD: 140}, 1_120)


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


def test_reagents_from_before_do_not_move_what_is_bought_with_them() -> None:
    """Ten bars are there already, so the plan asks only for the leather of the rods. The gloves,
    for which there was no room, do not get it, although the list of the rods names ore as well."""
    rods = SHOP.craft(1, [(BAR, 1), (LEATHER, 1)], 10, 0.5)
    gloves = SHOP.craft(2, [(LEATHER, 1)], 10, 0.3)
    for leather in range(11):
        plan = SHOP.plan([rods, gloves], 2_000, {BAR: 10, LEATHER: leather}, other=450)
        assert (rows(plan), plan.used) == ([(1, 10)], 1_900)
        assert lacks(plan.buys[0]) == ({LEATHER: 10 - leather} if leather < 10 else {})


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


def test_a_craft_that_is_not_made_does_not_replace_the_flip_of_its_product() -> None:
    """Leather for 32 of 40: the crystals are missing, and there is no gold for them."""
    boots = SHOP.craft(1, [(LEATHER, 20), (CRYSTAL, 1)], 2, 0.5)
    offer = flip(1, 5, 1_500, 0.7)
    for leather in (0, 32):
        plan = SHOP.plan([boots, offer], 10_000, {LEATHER: leather}, other=8_000 - 50 * leather)
        assert [(p.opp.strategy, p.opp.qty) for p in plan.buys] == [("dip", 5)]


def test_goods_bring_only_the_craft_forward_that_gets_them() -> None:
    """20 leather are there, and four crafts could use them. One of them gets the leather, and the
    other three stay behind the flips, which earn more."""
    crafts = [SHOP.craft(sku, [(LEATHER, 2)], 20, 0.2) for sku in (1, 2, 3, 4)]
    flips = [flip(sku, 10, 3_000, 0.3) for sku in (11, 12, 13)]
    plan = SHOP.plan([*crafts, *flips], 10_000, {LEATHER: 20})
    assert (rows(plan), plan.used) == ([(11, 10), (12, 10), (1, 20), (2, 20)], 10_000)
    assert [p.charge for p in plan.buys] == [3_000, 3_000, 1_000, 2_000]


def test_the_rows_keep_their_places_when_the_first_goods_are_bought() -> None:
    """The flip of the essence replaces the transmute that makes it. Arcanite, which shares its
    cooldown, does not move to its place with a leather for the boots there."""
    boots = SHOP.craft(1, [(LEATHER, 2)], 20, 1.0)
    arcanite = SHOP.craft(2, [(CRYSTAL, 1), (BAR, 1)], 2, 0.3, hours=47)
    essence = SHOP.craft(3, [(CLOTH, 25)], 2, 3.0, hours=23)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    opps = [boots, arcanite, essence, flip(3, 5, 2_000, 5.0)]
    for held in ({}, {LEATHER: 1}):
        assert rows(SHOP.plan(opps, 100_000, held)) == [(3, 5), (1, 20), (2, 2)]
    assert rows(allocate(opps, 100_000, lambda sku: sku)) == [(3, 5), (1, 20), (2, 2)]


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


def test_a_craft_that_needs_the_five_percent_claims_its_goods() -> None:
    """Half of the leather for the boots is there. 2,000 are missing and 1,900 are left, so they
    are finished with 100 beyond the budget. The gloves take none of the leather from them."""
    boots, gloves = SHOP.craft(1, [(LEATHER, 2)], 40, 0.5), SHOP.craft(2, [(LEATHER, 1)], 5, 0.1)
    plan = SHOP.plan([boots, gloves], 10_000, {LEATHER: 40}, other=6_100)
    assert (rows(plan), plan.used) == ([(1, 40)], 10_100)


@pytest.mark.parametrize("score", [0.5, 0.25])
def test_goods_bought_for_a_row_bring_in_no_craft_that_had_no_room(score: float) -> None:
    """The boots earn more than the bags, but they cost 3,100 and 2,900 are left. With the leather
    of the bags they could be finished beyond the budget. The bags stay, whatever is bought."""
    boots = SHOP.craft(1, [(LEATHER, 2)], 31, 0.9)
    bags = SHOP.craft(2, [(LEATHER, 2), (CLOTH, 2)], 20, score)
    for held in ({}, {LEATHER: 30}, {LEATHER: 40}, {LEATHER: 40, CLOTH: 40}):
        plan = SHOP.plan([boots, bags], 20_000, held, other=17_100)
        assert (rows(plan), plan.used) == ([(2, 20)], 19_900)


def test_a_craft_that_needs_the_five_percent_keeps_its_goods_in_the_first_guess() -> None:
    """Beside the flip 800 are left. The vest lacks 900, so it is finished with 100 beyond the
    budget. The robe could use its leather, too. It would stand before the flip with it and take
    the room of both, but it is not begun and does not fit."""
    offer = flip(11, 5, 2_000, 0.65)
    robe = SHOP.craft(1, [(LEATHER, 20), (CRYSTAL, 1)], 1, 0.4)
    vest = SHOP.craft(2, [(LEATHER, 20), (CLOTH, 45)], 1, 0.3)
    plan = SHOP.plan([offer, robe, vest], 10_000, {LEATHER: 20}, other=6_200)
    assert (rows(plan), plan.used) == ([(11, 5), (2, 1)], 10_100)


@pytest.mark.parametrize(
    ("needs", "cost", "score", "cloth", "room", "taken"),
    [
        # it uses the cloth, but only five of the leather: 290 against 1,000
        ([(LEATHER, 5), (CLOTH, 2), (CRYSTAL, 3)], 4_490, 0.58, 2, 5_000, False),
        # the same leather, only dearer on its list
        ([(LEATHER, 20), (CRYSTAL, 3)], 5_720, 0.55, 0, 6_000, False),
        # goods worth as much
        ([(LEATHER, 10), (CLOTH, 25), (CRYSTAL, 3)], 5_200, 0.5, 25, 6_000, False),
        # goods worth 1,500, and it earns as much as the two
        ([(LEATHER, 10), (CLOTH, 50), (CRYSTAL, 2)], 4_300, 0.42, 50, 4_000, True),
    ],
)
def test_the_plan_of_another_guess_uses_goods_that_the_first_one_leaves(
    needs: Needs, cost: int, score: float, cloth: int, room: int, taken: bool
) -> None:
    """A flip and a robe are the plan, and the leather for the robe is there. A vest would stand
    before the flip if that leather were its own, and take the room of both."""
    offer = flip(11, 5, 1_900, 0.6)
    robe = SHOP.craft(1, [(LEATHER, 20), (CRYSTAL, 1)], 1, 0.2)
    vest = SHOP.craft(2, needs, 1, score, cost=cost)
    held = {LEATHER: 20, CLOTH: cloth}
    plan = SHOP.plan([offer, robe, vest], 12_000, held, other=12_000 - room - SHOP.cost(held))
    assert rows(plan) == ([(2, 1)] if taken else [(11, 5), (1, 1)])


def test_goods_of_another_house_are_other_goods() -> None:
    """20 leather on each of two houses. The plan uses 25 of them, and the vest would use only 20.
    But 15 of these nobody else uses, and on the list of the vest they are worth more."""
    offer = flip(11, 5, 1_900, 0.6)
    robe = SHOP.craft(1, [(LEATHER, 20), (CRYSTAL, 1)], 1, 0.2)
    belt = replace(SHOP.craft(2, [(LEATHER, 5), (CRYSTAL, 1)], 1, 0.2), buy_house=OTHER)
    vest = SHOP.craft(3, [(LEATHER, 20), (CRYSTAL, 3)], 1, 0.5, cost=6_760)
    for other, found in ((HOUSE, [(11, 5), (1, 1), (2, 1)]), (OTHER, [(3, 1)])):
        plan = allocate(
            [offer, robe, belt, replace(vest, buy_house=other)],
            14_000,
            lambda sku: sku,
            spent=8_000,
            goods=Goods(
                {HOUSE: {LEATHER: 20}, OTHER: {LEATHER: 20}}, SHOP.recipes, {}, {}, SHOP.vendor
            ),
        )
        assert rows(plan) == found


def test_a_log_takes_no_bars_of_a_row_on_another_house() -> None:
    """The rods here are made of the ore that is here. Bars are there for a row of the other house,
    and later for another row here: these need not be smelted."""
    rods, belts = SHOP.craft(1, [(BAR, 2)], 2, 0.5), SHOP.craft(2, [(BAR, 1)], 4, 0.5)
    goods = Goods({HOUSE: {ORE: 4}, OTHER: {BAR: 4}}, SHOP.recipes, SHOP.makers, {}, SHOP.vendor)
    for o in (rods, replace(belts, buy_house=OTHER)):
        goods.take(o, goods.need(o))
    assert goods.for_log(rods, 2) == {ORE: 4}
    goods = SHOP.goods({ORE: 4, BAR: 4})
    goods.take(rods, Need(0, (0,), {ORE: 4}))
    goods.take(belts, Need(0, (0,), {BAR: 4}))
    assert goods.for_log(rods, 1) == {ORE: 4, BAR: 2}


def test_goods_that_a_row_needs_make_no_room_for_a_craft_before_it() -> None:
    """Bombs of 10 plates, which could be made of 20 ore, take 500 of 1,000. Rods of 18 ore for 540
    do not fit beside them, belts of 10 ore and 10 cloth for 500 do. The user buys the ore."""
    shop = Shop({ORE: 30, PLATE: 50, CLOTH: 20}, [recipe(904, PLATE, [(ORE, 2)])])
    bombs = shop.craft(1, [(PLATE, 1)], 10, 0.9)
    rods = shop.craft(2, [(ORE, 1)], 18, 0.5)
    belts = shop.craft(3, [(ORE, 1), (CLOTH, 1)], 10, 0.3)
    for ore in (0, 10):
        plan = shop.plan([bombs, rods, belts], 2_000, {ORE: ore}, other=1_000)
        assert (rows(plan), plan.used) == ([(1, 10), (3, 10)], 2_000)


def test_goods_of_a_craft_that_leaves_the_plan_are_used_by_another() -> None:
    """The bags are begun, but there is no gold for the crystal and no bag without it. Two pairs
    of gloves are made of the leather."""
    bags = SHOP.craft(1, [(LEATHER, 40), (CRYSTAL, 1)], 1, 0.9)
    gloves = SHOP.craft(2, [(LEATHER, 20)], 5, 0.5)
    plan = SHOP.plan([bags, gloves], 10_000, {LEATHER: 40}, other=8_000)
    assert (rows(plan), plan.charged) == ([(2, 2)], 0)


def test_goods_that_a_craft_claimed_are_used_by_another_when_it_is_left_out() -> None:
    """The boots fit when the goods are handed out, and claim the leather. In the plan the robe
    is made of the cloth and leaves the class no room for them. The leather makes gloves."""
    shop = Shop({LEATHER: 50, CLOTH: 20, BOLT: 90, STONE: 10}, [WEAVE])
    robe = shop.craft(1, [(BOLT, 2)], 10, 0.9)
    boots = shop.craft(2, [(LEATHER, 2), (STONE, 1)], 20, 0.8)
    gloves = shop.craft(3, [(LEATHER, 2), (STONE, 1)], 20, 0.3)
    held, classes = {CLOTH: 100, LEATHER: 40}, {1: 1, 2: 1, 3: 2}
    plan = shop.plan([robe, boots, gloves], 6_000, held, classes, other=1_700)
    assert (rows(plan), plan.charged) == ([(1, 10), (3, 20)], 200)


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
    air = replace(air, cons_profit=287)  # more than 143 and the 143 of the cut
    assert plan({CRYSTAL: 2, ORE: 2}) == [(2, 2)]


def test_goods_of_a_transmute_that_is_not_made_change_nothing() -> None:
    """The transmutes stand at the place of the best of them. All the leather of the worse one is
    there. That does not bring Arcanite forward, for which the budget has no room."""
    opps = [*transmutes(), flip(3, 5, 1_000, 0.5)]
    for leather in (0, 1, 2):
        plan = SHOP.plan(opps, 20_000, {LEATHER: leather}, other=16_800)
        assert (rows(plan), plan.used) == ([(3, 5), (2, 2)], 16_800 + 1_100)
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


def test_goods_of_a_transmute_that_does_not_fit_bring_no_other_one_forward() -> None:
    """A crystal is there for Arcanite, which still needs 3,400 more and does not fit. The other
    transmute stays behind the flip."""
    shop = Shop({CRYSTAL: 1_400, BAR: 1_000, LEATHER: 50}, [])
    arcanite = shop.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47)
    essence = shop.craft(2, [(LEATHER, 20)], 2, 0.3, hours=47)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    opps = [arcanite, essence, flip(3, 5, 3_000, 0.5)]
    for held in ({}, {CRYSTAL: 1}):
        plan = shop.plan(opps, 20_000, held, other=16_990 - shop.cost(held))
        assert (rows(plan), plan.used) == ([(3, 5)], 19_990)


def test_goods_of_the_other_transmute_do_not_bring_the_group_forward() -> None:
    """Arcanite earns more for the cooldown. Nothing of it is there, and it does not fit. 25 of 60
    leather for the other transmute are. That does not bring it before the flip (0.3 x 3,000 /
    1,750 = 0.51): it is made once, of the leather that is there."""
    arcanite, _ = transmutes()
    essence = SHOP.craft(2, [(LEATHER, 20)], 3, 0.3, hours=47)
    essence.details["cooldown_group"] = "transmute"
    opps = [arcanite, essence, flip(3, 5, 1_500, 0.5)]
    plan = SHOP.plan(opps, 20_000, {LEATHER: 25}, other=17_000)
    assert (rows(plan), plan.used) == ([(3, 5), (2, 1)], 19_750)


def test_goods_that_a_transmute_claimed_are_free_when_another_takes_the_cooldown() -> None:
    """Arcanite is dearer than the half of the budget that an item class may hold, so the leather
    is claimed for the other transmute. But all of it is there, and it is made. Then the leather
    makes gloves."""
    shop = Shop({BAR: 900, LEATHER: 50}, [])
    arcanite = shop.craft(1, [(BAR, 1)], 1, 0.4, hours=47)
    essence = shop.craft(2, [(LEATHER, 2)], 2, 0.3, hours=47)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    gloves = shop.craft(3, [(LEATHER, 2)], 2, 0.1)
    plan = shop.plan([arcanite, essence, gloves], 1_000, {BAR: 1, LEATHER: 4})
    assert rows(plan) == [(1, 1), (3, 2)]


# -- goods that are there for something else ---------------------------------------------


def test_what_was_bought_from_a_flip_of_the_plan_is_for_sale() -> None:
    """15 crystals are bought from the row of a flip. The row stays and has been paid, so the
    Arcanite of the plan does not count them as well: nothing is left for the goods of row 3."""
    shop = Shop({CRYSTAL: 14_000, BAR: 1_000}, [])
    arcanite = shop.craft(1, [(CRYSTAL, 1), (BAR, 1)], 10, 0.9)
    opps = [arcanite, flip(CRYSTAL, 15, 210_000, 0.8), flip(3, 5, 130_000, 0.3)]
    first = shop.plan(opps, 560_000, {}, other=100_000)
    assert (rows(first), first.used) == ([(1, 10), (CRYSTAL, 15)], 460_000)
    bought: dict[str, Any] = {"fresh": {CRYSTAL: 15}, "paid": {CRYSTAL: 210_000}}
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


def test_goods_for_something_else_are_used_instead_of_a_purchase_only() -> None:
    """Six ore make the bars of the rods, and three those of the rings. Two ore are there, which
    stay with the rods, and six bars that were bought to be sold again: four of them are used in
    place of the ore that the rods lack, and the other two for the rings."""
    rods, rings = SHOP.craft(1, [(BAR, 3)], 2, 0.5), SHOP.craft(2, [(BAR, 1)], 3, 0.3)
    plan = SHOP.plan([rods, rings], 10_000, {ORE: 2, BAR: 6}, aside={BAR: 6})
    assert [(goods_of(p), p.charge) for p in plan.buys] == [({ORE: 2, BAR: 4}, 0), ({BAR: 2}, 30)]


def test_the_goods_of_a_craft_that_waits_are_not_used_up() -> None:
    """A crystal and a bar are there for the Arcanite of tomorrow. The blade of the same goods,
    which the budget has no room for, is made of what is held besides."""
    arcanite, blade = (SHOP.craft(n, [(CRYSTAL, 1), (BAR, 1)], n * 2 - 1, 0.5) for n in (1, 3))
    held = {CRYSTAL: 3, BAR: 1, ORE: 3}
    assert rows(SHOP.plan([blade], 1_000, held)) == [(3, 3)]
    assert rows(SHOP.plan([blade], 1_000, held, waits=[arcanite])) == [(3, 2)]
    assert rows(SHOP.plan([blade], 1_000, {CRYSTAL: 1, BAR: 1}, waits=[arcanite])) == []


def test_a_craft_that_waits_does_not_claim_what_is_bought_for_the_plan() -> None:
    """The boots (500) and the bags leave no copper of the budget. The gloves of tomorrow are of
    leather, too: nothing changes while the user buys the leather for the boots."""
    shop = Shop({LEATHER: 50})
    boots, gloves = (shop.craft(n, [(LEATHER, 1)], 10, 0.5) for n in (1, 2))
    for n in range(11):
        plan = shop.plan(
            [boots, flip(3, 5, 300, 0.2)], 2_000, {LEATHER: n}, other=1_200, waits=[gloves]
        )
        assert (rows(plan), plan.used) == ([(1, 10), (3, 5)], 2_000)


def test_a_unit_is_put_aside_for_one_craft_that_waits() -> None:
    """Three bars and ten ore: the first craft takes two of the bars, and the second for its three
    the last one and the ore of two."""
    shop = Shop({ORE: 30}, [recipe(901, BAR, [(ORE, 2)])])
    waits = [shop.craft(1, [(BAR, 2)], 1, 0.5), shop.craft(2, [(BAR, 3)], 1, 0.5)]
    goods = shop.goods({BAR: 3, ORE: 10}, waits=waits)
    goods.wait()
    assert goods.later == {HOUSE: {BAR: 3, ORE: 4}}


def test_a_unit_is_kept_for_one_craft() -> None:
    goods = SHOP.goods({LEATHER: 5})
    bags, boots = SHOP.craft(1, [(LEATHER, 2)], 1, 0.5), SHOP.craft(2, [(LEATHER, 4)], 1, 0.5)
    assert (goods.keep(bags, 1, {}), goods.keep(boots, 1, {})) == ({LEATHER: 2}, {LEATHER: 3})


def test_goods_for_a_part_of_a_reagent_are_kept() -> None:
    """The list buys two bolts ready made. Three cloth are no bolt and save nothing, but the list
    of the next hour may name cloth."""
    shop = Shop({CLOTH: 20, BOLT: 90}, [WEAVE])
    robe, goods = shop.craft(1, [(BOLT, 2)], 1, 0.5), shop.goods({CLOTH: 3})
    need = goods.need(robe)
    assert (need.missing, need.goods) == ((2,), {})
    assert goods.keep(robe, 0, {BOLT: 2}) == {CLOTH: 3}


# -- a craft that was logged -------------------------------------------------------------


class Evening:
    """The user buys goods at the prices of the plan, and makes the crafts. Every product is a
    class of its own, unless `classes` says something else. `old`: goods that were there before,
    and `other` stock."""

    def __init__(
        self,
        shop: Shop,
        opps: Sequence[Opportunity],
        budget: int,
        old: Held | None = None,
        classes: Mapping[int, int] | None = None,
        other: int = 0,
    ) -> None:
        self.shop, self.opps, self.budget, self.classes = shop, opps, budget, classes
        # goods for the crafts, and what was made since the prices; then what crafts took of both
        self.own, self.made = Counter(old or {}), Counter[int]()
        self.used, self.gone = Counter[int](), Counter[int]()
        self.crafts, self.sold = Counter[int](), Counter[int]()  # by product: logged, and sold
        self.spent = other + shop.cost(self.own)
        self.vendors = 0  # what was paid to them for a craft
        self.keys = {o.sku_id: cooldown_key(o) for o in opps if o.strategy == "craft"}
        self.casts = Counter[str]()  # by cooldown: how many characters have used it

    @property
    def held(self) -> Counter[int]:
        return self.own + self.made

    def plan(self) -> Plan:
        n = self.made + self.gone + self.sold
        done = {i: Done(self.crafts[i], k, self.sold[i]) for i, k in n.items()}
        goods = self.shop.goods(
            self.held,
            crafted=Crafted({HOUSE: self.used}, {HOUSE: self.made}, bought=self.vendors),
            done={id(o): done[o.sku_id] for o in self.opps if o.sku_id in done},
            casts={
                id(o): min(o.qty, self.casts[key])
                for o in self.opps
                if (key := cooldown_key(o)) in self.casts and key
            },
        )
        class_of = self.classes.get if self.classes else lambda sku: sku
        plan = allocate(self.opps, self.budget, class_of, spent=self.spent, goods=goods)
        self.goods = goods
        self.left = Counter(goods.left[HOUSE])  # what no craft of the plan takes
        return plan

    def buy(self, units: Held) -> None:
        self.own.update(units)
        self.spent += self.shop.cost(units)

    def craft(self, r: RecipeDef, n: int, goods: Held | None = None) -> None:
        """One log: `n` crafts of `r` with the `goods`, and without any all that is there. The
        reagents that are made on the way are made first."""
        shop = self.shop
        there = self.held if goods is None else goods
        for step in supply(r, n, there, shop.vendor, shop.makers, {}).steps:
            self.spent += (cost := shop.cost(step.bought))
            self.vendors += cost
            for item, k in (Counter(step.used) - Counter(step.bought)).items():
                mine = min(k, self.own[item])  # goods for the crafts go first
                self.own[item] -= mine
                self.used[item] += mine
                self.made[item] -= k - mine
                self.gone[item] += k - mine
            assert min((*self.own.values(), *self.made.values()), default=0) >= 0
            self.made[step.recipe.product] += step.made
            self.crafts[step.recipe.product] += step.crafts
            if key := self.keys.get(step.recipe.product):
                self.casts[key] += step.crafts

    def sell(self, item: int, n: int) -> None:
        """What was made goes first. Its gold is tied up in something else at once."""
        made = min(n, self.made[item])
        self.made[item] -= made
        self.sold[item] += made
        self.own[item] -= n - made

    def make(self, p: Pick, n: int, goods: Held | None = None) -> None:
        """`n` crafts of a row, with all the `goods` that are there or some of them."""
        self.craft(self.shop.recipes[p.source.sku_id], n, goods)


def test_what_was_made_of_a_craft_comes_off_its_row() -> None:
    """Of five plates two are made, and they are for sale. The row lacks what it lacked before, and
    so does the mail, which needs four plates."""
    shop = Shop({ORE: 30, PLATE: 90, LEATHER: 50}, [])
    plates = shop.craft(PLATE, [(ORE, 2)], 5, 0.5)
    mail = shop.craft(1, [(PLATE, 1), (LEATHER, 1)], 4, 0.3)
    for other, mails in ((1_140, [(1, 4)]), (1_141, [])):  # with 560 left for it, and 559
        t = Evening(shop, [plates, mail], 2_000, other=other)
        t.buy({ORE: 8})
        assert rows(t.plan()) == [(PLATE, 5), *mails]
        used = t.plan().used
        t.craft(shop.recipes[PLATE], 2)
        plan = t.plan()
        assert (rows(plan), plan.used) == ([(PLATE, 3), *mails], used)
        first, *rest = plan.buys
        assert (goods_of(first), lacks(first), first.done) == ({ORE: 4}, {ORE: 2}, 2)
        assert [lacks(p) for p in rest] == [{PLATE: 4, LEATHER: 4}][: len(mails)]


def test_units_that_come_several_at_a_time_are_counted_as_crafts() -> None:
    """One of five crafts gives two plates. Four are left, also when one of the plates is sold."""
    shop = Shop({ORE: 30}, [])
    t = Evening(shop, [shop.craft(PLATE, [(ORE, 4)], 5, 0.5, gives=(2, 2))], 2_000)
    t.buy({ORE: 20})
    t.craft(shop.recipes[PLATE], 1)
    assert rows(t.plan()) == [(PLATE, 4)]
    t.sell(PLATE, 1)
    assert rows(t.plan()) == [(PLATE, 4)]


def test_a_cost_that_is_rounded_up_is_no_loss() -> None:
    """Three crafts for 101. The plan has the reagent of one, and the other two cost 67. When the
    first is made, the row of two costs 68 (`cap_crafts` rounds up), and nothing is missing."""
    boots = SHOP.craft(1, [(LEATHER, 1)], 3, 0.5, cost=101)
    t = Evening(SHOP, [boots], 1_000, {LEATHER: 1})
    assert [p.charge for p in t.plan().buys] == [67]
    t.make(t.plan().buys[0], 1)
    [p] = t.plan().buys
    assert (p.opp.qty, p.charge, lacks(p)) == (2, 68, {LEATHER: 2})


def test_what_a_row_made_brings_no_craft_into_the_plan_in_its_place() -> None:
    """Four of the ten plates are made. With them the mail would lack 270, be better than the other
    six plates (0.25 x 630 / 270 = 0.58) and take their place."""
    shop = Shop({ORE: 30, PLATE: 90}, [])
    plates, mail = shop.craft(PLATE, [(ORE, 2)], 10, 0.3), shop.craft(1, [(PLATE, 1)], 7, 0.25)
    t = Evening(shop, [plates, mail], 2_000, other=1_300)
    t.buy({ORE: 8})
    t.craft(shop.recipes[PLATE], 4)
    plan = t.plan()
    assert (rows(plan), plan.charged) == ([(PLATE, 6)], 360)


def test_a_row_that_was_cut_and_is_all_made_keeps_its_place() -> None:
    """The ore makes 10 of the 20 plates, and the budget has room for the boots. The bags are of the
    class of the plates, which may hold 1,000. That stays so when the last plate is made."""
    shop = Shop({ORE: 30, LEATHER: 50, CLOTH: 20})
    plates, bags = shop.craft(1, [(ORE, 2)], 20, 0.5), shop.craft(2, [(CLOTH, 2)], 15, 0.4)
    boots = shop.craft(3, [(LEATHER, 1)], 10, 0.3)
    t = Evening(shop, [plates, bags, boots], 2_000, {ORE: 20}, {1: 1, 2: 1, 3: 2}, other=800)
    for left in range(10, 0, -1):
        plan = t.plan()
        assert rows(plan) == [(1, left), (3, 10)]
        t.make(plan.buys[0], 1)
    assert rows(t.plan()) == [(3, 10)]


def test_a_reagent_that_was_made_is_used_before_goods_that_are_left_over() -> None:
    """Ten ore are there, and two bars are smelted for the transmutes. They take these bars, and not
    two of the other eight ore."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.9)
    t = Evening(SHOP, [arcanite], 5_000, {ORE: 10, CRYSTAL: 2})
    t.craft(SMELT, 2)
    [p] = t.plan().buys
    assert (goods_of(p), +t.left) == ({CRYSTAL: 2, BAR: 2}, {ORE: 8})


def test_a_reagent_that_was_made_replaces_only_what_went_into_it() -> None:
    """The belts have their four plates. A plate could be made of two bars, too, but the eight bars
    that are smelted are for the mail, whose ore went into them."""
    shop = Shop({ORE: 30, PLATE: 50}, [SMELT, recipe(904, PLATE, [(BAR, 2)])])
    belts, mail = shop.craft(1, [(PLATE, 1)], 4, 0.9), shop.craft(2, [(BAR, 1)], 8, 0.5)
    t = Evening(shop, [belts, mail], 5_000, {PLATE: 4, ORE: 8})
    t.craft(SMELT, 8)
    assert [goods_of(p) for p in t.plan().buys] == [{PLATE: 4}, {BAR: 8}]


def test_a_row_does_not_keep_more_than_the_plan_gave_it() -> None:
    """Of 25 ore nine smelts for sale have 18 and the four boots 6, which lack one bar. One pair is
    made of two ore. The other three lack one bar, as before, and leave the smelts their ore."""
    shop = Shop({ORE: 100, BAR: 100}, [recipe(901, BAR, [(ORE, 2)])])
    boots, smelts = shop.craft(1, [(BAR, 1)], 4, 0.5), shop.craft(BAR, [(ORE, 2)], 9, 0.8)
    t = Evening(shop, [boots, smelts], 3_000, {ORE: 25})
    for made in (0, 1):
        t.craft(shop.recipes[1], made)
        plan = t.plan()
        assert (rows(plan), plan.used) == ([(BAR, 9), (1, 4 - made)], 2_600)
        assert [lacks(p) for p in plan.buys] == [{}, {BAR: 1}]


@pytest.mark.parametrize("row_of_plates", [False, True])
def test_what_was_made_for_another_craft_is_there_for_it(row_of_plates: bool) -> None:
    """The plates of the mail are made and logged by themselves. They are not for sale, also when
    there is room for a row of plates: that has as many to do as before, and lacks the same."""
    shop = Shop({ORE: 30, PLATE: 90}, [recipe(903, PLATE, [(ORE, 2)])])
    plates, mail = shop.craft(PLATE, [(ORE, 2)], 15, 0.1), shop.craft(1, [(PLATE, 1)], 10, 0.5)
    t = Evening(shop, [plates, mail], 2_000, other=500 if row_of_plates else 501)
    more = [(PLATE, 15)] if row_of_plates else []
    t.buy({ORE: 20})
    for goods in ({ORE: 20}, {PLATE: 10}):
        plan = t.plan()
        assert (rows(plan), plan.used) == ([(1, 10), *more], 2_000 if more else 1_101)
        assert (goods_of(plan.buys[0]), plan.buys[0].charge) == (goods, 0)
        t.craft(shop.recipes[PLATE], 10 if ORE in goods else 0)
    t.craft(shop.recipes[1], 10)
    assert rows(t.plan()) == more and t.left == {1: 10}


def test_goods_that_went_into_another_row_are_replaced_by_what_it_made() -> None:
    """The ore was bought for the belts and the mail, and all of it is made into plates. The belts
    take plates instead. The mail is made of the ore itself: it lacks ore now, and the row of plates
    lacks that much less."""
    shop = Shop({ORE: 30}, [recipe(903, PLATE, [(ORE, 1)])])
    belts, mail = shop.craft(1, [(PLATE, 1)], 5, 0.9), shop.craft(2, [(ORE, 1)], 6, 0.8)
    plates = shop.craft(PLATE, [(ORE, 1)], 20, 0.1)
    t = Evening(shop, [belts, mail, plates], 10_000)
    t.buy({ORE: 11})
    assert [(p.opp.qty, lacks(p)) for p in t.plan().buys] == [(5, {}), (6, {}), (20, {ORE: 20})]
    t.craft(shop.recipes[PLATE], 11)
    plan = t.plan()
    assert [(p.opp.qty, goods_of(p), lacks(p)) for p in plan.buys] == [
        (5, {PLATE: 5}, {}),
        (6, {}, {ORE: 6}),
        (14, {}, {ORE: 14}),
    ]
    assert plan.used == 11 * 30 + 20 * 30 and t.left == {PLATE: 6}


def test_two_lucky_crafts_are_two() -> None:
    """Plates come two at a time on average, and two crafts gave six. Eight of the ten are left."""
    shop = Shop({ORE: 30}, [])
    plates = shop.craft(PLATE, [(ORE, 4)], 10, 0.5, gives=(1, 3))
    since = Crafted({HOUSE: {ORE: 8}}, {HOUSE: {PLATE: 6}})
    goods = shop.goods({ORE: 32, PLATE: 6}, crafted=since, done={id(plates): Done(2, 4)})
    assert rows(allocate([plates], 10_000, lambda s: s, spent=1_200, goods=goods)) == [(PLATE, 8)]


@pytest.mark.parametrize("sold", [0, 5])
def test_what_a_lucky_craft_gave_is_there_for_the_mail(sold: int) -> None:
    """Ten crafts for ten plates to sell gave twelve. The mail, which would need the ore for four,
    takes the two that are left over, also when five of the ten are sold. When it has ore for four
    it keeps that: it went into nothing."""
    shop = Shop({ORE: 30, PLATE: 90}, [recipe(903, PLATE, [(ORE, 2)])])
    plates, mail = shop.craft(PLATE, [(ORE, 2)], 10, 0.5), shop.craft(1, [(PLATE, 1)], 4, 0.3)
    for ore, goods, missing in ((0, {PLATE: 2}, {ORE: 4}), (8, {ORE: 8}, {})):
        plan = shop.plan(
            [plates, mail],
            5_000,
            {PLATE: 12 - sold, ORE: ore},
            crafted=Crafted({HOUSE: {ORE: 20}}, {HOUSE: {PLATE: 12 - sold}}),
            done={id(plates): Done(10, 10, sold)},
        )
        assert rows(plan) == [(1, 4)]
        assert (goods_of(plan.buys[0]), lacks(plan.buys[0])) == (goods, missing)


def test_a_row_is_done_when_its_plates_are_there() -> None:
    """Twelve plates are made, ten to sell and two for the mail. It takes these two and the ore for
    two more, and nothing is left to do of the row."""
    shop = Shop({ORE: 30}, [recipe(903, PLATE, [(ORE, 2)])])
    plates, mail = shop.craft(PLATE, [(ORE, 2)], 10, 0.5), shop.craft(1, [(PLATE, 1)], 4, 0.3)
    t = Evening(shop, [plates, mail], 2_000)
    t.buy({ORE: 28})
    t.craft(shop.recipes[PLATE], 12)
    assert [(p.opp.sku_id, goods_of(p)) for p in t.plan().buys] == [(1, {PLATE: 2, ORE: 4})]


def test_goods_that_nobody_needs_are_used_before_the_plates_of_a_row() -> None:
    """The four plates for the mail go into bags. There is ore for four more that nobody needs. So
    the ten plates of the row stay for sale, and are not kept for more mails either."""
    shop = Shop({ORE: 30, PLATE: 90}, [recipe(903, PLATE, [(ORE, 2)])])
    plates, mail = shop.craft(PLATE, [(ORE, 2)], 10, 0.5), shop.craft(1, [(PLATE, 1)], 4, 0.3)
    bags = shop.recipes[7] = recipe(7, 7, [(PLATE, 1)])
    t = Evening(shop, [plates, mail], 5_000, {PLATE: 4, ORE: 28})
    t.craft(shop.recipes[PLATE], 10)
    t.craft(bags, 4)
    [row] = t.plan().buys
    assert (row.opp.sku_id, goods_of(row)) == (1, {ORE: 8})
    assert t.left[PLATE] == 10 and t.goods.keep(row.source, 1, {}) == {}


def test_a_row_takes_no_more_of_what_is_left_over_than_it_lacks() -> None:
    """The mail buys five plates, and the ring has the stones for its two. One of these goes into
    the first mail. The user buys six plates: four for the mail, and one for the ring, which keeps
    its other stone. The sixth one is left."""
    shop = Shop({STONE: 100, PLATE: 100}, [recipe(903, PLATE, [(STONE, 1)])])
    mail, ring = shop.craft(1, [(PLATE, 1)], 5, 0.9), shop.craft(2, [(PLATE, 2)], 1, 0.6)
    t = Evening(shop, [mail, ring], 1_000, {STONE: 2})
    assert [goods_of(p) for p in t.plan().buys] == [{}, {STONE: 2}]
    t.craft(shop.recipes[1], 1)
    t.buy({PLATE: 6})
    assert [goods_of(p) for p in t.plan().buys] == [{PLATE: 4}, {STONE: 1, PLATE: 1}]
    assert t.left[PLATE] == 1


def test_what_a_craft_uses_of_a_row_is_to_be_made_again() -> None:
    """All ten plates are made for sale. The mail is made of four of them and not of its own ore,
    which is there for four plates more. Three bags that the plan does not have take three plates,
    and the ore for these is to be bought."""
    shop = Shop({ORE: 30}, [recipe(903, PLATE, [(ORE, 2)])])
    plates, mail = shop.craft(PLATE, [(ORE, 2)], 10, 0.5), shop.craft(1, [(PLATE, 1)], 4, 0.3)
    bags = shop.recipes[7] = recipe(7, 7, [(PLATE, 1)])
    t = Evening(shop, [plates, mail], 2_000)
    t.buy({ORE: 28})
    t.craft(shop.recipes[PLATE], 10, {ORE: 20})
    assert [(p.opp.sku_id, p.opp.qty, goods_of(p)) for p in t.plan().buys] == [(1, 4, {ORE: 8})]
    t.craft(shop.recipes[1], 4)
    [row] = t.plan().buys
    assert (rows(t.plan()), row.done, goods_of(row)) == ([(PLATE, 4)], 6, {ORE: 8})
    t.craft(bags, 3)
    [row] = t.plan().buys
    assert (rows(t.plan()), row.done, lacks(row)) == ([(PLATE, 7)], 3, {ORE: 6})
    # what was sold stays done, and with the last plate sold nothing is left for more bags
    t.sell(PLATE, 3)
    assert (rows(t.plan()), t.plan().used) == ([(PLATE, 7)], 28 * 30 + 180)


def test_a_plate_is_not_counted_for_the_mail_and_for_sale() -> None:
    """All ten plates to sell are made, and one of them goes into the first of four mails. The ore
    that the mails had makes another one. Then six ore go into bags, and that is what is missing,
    whether the mails take plates or not."""
    shop = Shop({ORE: 30, LEATHER: 50}, [recipe(903, PLATE, [(ORE, 2)])])
    plates = shop.craft(PLATE, [(ORE, 2)], 10, 0.5)
    mail = shop.craft(1, [(PLATE, 1), (LEATHER, 1)], 4, 0.3)
    shop.recipes[7] = recipe(7, 7, [(ORE, 1)])
    t = Evening(shop, [plates, mail], 5_000)
    t.buy({ORE: 28, LEATHER: 4})
    used = t.plan().used
    t.craft(shop.recipes[PLATE], 10, {ORE: 20})
    t.craft(shop.recipes[1], 1)
    assert (rows(t.plan()), t.plan().used) == ([(PLATE, 1), (1, 3)], used)
    t.craft(shop.recipes[7], 6)
    assert (rows(t.plan()), t.plan().used) == ([(PLATE, 1), (1, 3)], used + 180)


@pytest.mark.parametrize("score", [0.9, 0.1])
def test_plates_that_the_row_does_not_count_on_are_for_the_mail(score: float) -> None:
    """18 plates are made of the ore for ten to sell, for four mails and for the belts. Five are
    sold, so five of the 13 are for sale, and the mail has its four. Only the ore for the belts is
    to be bought again, and the mail takes none of it."""
    shop = Shop({ORE: 30, LEATHER: 50}, [recipe(903, PLATE, [(ORE, 2)])])
    plates = shop.craft(PLATE, [(ORE, 2)], 10, 0.5)
    mail, belts = (
        shop.craft(1, [(PLATE, 1), (LEATHER, 1)], 4, 0.3),
        shop.craft(2, [(ORE, 1)], 8, score),
    )
    t = Evening(shop, [plates, mail, belts], 5_000)
    t.buy({ORE: 36, LEATHER: 4})
    used = t.plan().used
    t.craft(shop.recipes[PLATE], 18)
    for sold in (0, 5):
        t.sell(PLATE, sold)
        plan = t.plan()
        assert {p.opp.sku_id: lacks(p) for p in plan.buys} == {2: {ORE: 8}, 1: {}}
        assert plan.used == used + 240
    t.buy({ORE: 8})
    plan = t.plan()
    goods = {p.opp.sku_id: goods_of(p) for p in plan.buys}
    assert (goods, plan.used) == ({2: {ORE: 8}, 1: {PLATE: 4, LEATHER: 4}}, used + 240)


def test_goods_that_went_into_something_else_are_missing() -> None:
    """20 leather were bought for ten boots. Half of it goes into bags that the plan does not have,
    so 500 are to be spent again. The boots may go 100 beyond the budget for them, and else five
    are made."""
    boots = SHOP.craft(1, [(LEATHER, 2)], 10, 0.5)
    SHOP.recipes[7] = recipe(7, 7, [(LEATHER, 2)])
    for other, crafts, used in ((600, 10, 2_100), (601, 5, 1_601)):
        t = Evening(SHOP, [boots], 2_000, other=other)
        t.buy({LEATHER: 20})
        assert rows(t.plan()) == [(1, 10)]
        t.craft(SHOP.recipes[7], 5)
        assert (rows(t.plan()), t.plan().used) == ([(1, crafts)], used)


def test_the_goods_of_crafts_that_are_done_are_not_missing() -> None:
    """All of the ore is made into plates: for the ten to sell, and what was bought for the belts.
    These lack 300 now. The ore of the ten plates is not missed: the budget has room for 600 more,
    and the belts would not fit besides it."""
    shop = Shop({ORE: 30}, [])
    plates, belts = shop.craft(PLATE, [(ORE, 2)], 10, 0.5), shop.craft(1, [(ORE, 1)], 10, 0.3)
    t = Evening(shop, [plates, belts], 2_000, other=500)
    t.buy({ORE: 30})
    t.craft(shop.recipes[PLATE], 15)
    assert (rows(t.plan()), t.plan().used) == ([(1, 10)], 1_700)


def test_a_row_that_lacks_goods_keeps_the_crafts_that_are_left() -> None:
    """Four leather are there, for three boots and a belt, and no gold for more. A second belt is
    made, so two pairs of boots are left. When one of them is made, too, it is one."""
    boots, belt = SHOP.craft(1, [(LEATHER, 1)], 3, 0.6), SHOP.craft(2, [(LEATHER, 1)], 1, 0.4)
    t = Evening(SHOP, [boots, belt], 200, {LEATHER: 4})
    assert rows(t.plan()) == [(1, 3), (2, 1)]
    for product, crafts, left in ((2, 2, 2), (1, 1, 1)):
        t.craft(SHOP.recipes[product], crafts)
        assert rows(t.plan()) == [(1, left)]


def test_goods_that_went_into_another_row_of_the_plan_are_not_lost() -> None:
    """The gloves and the boots need the same leather. That for the boots is bought first, and the
    plan counts it for the gloves, which are better. Five pairs of boots are made of it: the gloves
    lack ten leather, and the boots ten less. The ten cost 5 more on the list of the gloves."""
    gloves = SHOP.craft(1, [(LEATHER, 2)], 10, 0.5)
    boots = SHOP.craft(2, [(LEATHER, 2)], 10, 0.4, cost=990)
    t = Evening(SHOP, [gloves, boots], 2_000)
    t.buy({LEATHER: 20})
    assert (rows(t.plan()), t.plan().used) == ([(1, 10), (2, 10)], 1_990)
    t.craft(SHOP.recipes[2], 5)
    assert (rows(t.plan()), t.plan().used) == ([(1, 10), (2, 5)], 1_995)


def test_a_reagent_made_of_the_goods_of_another_row_loses_nothing() -> None:
    """The ore for the rings is bought, and eight of it are smelted for the belts. The rings lack
    eight ore, and the belts eight less. When three more ore go into something else, only these
    three are to be bought again, and the budget has room for them."""
    shop = Shop({ORE: 100}, [SMELT])
    rings, belts = shop.craft(1, [(ORE, 3)], 7, 0.9), shop.craft(2, [(BAR, 1)], 20, 0.5)
    shop.recipes[7] = recipe(7, 7, [(ORE, 1)])
    t = Evening(shop, [rings, belts], 4_400)
    t.buy({ORE: 21})
    for other, crafts, ore, used in ((SMELT, 8, 13, 4_100), (shop.recipes[7], 3, 10, 4_400)):
        t.craft(other, crafts)
        plan = t.plan()
        assert (rows(plan), plan.used) == ([(1, 7), (2, 20)], used)
        assert [goods_of(p) for p in plan.buys] == [{ORE: ore}, {BAR: 8}]


def test_only_what_went_into_something_else_is_lost() -> None:
    """The leather for the boots is bought, and the plan counts it for the gloves. Five pairs of
    boots are made of it, and five leather go into bags that the plan does not have. The budget has
    room for these five, but not for the ten that the gloves lack besides."""
    gloves, boots = SHOP.craft(1, [(LEATHER, 2)], 10, 0.5), SHOP.craft(2, [(LEATHER, 2)], 10, 0.4)
    SHOP.recipes[7] = recipe(7, 7, [(LEATHER, 1)])
    t = Evening(SHOP, [gloves, boots], 2_250)
    t.buy({LEATHER: 20})
    t.craft(SHOP.recipes[2], 5)
    assert (rows(t.plan()), t.plan().used) == ([(1, 10), (2, 5)], 2_000)
    t.craft(SHOP.recipes[7], 5)
    assert (rows(t.plan()), t.plan().used) == ([(1, 10), (2, 5)], 2_250)


def test_dear_goods_that_went_in_instead_of_cheap_ones_are_lost() -> None:
    """The list of the belts buys bars: the ore for one costs six times as much. Still one belt is
    made of three ore that were bought for the mail. The mail lacks 600 now and the belts only 100
    less. That is too much for the budget, and the mail is made of the ore that is left."""
    shop = Shop({ORE: 200, BAR: 100}, [recipe(901, BAR, [(ORE, 3)])])
    belts, mail = shop.craft(1, [(BAR, 1)], 7, 0.7), shop.craft(2, [(ORE, 1)], 5, 0.2)
    t = Evening(shop, [belts, mail], 2_000)
    t.buy({ORE: 5})
    assert (rows(t.plan()), t.plan().used) == ([(1, 7), (2, 5)], 1_700)
    t.craft(shop.recipes[1], 1)
    assert (rows(t.plan()), t.plan().used) == ([(1, 6), (2, 2)], 1_600)


def test_cheap_goods_that_went_in_instead_of_dear_ones_are_not_lost() -> None:
    """The sword costs more than half of the budget, and all of its goods are there. One of five
    belts is made of its ore, for 90 on its list. The belts would buy a bar for 100. So less is to
    be spent than before, and the sword stays, although it is not complete any more."""
    shop = Shop({ORE: 40, BAR: 100, CRYSTAL: 1_400}, [recipe(901, BAR, [(ORE, 3)])])
    sword = shop.craft(1, [(ORE, 3), (CRYSTAL, 1)], 1, 0.9, cost=1_140)
    belts = shop.craft(2, [(BAR, 1)], 5, 0.5)
    t = Evening(shop, [sword, belts], 2_200, {ORE: 3, CRYSTAL: 1})
    assert (rows(t.plan()), t.plan().used) == ([(1, 1), (2, 5)], 1_520 + 500)
    t.craft(shop.recipes[2], 1)
    assert (rows(t.plan()), t.plan().used) == ([(1, 1), (2, 4)], 1_520 + 90 + 400)


def test_goods_that_were_made_into_a_reagent_are_not_lost() -> None:
    """The ore for the mails is plates now. Half of the leather for the boots went into bags, and
    500 are to be spent again: all that there is. The mails stay, since they lack nothing."""
    shop = Shop({ORE: 30, LEATHER: 50}, [recipe(903, PLATE, [(ORE, 2)])])
    shop.recipes[7] = recipe(7, 7, [(LEATHER, 1)])
    boots, mail = shop.craft(1, [(LEATHER, 2)], 10, 0.5), shop.craft(2, [(PLATE, 1)], 4, 0.1)
    t = Evening(shop, [boots, mail], 2_000, other=2_000 - 1_000 - 240 - 500)
    t.buy({LEATHER: 20, ORE: 8})
    t.craft(shop.recipes[903], 4)
    t.craft(shop.recipes[7], 10)
    plan = t.plan()
    assert (rows(plan), plan.used) == ([(1, 10), (2, 4)], 2_000)
    assert [lacks(p) for p in plan.buys] == [{LEATHER: 10}, {}]


def test_a_craft_whose_bars_are_there_stays_when_all_the_ore_is_smelted() -> None:
    """The ore for two swords and for ten rings is there, and the user smelts all of it. The swords
    cost more than half of the budget, so nothing but their goods keeps them in the plan: two of the
    bars. Only the rings have to buy ore again."""
    swords = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.9)
    t = Evening(SHOP, [swords, SHOP.craft(2, [(ORE, 1), (LEATHER, 1)], 10, 0.5)], 5_000)
    t.buy({CRYSTAL: 2, ORE: 12, LEATHER: 10})
    assert (rows(t.plan()), t.plan().used) == ([(1, 2), (2, 10)], 3_660)
    t.craft(SMELT, 12)
    plan = t.plan()
    assert (rows(plan), plan.used) == ([(1, 2), (2, 10)], 3_960)
    assert [goods_of(p) for p in plan.buys] == [{CRYSTAL: 2, BAR: 2}, {LEATHER: 10}]


def test_a_ring_keeps_its_ore_when_bars_are_smelted_of_dear_ore() -> None:
    """A bar costs 100 and takes three ore of 400 each. Three swords are made of the ore alone. The
    ring still has its ore, and only the swords ask for the bars and ore that are gone."""
    shop = Shop({ORE: 400, BAR: 100}, [recipe(901, BAR, [(ORE, 3)])])
    swords = shop.craft(1, [(BAR, 1), (ORE, 2)], 5, 0.9)
    t = Evening(shop, [swords, shop.craft(2, [(ORE, 1)], 1, 0.3)], 10_000, {ORE: 17})
    assert [goods_of(p) for p in t.plan().buys] == [{ORE: 16}, {ORE: 1}]
    t.craft(shop.recipes[1], 3)
    plan = t.plan()
    assert rows(plan) == [(1, 2), (2, 1)]
    assert [goods_of(p) for p in plan.buys] == [{ORE: 1}, {ORE: 1}]
    assert [lacks(p) for p in plan.buys] == [{BAR: 2, ORE: 3}, {}]


def test_goods_that_were_made_by_hand_are_not_gone_when_the_swords_lack_more() -> None:
    """As before, and the bolt for the belt is woven by hand of its cloth. That loses nothing, so
    the ring still has its ore."""
    shop = Shop({ORE: 400, BAR: 100, CLOTH: 20}, [recipe(901, BAR, [(ORE, 3)]), WEAVE])
    ring, belt = shop.craft(2, [(ORE, 1)], 1, 0.3), shop.craft(3, [(BOLT, 1)], 1, 0.2)
    swords = shop.craft(1, [(BAR, 1), (ORE, 2)], 5, 0.9)
    t = Evening(shop, [swords, ring, belt], 10_000, {ORE: 17, CLOTH: 5})
    t.craft(shop.recipes[1], 3)
    t.craft(WEAVE, 1)
    plan = t.plan()
    assert rows(plan) == [(1, 2), (2, 1), (3, 1)]
    assert [goods_of(p) for p in plan.buys] == [{ORE: 1}, {ORE: 1}, {BOLT: 1}]


def test_ore_that_is_made_into_bars_moves_no_row_when_another_list_pays_more_for_it() -> None:
    """The four ore are there for the rings, whose list asks 40 for one. Smelted they are there for
    the belts, whose list asks 30. The rows lack four ore as before, and `used` is 40 more."""
    shop = Shop({ORE: 30, LEATHER: 50})
    rings, belts = shop.craft(1, [(ORE, 1)], 4, 0.9, cost=160), shop.craft(2, [(BAR, 1)], 4, 0.8)
    opps = [rings, belts, shop.craft(3, [(LEATHER, 1)], 10, 0.1)]
    t = Evening(shop, opps, 1_000, {ORE: 4}, other=260)
    assert (rows(t.plan()), t.plan().used) == ([(1, 4), (2, 4), (3, 10)], 1_000)
    t.craft(SMELT, 4)
    plan = t.plan()
    assert (rows(plan), plan.used) == ([(1, 4), (2, 4), (3, 10)], 1_040)
    assert [lacks(p) for p in plan.buys] == [{ORE: 4}, {}, {LEATHER: 10}]


def test_a_ring_takes_no_more_bars_than_it_lacks() -> None:
    """A ring takes two bars, and two ore are there for it. One of them goes into a sword. Of the
    bars that are bought then the ring takes one, and keeps the ore that it has."""
    shop = Shop({ORE: 100, BAR: 100})
    swords, ring = shop.craft(1, [(BAR, 1)], 5, 0.9), shop.craft(2, [(BAR, 2)], 1, 0.6)
    t = Evening(shop, [swords, ring], 1_000, {ORE: 2})
    assert [goods_of(p) for p in t.plan().buys] == [{}, {ORE: 2}]
    t.craft(shop.recipes[1], 1)
    assert [lacks(p) for p in t.plan().buys] == [{BAR: 4}, {BAR: 1}]
    t.buy({BAR: 6})
    assert [goods_of(p) for p in t.plan().buys] == [{BAR: 4}, {ORE: 1, BAR: 1}]
    assert t.left[BAR] == 1


def test_what_is_bought_for_one_row_moves_no_goods_between_two_others() -> None:
    """All the ore went into plates by another recipe, by way of bars. The ore that is bought anew
    goes to the bars that are to be sold and not to the ring, and it stays there when the bars for
    the other plates are bought."""
    subs = [recipe(901, BAR, [(ORE, 2)]), recipe(902, PLATE, [(BAR, 3)])]
    shop = Shop({ORE: 200, BAR: 100, PLATE: 100}, subs)
    bars, plates = shop.craft(BAR, [(ORE, 2)], 5, 0.8), shop.craft(PLATE, [(BAR, 2)], 8, 0.2)
    t = Evening(shop, [bars, plates, shop.craft(2, [(ORE, 1)], 1, 0.2)], 10_000)
    t.buy({ORE: 24})
    t.craft(shop.recipes[902], 4)
    assert rows(t.plan()) == [(BAR, 5), (2, 1), (PLATE, 4)]
    t.buy({ORE: 9})
    assert [goods_of(p) for p in t.plan().buys] == [{ORE: 9}, {}, {}]
    t.buy({BAR: 12})
    assert [goods_of(p) for p in t.plan().buys] == [{ORE: 9}, {}, {BAR: 8}]


def test_plates_from_before_are_there_when_the_plan_is_made_again() -> None:
    """Three plates are there for the mail, and four of ten to sell are made. Then two of the ore
    for the others go into bags. They cost 60, and that is all that is left: the mail still has its
    three plates and lacks only the leather."""
    shop = Shop({ORE: 30, PLATE: 90, LEATHER: 50}, [recipe(903, PLATE, [(ORE, 2)])])
    plates = shop.craft(PLATE, [(ORE, 2)], 10, 0.5)
    mail = shop.craft(1, [(PLATE, 1), (LEATHER, 1)], 3, 0.4)
    shop.recipes[7] = recipe(7, 7, [(ORE, 1)])
    t = Evening(shop, [plates, mail], 2_000, {PLATE: 3}, other=920)
    t.buy({ORE: 20})
    t.craft(shop.recipes[PLATE], 4, {ORE: 8})
    t.craft(shop.recipes[7], 2)
    plan = t.plan()
    assert (rows(plan), plan.used) == ([(PLATE, 6), (1, 3)], 2_000)
    assert [lacks(p) for p in plan.buys] == [{ORE: 2}, {LEATHER: 3}]


def test_a_complete_craft_stays_when_the_other_row_is_made() -> None:
    """Two bars to sell and two belts of a bar: four ore, and one of them went into a ring. All of
    the budget is used, so the plan has one belt, with its ore. That stays so when the bars to sell
    are made."""
    shop = Shop({ORE: 30}, [SMELT])
    bars, belts = shop.craft(BAR, [(ORE, 1)], 2, 0.9), shop.craft(1, [(BAR, 1)], 2, 0.5)
    shop.recipes[7] = recipe(7, 7, [(ORE, 1)])
    t = Evening(shop, [bars, belts], 120)
    t.buy({ORE: 4})
    t.craft(shop.recipes[7], 1)
    assert (rows(t.plan()), t.plan().used) == ([(BAR, 2), (1, 1)], 120)
    t.craft(SMELT, 2)
    assert (rows(t.plan()), t.plan().used, t.left[BAR]) == ([(1, 1)], 120, 2)


def test_a_finished_craft_is_not_charged_again() -> None:
    """The ore for the rings and the belts was made into plates, one more than the belts need. The
    rings lack two ore, and there is gold for them and for the gloves. That stays so when the belts
    are made of their plates."""
    shop = Shop({ORE: 30, LEATHER: 50}, [recipe(903, PLATE, [(ORE, 2)])])
    rings, belts = shop.craft(1, [(ORE, 1)], 4, 0.9), shop.craft(2, [(PLATE, 1)], 2, 0.5)
    t = Evening(shop, [rings, belts, shop.craft(3, [(LEATHER, 1)], 10, 0.1)], 2_000, other=1_200)
    t.buy({ORE: 6})
    t.craft(shop.recipes[903], 3)
    assert (rows(t.plan()), t.plan().used) == ([(1, 4), (2, 2), (3, 10)], 2_000)
    t.craft(shop.recipes[2], 2, {PLATE: 2})
    assert (rows(t.plan()), t.plan().used) == ([(1, 4), (3, 10)], 2_000)


def test_a_craft_that_is_made_brings_no_other_one_forward_when_goods_are_gone() -> None:
    """The belt is made of two ore instead of a bar and an ore. Then the ore for the rings is
    smelted. They lack 60, and there is room for that and for the gloves."""
    shop = Shop({ORE: 30, LEATHER: 50}, [SMELT])
    belt, rings = shop.craft(1, [(BAR, 1), (ORE, 1)], 1, 0.5), shop.craft(2, [(ORE, 1)], 2, 0.9)
    t = Evening(shop, [belt, rings, shop.craft(3, [(LEATHER, 1)], 10, 0.1)], 2_000, other=1_320)
    t.buy({ORE: 4})
    t.craft(shop.recipes[1], 1, {ORE: 2})
    assert (rows(t.plan()), t.plan().used) == ([(2, 2), (3, 10)], 1_940)
    t.craft(SMELT, 2)
    assert (rows(t.plan()), t.plan().used) == ([(2, 2), (3, 10)], 2_000)


def test_crafts_that_only_the_second_plan_has_come_off_it_once() -> None:
    """The robe was the plan, for all that is left. Five gloves are made of a part of its leather,
    so there is no room for it any more. The gloves cost more than an item class may hold: they are
    made of the 15 leather that are left, and not only ten of them."""
    shop = Shop({CRYSTAL: 1_400, LEATHER: 50}, [])
    robe = shop.craft(1, [(LEATHER, 20), (CRYSTAL, 1)], 1, 0.9)
    t = Evening(shop, [robe, shop.craft(2, [(LEATHER, 1)], 60, 0.5)], 5_000, other=2_600)
    t.buy({LEATHER: 20})
    assert (rows(t.plan()), t.plan().used) == ([(1, 1)], 5_000)
    for made, left in ((5, 15), (12, 3), (3, 0)):
        t.craft(shop.recipes[2], made)
        [*plan] = rows(t.plan())
        assert (plan, t.plan().used) == ([(2, left)] * bool(left), 3_600)


def test_an_offer_that_was_made_besides_the_plan_in_part() -> None:
    """The robe was the plan. Five of the eight gloves on offer are made of a part of its leather,
    so there is no room for it any more. Of the 15 leather that are left the other three gloves take
    three, and the boots have the rest."""
    shop = Shop({CRYSTAL: 1_400, LEATHER: 50}, [])
    robe = shop.craft(1, [(LEATHER, 20), (CRYSTAL, 1)], 1, 0.9)
    gloves, boots = shop.craft(2, [(LEATHER, 1)], 8, 0.5), shop.craft(3, [(LEATHER, 3)], 4, 0.4)
    t = Evening(shop, [robe, gloves, boots], 5_000, other=2_600)
    t.buy({LEATHER: 20})
    assert (rows(t.plan()), t.plan().used) == ([(1, 1)], 5_000)
    t.craft(shop.recipes[2], 5)
    plan = t.plan()
    assert (rows(plan), plan.used) == ([(2, 3), (3, 4)], 3_600)
    assert [(goods_of(p), lacks(p)) for p in plan.buys] == [({LEATHER: 3}, {}), ({LEATHER: 12}, {})]
    assert [(p.done, p.replanned) for p in plan.buys] == [(5, False), (0, False)]
    t.craft(shop.recipes[2], 3)
    assert (rows(t.plan()), t.plan().used) == ([(3, 4)], 3_600)


def test_an_offer_that_was_made_in_part_is_not_cut_to_more_than_is_left() -> None:
    """There is no gold left. Of the robe's leather five of the eight gloves on offer are made, and
    bags. The seven leather that are left are enough for the other three gloves: all of them."""
    shop = Shop({LEATHER: 50}, [])
    robe, gloves = shop.craft(1, [(LEATHER, 20)], 1, 0.9), shop.craft(2, [(LEATHER, 1)], 8, 0.5)
    shop.recipes[7] = recipe(7, 7, [(LEATHER, 1)])
    t = Evening(shop, [robe, gloves], 5_000, {LEATHER: 20}, other=4_250)
    assert rows(t.plan()) == [(1, 1)]
    t.craft(shop.recipes[2], 5)
    t.craft(shop.recipes[7], 8)
    [p] = t.plan().buys
    assert (p.opp.sku_id, p.opp.qty, p.done, p.replanned) == (2, 3, 5, False)
    assert (goods_of(p), t.left[LEATHER]) == ({LEATHER: 3}, 4)


def test_a_transmute_that_took_the_goods_of_the_plan_uses_up_a_cast() -> None:
    """Two alchemists, and Arcanite twice is the plan. One of them makes the essence, of a crystal
    and both of the ore. The other one can still make one Arcanite Bar, and lacks an ore for it."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47)
    essence = SHOP.craft(2, [(CRYSTAL, 1), (ORE, 2)], 2, 0.1, hours=99)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    t = Evening(SHOP, [arcanite, essence], 10_000)
    t.buy({CRYSTAL: 2, ORE: 2})
    assert rows(t.plan()) == [(1, 2)]
    t.craft(SHOP.recipes[2], 1)
    [p] = t.plan().buys
    assert (p.opp.sku_id, p.opp.qty, goods_of(p), lacks(p)) == (1, 1, {CRYSTAL: 1}, {ORE: 1})


def test_nobody_follows_a_transmute_of_which_a_part_is_left_in_the_second_plan() -> None:
    """Three alchemists make the essence. One of them makes Arcanite instead, for which four
    crystals are there, and the cloth for the essence goes into bags. Three times the essence has no
    room any more, and Arcanite is made of the other two crystals. The essence does not follow, as
    often as there would be room for it: Arcanite is not done."""
    shop = Shop({CRYSTAL: 1_000, CLOTH: 10}, [])
    arcanite = shop.craft(1, [(CRYSTAL, 2)], 3, 0.4, hours=47)
    essence = replace(shop.craft(2, [(CLOTH, 100)], 3, 0.3, hours=47), cons_profit=900)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    shop.recipes[7] = recipe(7, 7, [(CLOTH, 100)])
    t = Evening(shop, [arcanite, essence], 10_000, {CRYSTAL: 4, CLOTH: 300}, other=500)
    assert rows(t.plan()) == [(2, 3)]
    t.craft(shop.recipes[1], 1)
    assert rows(t.plan()) == [(2, 2)]
    t.craft(shop.recipes[7], 3)
    [p] = t.plan().buys
    assert (p.opp.sku_id, p.opp.qty, goods_of(p), p.done) == (1, 1, {CRYSTAL: 2}, 1)


def test_the_plan_is_made_twice_at_most(monkeypatch: pytest.MonkeyPatch) -> None:
    """The ore for the rings and a sword went into bags, and all of it but one is bought again."""
    plans, settle = [], Goods.settle

    def counted(goods: Goods, rows: Sequence[Row]) -> Rest | None:
        plans.append(rows)
        return settle(goods, rows)

    monkeypatch.setattr(Goods, "settle", counted)
    shop = Shop({ORE: 30, CRYSTAL: 1_400}, [])
    rings, bags = shop.craft(1, [(ORE, 1)], 50, 0.9), shop.craft(3, [(ORE, 1)], 2_000, 0.1)
    t = Evening(shop, [rings, shop.craft(2, [(ORE, 1), (CRYSTAL, 1)], 1, 0.8), bags], 50_000)
    t.buy({ORE: 51})
    t.craft(shop.recipes[3], 50)
    t.buy({ORE: 49})
    assert [lacks(p) for p in t.plan().buys] == [{}, {ORE: 1, CRYSTAL: 1}]
    assert len(plans) == 2


def test_what_a_log_bought_from_vendors_hides_no_loss() -> None:
    """The boots are made, with thread for 1,000 from a vendor, and the leather for the gloves goes
    into bags. To buy it again would take 1,000 beyond the budget."""
    shop = Shop({LEATHER: 50, CLOTH: 20}, [])
    boots = shop.craft(1, [(CLOTH, 5), (THREAD, 10)], 10, 0.5)
    t = Evening(shop, [boots, shop.craft(2, [(LEATHER, 2)], 10, 0.4)], 10_000, other=7_000)
    shop.recipes[7] = recipe(7, 7, [(LEATHER, 2)])
    t.buy({CLOTH: 50, LEATHER: 20})
    t.craft(shop.recipes[1], 10)
    assert (rows(t.plan()), t.plan().used) == ([(2, 10)], 10_000)
    t.craft(shop.recipes[7], 10)
    assert (rows(t.plan()), t.plan().used) == ([], 10_000)


def test_thread_that_went_into_one_craft_is_not_counted_for_another() -> None:
    """Thread for 1,000 was there, and went into the boots. A vendor sold as much for the robes. The
    leather for the gloves goes into bags, and there is no gold for it left."""
    shop = Shop({LEATHER: 50, CLOTH: 20}, [])
    boots = shop.craft(1, [(CLOTH, 5), (THREAD, 10)], 10, 0.5)
    robes = shop.craft(3, [(CLOTH, 5), (THREAD, 10)], 10, 0.45)
    opps = [boots, robes, shop.craft(2, [(LEATHER, 2)], 10, 0.4)]
    shop.recipes[7] = recipe(7, 7, [(LEATHER, 2)])
    t = Evening(shop, opps, 10_000, {CLOTH: 100, LEATHER: 20, THREAD: 100}, other=5_000)
    assert (rows(t.plan()), t.plan().used) == ([(1, 10), (3, 10), (2, 10)], 10_000)
    t.craft(shop.recipes[1], 10)
    t.craft(shop.recipes[3], 10)
    assert (rows(t.plan()), t.plan().used) == ([(2, 10)], 10_000)
    t.craft(shop.recipes[7], 10)
    assert (rows(t.plan()), t.plan().used) == ([], 10_000)


@pytest.mark.parametrize(("cloth", "bolt"), [(CLOTH, BOLT), (BOLT, CLOTH)])
def test_the_plan_does_not_depend_on_the_item_ids(cloth: int, bolt: int) -> None:
    """A robe takes a bolt, which costs less than the four cloth for one, and a strap of one cloth.
    All but one bolt and one cloth are bought, and 9 of 10 straps are made. The robes ask for the
    one bolt, and do not take the cloth of the bandages for it."""
    subs = [recipe(901, bolt, [(cloth, 4)]), recipe(902, PLATE, [(cloth, 1)])]
    shop = Shop({cloth: 50, bolt: 27, LEATHER: 50}, subs)
    robes = shop.craft(1, [(bolt, 1), (PLATE, 1)], 10, 0.9)
    more = [shop.craft(2, [(cloth, 1)], 20, 0.5), shop.craft(3, [(LEATHER, 1)], 4, 0.1)]
    t = Evening(shop, [robes, *more], 5_000, other=3_030)
    t.buy({cloth: 29, bolt: 9})
    for straps in (0, 9):
        t.craft(shop.recipes[902], straps)
        assert (rows(t.plan()), t.plan().used) == ([(1, 10), (2, 20), (3, 4)], 5_000)


def test_goods_for_sale_that_are_gone_are_not_missed_twice() -> None:
    """Ten leather that were bought to be sold again went into bags, and 20 were bought for the
    boots. The gloves (half of the 1,000 that the boots cost) used the ten in place of a purchase:
    500 are to be spent for them, no more, and that is all there is."""
    boots, gloves = SHOP.craft(1, [(LEATHER, 2)], 10, 0.5), SHOP.craft(2, [(LEATHER, 2)], 5, 0.4)
    bags = Crafted({HOUSE: {LEATHER: 10}}, {}, aside={HOUSE: {LEATHER: 10}})
    plan = SHOP.plan([boots, gloves], 2_000, {LEATHER: 20}, other=500, crafted=bags)
    assert (rows(plan), plan.used) == ([(1, 10), (2, 5)], 2_000)


def test_goods_for_sale_that_went_into_a_row_move_no_other_one() -> None:
    """20 leather were bought to be sold again. The boots use them in place of a purchase, but no
    craft comes into the plan for that: the budget has no room for the gloves besides the boots.
    That stays so when four boots are made."""
    boots, gloves = SHOP.craft(1, [(LEATHER, 2)], 10, 0.5), SHOP.craft(2, [(CLOTH, 5)], 10, 0.4)
    for made in (0, 4):
        used = {HOUSE: {LEATHER: 2 * made}}
        aside = {LEATHER: 20 - 2 * made}
        plan = SHOP.plan(
            [boots, gloves],
            2_999,
            aside,
            other=1_000 - SHOP.cost(aside),
            aside=aside,
            crafted=Crafted(used, {HOUSE: {1: made}}, aside=used),
            done={id(boots): Done(made, made)} if made else {},
        )
        assert (rows(plan), plan.used) == ([(1, 10 - made)], 1_000)


def test_what_a_log_buys_from_vendors_moves_no_row() -> None:
    """The boots need 100 thread, which costs 1,000, as the leather does. Half of the boots are
    made, and the log buys their thread. The gloves (0.5) stay before the other half, which lacks
    as much as before: 0.3 x 2,000 / 1,000 = 0.6 with all of the thread, but 0.4 for the whole."""
    boots = SHOP.craft(1, [(LEATHER, 2), (THREAD, 10)], 10, 0.3)
    t = Evening(SHOP, [boots, SHOP.craft(2, [(CLOTH, 5)], 10, 0.5)], 10_000)
    t.buy({LEATHER: 20})
    used = t.plan().used
    t.craft(SHOP.recipes[1], 5)
    plan = t.plan()
    assert (rows(plan), plan.used) == ([(2, 10), (1, 5)], used)
    assert [lacks(p) for p in plan.buys] == [{CLOTH: 50}, {THREAD: 50}]


def test_another_craft_of_the_cooldown_follows_the_one_that_is_done() -> None:
    """Of two alchemists one could make Arcanite. The other one makes the next best transmute: once,
    and nothing of the third one, which has the cooldown only when the second is done, too."""
    arcanite, essence = transmutes()
    air = SHOP.craft(4, [(CLOTH, 2)], 2, 0.2, hours=23)
    air.details["cooldown_group"] = "transmute"
    casts = {id(arcanite): 2, id(essence): 1}
    opps = [arcanite, essence, air]
    plan = SHOP.plan(opps, 20_000, {})
    others = "share a cooldown with a craft in the plan"
    assert (rows(plan), plan.skipped) == ([(1, 2)], {others: 2})
    plan = SHOP.plan(opps, 20_000, {}, casts=casts)
    assert (rows(plan), plan.skipped) == ([(2, 1)], {others: 1})
    # nobody follows while one Arcanite is left to do
    plan = SHOP.plan(opps, 20_000, {}, casts=casts | {id(arcanite): 1})
    assert (rows(plan), plan.skipped) == ([(1, 1)], {others: 2})
    # what it makes is bought already, from a flip that has its place
    assert rows(SHOP.plan([*opps[:2], flip(2, 5, 1_000, 0.1)], 20_000, {}, casts=casts)) == [(2, 5)]
    # it needs room for the one craft of 50, not for the row of two
    crafted = Crafted({HOUSE: {CRYSTAL: 2, ORE: 2}}, {})
    for room, crafts in ((50, [(2, 1)]), (49, [])):
        plan = SHOP.plan(opps[:2], 20_000, {}, other=20_000 - room, casts=casts, crafted=crafted)
        assert rows(plan) == crafts
    casts |= {id(essence): 2, id(air): 1}
    assert rows(SHOP.plan(opps, 20_000, {}, casts=casts)) == [(4, 1)]
    # when everybody waits no craft of it is in the plan that the others could share it with
    plan = SHOP.plan(opps, 20_000, {}, casts=casts | {id(air): 2})
    assert (rows(plan), plan.skipped) == ([], {})


@pytest.mark.parametrize("profit", [10, 1_000])
def test_a_craft_of_the_cooldown_follows_also_when_it_stood_first(profit: int) -> None:
    """Two Arcanite Bars are more than an item class may hold, so the essence is the plan, also when
    Arcanite earns more and stands before it. When the essence is made one of the two alchemists can
    still make an Arcanite Bar, and there is room for one."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47)
    essence = SHOP.craft(2, [(CLOTH, 25)], 1, 0.3, hours=23)
    arcanite = replace(arcanite, cons_profit=profit)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    t = Evening(SHOP, [arcanite, essence], 5_000)
    assert rows(t.plan()) == [(2, 1)]
    t.buy({CLOTH: 25})
    t.craft(SHOP.recipes[2], 1)
    assert (rows(t.plan()), t.plan().used) == ([(1, 1)], 500 + 1_430)
    t.spent += 3_071  # one more than leaves room for it
    plan = t.plan()
    assert (rows(plan), sum(plan.skipped.values())) == ([], int(profit > 10))


def test_a_craft_that_follows_has_the_goods_it_claimed() -> None:
    """The leather is on the list of the transmute that follows. The belts, for which plates are
    bought ready made, come before it and could be made of it as well."""
    shop = Shop({CRYSTAL: 1_400, LEATHER: 50, PLATE: 60}, [recipe(903, PLATE, [(LEATHER, 2)])])
    arcanite = shop.craft(1, [(CRYSTAL, 1)], 1, 0.9, hours=47)
    essence = shop.craft(2, [(LEATHER, 2)], 1, 0.8, hours=23)
    for o in (arcanite, essence):
        o.details["cooldown_group"] = "transmute"
    opps = [arcanite, essence, shop.craft(3, [(PLATE, 1)], 2, 0.1)]
    plan = shop.plan(opps, 20_000, {LEATHER: 2}, casts={id(arcanite): 1})
    assert [(p.opp.sku_id, p.charge) for p in plan.buys] == [(2, 0), (3, 120)]


def test_a_craft_that_does_not_follow_gives_its_goods_back() -> None:
    """Arcanite is done. There is room for the ore of the transmute that would follow, until a pair
    of boots is made of the cloth that is there, with thread. The next one takes its leather."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1)], 1, 0.9, hours=47)
    essence = SHOP.craft(2, [(LEATHER, 2), (ORE, 4)], 1, 0.8, hours=23)
    air = SHOP.craft(3, [(LEATHER, 2), (STONE, 1)], 1, 0.7, hours=47)
    for o in (arcanite, essence, air):
        o.details["cooldown_group"] = "transmute"
    opps = [arcanite, essence, air, SHOP.craft(4, [(CLOTH, 1), (THREAD, 5)], 10, 0.5)]
    held, casts = {LEATHER: 2, CLOTH: 1}, {id(arcanite): 1}
    for room, charges in ((400, [(2, 120), (4, 50)]), (150, [(3, 40), (4, 50)])):
        other = 20_000 - 1_400 - room - 120  # Arcanite, and what is held
        plan = SHOP.plan(opps, 20_000, held, other=other, casts=casts)
        assert [(p.opp.sku_id, p.charge) for p in plan.buys] == charges


def test_a_craft_that_follows_is_cut_to_what_can_still_be_cast() -> None:
    """Two of six alchemists have made Arcanite, and all of it is done. One of the others has made
    the next transmute, so three can still make it. There is no gold for it, only leather. That is
    also so when three of them cost more than an item class may hold."""
    arcanite, _ = transmutes()
    essence = SHOP.craft(2, [(LEATHER, 1)], 6, 0.3, hours=23)
    essence.details["cooldown_group"] = "transmute"
    more: dict[str, Any] = {
        "crafted": Crafted({HOUSE: {CRYSTAL: 2, BAR: 2, LEATHER: 1}}, {HOUSE: {1: 2, 2: 1}}),
        "done": {id(arcanite): Done(2, 2), id(essence): Done(1, 1)},
        "casts": {id(arcanite): 2, id(essence): 3},
    }
    for budget in (20_000, 200):
        for leather, crafts, partial in ((4, 3, False), (3, 3, False), (1, 1, True)):
            held = {LEATHER: leather}
            plan = SHOP.plan([arcanite, essence], budget, held, other=budget, **more)
            assert rows(plan) == [(2, crafts)]
            assert [(p.replanned, p.done) for p in plan.buys] == [(partial, 3)]


def test_a_transmute_that_was_cut_stays_while_it_can_be_cast() -> None:
    """Three can make Arcanite. The goods are there for two casts only, and no gold for the third.
    One of the three makes something else on the cooldown: the row stays as it was. When it is made
    once itself, one cast is left of the two."""
    arcanite = SHOP.craft(1, [(CRYSTAL, 1), (BAR, 1)], 3, 0.4, hours=47)
    t, key = Evening(SHOP, [arcanite], 4_000, {CRYSTAL: 2, BAR: 2}, other=1_010), "recipe 1"
    for others, casts in ((0, 2), (1, 2), (2, 1), (3, 0)):
        t.casts[key] = others
        assert rows(t.plan()) == [(1, casts)] * bool(casts)
    t.casts.clear()
    t.make(t.plan().buys[0], 1)
    for others, casts in ((1, 1), (2, 1), (3, 0)):
        t.casts[key] = others
        assert rows(t.plan()) == [(1, casts)] * bool(casts)


def test_what_a_cooldown_made_is_not_bought_as_well() -> None:
    """The plan makes an Arcanite Bar to sell, and buys one for the sword. When it is made the sword
    takes it: the next one can only be made in two days."""
    shop = Shop({CRYSTAL: 1_400, BAR: 2_000}, [])
    arcanite = shop.craft(BAR, [(CRYSTAL, 1)], 1, 0.9, hours=47)
    sword = shop.craft(1, [(BAR, 1)], 1, 0.5)
    t = Evening(shop, [arcanite, sword], 20_000)
    assert [(p.opp.sku_id, lacks(p)) for p in t.plan().buys] == [(BAR, {CRYSTAL: 1}), (1, {BAR: 1})]
    t.buy({CRYSTAL: 1})
    t.make(t.plan().buys[0], 1)
    [sword_only] = t.plan().buys
    assert (sword_only.opp.sku_id, lacks(sword_only)) == (1, {})
    t.make(sword_only, 1)
    assert t.plan().buys == []


def test_what_a_cooldown_made_is_there_when_other_goods_are_gone() -> None:
    """The bar for the sword is made on a cooldown, and then all of its leather is used up, which
    costs more than a bar. It is asked for again, and the bar is not."""
    shop = Shop({CRYSTAL: 1_400, BAR: 2_000, LEATHER: 50}, [])
    arcanite = shop.craft(BAR, [(CRYSTAL, 1)], 1, 0.9, hours=47)
    shop.recipes[7] = recipe(7, 7, [(LEATHER, 50)])
    t = Evening(shop, [arcanite, shop.craft(1, [(BAR, 1), (LEATHER, 50)], 1, 0.5)], 20_000)
    t.buy({CRYSTAL: 1, LEATHER: 50})
    t.craft(shop.recipes[BAR], 1)
    t.craft(shop.recipes[7], 1)
    [sword] = t.plan().buys
    assert (goods_of(sword), lacks(sword)) == ({BAR: 1}, {LEATHER: 50})


def test_a_bar_that_another_craft_takes_does_not_give_its_cast_back() -> None:
    """Three can make Arcanite, and crystals are there for two. When one bar is made the sword takes
    it. One cast is left for the other crystal: the first one's is used."""
    shop = Shop({CRYSTAL: 1_400, BAR: 2_000}, [])
    arcanite = shop.craft(BAR, [(CRYSTAL, 1)], 3, 0.9, hours=47)
    t = Evening(shop, [arcanite, shop.craft(1, [(BAR, 1)], 1, 0.5)], 5_000, {CRYSTAL: 2})
    assert rows(t.plan()) == [(BAR, 2), (1, 1)]
    used = t.plan().used
    t.make(t.plan().buys[0], 1)
    plan = t.plan()
    assert [(goods_of(p), lacks(p)) for p in plan.buys] == [({CRYSTAL: 1}, {}), ({BAR: 1}, {})]
    assert (rows(plan), plan.used) == ([(BAR, 1), (1, 1)], used - 2_000)


# -- random markets ----------------------------------------------------------------------


def random_market(
    rng: random.Random, gives: Sequence[int] = (1, 1, 2, 3)
) -> tuple[Shop, list[Opportunity]]:
    """Goods, up to three reagents that the user can make of them and of each other, some of them
    several at once, which the lists make or buy ready made, and crafts of all these, some of
    them with a cooldown."""
    goods = [ORE, CRYSTAL, LEATHER, CLOTH, STONE]
    prices = {i: rng.randint(5, 400) for i in goods}
    subs = []
    for rid, product in ((901, BAR), (902, BOLT), (903, PLATE)):
        if made := rng.random() < 0.7:
            parts = [(i, rng.randint(1, 4)) for i in rng.sample(goods, rng.randint(1, 2))]
            subs.append(recipe(rid, product, parts, (rng.choice(gives),) * 2))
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
    can serve several lists. With them it may change, in one or two looks of a hundred."""
    rng = random.Random(28)
    seen = Counter[str]()
    while seen["markets"] < 300:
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
    assert seen["changed"] < 300 * 3 / 40
    assert seen["tight"] > 150 and (seen["cut"] > 5 or not before), seen


def check_goods(shop: Shop, plan: Plan, held: Held) -> None:
    """No unit is given twice, what is asked for is what the missing units cost, and a craft
    with nothing left to buy but vendors' goods can be made. The list of a part of a craft is
    rounded up to whole units, for the gold of the part."""
    left = Counter(held)
    for p in plan.buys:
        if not p.need:
            continue
        left.subtract(p.need.goods)
        assert min(left.values(), default=0) >= 0
        less = sum(n * shop.prices[i] for i, n in lacks(p).items()) - p.charge
        assert (
            0 <= less <= (0 if p.opp.qty == p.source.qty else sum(shop.prices[i] for i in lacks(p)))
        )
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
    for _ in range(200):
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


@pytest.mark.parametrize("before", [False, True])
def test_a_craft_that_is_logged_changes_nothing_else(before: bool) -> None:
    """The user buys the lists line by line, or a part of a line, and makes a craft or a part of it
    as soon as its goods are there: of those that the plan has given it, or of whatever is there,
    ready made first, as the import from the addon books it. Or a reagent for it is made first, by
    itself; that can have a row of its own. None of it changes another row or the gold that the plan
    uses. In the end the user has what the plan said at first, and goods only that were there
    `before`."""
    rng = random.Random(4)
    seen = Counter[str]()
    while seen["crafts"] < 400:
        shop, crafts = random_market(rng, gives=(1,))
        for item, (sub, *_) in shop.makers.items():
            if rng.random() < 0.5:  # what other crafts are made of can be for sale, too
                crafts.append(shop.craft(item, sub.reagents, rng.randint(1, 20), rng.random()))
        reagents = [i for i in shop.prices if i != THREAD]
        old = {i: rng.randint(1, 40) for i in rng.sample(reagents, 2)} if before else {}
        t = Evening(shop, old=old, **random_offers(rng, shop, crafts))
        first = plan = t.plan()
        while todo := [p for p in plan.buys if p.need]:
            p, then = rng.choice(todo), plan
            if missing := {i: n for i, n in lacks(p).items() if i not in shop.vendor}:
                t.buy({i: rng.choice((n, rng.randint(1, n))) for i, n in missing.items()})
                seen["bought"] += 1
                plan = t.plan()
                if (rows(plan), plan.used) != (rows(then), then.used):
                    seen["changed by a purchase"] += 1
                    break
                continue
            r, goods, n = shop.recipes[p.source.sku_id], goods_of(p), p.opp.qty
            by_hand = [
                s
                for s in supply(r, n, goods, shop.vendor, shop.makers, {}).steps[:-1]
                if not Counter(s.used) - Counter(s.bought) - Counter(goods)
            ]
            if by_hand and rng.random() < 0.5:
                step = rng.choice(by_hand)
                t.craft(step.recipe, rng.randint(1, step.crafts), goods)
                seen["by hand"] += 1
            else:
                n = rng.randint(1, n)
                t.make(p, n, rng.choice((t.goods.for_log(p.source, n), None)))
                seen["crafts"] += 1
            plan = t.plan()
            if any(p.done and p.source not in [b.source for b in then.buys] for p in plan.buys):
                seen["another one of the cooldown"] += 1
                break
            made = t.made + t.gone  # a row whose product went into another craft makes it again
            assert [x for x in rows(plan) if x[0] not in made] == [
                x for x in rows(then) if x[0] not in made
            ]
            assert plan.used == then.used
        else:
            seen["ends"] += 1
            assert not any(n for i, n in (+t.own).items() if i not in old)
            assert +t.made == {p.opp.sku_id: p.opp.qty for p in first.buys if p.need}
    assert seen["by hand"] > 30 and seen["ends"] > 30, seen
    assert seen["changed by a purchase"] < seen["bought"] / 50, seen


def test_a_plan_does_not_count_on_what_is_gone() -> None:
    """Besides, the user makes crafts that the plan does not have, and more of a row than it says,
    sells goods that were bought for the crafts and what was made, and buys something else. The plan
    counts on nothing that is not there, and asks for no gold beyond the budget."""
    rng = random.Random(9)
    seen = Counter[str]()
    while seen["plans"] < 600:
        shop, crafts = random_market(rng)
        for item, (sub, *_) in shop.makers.items():
            gives = (int(sub.yield_min), int(sub.yield_max))
            crafts.append(shop.craft(item, sub.reagents, rng.randint(1, 20), 0.3, gives=gives))
        t = Evening(shop, **random_offers(rng, shop, crafts))
        for _ in range(12):
            plan, held = t.plan(), t.held
            seen["plans"] += 1
            check_goods(shop, plan, held)
            assert min(t.left.values(), default=0) >= 0
            assert plan.used <= max(t.budget * 1.05, t.spent) + t.vendors
            todo = [p for p in plan.buys if p.need]
            if todo and (missing := lacks(rng.choice(todo))) and rng.random() < 0.6:
                t.buy({i: n for i, n in missing.items() if i not in shop.vendor})
            elif rng.random() < 0.3 and +held:
                item = rng.choice(list(+held))
                t.sell(item, rng.randint(1, held[item]))
                seen["sold"] += 1
            elif rng.random() < 0.2:
                t.buy({rng.choice(list(shop.prices)): rng.randint(1, 30)})
            else:
                r, n = rng.choice(list(shop.recipes.values())), rng.randint(1, 15)
                while n and supply(r, n, held, shop.vendor, shop.makers, {}).short:
                    n -= 1
                if n:
                    t.craft(r, n)
                    seen["crafts"] += 1
    assert seen["sold"] > 50 and seen["crafts"] > 80, seen
