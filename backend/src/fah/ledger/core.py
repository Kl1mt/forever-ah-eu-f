"""The ledger (spec 09 section 3): positions first in, first out, realized profit, cash
flows, unrealized value and the net worth series. Pure: trades in, results out.

Every amount is integer copper. A replay walks a user's trades in `(ts, trade_id)` order;
the first trade that cannot be applied (selling more than is held, a craft without its
reagents) stops it with a `LedgerError` naming that trade, so a write that would make
the ledger inconsistent is refused, and editing or deleting a trade recomputes
everything after it.
"""

from __future__ import annotations

from bisect import insort
from collections import defaultdict, deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from fah.strategy import fees

REALM_TZ = ZoneInfo("Europe/Paris")
SIDES = ("buy", "sell", "vendor_sell", "craft_in", "craft_out", "deposit_lost", "adjust", "move")
UNDERCUT = 1  # spec 07 section 1
VENDOR_NOTE = "vendor reagent"  # of a purchase that was logged together with its craft


class LedgerError(ValueError):
    def __init__(self, trade_id: int | None, message: str) -> None:
        super().__init__(message)
        self.trade_id = trade_id
        self.message = message


@dataclass(frozen=True, slots=True)
class Trade:
    trade_id: int
    ts: datetime
    house_id: int
    sku_id: int
    side: str
    qty: int
    unit_price: int
    total: int
    cut: int = 0
    strategy: str | None = None
    opp_id: int | None = None
    batch: int | None = None
    to_house: int | None = None
    note: str = ""
    source: str = "form"
    made_for: int | None = None  # the batch of the craft that a sub-craft was logged with


@dataclass(slots=True)
class Lot:
    qty: int
    cost: int
    ts: datetime  # when acquired (the buy, the craft, the adjustment)
    trade_id: int
    strategy: str | None
    opp_id: int | None


@dataclass(frozen=True, slots=True)
class Realization:
    """Profit booked by one trade from one lot (a sale over three lots gives three)."""

    trade_id: int
    ts: datetime
    day: date  # realm day
    house_id: int
    sku_id: int
    side: str
    strategy: str | None
    opp_id: int | None  # the lot's opportunity (advice scoring)
    qty: int
    proceeds: int
    cost: int
    held_days: float  # from the lot's acquisition to this trade

    @property
    def profit(self) -> int:
        return self.proceeds - self.cost


@dataclass(slots=True)
class Position:
    house_id: int
    sku_id: int
    lots: list[Lot] = field(default_factory=list)

    @property
    def qty(self) -> int:
        return sum(lot.qty for lot in self.lots)

    @property
    def cost_basis(self) -> int:
        return sum(lot.cost for lot in self.lots)

    @property
    def avg_cost(self) -> int:
        """Average cost per unit, rounded half up."""
        q = self.qty
        return 0 if q == 0 else (2 * self.cost_basis + q) // (2 * q)

    @property
    def first_ts(self) -> datetime | None:
        return self.lots[0].ts if self.lots else None


def first_units(p: Position, n: int) -> Position:
    """The `n` units of a position that leave first when some are sold, with their cost."""
    lots: list[Lot] = []
    for lot in p.lots:
        if n <= 0:
            break
        take = min(n, lot.qty)
        lots.append(replace(lot, qty=take, cost=share(lot.cost, take, lot.qty)))
        n -= take
    return Position(p.house_id, p.sku_id, lots)


@dataclass(slots=True)
class Ledger:
    positions: dict[tuple[int, int], Position] = field(default_factory=dict)
    realized: list[Realization] = field(default_factory=list)
    cash: list[tuple[datetime, int]] = field(default_factory=list)  # (ts, copper in or out)
    craft_cost: dict[int, int] = field(default_factory=dict)  # craft_out trade id -> cost
    trades: int = 0

    def open_positions(self) -> list[Position]:
        return [p for p in self.positions.values() if p.lots]

    def cost_in_sku(self, sku_id: int) -> int:
        """Cost basis of the open positions in a sku on every house (spec 07 section 2)."""
        return sum(p.cost_basis for (_, s), p in self.positions.items() if s == sku_id)


def realm_day(ts: datetime) -> date:
    return ts.astimezone(REALM_TZ).date()


def day_end(day: date) -> datetime:
    """00:00 realm time of the next day, in UTC (exclusive end of `day`)."""
    return datetime.combine(day + timedelta(days=1), time(0), REALM_TZ).astimezone(UTC)


def share(total: int, part: int, whole: int) -> int:
    """`total * part / whole` rounded half up."""
    return (2 * total * part + whole) // (2 * whole)


def cash_flow(t: Trade) -> int:
    """Copper into (+) or out of (-) the wallet by one trade."""
    if t.side == "buy":
        return -t.total
    if t.side == "sell":
        return t.total - t.cut
    if t.side == "vendor_sell":
        return t.total
    if t.side == "deposit_lost":
        return -t.total
    return 0  # crafts, adjustments and moves do not touch the wallet


def carried(trades: Collection[Trade]) -> dict[int, Trade]:
    """By the id of a purchase the move that was logged with it, because its units are to be sold
    on another house: of the same second, item, house and units."""

    def moment(t: Trade) -> tuple[int, int, int, int]:
        return int(t.ts.timestamp()), t.sku_id, t.house_id, t.qty

    moves: defaultdict[tuple[int, int, int, int], deque[Trade]] = defaultdict(deque)
    in_turn = sorted(trades, key=lambda t: t.trade_id)
    for t in in_turn:
        if t.side == "move":
            moves[moment(t)].append(t)
    return {
        t.trade_id: moves[moment(t)].popleft()
        for t in in_turn
        if t.side == "buy" and moves.get(moment(t))
    }


def check_shape(t: Trade) -> None:
    """The rules one trade must meet on its own."""
    if t.side not in SIDES:
        raise LedgerError(t.trade_id, f"unknown side {t.side!r}")
    if t.qty == 0 or (t.qty < 0 and t.side != "adjust"):
        raise LedgerError(t.trade_id, "quantity must be positive (negative only to adjust)")
    if t.unit_price < 0 or t.total < 0 or t.cut < 0:
        raise LedgerError(t.trade_id, "prices must not be negative")
    if t.cut > t.total:
        raise LedgerError(t.trade_id, "the cut exceeds the sale total")
    if t.cut and t.side != "sell":
        raise LedgerError(t.trade_id, "only a sale has a cut")
    if (t.side == "move") != (t.to_house is not None):
        raise LedgerError(t.trade_id, "a move needs a destination house (and only a move)")
    if t.side == "move" and t.to_house == t.house_id:
        raise LedgerError(t.trade_id, "a move needs a different destination house")
    if t.side == "craft_in" and t.batch is None:
        raise LedgerError(t.trade_id, "a craft_in row needs its craft's batch")


def complete_money(
    side: str, qty: int, unit_price: int | None, total: int | None, cut: int | None, cut_bps: int
) -> tuple[int, int, int]:
    """`(unit_price, total, cut)` from what was entered: the total is `unit_price * |qty|`
    when not given, the unit price the total per unit rounded half up, and a sale's cut
    `cut(total)` of the house when not given (spec 05 section 1; 0 for other sides). A
    move and a reagent row are at cost: they need no price (0 when none is given)."""
    n = abs(qty)
    if n == 0:
        raise LedgerError(None, "quantity must not be 0")
    if total is None and unit_price is None:
        if side not in ("move", "craft_in"):
            raise LedgerError(None, "give a unit price or a total")
        total = 0
    if total is None:
        assert unit_price is not None
        total = unit_price * n
    if unit_price is None:
        unit_price = (2 * total + n) // (2 * n)
    if cut is None:
        cut = fees.cut(total, cut_bps) if side == "sell" else 0
    return unit_price, total, cut


def money_agrees(qty: int, unit_price: int, total: int) -> bool:
    """A unit price and a total entered together must say the same: the total is
    `unit_price * |qty|`, or the unit price is the total per unit rounded half up (what
    `complete_money` stores for a typed total, and so what an export holds). The ledger
    computes with the total and the pages show the unit price."""
    n = abs(qty)
    return n > 0 and (unit_price * n == total or unit_price == (2 * total + n) // (2 * n))


def order(trades: Iterable[Trade]) -> list[Trade]:
    return sorted(trades, key=lambda t: (t.ts, t.trade_id))


def _take(pos: Position, n: int, t: Trade) -> list[Lot]:
    """Remove `n` units first in, first out; the pieces taken, each with its cost."""
    held = 0
    for lot in pos.lots:  # not `pos.qty`: a sale of one unit would count thousands of lots
        held += lot.qty
        if held >= n:
            break
    else:
        raise LedgerError(
            t.trade_id,
            f"{t.side} of {n} units of sku {t.sku_id} on house {t.house_id} on "
            f"{t.ts:%Y-%m-%d %H:%M} UTC, but only {held} are held then",
        )
    out: list[Lot] = []
    while n > 0:
        lot = pos.lots[0]
        if lot.qty <= n:
            out.append(pos.lots.pop(0))
            n -= lot.qty
        else:
            cost = share(lot.cost, n, lot.qty)
            out.append(replace(lot, qty=n, cost=cost))
            lot.qty -= n
            lot.cost -= cost
            n = 0
    return out


def _realize(led: Ledger, t: Trade, pieces: list[Lot], proceeds: int) -> None:
    """Book `proceeds` against the pieces, split by quantity (the parts add up exactly)."""
    whole = sum(p.qty for p in pieces)
    done, cum = 0, 0
    for p in pieces:
        cum += p.qty
        part = proceeds * cum // whole - done
        done += part
        led.realized.append(
            Realization(
                trade_id=t.trade_id,
                ts=t.ts,
                day=realm_day(t.ts),
                house_id=t.house_id,
                sku_id=t.sku_id,
                side=t.side,
                strategy=p.strategy or t.strategy,
                opp_id=p.opp_id,
                qty=p.qty,
                proceeds=part,
                cost=p.cost,
                held_days=(t.ts - p.ts).total_seconds() / 86400,
            )
        )


def replay(trades: Iterable[Trade], until: datetime | None = None) -> Ledger:
    """Apply trades in order (those before `until` only, when given)."""
    led = Ledger()
    batches: dict[int, int] = {}  # batch -> reagent cost so far
    batch_out: set[int] = set()
    for t in order(trades):
        if until is not None and t.ts >= until:
            break
        apply(led, t, batches, batch_out)
    return led


def apply(led: Ledger, t: Trade, batches: dict[int, int], batch_out: set[int]) -> None:
    check_shape(t)
    led.trades += 1
    pos = led.positions.setdefault((t.house_id, t.sku_id), Position(t.house_id, t.sku_id))
    flow = cash_flow(t)
    if flow:
        led.cash.append((t.ts, flow))
    side = t.side
    if side == "buy" or (side == "adjust" and t.qty > 0):
        pos.lots.append(Lot(t.qty, t.total, t.ts, t.trade_id, t.strategy, t.opp_id))
    elif side in ("sell", "vendor_sell") or (side == "adjust" and t.qty < 0):
        pieces = _take(pos, abs(t.qty), t)
        _realize(led, t, pieces, t.total - t.cut)
    elif side == "craft_in":
        assert t.batch is not None
        if t.batch in batch_out:
            raise LedgerError(t.trade_id, "this craft's product was already received")
        pieces = _take(pos, t.qty, t)
        batches[t.batch] = batches.get(t.batch, 0) + sum(p.cost for p in pieces)
    elif side == "craft_out":
        if t.batch is None:
            cost = t.total
        else:
            if t.batch not in batches:
                raise LedgerError(t.trade_id, "a crafted product needs its reagents first")
            if t.batch in batch_out:
                raise LedgerError(t.trade_id, "a craft has one product row")
            batch_out.add(t.batch)
            cost = batches[t.batch]
        led.craft_cost[t.trade_id] = cost
        pos.lots.append(Lot(t.qty, cost, t.ts, t.trade_id, t.strategy or "craft", t.opp_id))
    elif side == "deposit_lost":
        led.realized.append(
            Realization(
                trade_id=t.trade_id,
                ts=t.ts,
                day=realm_day(t.ts),
                house_id=t.house_id,
                sku_id=t.sku_id,
                side=side,
                strategy=t.strategy,
                opp_id=t.opp_id,
                qty=0,
                proceeds=0,
                cost=t.total,
                held_days=0.0,
            )
        )
    elif side == "move":
        assert t.to_house is not None
        pieces = _take(pos, t.qty, t)
        dest = led.positions.setdefault((t.to_house, t.sku_id), Position(t.to_house, t.sku_id))
        for piece in pieces:  # the oldest first, as all lots of a position
            insort(dest.lots, piece, key=lambda lot: (lot.ts, lot.trade_id))


ByUse = dict[tuple[int, int], list[int]]  # per house and sku the units of each use


def stock_by_use(
    trades: Iterable[Trade],
    use: Callable[[Trade], int],
    uses: int,
    since: Mapping[int, datetime],
) -> tuple[ByUse, ByUse]:
    """The units held, by what they are there for: `use` says it of a trade that brings some, 0 for
    the crafts and more the sooner they are to be sold. A craft takes the units of the lowest use
    first, everything else those of the highest. (In `replay` the oldest ones leave first, for
    their cost.) And the units that crafts took after `since`, per house."""
    stock: defaultdict[tuple[int, int], list[int]] = defaultdict(lambda: [0] * uses)
    crafted: defaultdict[tuple[int, int], list[int]] = defaultdict(lambda: [0] * uses)
    for t in order(trades):
        here = stock[t.house_id, t.sku_id]
        if t.side in ("buy", "craft_out") or (t.side == "adjust" and t.qty > 0):
            here[use(t)] += t.qty
        elif t.side != "deposit_lost":
            there, ways = [0] * uses, range(uses)
            if t.side != "craft_in":
                ways = ways[::-1]
                if t.to_house is not None:
                    there = stock[t.to_house, t.sku_id]
            elif t.house_id in since and t.ts > since[t.house_id]:
                there = crafted[t.house_id, t.sku_id]
            left = abs(t.qty)
            for k in ways:
                n = min(left, here[k])
                here[k] -= n
                there[k] += n
                left -= n
    return stock, crafted


def validate(trades: Iterable[Trade]) -> Ledger:
    """Replay everything; raises `LedgerError` at the first trade that cannot apply."""
    return replay(trades)


# -- profit and loss ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PnlRow:
    key: object
    qty: int
    proceeds: int
    cost: int  # of the units sold, and the lost deposits
    deposits_lost: int  # the part of `cost` that is lost deposits
    trades: int

    @property
    def profit(self) -> int:
        return self.proceeds - self.cost


GROUPS = ("day", "item", "strategy", "house")


def pnl(
    realized: Iterable[Realization],
    group: str,
    first: date | None = None,
    last: date | None = None,
) -> list[PnlRow]:
    """Realized profit per realm day, sku ("item"), strategy or house, for the realm days
    `first..last` (inclusive; open when None). The rows add up to `pnl_total`."""
    if group not in GROUPS:
        raise ValueError(f"group must be one of {GROUPS}")
    acc: dict[object, list[int]] = {}
    seen: dict[object, set[int]] = {}
    for r in realized:
        if (first is not None and r.day < first) or (last is not None and r.day > last):
            continue
        k: object = {
            "day": r.day,
            "item": r.sku_id,
            "strategy": r.strategy,
            "house": r.house_id,
        }[group]
        a = acc.setdefault(k, [0, 0, 0, 0])
        a[0] += r.qty
        a[1] += r.proceeds
        a[2] += r.cost
        if r.side == "deposit_lost":
            a[3] += r.cost
        seen.setdefault(k, set()).add(r.trade_id)
    return [PnlRow(k, a[0], a[1], a[2], a[3], len(seen[k])) for k, a in acc.items()]


def pnl_total(
    realized: Iterable[Realization], first: date | None = None, last: date | None = None
) -> int:
    return sum(
        r.profit
        for r in realized
        if (first is None or r.day >= first) and (last is None or r.day <= last)
    )


# -- value and net worth -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Value:
    liquidation: int | None  # proceeds(n * (min_price - UNDERCUT)); None: nothing listed
    fair: int | None  # proceeds(n * fv); None: no fair value


def value(qty: int, min_price: int | None, fv: int | None, cut_bps: int) -> Value:
    """Unrealized value of `qty` units held (spec 09 section 3)."""
    liq = None
    if min_price is not None and min_price > 0:
        liq = fees.proceeds(qty * max(min_price - UNDERCUT, 0), cut_bps)
    fair = None if fv is None else fees.proceeds(qty * fv, cut_bps)
    return Value(liq, fair)


def positions_value(
    positions: Iterable[Position],
    price: Callable[[int, int], int | None],
    cut_bps: Mapping[int, int],
) -> tuple[int, int]:
    """Liquidation value of positions at `price(house, sku)` (the lowest listed price);
    a position without a price counts at its cost basis. Returns (value, at cost)."""
    total, at_cost = 0, 0
    for p in positions:
        if not p.lots:
            continue
        v = value(p.qty, price(p.house_id, p.sku_id), None, cut_bps.get(p.house_id, 500))
        if v.liquidation is None:
            total += p.cost_basis
            at_cost += p.cost_basis
        else:
            total += v.liquidation
    return total, at_cost


@dataclass(frozen=True, slots=True)
class Anchor:
    ts: datetime
    copper: int


def wallet_at(
    at: datetime, anchors: Sequence[Anchor], cash: Sequence[tuple[datetime, int]]
) -> int | None:
    """Wallet gold at `at` (exclusive): the last wallet entry before it plus the cash
    flows since, or, before the first entry, that entry minus the flows in between.
    None without any entry. A trade at the same time as an entry is part of it."""
    if not anchors:
        return None
    srt = sorted(anchors, key=lambda a: a.ts)
    before = [a for a in srt if a.ts < at]
    if before:
        a = before[-1]
        return a.copper + sum(c for ts, c in cash if a.ts < ts < at)
    a = srt[0]
    return a.copper - sum(c for ts, c in cash if at <= ts <= a.ts)


@dataclass(frozen=True, slots=True)
class WorthPoint:
    day: date
    wallet: int | None
    positions: int  # liquidation value at the day's last lowest price (or cost)
    at_cost: int  # part of `positions` counted at cost (no price that day)
    cost_basis: int

    @property
    def total(self) -> int:
        return (self.wallet or 0) + self.positions


def net_worth_series(
    trades: Sequence[Trade],
    anchors: Sequence[Anchor],
    close_min: Callable[[date, int, int], int | None],
    cut_bps: Mapping[int, int],
    first: date,
    last: date,
) -> list[WorthPoint]:
    """One point per realm day: wallet + liquidation value of the positions at the end of
    the day, priced at `close_min(day, house, sku)` (spec 09 section 3). The ledger is
    walked once: each day applies its own trades to the state of the day before."""
    out: list[WorthPoint] = []
    srt = order(trades)
    flows = [(t.ts, c) for t in srt if (c := cash_flow(t))]
    led = Ledger()
    batches: dict[int, int] = {}
    batch_out: set[int] = set()
    i = 0
    d = first
    while d <= last:
        end = day_end(d)
        while i < len(srt) and srt[i].ts < end:
            apply(led, srt[i], batches, batch_out)
            i += 1
        opens = led.open_positions()
        pv, at_cost = positions_value(opens, partial(close_min, d), cut_bps)
        out.append(
            WorthPoint(
                day=d,
                wallet=wallet_at(end, anchors, flows),
                positions=pv,
                at_cost=at_cost,
                cost_basis=sum(p.cost_basis for p in opens),
            )
        )
        d += timedelta(days=1)
    return out


# -- advice scoring ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Outcome:
    opp_id: int
    qty_sold: int
    proceeds: int
    cost: int
    days: float  # quantity-weighted days from purchase to sale

    @property
    def profit(self) -> int:
        return self.proceeds - self.cost


def outcomes(realized: Iterable[Realization]) -> dict[int, Outcome]:
    """Realized result of the units bought from each opportunity (P10 task 7): sales of
    its lots and the deposits lost on it."""
    acc: dict[int, list[float]] = {}
    for r in realized:
        if r.opp_id is None:
            continue
        a = acc.setdefault(r.opp_id, [0, 0, 0, 0.0])
        a[0] += r.qty
        a[1] += r.proceeds
        a[2] += r.cost
        a[3] += r.held_days * r.qty
    return {
        k: Outcome(k, int(a[0]), int(a[1]), int(a[2]), a[3] / a[0] if a[0] else 0.0)
        for k, a in acc.items()
    }


@dataclass(frozen=True, slots=True)
class Prediction:
    """What the opportunity predicted when the user logged "I bought this" (`trade_advice`)."""

    opp_id: int
    strategy: str
    units: int  # what the plan recommended, of a craft the units it makes
    exp_profit: int  # for all of them
    cons_profit: int
    days_to_sell: float | None


@dataclass(frozen=True, slots=True)
class AdviceScore:
    """Predicted against realized for one acted-on opportunity (P10 task 7, stored for P16)."""

    opp_id: int
    strategy: str
    bought: int  # units logged with this opp_id
    sold: int  # of those, sold (or vendored, or written off)
    pred_profit: int  # the prediction scaled to the units sold
    realized: int  # profit realized on the units sold
    pred_days: float | None
    days: float | None  # quantity-weighted days held until sold
    done: bool  # every unit bought has been sold

    @property
    def error(self) -> int:
        return self.realized - self.pred_profit


def score_advice(
    predictions: Iterable[Prediction], trades: Iterable[Trade], realized: Iterable[Realization]
) -> list[AdviceScore]:
    """One score per prediction: the prediction per unit (`exp_profit / units`) times the
    units sold, rounded half up, against the profit the ledger realized on those units."""
    bought: dict[int, int] = {}
    for t in trades:
        if t.opp_id is not None and t.side in ("buy", "craft_out"):
            bought[t.opp_id] = bought.get(t.opp_id, 0) + t.qty
    outs = outcomes(realized)
    scores = []
    for p in predictions:
        o = outs.get(p.opp_id)
        sold = o.qty_sold if o else 0
        n = bought.get(p.opp_id, 0)
        scores.append(
            AdviceScore(
                opp_id=p.opp_id,
                strategy=p.strategy,
                bought=n,
                sold=sold,
                pred_profit=share(p.exp_profit, sold, p.units) if p.units > 0 else 0,
                realized=o.profit if o else 0,
                pred_days=p.days_to_sell,
                days=o.days if o and sold else None,
                done=n > 0 and sold >= n,
            )
        )
    return scores
