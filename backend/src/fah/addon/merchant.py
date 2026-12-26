"""Visits to merchants (spec 13 section 3.7).

The addon compares the bags before and after a visit. What the character's own crafts made and
used in it is taken out here, and the rest was traded, used up or found. The prices the addon saw
are no proof of a trade: the gold that came and went in the visit says how much can have been one.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fah.addon.crafts import Cast, by_session
from fah.addon.model import (
    BLACKWATER,
    Character,
    Closed,
    Correction,
    Decision,
    Found,
    Note,
    Proposal,
    Reading,
    Row,
    ShopBack,
    ShopBuy,
    ShopSale,
    Source,
    Stored,
)


@dataclass(frozen=True, slots=True)
class _Line:
    """Goods that came or went in a visit, without what crafts made and used."""

    record: Stored
    sku: int
    net: int  # below 0: they went
    sell: int  # what a merchant pays for one, 0: not seen
    price: int  # what he wants for `pack` of them, 0: not seen
    pack: int

    @property
    def worth(self) -> tuple[int, int, int]:
        """Half coppers for so many units, the least it can have been, and these units. The
        addon rounds `sell`, so each unit can have brought half a copper less."""
        if self.net > 0 and self.price:
            return 2 * self.price, 2 * self.price, self.pack
        return 2 * self.sell, 2 * self.sell - 1, 1


def merchant(
    reading: Reading, done: Sequence[Cast]
) -> tuple[Found, list[ShopBuy], dict[str, ShopSale]]:
    """The entries, every purchase, the oldest first, and every sale by its record. A purchase is
    no entry of its own: it is booked when a sale or a craft needs the goods (3.8)."""
    source, who = reading.source, reading.who
    found = Found()
    bought: list[ShopBuy] = []
    sold: dict[str, ShopSale] = {}
    moved: dict[int, list[ShopSale | ShopBack]] = defaultdict(list)  # by sku, the oldest first
    for visit, lines in _visits(reading, done):
        went, came = [x for x in lines if x.net < 0], [x for x in lines if x.net > 0]
        paid, sure = _paid([x for x in went if x.sell], visit["rise"])
        for x in went:
            r, n = x.record, paid.get(x.record.id, 0)
            if n:
                sale = ShopSale(r.id, who.guid, who.home, r.ts, x.sku, n, x.sell, sure)
                sold[r.id] = sale
                moved[x.sku].append(sale)
            elif source.held.get(x.sku, 0) > 0 and source.state([r.id]) == "open":
                key = f"merchant:{r.id}"
                note = Note(key, "no_price", "merchant", who.guid, r.ts, x.sku, None, -x.net, 0)
                found.notes.append(note)
        paid, sure = _paid([x for x in came if x.price or x.sell], visit["fall"])
        for x in came:
            r, n = x.record, paid.get(x.record.id, 0)
            if n and x.price:
                total = (2 * n * x.price + x.pack) // (2 * x.pack)
                buy = ShopBuy(r.id, who.home, visit["from"], x.sku, n, total)
                bought.append(buy)
                if source.state([r.id]) == "deleted":
                    row = Row(buy.ts, who.home, x.sku, "buy", n, total)
                    found.closed.append(Closed(_entry(who, r, buy.ts, row, [r.id]), "deleted"))
            elif n:
                moved[x.sku].append(ShopBack(r.id, n, sure))
    for goods in moved.values():
        # What is sure takes its units first: a doubtful line can only have bought back the rest.
        _buy_back(goods, True)
        _buy_back(goods, False)
    by_id = {r.id: r for r in reading.records}
    _sales(reading, by_id, sold, found)
    _corrections(reading, by_id, sold, found)
    return found, bought, sold


def _visits(
    reading: Reading, done: Sequence[Cast]
) -> Iterator[tuple[Mapping[str, Any], list[_Line]]]:
    """The fields and the lines of each visit; goods without a sku are left out."""
    sku_of = reading.source.catalogue.sku_of
    visits: dict[tuple[str, int, int], list[Stored]] = {}
    for r in reading.records:
        if r.kind == "shop":
            visits.setdefault((r.db, r.session, r.n), []).append(r)
    sessions = by_session(done)
    last: dict[tuple[str, int], int] = {}  # number of the visit before, by session
    for (db, session, n), rows in visits.items():
        visit = rows[0].data
        # By their numbers, never by time: a craft can end in the very second in which the window
        # opens. No craft is in two visits, whatever the file says.
        crafts = sessions.get((db, session), [])
        after = max(visit["after"], last.get((db, session), 0))
        last[db, session] = n
        first = bisect_right(crafts, after, key=lambda c: c.record.n)
        end = bisect_left(crafts, n, key=lambda c: c.record.n)
        crafted: Counter[int | None] = Counter()  # made less used, by sku
        for cast in crafts[first:end]:
            item, link, units = cast.product
            crafted[sku_of(item, link)] += units
            for item, units in cast.used:
                crafted[sku_of(item, None)] -= units
        lines = []
        for r in rows:
            item, link, units, sell, price, pack = r.data["row"]
            sku = sku_of(item, link)
            if sku is not None:
                net = (units or 0) - crafted.pop(sku, 0)
                offer = (price, pack) if price and pack else (0, 1)
                lines.append(_Line(r, sku, net, sell or 0, *offer))
        yield visit, lines


def _paid(lines: Sequence[_Line], gold: int) -> tuple[dict[str, int], bool]:
    """How many units of each line the gold of the visit pays for, and whether that is all of
    them. When it is not enough, it was paid for a line that costs just as much. Without such a
    line they are paid one after the other as long as it lasts."""
    left = 2 * gold  # half coppers
    worth = [(x.record.id, abs(x.net), *x.worth) for x in lines]
    if sum(least * units // pack for _, units, _, least, pack in worth) <= left:
        return {record: units for record, units, *_ in worth}, True
    just = [x for x in worth if x[2] * x[1] // x[4] == left]
    out = {}
    for record, units, full, least, pack in just or worth:
        n = out[record] = min(units, ((left + 1) * pack - 1) // least)
        left = max(0, left - full * n // pack)
    return out, False


def _buy_back(goods: Sequence[ShopSale | ShopBack], sure: bool) -> None:
    """The lines that are `sure`, or those that are not, take their units back from the newest
    sales before them that have any left."""
    sales: list[tuple[ShopSale, int]] = []  # with the units left
    for line in goods:
        if isinstance(line, ShopSale):
            left = line.units - sum(b.units for b in line.back)
            if left:
                sales.append((line, left))
        elif line.sure == sure:
            units = line.units
            while units and sales:
                sale, left = sales.pop()
                n = min(units, left)
                sale.back.append(ShopBack(line.record, n, sure))
                units -= n
                if left > n:
                    sales.append((sale, left - n))


def _entry(who: Character, line: Stored, ts: int, row: Row, records: list[str]) -> Proposal:
    return Proposal(
        key=f"merchant:{line.id}",
        kind="merchant",
        guid=who.guid,
        home=who.home,
        ts=ts,
        place=line.place,
        rows=[row],
        records=records,
    )


def _sales(
    reading: Reading, lines: Mapping[str, Stored], sold: Mapping[str, ShopSale], found: Found
) -> None:
    """The sales that are not booked, each without what was bought back of it, whatever the user
    has decided about another sale of the same line. A line that the gold of its visit does not
    cover takes nothing, and the sale is not ticked, until it is booked with a correction."""
    source, decisions = reading.source, reading.source.decisions
    state = {record: source.state([record]) for record in sold}
    # An open or a booked sale asks for the lines that took units from it.
    asked = {b.record for r, s in sold.items() if state[r] in ("open", "booked") for b in s.back}
    for record, sale in sold.items():
        how = state[record]
        if how == "booked":
            continue
        back = [b.record for b in sale.back if b.sure or decisions.get(b.record) == "booked"]
        units = sale.net(set(back))
        row = Row(sale.ts, None, sale.sku, "vendor_sell", units, units * sale.price)
        # The booking counts the lines that are booked. One that is so already has its own trade.
        records = [record, *(r for r in back if r not in source.trades_of)]
        entry = _entry(reading.who, lines[record], sale.ts, row, records)
        entry.short = not sale.sure or len(back) < len(sale.back)
        if how == "open":
            if units > 0:
                found.proposals.append(entry)
            continue
        if units > 0:
            found.closed.append(Closed(entry, how))
        found.shares |= {r: record for r in back if r not in decisions and r not in asked}


def _corrections(
    reading: Reading, lines: Mapping[str, Stored], sold: Mapping[str, ShopSale], found: Found
) -> None:
    """Units of booked sales that were bought back later: an entry for each sale with new lines,
    and one that is closed for those of its lines that the user has left out."""
    source, who = reading.source, reading.who
    left: dict[str, int] = {}  # units of each booked sale, as far as its lines are booked
    newest: dict[str, str] = {}  # line -> the last of the sales it took units from
    groups: dict[tuple[str, Decision | None], dict[str, list[ShopBack]]] = {}
    for record, sale in reversed(list(sold.items())):
        if source.state([record]) == "booked":
            left[record] = sale.units
            for b in sale.back:
                decision = source.decisions.get(b.record)
                if decision == "booked":
                    left[record] -= b.units
                else:
                    group = groups.setdefault((newest.setdefault(b.record, record), decision), {})
                    group.setdefault(record, []).append(b)
    for (record, decision), taken in groups.items():
        back = [b for of_one in taken.values() for b in of_one]
        records = list(dict.fromkeys(b.record for b in back))
        entry = Proposal(
            key=f"correction:{records[0]}",
            kind="correction",
            guid=who.guid,
            home=who.home,
            ts=sold[record].ts,
            place=lines[records[0]].place,
            rows=[],
            records=records,
            changes=_changes(source, sold, left, taken),
            short=not all(b.sure for b in back),
        )
        if decision == "left":
            found.closed.append(Closed(entry, "left"))
        elif entry.changes:
            found.proposals.append(entry)
        elif not entry.short:
            found.shares |= dict.fromkeys(records, record)


def _changes(
    source: Source,
    sold: Mapping[str, ShopSale],
    left: Mapping[str, int],
    taken: Mapping[str, Iterable[ShopBack]],
) -> list[Correction]:
    """What the trades of these sales have more than is left of the sales now. They can have less
    already: the ledger did not hold all that was sold, or the user has corrected the trade. Those
    on Blackwater lose units first, because a sale takes the units of the home house first (3.8)."""
    units: Counter[int] = Counter()
    money: Counter[int] = Counter()
    for record, back in taken.items():
        trades = [source.trades[i] for i in source.trades_of[record]]
        trades = [t for t in trades if t.side == "vendor_sell"]
        n = sum(b.units for b in back)
        more = max(0, min(n, sum(t.qty for t in trades) - (left[record] - n)))
        for t in sorted(trades, key=lambda t: (t.house_id != BLACKWATER, t.trade_id)):
            less = min(more, t.qty)
            units[t.trade_id] += less
            money[t.trade_id] += less * sold[record].price
            more -= less
    return [Correction(i, -n, -money[i]) for i, n in units.items() if n]
