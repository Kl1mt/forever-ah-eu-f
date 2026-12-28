"""What the goods held do for a craft: the crafts that make a missing reagent (spec 09 section
3) and the units a craft of the plan keeps from being sold (spec 07 section 6)."""

from __future__ import annotations

import math

from fah.strategy.crafting import RecipeDef
from fah.strategy.reagents import Supply, reserve, supply, to_buy

ORE, BAR, CRYSTAL, ARCANITE_BAR, COAL, BLADE, ROD = range(1, 8)


def recipe(
    rid: int, product: int, *reagents: tuple[int, int], makes: float = 1, cooldown: int = 0
) -> RecipeDef:
    return RecipeDef(rid, 1, f"R{rid}", product, makes, makes, reagents, cooldown or None)


ARCANITE = recipe(1, ARCANITE_BAR, (BAR, 1), (CRYSTAL, 1), cooldown=169_200)
SMELT = recipe(2, BAR, (ORE, 1))
MAKERS = {BAR: [SMELT]}


def told(got: Supply) -> list[tuple[int, int, int, dict[int, int], dict[int, int]]]:
    return [(s.recipe.recipe_id, s.crafts, s.made, dict(s.used), dict(s.bought)) for s in got.steps]


def test_the_bars_are_smelted_from_the_ore_that_is_held() -> None:
    got = supply(ARCANITE, 2, {ORE: 5, CRYSTAL: 2}, (), MAKERS, {})
    assert told(got) == [(2, 2, 2, {ORE: 2}, {}), (1, 2, 2, {BAR: 2, CRYSTAL: 2}, {})]
    # one bar is there already: only the other is smelted
    got = supply(ARCANITE, 2, {ORE: 5, BAR: 1, CRYSTAL: 2}, (), MAKERS, {})
    assert told(got)[0] == (2, 1, 1, {ORE: 1}, {})
    # nothing is smelted when all are held
    assert len(supply(ARCANITE, 2, {ORE: 5, BAR: 2, CRYSTAL: 2}, (), MAKERS, {}).steps) == 1


def test_what_nothing_gives_is_named_and_nothing_is_logged() -> None:
    assert supply(ARCANITE, 1, {ORE: 1, CRYSTAL: 1}, (), {}, {}) == Supply((), {BAR: 0})
    got = supply(ARCANITE, 2, {ORE: 1, CRYSTAL: 1}, (), MAKERS, {})
    assert got == Supply((), {BAR: 0, CRYSTAL: 1})  # one ore makes one of two bars


def test_over_several_steps_and_with_vendor_goods() -> None:
    """A blade of 2 rods, a rod of 3 bars and 1 coal (vendor), 2 bars of one ore."""
    blade = recipe(3, BLADE, (ROD, 2))
    rod = recipe(4, ROD, (BAR, 3), (COAL, 1))
    smelt = recipe(5, BAR, (ORE, 1), makes=2)
    makers = {BAR: [smelt], ROD: [rod]}
    got = supply(blade, 1, {ORE: 3}, {COAL}, makers, {})
    assert told(got) == [
        (5, 3, 6, {ORE: 3}, {}),
        (4, 2, 2, {BAR: 6, COAL: 2}, {COAL: 2}),
        (3, 1, 1, {ROD: 2}, {}),
    ]
    # deeper than the calculation goes (three sub-crafts, one below the other)
    chain = {n: [recipe(n, n, (n + 1, 1))] for n in range(11, 15)}
    top = recipe(10, 10, (11, 1))
    assert len(supply(top, 1, {14: 1}, (), chain, {}).steps) == 4
    assert supply(top, 1, {15: 1}, (), chain, {}).steps == ()


def test_no_circle_and_no_cooldown_that_is_not_up() -> None:
    back = recipe(6, ORE, (BAR, 1))
    makers = {BAR: [SMELT], ORE: [back]}
    assert supply(ARCANITE, 1, {CRYSTAL: 1}, (), makers, {}).short == {BAR: 0}
    blade = recipe(3, BLADE, (ARCANITE_BAR, 2))
    held = {BAR: 2, CRYSTAL: 2}
    made_of = {ARCANITE_BAR: [ARCANITE]}
    assert supply(blade, 1, held, (), made_of, {}).short == {ARCANITE_BAR: 0}
    assert supply(blade, 1, held, (), made_of, {1: 1}).short == {ARCANITE_BAR: 0}
    assert len(supply(blade, 1, held, (), made_of, {1: 2}).steps) == 2


def test_of_two_recipes_the_one_whose_goods_are_held() -> None:
    other = recipe(7, BAR, (COAL, 1))
    makers = {BAR: [other, SMELT]}
    got = supply(ARCANITE, 1, {ORE: 1, CRYSTAL: 1}, {COAL}, makers, {})
    assert told(got)[0][0] == 2  # the coal would have to be bought
    left = {ORE: 1, CRYSTAL: 1}
    assert reserve(ARCANITE, 1, left, makers, {}) == {CRYSTAL: 1, ORE: 1}


def test_a_craft_keeps_its_reagents_or_what_they_are_made_of() -> None:
    left = {ORE: 10, BAR: 3, CRYSTAL: 1}
    assert reserve(ARCANITE, 2, left, MAKERS, {}) == {BAR: 2, CRYSTAL: 1}
    assert left == {ORE: 10, BAR: 1, CRYSTAL: 0}  # what is left can be sold
    # the next craft finds one bar less, so one ore is kept for it
    assert reserve(ARCANITE, 2, left, MAKERS, {}) == {BAR: 1, ORE: 1}
    # bought in part: the ore waits for the crystals
    assert reserve(ARCANITE, 1, {ORE: 4}, MAKERS, {}) == {ORE: 1}
    assert reserve(ARCANITE, 1, {ORE: 4}, {}, {}) == {}  # nobody can smelt
    assert reserve(ARCANITE, 1, {}, MAKERS, {}) == {}


def test_what_is_still_to_be_paid_for_a_craft() -> None:
    price = {ORE: 30, CRYSTAL: 1_400}  # the list names ore, bars have no price

    def rest(held: dict[int, int], price: dict[int, float] = price) -> float:
        before = dict(held)
        cost = to_buy(ARCANITE, 2, held, MAKERS, {}, price)
        assert held == before  # nothing is taken
        return cost

    assert rest({}) == 2_860
    assert rest({CRYSTAL: 1}) == 1_460
    assert rest({CRYSTAL: 5, ORE: 1}) == 30
    # bars instead of the ore on the list, and a bar and ore
    assert rest({CRYSTAL: 2, BAR: 2}) == rest({CRYSTAL: 2, BAR: 1, ORE: 1}) == 0
    # with bars on the list, the ore that is held is smelted and the rest is bought as bars
    assert rest({CRYSTAL: 2, ORE: 1}, {BAR: 95, CRYSTAL: 1_400}) == 95
    assert rest({ORE: 2}, {}) == math.inf  # no price for a crystal
    assert to_buy(ARCANITE, 2, {CRYSTAL: 2, ORE: 2}, {}, {}, {BAR: 95}) == 190  # nobody smelts


def test_of_two_recipes_that_are_half_there_the_one_that_costs_less() -> None:
    """A bar of 2 ore or of 2 coal, one of each is held: the plan buys the coal and keeps it."""
    makers = {BAR: [recipe(2, BAR, (ORE, 2)), recipe(7, BAR, (COAL, 2))]}
    top = recipe(3, BLADE, (BAR, 1))
    held = {ORE: 1, COAL: 1}
    price = {ORE: 30.0, COAL: 10.0}
    assert to_buy(top, 1, held, makers, {}, price) == 10
    assert reserve(top, 1, dict(held), makers, {}, price) == {COAL: 1}
    price = {ORE: 5.0, COAL: 10.0}
    assert to_buy(top, 1, held, makers, {}, price) == 5
    assert reserve(top, 1, dict(held), makers, {}, price) == {ORE: 1}
