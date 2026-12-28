"""The daily plan (spec 07 section 6): fit the active opportunities to the budget.

Pure: re-planning a partial fit goes through a callback, so the database layer decides
how to load the book and statistics again.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from fah.strategy.cooldowns import key_of
from fah.strategy.reagents import Goods
from fah.strategy.strategies import Opportunity

CLASS_SHARE = 0.5

Replan = Callable[[Opportunity, int], Opportunity | None]


@dataclass(slots=True)
class Pick:
    opp: Opportunity  # what to buy (the re-planned opportunity when `replanned`)
    source: Opportunity  # the opportunity as generated
    replanned: bool = False
    goods: dict[int, int] = field(default_factory=dict)  # of the stock, for a craft: by item id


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
    a purchase just logged from a row is not counted in the stock and in the row. `goods`:
    the stock itself; a craft takes from the budget only what is still to be bought for it,
    and one that does not fit is made as often as the goods that are left over allow. Of the
    crafts that share a cooldown one is taken."""
    plan = Plan(budget=budget, spent=spent)
    cands = by_score(best_per_sku_house(opps))
    remaining = budget - spent
    class_cap = int(budget * CLASS_SHARE)
    by_class: dict[int | None, int] = {}
    taken: set[int] = set()
    cooldowns: set[str] = set()
    unfit: list[Opportunity] = []  # crafts that do not fit

    def skip(reason: str) -> None:
        plan.skipped[reason] = plan.skipped.get(reason, 0) + 1

    def credit_of(o: Opportunity) -> int:
        """The part of the cost of `o` that `spent` holds already."""
        if goods is not None and o.strategy == "craft":
            return o.buy_cost - goods.to_buy(o)
        return max(0, paid(o)) if paid is not None else 0

    def take(pick: Pick, credit: int) -> None:
        nonlocal remaining
        o = pick.source
        plan.buys.append(pick)
        taken.add(o.sku_id)
        if (cooldown := cooldown_key(o)) is not None:
            cooldowns.add(cooldown)
        charge = max(0, pick.opp.buy_cost - credit)
        remaining -= charge
        plan.charged += charge
        cls = class_of(o.sku_id)
        by_class[cls] = by_class.get(cls, 0) + pick.opp.buy_cost
        if goods is not None and o.strategy == "craft":
            pick.goods = goods.take(o, pick.opp.qty)

    for o in cands:
        if o.sku_id in taken:
            skip("sku already in the plan")
            continue
        if cooldown_key(o) in cooldowns:
            skip("share a cooldown with a craft in the plan")
            continue
        craft = goods is not None and o.strategy == "craft"
        credit = credit_of(o)
        room = min(remaining + credit, class_cap - by_class.get(class_of(o.sku_id), 0))
        # nothing is left to buy for it: its cooldown is not left to a craft that earns less
        ready = craft and credit >= o.buy_cost and cooldown_key(o) is not None
        if o.buy_cost <= room or ready:
            take(Pick(o, o), credit)
            continue
        if room > 0 and replan is not None:
            r = replan(o, room)
            if r is not None and r.buy_cost <= room:
                take(Pick(r, o, replanned=True), credit)
                continue
        if craft:
            unfit.append(o)
        else:
            skip("does not fit")
    # What is held for a craft is not sold because the rest of it does not fit any more. This
    # comes last, so that no craft takes goods that one of the rows above was planned with.
    for o in unfit:
        made = None
        if goods is not None and o.sku_id not in taken and cooldown_key(o) not in cooldowns:
            made = goods.cut(o, remaining)
        if made is None:
            skip("does not fit")
        else:
            take(Pick(made, o, replanned=made is not o), credit_of(made))
    return plan
