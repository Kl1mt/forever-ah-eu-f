"""Sell advisor (spec 07 section 5): for one open position, value the ways to sell it and
recommend the best. Pure: the caller loads the book, statistics and forecast.

Options, in tie-break order: `now` (undercut the lowest listing, nobody ahead), `fair`
(list at `s_fair` of spec 07 section 2 when above the `now` price), `peak` (wait for a
forecast price), `vendor` (sell to a vendor, no cut, no wait). Value of a listing:
`net_revenue - HOLD_RATE * n * s * days`, the sale plan of spec 05 section 5 with
`days` its expected days plus, for `peak`, the wait.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from fah.strategy import fees
from fah.strategy.planner import Book, House, SellStats, units_below
from fah.strategy.settings import StrategySettings

OPTIONS = ("now", "fair", "peak", "vendor")
FALLING_SLOPE = -0.03  # regime `falling` with a 7-day slope below this: sell now
FALLING_MARGIN = 1.10  # ... unless another option is worth more than 1.10 x `now`
HORIZONS = (6, 24, 72, 168)  # forecast horizons in hours (spec 06)


@dataclass(frozen=True, slots=True)
class Option:
    name: str
    price: int  # list price per unit (vendor: vendor price)
    net: int  # expected net revenue of the n units (after cut and deposit losses)
    value: float  # net minus the cost of holding (what the options are ranked by)
    duration: int | None = None  # minutes; None for the vendor
    q: float | None = None
    expected_days: float = 0.0  # until sold, including any wait
    wait_days: float = 0.0
    horizon: int | None = None  # peak: the forecast horizon used, hours


@dataclass(frozen=True, slots=True)
class Advice:
    option: Option | None  # None: nothing to price the position with
    options: tuple[Option, ...]
    profit: int | None  # the chosen option's net minus the cost basis
    flags: tuple[str, ...]
    loss: int | None  # below_cost: cost basis minus what the chosen price returns
    reason: str
    details: dict[str, Any] = field(default_factory=dict)


def _listing(
    name: str,
    n: int,
    price: int,
    ahead: int,
    stats: SellStats,
    house: House,
    vendor_sell: int | None,
    settings: StrategySettings,
    wait_days: float = 0.0,
    horizon: int | None = None,
) -> Option | None:
    plan = fees.sale_plan(
        n,
        price,
        cut_bps=house.cut_bps,
        deposit_mult=house.deposit_mult,
        vendor_sell=vendor_sell,
        ahead=ahead,
        rate=stats.sold_per_day,
        hold_rate=settings.hold_rate,
        competition=settings.competition,
    )
    if plan is None:
        return None
    days = plan.expected_days + wait_days
    return Option(
        name=name,
        price=price,
        net=plan.net_revenue,
        value=plan.net_revenue - settings.hold_rate * n * price * days,
        duration=plan.duration,
        q=plan.q,
        expected_days=days,
        wait_days=wait_days,
        horizon=horizon,
    )


def s_fair(stats: SellStats, settings: StrategySettings) -> int | None:
    """`fv * exp(min(slope_7d, 0) * HORIZON_DAYS)`, rounded half up (spec 07 section 2)."""
    if stats.fv is None:
        return None
    drift = math.exp(min(stats.slope_7d or 0.0, 0.0) * settings.horizon_days)
    return fees.round_half_up(stats.fv * drift)


def peak_candidates(
    forecast: Mapping[str, Any] | None,
    skill: Mapping[str, bool] | None,
    window_hours: float | None,
) -> list[tuple[int, int, float]]:
    """`(horizon, p25, wait days)` to try for `peak`: with a tradable cycle, the first
    forecast horizon at or after the sell window; otherwise every horizon with forecast
    skill. Empty when there is no such forecast."""
    if not forecast:
        return []

    def p25(h: int) -> int | None:
        band = forecast.get(str(h))
        v = band.get("p25") if isinstance(band, Mapping) else None
        if isinstance(v, bool) or not isinstance(v, int | float) or not v > 0:
            return None
        # money rounds half up; a price under half a copper is no price to list at
        return fees.round_half_up(v) or None

    if window_hours is not None:
        for h in HORIZONS:
            if h >= window_hours:
                p = p25(h)
                return [] if p is None else [(h, p, window_hours / 24)]
        return []
    out = []
    for h in HORIZONS:
        p = p25(h)
        if p is not None and skill and skill.get(str(h)):
            out.append((h, p, h / 24))
    return out


def advise(
    *,
    qty: int,
    cost_basis: int,
    avg_cost: int,
    house: House,
    book: Book,
    stats: SellStats | None,
    vendor_sell: int | None,
    settings: StrategySettings,
    forecast: Mapping[str, Any] | None = None,
    skill: Mapping[str, bool] | None = None,
    window_hours: float | None = None,
    fv_then: int | None = None,
    vendor_buys: bool = True,
) -> Advice:
    """Advice for `qty` units held on `house` (spec 07 section 5). `window_hours`: hours
    until the sell window of a tradable cycle (None: no tradable cycle). `fv_then`: the
    market price when the position was bought, for the `below_cost` line. `vendor_buys`
    false: no vendor takes the item, its price counts for the deposit only."""
    n = qty
    lowest = book[0][0] if book else None
    flags: list[str] = []
    options: list[Option] = []
    now_price = (lowest - settings.undercut) if lowest is not None else None
    no_history = stats is None or stats.fv is None or not stats.sold_per_day
    if now_price is None and stats is not None and stats.fv is not None:
        now_price = stats.fv
    if now_price is not None and now_price < 1:
        now_price = 1

    if no_history:
        flags.append("no_history")
        if now_price is not None:
            net = fees.proceeds(n * now_price, house.cut_bps)
            options.append(Option("now", now_price, net, float(net)))
    else:
        assert stats is not None
        if vendor_sell is None:  # the sale plans below count the deposit as 0 (spec 05)
            flags.append("deposit_unknown")
        if now_price is not None:
            o = _listing("now", n, now_price, 0, stats, house, vendor_sell, settings)
            if o is not None:
                options.append(o)
        sf = s_fair(stats, settings)
        if sf is not None and (now_price is None or sf > now_price):
            o = _listing("fair", n, sf, units_below(book, sf), stats, house, vendor_sell, settings)
            if o is not None:
                options.append(o)
        best_peak: Option | None = None
        for h, p, wait in peak_candidates(forecast, skill, window_hours):
            o = _listing(
                "peak", n, p, units_below(book, p), stats, house, vendor_sell, settings, wait, h
            )
            if o is not None and (best_peak is None or o.value > best_peak.value):
                best_peak = o
        if best_peak is not None:
            options.append(best_peak)
    if vendor_buys and vendor_sell is not None and vendor_sell > 0:
        options.append(Option("vendor", vendor_sell, n * vendor_sell, float(n * vendor_sell)))

    if not options:
        return Advice(
            None, (), None, tuple(flags), None, "no price: nothing listed and no fair value"
        )

    chosen = options[0]
    for o in options[1:]:
        if o.value > chosen.value:  # strict: ties go to the earlier option
            chosen = o
    now_opt = next((o for o in options if o.name == "now"), None)
    falling = (
        stats is not None
        and stats.regime == "falling"
        and stats.slope_7d is not None
        and stats.slope_7d < FALLING_SLOPE
    )
    if falling:
        flags.append("falling")
        if (
            now_opt is not None
            and chosen is not now_opt
            and chosen.value <= FALLING_MARGIN * now_opt.value
        ):
            chosen = now_opt

    per_unit = (
        chosen.price if chosen.name == "vendor" else fees.proceeds(chosen.price, house.cut_bps)
    )
    loss = None
    if per_unit < avg_cost:
        flags.append("below_cost")
        returned = (
            chosen.net
            if chosen.name == "vendor"
            else fees.proceeds(n * chosen.price, house.cut_bps)
        )
        loss = cost_basis - returned
    profit = chosen.net - cost_basis
    details: dict[str, Any] = {}
    if fv_then is not None and stats is not None and stats.fv is not None and fv_then > 0:
        details["fv_move"] = stats.fv / fv_then - 1
    return Advice(
        option=chosen,
        options=tuple(options),
        profit=profit,
        flags=tuple(flags),
        loss=loss,
        reason=_reason(chosen, n, profit, loss, falling, now_opt, details, stats),
        details=details,
    )


def _g(copper: float) -> str:
    return f"{copper / 10000:,.2f} g"


def _reason(
    o: Option,
    n: int,
    profit: int,
    loss: int | None,
    falling: bool,
    now_opt: Option | None,
    details: Mapping[str, Any],
    stats: SellStats | None,
) -> str:
    """One line built from the numbers."""
    if o.name == "vendor":
        head = f"Vendor {n} at {_g(o.price)} each: {_g(o.net)}, no cut, no wait"
    elif o.q is None:
        # No sale plan (`no_history`: no statistics, no fair value or no sales rate): the
        # line promises no duration and no number of days.
        why = (
            "no price history" if stats is None or stats.fv is None else "not enough sales history"
        )
        head = f"List {n} at {_g(o.price)}: {why}, net {_g(o.net)} if it sells"
    else:
        dur = f"{(o.duration or 0) // 60} h" if o.duration else "24 h"
        wait = f" after waiting {o.wait_days:.1f} d" if o.wait_days else ""
        head = (
            f"List {n} at {_g(o.price)} for {dur}{wait}: expected net {_g(o.net)}"
            f" in about {o.expected_days:.1f} d"
        )
    parts = [head, f"profit {_g(profit)}"]
    if falling and o.name == "now":
        parts.append("price falling, sell now")
    elif falling and now_opt is not None:
        parts.append("price falling, but this beats selling now by over 10%")
    if loss is not None:
        move = details.get("fv_move")
        mv = "" if move is None else f"; fair value {move * 100:+.0f}% since you bought"
        parts.append(f"below cost: loss {_g(loss)}{mv}")
    return "; ".join(parts)
