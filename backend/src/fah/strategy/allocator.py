"""The daily plan (spec 07 section 6): fit the active opportunities to the budget.

Pure: re-planning a partial fit goes through a callback, so the database layer decides
how to load the book and statistics again.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from operator import attrgetter

from fah.strategy.cooldowns import key_of
from fah.strategy.goods import Goods, Need, Rest
from fah.strategy.personal import cap_crafts
from fah.strategy.strategies import Opportunity

CLASS_SHARE = 0.5
FINISH_SHARE = 0.05  # of the budget: how far beyond it crafts that are begun may go

Replan = Callable[[Opportunity, int], Opportunity | None]
Rank = Callable[[Opportunity], float]
SCORE: Rank = attrgetter("score")


@dataclass(slots=True)
class Pick:
    opp: Opportunity  # what to buy (the re-planned opportunity when `replanned`)
    source: Opportunity  # the opportunity as generated
    replanned: bool = False
    charge: int = 0  # what the row takes from the budget
    need: Need | None = None  # of a craft: the goods that it has, and those that are missing
    done: int = 0  # crafts that are off it, because they were made or their cooldown is used


@dataclass(slots=True)
class Plan:
    budget: int
    buys: list[Pick] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    spent: int = 0  # capital committed before the plan: the cost of the stock held

    @property
    def charged(self) -> int:
        """What the plan's rows take from the budget on top of `spent`."""
        return sum(p.charge for p in self.buys)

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


def best_per_sku_house(opps: Iterable[Opportunity], score: Rank = SCORE) -> list[Opportunity]:
    """Step 1: the best-scoring opportunity per (sku, buy house). Behind a craft of a shared
    cooldown the best of the others stays, too: another craft may take that cooldown."""
    rows: dict[tuple[int, int], list[Opportunity]] = {}
    for o in opps:
        rows.setdefault((o.sku_id, o.buy_house), []).append(o)
    kept: list[Opportunity] = []
    for same in rows.values():
        best = max(same, key=score)
        kept.append(best)
        if best.details.get("cooldown_group"):
            others = [o for o in same if not o.details.get("cooldown_group")]
            if others:
                kept.append(max(others, key=score))
    return kept


def cooldown_key(o: Opportunity) -> str | None:
    """What a craft's cooldown blocks: its group (transmutes share one cooldown, spec 08
    section 2) or its own recipe. None without a cooldown."""
    if o.strategy != "craft" or not o.details.get("cooldown_s"):
        return None
    return key_of(o.details.get("recipe_id"), o.details.get("cooldown_group"))


def cooldown_rate(o: Opportunity, saved: int = 0) -> float:
    """Conservative profit per second of cooldown, weighted by confidence as the score is:
    what decides between crafts that share a cooldown. `saved`: what would be lost if the goods
    that are held for the craft were sold instead."""
    return (o.cons_profit + saved) * o.confidence / (o.qty * float(o.details["cooldown_s"]))


def by_score(
    opps: Iterable[Opportunity], score: Rank = SCORE, rate: Rank = cooldown_rate
) -> list[Opportunity]:
    """The order of the walk: by score; the crafts of one shared cooldown stand together at
    the place of their best score, the one that earns most per cooldown first."""
    opps = list(opps)
    shared: dict[str | None, list[Opportunity]] = {}
    for o in opps:
        shared.setdefault(cooldown_key(o), []).append(o)
    shared.pop(None, None)
    # with goods in stock only the first one moves the others along: it is the one to be made
    lead = {k: max(score(max(same, key=rate)), *map(SCORE, same)) for k, same in shared.items()}

    def place(o: Opportunity) -> tuple[float, float, int, int]:
        k = cooldown_key(o)
        if k is None:
            return -score(o), 0.0, o.sku_id, o.buy_house
        return -lead[k], -rate(o), o.sku_id, o.buy_house

    return sorted(opps, key=place)


class _Walk:
    """One walk through the opportunities: the plan so far, and the room that is left."""

    def __init__(self, budget: int, spent: int, class_of: Callable[[int], int | None]) -> None:
        self.plan = Plan(budget=budget, spent=spent)
        self.room = max(0, budget - spent)
        # what a craft that is begun may go beyond the budget, less what the stock does already
        self.finish = max(0, int(budget * FINISH_SHARE) - max(0, spent - budget))
        self._class_of = class_of
        self._class_cap = int(budget * CLASS_SHARE)
        self._by_class: dict[int | None, int] = {}
        self._taken: set[int] = set()
        self._cooldowns: set[str] = set()

    def blocked(self, o: Opportunity) -> str | None:
        if self.has(o):
            return "sku already in the plan"
        if cooldown_key(o) in self._cooldowns:
            return "share a cooldown with a craft in the plan"
        return None

    def has(self, o: Opportunity) -> bool:
        return o.sku_id in self._taken

    def skip(self, reason: str) -> None:
        self.plan.skipped[reason] = self.plan.skipped.get(reason, 0) + 1

    def class_room(self, o: Opportunity) -> int:
        return self._class_cap - self._by_class.get(self._class_of(o.sku_id), 0)

    def take(self, pick: Pick) -> None:
        o = pick.source
        self.plan.buys.append(pick)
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
    bought for it, and is ranked by that: the more of it is held, the earlier it comes. A walk
    before the one that makes the plan hands the goods out to the crafts whose lists name them, so
    that a craft does not lose them to one that could use them, too. To finish a craft of which at
    least half of the cost is there the plan may go beyond the budget by `FINISH_SHARE` of it.
    A craft that does not fit is made as often as the goods allow that no other claimed.
    For the ranking there are three guesses whom the goods were bought for: the crafts that the
    plain score takes within the budget and without goods that stand in for others, before those
    that need what may go beyond it; those that it takes with such goods and with what may go
    beyond the budget; or each craft that needs them. Each is corrected until every craft stands
    where the goods bring it that it gets. Another one than the first makes the plan when its
    crafts use goods that the first leaves over, more in all, and it earns no less. All that is
    done as if nothing had been crafted since the prices, so a craft that is logged changes
    nothing in the plan. At the end what was made comes off its row, and the rows take the goods
    that are really there. When goods went into something else, the plan is made once more, of
    those that are there (`Goods.settle`)."""
    opps = list(opps)
    planned: dict[tuple[int, int], Opportunity | None] = {}

    def resized(o: Opportunity, room: int) -> Opportunity | None:
        if room < 1 or replan is None:
            return None
        if (id(o), room) not in planned:  # the walks often ask the same
            planned[id(o), room] = replan(o, room)
        r = planned[id(o), room]
        return r if r is not None and r.buy_cost <= room else None

    def trade(w: _Walk, o: Opportunity) -> Pick | None:
        credit = max(0, paid(o)) if paid is not None and o.strategy != "craft" else 0
        room = min(w.room + credit, w.class_room(o))
        r = o if o.buy_cost <= room else resized(o, room)
        if r is None:
            return None
        return Pick(r, o, r is not o, charge=max(0, r.buy_cost - credit))

    def craft(
        w: _Walk, o: Opportunity, stock: Goods, own: bool, strict: bool = False, off: int = 0
    ) -> Pick | None:
        """`off`: how many crafts the cooldown does not allow any more."""
        if (some := cap_crafts(o, o.qty - off)) is None:
            return None
        need = stock.need(o, own=strict, some=some)
        room = w.room + w.finish if 2 * need.cost <= some.buy_cost else w.room
        if need.cost > room or some.buy_cost > w.class_room(o):
            off = max(off, stock.off(o))
            if own or (made := stock.cut(o, w.room, o.qty - off)) is None:
                return None
            some, need = made
        stock.take(o, stock.need(o, own=True, some=some) if own else need)
        return Pick(some, o, some.qty < o.qty - off, charge=need.cost, need=need, done=off)

    def walk(
        cands: Iterable[Opportunity], own: bool = False, strict: bool = False, within: bool = False
    ) -> _Walk:
        """`own`: only crafts that fit, each with nothing but the goods that its list names.
        `strict`: they fit without goods that stand in for others. `within`: those that fit only
        beyond the budget come after all others."""
        # what a log bought from vendors is in the cost of what was made
        w = _Walk(budget, spent - (goods.bought if goods is not None else 0), class_of)
        over: set[str | None] = set()  # cooldowns whose craft in the plan is all done
        left: list[tuple[Opportunity, str | None]] = []  # and why; None: its cooldown is `over`

        def leave_out(o: Opportunity) -> None:
            left.append((o, w.blocked(o) or "does not fit"))
            if goods is not None:
                goods.free(o)  # what it claimed is there for the crafts that follow

        def go(cands: Iterable[Opportunity], left_out: Callable[[Opportunity], None]) -> None:
            for o in cands:
                if w.blocked(o):
                    pick = None
                elif goods is not None and o.strategy == "craft":
                    pick = craft(w, o, goods, own, strict)
                else:
                    pick = trade(w, o)
                if pick is not None:
                    w.take(pick)
                    if goods is not None and (key := cooldown_key(o)) and goods.over(o, pick.opp):
                        over.add(key)
                elif cooldown_key(o) in over:
                    left.append((o, None))
                else:
                    left_out(o)

        if within:
            beyond: list[Opportunity] = []
            finish, w.finish = w.finish, 0
            go(cands, beyond.append)
            w.finish = finish
            cands = (o for o in beyond if o.strategy == "craft")  # flips have no more room now
        go(cands, leave_out)
        # Who cannot make the craft that took a cooldown can make another one of it: when the
        # first is all done that one follows, with the room that the others leave
        for o, why in left:
            key, pick = cooldown_key(o), None
            if key in over and not w.has(o):
                assert goods is not None  # else no craft is done
                pick = craft(w, o, goods, own, strict, goods.casts.get(id(o), 0))
            if pick is not None:
                w.take(pick)
                over.remove(key)
                continue
            if goods is not None:
                goods.free(o)
            if why or key not in over:  # else it waits like the craft that is done
                w.skip(why or w.blocked(o) or "does not fit")
        return w

    plain = by_score(best_per_sku_house(opps))
    if goods is None:
        return walk(plain).plan

    def lacking() -> dict[int, int]:
        """What is still to be bought for each craft, with the goods that are free or its own."""
        return {id(o): goods.need(o).cost for o in opps if o.strategy == "craft"}

    def hand_out(cands: list[Opportunity], strict: bool = False, within: bool = False) -> None:
        goods.release()
        walk(cands, own=True, strict=strict, within=within)
        goods.wait()

    def guess(strict: bool = False) -> dict[int, int]:
        """As if the goods had been bought for the crafts that the plain score takes."""
        hand_out(plain, strict=strict, within=strict)
        return lacking()

    def made(to_buy: Mapping[int, int], within: bool = False) -> Plan:
        def score(o: Opportunity) -> float:
            """Of a craft by the gold that is still to be spent for it."""
            n = to_buy.get(id(o))
            return o.score if n is None else o.score * o.buy_cost / max(1, n)

        def rate(o: Opportunity) -> float:
            return cooldown_rate(o, goods.saved(o, to_buy[id(o)]))

        to_buy = dict(to_buy)
        while True:
            cands = by_score(best_per_sku_house(opps, score), score, rate)
            hand_out(cands, within=within)
            plan = walk(cands).plan
            # goods that a craft did not get, or of one that is not made, bring nothing forward
            got = {id(p.source): p.charge for p in plan.buys if p.need}
            less = {k: n for k, n in got.items() if n > to_buy[k]} or {
                id(o): o.buy_cost
                for o in opps
                if o.strategy == "craft" and id(o) not in got and o.buy_cost > to_buy[id(o)]
            }
            if not less:
                return plan
            to_buy |= less

    def uses(plan: Plan) -> tuple[int, Counter[tuple[int, int]]]:
        """What the goods are worth that the crafts of the plan use, and their units."""
        worth, units = 0, Counter[tuple[int, int]]()
        for p in plan.buys:
            if p.need:
                worth += p.opp.buy_cost - p.charge
                units.update({(p.opp.buy_house, item): n for item, n in p.need.goods.items()})
        return worth, units

    def better(new: Plan, old: Plan) -> bool:
        """Whether `new` uses goods that `old` leaves over, uses more in all and earns no less."""
        (more, goods_of_new), (worth, goods_of_old) = uses(new), uses(old)
        left_over = goods_of_new - goods_of_old
        return bool(left_over) and more > worth and new.cons_profit >= old.cons_profit

    def best() -> Plan:
        goods.release()
        goods.wait()
        alone = lacking()  # as if all the goods were there for each craft
        others = [(to_buy, made(to_buy)) for to_buy in (guess(), alone)]
        plan, again = made(guess(strict=True), within=True), None
        for to_buy, other in others:
            if better(other, plan):
                plan, again = other, to_buy
        if again is not None:
            plan = made(again)  # the goods are as this plan uses them
        for p in plan.buys:  # what is left over helps where it can
            if p.need is not None:
                p.need = goods.complete(p.source, p.opp, p.need)
                p.charge = p.need.cost
        return plan

    plan = best()
    while goods.crafted or goods.casts:
        rest = goods.settle([(p.source, p.opp, p.need, p.done) for p in plan.buys if p.need])
        if rest is not None:
            plan.buys = _still_to_do(plan.buys, rest)
            break
        plan = best()  # once more: goods that it counted on are gone
    plan.spent = spent
    # the rows of the page do not change places while their goods are bought
    shown = {id(o): o for o in (*plain, *(p.source for p in plan.buys))}
    place = {k: n for n, k in enumerate(map(id, by_score(shown.values())))}
    plan.buys.sort(key=lambda p: place[id(p.source)])
    return plan


def _still_to_do(buys: list[Pick], rest: Rest) -> list[Pick]:
    """The rows with what is left to do of the crafts; those that are done are gone."""
    out = []
    for p in buys:
        if p.need is None:
            out.append(p)
        elif found := rest[id(p.source)]:
            some, need = found
            done = p.done + p.opp.qty - some.qty
            out.append(replace(p, opp=some, charge=need.cost, need=need, done=done))
    return out
