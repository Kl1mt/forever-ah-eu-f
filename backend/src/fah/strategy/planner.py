"""The flip planner, confidence and score (spec 07 sections 2 and 3). Pure functions."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from fah.pipeline.metrics import buy_cost, buy_up_to
from fah.strategy import fees
from fah.strategy.settings import StrategySettings

Book = Sequence[tuple[int, int]]  # (unit_price, qty), ascending

EPS = 1e-9
TIER_FACTOR = {"A": 1.0, "B": 0.8, "C": 0.5}
HISTORY_FULL_DAYS = 14  # days seen for the full history factor (spec 07 section 3)
UNKNOWN_DEPOSIT = 0.9  # confidence factor when the vendor price (deposit) is unknown


@dataclass(frozen=True, slots=True)
class SellStats:
    """`sku_stats` of the sku on the sell house (spec 06) plus the 7-day sales split."""

    tier: str
    fv: int | None
    fv_cons: int | None
    vol: float | None
    slope_7d: float | None
    sold_per_day: float | None
    days_seen: int | None
    z: float | None = None
    regime: str | None = None
    sold_qty_7d: float = 0.0
    sold_certain_qty_7d: float = 0.0
    # the forecast level `l` (spec 06 section 5): the natural log of the median price of
    # the last 24 hours; None when fewer than 12 of them are priced
    level: float | None = None


@dataclass(frozen=True, slots=True)
class House:
    house_id: int
    cut_bps: int
    deposit_mult: int


@dataclass(frozen=True, slots=True)
class Reject:
    reason: str


@dataclass(frozen=True, slots=True)
class FlipPlan:
    qty: int
    max_buy_price: int
    buy_cost: int
    sell_price: int
    s_cons: int
    exp_profit: int
    roi: float
    days_to_sell: float
    sale: fees.SalePlan
    n_cons: int
    cost_cons: int
    cons_sale: fees.SalePlan
    cons_profit: int
    emit: bool
    fail: tuple[str, ...]
    confidence: float = 0.0
    score: float = 0.0
    flags: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)


def units_below(book: Book, price: int) -> int:
    """Units priced strictly below `price`."""
    return sum(q for p, q in book if p < price)


def largest_affordable(book: Book, n: int, max_cost: int) -> int:
    """Largest `k <= n` whose cheapest-`k` cost is at most `max_cost`."""
    units = cost = 0
    for price, qty in book:
        room = n - units
        if room <= 0:
            break
        take = min(qty, room)
        afford = (max_cost - cost) // price if price > 0 else take
        if afford < take:
            return units + max(0, afford)
        units += take
        cost += take * price
    return units


def eligible(stats: SellStats, settings: StrategySettings) -> str | None:
    """Reason a sku is not eligible on the sell house, or None (spec 07 section 2)."""
    if stats.tier not in settings.tiers:
        return f"tier {stats.tier} not allowed"
    if stats.fv is None or stats.vol is None or stats.fv_cons is None:
        return "no fair value"
    if stats.days_seen is None or stats.days_seen < 5:
        return "fewer than 5 days seen"
    if stats.sold_per_day is None:
        return "no sales rate"
    if stats.slope_7d is None or stats.slope_7d < settings.falling_knife:
        return "falling knife"
    return None


def now_price(stats: SellStats) -> int | None:
    """The market price `z` was computed from (spec 06 section 1): `fv * exp(z * vol)`."""
    if stats.fv is None or stats.vol is None or stats.z is None:
        return None
    return fees.round_half_up(stats.fv * math.exp(stats.z * stats.vol))


def resale_base(stats: SellStats) -> tuple[int, int, int | None, int | None]:
    """`(fair, conservative, recent, now)` before the drift (spec 07 section 2 step 1):
    the fair value, or the lowest of it, the price of the last 24 hours (`recent`) and
    the market price now, each None when unknown. A week's median stays high for days
    after a spike or a step down, and every listing at the new normal price then looks
    like a dip; a dip is a listing under the market, not a market that has fallen."""
    assert stats.fv is not None and stats.fv_cons is not None and stats.vol is not None
    recent = None if stats.level is None else fees.round_half_up(math.exp(stats.level))
    now = now_price(stats)
    low = min([p for p in (recent, now) if p is not None], default=stats.fv)
    if low >= stats.fv:
        return stats.fv, stats.fv_cons, recent, now
    return low, fees.round_half_up(low * math.exp(-0.5 * stats.vol)), recent, now


def confidence(
    days_seen: int,
    tier: str,
    sold_qty_7d: float,
    sold_certain_qty_7d: float,
    vol: float,
    vendor_sell_known: bool,
    track_record: float = 1.0,
) -> float:
    """Spec 07 section 3; at most 1 (a track record above 0.6 raises the product)."""
    history = min(1.0, days_seen / HISTORY_FULL_DAYS)
    certainty = 0.5 + 0.5 * sold_certain_qty_7d / sold_qty_7d if sold_qty_7d > 0 else 0.5
    stability = 1.0 if vol <= 0.10 else 0.8 if vol <= 0.20 else 0.6
    deposit = 1.0 if vendor_sell_known else UNKNOWN_DEPOSIT
    product = history * TIER_FACTOR.get(tier, 0.0) * certainty * stability * deposit
    return min(1.0, product * track_record)


def score(cons_profit: int, buy_cost_: int, days_to_sell: float, conf: float) -> float:
    if buy_cost_ <= 0:
        return 0.0
    return cons_profit / (buy_cost_ * max(days_to_sell, 0.25)) * conf


def plan_flip(
    buy_book: Book,
    sell_book: Book,
    stats: SellStats,
    *,
    sell_house: House,
    same_house: bool,
    vendor_sell: int | None,
    settings: StrategySettings,
    position_cost: int = 0,
    max_cost: int | None = None,
    prices: tuple[int, int] | None = None,
    track_record: float = 1.0,
) -> FlipPlan | Reject:
    """Plan buying on one house and reselling on `sell_house` (spec 07 section 2).

    `position_cost`: cost basis of open positions in the sku on any house.
    `max_cost`: an extra cap on the buy cost (the allocator's remaining budget).
    `prices`: `(s_fair, s_cons)` replacing step 1 (cycle trades).
    """
    why = eligible(stats, settings)
    if why is not None:
        return Reject(why)
    if not buy_book:
        return Reject("empty book")
    assert stats.fv is not None and stats.fv_cons is not None and stats.vol is not None
    assert stats.sold_per_day is not None and stats.slope_7d is not None
    assert stats.days_seen is not None
    cut_bps = sell_house.cut_bps

    # 1. prices
    recent: int | None = None
    now: int | None = None
    capped = False
    if prices is None:
        fair, cons_base, recent, now = resale_base(stats)
        capped = fair < stats.fv
        drift = math.exp(min(stats.slope_7d, 0.0) * settings.horizon_days)
        s_fair = fees.round_half_up(fair * drift)
        s_cons = fees.round_half_up(cons_base * drift)
    else:
        s_fair, s_cons = prices
    # 2. limit
    limit = fees.proceeds(s_fair, cut_bps) * 10000 // (10000 + settings.roi_bps)
    # 3. units under the limit
    units, _ = buy_up_to(buy_book, limit)
    if units <= 0:
        return Reject("nothing at or below the limit")
    # 4. size
    n_cap = max(
        1, math.floor(settings.market_share * stats.sold_per_day * settings.horizon_days + EPS)
    )
    n = min(units, n_cap)
    caps: list[int] = []
    if settings.budget is not None:
        caps.append(math.floor(settings.max_position_pct * settings.budget + EPS) - position_cost)
    if max_cost is not None:
        caps.append(max_cost)
    if caps:
        n = largest_affordable(buy_book, n, min(caps))
        if n < 1:
            return Reject("budget")
    bc = buy_cost(buy_book, n).cost
    # 5. sale plan at s_fair
    ahead = units_below(sell_book, s_fair)
    if same_house:
        ahead = max(0, ahead - n)
    sale = fees.sale_plan(
        n,
        s_fair,
        cut_bps=cut_bps,
        deposit_mult=sell_house.deposit_mult,
        vendor_sell=vendor_sell,
        ahead=ahead,
        rate=stats.sold_per_day,
        hold_rate=settings.hold_rate,
        competition=settings.competition,
    )
    if sale is None:
        return Reject("no sales rate")
    if sale.days_to_sell > settings.max_days_to_sell:
        return Reject("days to sell over the maximum")
    # 6. profit
    exp_profit, roi = fees.flip_profit(sale.net_revenue, bc)
    # 7. conservative case
    n_c = max(1, math.floor(settings.stale_fill * n + EPS))
    cost_c = bc - buy_cost(buy_book, n - n_c).cost
    ahead_c = units_below(sell_book, s_cons)
    if same_house:
        ahead_c = max(0, ahead_c - n)
    cons = fees.sale_plan(
        n_c,
        s_cons,
        cut_bps=cut_bps,
        deposit_mult=sell_house.deposit_mult,
        vendor_sell=vendor_sell,
        ahead=ahead_c,
        rate=stats.sold_per_day,
        hold_rate=settings.hold_rate,
        competition=settings.competition,
    )
    assert cons is not None
    cons_profit = cons.net_revenue - cost_c
    # 8. emission
    fail: list[str] = []
    if exp_profit < settings.min_profit:
        fail.append("profit under the minimum")
    if roi < settings.min_roi:
        fail.append("return under the minimum")
    if cons_profit <= 0:
        fail.append("conservative case loses")
    flags: tuple[str, ...] = ("deposit_unknown",) if vendor_sell is None else ()
    if capped:
        flags += ("recent_price",)
    conf = confidence(
        stats.days_seen,
        stats.tier,
        stats.sold_qty_7d,
        stats.sold_certain_qty_7d,
        stats.vol,
        vendor_sell is not None,
        track_record,
    )
    return FlipPlan(
        qty=n,
        max_buy_price=limit,
        buy_cost=bc,
        sell_price=s_fair,
        s_cons=s_cons,
        exp_profit=exp_profit,
        roi=roi,
        days_to_sell=sale.days_to_sell,
        sale=sale,
        n_cons=n_c,
        cost_cons=cost_c,
        cons_sale=cons,
        cons_profit=cons_profit,
        emit=not fail,
        fail=tuple(fail),
        confidence=conf,
        score=score(cons_profit, bc, sale.days_to_sell, conf),
        flags=flags,
        details={
            "duration": sale.duration,
            "q": sale.q,
            "s_cons": s_cons,
            "z": stats.z,
            "fv": stats.fv,
            "recent": recent,
            "now": now,
            "regime": stats.regime,
            "tier": stats.tier,
            "ahead": ahead,
            "units": units,
            "sold_per_day": stats.sold_per_day,
            "deposit": sale.deposit,
            "n_cons": n_c,
            "cost_cons": cost_c,
            "flags": list(flags),
        },
    )
