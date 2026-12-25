"""Purchases: what the window of the auction house showed, and the letters that brought the goods
(spec 13 sections 3.1 and 3.2).

What was seen live tells the time and the house, the letters tell what it was in the end. Either
can be missing: a letter that is still on its way, a bid that won, a purchase on a computer
without the addon.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from operator import attrgetter

import numpy as np

from fah.addon.letters import about, copies, goods_of, units_of
from fah.addon.model import (
    DECIDING,
    Closed,
    Correction,
    Decision,
    Found,
    Letter,
    Note,
    Proposal,
    Reading,
    Reason,
    Row,
    Source,
    Stored,
    Unseen,
    Visit,
)
from fah.addon.where import agree, decide_house, house_of_letter
from fah.ledger.core import Trade

ANSWER = 30  # seconds the server has to answer an order
ORDERS = 50  # that can wait for their answer at a time
BEFORE, AFTER = 60, 120  # a letter comes from a minute before its purchase to two after it
NEAR = 50  # letters of these minutes that a purchase is compared with
MIXED = 12  # of them that can lie between letters of other purchases
CHAIN = 300  # seconds from one to the next of what is left over

# Every way to pick some of twelve letters, the first letter in the first column. Of two rows with
# equally many letters the one further down has the earlier letters.
PICKS = (np.arange(1 << MIXED)[:, None] >> np.arange(MIXED)[::-1]) & 1

# What purchases and letters are matched by: the sku, for goods the tool has never seen the item.
Goods = tuple[int | None, int | None]
UNKNOWN: Goods = (None, None)  # of a bid on an auction that the client could not describe


@dataclass(frozen=True, slots=True)
class _Live:
    """A purchase that was seen."""

    record: Stored  # `buy_ok` or `bid_ok`
    visit: Visit | None
    goods: Goods
    name: str | None
    units: int
    total: int

    @property
    def ts(self) -> int:
        return self.record.ts

    @property
    def house(self) -> int | None:
        return self.visit.house if self.visit else None


@dataclass(frozen=True, slots=True)
class _Won:
    """A letter with bought goods."""

    letter: Letter
    house: int | None  # None: the letter does not decide it
    units: int
    total: int

    @property
    def ts(self) -> int:
        return self.letter.at


@dataclass(slots=True)
class _Group:
    """The records that tell of one purchase."""

    lives: Sequence[_Live]
    letters: Sequence[_Won]
    ts: int
    units: int
    total: int
    missing: int = 0  # units that no letter has shown
    partly: list[_Won] = field(default_factory=list)  # the letters that show the others

    @property
    def won(self) -> Sequence[_Won]:
        """All letters of it."""
        return (*self.letters, *self.partly)

    @property
    def house(self) -> int | None:
        """The house that a letter tells."""
        return next((m.house for m in self.won if m.house), None)

    @property
    def name(self) -> str | None:
        """What a letter calls the goods, else the window."""
        texts = [m.letter.data.get("name") for m in self.won]
        return next((text for text in (*texts, *(p.name for p in self.lives)) if text), None)

    def records(self, decisions: Mapping[str, Decision]) -> list[str]:
        """Those that get the decision. A letter that shows only a part waits for the others,
        unless it is decided: then it was booked as a purchase of its own."""
        known = [m for m in self.partly if any(i in decisions for i in m.letter.ids)]
        ids = [i for m in (*self.letters, *known) for i in m.letter.ids]
        return [p.record.id for p in self.lives] + ids

    def only(self, which: Callable[[str], bool]) -> tuple[int, int]:
        """Units and money if there were no other records of it than these."""
        lives = [p for p in self.lives if which(p.record.id)]
        groups = _match(lives, [m for m in self.won if any(which(i) for i in m.letter.ids)])
        return sum(g.units for g in groups), sum(g.total for g in groups)


def purchases(reading: Reading) -> tuple[Found, list[Unseen]]:
    """The entries, and the units that no letter has shown yet."""
    entries = _Entries(reading)
    lives: dict[Goods, list[_Live]] = defaultdict(list)
    unsure: dict[Goods, list[_Live]] = defaultdict(list)  # what only a letter makes a purchase
    ordered, silent = _ordered(reading)
    for p in ordered:
        lives[p.goods].append(p)
    for p, _ in silent:
        unsure[p.goods].append(p)
    for p, bought in _bid(reading):
        (lives if bought else unsure)[p.goods].append(p)
    won = _won(reading, entries.found)
    alone: dict[tuple[Goods, int], list[int]] = defaultdict(list)
    for goods in dict.fromkeys((*lives, *won)):
        others = unsure.get(goods, []) + unsure.get(UNKNOWN, [])
        groups = _match(lives.get(goods, ()), won.get(goods, ()), others)
        for g in groups:
            if g.missing and goods[0] is not None:
                entries.unseen.append(Unseen(reading.who.guid, goods[0], g.missing, g.ts))
            if not g.lives:
                alone[goods, g.units].append(g.ts)
        for g in _by_trade(groups, reading.source):
            entries.add(goods[0], g)
    for order, note in silent:
        times = alone.get((order.goods, note.qty), ())
        first = bisect_left(times, note.ts - CHAIN)
        if first == len(times) or times[first] > note.ts + CHAIN:  # no letter answers it
            entries.found.notes.append(note)
    return entries.found, entries.unseen


def _goods(source: Source, item: int | None, link: str | None) -> Goods:
    item, sku = goods_of(source, item, link)
    return (None, item) if sku is None else (sku, None)


def _note(
    reading: Reading,
    reason: Reason,
    record: str,
    ts: int,
    sku: int | None,
    name: str | None,
    units: int,
    total: int | None,
) -> Note:
    key, guid = f"purchase:{record}", reading.who.guid
    return Note(key, reason, "purchase", guid, ts, sku, name, units, total or 0)


# --- what was seen (3.1) -------------------------------------------------------------------


@dataclass(slots=True)
class _Order:
    """An order of a commodity, from the first click on."""

    record: Stored  # its `buy`
    total: int | None = None  # of its last quote
    confirmed: Stored | None = None  # its `buy_yes`
    ended: bool = False

    def waits(self, ts: int) -> bool:
        """For the player at first, then for the server."""
        return not self.ended and (self.confirmed is None or ts - self.confirmed.ts <= ANSWER)


def _ordered(reading: Reading) -> tuple[list[_Live], list[tuple[_Live, Note]]]:
    """The commodities that were bought, and the orders of which nobody can say whether they became
    a purchase, each with its note."""
    lives: list[_Live] = []
    silent: list[tuple[_Live, Note]] = []
    orders: list[_Order] = []  # the newest one last, also when it has ended
    session: tuple[str, int] | None = None

    def goods(o: _Order) -> Goods:
        return _goods(reading.source, o.record.data["item"], None)

    def purchase(o: _Order, r: Stored) -> _Live:
        visit = reading.visits.during.get(o.record.id)
        return _Live(r, visit, goods(o), None, o.record.data["qty"], o.total or 0)

    def note(o: _Order, reason: Reason, record: str, r: Stored) -> None:
        p = purchase(o, r)
        text = _note(reading, reason, record, r.ts, p.goods[0], None, p.units, p.total)
        silent.append((p, text))

    def unanswered(some: Iterable[_Order]) -> None:
        for o in some:
            if o.confirmed is not None and not o.ended:
                note(o, "no_answer", o.record.id, o.confirmed)

    for r in reading.records:
        if (r.db, r.session) != session:
            unanswered(orders)
            orders, session = [], (r.db, r.session)
        if r.kind == "buy":
            waiting = [o for o in orders if o.confirmed is not None and o.waits(r.ts)]
            unanswered([o for o in orders if not o.waits(r.ts)] + waiting[: 1 - ORDERS])
            orders = [*waiting[1 - ORDERS :], _Order(r)]
        elif r.kind == "quote" and orders:
            orders[-1].total = r.data["total"]
        elif r.kind == "quote_no":
            orders = [o for o in orders if o.confirmed is not None]
        elif r.kind == "buy_yes":
            for o in reversed(orders):
                if o.waits(r.ts) and all(o.record.data[x] == r.data[x] for x in ("item", "qty")):
                    o.confirmed = r
                    break
        elif r.kind in ("buy_ok", "buy_no"):
            confirmed = (o for o in reversed(orders) if o.confirmed is not None)
            answered = next((o for o in confirmed if o.waits(r.ts)), None)
            if answered is None:
                continue
            answered.ended = True
            if r.kind == "buy_no":
                continue
            if answered.total is None:
                note(answered, "no_quote", r.id, r)
                continue
            lives.append(purchase(answered, r))
    unanswered(orders)
    return lives, silent


def _bid(reading: Reading) -> Iterator[tuple[_Live, bool]]:
    """The bids that the server took, and whether they bought at once: one at the buyout does.
    Every other one counts when its letter comes."""
    bids: dict[int, Stored] = {}
    for r in reading.records:
        if r.kind == "bid":
            bids[r.data["id"]] = r
        elif r.kind == "bid_ok" and (bid := bids.pop(r.data["id"], None)):
            amount, buyout = bid.data["amount"], bid.data.get("buyout")
            goods = _goods(reading.source, bid.data.get("item"), bid.data.get("link"))
            bought = bool(buyout and amount >= buyout) and goods != UNKNOWN
            visit = reading.visits.during.get(bid.id)
            yield _Live(r, visit, goods, bid.data.get("name"), 1, amount), bought


# --- letters that belong to them (3.2) -------------------------------------------------------


def _won(reading: Reading, found: Found) -> dict[Goods, list[_Won]]:
    """The letters of purchases. One that was taken before the game had loaded it is noted."""
    source = reading.source
    won: dict[Goods, list[_Won]] = defaultdict(list)
    for m in reading.letters:
        if about(m) != "won":
            continue
        found.shares |= copies(source, m)
        units, total = units_of(m), m.data.get("bid")
        if m.item is not None and units and total is not None:
            house = house_of_letter(m.data, reading.who.home)
            goods = (None, m.item) if m.sku is None else (m.sku, None)
            won[goods].append(_Won(m, house, units, total))
        elif source.state(m.ids) == "open":
            name = m.data.get("name")
            note = _note(reading, "not_loaded", m.first.id, m.at, m.sku, name, units, total)
            found.notes.append(note)
    return won


_ts = attrgetter("ts")


def _order_of(m: _Won) -> tuple[int, tuple[int, int, int, str]]:
    return m.ts, m.letter.first.place


def _match(
    lives: Iterable[_Live], letters: Iterable[_Won], unsure: Iterable[_Live] = ()
) -> list[_Group]:
    """The purchases of one item, by the five rules. `unsure`: orders without an answer, and bids of
    which nobody knows whether they bought. Their letters belong to no other purchase."""
    rest = sorted(letters, key=_order_of)
    groups, left = _pairs(lives, rest)
    answered, _ = _pairs(unsure, rest)
    groups += [_Group([], g.letters, g.letters[0].ts, g.units, g.total) for g in answered]
    return groups + _chains(left, rest)


def _pairs(lives: Iterable[_Live], rest: list[_Won]) -> tuple[list[_Group], list[_Live]]:
    """Rules 1 and 2. The letters that they take leave `rest`; the purchases without one come
    beside the groups."""
    groups: list[_Group] = []
    left = sorted(lives, key=lambda p: (p.ts, p.record.place))
    for exact in (True, False):
        for pick in (_one, _in_a_row, _mixed):
            looking, left = left, []
            for p in looking:
                hit = pick(_near(rest, p), p)
                if not hit or (exact and _off(hit, p)):
                    left.append(p)
                    continue
                for m in hit:
                    del rest[bisect_left(rest, _order_of(m), key=_order_of)]
                groups.append(_Group([p], hit, p.ts, p.units, sum(m.total for m in hit)))
    return groups, left


def _near(rest: Sequence[_Won], p: _Live) -> list[_Won]:
    """The letters which no purchase has taken yet and which can belong to this one."""
    here = bisect_left(rest, p.ts, key=_ts)
    first = max(here - NEAR, bisect_left(rest, p.ts - BEFORE, key=_ts))
    last = min(here + NEAR, bisect_right(rest, p.ts + AFTER, key=_ts))
    nearest = sorted(range(first, last), key=lambda i: abs(rest[i].ts - p.ts))[:NEAR]
    return [rest[i] for i in sorted(nearest) if agree(p.house, rest[i].house)]


# Each of these three finds letters that hold the units of a purchase: those with the closest
# total, of these the fewest, of these the earliest.


def _off(hit: Iterable[_Won], p: _Live) -> int:
    return abs(sum(m.total for m in hit) - p.total)


def _one(near: Sequence[_Won], p: _Live) -> Sequence[_Won]:
    hits = [[m] for m in near if m.units == p.units]
    return min(hits, key=lambda hit: _off(hit, p), default=[])


def _in_a_row(near: Sequence[_Won], p: _Live) -> Sequence[_Won]:
    hits: list[Sequence[_Won]] = []
    first = units = 0
    for last, m in enumerate(near, 1):
        units += m.units
        while units > p.units:
            units -= near[first].units
            first += 1
        if units == p.units:
            hits.append(near[first:last])
    return min(hits, key=lambda hit: (_off(hit, p), len(hit)), default=[])


def _mixed(near: Sequence[_Won], p: _Live) -> Sequence[_Won]:
    nearest = sorted(range(len(near)), key=lambda i: abs(near[i].ts - p.ts))[:MIXED]
    some = [near[i] for i in sorted(nearest)]
    picks = PICKS[: 1 << len(some), MIXED - len(some) :]
    rows = np.flatnonzero(picks @ [m.units for m in some] == p.units)
    if not len(rows):
        return []
    picks = picks[rows]
    off = np.abs(picks @ [m.total for m in some] - p.total)
    best = np.lexsort((-rows, picks.sum(axis=1), off))[0]
    return [m for m, picked in zip(some, picks[best], strict=True) if picked]


def _chains(lives: Sequence[_Live], letters: Sequence[_Won]) -> list[_Group]:
    """Rules 3 to 5 for what is left over. Both come in the order of time."""
    items: list[_Live | _Won] = sorted([*lives, *letters], key=_ts)
    used = [False] * len(items)
    groups: list[_Group] = []
    for start, purchase in enumerate(items):
        if used[start] or isinstance(purchase, _Won):
            continue
        used[start] = True
        chain = [start]
        for way in (range(start - 1, -1, -1), range(start + 1, len(items))):
            edge = purchase.ts
            for i in way:
                if abs(items[i].ts - edge) > CHAIN:
                    break
                if not used[i] and agree(purchase.house, items[i].house):
                    used[i], edge = True, items[i].ts
                    chain.append(i)
        together = [items[i] for i in sorted(chain)]
        seen = [x for x in together if isinstance(x, _Live)]
        groups += _fill(seen, [x for x in together if isinstance(x, _Won)])
    alone = [x for x, taken in zip(items, used, strict=True) if not taken and isinstance(x, _Won)]
    return groups + [_Group([], [m], m.ts, m.units, m.total) for m in alone]


def _fill(seen: Sequence[_Live], letters: Sequence[_Won]) -> list[_Group]:
    """Rule 3. When they hold all units the letters are right, and nobody can tell how they were
    split. Else one is still missing: every purchase stands as it was seen, and the letters show
    the units of one after the other."""
    units = sum(m.units for m in letters)
    if units >= sum(p.units for p in seen):
        return [_Group(seen, letters, seen[0].ts, units, sum(m.total for m in letters))]
    groups = [_Group([p], [], p.ts, p.units, p.total, missing=p.units) for p in seen]
    at = 0
    for m in letters:
        groups[at].partly.append(m)
        left = m.units
        while left:
            shown = min(left, groups[at].missing)
            groups[at].missing -= shown
            left -= shown
            if not groups[at].missing:
                at += 1
    return groups


def _by_trade(groups: list[_Group], source: Source) -> list[_Group]:
    """A letter that comes late can show that what was booked as one purchase were several. The
    trade stands for all of them, so they become one group, unless the user has edited it."""
    first = list(range(len(groups)))  # of those that become one

    def of(n: int) -> int:
        while first[n] != n:
            first[n] = n = first[first[n]]
        return n

    at: dict[int, int] = {}  # trade -> a group that rests on it
    for n, g in enumerate(groups):
        for r in g.records(source.decisions):
            for i in source.trades_of.get(r, ()):
                if source.trades[i].source == "addon":
                    first[of(n)] = of(at.setdefault(i, n))
    together: dict[int, list[_Group]] = defaultdict(list)
    for n, g in enumerate(groups):
        together[of(n)].append(g)
    return [_joined(some) for some in together.values()]


def _joined(groups: Sequence[_Group]) -> _Group:
    if len(groups) == 1:
        return groups[0]
    return _Group(
        [p for g in groups for p in g.lives],
        [m for g in groups for m in g.letters],
        min(g.ts for g in groups),
        sum(g.units for g in groups),
        sum(g.total for g in groups),
        partly=[m for g in groups for m in g.partly],
    )


# --- entries --------------------------------------------------------------------------------


class _Entries:
    """What the page lists of them."""

    def __init__(self, reading: Reading) -> None:
        self.reading, self.source, self.who = reading, reading.source, reading.who
        self.found = Found()
        self.unseen: list[Unseen] = []
        self.place = {r.id: r.place for r in reading.records if r.kind in DECIDING}
        self.starts = [v.start for v in reading.visits.visits]
        self.bids: dict[tuple[int | None, int], list[Stored]] = defaultdict(list)
        for r in reading.records:
            if r.kind == "bid":
                sku = self.source.catalogue.sku_of(r.data.get("item"), r.data.get("link"))
                self.bids[sku, r.data["amount"]].append(r)

    def add(self, sku: int | None, g: _Group) -> None:
        found, decisions = self.found, self.source.decisions
        records = g.records(decisions)
        decided = [r for r in records if r in decisions]
        # The copy of a decided letter tells nothing new, `_won` has given it that decision.
        new = [r for r in records if r not in decisions and r not in found.shares]
        state = self.source.state(records)
        if state == "open":
            if sku is None:
                note = _note(self.reading, "item", records[0], g.ts, None, g.name, g.units, g.total)
                found.notes.append(note)
            else:
                found.proposals.append(self._purchase(sku, g, records))
            return
        if state != "booked":
            found.closed.append(Closed(self._purchase(sku, g, decided), state))
        elif self._corrected(g, records, new):
            return
        found.shares |= dict.fromkeys(new, decided[0])

    def _purchase(self, sku: int | None, g: _Group, records: list[str]) -> Proposal:
        who, visit = self.who, self._visit(sku, g)
        known = g.house or (visit.house if visit else None)
        house, asked = decide_house(self.reading, known, g.ts, g.name, visit, records[0])
        return Proposal(
            key=f"purchase:{records[0]}",
            kind="purchase",
            guid=who.guid,
            home=who.home,
            ts=g.ts,
            place=self.place[records[0]],
            rows=[Row(g.ts, house, sku, "buy", g.units, g.total)],
            records=records,
            seen=0 if g.lives else g.letters[0].letter.seen,
            shown=g.units - g.missing if g.missing else None,
            questions=asked,
        )

    def _visit(self, sku: int | None, g: _Group) -> Visit | None:
        """The visit that decides the house when no letter does."""
        if g.lives:
            return g.lives[0].visit
        bids = self.bids.get((sku, g.total), [])
        earlier = bisect_right(bids, g.ts, key=_ts)
        if earlier:
            return self.reading.visits.during.get(bids[earlier - 1].id)
        minute, after = g.ts // 60, bisect_right(self.starts, g.ts)
        near = self.reading.visits.visits[max(after - 1, 0) : after + 1]
        return next((v for v in near if v.start // 60 <= minute <= v.end // 60), None)

    def _corrected(self, g: _Group, records: Sequence[str], new: list[str]) -> bool:
        """News of a purchase that is booked: lists what the user has left out of it, and says
        whether there is an entry for the difference that the new records make."""
        source, decisions = self.source, self.source.decisions
        left = [r for r in records if decisions.get(r) == "left"]
        if not new and not left:
            return False
        ids = {i for r in records for i in source.trades_of.get(r, ())}
        trades = [source.trades[i] for i in sorted(ids) if source.trades[i].side == "buy"]
        today, known = (g.units, g.total), g.only(lambda r: r in decisions)

        def correction(some: list[str], now: tuple[int, int], old: tuple[int, int]) -> Proposal:
            return Proposal(
                key=f"correction:{some[0]}",
                kind="correction",
                guid=self.who.guid,
                home=self.who.home,
                ts=g.ts,
                place=self.place[some[0]],
                rows=[],
                records=some,
                changes=_changes(trades, now[0] - old[0], now[1] - old[1]),
            )

        if left:
            booked = g.only(lambda r: decisions.get(r) == "booked")
            self.found.closed.append(Closed(correction(left, known, booked), "left"))
        held = sum(t.qty for t in trades), sum(t.total for t in trades)
        if all(t.source == "addon" for t in trades):
            # Nobody has edited them, so they hold what was booked, whatever was known then. What
            # was left out or deleted is known too.
            stand = g.only(lambda r: r in source.trades_of)
            known = held[0] + known[0] - stand[0], held[1] + known[1] - stand[1]
        # The user can have corrected the trades already: all of them, or one alone, hold what is
        # known today. As long as they hold what was booked nobody has, and one is right by chance.
        right = today in [held, *((t.qty, t.total) for t in trades)]
        if not new or not trades or today == known or (right and held != known):
            return False
        self.found.proposals.append(correction(new, today, known))
        return True


def _changes(trades: Iterable[Trade], units: int, total: int) -> list[Correction]:
    """The difference goes to the oldest trade, and what that one does not have to the next."""
    changes: list[Correction] = []
    for t in trades:
        if changes and not units and not total:
            break
        here = (units, max(total, -t.total)) if t.qty + units > 0 else (-t.qty, -t.total)
        changes.append(Correction(t.trade_id, *here))
        units, total = units - here[0], total - here[1]
    return changes
