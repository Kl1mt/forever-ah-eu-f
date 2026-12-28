"""The daily plan (spec 07 section 6): fit the active opportunities to the budget.

Pure: re-planning a partial fit goes through a callback, so the database layer decides
how to load the book and statistics again.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from fah.strategy.cooldowns import key_of
from fah.strategy.goods import Goods, Need
from fah.strategy.strategies import Opportunity

CLASS_SHARE = 0.5
FINISH_SHARE = 0.05  # of the budget: how far beyond it crafts that are begun may go

Replan = Callable[[Opportunity, int], Opportunity | None]


@dataclass(slots=True)
class Pick:
    opp: Opportunity  # what to buy (the re-planned opportunity when `replanned`)
    source: Opportunity  # the opportunity as generated
    replanned: bool = False
    charge: int = 0  # what the row takes from the budget
    need: Need | None = None  # of a craft: the goods that it has, and those that are missing


@dataclass(slots=True)
class Plan:
    budget: int
    buys: list[Pick] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    spent: int = 0  # capital committed before the plan: the cost of the stock held
    charged: int = 0  # what the plan's rows take from the budget on top of `spent`

    @property
    def used(self) -> int:
        """Budget in use: the stock held and the plan's rows, nothing counted twice."""
        return self.spent + self.charged

    @property
    def capital(self) -> int:
        return sum(p.opp.buy_cost for p in self.buys)

    @property
    def exp_profit(self) -> int:
        return sum(p.opp.exp_profit for p in self.buys)

    @property
    def cons_profit(self) -> int:
        return sum(p.opp.cons_profit for p in self.buys)


def best_per_sku_house(opps: Iterable[Opportunity]) -> list[Opportunity]:
    """Step 1: the best-scoring opportunity per (sku, buy house). Behind a craft of a shared
    cooldown the best of the others stays, too: another craft may take that cooldown."""
    rows: dict[tuple[int, int], list[Opportunity]] = {}
    for o in opps:
        rows.setdefault((o.sku_id, o.buy_house), []).append(o)
    kept: list[Opportunity] = []
    for same in rows.values():
        best = max(same, key=lambda o: o.score)
        kept.append(best)
        if best.details.get("cooldown_group"):
            others = [o for o in same if not o.details.get("cooldown_group")]
            if others:
                kept.append(max(others, key=lambda o: o.score))
    return kept


def cooldown_key(o: Opportunity) -> str | None:
    """What a craft's cooldown blocks: its group (transmutes share one cooldown, spec 08
    section 2) or its own recipe. None without a cooldown."""
    if o.strategy != "craft" or not o.details.get("cooldown_s"):
        return None
    return key_of(o.details.get("recipe_id"), o.details.get("cooldown_group"))


def cooldown_rate(o: Opportunity) -> float:
    """Conservative profit per second of cooldown, weighted by confidence as the score is:
    what decides between crafts that share a cooldown."""
    return o.cons_profit * o.confidence / (o.qty * float(o.details["cooldown_s"]))


def by_score(opps: Iterable[Opportunity]) -> list[Opportunity]:
    """The order of the walk: by score; the crafts of one shared cooldown stand together at
    the place of their best score, the one that earns most per cooldown first."""
    opps = list(opps)
    key = {id(o): cooldown_key(o) for o in opps}
    lead: dict[str, float] = {}
    for o in opps:
        if (k := key[id(o)]) is not None:
            lead[k] = max(o.score, lead.get(k, o.score))

    def place(o: Opportunity) -> tuple[float, float, int, int]:
        k = key[id(o)]
        if k is None:
            return -o.score, 0.0, o.sku_id, o.buy_house
        return -lead[k], -cooldown_rate(o), o.sku_id, o.buy_house

    return sorted(opps, key=place)


class _Walk:
    """One walk through the opportunities: the plan so far, and the room that is left."""

    def __init__(self, budget: int, spent: int, class_of: Callable[[int], int | None]) -> None:
        self.plan = Plan(budget=budget, spent=spent)
        self.room = max(0, budget - spent)
        # what crafts that are begun may go beyond the budget, less what the stock does already
        self.finish = max(0, int(budget * FINISH_SHARE) - max(0, spent - budget))
        self._class_of = class_of
        self._class_cap = int(budget * CLASS_SHARE)
        self._by_class: dict[int | None, int] = {}
        self._taken: set[int] = set()
        self._cooldowns: set[str] = set()

    def blocked(self, o: Opportunity) -> str | None:
        if o.sku_id in self._taken:
            return "sku already in the plan"
        if cooldown_key(o) in self._cooldowns:
            return "share a cooldown with a craft in the plan"
        return None

    def skip(self, reason: str) -> None:
        self.plan.skipped[reason] = self.plan.skipped.get(reason, 0) + 1

    def class_room(self, o: Opportunity) -> int:
        return self._class_cap - self._by_class.get(self._class_of(o.sku_id), 0)

    def take(self, pick: Pick) -> None:
        o = pick.source
        self.plan.buys.append(pick)
        self.plan.charged += pick.charge
        self.finish -= max(0, pick.charge - self.room)
        self.room = max(0, self.room - pick.charge)
        cls = self._class_of(o.sku_id)
        self._by_class[cls] = self._by_class.get(cls, 0) + pick.opp.buy_cost
        self._taken.add(o.sku_id)
        if (cooldown := cooldown_key(o)) is not None:
            self._cooldowns.add(cooldown)


def allocate(
    opps: Iterable[Opportunity],
    budget: int,
    class_of: Callable[[int], int | None],
    replan: Replan | None = None,
    spent: int = 0,
    paid: Callable[[Opportunity], int] | None = None,
    goods: Goods | None = None,
) -> Plan:
    """Walk the opportunities by score; take each that fits the remaining budget with its
    item class at no more than half the budget; re-plan one that does not fit with the
    quantity that fits. A sku is bought once. `spent`: capital already committed (the
    cost of the stock held). `paid`: the part of `spent` that bought from an
    opportunity's own book; the row takes only the rest of its cost from the budget, so
    a purchase just logged from a row is not counted in the stock and in the row. Of the
    crafts that share a cooldown one is taken.

    `goods`: the stock itself. A craft then takes from the budget only what is still to be
    bought for it. The walk is made twice, first with the goods that each shopping list names,
    then with all that no craft of the first walk claims: so a craft does not lose its goods to
    another one. A craft that is begun (at least half of its cost is there) is finished: it may
    go beyond the budget by `FINISH_SHARE` of it, and of its class it takes only what is still
    to be bought. If that is too much, it is made as often as its goods allow; so is one with a
    cooldown, which another craft would take. The others that do not fit are made of what is
    left over in the end."""
    cands = by_score(best_per_sku_house(opps))
    planned: dict[tuple[int, int], Opportunity | None] = {}

    def resized(o: Opportunity, room: int) -> Opportunity | None:
        if room < 1 or replan is None:
            return None
        if (id(o), room) not in planned:  # both walks often ask the same
            planned[id(o), room] = replan(o, room)
        r = planned[id(o), room]
        return r if r is not None and r.buy_cost <= room else None

    def craft(w: _Walk, o: Opportunity, stock: Goods, own: bool) -> bool:
        """Takes the craft `o` whole, or as often as its goods make it when it is begun or has a
        cooldown."""
        need = stock.need(o, own, every=False)
        begun = not own and 2 * need.cost <= o.buy_cost
        room, class_cost = w.room, o.buy_cost
        if begun:
            room, class_cost = room + w.finish, need.cost
        if need.cost <= room and class_cost <= max(0, w.class_room(o)):
            need = stock.need(o, own)
            stock.take(o, need)
            w.take(Pick(o, o, charge=need.cost, need=need))
            return True
        return not own and (begun or cooldown_key(o) is not None) and cut(w, o, stock)

    def cut(w: _Walk, o: Opportunity, stock: Goods) -> bool:
        made = stock.cut(o, w.room)
        if made is None:
            return False
        some, need = made
        stock.take(o, need)
        w.take(Pick(some, o, some is not o, charge=need.cost, need=need))
        return True

    def walk(own: bool = False) -> tuple[_Walk, list[Opportunity]]:
        """The walk, and the crafts that did not fit. `own`: each craft with nothing but the
        goods that its list names."""
        w = _Walk(budget, spent, class_of)
        unfit = []
        for o in cands:
            if reason := w.blocked(o):
                w.skip(reason)
            elif goods is not None and o.strategy == "craft":
                if not craft(w, o, goods, own):
                    unfit.append(o)
            else:
                credit = max(0, paid(o)) if paid is not None else 0
                room = min(w.room + credit, w.class_room(o))
                r = o if o.buy_cost <= room else resized(o, room)
                if r is None:
                    w.skip("does not fit")
                else:
                    w.take(Pick(r, o, r is not o, charge=max(0, r.buy_cost - credit)))
        return w, unfit

    if goods is None:
        return walk()[0].plan

    def most_held(crafts: list[Opportunity]) -> list[Opportunity]:
        """The one first for whose goods the most was paid: it is what they were bought for."""
        return sorted(crafts, key=lambda o: goods.need(o, True, False).cost - o.buy_cost)

    _, unfit = walk(own=True)
    # a craft that is begun but did not fit any more has its goods, too
    for o in most_held(unfit):
        if 2 * (need := goods.need(o, True, False)).cost <= o.buy_cost:
            goods.take(o, need)
    w, unfit = walk()
    goods.release([id(p.source) for p in w.plan.buys])
    for o in most_held(unfit):
        if w.blocked(o) or not cut(w, o, goods):
            w.skip("does not fit")
    return w.plan
