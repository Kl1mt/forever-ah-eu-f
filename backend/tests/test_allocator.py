import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import partial

from fah.strategy.allocator import Plan, allocate, best_per_sku_house
from fah.strategy.crafting import RecipeDef
from fah.strategy.planner import FlipPlan, House, SellStats, plan_flip
from fah.strategy.reagents import Goods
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


# -- what is held for a craft (spec 07 section 6, "Reagents count once") ----------------

ORE, BAR, CRYSTAL, LEATHER, THREAD, CLOTH = range(101, 107)
PRICE = {ORE: 30, BAR: 95, CRYSTAL: 1_400, LEATHER: 50, THREAD: 10, CLOTH: 20}
SMELT = RecipeDef(900, 186, "Smelt", BAR, 1, 1, ((ORE, 1),))
Needs = Sequence[tuple[int, int]]


def make(
    sku: int, needs: Needs, qty: int, score: float, hours: int = 0, cost: int | None = None
) -> tuple[RecipeDef, Opportunity]:
    """`qty` crafts of recipe `sku`, all reagents bought at `PRICE` (bars as ore); every craft
    earns a tenth of its cost. `cost`: what the market asks for all of them now."""
    recipe = RecipeDef(sku, 1, f"R{sku}", sku, 1, 1, tuple(needs), hours * 3600 or None)
    lines: list[dict[str, int]] = []
    for item, per in needs:
        item = ORE if item == BAR else item
        lines.append({"item_id": item, "qty": per * qty, "cost": per * qty * PRICE[item]})
    total = sum(line["cost"] for line in lines)
    if cost is not None:
        lines = [{**line, "cost": line["cost"] * cost // total} for line in lines]
        total = sum(line["cost"] for line in lines)
    details = {"recipe_id": sku, "units": qty, "shopping": lines, "cooldown_s": hours * 3600}
    o = replace(opp(sku, total, score, strategy="craft"), qty=qty, details=details)
    return recipe, replace(o, exp_profit=total // 10, cons_profit=total // 20)


def stock(
    held: Mapping[int, int], *made: tuple[RecipeDef, Opportunity], min_profit: int = 0
) -> Goods:
    recipes = {r.recipe_id: r for r, _ in made}
    return Goods({111: dict(held)}, recipes, {BAR: [SMELT]}, {}, {THREAD: 10}, min_profit)


def cost_of(held: Mapping[int, int]) -> int:
    return sum(n * PRICE[item] for item, n in held.items())


def rows(plan: Plan) -> list[tuple[int, int]]:
    return [(p.opp.sku_id, p.opp.qty) for p in plan.buys]


def test_reagents_that_are_held_count_once() -> None:
    """20 crafts of 2 leather and 2 thread for 2,400, and 2 of a crystal and a bar (of ore) for
    2,860. The budget of 6,000 has room for both, but not for both and their reagents."""
    boots = make(1, [(LEATHER, 2), (THREAD, 2)], 20, 0.5)
    bar = make(2, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47)
    opps = [boots[1], bar[1]]
    assert [o.buy_cost for o in opps] == [2_400, 2_860]

    def plan(held: Mapping[int, int], budget: int = 6_000) -> Plan:
        goods = stock(held, boots, bar)
        return allocate(opps, budget, lambda s: s, spent=cost_of(held), goods=goods)

    assert (rows(plan({})), plan({}).used) == ([(1, 20), (2, 2)], 5_260)
    # the plan is the same and uses the same gold while the user works through the list
    for held in (
        {LEATHER: 40},
        {LEATHER: 25, CRYSTAL: 1},
        {LEATHER: 40, THREAD: 40, CRYSTAL: 2},
        {LEATHER: 40, THREAD: 40, CRYSTAL: 2, ORE: 2},
    ):
        got = plan(held)
        assert (rows(got), got.used, got.capital) == ([(1, 20), (2, 2)], 5_260, 5_260)
        assert [p.replanned for p in got.buys] == [False, False]
    assert got.charged == 0 and got.spent == 5_260
    assert [p.goods for p in got.buys] == [{LEATHER: 40, THREAD: 40}, {CRYSTAL: 2, ORE: 2}]
    # more than the crafts need counts as any stock does: 3,000 held and 400 for the thread
    # leave 2,600, too little for the second craft
    got = plan({LEATHER: 60})
    assert (rows(got), got.used) == ([(1, 20)], 3_400)


def test_a_unit_that_is_held_counts_for_one_craft() -> None:
    boots = make(1, [(LEATHER, 2)], 10, 0.5)
    gloves = make(2, [(LEATHER, 1), (CLOTH, 1)], 10, 0.4)
    plan = allocate(
        [boots[1], gloves[1]],
        10_000,
        lambda s: s,
        spent=1_250,
        goods=stock({LEATHER: 25}, boots, gloves),
    )
    assert [p.goods for p in plan.buys] == [{LEATHER: 20}, {LEATHER: 5}]
    assert plan.charged == 5 * 50 + 10 * 20
    assert plan.used == 1_000 + 700


def test_a_craft_without_room_is_made_of_what_is_held() -> None:
    """The stock ties up the whole budget: nothing is bought, and the crafts that the goods
    allow are made instead of selling the goods."""
    boots = make(1, [(LEATHER, 2), (THREAD, 1)], 20, 0.5)
    gloves = make(2, [(LEATHER, 1)], 10, 0.9)
    held = {LEATHER: 30, THREAD: 30}

    def plan(held: Mapping[int, int], budget: int, min_profit: int = 0) -> Plan:
        goods = stock(held, boots, gloves, min_profit=min_profit)
        opps = [boots[1], gloves[1]]
        return allocate(opps, budget, lambda s: s, spent=cost_of(held), goods=goods)

    got = plan(held, 1_000)
    # the better one first, then 10 of the 20 with the leather that is left
    assert rows(got) == [(2, 10), (1, 10)]
    assert [p.replanned for p in got.buys] == [False, True]
    assert (got.used, got.charged, got.capital) == (1_800, 0, 500 + 1_100)
    assert got.skipped == {}
    # too few to be worth it (`MIN_PROFIT`); the whole gloves passed that rule before
    assert rows(plan(held, 1_000, min_profit=111)) == [(1, 15)]
    assert rows(plan(held, 1_000, min_profit=166)) == []
    assert plan(held, 1_000, min_profit=166).skipped == {"does not fit": 2}
    # only vendors sell the thread that is missing: it is bought while the budget allows
    assert rows(plan({LEATHER: 30}, 1_600)) == [(2, 10), (1, 10)]
    assert plan({LEATHER: 30}, 1_600).used == 1_600
    assert rows(plan({LEATHER: 30}, 1_540)) == [(2, 10), (1, 4)]
    assert rows(plan({LEATHER: 30}, 1_500)) == [(2, 10)]


def test_goods_that_vendors_sell_are_no_reason_to_make_a_craft() -> None:
    """A craft of thread alone does not fit. It stays out with some leather or thread in the
    bags as it did without; else it would take the thread that another craft was given."""
    string = make(1, [(THREAD, 10)], 20, 0.5)
    for held in ({}, {LEATHER: 5}, {THREAD: 30}):
        goods = stock(held, string)
        plan = allocate([string[1]], 2_600, lambda s: s, spent=cost_of(held), goods=goods)
        assert rows(plan) == [] and plan.skipped == {"does not fit": 1}


def test_goods_go_to_the_craft_they_were_bought_for() -> None:
    """The boots have the better score, but 2,000 are over the half of 3,900 that an item class
    may hold, so the gloves are planned. Their leather does not bring the boots back."""
    boots = make(1, [(LEATHER, 2)], 20, 0.9)
    gloves = make(2, [(LEATHER, 1), (CLOTH, 2)], 20, 0.5)
    opps = [boots[1], gloves[1]]
    for held in ({}, {LEATHER: 20}, {LEATHER: 20, CLOTH: 40}):
        goods = stock(held, boots, gloves)
        plan = allocate(opps, 3_900, lambda s: s, spent=cost_of(held), goods=goods)
        assert (rows(plan), plan.used) == ([(2, 20)], 1_800)
        assert plan.skipped == {"does not fit": 1}
    # leather that the gloves leave over: the boots are made of it
    held = {LEATHER: 26, CLOTH: 40}
    goods = stock(held, boots, gloves)
    plan = allocate(opps, 3_900, lambda s: s, spent=cost_of(held), goods=goods)
    assert (rows(plan), plan.used) == ([(2, 20), (1, 3)], 2_100)


def test_a_transmute_keeps_its_cooldown_when_nothing_is_left_to_buy() -> None:
    """Its reagents were cheaper: now they cost more than the half of 6,000 that an item class
    may hold. The other transmute does not get the cooldown, and the crystals stay."""
    dear = make(1, [(CRYSTAL, 1), (BAR, 1)], 2, 0.4, hours=47, cost=3_100)
    other = make(2, [(LEATHER, 1)], 2, 0.3, hours=23)
    for _, o in (dear, other):
        o.details["cooldown_group"] = "transmute"
    opps = [dear[1], replace(other[1], cons_profit=1)]
    assert opps[0].buy_cost > 3_000

    def plan(held: Mapping[int, int]) -> Plan:
        goods = stock(held, dear, other)
        return allocate(opps, 6_000, lambda s: s, spent=cost_of(held), goods=goods)

    assert rows(plan({})) == [(2, 2)]
    got = plan({CRYSTAL: 2, BAR: 1, ORE: 1})
    assert rows(got) == [(1, 2)] and got.charged == 0
    assert got.skipped == {"share a cooldown with a craft in the plan": 1}


def missing(r: RecipeDef, crafts: int, taken: Mapping[int, int]) -> Counter[int]:
    """What the list of a craft names beyond the units `taken` of the stock: ore for bars."""
    left, out = Counter(taken), Counter[int]()
    for item, per in r.reagents:
        need = per * crafts
        for source in (item, ORE) if item == BAR else (item,):
            units = min(need, left[source])
            left[source] -= units
            need -= units
        out[ORE if item == BAR else item] += need
    return out


def test_following_the_plan_does_not_change_it() -> None:
    """Random markets and stocks: whatever part of its list has been bought at the prices of the
    plan, the plan keeps its rows and the gold it uses."""
    rng = random.Random(28)
    cut = tight = 0
    for _ in range(1_000):
        crafts = {}
        for sku in range(1, rng.randint(3, 8)):
            needs = [(i, rng.randint(1, 3)) for i in rng.sample(list(PRICE), rng.randint(1, 3))]
            crafts[sku] = make(sku, needs, rng.randint(1, 20), rng.random())
        flips = [opp(sku, rng.randint(50, 3_000), rng.random()) for sku in range(20, 23)]
        opps = [*(o for _, o in crafts.values()), *flips]
        budget = int(sum(o.buy_cost for o in opps) * rng.uniform(0.2, 1.3))
        classes = {o.sku_id: rng.randint(1, 3) for o in opps}
        stocked = {i: rng.randint(1, 40) for i in rng.sample(list(PRICE), rng.randint(0, 3))}
        plan = partial(following, opps, budget, classes, list(crafts.values()))

        first = plan(stocked, {})
        assert first.used <= max(budget, cost_of(stocked))
        for _ in range(3):
            held, bought = Counter(stocked), {}
            for p in first.buys:
                sku = p.opp.sku_id
                if sku in crafts:
                    for item, n in missing(crafts[sku][0], p.opp.qty, p.goods).items():
                        held[item] += rng.choice((0, n // 2, n))
                elif rng.random() < 0.5:
                    bought[sku] = p.opp.buy_cost
            then = plan(held, bought)
            assert (rows(then), then.used) == (rows(first), first.used)
        cut += any(p.replanned for p in first.buys)
        tight += bool(first.skipped)
    assert cut > 50 and tight > 500  # the draws hold what this is about


def following(
    opps: list[Opportunity],
    budget: int,
    classes: Mapping[int, int],
    crafts: Sequence[tuple[RecipeDef, Opportunity]],
    held: Mapping[int, int],
    bought: Mapping[int, int],
) -> Plan:
    """The plan with the goods `held` and the flips `bought` (sku: what was paid)."""
    return allocate(
        opps,
        budget,
        classes.get,
        spent=cost_of(held) + sum(bought.values()),
        paid=lambda o: bought.get(o.sku_id, 0),
        goods=stock(held, *crafts),
    )
