"""Sales and lost deposits (spec 13 sections 3.4 and 3.5).

The letter of a sale names its goods in words and no auction. So the letters take their units,
one after the other, from the own auctions that fit them, and those auctions tell the item and,
where the letter does not, the house.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from math import inf
from operator import attrgetter, itemgetter
from typing import Literal

from fah.addon.auctions import LASTS
from fah.addon.chunks import MAX_GOODS
from fah.addon.letters import about, copies, name_inside
from fah.addon.model import (
    BLACKWATER,
    DAY,
    DECIDING,
    Auction,
    Closed,
    Found,
    Kind,
    Letter,
    Note,
    Proposal,
    Question,
    Reading,
    Reason,
    Row,
)
from fah.addon.where import HOUSE_NAMES, agree, decide_house, house_of_letter
from fah.ledger.core import share

SOON = 27 * 3600  # from a post to the letter of a sale: a day, an hour for the letter, two spare
LATE = 31 * DAY  # that of goods that stack is written when the mailbox is opened [A13]
EXPIRED = 600  # seconds from the end of an auction to the letter that brings it back, at most
AT_ONCE = 60  # and as a rule [A13]
GONE_BEFORE, GONE_AFTER = 120, 60  # seconds from the end of a cancelled one to its letter
PAID = 3600  # seconds from a sale to its money [A13]
SOLD, OVER = 4, 5  # `what` of a notice about a sale and about an auction that has expired [A8]
BACK = ("expired", "cancelled", "returned")  # letters with goods that nobody bought
MOMENT = 5  # seconds between two clocks that tell of the same thing
OLD_NEWS = 30  # seconds after the start of a session in which such a notice may be an old one
# Auctions of one price and house that a letter is compared with, sales that are put aside at once,
# and how often these are gone through. No player comes near it; a file made by hand would keep the
# server busy, or take all its memory.
MANY = 200
ASIDE = 1_000
ROUNDS = 20


def sales(reading: Reading, own: Sequence[Auction]) -> Found:
    """The entries. Every letter takes its units from `own`: first those that bring goods back, so
    that it is known how many units of these auctions were sold, then those of sales."""
    entries = _Entries(reading, own, _ways_back(reading, own))
    letters = sorted(reading.letters, key=_made_by)
    for m in (m for m in letters if about(m) != "sold"):
        entries.read(m)
    for m in (m for m in letters if about(m) == "sold"):
        entries.read(m)
    entries.settle_aside()
    entries.found.notes.sort(key=lambda n: n.ts)
    entries.found.closed.sort(key=lambda c: c.proposal.ts)
    return entries.found


def _ways_back(reading: Reading, own: Sequence[Auction]) -> dict[str, int]:
    """The auction of every letter that brings goods back. Several can end at one moment; then the
    units tell them apart that are left after all sales. So here, on copies, the sales come before
    the letters that fit several auctions."""
    evidence, back = _Evidence(reading), dict[str, int]()
    mine = _Own([replace(a) for a in own], reading.who.home, evidence)
    letters = sorted(reading.letters, key=_made_by)

    def bring_back(some: Iterable[Letter], *, sure: bool) -> list[Letter]:
        """Returns those that found no auction."""
        left, asked = [], dict[object, int]()
        for m in some:
            what, house = about(m) or "", HOUSE_NAMES.get(m.data.get("from", ""))
            equal = what, house, _goods(m), m.at, m.inside
            if asked.get(equal) == len(back):  # nothing has changed since one like it found none
                left.append(m)
            elif a := mine.came_back(m, what, house, sure=sure):
                back[m.first.id] = a.id
            else:
                asked[equal] = len(back)
                left.append(m)
        return left

    goods = (m for m in letters if about(m) in BACK and m.item is not None and m.inside)
    if left := bring_back(goods, sure=True):
        mine.unsure = sorted(m.at for m in left)
        for m in letters:
            if about(m) == "sold" and (sale := _sale(m, reading.who.home)):
                evidence.of(sale, _take(sale.units, mine.fitting(sale), m.at))
        bring_back(left, sure=False)
    return back


# --- the own auctions, as the letters look for them ---------------------------------------


class _Line[T]:
    """Things in the order of time. What is used up goes when a search meets it, so that no
    search is much longer than what it finds."""

    def __init__(self, used: Callable[[T], bool]) -> None:
        self.things: list[tuple[int, T]] = []
        self.used = used

    def between(self, first: float, last: float) -> list[tuple[int, T]]:
        """The oldest ones of a time."""
        found: list[tuple[int, T]] = []
        at = bisect_left(self.things, first, key=itemgetter(0))
        while at < len(self.things) and self.things[at][0] <= last and len(found) < MANY:
            if self.used(self.things[at][1]):
                del self.things[at]
            else:
                found.append(self.things[at])
                at += 1
        return found

    def nearest(self, moment: int) -> list[tuple[int, T]]:
        """The last one before a moment and the first one after it."""
        at = bisect_left(self.things, moment, key=itemgetter(0))
        while at < len(self.things) and self.used(self.things[at][1]):
            del self.things[at]
        while at and self.used(self.things[at - 1][1]):
            at -= 1
            del self.things[at]
        return self.things[max(0, at - 1) : at + 1]


def _lines[K: Hashable, T](
    things: Iterable[tuple[K, int, T]], used: Callable[[T], bool]
) -> defaultdict[K, _Line[T]]:
    lines: defaultdict[K, _Line[T]] = defaultdict(lambda: _Line(used))
    for key, ts, thing in sorted(things, key=itemgetter(1)):
        lines[key].things.append((ts, thing))
    return lines


@dataclass(frozen=True, slots=True)
class _Sale:
    """The letter of a sale."""

    letter: Letter
    house: int | None  # None: the letter does not decide it
    name: str
    units: int
    total: int
    by: int  # the last moment at which it can have been made

    def pays(self, a: Auction) -> bool:
        """The price of the auction; with a starting bid any from that up to its buyout."""
        least, most = a.bid or a.unit or inf, a.unit or inf
        return least * self.units <= self.total <= most * self.units


def _stacks(m: Letter) -> bool:
    """Whether a sale is one of goods that stack: there the game has the units in place of the
    buyout [A11]."""
    units = m.data.get("count") or 1
    return bool(m.data.get("buyout", units) == units)


def _made_by(m: Letter) -> int:
    """The last moment at which what a letter pays for can have been sold. That of goods that stack
    is written when the player opens the mailbox, for all that is paid out by then; that of a single
    piece has the time of its sale [A13]. Other letters have the time of what they tell."""
    return m.at - PAID if about(m) == "sold" and _stacks(m) else m.at


def _sale(m: Letter, home: int) -> _Sale | None:
    """None: the letter was taken before the game had loaded it, or is damaged. The ledger would
    refuse one that takes more than it pays."""
    name, units, total = _said(m)
    unread = m.data.get("part") and not m.data.get("count")
    if not name or total is None or unread or m.data.get("cut", 0) > total:
        return None
    return _Sale(m, house_of_letter(m.data, home), name, units, total, _made_by(m))


def _take(units: int, auctions: Iterable[Auction], at: int) -> list[Auction]:
    """Takes units that a letter names from these auctions, one after the other, and tells which
    gave some. One that was first seen after the letter has only what was left then."""
    gave: list[Auction] = []
    for a in auctions:
        if a.units is None:  # so all of them can be its own
            return [*gave, a]
        taken = min(units, a.left) if a.looked <= at else 0
        if taken:
            a.left -= taken
            units -= taken
            gave.append(a)
    return gave


def _give_back(a: Auction, m: Letter) -> int:
    """The letter brings back what was left of the auction. Returns the units that it lacks."""
    lacking = m.inside - a.left
    _take(m.inside, [a], m.at)
    # More than 16 stacks come back in several letters, like those of a purchase [A14].
    a.returned = m.at if len(m.data["att"]) < MAX_GOODS or not lacking else None
    return lacking


type _Goods = tuple[int | None, int | None]


def _goods(x: Auction | Letter) -> _Goods:
    """The sku, or the item as long as the tool does not know it."""
    return (None, x.item) if x.sku is None else (x.sku, None)


def _ends(a: Auction) -> list[int]:
    """When it can end. The duration of one that only its id tells of is not known."""
    if a.recorded or a.looked:
        return [a.end]
    return [a.posted + long for long in LASTS.values()]


def _over(a: Auction) -> int:
    return a.end if a.returned is None else a.returned


def _is_empty(a: Auction) -> bool:
    return a.units is not None and not a.left


class _Evidence:
    """Records that show when an auction sold, and that it expired. Each is about one sale."""

    def __init__(self, reading: Reading) -> None:
        self.linked, self.used = reading.source.linked, set[str]()
        self.looks = sorted({m.seen for m in reading.letters})  # into the mailbox
        notices: list[tuple[int, int, str]] = []
        rows: list[tuple[int, int, str]] = []
        self.over: defaultdict[int | None, list[int]] = defaultdict(list)
        for r in reading.records:
            if r.kind == "notice" and r.ts - r.session > OLD_NEWS:
                if r.data["what"] == SOLD and "id" in r.data:
                    notices.append((r.data["id"], r.ts, r.id))
                elif r.data["what"] == OVER:
                    self.over[r.data.get("id")].append(r.ts)
            elif r.kind == "own" and r.data["sold"] and "left" in r.data:
                rows.append((r.data["id"], r.ts + r.data["left"] - PAID, r.id))
        self.notices, self.rows = _lines(notices, self._is_used), _lines(rows, self._is_used)
        self.known = self.notices.keys() | self.rows.keys()

    def _is_used(self, record: str) -> bool:
        return record in self.used or record in self.linked

    def _about(self, a: Auction, sale: _Sale) -> list[str]:
        """What tells of units of this auction that the letter pays for: notices, else rows."""
        first = -inf if _stacks(sale.letter) else sale.by - AT_ONCE
        for lines in (self.notices, self.rows):
            if a.id in lines and (hits := lines[a.id].between(first, sale.by + MOMENT)):
                return [record for _, record in hits]
        return []

    def tells(self, a: Auction, sale: _Sale) -> bool:
        return bool(self._about(a, sale))

    def of(self, sale: _Sale, auctions: Iterable[Auction]) -> list[str]:
        """The records of a sale out of these auctions."""
        records = [record for a in auctions for record in self._about(a, sale)]
        self.used.update(records)
        return records

    def is_over(self, a: Auction, at: int) -> bool:
        """Has the game said at this moment that it expired?"""
        return any(abs(ts - at) <= MOMENT for ts in self.over.get(a.id, ()))


class _Own:
    """The own auctions of a character."""

    def __init__(self, own: Sequence[Auction], home: int, evidence: _Evidence) -> None:
        self.home, self.evidence, self.looks = home, evidence, evidence.looks
        self.last: dict[int, int | None] = {}  # end of an auction -> its last letter of a sale
        self.unsure: list[int] = []  # when goods came back of which the auction is not known yet
        self.named = _lines(
            (((a.name, None if a.bid else a.unit, a.house), a.posted, a) for a in own), _is_empty
        )
        self.alike = _lines(
            (((_goods(a), a.house, a.unit, a.bid), a.posted, a) for a in own), _is_empty
        )
        self.ends = _lines(
            ((_goods(a), end, a) for a in own for end in _ends(a)), attrgetter("returned")
        )
        self.gone = _lines(
            ((_goods(a), ts, a) for a in own for ts in a.gone), attrgetter("returned")
        )

    def fitting(self, sale: _Sale) -> list[Auction]:
        """Those that the letter of a sale can be about: those at this price before those with a
        starting bid, of these the ones that the game has told a sale of, and the newest first, as
        it sells commodities of one price (FACTS section 1, check C4). One that was posted after the
        sale comes last. Older ones than a day count only when these have too few units."""
        at, by, price = sale.letter.at, sale.by, sale.total // sale.units

        def order(a: Auction) -> tuple[bool, bool, bool, bool, int, int]:
            number = a.id
            return (
                a.posted > by,
                a.unit != price,
                number not in over,
                number not in told,
                -a.posted,
                -number,
            )

        houses = (self.home, BLACKWATER, None) if sale.house is None else (sale.house, None)
        keys = [(sale.name, unit, house) for unit in (price, None) for house in houses]
        lines = [self.named[key] for key in keys if key in self.named]
        found = [a for line in lines for _, a in line.between(at - LATE, at + MOMENT)]
        found = [a for a in found if sale.pays(a)]
        ends = {end for end in set(map(_over, found)) if self._last(end) == at}
        over = {a.id for a in found if _over(a) in ends and self._is_over(a)} if ends else set()
        known = self.evidence.known
        told = {a.id for a in found if a.id in known and self.evidence.tells(a, sale)}
        due = over | told
        near = [a for a in found if a.posted <= by and (a.posted >= at - SOON or a.id in due)]
        enough = any(a.units is None for a in near) or sum(a.left for a in near) >= sale.units
        return sorted(near if near and enough else found, key=order)

    def _last(self, end: int) -> int | None:
        """When the last letter of a sale was written for an auction that was over then: what did
        not come back of it was sold, so the first one after all was paid out pays for the rest."""
        if end not in self.last:
            first = bisect_left(self.looks, end + PAID)
            self.last[end] = self.looks[first] if first < len(self.looks) else None
        return self.last[end]

    def _is_over(self, a: Auction) -> bool:
        """False: it may be one of those that came back early, all at one moment."""
        if a.returned is not None:
            return True
        back = bisect_left(self.unsure, a.posted)
        return back == len(self.unsure) or self.unsure[back] > a.end + AT_ONCE

    def came_back(self, m: Letter, what: str, house: int | None, *, sure: bool) -> Auction | None:
        """The auction whose goods a letter brings back. It loses these units. `sure`: only if
        no other one ended at this moment too."""
        goods, at = _goods(m), m.at
        for near in self._ended(goods, at, what):
            fits = [
                (
                    (
                        what != "cancelled" and not self.evidence.is_over(a, at),
                        abs(ts - at) > AT_ONCE,
                        a.left != m.inside,
                        abs(ts - at),
                    ),
                    a,
                )
                for ts, a in near
                if (a.units is None or a.units >= m.inside)
                and a.looked <= at
                and agree(a.house, house)
            ]
            if fits:
                best, hit = min(fits, key=itemgetter(0))
                if sure and (best[1] or sum(rank[:2] == best[:2] for rank, _ in fits) > 1):
                    return None
                lacking = _give_back(hit, m)
                if hit.units and lacking > 0:  # they were sold from others of this price
                    others = self.alike[goods, hit.house, hit.unit, hit.bid].between(-inf, at)
                    _take(lacking, (a for _, a in others), at)
                return hit
        return None

    def _ended(self, goods: _Goods, at: int, what: str) -> Iterator[list[tuple[int, Auction]]]:
        """Those that can have ended at a moment, each with its end: first those that the player
        has cancelled. The others can still run: the weekly maintenance ends them early [A5]."""
        if what != "expired":
            yield self.gone[goods].between(at - GONE_BEFORE, at + GONE_AFTER)
        yield [(end, a) for end, a in self.ends[goods].between(at - EXPIRED, inf) if a.posted <= at]


# --- the letters --------------------------------------------------------------------------


def _said(m: Letter) -> tuple[str | None, int, int | None]:
    """Name, units and money of a sale. No units are one, as in the game's own window."""
    return m.data.get("name"), m.data.get("count") or 1, m.data.get("bid")


def _differ(auctions: Iterable[Auction]) -> bool:
    """Whether the item or the house of a sale depends on which of these auctions it was."""
    left = [a for a in auctions if not _is_empty(a)]
    return len({a.sku for a in left}) > 1 or len({a.house for a in left} - {None}) > 1


type _Fit = tuple[_Sale, list[Auction]]  # a sale and the auctions it can be about


def _groups(fits: Sequence[_Fit]) -> Iterable[list[_Fit]]:
    """Sales that share an auction, with each other or through others."""
    above: dict[int | None, int | None] = {}  # auction -> one of its group, itself at the top

    def top(number: int | None) -> int | None:
        while (nearer := above.setdefault(number, number)) != number:
            above[number] = above[nearer]
            number = nearer
        return number

    groups = defaultdict(list)
    for _, auctions in fits:
        for a in auctions[1:]:
            above[top(a.id)] = top(auctions[0].id)
    for fit in fits:
        groups[top(fit[1][0].id if fit[1] else None)].append(fit)
    return groups.values()


class _Entries:
    """What the page lists of them."""

    def __init__(self, reading: Reading, own: Sequence[Auction], back: Mapping[str, int]) -> None:
        self.reading, self.source, self.who = reading, reading.source, reading.who
        self.found = Found()
        self.evidence = _Evidence(reading)
        self.own = _Own(own, reading.who.home, self.evidence)
        numbers = {a.id: a for a in own}
        self.back = {letter: numbers[number] for letter, number in back.items()}
        self.aside: list[_Fit] = []  # those whose item or house the auctions do not tell yet
        self.last: list[_Sale] = []  # of these the ones that nobody is asked about
        self.place = {r.id: r.place for r in reading.records if r.kind in DECIDING}
        self.paid: defaultdict[tuple[object, ...], list[int]] = defaultdict(list)
        for m in reading.letters:
            if about(m) == "sold":
                self.paid[_said(m)].append(m.at)

    def read(self, m: Letter) -> None:
        what = about(m)
        if what == "sold":
            self._sold(m)
        elif what == "unpaid":
            self._unpaid(m)
        elif what in BACK:
            self._returned(m, what)
        else:
            return
        self.found.shares |= copies(self.source, m)

    def settle_aside(self) -> None:
        """The sales put aside, once all other letters have taken their units: often only one
        auction is left by then."""
        waiting = self.aside
        for _ in range(ROUNDS):
            still = []
            for sale, auctions in waiting:
                if not _differ(auctions):  # else a new search would find nothing else
                    auctions = self.own.fitting(sale)
                    if not _differ(auctions):
                        self._settle(sale, auctions)
                        continue
                still.append((sale, auctions))
            if len(still) == len(waiting):
                break
            waiting = still
        for group in _groups([(sale, self.own.fitting(sale)) for sale, _ in waiting]):
            shared = {a.id: a for _, auctions in group for a in auctions}.values()
            known = all(a.units for a in shared) and all(len(fit) < MANY for _, fit in group)
            sold = sum(sale.units for sale, _ in group)
            # When all of it was sold it does not matter which letter is which.
            ask = not known or sold < sum(a.left for a in shared)
            for sale, auctions in group:
                self._settle(sale, auctions if ask else self.own.fitting(sale), ask=ask)
                if ask:  # whatever the answer is, so many units are not up any more
                    _take(sale.units, auctions, sale.letter.at)
        for sale in self.last:
            self._settle(sale, self.own.fitting(sale))

    def _unpaid(self, m: Letter) -> None:
        name, units, total = _said(m)
        paid = self.paid.get((name, units, total), [])
        at = bisect_left(paid, m.at - MOMENT)  # that of a single piece has the time of the sale
        if at == len(paid) or paid[at] > m.at + DAY:
            self._note(m, "unpaid", "sale", None, name, units, total)

    def _sold(self, m: Letter) -> None:
        sale = _sale(m, self.who.home)
        if sale is None:
            name, _, total = _said(m)
            self._note(m, "not_loaded", "sale", None, name, m.data.get("count", 0), total)
            return
        auctions = self.own.fitting(sale)
        booked = [self.source.trades[i] for r in m.ids for i in self.source.trades_of.get(r, ())]
        if booked:  # so its item and its house are known
            sku, house = booked[0].sku_id, booked[0].house_id
            auctions.sort(key=lambda a: (a.sku != sku, not agree(a.house, house)))
        elif _differ(auctions):
            if m.at < self.source.since or self.source.state(m.ids) != "open":
                self.last.append(sale)
            elif len(self.aside) < ASIDE:
                self.aside.append((sale, auctions))
            else:  # too many to wait for what the others leave
                self._settle(sale, auctions, ask=True)
            return
        self._settle(sale, auctions)

    def _settle(self, sale: _Sale, auctions: Sequence[Auction], *, ask: bool = False) -> None:
        """Lists a sale out of these auctions, which lose its units. `ask`: only the user can tell
        which of them it was, so none does."""
        m = sale.letter
        gave = [] if ask else _take(sale.units, auctions, m.at)
        sku, item = self._item(sale, auctions, ask)
        house, place = self._house(sale, auctions, ask)
        row = Row(m.at, house, sku, "sell", sale.units, sale.total, m.data.get("cut", 0))
        told = self.evidence.of(sale, gave or ([] if ask else auctions))
        evidence = told if self.source.state(m.ids) == "open" else []
        since = min((a.posted for a in gave or auctions), default=None)
        self._add("sale", m, row, sale.name, [*item, *place], evidence, since)

    def _item(
        self, sale: _Sale, auctions: Sequence[Auction], ask: bool
    ) -> tuple[int | None, list[Question]]:
        """The sku of a sale, or the question for it. Neither: the tool does not know it yet."""
        if auctions:
            skus = {a.sku for a in auctions}
            if len(skus) == 1 or not ask:
                return auctions[0].sku, []
            choices = sorted(sku for sku in skus if sku is not None)
            if len(choices) < len(skus):  # nobody can choose an item that the tool does not know
                return None, []
            return None, [self._question("sku", sale, sale.letter.first.id, choices)]
        name = sale.name.lower()
        names = self.source.catalogue.names.get(name, ())
        if len(names) == 1:
            return next(iter(names)), []
        choices = sorted(names or self.source.catalogue.begins.get(name, ()))
        cause = f"{name}:{','.join(map(str, choices))}"
        return None, [self._question("sku", sale, cause, choices)]

    def _house(
        self, sale: _Sale, auctions: Sequence[Auction], ask: bool
    ) -> tuple[int | None, list[Question]]:
        """The house of a sale, or the question for it."""
        m, houses = sale.letter, [a.house for a in auctions if a.house is not None]
        if ask and len(set(houses)) > 1:
            both = self.who.home, BLACKWATER
            return None, [self._question("house", sale, m.first.id, both)]
        known = sale.house or next(iter(houses), None)
        visit = auctions[0].visit if auctions else None
        return decide_house(self.reading, known, sale.name, visit, m.first.id)

    def _question(
        self, what: Literal["house", "sku"], sale: _Sale, cause: str, choices: Sequence[int]
    ) -> Question:
        return Question(f"{what}:{cause}", what, tuple(choices), sale.name)

    def _returned(self, m: Letter, what: str) -> None:
        """Goods that came back: what is lost is their share of the deposit."""
        name, units = name_inside(m) or m.data.get("name"), m.inside
        if m.item is None and m.data.get("gold"):
            return  # a bid that came back, because the seller has cancelled the auction
        if m.item is None or not units:
            self._note(m, "not_loaded", "lost", m.sku, name, units, 0)
            return
        # Only the sender tells the house: a cut would belong to the text of another letter.
        house = HOUSE_NAMES.get(m.data.get("from", ""))
        a = self.back.get(m.first.id)
        if a:
            _give_back(a, m)
        if a is None or a.units is None or a.deposit is None:
            self._note(m, "item" if m.sku is None else "deposit", "lost", m.sku, name, units, 0)
            return
        lost = a.deposit - share(a.deposit, a.units - units, a.units)
        if what != "expired":  # cancelled, also when the text is that of another letter
            lost += a.cost
        if not lost:
            return
        known = house or a.house
        house, asked = decide_house(self.reading, known, name, a.visit, m.first.id)
        self._add("lost", m, Row(m.at, house, m.sku, "deposit_lost", units, lost), name, asked)

    def _add(
        self,
        kind: Kind,
        m: Letter,
        row: Row,
        name: str | None,
        questions: list[Question],
        evidence: Sequence[str] = (),
        since: int | None = None,
    ) -> None:
        state, asked = self.source.state(m.ids), any(q.what == "sku" for q in questions)
        if state == "booked":
            return
        if state == "open" and row.sku is None and not asked:
            self._note(m, "item", kind, None, name, row.qty, row.total)
            return
        records = [i for i in m.ids if state == "open" or i in self.source.decisions]
        entry = Proposal(
            key=f"{kind}:{records[0]}",
            kind=kind,
            guid=self.who.guid,
            home=self.who.home,
            ts=m.at,
            place=self.place[records[0]],
            rows=[row],
            records=records,
            name=name if asked else None,
            seen=m.seen,
            since=since,
            evidence=[*evidence],
            questions=questions,
        )
        if state == "open":
            self.found.proposals.append(entry)
        else:
            self.found.closed.append(Closed(entry, state))

    def _note(
        self,
        m: Letter,
        reason: Reason,
        kind: Kind,
        sku: int | None,
        name: str | None,
        units: int,
        total: int | None,
    ) -> None:
        if self.source.state(m.ids) == "open":
            key, guid = f"{kind}:{m.first.id}", self.who.guid
            note = Note(key, reason, kind, guid, m.at, sku, name, units, total or 0)
            self.found.notes.append(note)
