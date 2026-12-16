"""The daily plan (spec 07 section 6): fit the active opportunities to the budget.

Pure: re-planning a partial fit goes through a callback, so the database layer decides
how to load the book and statistics again.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from fah.strategy.strategies import Opportunity

CLASS_SHARE = 0.5

Replan = Callable[[Opportunity, int], Opportunity | None]


@dataclass(slots=True)
class Pick:
    opp: Opportunity  # what to buy (the re-planned opportunity when `replanned`)
    source: Opportunity  # the opportunity as generated
    replanned: bool = False


@dataclass(slots=True)
class Plan:
    budget: int
    buys: list[Pick] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)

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
    """Step 1: the best-scoring opportunity per (sku, buy house)."""
    best: dict[tuple[int, int], Opportunity] = {}
    for o in opps:
        k = (o.sku_id, o.buy_house)
        if k not in best or o.score > best[k].score:
            best[k] = o
    return list(best.values())


def allocate(
    opps: Iterable[Opportunity],
    budget: int,
    class_of: Callable[[int], int | None],
    replan: Replan | None = None,
    spent: int = 0,
) -> Plan:
    """Walk the opportunities by score; take each that fits the remaining budget with its
    item class at no more than half the budget; re-plan one that does not fit with the
    quantity that fits. A sku is bought once. `spent`: capital already committed."""
    plan = Plan(budget=budget)
    cands = sorted(best_per_sku_house(opps), key=lambda o: (-o.score, o.sku_id, o.buy_house))
    remaining = budget - spent
    class_cap = int(budget * CLASS_SHARE)
    by_class: dict[int | None, int] = {}
    taken: set[int] = set()

    def skip(reason: str) -> None:
        plan.skipped[reason] = plan.skipped.get(reason, 0) + 1

    for o in cands:
        if o.sku_id in taken:
            skip("sku already in the plan")
            continue
        cls = class_of(o.sku_id)
        room = min(remaining, class_cap - by_class.get(cls, 0))
        pick: Pick | None = None
        if o.buy_cost <= room:
            pick = Pick(o, o)
        elif room > 0 and replan is not None:
            r = replan(o, room)
            if r is not None and r.buy_cost <= room:
                pick = Pick(r, o, replanned=True)
        if pick is None:
            skip("does not fit")
            continue
        plan.buys.append(pick)
        taken.add(o.sku_id)
        remaining -= pick.opp.buy_cost
        by_class[cls] = by_class.get(cls, 0) + pick.opp.buy_cost
    return plan
