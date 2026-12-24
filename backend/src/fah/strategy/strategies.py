"""Strategies (spec 07 section 4): dip, route, vendor and cycle. Pure functions that turn
a plan into an `Opportunity` (a row of the `opportunity` table, spec 02 section 3)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fah.pipeline.metrics import buy_up_to
from fah.strategy import fees
from fah.strategy.planner import (
    EPS,
    Book,
    FlipPlan,
    House,
    Reject,
    SellStats,
    largest_affordable,
    plan_flip,
)
from fah.strategy.settings import StrategySettings

REALM_TZ = ZoneInfo("Europe/Paris")
WINDOW = 3  # hours in a seasonal window (spec 06 section 4)

VENDOR_SOLD = "vendors sell it without limit"  # spec 01 section 6
SWITCHED_OFF = "switched off by the backtest"  # a loss on the test part (spec 11 section 5)


@dataclass(frozen=True, slots=True)
class Opportunity:
    strategy: str
    buy_house: int
    sell_house: int
    sku_id: int
    qty: int
    max_buy_price: int
    buy_cost: int
    sell_price: int
    exp_profit: int
    cons_profit: int
    roi: float
    days_to_sell: float
    confidence: float
    score: float
    details: dict[str, Any] = field(default_factory=dict)


def from_plan(
    strategy: str, buy_house: int, sell_house: int, sku_id: int, p: FlipPlan
) -> Opportunity:
    return Opportunity(
        strategy=strategy,
        buy_house=buy_house,
        sell_house=sell_house,
        sku_id=sku_id,
        qty=p.qty,
        max_buy_price=p.max_buy_price,
        buy_cost=p.buy_cost,
        sell_price=p.sell_price,
        exp_profit=p.exp_profit,
        cons_profit=p.cons_profit,
        roi=p.roi,
        days_to_sell=p.days_to_sell,
        confidence=p.confidence,
        score=p.score,
        details=dict(p.details),
    )


def dip(
    sku_id: int,
    book: Book,
    stats: SellStats,
    house: House,
    vendor_sell: int | None,
    settings: StrategySettings,
    **kw: Any,
) -> Opportunity | Reject:
    """Buy cheap and resell on the same house."""
    track = settings.track_factor("dip", stats.tier)
    if track <= 0:
        return Reject(SWITCHED_OFF)
    p = plan_flip(
        book,
        book,
        stats,
        sell_house=house,
        same_house=True,
        vendor_sell=vendor_sell,
        settings=settings,
        track_record=track,
        **kw,
    )
    if isinstance(p, Reject):
        return p
    if not p.emit:
        return Reject("; ".join(p.fail))
    return from_plan("dip", house.house_id, house.house_id, sku_id, p)


def route(
    sku_id: int,
    buy_book: Book,
    buy_house: House,
    sell_book: Book,
    sell_stats: SellStats,
    sell_house: House,
    vendor_sell: int | None,
    settings: StrategySettings,
    **kw: Any,
) -> Opportunity | Reject:
    """Buy on one house, carry the goods, resell on the other (home house and Blackwater)."""
    track = settings.track_factor("route", sell_stats.tier)
    if track <= 0:
        return Reject(SWITCHED_OFF)
    p = plan_flip(
        buy_book,
        sell_book,
        sell_stats,
        sell_house=sell_house,
        same_house=False,
        vendor_sell=vendor_sell,
        settings=settings,
        track_record=track,
        **kw,
    )
    if isinstance(p, Reject):
        return p
    if not p.emit:
        return Reject("; ".join(p.fail))
    o = from_plan("route", buy_house.house_id, sell_house.house_id, sku_id, p)
    o.details["travel"] = True
    return o


def vendor(
    sku_id: int,
    book: Book,
    house: House,
    vendor_sell: int | None,
    bonus_key: str | None,
    settings: StrategySettings,
    max_cost: int | None = None,
) -> Opportunity | Reject:
    """Buy under the vendor price and sell to a vendor (spec 07 section 4, spec 05 s. 7)."""
    if vendor_sell is None or vendor_sell <= 0:
        return Reject("no vendor price")
    limit = vendor_sell - 1
    units, cost = buy_up_to(book, limit)
    if max_cost is not None and units > 0:
        units = largest_affordable(book, units, max_cost)
        cost = sum_cost(book, units)
    if units <= 0:
        return Reject("nothing under the vendor price")
    exp_profit = units * vendor_sell - cost
    if exp_profit < settings.vendor_min_profit:
        return Reject("profit under the minimum")
    cons_profit = math.floor(settings.stale_fill * exp_profit + EPS)
    conf = 0.7 if bonus_key else 1.0
    flags = ["check_tooltip"] if bonus_key else []
    return Opportunity(
        strategy="vendor",
        buy_house=house.house_id,
        sell_house=house.house_id,
        sku_id=sku_id,
        qty=units,
        max_buy_price=limit,
        buy_cost=cost,
        sell_price=vendor_sell,
        exp_profit=exp_profit,
        cons_profit=cons_profit,
        roi=exp_profit / cost if cost > 0 else 0.0,
        days_to_sell=0.0,
        confidence=conf,
        score=cons_profit / (cost * 0.25) * conf if cost > 0 else 0.0,
        details={"vendor_sell": vendor_sell, "flags": flags},
    )


def sum_cost(book: Book, n: int) -> int:
    units = cost = 0
    for price, qty in book:
        take = min(qty, n - units)
        if take <= 0:
            break
        units += take
        cost += take * price
    return cost


# -- cycle trades ----------------------------------------------------------------------


def cycle_length(kind: str) -> int:
    return 168 if kind == "weekly" else 24


def realm_hour(now: datetime, kind: str) -> int:
    """Hour of week (Monday 00:00 realm time = 0) or hour of day, realm time."""
    local = now.astimezone(REALM_TZ)
    return local.weekday() * 24 + local.hour if kind == "weekly" else local.hour


def in_buy_window(now: datetime, kind: str, buy_start: int) -> bool:
    """The three window hours plus one hour either side."""
    length = cycle_length(kind)
    d = (realm_hour(now, kind) - buy_start) % length
    return d <= WINDOW or d == length - 1


def sell_effect(effect: Sequence[float], kind: str, sell_start: int) -> float:
    """Mean effect over the three hours of the sell window."""
    length = cycle_length(kind)
    return sum(effect[(sell_start + k) % length] for k in range(WINDOW)) / WINDOW


def next_window_start(now: datetime, kind: str, start: int) -> datetime:
    """Start (UTC) of the window beginning at hour `start`: the current hour's start when
    that window opens this hour, else the next opening. Steps in UTC hours (the realm's
    offsets are whole hours), so a DST change is handled."""
    base = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    for k in range(cycle_length(kind) + 2):
        t = base + timedelta(hours=k)
        if realm_hour(t, kind) == start:
            return t
    raise ValueError(f"hour {start} out of range for a {kind} cycle")


def cycle_prices(level: float, w_sell: float, vol: float) -> tuple[int, int]:
    return (
        fees.round_half_up(math.exp(level + w_sell)),
        fees.round_half_up(math.exp(level + w_sell - 0.5 * vol)),
    )


def cycle(
    sku_id: int,
    book: Book,
    stats: SellStats,
    house: House,
    vendor_sell: int | None,
    settings: StrategySettings,
    *,
    now: datetime,
    kind: str | None,
    tradable: bool,
    buy_start: int | None,
    sell_start: int | None,
    effect: Sequence[float] | None,
    level: float | None,
    **kw: Any,
) -> Opportunity | Reject:
    """Buy in the cheap window of a tradable cycle, sell in the expensive one."""
    if not tradable or kind not in ("weekly", "daily") or buy_start is None:
        return Reject("no tradable cycle")
    if sell_start is None or effect is None:
        return Reject("no tradable cycle")
    if level is None:
        return Reject("no forecast level")
    if not in_buy_window(now, kind, buy_start):
        return Reject("outside the buy window")
    if stats.vol is None:
        return Reject("no fair value")
    w_sell = sell_effect(effect, kind, sell_start)
    prices = cycle_prices(level, w_sell, stats.vol)
    track = settings.track_factor("cycle", stats.tier)
    if track <= 0:
        return Reject(SWITCHED_OFF)
    p = plan_flip(
        book,
        book,
        stats,
        sell_house=house,
        same_house=True,
        vendor_sell=vendor_sell,
        settings=settings,
        prices=prices,
        track_record=track,
        **kw,
    )
    if isinstance(p, Reject):
        return p
    if not p.emit:
        return Reject("; ".join(p.fail))
    o = from_plan("cycle", house.house_id, house.house_id, sku_id, p)
    o.details["sell_window"] = next_window_start(now, kind, sell_start).isoformat()
    o.details["cycle"] = kind
    return o
