"""Crafting cost and profit (spec 08 sections 2 to 4; P09 tasks 4 and 5)."""

from __future__ import annotations

import pytest

from fah.strategy import crafting as cr
from fah.strategy.planner import House, SellStats
from fah.strategy.settings import StrategySettings

R1, R2, P = 1, 2, 10
FACTION = House(111, 500, 1)
SETTINGS = StrategySettings()


def recipe(**kw: object) -> cr.RecipeDef:
    base: dict[str, object] = {
        "recipe_id": 7,
        "profession_id": 164,
        "name": "Thing",
        "product": P,
        "yield_min": 1.0,
        "yield_max": 1.0,
        "reagents": ((R1, 3), (R2, 1)),
    }
    base.update(kw)
    return cr.RecipeDef(**base)  # type: ignore[arg-type]


def stats(**kw: object) -> SellStats:
    base: dict[str, object] = {
        "tier": "A",
        "fv": 640,
        "fv_cons": 615,
        "vol": 0.05,
        "slope_7d": 0.0,
        "sold_per_day": 30.0,
        "days_seen": 14,
    }
    base.update(kw)
    return SellStats(**base)  # type: ignore[arg-type]


def example_market() -> cr.Market:
    return cr.Market(books={R1: [(100, 5), (120, 10)]}, vendor={R2: 50})


PRODUCT_BOOK = [(600, 2), (650, 10)]


def run_example(**kw: object) -> cr.CraftCalc:
    args: dict[str, object] = {
        "house": FACTION,
        "product_book": PRODUCT_BOOK,
        "stats": stats(),
        "vendor_sell": 40,
        "settings": SETTINGS,
        "s_fair": 640,
    }
    args.update(kw)
    return cr.evaluate(recipe(), example_market(), **args)  # type: ignore[arg-type]


# --- the worked example (spec 08 section 3), every row and output -----------------------

ROWS = [  # k, R1 units, R1 cost, cost(k), duration, deposit, loss, proceeds, revenue, profit
    (1, 3, 300, 350, 120, 2, 0.07, 570, 570, 220),
    (2, 6, 620, 720, 120, 4, 0.93, 1139, 1138, 418),
    (3, 9, 980, 1130, 480, 24, 0.49, 1708, 1708, 578),
    (4, 12, 1340, 1540, 480, 32, 1.18, 2277, 2276, 736),
    (5, 15, 1700, 1950, 480, 40, 2.99, 2846, 2843, 893),
]


@pytest.mark.parametrize("row", ROWS, ids=[f"k{r[0]}" for r in ROWS])
def test_worked_example_rows(row: tuple[int, ...]) -> None:
    k, r1_units, r1_cost, cost_k, dur, dep, loss, proc, rev, profit = row
    m = example_market()
    c = cr.recipe_cost(m, recipe(), k)
    r1 = c.parts[0]
    assert (r1.n, r1.cost, r1.source) == (r1_units, r1_cost, "ah")
    assert (c.parts[1].source, c.parts[1].cost) == ("vendor", 50 * k)
    assert c.cost == cost_k
    from fah.strategy import fees

    sale = fees.sale_plan(k, 599, cut_bps=500, deposit_mult=1, vendor_sell=40, ahead=0, rate=30.0)
    assert sale is not None
    assert (sale.duration, sale.deposit) == (dur, dep)
    assert round(sale.deposit_loss, 2) == pytest.approx(loss)
    assert fees.proceeds(k * 599, 500) == proc
    assert sale.net_revenue == rev
    assert sale.net_revenue - cost_k == profit


def test_worked_example_sixth_craft_incomplete() -> None:
    c = cr.recipe_cost(example_market(), recipe(), 6)
    assert not c.complete and c.parts[0].source is None


def test_worked_example_outputs() -> None:
    calc = run_example()
    assert calc.sell_price == 599 and calc.details["ahead"] == 0 and calc.details["cap"] == 12
    assert calc.best_qty == 5 and calc.stop == "incomplete"
    assert calc.profit_total == 893
    assert (calc.cost_one, calc.revenue_one, calc.profit_one) == (350, 570, 220)
    assert calc.profit_per_day == 447  # 446.5 rounded half up
    assert calc.cost_best == 1950 and calc.ah_cost_best == 1700
    assert [p for _, _, _, p in calc.curve[:5]] == [220, 418, 578, 736, 893]
    sale = calc.sale
    assert sale is not None
    assert sale.days_to_sell == pytest.approx(0.125)
    totals = {o.duration: round(o.total, 2) for o in sale.options}
    assert totals == {120: 13.12, 480: 8.35, 1440: 17.73}
    assert sale.duration == 480 and sale.q == pytest.approx(0.9305, abs=5e-5)
    assert sale.net_revenue == 2843
    # k = 3: q is clipped at 0.98
    from fah.strategy import fees

    s3 = fees.sale_plan(3, 599, cut_bps=500, deposit_mult=1, vendor_sell=40, ahead=0, rate=30.0)
    assert s3 is not None and s3.q == 0.98


def test_a_product_sold_on_blackwater_pays_its_deposit_and_cut() -> None:
    """P15 D1-3: the suite passed with deposit multiplier 1 in the crafting sale plans.
    The worked example sold on Blackwater (spec 05 sections 1, 3 and 8): 15% cut, five
    times the deposit of row k = 5 (40), the same `q` (0.9305)."""
    bw = House(117, 1500, 5)
    calc = run_example(house=bw)
    assert calc.best_qty == 5 and calc.revenue_one == 510  # proceeds(599) at 15%
    sale = calc.sale
    assert sale is not None
    assert (sale.duration, sale.deposit) == (480, 200)
    assert round(sale.deposit_loss, 2) == 14.93  # 200 x 0.0695 / 0.9305
    assert sale.net_revenue == 2531  # proceeds(2,995) = 2,546, less 14.93
    assert calc.profit_total == 2531 - 1950
    cons, rev_c, cost_c = cr.conservative(
        calc,
        s_cons=615,
        house=bw,
        product_book=PRODUCT_BOOK,
        stats=stats(),
        vendor_sell=40,
        settings=SETTINGS,
    )
    assert (rev_c, cost_c, cons) == (2531, 2035, 496)


def test_both_crafting_sale_plans_use_the_competition_setting() -> None:
    """P15 D1-3: the suite passed with `competition` not handed to the sale plans. The
    worked example with COMPETITION 3.0: 5 units behind nobody at 30 a day take 0.25 days
    (0.125 at the default 1.5); 8 h then sells with q 0.7364 only, so 24 h wins (q
    clipped at 0.98, deposit 120, loss 2.45)."""
    slow = StrategySettings(competition=3.0)
    calc = run_example(settings=slow)
    assert calc.best_qty == 5
    sale = calc.sale
    assert sale is not None
    assert sale.days_to_sell == pytest.approx(0.25)
    assert (sale.duration, sale.deposit, sale.q) == (1440, 120, 0.98)
    assert sale.net_revenue == 2844  # proceeds(2,995) = 2,846, less 2.45
    cons, rev_c, cost_c = cr.conservative(
        calc,
        s_cons=615,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=stats(),
        vendor_sell=40,
        settings=slow,
    )
    assert (rev_c, cost_c, cons) == (2844, 2035, 809)


def test_worked_example_conservative() -> None:
    calc = run_example()
    cons, rev_c, cost_c = cr.conservative(
        calc,
        s_cons=615,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=stats(),
        vendor_sell=40,
        settings=SETTINGS,
    )
    assert (rev_c, cost_c, cons) == (2843, 2035, 808)
    opp = cr.craft_opportunity(
        calc,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=stats(),
        vendor_sell=40,
        settings=SETTINGS,
        s_cons=615,
    )
    assert opp is not None
    assert opp.cons_profit == 808 and opp.roi == pytest.approx(0.458, abs=5e-4)
    assert opp.fail == ("profit under the minimum",)  # 893 < MIN_PROFIT; the return passes
    lower = StrategySettings(min_profit=500)
    ok = cr.craft_opportunity(
        calc,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=stats(),
        vendor_sell=40,
        settings=lower,
        s_cons=615,
    )
    assert ok is not None and ok.emit and ok.qty == 5 and ok.buy_cost == 1950
    # Section 4, with spec 07 section 3 (P15, area F: this line asserted only "> 0").
    # Confidence: 14 days seen 1.0, tier A 1.0, no sales split 0.5, vol 0.05 1.0, vendor
    # price known 1, and x 0.9 for R1 (15 needed, the book holds 15, under twice that).
    assert ok.confidence == pytest.approx(0.45)
    # Score: 808 / (1,950 x max(0.125 days, 0.25)) x 0.45
    assert ok.days_to_sell == pytest.approx(0.125)
    assert ok.score == pytest.approx(0.7458, abs=5e-5)
    # a deep book of R1 (at least twice the 36 that 12 crafts need) takes the 0.9 away;
    # a sales split of 70 certain in 100 gives 0.85 in place of 0.5
    deep = cr.Market(books={R1: [(100, 5), (120, 200)]}, vendor={R2: 50})
    sold = stats(sold_qty_7d=100, sold_certain_qty_7d=70)
    calc2 = cr.evaluate(
        recipe(),
        deep,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=sold,
        vendor_sell=40,
        settings=lower,
        s_fair=640,
    )
    ok2 = cr.craft_opportunity(
        calc2,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=sold,
        vendor_sell=40,
        settings=lower,
        s_cons=615,
    )
    assert ok2 is not None and (calc2.best_qty, calc2.thin_best) == (12, 0)
    assert ok2.confidence == pytest.approx(0.85)  # 0.5 + 0.5 x 70 / 100


# --- more profit cases (P09 task 5) -------------------------------------------------------


def test_first_craft_unprofitable() -> None:
    calc = run_example(s_fair=300, product_book=[])
    assert calc.best_qty == 0 and calc.profit_total == 0 and calc.stop == "unprofitable"
    assert calc.profit_one is not None and calc.profit_one < 0


def test_market_share_cap_binds() -> None:
    m = cr.Market(books={R1: [(100, 1000)]}, vendor={R2: 50})
    calc = cr.evaluate(
        recipe(),
        m,
        house=FACTION,
        product_book=PRODUCT_BOOK,
        stats=stats(sold_per_day=5.0),
        vendor_sell=40,
        settings=SETTINGS,
        s_fair=640,
    )
    assert calc.details["cap"] == 2 and calc.best_qty == 2 and calc.stop == "market_share"


def test_cap_with_large_yield() -> None:
    m = cr.Market(books={R1: [(1, 1000)]}, vendor={R2: 1})
    calc = cr.evaluate(
        recipe(yield_min=200.0, yield_max=200.0),
        m,
        house=FACTION,
        product_book=[],
        stats=stats(sold_per_day=5.0),
        vendor_sell=1,
        settings=SETTINGS,
        s_fair=10,
    )
    assert calc.best_qty == 0 and "cap_below_one_craft" in calc.flags


def test_product_not_listed_sells_at_fair_value() -> None:
    calc = run_example(product_book=[])
    assert calc.sell_price == 640 and calc.details["ahead"] == 0


def test_product_without_statistics() -> None:
    calc = run_example(stats=None, s_fair=None)
    assert "no_market" in calc.flags and calc.cost_one == 350 and calc.best_qty == 0
    assert calc.profit_one is None
    calc = run_example(stats=stats(sold_per_day=0.5), s_fair=None)
    assert "no_market" in calc.flags


def test_fv_drift_and_range_yield() -> None:
    calc = run_example(stats=stats(slope_7d=-0.05), s_fair=None, product_book=[])
    assert calc.sell_price == round(640 * 2.718281828 ** (-0.1))
    r = recipe(yield_min=1.0, yield_max=4.0)
    assert cr.units(1, r.expected_yield) == 2 and cr.units(3, r.expected_yield) == 7


# --- acquire (spec 08 section 2) ---------------------------------------------------------


def mk(
    rid: int, product: int, reagents: tuple[tuple[int, int], ...], y: float = 1.0
) -> cr.RecipeDef:
    return cr.RecipeDef(rid, 1, f"r{rid}", product, y, y, reagents)


def test_each_source_can_win() -> None:
    m = cr.Market(books={5: [(10, 100)]}, vendor={5: 8})
    assert cr.acquire(m, 5, 10).source == "vendor"
    m = cr.Market(books={5: [(10, 100)]}, vendor={5: 12})
    a = cr.acquire(m, 5, 10)
    assert (a.source, a.cost, a.limit, a.options) == ("ah", 100, 10, {"ah": 100, "vendor": 120})
    # craft: item 5 from 2 x item 6 (vendor 3), yield 2 -> 10 units = 5 crafts = 10 x 6 = 30
    m = cr.Market(
        books={5: [(10, 100)]},
        vendor={6: 3},
        makers={5: [mk(50, 5, ((6, 2),), 2.0)]},
        allow_subcraft=True,
    )
    a = cr.acquire(m, 5, 10)
    assert (a.source, a.cost, a.crafts, a.recipe_id) == ("craft", 30, 5, 50)
    assert a.ah_cost == 0
    # sub-crafts off: the auction house
    m.allow_subcraft = False
    m._memo.clear()
    assert cr.acquire(m, 5, 10).source == "ah"


def test_incomplete_book() -> None:
    m = cr.Market(books={5: [(10, 3)]}, vendor={})
    a = cr.acquire(m, 5, 4)
    assert not a.complete and a.source is None
    b = cr.acquire(m, 5, 2)
    assert b.complete and b.thin == 1  # 3 held < 2 x 2


def test_cycle_terminates() -> None:
    # A from B, B from A: neither can be had without a market
    m = cr.Market(
        books={},
        vendor={},
        makers={1: [mk(91, 1, ((2, 1),))], 2: [mk(92, 2, ((1, 1),))]},
        allow_subcraft=True,
    )
    assert not cr.acquire(m, 1, 1).complete
    # with B on the auction house, A is made from B
    m = cr.Market(
        books={2: [(5, 10)]},
        vendor={},
        makers={1: [mk(91, 1, ((2, 1),))], 2: [mk(92, 2, ((1, 1),))]},
        allow_subcraft=True,
    )
    a = cr.acquire(m, 1, 2)
    assert (a.source, a.cost) == ("craft", 10)


def test_depth_limit() -> None:
    # chain 1 <- 2 <- 3 <- 4 <- 5, only 5 on the vendor
    makers = {i: [mk(100 + i, i, ((i + 1, 1),))] for i in range(1, 5)}
    m = cr.Market(books={}, vendor={5: 7}, makers=makers, allow_subcraft=True)
    # from depth 1: 1 (d1) <- 2 (d2) <- 3 (d3) <- 4 (d4: no craft) -> incomplete
    assert not cr.acquire(m, 1, 1).complete
    # starting at item 2 the chain fits: 2 (d1) <- 3 <- 4 (d3) <- 5 (vendor)
    a = cr.acquire(m, 2, 1)
    assert (a.source, a.cost) == ("craft", 7)


def test_recipe_does_not_use_its_own_product() -> None:
    # product 10 made from 1; 1 can be made from 10: guarded
    m = cr.Market(books={}, vendor={}, makers={1: [mk(9, 1, ((P, 1),))]}, allow_subcraft=True)
    assert not cr.recipe_cost(m, recipe(reagents=((1, 1),)), 1).complete


def test_shopping_list_expands_subcrafts() -> None:
    m = cr.Market(
        books={5: [(11, 100)], 7: [(4, 3), (6, 50)]},
        vendor={6: 3},
        makers={5: [mk(50, 5, ((6, 2), (7, 1)), 1.0)]},
        allow_subcraft=True,
    )
    c = cr.recipe_cost(m, recipe(reagents=((5, 2), (7, 1))), 1)
    lst = {(r["item_id"], r["source"]): r for r in cr.shopping_list(c.parts)}
    # 5 via craft: 2 crafts x (2 x 6 vendor + 1 x 7 ah) = 12 + 8 = 20 < 2 x 11
    assert lst[(6, "vendor")]["qty"] == 4
    assert lst[(7, "ah")]["qty"] == 3  # 1 direct + 2 for the sub-crafts (books walked apart)
    assert (5, "ah") not in lst
    j = cr.part_json(c.parts[0])
    assert j["source"] == "craft" and j["parts"][0]["item_id"] == 6


def test_today_estimate_examples() -> None:
    """Spec 08 section 3a worked examples (faction house, cut 5%, undercut 1)."""
    # the section 3 example: lowest listing 600 -> 599; cut floor(29.95) = 29 -> 570
    assert cr.today_estimate(350, [(600, 2), (650, 10)], 1.0, 500, 1) == {
        "price": 599,
        "revenue_one": 570,
        "profit_one": 220,
    }
    # yield 1 to 4 (2.5): 999, cut 49, proceeds 950, x 2.5 = 2,375; cost 1,500 -> 875
    assert cr.today_estimate(1500, [(1000, 1)], 2.5, 500, 1) == {
        "price": 999,
        "revenue_one": 2375,
        "profit_one": 875,
    }
    # reagents incomplete: price and revenue, no profit
    assert cr.today_estimate(None, [(1000, 1)], 1.0, 500, 1) == {
        "price": 999,
        "revenue_one": 950,
        "profit_one": None,
    }
    # product not listed: nothing
    assert cr.today_estimate(350, [], 1.0, 500, 1) is None


def test_cooldown_cap_examples() -> None:
    """Spec 08 section 2: crafts in the 2-day horizon, the cooldown ready now."""
    assert cr.cooldown_cap(None, 1, 2.0) is None
    assert cr.cooldown_cap(342_000, 1, 2.0) == 1  # Mooncloth, 3.958 days
    assert cr.cooldown_cap(342_000, 2, 2.0) == 2  # two tailors
    assert cr.cooldown_cap(169_200, 1, 2.0) == 2  # Arcanite, 1.958 days: 1 + 1
    assert cr.cooldown_cap(82_800, 1, 2.0) == 3  # elemental transmute, 23 h: 1 + 2
    assert cr.cooldown_cap(86_400, 1, 2.0) == 3  # exactly a day: 1 + 2
    assert cr.cooldown_cap(3_600, 1, 2.0) == 49  # Iron to Gold, 1 h
    assert cr.cooldown_cap(342_000, 0, 2.0) == 1  # no character listed: one


def test_able_characters_examples() -> None:
    """Spec 08 section 2b: characters able to craft a recipe needing a skill."""
    assert cr.able_characters(230, [300, 200]) == 1
    assert cr.able_characters(230, [230]) == 1  # equal is enough
    assert cr.able_characters(230, [200, 225]) == 0
    assert cr.able_characters(230, [None, 200]) == 1  # skill not entered: assumed able
    assert cr.able_characters(None, [150, 1]) == 2  # trainer recipe: skill unknown
    assert cr.able_characters(230, []) == 0  # nobody has the profession
    # Mooncloth (cooldown 342,000 s) with a 300 and a 200 tailor: one counts
    assert cr.cooldown_cap(342_000, cr.able_characters(230, [300, 200]), 2.0) == 1


def test_cooldown_subcraft_only_when_ready_and_within_cap() -> None:
    moon = cr.RecipeDef(50, 197, "Moon", 5, 1.0, 1.0, ((6, 2),), cooldown_s=342_000)

    def market(limit: dict[int, int]) -> cr.Market:
        return cr.Market(
            books={5: [(100, 50)]},
            vendor={6: 3},
            makers={5: [moon]},
            allow_subcraft=True,
            craft_limit=limit,
        )

    assert cr.acquire(market({}), 5, 1).source == "ah"  # cooldowns not up: bought
    ready = market({50: 1})
    a = cr.acquire(ready, 5, 1)
    assert (a.source, a.cost, a.options) == ("craft", 6, {"ah": 100, "craft": 6})
    b = cr.acquire(ready, 5, 2)  # two crafts needed, one allowed: bought
    assert (b.source, b.options) == ("ah", {"ah": 200})


def test_max_crafts_stops_the_walk() -> None:
    c = run_example(max_crafts=2)
    assert (c.best_qty, c.profit_total, c.stop) == (2, 418, "cooldown")
    assert run_example(max_crafts=9).best_qty == 5  # the cap does not bind
