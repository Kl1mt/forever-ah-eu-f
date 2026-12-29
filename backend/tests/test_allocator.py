from dataclasses import replace

from fah.strategy.allocator import allocate, best_per_sku_house
from fah.strategy.planner import FlipPlan, House, SellStats, plan_flip
from fah.strategy.settings import StrategySettings
from fah.strategy.strategies import Opportunity, from_plan


def opp(sku: int, cost: int, score: float, house: int = 111, strategy: str = "dip") -> Opportunity:
    return Opportunity(
        strategy=strategy,
        buy_house=house,
        sell_house=house,
        sku_id=sku,
        qty=1,
        max_buy_price=cost,
        buy_cost=cost,
        sell_price=cost * 2,
        exp_profit=cost,
        cons_profit=cost // 2,
        roi=1.0,
        days_to_sell=1.0,
        confidence=1.0,
        score=score,
    )


def test_budget_walk_by_score() -> None:
    opps = [opp(1, 400, 0.1), opp(2, 300, 0.5), opp(3, 500, 0.3), opp(4, 100, 0.05)]
    plan = allocate(opps, 1_000, lambda s: s)  # every sku its own class: cap 500
    assert [p.opp.sku_id for p in plan.buys] == [2, 3, 4]
    assert plan.capital == 900
    assert plan.exp_profit == 900
    assert plan.cons_profit == 150 + 250 + 50
    assert plan.skipped == {"does not fit": 1}


def test_per_sku_cap_best_score_kept() -> None:
    opps = [opp(1, 100, 0.2), opp(1, 100, 0.4, strategy="cycle"), opp(1, 50, 0.3, house=117)]
    best = best_per_sku_house(opps)
    assert {(o.buy_house, o.strategy) for o in best} == {(111, "cycle"), (117, "dip")}
    plan = allocate(opps, 10_000, lambda s: None)
    assert len(plan.buys) == 1  # a sku is bought once
    assert plan.buys[0].opp.strategy == "cycle"
    assert plan.skipped == {"sku already in the plan": 1}


def craft(sku: int, cost: int, cons: int, qty: int, hours: int, score: float) -> Opportunity:
    details = {"recipe_id": sku, "cooldown_s": hours * 3600, "cooldown_group": "transmute"}
    return replace(
        opp(sku, cost, score, strategy="craft"), qty=qty, cons_profit=cons, details=details
    )


def test_one_craft_per_shared_cooldown() -> None:
    """The example of spec 07 section 6: of the transmutes the one that earns most per hour
    of cooldown is taken, at the place of the group's best score."""
    arcanite = replace(craft(1, 240_000, 200_000, 2, 47, 0.3), confidence=0.8)
    water = replace(craft(2, 9_300, 90_000, 3, 23, 3.0), confidence=0.9)
    mooncloth = craft(3, 15_000, 300_000, 1, 95, 1.0)
    mooncloth.details["cooldown_group"] = None
    opps = [arcanite, water, mooncloth, opp(4, 1_000, 2.0)]

    plan = allocate(opps, 1_000_000, lambda s: s)
    assert [p.opp.sku_id for p in plan.buys] == [1, 4, 3]
    assert plan.skipped == {"share a cooldown with a craft in the plan": 1}
    # 40 g of budget: Arcanite's 24 g are over the half an item class may hold
    plan = allocate(opps, 400_000, lambda s: s)
    assert [p.opp.sku_id for p in plan.buys] == [2, 4, 3]
    assert plan.skipped == {"does not fit": 1}


def test_a_flip_follows_the_craft_that_loses_its_cooldown() -> None:
    """Spec 07 section 6: the transmute beats the flip of the same essence, then Arcanite
    takes the cooldown. The flip is still there to buy."""
    arcanite = replace(craft(1, 240_000, 200_000, 2, 47, 0.3), confidence=0.8)
    water = replace(craft(2, 9_300, 90_000, 3, 23, 3.0), confidence=0.9)
    flips = [opp(2, 50_000, 0.5), opp(2, 50_000, 0.4, strategy="cycle")]

    plan = allocate([arcanite, water, *flips], 1_000_000, lambda s: s)
    assert [(p.opp.sku_id, p.opp.strategy) for p in plan.buys] == [(1, "craft"), (2, "dip")]
    assert plan.skipped == {"share a cooldown with a craft in the plan": 1}
    # with the cooldown to itself the transmute is taken, and the essence is bought once
    plan = allocate([water, *flips], 1_000_000, lambda s: s)
    assert [(p.opp.sku_id, p.opp.strategy) for p in plan.buys] == [(2, "craft")]
    assert plan.skipped == {"sku already in the plan": 1}


def test_class_cap() -> None:
    opps = [opp(1, 300, 0.9), opp(2, 300, 0.8), opp(3, 300, 0.7)]
    plan = allocate(opps, 1_000, {1: 7, 2: 7, 3: 2}.get)
    # class 7 holds 300; another 300 would make 600 > 500
    assert [p.opp.sku_id for p in plan.buys] == [1, 3]


def test_spent_reduces_remaining() -> None:
    plan = allocate([opp(1, 300, 0.9)], 1_000, lambda s: s, spent=800)
    assert plan.buys == []


def test_a_purchase_pays_for_its_flip_and_for_no_craft() -> None:
    """250 of the stock bought from the first row, which takes the rest of its cost. The same
    does not pay for a craft, whose product it can be."""
    opps = [opp(1, 400, 0.9), opp(2, 300, 0.8, strategy="craft")]
    plan = allocate(opps, 1_000, lambda s: s, spent=500, paid=lambda _: 250)
    assert [p.charge for p in plan.buys] == [150, 300]


BOOK = [(600, 10), (700, 15), (900, 40), (1000, 200)]
STATS = SellStats(
    tier="B",
    fv=1_000,
    fv_cons=961,
    vol=0.08,
    slope_7d=0.01,
    sold_per_day=100,
    days_seen=9,
    sold_qty_7d=100,
    sold_certain_qty_7d=70,
)
S = replace(StrategySettings.for_profile("balanced"), min_profit=2_000)


def _plan(max_cost: int | None = None) -> FlipPlan:
    p = plan_flip(
        BOOK,
        BOOK,
        STATS,
        sell_house=House(111, 500, 1),
        same_house=True,
        vendor_sell=225,
        settings=S,
        max_cost=max_cost,
    )
    assert isinstance(p, FlipPlan)
    return p


def test_replan_partial_fit() -> None:
    full = from_plan("dip", 111, 111, 9, _plan())
    assert full.buy_cost == 16_500

    def replan(o: Opportunity, room: int) -> Opportunity | None:
        p = _plan(room)
        return from_plan(o.strategy, 111, 111, o.sku_id, p) if p.emit else None

    plan = allocate([full], 20_000, lambda s: None, replan)  # class cap 10,000
    assert len(plan.buys) == 1
    pick = plan.buys[0]
    assert pick.replanned
    assert (pick.opp.qty, pick.opp.buy_cost) == (15, 9_500)
    # too little room: the re-plan no longer meets the emission rules
    plan = allocate([full], 2_000, lambda s: None, replan)
    assert plan.buys == []
