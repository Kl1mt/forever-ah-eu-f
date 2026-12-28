"""What the goods held do for a craft. Pure: item ids, units and the prices that are given.

`supply`: "I crafted this" lacks a reagent that the user's professions make of goods they hold
(Thorium Bar of Thorium Ore): the crafts to log, each with what it used (spec 09 section 3).
`reserve`: the units of the stock that a craft of the plan needs, so that the plan does not
offer them for sale, and `to_buy`: what the rest of its goods costs (spec 07 section 6).
`Goods`: the stock while the plan is made, a unit being there for one craft only.

All take the sub-crafts that the calculation takes (`crafting.acquire`): the recipes of the
user's professions (`craft_job.sub_crafts`), at most `MAX_DEPTH` deep, never in a circle.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from fah.strategy.crafting import MAX_DEPTH, RecipeDef
from fah.strategy.fees import round_half_up
from fah.strategy.personal import cap_crafts
from fah.strategy.strategies import Opportunity

Makers = Mapping[int, Sequence[RecipeDef]]  # item id -> the user's recipes that make it
Limits = Mapping[int, int]  # recipe id -> crafts allowed, for recipes with a cooldown
Sub = tuple[RecipeDef, int]  # a recipe and how many crafts of it


@dataclass(frozen=True, slots=True)
class Step:
    """One craft to log: `used` holds all its reagents, `bought` those of them that a vendor
    sells and the user did not hold."""

    recipe: RecipeDef
    crafts: int
    made: int
    used: Mapping[int, int]
    bought: Mapping[int, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Supply:
    steps: tuple[Step, ...]  # in the order to log them, the craft itself last
    short: Mapping[int, int]  # its reagents that nothing gives: item id -> units held


def certain(r: RecipeDef) -> int:
    """The units one craft gives in any case."""
    return max(1, int(r.yield_min or 1))


@dataclass(frozen=True, slots=True)
class _Means:
    """What a craft may draw on besides the stock."""

    makers: Makers
    limits: Limits
    vendor: Collection[int] = ()
    price: Mapping[int, float] = field(default_factory=dict)  # of a unit that is not held

    def of(self, item: int, units: int, depth: int, stack: frozenset[int]) -> list[Sub]:
        """The sub-crafts that give `units` of `item`, a reagent `depth` deep."""
        if depth > MAX_DEPTH or item in stack:
            return []
        subs = [(r, -(-units // certain(r))) for r in self.makers.get(item, ())]
        return [(r, n) for r, n in subs if not r.cooldown_s or n <= self.limits.get(r.recipe_id, 0)]


def supply(
    r: RecipeDef,
    crafts: int,
    stock: Mapping[int, int],
    vendor: Collection[int],
    makers: Makers,
    limits: Limits,
) -> Supply:
    """`crafts` of `r` from the `stock`. Units that are missing come from the vendor who sells
    them, else from a sub-craft that gets its reagents in the same way. Of several recipes for
    one item the one that needs the fewest units from a vendor is taken."""
    short: dict[int, int] = {}
    means = _Means(makers, limits, vendor)
    steps = _craft(r, crafts, dict(stock), means, 1, frozenset({r.product}), short)
    return Supply(() if short else tuple(steps), short)


def _craft(
    r: RecipeDef,
    crafts: int,
    left: dict[int, int],
    means: _Means,
    depth: int,
    stack: frozenset[int],
    short: dict[int, int],
) -> list[Step]:
    """The steps for `crafts` of `r`. Their goods are taken off `left`; the reagents that
    nothing gives are put into `short`."""
    steps: list[Step] = []
    used: dict[int, int] = {}
    bought: dict[int, int] = {}
    for item, per in r.reagents:
        need = per * crafts
        if need <= 0:
            continue
        held = left.get(item, 0)
        if held < need and item in means.vendor:
            bought[item] = need - held
            held = need
        elif held < need:
            found: list[tuple[int, list[Step], dict[int, int]]] = []
            for sub, n in means.of(item, need - held, depth, stack):
                trial, missing = dict(left), dict[int, int]()
                made = _craft(sub, n, trial, means, depth + 1, stack | {item}, missing)
                trial[item] = trial.get(item, 0) + made[-1].made
                if not missing and trial[item] >= need:
                    found.append((sum(sum(s.bought.values()) for s in made), made, trial))
            if not found:
                short[item] = held
                continue
            _, made, trial = min(found, key=lambda f: f[0])
            steps += made
            left.update(trial)
            held = trial[item]
        left[item] = held - need
        used[item] = need
    return [*steps, Step(r, crafts, crafts * certain(r), used, bought)]


def reserve(
    r: RecipeDef,
    crafts: int,
    left: dict[int, int],
    makers: Makers,
    limits: Limits,
    price: Mapping[int, float] | None = None,
) -> dict[int, int]:
    """The units that `crafts` of `r` need of what is held, taken off `left`: its reagents and,
    for those that are missing, what the user's professions make them of. A part of a reagent
    counts too: the ore is bought and the crystals are not yet. `price` decides between two
    recipes for one reagent of which the same share is held."""
    kept: dict[int, int] = {}
    means = _Means(makers, limits, price=price or {})
    _reserve(r, crafts, left, means, 1, frozenset({r.product}), kept)
    return kept


def to_buy(
    r: RecipeDef,
    crafts: int,
    held: Mapping[int, int],
    makers: Makers,
    limits: Limits,
    price: Mapping[int, float],
) -> float:
    """What the goods for `crafts` of `r` cost that `reserve` does not find in `held`. A unit
    costs its `price`; a reagent without one costs what the user's professions make it of.
    Infinite when neither is known."""
    means = _Means(makers, limits, price=price)
    return _reserve(r, crafts, dict(held), means, 1, frozenset({r.product}), {})[1]


def _reserve(
    r: RecipeDef,
    crafts: int,
    left: dict[int, int],
    means: _Means,
    depth: int,
    stack: frozenset[int],
    kept: dict[int, int],
) -> tuple[float, float]:
    """Adds to `kept` and answers which share of the units that `crafts` of `r` take is there,
    and what the others cost."""
    needed = there = cost = 0.0
    for item, per in r.reagents:
        need = per * crafts
        if need <= 0:
            continue
        units = min(left.get(item, 0), need)
        needed += need
        there += units
        if units:
            left[item] -= units
            kept[item] = kept.get(item, 0) + units
        if units == need:
            continue
        buy = (need - units) * means.price.get(item, math.inf)
        found: list[tuple[float, float, dict[int, int], dict[int, int]]] = []
        for sub, n in means.of(item, need - units, depth, stack):
            rest, more = dict(left), dict(kept)
            share, make = _reserve(sub, n, rest, means, depth + 1, stack | {item}, more)
            # goods for a part of the units: they are made of them, and the others are bought
            missing = min(make, buy * (1 - share)) if share < 1 else 0.0
            found.append((share, missing, rest, more))
        if found:
            share, missing, rest, more = max(found, key=lambda f: (f[0], -f[1]))
            there += (need - units) * share
            cost += missing
            left.update(rest)
            kept.update(more)
        else:
            cost += buy
    return (there / needed if needed else 0.0), cost


@dataclass
class Goods:
    """The goods that a user holds, as the crafts of the daily plan use them up."""

    held: Mapping[int, Mapping[int, int]]  # house -> item id -> units
    recipes: Mapping[int, RecipeDef]
    makers: Makers
    limits: Limits
    vendor: Mapping[int, int]  # item id -> what vendors ask
    min_profit: int = 0  # of a craft that is cut to the goods
    left: dict[int, dict[int, int]] = field(init=False)  # what no craft has taken yet

    def __post_init__(self) -> None:
        self.left = {house: dict(units) for house, units in self.held.items()}

    def _craft(self, o: Opportunity) -> tuple[RecipeDef, dict[int, int]] | None:
        """The recipe of `o` and what is left on its house; None when that is nothing."""
        r = self.recipes.get(int(o.details.get("recipe_id") or 0))
        left = self.left.get(o.buy_house)
        return (r, left) if r is not None and left else None

    def _price(self, o: Opportunity) -> dict[int, float]:
        """What a unit costs that is still to be bought: the average of its shopping list."""
        units: dict[int, int] = {}
        cost: dict[int, int] = {}
        for line in o.details.get("shopping") or ():
            item = int(line["item_id"])
            units[item] = units.get(item, 0) + line["qty"]
            cost[item] = cost.get(item, 0) + line["cost"]
        return {**self.vendor, **{i: cost[i] / n for i, n in units.items() if n > 0}}

    def to_buy(self, o: Opportunity) -> int:
        """What is still to be paid for the craft `o`: at the prices of the plan the goods that
        are not left here."""
        if (found := self._craft(o)) is None:
            return o.buy_cost
        r, left = found
        price = self._price(o)
        if not reserve(r, o.qty, dict(left), self.makers, self.limits, price):
            return o.buy_cost
        cost = to_buy(r, o.qty, left, self.makers, self.limits, price)
        return round_half_up(min(cost, o.buy_cost))

    def cut(self, o: Opportunity, room: int) -> Opportunity | None:
        """The craft `o` as often as what is left makes it; what only a vendor gives is bought,
        for `room` at most. None when that is never, or earns less than `min_profit`; a craft
        with a cooldown is worth a single cast, as in `personal.castable`."""
        if (found := self._craft(o)) is None:
            return None
        r, left = found

        def possible(crafts: int) -> bool:
            got = supply(r, crafts, left, self.vendor, self.makers, self.limits)
            bill = sum(n * self.vendor[item] for s in got.steps for item, n in s.bought.items())
            return not got.short and bill <= max(0, room)

        low, high = 0, o.qty
        while low < high:
            crafts = (low + high + 1) // 2
            if possible(crafts):
                low = crafts
            else:
                high = crafts - 1
        made = cap_crafts(o, low)
        if made is None or (made.exp_profit < self.min_profit and not o.details.get("cooldown_s")):
            return None
        # goods that every vendor sells are no reason to make it
        ours = reserve(r, low, dict(left), self.makers, self.limits)
        return made if ours.keys() - self.vendor.keys() else None

    def take(self, o: Opportunity, crafts: int) -> dict[int, int]:
        """What `crafts` of the recipe of `o` need of what is left (`reserve`). It is theirs
        from now on."""
        if (found := self._craft(o)) is None:
            return {}
        r, left = found
        return reserve(r, crafts, left, self.makers, self.limits, self._price(o))
