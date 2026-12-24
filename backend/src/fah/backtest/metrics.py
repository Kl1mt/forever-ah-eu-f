"""What a simulated run is worth (spec 11 sections 3 to 5). Pure functions over the
trades and order counts of a `SimState`."""

from __future__ import annotations

import itertools
import statistics
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

from fah.backtest.sim import OrderStat, SimState, Trade

PRELIMINARY_DAYS = 21  # a shorter window is reported as preliminary and tunes nothing
TUNE_SHARE = 0.6  # the first part of the days is for tuning, the rest for the result
MIN_TRADES = 30  # closed or overdue trades for a track record
THOUSAND_GOLD = 10_000_000  # copper
DAY = timedelta(days=1)
LATE_DAYS = 2.0  # a plan is sized to sell within two days (spec 07 section 2)
DAYS_EDGES = (0.25, 0.5, 1.0, 2.0, 4.0)  # buckets of the predicted days to sell

GroupKey = tuple[str, str | None]


def split_time(start: datetime, end: datetime) -> datetime:
    """Trades decided before this moment are the tuning part."""
    return start + (end - start) * TUNE_SHARE


def track_factor(hits: int, judged: int) -> float:
    """The track-record factor of the confidence (section 5). `judged`: the closed and the
    overdue trades."""
    if judged < MIN_TRADES:
        return 1.0
    return min(1.2, max(0.5, hits / judged / 0.6))


def overdue(t: Trade, end: datetime) -> bool:
    """Units left at the end of the run although they were for sale for more than twice
    the predicted days and more than two days, and what sold has not paid for the whole
    purchase: it counts as a trade that made no money (section 3). A craft that was never
    made is not judged."""
    if t.closed is not None or t.unmade:
        return False
    since = max(t.opened, t.post_at or t.opened)
    late = (end - since) / DAY > max(LATE_DAYS, 2 * t.predicted.days_to_sell)
    return late and t.gross - t.fees < t.cost


def worst_running_loss(trades: Iterable[Trade]) -> int:
    """The deepest fall of the summed profit below its highest point so far, over the
    closed trades in the order they closed; 0 or negative."""
    total = peak = worst = 0
    done = [t for t in trades if t.closed is not None]
    for t in sorted(done, key=lambda t: (t.closed or t.opened, t.opened, t.sku)):
        total += t.profit
        peak = max(peak, total)
        worst = min(worst, total - peak)
    return worst


def summary(
    trades: Sequence[Trade],
    orders: Iterable[OrderStat],
    value: Callable[[Trade], int],
    end: datetime,
) -> dict[str, Any]:
    """The metrics of section 3. `value`: the liquidation value of a trade's units left;
    `end`: the last snapshot of the run."""
    closed = [t for t in trades if t.closed is not None]
    left = [t for t in trades if t.closed is None]
    profit = sum(t.profit for t in trades)
    cost_sold = sum(t.cost - t.cost_left for t in trades)
    copper_days = sum(t.copper_days for t in trades)
    hits = sum(1 for t in closed if t.profit > 0)
    late = sum(1 for t in left if overdue(t, end))
    judged = len(closed) + late
    over = sum(t.n_postings - (t.posting is not None) for t in trades)
    stat = OrderStat()
    for o in orders:
        stat.orders += o.orders
        stat.filled_orders += o.filled_orders
        stat.planned_units += o.planned_units
        stat.filled_units += o.filled_units
        stat.share_sum += o.share_sum
    open_cost = sum(t.cost_left for t in left)
    open_value = sum(value(t) for t in left)
    return {
        "trades": len(trades),
        "closed": len(closed),
        "open": len(left),
        "overdue": late,
        "capital": sum(t.cost for t in trades),
        "profit": profit,
        "roi": profit / cost_sold if cost_sold else None,
        "profit_per_1000g_day": round(profit * THOUSAND_GOLD / copper_days)
        if copper_days
        else None,
        "hits": hits,
        "hit_rate": hits / judged if judged else None,
        "median_days": statistics.median(
            [((t.closed or t.opened) - t.opened) / DAY for t in closed]
        )
        if closed
        else None,
        "orders": stat.orders,
        "orders_filled": stat.filled_orders / stat.orders if stat.orders else None,
        "fill_share": stat.share_sum / stat.orders if stat.orders else None,
        "units_filled": stat.filled_units / stat.planned_units if stat.planned_units else None,
        "postings": over,
        "expired": sum(t.n_expired for t in trades) / over if over else None,
        "worst_loss": worst_running_loss(trades),
        "open_cost": open_cost,
        "open_value": open_value,
        "unrealized": open_value - open_cost,
    }


def _pred(t: Trade, amount: int) -> float:
    """A prediction for the planned quantity, scaled to the quantity bought."""
    return amount * t.qty / t.planned_qty if t.planned_qty else 0.0


def calibration(trades: Sequence[Trade]) -> dict[str, Any]:
    """Predicted against realized. `q`: ten buckets of the predicted chance that a posting
    sells, against the share of the first posting that sold (postings still up at the end
    of the window are left out). `days`: buckets of the predicted days to sell, against the
    median of the closed trades; `open` counts the ones that had not sold at the end, whose
    days are unknown and long. `duration`: both again per planned duration of the first
    posting. `profit`: sums over the closed trades."""
    made = [t for t in trades if not t.unmade and t.n_postings > 0]
    q: list[dict[str, Any]] = []
    for b in range(10):
        rows = [
            (t.predicted.q, t.first_sold / t.first_qty)
            for t in made
            if t.predicted.q is not None
            and t.first_sold is not None
            and t.first_qty
            and min(9, int(t.predicted.q * 10)) == b
        ]
        if rows:
            q.append(
                {
                    "bucket": b,
                    "n": len(rows),
                    "predicted": sum(r[0] for r in rows) / len(rows),
                    "realized": sum(r[1] for r in rows) / len(rows),
                }
            )
    days: list[dict[str, Any]] = []
    edges = (0.0, *DAYS_EDGES, float("inf"))
    for lo, hi in itertools.pairwise(edges):
        rows_ = [t for t in made if lo <= t.predicted.days_to_sell < hi]
        done = [t for t in rows_ if t.closed is not None]
        if rows_:
            days.append(
                {
                    "from": lo,
                    "to": None if hi == float("inf") else hi,
                    "n": len(done),
                    "open": len(rows_) - len(done),
                    "predicted": statistics.median(t.predicted.days_to_sell for t in rows_),
                    "realized": statistics.median(
                        [((t.closed or t.opened) - t.opened) / DAY for t in done]
                    )
                    if done
                    else None,
                }
            )
    duration: list[dict[str, Any]] = []
    for minutes in sorted({t.predicted.duration for t in made if t.predicted.duration}):
        mine = [t for t in made if t.predicted.duration == minutes]
        first = [
            (t.predicted.q, t.first_sold / t.first_qty)
            for t in mine
            if t.predicted.q is not None and t.first_sold is not None and t.first_qty
        ]
        over = [t for t in mine if t.closed is not None]
        duration.append(
            {
                "minutes": minutes,
                "n": len(first),
                "predicted_q": sum(r[0] for r in first) / len(first) if first else None,
                "realized_q": sum(r[1] for r in first) / len(first) if first else None,
                "closed": len(over),
                "open": len(mine) - len(over),
                "predicted_days": statistics.median(t.predicted.days_to_sell for t in mine),
                "realized_days": statistics.median(
                    [((t.closed or t.opened) - t.opened) / DAY for t in over]
                )
                if over
                else None,
            }
        )
    closed = [t for t in trades if t.closed is not None]
    return {
        "q": q,
        "days": days,
        "duration": duration,
        "profit": {
            "n": len(closed),
            "expected": round(sum(_pred(t, t.predicted.exp_profit) for t in closed)),
            "conservative": round(sum(_pred(t, t.predicted.cons_profit) for t in closed)),
            "realized": sum(t.profit for t in closed),
        },
    }


def report(
    state: SimState,
    *,
    start: datetime,
    end: datetime,
    budget: int,
    value: Callable[[Trade], int],
) -> dict[str, Any]:
    """Everything the Model page shows about a run. Parts: `all`, `tune` and `test` (by the
    time of the decision), `pause` (bought or sold in the 12 hours after a pause of the
    snapshots, when the inferred sales are doubtful) and `steady` (the others)."""
    trades = state.closed + state.open
    split = split_time(start, end)
    split_day = split.replace(hour=0, minute=0, second=0, microsecond=0)

    parts: dict[str, tuple[Callable[[Trade], bool], Callable[[str, datetime], bool]]] = {
        "all": (lambda _t: True, lambda _p, _d: True),
        "tune": (lambda t: t.decided < split_day, lambda _p, d: d < split_day),
        "test": (lambda t: t.decided >= split_day, lambda _p, d: d >= split_day),
        "pause": (lambda t: t.after_pause, lambda p, _d: p == "pause"),
        "steady": (lambda t: not t.after_pause, lambda p, _d: p != "pause"),
    }
    out: dict[str, Any] = {}
    for name, (of_trade, of_order) in parts.items():
        mine = [t for t in trades if of_trade(t)]
        orders = {k: v for k, v in state.orders.items() if of_order(k[2], k[3])}
        keys = {(t.strategy, t.tier) for t in mine} | {(k[0], k[1]) for k in orders}
        groups = []
        for s, tier in sorted(keys, key=lambda k: (k[0], k[1] or "")):
            g = summary(
                [t for t in mine if (t.strategy, t.tier) == (s, tier)],
                [v for k, v in orders.items() if (k[0], k[1]) == (s, tier)],
                value,
                end,
            )
            groups.append({"strategy": s, "tier": tier, **g})
        out[name] = {"total": summary(mine, orders.values(), value, end), "groups": groups}
    days = (end - start) / DAY
    return {
        "days": days,
        "preliminary": days < PRELIMINARY_DAYS,
        "split": split_day.isoformat(),
        "budget": budget,
        "cash": state.cash,
        "stock": sum(value(t) for t in state.open),
        "parts": out,
        "calibration": calibration(trades),
        "equity": [[ts.isoformat(), cash, stock] for ts, cash, stock in state.equity],
    }
