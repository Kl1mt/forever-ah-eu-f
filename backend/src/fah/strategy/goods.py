"""The stock while the daily plan is made (spec 07 section 6, "The goods of a craft count once").
Pure: item ids, units and the numbers of the opportunities.

A craft of the plan takes from the budget what is still to be bought for it. That is read off its
own shopping list: the units that are not held and that nothing held stands in for (`need`). A
unit is there for one craft only. Which one that is, `allocator.allocate` decides: before the
plan is made a craft gets only units that its list names, so they stay with the craft that they
were bought for. In the plan what is left helps where it can.

The plan is made as if the crafts that were logged since its prices had not been made yet
(`Crafted`). Then its rows take the goods that are really there (`settle`). When goods that it
counted on went into something else, a second plan is made of those that are there.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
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
    short: bool = False  # the list and the stock are not enough: a list that was cut


Units = Mapping[int, Mapping[int, int]]  # house -> item id -> units
Stock = dict[int, Counter[int]]
# Of the plan: as it is offered, as planned, its goods, and how many crafts were off it already
Row = tuple[Opportunity, Opportunity, Need, int]
Rest = dict[int, tuple[Opportunity, Need] | None]  # by id(row as offered) what is left to do of it


@dataclass(frozen=True, slots=True)
class Crafted:
    """What the user crafted since the prices."""

    # what went into the crafts, but for `fresh`, what vendors sold with them, and what was itself
    # made since the prices
    used: Units
    made: Units  # what was made and is still there
    aside: Units = field(default_factory=dict)  # of `used` what was there to be sold again
    fresh: Units = field(default_factory=dict)  # units of the flips that are on offer now
    bought: int = 0  # what vendors were paid with the crafts


@dataclass(frozen=True, slots=True)
class Done:
    """What was made of the product of a row since its prices."""

    crafts: int
    units: int  # what the row counts on of them: no more than the expected yield
    sold: int = 0  # of all that they gave, what is neither there nor in another craft


def _copy(units: Stock) -> Stock:
    return {house: n.copy() for house, n in units.items()}


def lacks(o: Opportunity, need: Need) -> Counter[int]:
    """What is still to be bought for `o`, by item id."""
    units: Counter[int] = Counter()
    for line, n in zip(o.details["shopping"], need.missing, strict=True):
        units[line["item_id"]] += n
    return units


def _crafts(r: RecipeDef, units: int) -> int:
    """How often the shopping list makes `r` for `units` of its product (`crafting.acquire`)."""
    return math.ceil(units / r.expected_yield - EPS)


def _most(n: int, ok: Callable[[int], object]) -> int:
    """The largest number up to `n` that is `ok`, 0 when none is. What is ok for a number is ok
    for every smaller one, except where two recipes make one reagent, or one makes several at a
    time and takes several units of something that vendors sell: then `n` itself is found, and
    else a number that may be too small."""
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
        self.short = False  # something is needed that is neither there nor on the list

    def _hold(self, item: int, n: int) -> int:
        units = min(n, self.stock.get(item, 0) - self.goods[item])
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

    def go(self, r: RecipeDef, crafts: int) -> None:
        """Everything that `crafts` of `r` take."""
        for item, per in r.reagents:
            self.need(item, per * crafts, 1, frozenset({r.product}))

    def need(self, item: int, n: int, depth: int, stack: frozenset[int]) -> None:
        """`n` units for the craft. The list buys them, or it makes them of what it buys."""
        bought = min(n, self.todo[item])
        self.todo[item] -= bought
        there = self._hold(item, n)
        self.missing[item] += max(0, bought - there)
        more = n - max(bought, there)
        if more < 1:
            return
        if (r := self._maker(item, depth, stack)) is None:
            self.short = True
            return
        for i, per in r.reagents:
            self.need(i, _crafts(r, more) * per, depth + 1, stack | {item})

    def rest(self) -> None:
        """What the list names besides: a number is rounded up (`personal.cap_crafts`), or the
        recipe was changed since."""
        for item, n in self.todo.items():
            self.missing[item] += n - self._hold(item, n)

    def make(self, r: RecipeDef, limits: Limits) -> None:
        """Reagents that the list buys ready made, as far as the stock has everything to make
        them. Goods for a part of a reagent save nothing."""
        for item, n in self.missing.items():
            if n < 1 or not self.makers.get(item):
                continue
            left = {i: k for i, have in self.stock.items() if (k := have - self.goods[i]) > 0}
            of_stock = partial(self._of_stock, r, item, left=left, limits=limits)
            if of_stock(1):
                made = _most(n, of_stock)
                self.missing[item] -= made
                self.goods.update(of_stock(made))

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

    held: Units
    recipes: Mapping[int, RecipeDef]
    makers: Makers
    limits: Limits
    vendor: Mapping[int, int]  # item id -> what vendors ask
    min_profit: int = 0  # of a craft that is cut to the goods
    # of `held`, what was bought from a flip that is on offer now: it is for sale, and the row of
    # the flip has been paid with it (`allocator.allocate`)
    fresh: Units = field(default_factory=dict)
    # of `held`, what was bought to be sold again. It brings no craft into the plan, and goes into
    # one only instead of a purchase (`complete`)
    aside: Units = field(default_factory=dict)
    # crafts that wait for their cooldown: what no craft of the plan claimed is there for them, in
    # the same way as `aside`
    waits: Sequence[Opportunity] = ()
    cut_bps: Mapping[int, int] = field(default_factory=dict)  # house -> its cut of a sale
    # The plan is made as if this had not been crafted yet (`release`), and its rows then take the
    # goods that are really there (`settle`)
    crafted: Crafted | None = None
    done: Mapping[int, Done] = field(default_factory=dict)  # id(row) -> what was made of it
    # id(row) -> how many fewer crafts the cooldown allows than at the time of the prices
    casts: Mapping[int, int] = field(default_factory=dict)
    left: Stock = field(init=False)  # what no craft has
    later: Stock = field(init=False)  # of it, what is there for `waits`
    made: Stock = field(init=False)  # of it, what was made of the rows since the prices, to sell
    given: dict[int, tuple[int, Mapping[int, int]]] = field(init=False)  # id(row) -> house, units
    bought: int = field(init=False)  # what vendors were paid with crafts that count as not made
    # The stock without `fresh`, and of it what is `aside`: as it is, and as if nothing had been
    # crafted since the prices
    _now: tuple[Stock, Stock] = field(init=False)
    _then: tuple[Stock, Stock] = field(init=False)
    _second: bool = field(init=False)  # goods are gone, and this is the second plan (`_again`)
    _finished: dict[int, int] = field(init=False)  # id(row of the first one) -> crafts made of it
    _sold: Stock = field(init=False)  # what these made and is there to be sold
    _went_in: Stock = field(init=False)  # what went into crafts since the prices
    _made: Stock = field(init=False)  # what these made and is still there
    _aside: Stock = field(init=False)
    _rare: set[tuple[int, int]] = field(init=False)  # house and item of `made`: with a cooldown
    _parts: dict[int, set[int]] = field(init=False)  # recipe id -> all that can go into it

    def __post_init__(self) -> None:
        def sums(more: Units, less: Units, start: Units = self.held) -> Stock:
            add = {h: Counter(units) + Counter(more.get(h, {})) for h, units in start.items()}
            return {h: units - Counter(less.get(h, {})) for h, units in add.items()}

        c = self.crafted or Crafted({}, {})
        own = sums({}, self.fresh)
        aside = {house: Counter(self.aside.get(house, {})) for house in own}
        self._now = own, aside
        self._then = sums(c.used, c.made, own), sums(c.aside, {}, aside)
        self._second, self._finished, self.bought = False, {}, c.bought
        self._rare = set()
        self._went_in = {house: Counter(c.used.get(house, {})) for house in own}
        self._made = {house: Counter(c.made.get(house, {})) for house in own}
        self._parts = {}
        self.release()

    def _start(self, units: Stock, aside: Stock) -> None:
        self.left = _copy(units)
        self.later = {house: Counter() for house in units}
        self.made = {house: Counter() for house in units}
        self.given = {}
        self._aside = aside

    def release(self) -> None:
        """Every unit is free, as if nothing had been crafted since the prices. For the second plan
        the stock is as it is."""
        self._start(*self._then)

    def wait(self) -> None:
        """Of the units that are free, each craft that waits puts its reagents aside."""
        self.later = {house: Counter() for house in self.left}
        for o in self.waits:
            if r := self.recipes.get(int(o.details.get("recipe_id") or 0)):
                units = reserve(r, o.qty, dict(self._stock(o)), self.makers, self.limits)
                self.later[o.buy_house].update(units)

    def take(self, o: Opportunity, need: Need) -> None:
        """The units of `need` are for the craft `o` and for no other."""
        self._return(id(o))
        for item, n in need.goods.items():
            self.left[o.buy_house][item] -= n
        self.given[id(o)] = (o.buy_house, need.goods)

    def free(self, o: Opportunity) -> None:
        """The units of the craft `o` are free again."""
        self._return(id(o))

    def over(self, o: Opportunity, planned: Opportunity) -> bool:
        """Whether nothing is left to do of `planned`, a row `o` with a cooldown."""
        if self._second:
            return self._left(o, planned) is None
        return self._split(o, planned, 0, Counter())[1] is None

    def off(self, o: Opportunity) -> int:
        """In the second plan: how many crafts of the offer `o` were made that the first one did
        not have."""
        if not self._second:
            return 0
        made = self._split(o, o, 0, self._made[o.buy_house])[0]
        return (made.qty if made else 0) - self._finished.get(id(o), 0)

    def _to_do(self, o: Opportunity, planned: Opportunity) -> Opportunity | None:
        """The crafts of `planned` that need goods: all of them, as if none had been made. In the
        second plan those are done that were made of the first one's row, and no others."""
        return cap_crafts(planned, planned.qty - self._finished.get(id(o), 0))

    def _left(self, o: Opportunity, planned: Opportunity) -> Opportunity | None:
        """What is left to do of `planned`, a row `o` of the second plan."""
        crafts = min(planned.qty, o.qty - self.off(o)) - self._finished.get(id(o), 0)
        if o.details.get("cooldown_s"):
            crafts = min(crafts, o.qty - self.casts.get(id(o), 0))
        return cap_crafts(planned, crafts)

    def settle(self, rows: Sequence[Row]) -> Rest | None:
        """What is left to do of the rows of the plan, with the goods that are really there. What
        was made of a row's product is for sale and comes off the row, unless another craft takes
        it. None when goods are gone that nothing makes up for: they went into something else,
        and a second plan is to be made of what is there. There its rows have their goods."""
        if self._second:
            return self._as_planned(rows)
        self._start(*self._now)
        made, sale = _copy(self._made), self._sale(rows)
        in_turn = self._in_turn(rows)
        self._keep(in_turn, made, sale)
        rest, own, bought = self._fill(in_turn, made)
        for o, *_ in rows:
            if done := self.done.get(id(o)):
                house, item = o.buy_house, self._product(o)
                for_sale = max(0, o.details["units"] - done.sold)
                self.made[house][item] = min(made[house][item], for_sale)
                if o.details.get("cooldown_s"):
                    self._rare.add((house, item))
        for o, *_ in rows:
            if got := rest[id(o)]:
                rest[id(o)] = got[0], self.complete(o, *got)
        if not self._lost(rows, rest, own, bought):
            return rest
        self._again(rows, sale)
        return None

    def _again(self, rows: Sequence[Row], sale: Stock) -> None:
        """From now on it is the second plan. The finished crafts of the `rows` of the first one
        need no more goods, and what they made is for `sale`."""
        for o, planned, _, off in rows:
            if crafted := self._split(o, planned, off, self._made[o.buy_house])[0]:
                self._finished[id(o)] = crafted.qty
        self._second, self._sold, self.bought = True, sale, 0
        self._then = {h: units - sale[h] for h, units in self._now[0].items()}, self._now[1]

    def _as_planned(self, rows: Sequence[Row]) -> Rest:
        """What is left to do of the rows of the second plan, with the goods that they have."""
        for house, units in self._sold.items():
            self.left[house].update(units)
            self.made[house] = units.copy()
        rest: Rest = {}
        for o, planned, need, _ in rows:
            self.free(o)
            rest[id(o)] = None
            if some := self._left(o, planned):
                rest[id(o)] = some, (now := self._need(some, need.goods))
                self.take(o, now)
        for o, *_ in rows:
            if got := rest[id(o)]:
                rest[id(o)] = got[0], self._complete(o, *got)
        return rest

    def _sale(self, rows: Sequence[Row]) -> Stock:
        """What was made of the rows and is there to be sold."""
        sale: Stock = {house: Counter() for house in self._made}
        for o, planned, *_ in rows:
            if done := self.done.get(id(o)):
                units = Counter({self._product(o): planned.details["units"] - done.sold})
                sale[o.buy_house] += units & self._made[o.buy_house]
        return sale

    def _keep(self, rows: Sequence[Row], made: Stock, sale: Stock) -> None:
        """Each row keeps what is left of the units that the plan gave it, for the crafts that are
        still to do. What was `made` and is not for `sale` takes the place of the units that went
        into it."""
        went_in = _copy(self._went_in)
        for o, planned, _, off in rows:
            house = o.buy_house
            if crafted := self._split(o, planned, off, made[house])[0]:
                went_in[house] -= Counter(self._need(crafted, went_in[house]).goods)
        for o, planned, need, off in rows:
            house, due, own = o.buy_house, lacks(planned, need), Counter(need.goods)
            if some := self._split(o, planned, off, made[house])[1]:
                other = Counter({i: n for i, n in own.items() if not went_in[house][i]})
                more = self._usable(o, made[house] - sale[house])
                first = self._fewest(some, due, more, other)
                own &= self.left[house] - made[house]
                made[house] -= first
                self.take(o, Need(0, (), first + self._fewest(some, due, own, first)))

    def _fill(self, rows: Sequence[Row], made: Stock) -> tuple[Rest, dict[int, Counter[int]], int]:
        """Each row takes what nobody needs, and then what was `made`, until it lacks no more than
        in the plan. Returned with what is left to do: the units that the plan gave to each row
        for that, and what the finished crafts had to buy at the prices of the plan."""
        rest: Rest = {}
        planned_for: dict[int, Counter[int]] = {}
        went_in, bought = _copy(self._went_in), 0
        for o, planned, need, off in rows:
            house, due, own = o.buy_house, lacks(planned, need), Counter(need.goods)
            crafted, some = self._split(o, planned, off, made[house])
            if crafted:
                used = self._need(crafted, went_in[house])
                went_in[house] -= Counter(used.goods)
                bought += used.cost
                own -= Counter(self._need(crafted, own).goods)
            planned_for[id(o)] = own
            if some is None:
                rest[id(o)] = None
                continue
            mine = Counter(self.given[id(o)][1] if id(o) in self.given else {})
            left = self._usable(o, self.left[house] - made[house])
            mine += self._fewest(some, due, left, mine)
            more = self._fewest(some, due, self._usable(o, made[house]), mine)
            made[house] -= more
            now = self._need(some, mine + more)
            self.take(o, now)
            rest[id(o)] = some, now
        return rest, planned_for, bought

    def _lost(
        self,
        rows: Sequence[Row],
        rest: Rest,
        own: Mapping[int, Counter[int]],
        cost: int,
    ) -> bool:
        """Whether the rows together lack more of something than in the plan, and it costs more,
        with the `cost` of what the finished crafts had to buy: then goods that the plan counted on
        are gone."""
        more: Stock = {house: Counter() for house in self._went_in}
        gone: Stock = {house: Counter() for house in self._went_in}
        for o, planned, need, _ in rows:
            house, due = o.buy_house, lacks(planned, need)
            more[house].subtract(due)
            cost -= need.cost
            if got := rest[id(o)]:
                some, now = got
                mine = Counter(now.goods)
                more[house].update(lacks(some, now))
                cost += now.cost
                gone[house] += self._fewest(some, due, own[id(o)] - mine, mine)
        return cost > 0 and any(gone.values()) and any(+units for units in more.values())

    def _split(
        self, o: Opportunity, planned: Opportunity, off: int, new: Counter[int]
    ) -> tuple[Opportunity | None, Opportunity | None]:
        """Of the crafts of a row those that are made when no craft takes the `new` units, and those
        that are still to do: what its cooldown allows, if it has one."""
        made, left = 0, planned.qty
        if done := self.done.get(id(o)):
            units = min(done.units, done.sold + new[self._product(o)])
            made = units * done.crafts // done.units
        if o.details.get("cooldown_s"):
            made = max(0, done.crafts - off) if done else 0
            left = o.qty - self.casts.get(id(o), 0)
        return cap_crafts(planned, made), cap_crafts(planned, min(left, planned.qty - made))

    def _fewest(
        self, o: Opportunity, due: Counter[int], more: Counter[int], stock: Counter[int]
    ) -> Counter[int]:
        """The fewest units of `more` with which the craft `o`, that has the `stock`, is as close
        to lacking only what is `due` as with all of them."""

        def lost(units: Counter[int]) -> int:
            return (lacks(o, self._need(o, stock + units)) - due).total()

        if not more or not (none := lost(Counter())) or (least := lost(more)) == none:
            return Counter()
        some = Counter(self._need(o, stock + more).goods) - stock
        for item in sorted(some, key=lambda i: (i in self.makers, i)):  # what is made comes last

            def too_few(n: int, item: int = item) -> bool:
                units = some.copy()
                units[item] = n
                return lost(units) > least

            some[item] = 1 + _most(some[item] - 1, too_few) if too_few(0) else 0
        return +some

    def _product(self, o: Opportunity) -> int:
        r = self.recipes.get(int(o.details.get("recipe_id") or 0))
        return r.product if r else 0

    def _in_turn(self, rows: Sequence[Row]) -> list[Row]:
        """The rows in the order in which they take the goods. One of which something was made
        comes after the others, and after all that can use its product: what they take of it is
        to be made again."""
        out = [row for row in rows if id(row[0]) not in self.done]
        made = [row for row in rows if id(row[0]) in self.done]
        seen: set[int] = set()

        def visit(row: Row) -> None:
            o = row[0]
            if id(o) in seen:
                return
            seen.add(id(o))
            for other in made:
                user = other[0]
                if user.buy_house == o.buy_house and self._product(o) in self._uses(user):
                    visit(other)
            out.append(row)

        for row in made:
            visit(row)
        return out

    def complete(self, o: Opportunity, planned: Opportunity, need: Need) -> Need:
        """The `need` of `planned`, what the plan has of the row `o`, with whatever is left in
        place of what would have to be bought, also when it is there for something else: but not
        what was made of a row that could make it again. The craft gives up none of its own goods
        for that."""
        some = self._to_do(o, planned)
        return self._complete(o, some, need) if some else need

    def _complete(self, o: Opportunity, some: Opportunity, need: Need) -> Need:
        house, mine = self.given[id(o)]
        made = {i: n for i, n in self.made[house].items() if (house, i) not in self._rare}
        stock, left = Counter(mine), self._without(self._free(o), house, {house: made})

        def keeps(item: int, n: int) -> bool:
            goods = self._need(some, stock + Counter({item: n})).goods
            return all(goods.get(i, 0) >= k for i, k in need.goods.items())

        whole = self._need(some, stock + left)
        if whole.cost >= need.cost:
            return need
        for item in sorted(whole.goods.keys() & left.keys()):
            stock[item] += _most(left[item], partial(keeps, item))
        need = self._need(some, stock)
        self.take(o, need)
        return need

    def for_log(self, o: Opportunity, crafts: int) -> Counter[int]:
        """The units that go into `crafts` of the row `o` when the user logs them: those that the
        plan gave it. A reagent that they would be made into on the way, and that another row has
        ready made, is taken from that one: it gets the goods for it."""
        house, mine = self.given[id(o)]
        if (r := self.recipes.get(int(o.details["recipe_id"]))) is None:
            return Counter(mine)
        steps = supply(r, crafts, mine, self.vendor, self.makers, self.limits).steps
        on_the_way, others = Counter[int](), Counter[int]()
        for step in steps[:-1]:  # a reagent can come at two levels
            on_the_way[step.recipe.product] += step.made
        for key, (where, units) in self.given.items():
            if where == house and key != id(o):
                others.update(units)
        return Counter(mine) + (on_the_way & others)

    def _return(self, key: int) -> None:
        house, units = self.given.pop(key, (0, {}))
        for item, n in units.items():
            self.left[house][item] += n

    def _uses(self, o: Opportunity) -> set[int]:
        """Every item that can go into the craft `o`: the bags can hold hundreds of others."""
        rid = int(o.details.get("recipe_id") or 0)
        if (known := self._parts.get(rid)) is None:
            known = self._parts[rid] = set()
            todo = [self.recipes[rid]] if rid in self.recipes else []
            while todo:
                for item, _ in todo.pop().reagents:
                    if item not in known:
                        known.add(item)
                        todo += self.makers.get(item, ())
        return known.union(line["item_id"] for line in o.details.get("shopping") or ())

    def _usable(self, o: Opportunity, units: Counter[int]) -> Counter[int]:
        """Those of the `units` that can go into the craft `o`."""
        return Counter({i: units[i] for i in self._uses(o) if units[i] > 0})

    def _free(self, o: Opportunity) -> Counter[int]:
        """What no craft has, of all that can go into the craft `o`."""
        return self._usable(o, self.left.get(o.buy_house, Counter()))

    @staticmethod
    def _without(units: Counter[int], house: int, *others: Units) -> Counter[int]:
        for other in others:
            units.subtract({i: n for i, n in other.get(house, {}).items() if i in units})
        return +units

    def _stock(self, o: Opportunity) -> Counter[int]:
        """The units that are free and not there for something else, and those of the craft `o`."""
        stock = self._without(self._free(o), o.buy_house, self._aside, self.later)
        if mine := self.given.get(id(o)):
            stock.update(mine[1])
        return stock

    def need(self, o: Opportunity, own: bool = False, some: Opportunity | None = None) -> Need:
        """What the craft `o`, or only `some` of it, takes of its own units and of those that are
        free and not there for something else, and what is still to be bought for it at the prices
        of its list. `own`: only units that its list names, none that stand in for others."""
        return self._still(o, some or o, self._stock(o), own)

    def _still(
        self, o: Opportunity, planned: Opportunity, stock: Mapping[int, int], own: bool = False
    ) -> Need:
        """The need of what is to be made of `planned`."""
        if (some := self._to_do(o, planned)) is None:
            return Need(0, (0,) * len(planned.details.get("shopping") or ()))
        return self._need(some, stock, own)

    def _need(self, o: Opportunity, stock: Mapping[int, int], own: bool = False) -> Need:
        lines = o.details.get("shopping") or ()
        r = self.recipes.get(int(o.details.get("recipe_id") or 0))
        if r is None or not stock:
            return Need(o.buy_cost, tuple(line["qty"] for line in lines))
        units: Counter[int] = Counter()
        for line in lines:
            units[int(line["item_id"])] += line["qty"]
        listed = _List(units, stock, self.makers)
        if not own:
            whole = _List(units, {}, self.makers)
            for one in (listed, whole):
                one.go(r, o.qty)
            listed.todo = whole.todo  # what the list names besides
        listed.rest()
        if not own:
            listed.make(r, self.limits)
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
        return Need(max(0, o.buy_cost - saved), tuple(missing), dict(listed.goods), listed.short)

    def saved(self, o: Opportunity, to_buy: int) -> int:
        """What the auction house would take if the goods that are there for `o` were sold
        instead: all but those that are still to be bought for `to_buy`."""
        return fees.cut(o.buy_cost - to_buy, self.cut_bps.get(o.buy_house, 0))

    def cut(self, o: Opportunity, room: int, crafts: int) -> tuple[Opportunity, Need] | None:
        """The craft `o` as often as the goods make it that are free or were given to it and not
        there for something else, up to `crafts` times; what vendors sell is bought, for `room` at
        most. None when that is never, or earns less than `min_profit`; a craft with a cooldown is
        worth a single cast, as in `personal.castable`."""
        stock = self._stock(o)

        def made(crafts: int) -> tuple[Opportunity, Need] | None:
            if (some := cap_crafts(o, crafts)) is None:
                return None
            need = self._still(o, some, stock)
            lines = zip(some.details["shopping"], need.missing, strict=True)
            if any(n and line["item_id"] not in self.vendor for line, n in lines):
                return None
            return None if need.short or need.cost > room else (some, need)

        found = made(_most(crafts, made))
        if found is None:
            return None
        some, need = found
        if some.exp_profit < self.min_profit and not o.details.get("cooldown_s"):
            return None
        # goods that every vendor sells are no reason to make it
        begun = need.goods.keys() - self.vendor.keys() or id(o) in self._finished
        return found if begun else None

    def keep(self, o: Opportunity, crafts: int, lacks: Mapping[int, int]) -> dict[int, int]:
        """The units that are kept for `o` besides those that it uses: for `crafts` more of it,
        and goods for a part of the units that its list still `lacks`, because the prices of the
        next hour can turn the list from a reagent to what it is made of."""
        r = self.recipes.get(int(o.details.get("recipe_id") or 0))
        left = dict(self._without(self._free(o), o.buy_house, self.made))
        if r is None or not left:
            return {}
        part = replace(r, reagents=tuple(lacks.items()))
        kept = Counter(reserve(part, 1, left, self.makers, self.limits))
        kept.update(reserve(r, crafts, left, self.makers, self.limits))
        for item, n in kept.items():
            self.left[o.buy_house][item] -= n
        return dict(kept)
