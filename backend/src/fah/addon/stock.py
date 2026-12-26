"""Stock and gold (spec 13 section 5): what the ledger holds against what the game shows."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection
from dataclasses import replace

from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    DAY,
    HORDE,
    Character,
    Interpretation,
    Purse,
    PurseLine,
    Row,
    Source,
    StockAnswer,
    StockLine,
)
from fah.ledger import core
from fah.ledger.core import Ledger

GOODS = ("bags", "bank", "mail")  # the parts of a state that hold goods


def compare(source: Source, found: Interpretation, hidden: Collection[str]) -> list[StockLine]:
    """Every item that the ledger or the game has. `hidden`: keys of entries that nobody sees."""
    mine = [who for who in source.characters.values() if who.include]
    newest = max(map(_looked, mine), default=0)
    if source.behind or not newest:
        return []
    game: defaultdict[int, Counter[str]] = defaultdict(Counter)  # sku -> units by character
    for who in mine:
        for part in GOODS:
            for item, link, units in who.state.get(part, {}).get("rows", ()):
                sku = source.catalogue.sku_of(item, link)
                if sku is not None:
                    game[sku][who.guid] += units or 0
        for a in found.auctions.get(who.guid, ()):
            if a.sku is not None and _out(who, a.end):
                game[a.sku][who.guid] += a.left
    for u in found.unseen:
        if _out(source.characters[u.guid], u.ts):
            game[u.sku][u.guid] += u.units
    waiting = _open(source, found, hidden)
    lines = []
    for sku in sorted(game.keys() | source.held.keys()):
        units = game[sku].total()
        if not units and not source.held.get(sku):
            continue
        most = source.characters[game[sku].most_common(1)[0][0]] if units else None
        lines.append(
            StockLine(
                sku=sku,
                ledger=source.held.get(sku, 0),
                game=units,
                open=sku in waiting,
                home=most.home if most else source.home,
                seen=(_looked(most) if most else 0) or newest,
            )
        )
    return lines


def _looked(who: Character) -> int:
    return max(who.seen(part) for part in GOODS)


def _out(who: Character, ts: int) -> bool:
    """Whether something may still be on its way: a letter comes within a day, or never [A13]."""
    return who.seen("mail") <= ts + DAY


def _open(source: Source, found: Interpretation, hidden: Collection[str]) -> set[int]:
    """The items of open entries."""
    out: set[int] = set()
    for p in found.proposals:
        if p.key not in hidden:
            out |= {row.sku for row in p.rows if row.sku is not None}
            out |= {sku for q in p.questions if q.what == "sku" for sku in q.choices}
            out |= {source.trades[c.trade_id].sku_id for c in p.changes}
    return out


def purse(source: Source, found: Interpretation) -> Purse | None:
    """The gold of all included characters, None as long as nobody has looked."""
    mine = [who for who in source.characters.values() if who.include]
    if source.behind or not any(who.seen("gold") for who in mine):
        return None
    lines = []
    for who in mine:
        deposits = 0
        for a in found.auctions.get(who.guid, ()):
            if a.units and a.deposit is not None and _out(who, a.end):
                deposits += a.deposit - core.share(a.deposit, a.units - a.left, a.units)
        gold = who.state.get("gold", {}).get("gold", 0)
        letters = who.state.get("mail", {}).get("gold", 0)
        seen = max(who.seen("gold"), who.seen("mail"))
        lines.append(PurseLine(who.guid, seen, gold, letters, deposits))
    copper = sum(line.gold + line.letters + line.deposits for line in lines)
    return Purse(copper, max(line.seen for line in lines), tuple(lines))


def settle(
    source: Source, line: StockLine, said: StockAnswer, ledger: Ledger, last: int
) -> list[Row]:
    """The rows after which ledger and game agree about an item. `ledger` is that of after the
    booking, which can have changed the difference: when it is gone or has turned round, the
    answer means nothing any more. `last`: the item's last trade; the rows come after it."""
    held = {house: p.qty for (house, sku), p in ledger.positions.items() if sku == line.sku}
    ts, more = max(line.seen, last), sum(held.values()) - line.game
    if said.do == "add":
        if more >= 0:
            return []
        cost = -more * said.cost
        return [
            Row(ts, line.home, line.sku, "adjust", -more, cost, note="stock count", source="form")
        ]
    rows = []
    for house in dict.fromkeys((source.home_house, BLACKWATER, ALLIANCE, HORDE)):
        units = min(more, held.get(house, 0))
        if units <= 0:
            continue
        row = Row(ts, house, line.sku, "adjust", -units, 0, note="lost", source="form")
        if said.do == "used":
            # Written off at what they cost, first in, first out, they are neither a loss nor a
            # profit. The ledger knows that cost once it has let them go for nothing.
            before = len(ledger.realized)
            core.apply(ledger, row.trade(0), {}, set())
            cost = sum(r.cost for r in ledger.realized[before:])
            row = replace(row, total=cost, note="used by me")
        rows.append(row)
        more -= units
    return rows
