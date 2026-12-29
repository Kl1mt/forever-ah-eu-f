"""The stock while the daily plan is made (spec 07 section 6, "The goods of a craft count once").
Pure: item ids, units and the numbers of the opportunities.

A craft of the plan takes from the budget what is still to be bought for it. That is read off its
own shopping list: the units that are not held and that nothing held stands in for (`need`). A
unit is there for one craft only. Which one that is, `allocator.allocate` decides: before the
plan is made a craft gets only units that its list names, so they stay with the craft that they
were bought for. In the plan what is left helps where it can.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from functools import partial

from fah.strategy import fees
from fah.strategy.crafting import MAX_DEPTH, RecipeDef
from fah.strategy.personal import cap_crafts
from fah.strategy.planner import EPS
from fah.strategy.reagents import Limits, Makers, reserve, supply
from fah.strategy.strategies import Opportunity


@dataclass(frozen=True, slots=True)
class Need:
    """What a craft takes of the stock, and what is still to be bought for it."""

    cost: int  # of the missing units
    missing: tuple[int, ...]  # units per line of the shopping list
    goods: Mapping[int, int] = field(default_factory=dict)  # item id -> units of the stock


def _crafts(r: RecipeDef, units: int) -> int:
    """How often the shopping list makes `r` for `units` of its product (`crafting.acquire`)."""
    return math.ceil(units / r.expected_yield - EPS)


def _most(n: int, ok: Callable[[int], object]) -> int:
    """The largest number up to `n` that is `ok`, 0 when none is. What is ok for a number is ok
    for every smaller one, except where two recipes make one reagent: then `n` itself is found,
    and else a number that may be too small."""
    if n < 1 or ok(n):
        return max(0, n)
    low, high = 0, n - 1
    while low < high:
        mid = (low + high + 1) // 2
        if ok(mid):
            low = mid
        else:
            high = mid - 1
    return low


class _List:
    """A shopping list, gone through with the stock: the units that are there, those that need
    not be bought because what is made of them is there, and those that are missing."""

    def __init__(self, units: Mapping[int, int], stock: Mapping[int, int], makers: Makers) -> None:
        self.names = frozenset(units)
        self.todo = Counter(units)  # units that were not looked at yet
        self.stock = stock
        self.makers = makers
        self.goods: Counter[int] = Counter()  # taken of the stock
        self.missing: Counter[int] = Counter()

    def _hold(self, item: int, n: int) -> int:
        units = max(0, min(n, self.stock.get(item, 0) - self.goods[item]))
        if units:
            self.goods[item] += units
        return units

    def _maker(self, item: int, depth: int, stack: frozenset[int]) -> RecipeDef | None:
        """The recipe by which the list gets a reagent that it does not name."""
        if depth > MAX_DEPTH or item in stack:
            return None
        inner = stack | {item}
        for r in self.makers.get(item, ()):
            if all(i in self.names or self._maker(i, depth + 1, inner) for i, _ in r.reagents):
                return r
        return None

    def need(self, item: int, n: int, depth: int, stack: frozenset[int]) -> None:
        """`n` units for the craft. The list buys them, or it makes them of what it buys."""
        bought = min(n, self.todo[item])
        self.todo[item] -= bought
        there = self._hold(item, n)
        self.missing[item] += max(0, bought - there)
        if n > bought and (r := self._maker(item, depth, stack)):
            crafts = _crafts(r, n - max(bought, there))
            spared = _crafts(r, n - bought) - crafts
            for i, per in r.reagents:
                self.need(i, crafts * per, depth + 1, stack | {item})
            for i, per in r.reagents:
                self._spare(i, spared * per, depth + 1, stack | {item})

    def _spare(self, item: int, n: int, depth: int, stack: frozenset[int]) -> None:
        """`n` units that need not be bought: what the list makes of them is there."""
        gone = min(n, self.todo[item])
        self.todo[item] -= gone
        if n > gone and (r := self._maker(item, depth, stack)):
            for i, per in r.reagents:
                self._spare(i, _crafts(r, n - gone) * per, depth + 1, stack | {item})

    def rest(self) -> None:
        """What the list names besides: a number is rounded up (`personal.cap_crafts`), or the
        recipe was changed since."""
        for item, n in self.todo.items():
            self.missing[item] += n - self._hold(item, n)
        self.todo.clear()

    def make(self, r: RecipeDef, below: Callable[[int], Collection[int]], limits: Limits) -> None:
        """Reagents that the list buys ready made, as far as the stock has everything to make
        them. Goods for a part of a reagent save nothing."""
        for item, n in self.missing.items():
            left = {i: k for i in below(item) if (k := self.stock.get(i, 0) - self.goods[i]) > 0}
            if n < 1 or not left:
                continue
            made = _most(n, partial(self._of_stock, r, item, left=left, limits=limits))
            if used := self._of_stock(r, item, made, left, limits):
                self.missing[item] -= made
                self.goods.update(used)

    def _of_stock(
        self, r: RecipeDef, item: int, n: int, left: Mapping[int, int], limits: Limits
    ) -> Counter[int]:
        """The units of `left` that `n` units of a reagent of `r` are made of; none when they do
        not suffice."""
        steps = supply(replace(r, reagents=((item, n),)), 1, left, (), self.makers, limits).steps
        used: Counter[int] = Counter()
        for s in steps[:-1]:
            used.update(s.used)
            used[s.recipe.product] -= s.made
        return +used  # without what is made on the way


@dataclass
class Goods:
    """The goods that a user holds, as the crafts of the plan use them up."""

    held: Mapping[int, Mapping[int, int]]  # house -> item id -> units
    recipes: Mapping[int, RecipeDef]
    makers: Makers
    limits: Limits
    vendor: Mapping[int, int]  # item id -> what vendors ask
    min_profit: int = 0  # of a craft that is cut to the goods
    # of `held`, what was bought from a flip that is on offer now: it is for sale, and the row of
    # the flip has been paid with it (`allocator.allocate`)
    fresh: Mapping[int, Mapping[int, int]] = field(default_factory=dict)
    # of `held`, what is there for something else: to be sold again, or for a craft that waits.
    # A craft of the plan uses it, too, but it brings no craft into the plan
    aside: dict[int, dict[int, int]] = field(default_factory=dict)
    cut_bps: Mapping[int, int] = field(default_factory=dict)  # house -> its cut of a sale
    left: dict[int, dict[int, int]] = field(init=False)  # what no craft has
    given: dict[int, tuple[int, Mapping[int, int]]] = field(init=False)  # id(row) -> house, units
    _parts: dict[int, frozenset[int]] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        self.left = {}
        self.given = {}
        for house, units in self.held.items():
            sold = self.fresh.get(house) or {}
            self.left[house] = {i: n - sold.get(i, 0) for i, n in units.items()}

    def release(self) -> None:
        """Every unit is free again."""
        for key in list(self.given):
            self._return(key)

    def take(self, o: Opportunity, need: Need) -> None:
        """The units of `need` are for the craft `o` and for no other."""
        self._return(id(o))
        if need.goods:
            for item, n in need.goods.items():
                self.left[o.buy_house][item] -= n
            self.given[id(o)] = (o.buy_house, need.goods)

    def _return(self, key: int) -> None:
        house, units = self.given.pop(key, (0, {}))
        for item, n in units.items():
            self.left[house][item] += n

    def _stock(self, o: Opportunity, every: bool) -> dict[int, int]:
        """The units that are free or were given to the craft `o`; `every`: also those that are
        there for something else."""
        stock = dict(self.left.get(o.buy_house) or {})
        if mine := self.given.get(id(o)):
            for item, n in mine[1].items():
                stock[item] += n
        if not every:
            for item, n in (self.aside.get(o.buy_house) or {}).items():
                stock[item] = max(0, stock.get(item, 0) - n)
        return stock

    def _below(self, item: int, depth: int = 1) -> frozenset[int]:
        """All that `item` can be made of, at any depth."""
        if (known := self._parts.get(item)) is not None:
            return known
        out: set[int] = set()
        if depth <= MAX_DEPTH:
            for r in self.makers.get(item, ()):
                for i, _ in r.reagents:
                    out |= {i} | self._below(i, depth + 1)
        if depth == 1:
            self._parts[item] = frozenset(out)
        return frozenset(out)

    def need(self, o: Opportunity, own: bool = False, every: bool = True) -> Need:
        """What the craft `o` takes of the units that are free or were given to it, and what is
        still to be bought for it at the prices of its list. `own`: only units that its list
        names, no goods that stand in for others. `every`: as in `_stock`."""
        return self._need(o, self._stock(o, every), own)

    def _need(self, o: Opportunity, stock: Mapping[int, int], own: bool = False) -> Need:
        lines = o.details.get("shopping") or ()
        nothing = Need(o.buy_cost, tuple(line["qty"] for line in lines))
        r = self.recipes.get(int(o.details.get("recipe_id") or 0))
        if r is None or not stock:
            return nothing
        units: Counter[int] = Counter()
        for line in lines:
            units[int(line["item_id"])] += line["qty"]
        listed = _List(units, stock, self.makers)
        if not own:
            for item, per in r.reagents:
                listed.need(item, per * o.qty, 1, frozenset({r.product}))
        listed.rest()
        if not own:
            listed.make(r, self._below, self.limits)
        if not (goods := +listed.goods):
            return nothing
        missing = [0] * len(lines)
        saved = 0
        # of an item on two lines the cheaper one is bought first
        dear = [-line["cost"] / (line["qty"] or 1) for line in lines]
        for k in sorted(range(len(lines)), key=dear.__getitem__):
            item, qty, cost = int(lines[k]["item_id"]), lines[k]["qty"], lines[k]["cost"]
            missing[k] = n = min(qty, listed.missing[item])
            listed.missing[item] -= n
            if n < qty:
                saved += cost - (2 * cost * n + qty) // (2 * qty)  # the rest rounded half up
        return Need(max(0, o.buy_cost - saved), tuple(missing), dict(goods))

    def unused(self, price: Mapping[int, int]) -> int:
        """What the goods are worth that no craft has and that are not there for something else."""
        return sum(
            max(0, n - (self.aside.get(house) or {}).get(item, 0)) * price.get(item, 0)
            for house, units in self.left.items()
            for item, n in units.items()
        )

    def saved(self, o: Opportunity, to_buy: int) -> int:
        """What the auction house would take if the goods that are there for `o` were sold
        instead: all but those that are still to be bought for `to_buy`."""
        return fees.cut(o.buy_cost - to_buy, self.cut_bps.get(o.buy_house, 0))

    def put_aside(self, o: Opportunity) -> None:
        """The reagents of the craft `o` are there for it: it waits."""
        if (r := self.recipes.get(int(o.details.get("recipe_id") or 0))) is None:
            return  # gone since the crafts were calculated
        aside = self.aside.setdefault(o.buy_house, {})
        free = self._stock(o, every=False)
        for item, n in reserve(r, o.qty, free, self.makers, self.limits).items():
            aside[item] = aside.get(item, 0) + n

    def cut(self, o: Opportunity, room: int) -> tuple[Opportunity, Need] | None:
        """The craft `o` as often as the goods make it that are free or were given to it and not
        there for something else; what vendors sell is bought, for `room` at most. None when that
        is never, or earns less than `min_profit`; a craft with a cooldown is worth a single
        cast, as in `personal.castable`."""
        stock = self._stock(o, every=False)

        def made(crafts: int) -> tuple[Opportunity, Need] | None:
            if (some := cap_crafts(o, crafts)) is None:
                return None
            need, bill = self._need(some, stock), 0
            for line, n in zip(some.details.get("shopping") or (), need.missing, strict=True):
                if n and line["item_id"] not in self.vendor:
                    return None
                bill += n and n * self.vendor[line["item_id"]]
            return (some, replace(need, cost=bill)) if bill <= room else None

        found = made(_most(o.qty, made))
        if found is None:
            return None
        some, need = found
        if some.exp_profit < self.min_profit and not o.details.get("cooldown_s"):
            return None
        # goods that every vendor sells are no reason to make it
        return found if need.goods.keys() - self.vendor.keys() else None

    def keep(self, o: Opportunity, crafts: int, lacks: Mapping[int, int]) -> dict[int, int]:
        """The units that are kept for `o` besides those that it uses: for `crafts` more of it,
        and goods for a part of the units that its list still `lacks`, because the prices of the
        next hour can turn the list from a reagent to what it is made of."""
        r = self.recipes.get(int(o.details.get("recipe_id") or 0))
        left = self.left.get(o.buy_house)
        if r is None or not left:
            return {}
        part = replace(r, reagents=tuple(lacks.items()))
        kept = Counter(reserve(part, 1, left, self.makers, self.limits))
        kept.update(reserve(r, crafts, left, self.makers, self.limits))
        return dict(kept)
