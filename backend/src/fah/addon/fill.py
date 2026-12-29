"""The units that a booking lacks (spec 13 sections 3.7 and 3.8).

The ledger refuses a trade of units that it does not hold, and gathered goods never had a
purchase. `fill` walks through all trades of an item in the order in which the ledger will replay
them, and writes before each of them what it lacks. A sale to a merchant gets only the units that
are held: the rest was loot. What is missing depends on units alone, never on what they cost, and
no item depends on another.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

from fah.addon.model import (
    BLACKWATER,
    GUESS,
    LedgerChange,
    NewRow,
    Row,
    ShopBuy,
    Source,
    Tie,
    Why,
)
from fah.ledger.core import VENDOR_NOTE, LedgerError, Trade, share

# What happens in one moment happens in this order: the trades of the ledger by their ids, the
# rows of the entries, the sales to merchants, and what is made here for the next second.
TRADE, ROW, SALE, MADE = range(4)
# Steps that one call may walk again: a few seconds. The simulated evenings need six; a file made
# by hand could ask for the square of its records.
AGAIN = 1_000_000


@dataclass(frozen=True, slots=True)
class Draft:
    """A row that a booking writes. A sale to a merchant has no house yet: `row` says how many
    units are to be sold, and where they are held decides about the rows."""

    row: Row
    key: str  # the two as in `NewRow`
    ties: tuple[Tie, ...]
    home: int  # home house of the character
    avoid: frozenset[int] = frozenset()  # houses for which the user has said what was sold there


class _Step(NamedTuple):
    """What a trade does with the units of its item."""

    at: float  # a trade logged by hand can have a fraction of a second
    rank: int
    n: int  # id of a trade, place among the drafts
    house: int
    units: int  # above 0 they come in, below 0 they go out
    to: int | None  # where a `move` takes them
    what: Trade | Draft | None  # None: a purchase at a merchant


Goods = tuple[ShopBuy, Tie | None]  # with the link of the row it had until now
Rests = Callable[[Trade], tuple[int, tuple[Tie, ...]]]  # home house of a trade, and its links
Placed = tuple[tuple[int, int], NewRow]  # with its second and its rank


def part(total: int, done: int, units: int, whole: int) -> int:
    """The money of the next units of a row of which `done` have theirs: all parts add up."""
    return share(total, done + units, whole) - share(total, done, whole)


def fill(
    source: Source,
    today: Mapping[int, Sequence[Trade]],
    change: LedgerChange,
    drafts: Sequence[Draft],
    goods: Iterable[Goods],
    rests: Rests,
    costs: Mapping[tuple[int, int], int],
) -> list[NewRow]:
    """All rows to be written, in the order in which they get their ids.

    `today`: the trades of the items to look at, by sku, without guesses and purchases at
    merchants; `change` says what becomes of them, and deletes the sales to merchants that are
    made again. `goods`: the purchases at merchants that nothing uses, the oldest first. `rests`:
    of a trade as the change leaves it.
    `costs`: (house, sku) -> cost of one, for units of the drafts that nobody has bought.

    `LedgerError` when a trade logged by hand would lack units that it has today."""
    steps: dict[int, list[_Step]] = {
        sku: [
            _step(change.update.get(t.trade_id, t))
            for t in trades
            if t.trade_id not in change.delete and t.side != "deposit_lost"
        ]
        for sku, trades in today.items()
    }
    out: list[Placed] = []
    for n, draft in enumerate(drafts):
        row = draft.row
        if row.house is not None:
            out.append(((row.ts, ROW), NewRow(row, draft.key, "", draft.ties)))
        if row.sku is not None and row.side != "deposit_lost":
            steps.setdefault(row.sku, []).append(_draft(n, draft))
    known = _Known(source, defaultdict(list), rests, costs, AGAIN)
    for buy, tie in goods:
        known.goods[buy.sku].append((buy, tie))
    for sku, own in steps.items():
        walk = _Walk(known, sku, own)
        if walk.lacks:
            walk.keep_within(_limits(known, sku, own, today[sku], change.delete))
        out += walk.bought + walk.made
    out.sort(key=lambda placed: placed[0])
    return [new for _, new in out]


def _limits(
    known: _Known, sku: int, own: Iterable[_Step], today: Iterable[Trade], gone: Collection[int]
) -> Mapping[int, int]:
    """How many units each trade logged by hand may lack: as many as it does today."""
    trades = [t for t in today if t.side != "deposit_lost"]
    lacks = _Walk(known, sku, [_step(t) for t in trades]).lacks
    # Made again, the sales to merchants can take other units than they did, and then not even a
    # booking of nothing would hold. If it is so, what is missing without them counts.
    rest = [_step(t) for t in trades if t.side != "vendor_sell" or t.trade_id not in gone]
    sales = [step for step in own if step.rank == SALE]  # new ones do no harm: they give way
    try:
        _Walk(known, sku, [*rest, *sales]).keep_within(lacks)
    except LedgerError:
        return _Walk(known, sku, rest).lacks
    return lacks


def _step(t: Trade) -> _Step:
    units = t.qty if t.side in ("buy", "craft_out", "adjust") else -t.qty
    return _Step(t.ts.timestamp(), TRADE, t.trade_id, t.house_id, units, t.to_house, t)


def _draft(n: int, draft: Draft) -> _Step:
    row = draft.row
    if row.house is None:
        return _Step(row.ts, SALE, n, 0, -row.qty, None, draft)
    units = row.qty if row.side in ("buy", "craft_out") else -row.qty
    return _Step(row.ts, ROW, n, row.house, units, row.to_house, draft)


@dataclass(slots=True)
class _Known:
    """What the walks of all items share."""

    source: Source
    goods: defaultdict[int, list[Goods]]  # by sku
    rests: Rests
    costs: Mapping[tuple[int, int], int]
    again: int  # steps that may still be walked again


class _Walk:
    """All trades of one item in the order of time, and the rows that they need."""

    def __init__(self, known: _Known, sku: int, steps: Sequence[_Step]) -> None:
        self.known, self.sku, self.steps = known, sku, steps
        self.most: dict[tuple[int, int], int] = {}  # (sale to a merchant, house) -> units at most
        self._walk()

    def keep_within(self, limits: Mapping[int, int]) -> None:
        """Walks again until no trade logged by hand lacks more units than it does today."""
        while True:
            over = ((i, units - limits.get(i, 0)) for i, units in self.lacks.items())
            first = next(((i, units) for i, units in over if units > 0), None)
            if first is None:
                return
            self._give_way(*first)
            self._count_again()
            self._walk()

    def _give_way(self, trade_id: int, units: int) -> None:
        """The latest sale to a merchant before the trade keeps so many units: whose units a
        merchant got is a guess, the trade is not. First one that took them from the same house.
        Last one of the other faction: it can have left an auction on 114 without units, which
        then took them from Blackwater."""
        source = self.known.source
        house = source.trades[trade_id].house_id
        other = source.home_of(source.trades[trade_id]) if house == BLACKWATER else BLACKWATER
        sales = self.sold[: self.before[trade_id]]
        if not sales or self.known.again <= 0:
            raise LedgerError(trade_id, f"a trade logged by hand would lack {units} units")
        near = {house: 0, other: 1}
        n, place, qty = min(reversed(sales), key=lambda sale: near.get(sale[1], 2))
        self.most[n, place] = qty - units

    def _walk(self) -> None:
        self.bought: list[Placed] = []  # purchases at merchants that a trade needed
        self.came: list[_Step] = []  # their units
        self.free: defaultdict[int, list[Goods]] = defaultdict(list)  # by home house, oldest last
        for buy, tie in reversed(self.known.goods.get(self.sku, ())):
            self.free[buy.home].append((buy, tie))
        while not self._once():
            self._count_again()

    def _count_again(self) -> None:
        self.known.again -= len(self.steps) + len(self.came)

    def _once(self) -> bool:
        """From the first trade to the last. False: a trade was given a purchase at a merchant
        that one before it would have used too."""
        self.held: defaultdict[int, int] = defaultdict(int)  # by house
        # The fewest units of a house since the moment at which a guess for this second lies. So
        # many can leave it at that moment, and no trade since then lacks them.
        self.low: dict[int, int] = {}
        self.made: list[Placed] = []
        self.sold: list[tuple[int, int, int]] = []  # to merchants: `n` of the step, house, units
        self.lacks: dict[int, int] = {}  # trade logged by hand -> units
        self.before: dict[int, int] = {}  # the same -> how many of these sales came before it
        self.short = 0.0  # when units were missing last
        last = 0.0
        for step in sorted([*self.steps, *self.came]):
            second = int(step.at)
            if last <= second - 1:
                self.low = dict(self.held)
            last = step.at
            if step.rank == SALE:
                self._sell(step)
                continue
            if self.held[step.house] + step.units < 0 and not self._bring(step, second):
                return False
            self._count(step.house, step.units)
            if step.to is not None:
                self.held[step.to] -= step.units
        return True

    def _count(self, house: int, units: int) -> None:
        self.held[house] += units
        self.low[house] = min(self.low.get(house, 0), self.held[house])

    def _sell(self, step: _Step) -> None:
        """A sale to a merchant: the units that are held, those of the home house first (3.7)."""
        draft = step.what
        assert isinstance(draft, Draft)
        row, done = draft.row, 0
        for house in (draft.home, BLACKWATER):
            most = 0 if house in draft.avoid else self.most.get((step.n, house), row.qty)
            units = min(row.qty - done, self.held[house], most)
            if units > 0:
                total = part(row.total, done, units, row.qty)
                sold = replace(row, house=house, qty=units, total=total)
                self.made.append(((row.ts, SALE), NewRow(sold, draft.key, "", draft.ties)))
                self.sold.append((step.n, house, units))
                self._count(house, -units)
                done += units
            if done < row.qty:
                self.short = step.at  # also when the second house has them: the first comes first

    def _bring(self, step: _Step, second: int) -> bool:
        """The units that a trade lacks, from the four sources of 3.8. False as in `_once`."""
        known, what, house = self.known, step.what, step.house
        if isinstance(what, Draft):
            home, key, ties, side = what.home, what.key, what.ties, what.row.side
            cost = known.costs.get((house, self.sku), 0)
        else:
            assert what is not None
            home, ties = known.rests(what)
            key, side, cost = "", what.side, 0
        lacks = -step.units - self.held[house]
        other = home if house == BLACKWATER else BLACKWATER
        near = self.low.get(other, 0)
        free = self.free[home]
        while lacks > near and free and free[-1][0].ts < second:
            buy, tie = free.pop()
            if tie is None:  # it belongs to the booking of the trade that needs it
                tie = replace(ties[0], record_id=buy.record) if ties else Tie(buy.record)
            row = Row(buy.ts, house, self.sku, "buy", buy.units, buy.total)
            self.bought.append(((buy.ts, MADE), NewRow(row, key, "merchant", (tie,))))
            self.came.append(_Step(buy.ts, MADE, 0, house, buy.units, None, None))
            if self.short > buy.ts and known.again > 0:
                return False
            self.held[house] += buy.units
            self.low[house] = self.low.get(house, 0) + buy.units
            lacks -= buy.units
        if lacks <= 0:
            return True
        self.short = step.at
        if isinstance(what, Trade) and not ties and what.trade_id in known.source.by_hand:
            self.lacks[what.trade_id], self.before[what.trade_id] = lacks, len(self.sold)

        def make(row: Row, why: Why) -> None:
            self.made.append(((row.ts, MADE), NewRow(row, key, why, ties)))

        at = second - 1
        if moved := min(lacks, near):
            row = Row(at, other, self.sku, "move", moved, 0, to_house=house, source=GUESS)
            make(row, "move")
            self.held[other] -= moved
            self.low[other] -= moved  # they leave at the earlier moment, whatever came in since
        if rest := lacks - moved:
            goods = known.source.catalogue
            price = goods.vendor_prices.get(goods.items.get(self.sku, 0))
            row = Row(at, house, self.sku, "adjust", rest, rest * cost, note="no purchase known")
            if side == "craft_in" and price is not None:
                listed = replace(row, side="buy", total=rest * price, note=VENDOR_NOTE)
                make(replace(listed, source=GUESS), "vendor")
            else:
                make(replace(row, source="form" if cost else GUESS), "unknown")
        self.held[house] += lacks
        return True
