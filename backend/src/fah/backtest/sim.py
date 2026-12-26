"""The trading simulation (spec 11 section 2): buys that fill a snapshot late, postings
that sell after the units ahead of them, deposits and expiries. Pure: the caller hands in
one `StepView` per snapshot of the clock, a function that decides what to buy and one that
prices a re-posting. The state is plain data, so a run can be stopped and resumed.

What happens at a snapshot `t`, in this order:

1. open postings sell from the units the market sold in `(t_prev, t]`, then expire;
2. the buys decided at the snapshot before are filled against the book of `t`;
3. units that are due are posted (deposit paid);
4. new buys are decided;
5. the units ahead of each open posting are counted, for step 1 of the next snapshot.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from fah.pipeline.metrics import buy_cost, buy_up_to
from fah.strategy import fees
from fah.strategy.planner import EPS, Book, House, largest_affordable, units_below

MAX_FILL_GAP = timedelta(minutes=120)  # a buy later than this after its decision is off
PAUSE_GAP = timedelta(minutes=75)  # a longer gap between snapshots is a pause ...
PAUSE_HOURS = timedelta(hours=12)  # ... and the sales of the hours after it are doubtful
JITTER = timedelta(minutes=5)  # snapshots come a few seconds more or less than an hour apart
FILL_SHARE_OTHER = 0.5  # share of the sales past the units ahead that are ours (not commodity)

Key = tuple[int, int]  # (house, sku)


@dataclass(frozen=True, slots=True)
class Leg:
    """A limit order: up to `qty` units of `sku` on `house` at or below `limit`."""

    house: int
    sku: int
    qty: int
    limit: int


@dataclass(frozen=True, slots=True)
class Prediction:
    buy_cost: int
    exp_profit: int
    cons_profit: int
    days_to_sell: float
    q: float | None
    duration: int | None = None  # minutes of the first posting


@dataclass(frozen=True, slots=True)
class Order:
    strategy: str
    tier: str | None
    sell_house: int
    sku: int  # what is sold; the leg's sku except for a craft
    qty: int  # units to sell when every leg fills
    sell_price: int
    duration: int
    legs: tuple[Leg, ...]
    predicted: Prediction
    post_at: datetime | None = None  # cycle trades: not before the sell window
    to_vendor: bool = False  # sold to a vendor at `sell_price` as soon as bought
    craft: bool = False  # the legs are reagents: nothing is made unless all are bought
    fixed_cost: int = 0  # craft: reagents bought from a vendor
    crafts: int = 0  # how often the recipe is made
    cooldown: str | None = None  # what the craft's cooldown blocks (`allocator.cooldown_key`)
    cooldown_s: int = 0

    @property
    def buy_house(self) -> int:
        return self.legs[0].house if self.legs else self.sell_house


@dataclass(frozen=True, slots=True)
class Relist:
    """What to do with units whose posting expired."""

    price: int
    duration: int
    to_vendor: bool = False
    post_at: datetime | None = None


@dataclass(slots=True)
class Posting:
    qty: int
    left: int
    price: int
    at: datetime
    until: datetime
    deposit: int
    ahead: int = 0  # units below `price` in the book of the last snapshot


@dataclass(slots=True)
class Trade:
    """Units bought for one order, and what became of them."""

    strategy: str
    tier: str | None
    buy_house: int
    sell_house: int
    sku: int
    decided: datetime
    opened: datetime
    planned_qty: int
    qty: int
    cost: int
    predicted: Prediction
    price: int  # the price and duration of the next posting
    duration: int
    post_at: datetime | None = None
    left: int = 0
    gross: int = 0  # sale totals before the cut
    cut: int = 0
    deposit_lost: int = 0
    posting: Posting | None = None
    needs_price: bool = False  # the posting expired: ask for a new price
    n_postings: int = 0
    n_expired: int = 0
    first_sold: int | None = None  # units sold by the first posting, once it is over
    first_qty: int = 0
    copper_days: float = 0.0  # cost of the units held x days held
    after_pause: bool = False
    unmade: bool = False  # a craft that lacks a reagent: held at cost
    closed: datetime | None = None

    @property
    def cost_left(self) -> int:
        """Cost basis of the units still held."""
        return self.cost - self.cost * (self.qty - self.left) // self.qty

    @property
    def fees(self) -> int:
        return self.cut + self.deposit_lost

    @property
    def profit(self) -> int:
        """Realized profit: what came in, less the cost of the units sold."""
        return self.gross - self.fees - (self.cost - self.cost_left)


@dataclass(slots=True)
class StepView:
    """What is known at one snapshot of the clock."""

    ts: datetime
    books: Mapping[int, Mapping[int, Book]]  # house -> sku -> book
    sold: Mapping[Key, int]  # units the market sold since the view before
    stale: frozenset[Key] | Callable[[int, int], bool] = frozenset()  # no newer book than before
    fair: Callable[[int, int], int | None] = lambda _house, _sku: None  # the day's fair value

    def is_stale(self, house: int, sku: int) -> bool:
        return self.stale(house, sku) if callable(self.stale) else (house, sku) in self.stale


@dataclass(frozen=True)
class SimConfig:
    budget: int
    houses: Mapping[int, House]
    vendor_sell: Mapping[int, int | None]
    commodity: frozenset[int]


@dataclass(slots=True)
class OrderStat:
    """How the decided buys filled, per (strategy, tier, pause or not, UTC day)."""

    orders: int = 0
    filled_orders: int = 0  # at least one unit
    planned_units: int = 0
    filled_units: int = 0
    share_sum: float = 0.0  # sum over the orders of filled / planned

    def add(self, planned: int, filled: int) -> None:
        self.orders += 1
        self.filled_orders += filled > 0
        self.planned_units += planned
        self.filled_units += filled
        self.share_sum += filled / planned if planned else 0.0


@dataclass
class SimState:
    cash: int
    prev: datetime | None = None
    pause_until: datetime | None = None
    open: list[Trade] = field(default_factory=list)
    closed: list[Trade] = field(default_factory=list)
    pending: list[Order] = field(default_factory=list)
    pending_paused: bool = False  # `pending` was decided in the hours after a pause
    # units we bought that the recorded books still show, per (house, sku) and price
    taken: dict[Key, dict[int, int]] = field(default_factory=dict)
    orders: dict[tuple[str, str | None, str, datetime], OrderStat] = field(default_factory=dict)
    # cooldown key: (when the cooldown ends, characters it holds)
    waiting: dict[str, list[tuple[datetime, int]]] = field(default_factory=dict)
    equity: list[tuple[datetime, int, int]] = field(default_factory=list)  # ts, cash, stock

    def on_cooldown(self, key: str, now: datetime) -> int:
        """How many characters still wait for this cooldown at `now`."""
        return sum(n for until, n in self.waiting.get(key, []) if until > now)

    def held(self) -> dict[int, int]:
        """Cost basis of the stock per sku, every house."""
        out: dict[int, int] = {}
        for t in self.open:
            out[t.sku] = out.get(t.sku, 0) + t.cost_left
        return out


# (view with our own purchases off the books, state) -> orders
Decide = Callable[[StepView, SimState], list[Order]]
# (view, trade) -> the new price, or None to try again at the next snapshot
Reprice = Callable[[StepView, Trade], Relist | None]


def buy_leg(book: Book, leg: Leg, cash: int) -> tuple[int, int]:
    """`(units, cost)`: units still at or below the limit, up to the quantity and cash."""
    units, _ = buy_up_to(book, leg.limit)
    units = largest_affordable(book, min(units, leg.qty), cash)
    return (units, buy_cost(book, units).cost) if units > 0 else (0, 0)


def _less(book: Book, off: Mapping[int, int]) -> list[tuple[int, int]]:
    return [(p, q - off.get(p, 0)) for p, q in book if q > off.get(p, 0)]


class Simulator:
    def __init__(
        self,
        config: SimConfig,
        decide: Decide,
        reprice: Reprice,
        state: SimState | None = None,
    ) -> None:
        self.config = config
        self.decide = decide
        self.reprice = reprice
        self.state = state or SimState(cash=config.budget)
        self.last_view: StepView | None = None

    # -- one snapshot ---------------------------------------------------------------

    def step(self, raw: StepView, *, trade: bool = True) -> None:
        """`trade=False`: no new buys (before the window's first decision)."""
        s = self.state
        gap = None if s.prev is None else raw.ts - s.prev
        if gap is not None and gap <= timedelta(0):
            raise ValueError("snapshots must come in time order")
        if gap is not None and gap > PAUSE_GAP:
            s.pause_until = raw.ts + PAUSE_HOURS
        view = self._without_ours(raw)
        if gap is not None and s.prev is not None:
            self._sell(view, s.prev, gap)
        if self._fill_buys(view, gap):
            view = self._without_ours(raw)
        self._post(view)
        s.pending = self.decide(view, s) if trade else []
        s.pending_paused = self._paused(raw.ts)
        for t in s.open:
            if t.posting is not None:
                t.posting.ahead = units_below(
                    self._book(view, t.sell_house, t.sku), t.posting.price
                )
        s.equity.append((raw.ts, s.cash, sum(self.liquidation(view, t) for t in s.open)))
        s.prev = raw.ts
        self.last_view = view

    @staticmethod
    def _book(view: StepView, house: int, sku: int) -> Book:
        return view.books.get(house, {}).get(sku, ())

    def _paused(self, ts: datetime) -> bool:
        p = self.state.pause_until
        return p is not None and ts <= p

    def _without_ours(self, raw: StepView) -> StepView:
        """The view with the units we bought taken off the books. The recorded book keeps
        showing them until somebody bought them in history; without this the same cheap
        listing would be bought again at every snapshot."""
        taken = self.state.taken
        if not taken:
            return raw
        books = {h: dict(b) for h, b in raw.books.items()}
        for (house, sku), off in list(taken.items()):
            book = books.get(house, {}).get(sku, ())
            there = dict(book)
            left = {p: min(n, there[p]) for p, n in off.items() if p in there}
            if not left:
                del taken[(house, sku)]
                continue
            taken[(house, sku)] = left
            books[house][sku] = _less(book, left)
        return StepView(raw.ts, books, raw.sold, raw.stale, raw.fair)

    # -- 1. sales and expiries ---------------------------------------------------------

    def _sell(self, view: StepView, prev: datetime, gap: timedelta) -> None:
        s = self.state
        groups: dict[Key, list[Trade]] = {}
        for t in s.open:
            t.copper_days += t.cost_left * (gap / timedelta(days=1))
            if t.posting is not None:
                groups.setdefault((t.sell_house, t.sku), []).append(t)
        for (house, sku), trades in groups.items():
            v = view.sold.get((house, sku), 0)
            share = 1.0 if sku in self.config.commodity else FILL_SHARE_OTHER
            # our own cheaper (then older) postings are ahead of the dearer ones too
            own = 0
            trades.sort(key=lambda t: (t.posting.price, t.posting.at) if t.posting else (0, prev))
            for t in trades:
                p = t.posting
                assert p is not None
                m = p.left
                seen = v
                if p.until < view.ts - JITTER:  # it expired within the interval: its part
                    seen = math.floor(v * max(0.0, (p.until - prev) / gap) + EPS)
                n = min(m, math.floor(max(0, seen - p.ahead - own) * share + EPS))
                own += m
                if n > 0:
                    self._sold(t, p, n, view.ts)
                if p.left == 0 or p.until <= view.ts + JITTER:
                    self._over(t, p)
        self._close(view.ts)

    def _sold(self, t: Trade, p: Posting, n: int, ts: datetime) -> None:
        cut_bps = self.config.houses[t.sell_house].cut_bps
        total = n * p.price
        cut = fees.cut(total, cut_bps)
        done = p.qty - p.left
        back = p.deposit * (done + n) // p.qty - p.deposit * done // p.qty
        p.left -= n
        t.left -= n
        t.gross += total
        t.cut += cut
        self.state.cash += total - cut + back
        t.after_pause = t.after_pause or self._paused(ts)

    def _over(self, t: Trade, p: Posting) -> None:
        """The posting sold out or expired: the deposit of the unsold units is lost."""
        t.deposit_lost += p.deposit - p.deposit * (p.qty - p.left) // p.qty
        if t.first_sold is None:
            t.first_sold = p.qty - p.left
        if p.left > 0:
            t.n_expired += 1
            t.needs_price = True
        t.posting = None

    def _close(self, ts: datetime) -> None:
        s = self.state
        for t in s.open:
            if t.left == 0:
                t.closed = ts
                s.closed.append(t)
        s.open = [t for t in s.open if t.left > 0]

    # -- 2. buys ---------------------------------------------------------------------------

    def _fill_buys(self, view: StepView, gap: timedelta | None) -> bool:
        s = self.state
        bought = False
        # units bought in this step: the view's books still show them
        now: dict[Key, dict[int, int]] = {}
        for o in s.pending:
            assert s.prev is not None and gap is not None
            late = gap > MAX_FILL_GAP
            fills: list[tuple[int, int]] = []
            budget = s.cash
            for leg in o.legs:
                units = cost = 0
                if not late and not view.is_stale(leg.house, leg.sku):
                    key = (leg.house, leg.sku)
                    book = _less(self._book(view, *key), now.get(key, {}))
                    units, cost = buy_leg(book, leg, budget)
                    rest = units
                    for price, qty in book:
                        if rest == 0:
                            break
                        k = min(rest, qty)
                        for off in (s.taken.setdefault(key, {}), now.setdefault(key, {})):
                            off[price] = off.get(price, 0) + k
                        rest -= k
                budget -= cost
                fills.append((units, cost))
            planned = sum(leg.qty for leg in o.legs)
            units = sum(u for u, _ in fills)
            pause = "pause" if s.pending_paused else ""
            day = s.prev.replace(hour=0, minute=0, second=0, microsecond=0)
            s.orders.setdefault((o.strategy, o.tier, pause, day), OrderStat()).add(planned, units)
            if units or (o.craft and not o.legs and not late):
                bought = True
                self._open(o, fills, view.ts)
        s.pending = []
        self._close(view.ts)
        return bought

    def _open(self, o: Order, fills: list[tuple[int, int]], ts: datetime) -> None:
        s = self.state
        assert s.prev is not None
        cost = sum(c for _, c in fills)
        qty = sum(u for u, _ in fills)
        unmade = False
        if o.craft:
            made = all(u == leg.qty for (u, _), leg in zip(fills, o.legs, strict=True))
            made = made and o.fixed_cost <= s.cash - cost
            unmade = not made
            if made:
                cost += o.fixed_cost
                qty = o.qty
                if o.cooldown is not None:
                    until = ts + timedelta(seconds=o.cooldown_s)
                    s.waiting.setdefault(o.cooldown, []).append((until, o.crafts))
        s.cash -= cost
        t = Trade(
            strategy=o.strategy,
            tier=o.tier,
            buy_house=o.buy_house,
            sell_house=o.sell_house,
            sku=o.sku,
            decided=s.prev,
            opened=ts,
            planned_qty=o.qty,
            qty=qty,
            cost=cost,
            predicted=o.predicted,
            price=o.sell_price,
            duration=o.duration,
            post_at=o.post_at,
            left=qty,
            after_pause=s.pending_paused,
            unmade=unmade,
        )
        s.open.append(t)
        if o.to_vendor:
            self._vendor(t, o.sell_price)

    def _vendor(self, t: Trade, price: int) -> None:
        """A vendor takes everything at once, without a cut."""
        t.gross += t.left * price
        self.state.cash += t.left * price
        t.left = 0

    # -- 3. postings -------------------------------------------------------------------------

    def _post(self, view: StepView) -> None:
        s = self.state
        for t in s.open:
            if t.posting is not None or t.unmade:
                continue
            if t.needs_price:
                r = self.reprice(view, t)
                if r is None:
                    continue
                # the hour it has waited for stays: `metrics.overdue` counts from there
                t.price, t.duration, t.post_at = r.price, r.duration, r.post_at or t.post_at
                t.needs_price = False
                if r.to_vendor:
                    self._vendor(t, r.price)
                    continue
            if t.post_at is not None and t.post_at > view.ts:
                continue
            house = self.config.houses[t.sell_house]
            vs = self.config.vendor_sell.get(t.sku)

            def deposit(
                n: int, vs: int | None = vs, d: int = t.duration, m: int = house.deposit_mult
            ) -> int:
                return fees.deposit(vs, n, d, m) or 0  # unknown vendor price: counted as 0

            n = t.left
            if deposit(n) > s.cash:  # post what the cash allows, the rest afterwards
                n = min(n, s.cash // max(1, deposit(1)))
                while n > 0 and deposit(n) > s.cash:
                    n -= 1
                if n <= 0:
                    continue
            dep = deposit(n)
            s.cash -= dep
            t.posting = Posting(
                n, n, t.price, view.ts, view.ts + timedelta(minutes=t.duration), dep
            )
            t.n_postings += 1
            if t.n_postings == 1:
                t.first_qty = n
        self._close(view.ts)

    # -- the stock's value --------------------------------------------------------------------

    def left_value(self, t: Trade) -> int:
        """`liquidation` in the book of the last snapshot."""
        assert self.last_view is not None
        return self.liquidation(self.last_view, t) if t.left else 0

    def liquidation(self, view: StepView, t: Trade) -> int:
        """`proceeds(n * p)` with `p` the lower of the lowest listing less 1 copper and the
        fair value (spec 11 section 2): when the normal listings are bought out, the lowest
        one left can ask ten times the price. At cost when the item is not listed or the
        units are reagents of a craft that was not made."""
        book = self._book(view, t.sell_house, t.sku)
        if t.unmade or not book:
            return t.cost_left
        price = max(1, book[0][0] - 1)
        fair = view.fair(t.sell_house, t.sku)
        if fair is not None:
            price = max(1, min(price, fair))
        return fees.proceeds(t.left * price, self.config.houses[t.sell_house].cut_bps)
