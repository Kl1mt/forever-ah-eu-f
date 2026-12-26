"""Crafting cost and profit (spec 08 sections 2 to 4; P09 tasks 4 and 5). Pure functions.

`acquire` finds the cheapest whole source of `n` units of an item (auction house, vendor
or a sub-craft); `evaluate` walks `k = 1, 2, ...` crafts of a recipe on one house and
returns the `craft_calc` row; `craft_opportunity` turns a row into an opportunity when it
passes the thresholds.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from fah.pipeline.metrics import buy_cost
from fah.strategy import fees
from fah.strategy.planner import EPS, Book, House, SellStats, confidence, eligible, units_below
from fah.strategy.settings import StrategySettings

MAX_DEPTH = 3  # sub-crafts allowed while depth <= 3 (spec 08 section 2)
MAX_CRAFTS = 1000  # safety bound on the k walk
CURVE_POINTS = 100  # cost curve points kept in `details`
AH_RISK = 0.05  # conservative cost: +5% of the auction-house part (spec 08 section 4)
THIN_BOOK_FACTOR = 0.9  # confidence factor per thin auction-house reagent


@dataclass(frozen=True, slots=True)
class RecipeDef:
    recipe_id: int
    profession_id: int
    name: str
    product: int  # item id
    yield_min: float
    yield_max: float
    reagents: tuple[tuple[int, int], ...]  # (item_id, qty per craft)
    cooldown_s: int | None = None
    cooldown_group: str | None = None  # recipes of a group share one cooldown
    flags: tuple[str, ...] = ()
    required_skill: int | None = None  # from the recipe item; None when unknown

    @property
    def expected_yield(self) -> float:
        return (self.yield_min + self.yield_max) / 2


@dataclass(frozen=True, slots=True)
class Acquired:
    """How `n` units of `item` are obtained. `cost` None: no source (incomplete)."""

    item: int
    n: int
    source: str | None  # 'ah', 'vendor', 'craft' or None
    cost: int | None
    ah_cost: int = 0  # part of `cost` paid on the auction house, at any depth
    limit: int | None = None  # highest book price used ('ah')
    thin: int = 0  # auction-house purchases whose book holds < 2x the quantity
    recipe_id: int | None = None  # 'craft': the recipe used
    crafts: int = 0
    parts: tuple[Acquired, ...] = ()
    options: dict[str, int] = field(default_factory=dict)  # cost per available source

    @property
    def complete(self) -> bool:
        return self.cost is not None


@dataclass
class Market:
    """One house's inputs for crafting: base-sku books by item, vendor prices, and the
    recipes the user can craft by product (only used for sub-crafts)."""

    books: Mapping[int, Book]
    vendor: Mapping[int, int]
    makers: Mapping[int, Sequence[RecipeDef]] = field(default_factory=dict)
    allow_subcraft: bool = False
    # Crafts allowed per cooldown recipe used as a sub-craft (`cooldown_cap`); a cooldown
    # recipe missing here is never sub-crafted (the user's cooldowns are not up).
    craft_limit: Mapping[int, int] = field(default_factory=dict)
    _memo: dict[tuple[int, int, int, frozenset[int]], Acquired] = field(default_factory=dict)


def acquire(
    m: Market, item: int, n: int, depth: int = 1, stack: frozenset[int] = frozenset()
) -> Acquired:
    """The cheapest single source for all `n` units (sources are not mixed). `depth` is
    the depth of this item in the recipe tree (reagents of the recipe in hand are 1);
    `stack` holds the items being resolved higher up (cycle guard)."""
    key = (item, n, depth, stack)
    hit = m._memo.get(key)
    if hit is not None:
        return hit
    options: list[Acquired] = []
    book = m.books.get(item) or ()
    held = sum(q for _, q in book)
    if n <= 0:
        res = Acquired(item, n, "ah" if book else None, 0)
        m._memo[key] = res
        return res
    if held >= n:
        bc = buy_cost(book, n)
        options.append(
            Acquired(
                item,
                n,
                "ah",
                bc.cost,
                ah_cost=bc.cost,
                limit=bc.max_price,
                thin=1 if held < 2 * n else 0,
            )
        )
    if item in m.vendor:
        options.append(Acquired(item, n, "vendor", n * m.vendor[item]))
    if m.allow_subcraft and depth <= MAX_DEPTH and item not in stack:
        for r in m.makers.get(item, ()):
            crafts = math.ceil(n / r.expected_yield - EPS)
            if r.cooldown_s and crafts > m.craft_limit.get(r.recipe_id, 0):
                continue
            parts = tuple(
                acquire(m, ri, crafts * q, depth + 1, stack | {item}) for ri, q in r.reagents
            )
            if all(p.complete for p in parts):
                options.append(
                    Acquired(
                        item,
                        n,
                        "craft",
                        sum(p.cost or 0 for p in parts),
                        ah_cost=sum(p.ah_cost for p in parts),
                        thin=sum(p.thin for p in parts),
                        recipe_id=r.recipe_id,
                        crafts=crafts,
                        parts=parts,
                    )
                )
    order = {"vendor": 0, "ah": 1, "craft": 2}
    costs: dict[str, int] = {}
    for o in options:
        assert o.source is not None and o.cost is not None
        costs[o.source] = min(costs.get(o.source, o.cost), o.cost)
    if options:
        best = min(options, key=lambda o: (o.cost, order[o.source or ""]))
        res = Acquired(**{**_fields(best), "options": costs})
    else:
        res = Acquired(item, n, None, None)
    m._memo[key] = res
    return res


def _fields(a: Acquired) -> dict[str, Any]:
    return {f: getattr(a, f) for f in Acquired.__dataclass_fields__}


@dataclass(frozen=True, slots=True)
class Cost:
    k: int
    cost: int | None
    ah_cost: int
    thin: int
    parts: tuple[Acquired, ...]

    @property
    def complete(self) -> bool:
        return self.cost is not None


def able_characters(required: int | None, skills: Sequence[int | None]) -> int:
    """Characters able to craft a recipe: `skills` holds the skill of each character with
    the recipe's profession. An unknown skill on either side counts as able (spec 08
    section 2b)."""
    return sum(1 for s in skills if required is None or s is None or s >= required)


def cooldown_cap(cooldown_s: int | None, characters: int, horizon_days: float) -> int | None:
    """Crafts of a cooldown recipe that fit the horizon, the cooldown ready now: one per
    character with the profession, plus one more per full cooldown in the horizon (spec 08
    section 2). None without a cooldown."""
    if not cooldown_s:
        return None
    per_char = 1 + math.floor(horizon_days * 86_400 / cooldown_s + EPS)
    return max(1, characters) * per_char


def recipe_cost(m: Market, r: RecipeDef, k: int) -> Cost:
    """`cost(k)`: every reagent for `k` crafts, the recipe's product guarded as a cycle."""
    parts = tuple(acquire(m, item, k * q, 1, frozenset({r.product})) for item, q in r.reagents)
    complete = all(p.complete for p in parts)
    return Cost(
        k=k,
        cost=sum(p.cost or 0 for p in parts) if complete else None,
        ah_cost=sum(p.ah_cost for p in parts),
        thin=sum(p.thin for p in parts),
        parts=parts,
    )


def units(k: int, expected_yield: float) -> int:
    """`u(k) = floor(k * expected_yield)`."""
    return math.floor(k * expected_yield + EPS)


def sell_prices(stats: SellStats, settings: StrategySettings) -> tuple[int, int] | None:
    """`(s_fair, s_cons)` as in spec 07 section 2 step 1 (drift on a falling slope)."""
    if stats.fv is None or stats.fv_cons is None:
        return None
    drift = math.exp(min(stats.slope_7d or 0.0, 0.0) * settings.horizon_days)
    return fees.round_half_up(stats.fv * drift), fees.round_half_up(stats.fv_cons * drift)


def list_price(fair: int, book: Book, undercut: int) -> int:
    """`min(fair, min_price - UNDERCUT)` when the product is listed, else `fair`."""
    return min(fair, book[0][0] - undercut) if book else fair


def today_estimate(
    cost_one: int | None, product_book: Book, expected_yield: float, cut_bps: int, undercut: int
) -> dict[str, int | None] | None:
    """Per-craft figures at the product's lowest listing today (spec 08 section 3a): no
    history, so no fair value, deposit loss, quantity or opportunity. None when the
    product is not listed."""
    if not product_book:
        return None
    price = max(1, product_book[0][0] - undercut)
    revenue = fees.round_half_up(fees.proceeds(price, cut_bps) * expected_yield)
    return {
        "price": price,
        "revenue_one": revenue,
        "profit_one": None if cost_one is None else revenue - cost_one,
    }


@dataclass(frozen=True, slots=True)
class CraftCalc:
    recipe_id: int
    cost_one: int | None
    revenue_one: int | None
    profit_one: int | None
    best_qty: int
    profit_total: int | None
    profit_per_day: int | None
    complete: bool
    cost_best: int | None = None
    ah_cost_best: int = 0
    thin_best: int = 0
    units_best: int = 0
    sell_price: int | None = None
    sale: fees.SalePlan | None = None
    stop: str | None = None  # why the k walk stopped
    flags: tuple[str, ...] = ()
    curve: tuple[
        tuple[int, int | None, int | None, int | None], ...
    ] = ()  # k, cost, revenue, profit
    parts: tuple[Acquired, ...] = ()  # reagents at best_qty (or at k = 1)
    details: dict[str, Any] = field(default_factory=dict)


def evaluate(
    r: RecipeDef,
    m: Market,
    *,
    house: House,
    product_book: Book,
    stats: SellStats | None,
    vendor_sell: int | None,
    settings: StrategySettings,
    s_fair: int | None = None,
    max_crafts: int | None = None,
) -> CraftCalc:
    """One recipe on one house (spec 08 section 3). `s_fair` replaces the price from
    `stats` (the worked example gives it directly). `max_crafts` caps the walk (a cooldown
    recipe, `cooldown_cap`)."""
    flags = list(r.flags)
    if r.cooldown_s:
        flags.append("cooldown")
    if r.cooldown_group:
        flags.append("shared_cooldown")
    if r.product in m.vendor:
        flags.append("vendor_sold")
    c1 = recipe_cost(m, r, 1)
    if not c1.complete:
        flags.append("incomplete")
    fair = s_fair
    if fair is None and stats is not None:
        sp = sell_prices(stats, settings)
        fair = sp[0] if sp else None
    if fair is None or stats is None or stats.sold_per_day is None or stats.sold_per_day < 1:
        flags.append("no_market")
        return CraftCalc(
            r.recipe_id,
            c1.cost,
            None,
            None,
            0,
            None,
            None,
            c1.complete,
            cost_best=c1.cost,
            ah_cost_best=c1.ah_cost,
            thin_best=c1.thin,
            stop="no_market",
            flags=tuple(flags),
            parts=c1.parts,
        )
    rate = stats.sold_per_day
    s = list_price(fair, product_book, settings.undercut)
    ahead = units_below(product_book, s)
    cut_bps = house.cut_bps
    y = r.expected_yield
    revenue_one = fees.round_half_up(fees.proceeds(s, cut_bps) * y)
    profit_one = revenue_one - c1.cost if c1.cost is not None else None
    cap = max(1, math.floor(settings.market_share * rate * settings.horizon_days + EPS))
    if vendor_sell is None:
        flags.append("deposit_unknown")

    def plan(n: int) -> fees.SalePlan:
        p = fees.sale_plan(
            n,
            s,
            cut_bps=cut_bps,
            deposit_mult=house.deposit_mult,
            vendor_sell=vendor_sell,
            ahead=ahead,
            rate=rate,
            hold_rate=settings.hold_rate,
            competition=settings.competition,
        )
        assert p is not None  # rate >= 1
        return p

    best = 0
    best_cost: Cost | None = None
    best_sale: fees.SalePlan | None = None
    prev_profit = 0
    curve: list[tuple[int, int | None, int | None, int | None]] = []
    stop = "max_crafts"
    for k in range(1, MAX_CRAFTS + 1):
        if max_crafts is not None and k > max_crafts:
            stop = "cooldown"
            break
        c = c1 if k == 1 else recipe_cost(m, r, k)
        u = units(k, y)
        if not c.complete:
            curve.append((k, None, None, None))
            stop = "incomplete"
            break
        assert c.cost is not None
        if u > cap:
            stop = "market_share"
            if k == 1:
                flags.append("cap_below_one_craft")
            break
        sale = plan(u)
        profit = sale.net_revenue - c.cost
        if len(curve) < CURVE_POINTS:
            curve.append((k, c.cost, sale.net_revenue, profit))
        if profit <= prev_profit:
            stop = "unprofitable" if k == 1 else "no_added_profit"
            break
        best, best_cost, best_sale, prev_profit = k, c, sale, profit
    profit_total = prev_profit if best else 0
    shown = best_cost or c1
    return CraftCalc(
        recipe_id=r.recipe_id,
        cost_one=c1.cost,
        revenue_one=revenue_one,
        profit_one=profit_one,
        best_qty=best,
        profit_total=profit_total,
        profit_per_day=fees.round_half_up(profit_total / settings.horizon_days),
        complete=c1.complete,
        cost_best=shown.cost,
        ah_cost_best=shown.ah_cost,
        thin_best=shown.thin,
        units_best=units(best, y),
        sell_price=s,
        sale=best_sale,
        stop=stop,
        flags=tuple(flags),
        curve=tuple(curve),
        parts=shown.parts,
        details={"ahead": ahead, "cap": cap, "fv": stats.fv, "s_fair": fair},
    )


@dataclass(frozen=True, slots=True)
class CraftOpportunity:
    recipe_id: int
    qty: int
    buy_cost: int
    sell_price: int
    exp_profit: int
    cons_profit: int
    roi: float
    days_to_sell: float
    confidence: float
    score: float
    s_cons: int
    cost_cons: int
    revenue_cons: int
    fail: tuple[str, ...]

    @property
    def emit(self) -> bool:
        return not self.fail


def conservative(
    calc: CraftCalc,
    *,
    s_cons: int,
    house: House,
    product_book: Book,
    stats: SellStats,
    vendor_sell: int | None,
    settings: StrategySettings,
) -> tuple[int, int, int]:
    """`(cons_profit, revenue_c, cost_c)` for `best_qty` (spec 08 section 4)."""
    assert calc.cost_best is not None and calc.best_qty >= 1
    s_c = list_price(s_cons, product_book, settings.undercut)
    sale = fees.sale_plan(
        calc.units_best,
        s_c,
        cut_bps=house.cut_bps,
        deposit_mult=house.deposit_mult,
        vendor_sell=vendor_sell,
        ahead=units_below(product_book, s_c),
        rate=stats.sold_per_day,
        hold_rate=settings.hold_rate,
        competition=settings.competition,
    )
    assert sale is not None
    cost_c = calc.cost_best + fees.round_half_up(AH_RISK * calc.ah_cost_best)
    return sale.net_revenue - cost_c, sale.net_revenue, cost_c


def craft_opportunity(
    calc: CraftCalc,
    *,
    house: House,
    product_book: Book,
    stats: SellStats,
    vendor_sell: int | None,
    settings: StrategySettings,
    s_cons: int | None = None,
) -> CraftOpportunity | None:
    """The `craft` opportunity of a calculated recipe (spec 08 section 4), with `fail`
    reasons when it must not be emitted. None when there is nothing to buy."""
    if calc.best_qty < 1 or calc.cost_best is None or calc.sale is None:
        return None
    assert calc.profit_total is not None and calc.sell_price is not None
    if s_cons is None:
        sp = sell_prices(stats, settings)
        if sp is None:
            return None
        s_cons = sp[1]
    cons_profit, revenue_c, cost_c = conservative(
        calc,
        s_cons=s_cons,
        house=house,
        product_book=product_book,
        stats=stats,
        vendor_sell=vendor_sell,
        settings=settings,
    )
    fail: list[str] = []
    why = eligible(stats, settings)
    if why is not None:
        fail.append(why)
    roi = calc.profit_total / calc.cost_best if calc.cost_best > 0 else 0.0
    if calc.profit_total < settings.min_profit:
        fail.append("profit under the minimum")
    if roi < settings.min_roi:
        fail.append("return under the minimum")
    if cons_profit <= 0:
        fail.append("conservative case loses")
    conf = 0.0
    if stats.days_seen is not None and stats.vol is not None:
        conf = (
            confidence(
                stats.days_seen,
                stats.tier,
                stats.sold_qty_7d,
                stats.sold_certain_qty_7d,
                stats.vol,
                vendor_sell is not None,
            )
            * THIN_BOOK_FACTOR**calc.thin_best
        )
    days = calc.sale.days_to_sell
    sc = cons_profit / (calc.cost_best * max(days, 0.25)) * conf if calc.cost_best > 0 else 0.0
    return CraftOpportunity(
        recipe_id=calc.recipe_id,
        qty=calc.best_qty,
        buy_cost=calc.cost_best,
        sell_price=calc.sell_price,
        exp_profit=calc.profit_total,
        cons_profit=cons_profit,
        roi=roi,
        days_to_sell=days,
        confidence=conf,
        score=sc,
        s_cons=s_cons,
        cost_cons=cost_c,
        revenue_cons=revenue_c,
        fail=tuple(fail),
    )


def shopping_list(parts: Sequence[Acquired]) -> list[dict[str, Any]]:
    """Leaf purchases (sub-crafts expanded), merged per item and source: item, quantity,
    source, total cost and the limit price (the highest book price used)."""
    out: dict[tuple[int, str], dict[str, Any]] = {}

    def walk(a: Acquired) -> None:
        if a.source == "craft":
            for p in a.parts:
                walk(p)
            return
        if a.source is None or a.n <= 0:
            return
        row = out.setdefault(
            (a.item, a.source),
            {"item_id": a.item, "source": a.source, "qty": 0, "cost": 0, "limit": None},
        )
        row["qty"] += a.n
        row["cost"] += a.cost or 0
        if a.limit is not None:
            row["limit"] = max(row["limit"] or 0, a.limit)

    for p in parts:
        walk(p)
    return list(out.values())


def part_json(a: Acquired) -> dict[str, Any]:
    """A reagent line for `details`: source, quantity, cost, unit cost, the other
    sources' costs (make or buy) and the sub-craft tree. The unit cost is whole copper,
    `cost / n` rounded half up in integers: it was a float (1,700 for 15 units stored
    and sent as 113.33333333333333; P15, h2-12)."""
    d: dict[str, Any] = {
        "item_id": a.item,
        "qty": a.n,
        "source": a.source,
        "cost": a.cost,
        "unit_cost": None if a.cost is None or a.n <= 0 else (2 * a.cost + a.n) // (2 * a.n),
        "limit": a.limit,
        "options": a.options,
    }
    if a.source == "craft":
        d["recipe_id"] = a.recipe_id
        d["crafts"] = a.crafts
        d["parts"] = [part_json(p) for p in a.parts]
    return d
