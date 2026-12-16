"""Fees and profit arithmetic (spec 05). Pure functions; every module uses these.

All amounts are integer copper. A house is described by its ``cut_bps`` (500 faction,
1500 Blackwater) and ``deposit_mult`` (1 faction, 5 Blackwater) from the ``house`` table.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Minutes to deposit percent. The mapping of rates to lengths is ASSUMED (FACTS.md, C2).
DEPOSIT_RATE_PCT: dict[int, int] = {120: 5, 480: 20, 1440: 60}
DURATIONS: tuple[int, ...] = (1440, 480, 120)  # longest first: ties go to the longer one
COMPETITION = 1.5
HOLD_RATE = 0.005
Q_MIN, Q_MAX = 0.02, 0.98


def round_half_up(x: float) -> int:
    """Spec 07 section 1: "rounded" is floor(x + 0.5), never Python's round()."""
    return math.floor(x + 0.5)


def cut(total: int, cut_bps: int) -> int:
    """The house's cut of one sale's total, floored."""
    return total * cut_bps // 10000


def proceeds(total: int, cut_bps: int) -> int:
    """What the seller receives for one sale's total."""
    return total - cut(total, cut_bps)


def break_even(cost: int, cut_bps: int) -> int:
    """Smallest sell price ``s`` with ``proceeds(s) >= cost`` (spec 05 section 2)."""
    s = -(-cost * 10000 // (10000 - cut_bps))  # ceil
    while s > 0 and proceeds(s - 1, cut_bps) >= cost:
        s -= 1
    while proceeds(s, cut_bps) < cost:
        s += 1
    return s


def deposit(vendor_sell: int | None, qty: int, duration: int, deposit_mult: int) -> int | None:
    """Deposit for a posting (spec 05 section 3). ``None`` when the vendor price is unknown."""
    if vendor_sell is None:
        return None
    return max(1, vendor_sell * qty * DEPOSIT_RATE_PCT[duration] * deposit_mult // 100)


@dataclass(frozen=True, slots=True)
class SaleOdds:
    tau_days: float
    days_to_sell: float


def sale_odds(
    ahead: int, n: int, rate: float | None, competition: float = COMPETITION
) -> SaleOdds | None:
    """Expected days until a listing is reached (spec 05 section 4). ``None``: rate unknown."""
    if rate is None or rate <= 0:
        return None
    tau = (ahead + n / 2) / rate
    return SaleOdds(tau_days=tau, days_to_sell=tau * competition)


def sell_probability(odds: SaleOdds, duration: int) -> float:
    """``q(D)``: chance the posting sells within one listing of ``duration`` minutes."""
    if odds.days_to_sell <= 0:
        return Q_MAX
    q = 1 - math.exp(-(duration / 1440) / odds.days_to_sell)
    return min(Q_MAX, max(Q_MIN, q))


@dataclass(frozen=True, slots=True)
class DurationEval:
    duration: int
    q: float
    deposit: int  # 0 when unknown
    deposit_loss: float
    expected_days: float
    hold_cost: float

    @property
    def total(self) -> float:
        return self.deposit_loss + self.hold_cost


@dataclass(frozen=True, slots=True)
class SalePlan:
    n: int
    price: int
    duration: int
    q: float
    days_to_sell: float
    expected_days: float
    deposit: int | None  # None: vendor price unknown
    deposit_loss: float
    hold_cost: float
    net_revenue: int
    options: tuple[DurationEval, ...]

    @property
    def deposit_unknown(self) -> bool:
        return self.deposit is None


def evaluate_duration(
    n: int,
    price: int,
    duration: int,
    odds: SaleOdds,
    dep: int | None,
    hold_rate: float = HOLD_RATE,
) -> DurationEval:
    q = sell_probability(odds, duration)
    d = 0 if dep is None else dep
    expected_days = (duration / 1440) / q
    return DurationEval(
        duration=duration,
        q=q,
        deposit=d,
        deposit_loss=d * (1 - q) / q,
        expected_days=expected_days,
        hold_cost=hold_rate * n * price * expected_days,
    )


def sale_plan(
    n: int,
    price: int,
    *,
    cut_bps: int,
    deposit_mult: int,
    vendor_sell: int | None,
    ahead: int,
    rate: float | None,
    hold_rate: float = HOLD_RATE,
    competition: float = COMPETITION,
) -> SalePlan | None:
    """List ``n`` units at ``price`` each; choose the duration (spec 05 section 5).

    ``None`` when the sales rate is unknown or zero: the caller must not emit.
    """
    odds = sale_odds(ahead, n, rate, competition)
    if odds is None:
        return None
    options = tuple(
        evaluate_duration(n, price, d, odds, deposit(vendor_sell, n, d, deposit_mult), hold_rate)
        for d in DURATIONS
    )
    if vendor_sell is None:
        best = options[0]  # 1440: no optimisation without a known deposit
    else:
        best = options[0]
        for o in options[1:]:
            if o.total < best.total:  # strict: a tie keeps the longer duration
                best = o
    return SalePlan(
        n=n,
        price=price,
        duration=best.duration,
        q=best.q,
        days_to_sell=odds.days_to_sell,
        expected_days=best.expected_days,
        deposit=None if vendor_sell is None else best.deposit,
        deposit_loss=best.deposit_loss,
        hold_cost=best.hold_cost,
        net_revenue=round_half_up(proceeds(n * price, cut_bps) - best.deposit_loss),
        options=options,
    )


def flip_profit(net_revenue: int, buy_cost: int) -> tuple[int, float]:
    """``(exp_profit, roi)`` of buying for ``buy_cost`` and selling for ``net_revenue``."""
    profit = net_revenue - buy_cost
    return profit, (profit / buy_cost if buy_cost > 0 else 0.0)


def vendor_profit(vendor_sell: int | None, unit_price: int) -> int | None:
    """Per-unit profit of buying at ``unit_price`` and selling to a vendor (section 7)."""
    if vendor_sell is None:
        return None
    return vendor_sell - unit_price
