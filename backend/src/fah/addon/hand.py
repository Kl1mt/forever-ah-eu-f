"""Trades logged by hand (spec 13 section 3.9).

What the user logged and what the addon recorded can be the same trade, and it must not be in the
ledger twice. `match` gives every entry the trades that may be it. Where the units fit, the
answer is chosen beforehand; where they do not, every entry that a trade may belong to asks. So
an entry that comes out without a `hand` has no such trade left.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from math import gcd
from operator import attrgetter
from typing import Any

from fah.addon.model import BLACKWATER, DAY, Hand, HandAnswer, Proposal, Question, Source
from fah.ledger.core import Trade

# So many steps for all entries together, and so many for all trades: each of them is compared with
# those that are the nearest before it and after it. Nobody plays so much that one is overlooked,
# but a file made by hand would keep the server busy. An overlooked one leads to a question, never
# to a booking.
MOST = 250_000


@dataclass(frozen=True, slots=True)
class _Part[T]:
    """An entry or a trade, as far as units, money and time go."""

    what: T
    of: Hashable  # the character of an entry, the goods of a trade: parts of one can be joined
    units: int
    total: int
    cut: int
    price: tuple[int, int]  # money for so many units, in lowest terms
    begin: int  # an entry can be no trade from before
    came: int
    # A letter is read later than it comes, and the user can have logged either moment: when he
    # reads it, or its own time from a file. The second one is `came` for everything else.
    read: int

    def away(self, other: _Part[Any]) -> int:
        return min(abs(self.came - other.came), abs(self.read - other.read))


type _Entry = _Part[Proposal]
type _Logged = _Part[Trade]
type _Goods = tuple[str, int, int]  # side, sku and house

_CAME = attrgetter("came")


def match(source: Source, proposals: Sequence[Proposal]) -> list[Proposal]:
    """The entries with their trades. Several purchases, sales or crafts that are one trade become
    one entry. `proposals` stand in the order of time."""
    goods = [_entry(p) for p in proposals if p.kind in ("purchase", "sale", "merchant", "lost")]
    traded = [e for e in goods if e.what.kind in ("purchase", "sale")]
    crafts = [_entry(p) for p in proposals if p.kind == "craft"]
    m = _Matching(source, len(proposals))
    m.one_and_one(goods, attrgetter("units", "total", "cut"))  # equal money first
    m.one_and_one(goods, attrgetter("units"))
    m.one_trade(traded)
    m.several_trades(traded)
    m.one_craft(crafts)
    m.no_fit([*goods, *crafts])
    out = [m.found.get(p.key, p) for p in proposals]
    return [p for p in out if p is not None]


def _part[T](
    what: T, of: Hashable, row: tuple[int, int, int], begin: int, came: int, read: int
) -> _Part[T]:
    units, total, cut = row
    n = gcd(total, units)
    return _Part(what, of, units, total, cut, (total // n, units // n), begin, came, read)


def _entry(p: Proposal) -> _Entry:
    row = p.rows[-1]  # of a craft its product, else the only one
    begin = p.ts - DAY if p.since is None else min(p.ts - DAY, p.since)
    return _part(p, p.guid, (row.qty, row.total, row.cut), begin, p.ts, max(p.ts, p.seen))


def _logged(t: Trade) -> _Logged:
    at = int(t.ts.timestamp())
    return _part(t, (t.side, t.sku_id, t.house_id), (t.qty, t.total, t.cut), at, at, at)


# --- which trades an entry may be ----------------------------------------------------------


def _houses(p: Proposal) -> tuple[int, ...]:
    """A house that is asked for, and that of a sale to a merchant, is one of these two."""
    house = p.rows[-1].house
    return (p.home, BLACKWATER) if house is None else (house,)


def _goods(p: Proposal) -> list[_Goods]:
    """Nothing for an item that the user has to search for."""
    row = p.rows[-1]
    choices = next((q.choices for q in p.questions if q.what == "sku"), ())
    skus = choices if row.sku is None else (row.sku,)
    return [(row.side, sku, house) for sku in skus for house in _houses(p)]


class _Matching:
    """The trades that no entry has yet, and the entries that have theirs."""

    def __init__(self, source: Source, entries: int) -> None:
        self.free = {i: _logged(source.trades[i]) for i in source.by_hand}
        # By the key of each entry; None: it is a part of an earlier one.
        self.found: dict[str, Proposal | None] = {}
        self.look = MOST // (entries or 1)

    def one_and_one(self, entries: Iterable[_Entry], size: Callable[[_Part[Any]], object]) -> None:
        """One trade and one entry of the same size, the nearest first. Of entries that are equally
        near, one that asks nothing comes first: about the other the user is still asked."""
        shelf = self._shelf(lambda x: (x.of, size(x)))
        by_key = {e.what.key: e for e in entries}
        pairs = [
            (e.away(x), bool(e.what.questions), key, x.what.trade_id)
            for key, e in by_key.items()
            for x in self._near([shelf.get((goods, size(e)), ()) for goods in _goods(e.what)], e)
        ]
        for *_, key, i in sorted(pairs):
            if key not in self.found and i in self.free:
                self._take([by_key[key]], [self.free[i]], "take")

    def one_trade(self, entries: Iterable[_Entry]) -> None:
        """One trade and several purchases or sales that follow each other, trade by trade."""
        for x, near in self._parts(entries):
            run = _together(near, x)
            if run:
                self._take(run, [x], "take")

    def several_trades(self, entries: Iterable[_Entry]) -> None:
        """Several trades that follow each other and one letter."""
        shelf = self._shelf(lambda x: x.of)
        for e in entries:
            if e.what.seen and e.what.key not in self.found:
                rows = self._near([shelf.get(goods, ()) for goods in _goods(e.what)], e)
                run = _together([x for x in rows if x.what.trade_id in self.free], e)
                if run:
                    self._take([e], run, "take")

    def one_craft(self, entries: Iterable[_Entry]) -> None:
        """One craft logged by hand and one entry, or several that follow each other: the nearest
        first. The user's rows stay as they are, because the ledger holds what he used."""
        # Entries of one product stand side by side here, so a run of them is one slice. There can
        # be thousands of runs of thousands, too many to look at every entry of each.
        order = sorted(entries, key=lambda e: _goods(e.what))
        place = {e.what.key: at for at, e in enumerate(order)}
        taken = bytearray(len(order))
        fits = [
            (near[last].away(x), last - first, x.what.trade_id, place[near[first].what.key])
            for x, near in self._parts(order)
            for first, last, _ in _adding_up(near, x.units)
        ]
        for _, more, i, begin in sorted(fits):
            end = begin + more + 1
            if i in self.free and 1 not in taken[begin:end]:
                self._take(order[begin:end], [self.free[i]], "mine")
                taken[begin:end] = b"\1" * (end - begin)

    def no_fit(self, entries: Iterable[_Entry]) -> None:
        """Every entry that is left names all trades that it may be, the same price first, then the
        nearest. For an item that the user has to search for, units and money have to be equal."""
        shelf = self._shelf(lambda x: x.of)
        any_item = self._shelf(lambda x: (x.what.side, x.what.house_id, x.units, x.total))
        for e in entries:
            p, goods = e.what, _goods(e.what)
            if p.key in self.found:
                continue
            if goods:
                lines = [shelf.get(key, ()) for key in goods]
            else:
                side = p.rows[-1].side
                lines = [any_item.get((side, h, e.units, e.total), ()) for h in _houses(p)]
            rows = self._near(lines, e)
            if rows:
                rows.sort(key=lambda x: (x.price != e.price, e.away(x), x.what.trade_id))
                named = tuple(x.what.trade_id for x in rows)
                self.found[p.key] = replace(p, hand=Hand(named, None))

    def _in_time(self) -> list[_Logged]:
        return sorted(self.free.values(), key=lambda x: (x.came, x.what.trade_id))

    def _shelf[K](self, key: Callable[[_Logged], K]) -> dict[K, list[_Logged]]:
        """The trades that are left, in the order of time."""
        out: dict[K, list[_Logged]] = defaultdict(list)
        for x in self._in_time():
            out[key(x)].append(x)
        return out

    def _near(self, lines: Iterable[Sequence[_Logged]], e: _Entry) -> list[_Logged]:
        """The trades on these lines from 24 hours before an entry, or from the posting of what it
        sold, until 24 hours after it was read. They share the steps of the entry, because an item
        can have a hundred variants."""
        full = [line for line in lines if line]
        look = max(1, self.look // (len(full) or 1))
        out: list[_Logged] = []
        for line in full:
            begin = bisect_left(line, e.begin, key=_CAME)
            end = bisect_right(line, e.read + DAY, key=_CAME)
            near: set[int] = set()
            for at in {bisect_left(line, e.came, key=_CAME), bisect_left(line, e.read, key=_CAME)}:
                near.update(range(max(begin, at - look), min(end, at + look)))
            out += (line[i] for i in sorted(near))
        return out

    def _parts(self, entries: Iterable[_Entry]) -> Iterator[tuple[_Logged, list[_Entry]]]:
        """The same from the other side: each trade in the order of time, and the entries that are
        left for it when its turn comes."""
        shelf: dict[Hashable, list[_Entry]] = defaultdict(list)
        for e in entries:
            for goods in _goods(e.what):
                shelf[goods].append(e)
        trades = [x for x in self._in_time() if x.of in shelf]
        look = MOST // (len(trades) or 1)
        for x in trades:
            rows = shelf[x.of]
            at = bisect_left(rows, x.came, key=_CAME)
            near = [e for e in rows[max(0, at - look) : at + look] if e.what.key not in self.found]
            yield x, [e for e in near if e.begin <= x.came <= e.read + DAY]

    def _take(self, run: Sequence[_Entry], trades: Sequence[_Logged], answer: HandAnswer) -> None:
        """These entries together are these trades."""
        hand = Hand(tuple(x.what.trade_id for x in trades), answer)
        self.found |= dict.fromkeys(e.what.key for e in run)
        self.found[run[0].what.key] = replace(_join([e.what for e in run]), hand=hand)
        for x in trades:
            del self.free[x.what.trade_id]


# --- several that are one ------------------------------------------------------------------


def _together[T](parts: Sequence[_Part[T]], whole: _Part[Any]) -> Sequence[_Part[T]]:
    """Parts that follow each other and have the units of the whole: first among those of one
    price, whatever it is; equal money first, then those whose last one is the nearest, because
    the user logs them when he is done."""
    for one_price in (True, False):
        groups: dict[Hashable, list[_Part[T]]] = defaultdict(list)
        for x in parts:
            groups[x.of, x.price if one_price else None].append(x)
        best: tuple[tuple[bool, int], Sequence[_Part[T]], int, int] | None = None
        for group in groups.values():
            for first, last, total in _adding_up(group, whole.units):
                rank = total != whole.total, group[last].away(whole)
                if best is None or rank < best[0]:
                    best = rank, group, first, last
        if best is not None:
            _, run, first, last = best
            return run[first : last + 1]
    return ()


def _adding_up(parts: Sequence[_Part[Any]], units: int) -> Iterator[tuple[int, int, int]]:
    """First, last and money of those that follow each other and have so many units together."""
    first = n = total = 0
    for last, x in enumerate(parts):
        n, total = n + x.units, total + x.total
        while n > units:
            n, total = n - parts[first].units, total - parts[first].total
            first += 1
        if n == units:
            yield first, last, total


def _join(run: Sequence[Proposal]) -> Proposal:
    """Several entries as one. Its rows stay apart: they are written when the user says that the
    trade logged by hand is another one."""
    if len(run) == 1:
        return run[0]
    first, last = run[0], run[-1]
    questions: dict[str, Question] = {}
    for q in (q for p in run for q in p.questions):
        questions.setdefault(q.what, q)
    shown = [p.shown for p in run]
    return replace(
        first,
        ts=last.ts if first.kind == "sale" else first.ts,
        rows=[row for p in run for row in p.rows],
        records=[r for p in run for r in p.records],
        seen=max(p.seen for p in run),
        since=min((p.since for p in run if p.since is not None), default=None),
        shown=None
        if shown == [None] * len(run)
        else sum(p.rows[-1].qty if p.shown is None else p.shown for p in run),
        evidence=[r for p in run for r in p.evidence],
        crafts=sum(p.crafts for p in run),
        questions=list(questions.values()),
        parts=list(run),
    )
