"""Booking, "Undo" and "Put back" (spec 13 section 4).

`book` turns the answers of the user into one change of the ledger, `undo` takes a booking back.
Both begin with the trades that somebody has decided about and end in the same way
(`_Change.complete`): everything that rests on a guess is thrown away and found anew (3.8), so the
result does not depend on how the records were split over uploads, and the whole ledger is
replayed once before anybody writes it. Nothing here touches the database.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from functools import cached_property
from hashlib import sha256
from math import ceil
from typing import Any, NamedTuple

from fah.addon import stock
from fah.addon.fill import Draft, Goods, fill, part
from fah.addon.model import (
    BLACKWATER,
    GUESS,
    Answer,
    AnswerError,
    Decision,
    HandAnswer,
    Interpretation,
    LedgerChange,
    Link,
    NewRow,
    Opened,
    Plan,
    Proposal,
    Request,
    Row,
    Source,
    Tie,
)
from fah.ledger import core
from fah.ledger.core import Ledger, LedgerError, Trade

VALUES = ("ts", "qty", "unit_price", "total", "cut")  # what a booking changes on a trade


# --- what the page and the routes call ---------------------------------------------------


def defaults(found: Interpretation) -> Request:
    """The answers when the user changes nothing: every ticked entry, and nothing else."""
    ticked = {p.key: Answer("book") for p in found.proposals if p.ticked}
    return Request(answers=ticked, costs={}, stock={}, wallet=False)


def review(source: Source, found: Interpretation) -> Opened:
    """What the page shows: the entries, and what a booking of all ticked ones writes."""
    first, refused = None, None
    try:
        first, _ = _booked(source, found, defaults(found))
    except LedgerError as error:
        refused = error
    written = {new.key for new in first.rows} if first else set()
    hidden = frozenset(
        p.key
        for p in found.proposals
        if p.kind == "merchant" and p.ticked and p.hand is None
        # Goods of which the ledger holds nothing were loot, as far as anybody knows now (3.7).
        if (p.key not in written if first else p.rows[0].sku not in source.held)
    )
    lines, purse = stock.compare(source, found, hidden), stock.purse(source, found)
    gold = purse if purse and purse.ts > source.wallet_ts else None  # only then it is offered
    rev = sha256(repr((found.proposals, lines, gold)).encode()).hexdigest()[:16]
    return Opened(source, found, first, refused, hidden, lines, purse, rev)


def book(opened: Opened, request: Request) -> LedgerChange:
    """`AnswerError` for an answer that does not fit, `LedgerError` when the ledger refuses."""
    source, purse = opened.source, opened.purse
    lines = {line.sku: line for line in opened.stock if not line.open}
    for sku, said in request.stock.items():
        line = lines.get(sku)
        more = line.ledger - line.game if line else 0
        if more == 0 or (more > 0) != (said.do != "add"):
            raise AnswerError(str(sku), "the ledger and the game agree on this item")
    if request.wallet and (purse is None or purse.ts <= source.wallet_ts):
        raise AnswerError("", "there is no gold to enter")
    change, after = _booked(source, opened.found, request)
    for sku, said in request.stock.items():
        last = ceil(after.last[sku].ts.timestamp()) if sku in after.last else 0
        rows = stock.settle(source, lines[sku], said, after.ledger, last)
        change.rows += [NewRow(row, "", "stock", ()) for row in rows]
    if request.wallet and purse is not None:
        change.wallet = purse.copper, purse.ts
    return change


def undo(source: Source, found: Interpretation, number: int) -> LedgerChange:
    """Takes back a booking of which every trade lies in the time of `source.since`. `LedgerError`
    when a trade logged by hand needs its units."""
    change = _Change(source, found)
    change.take_back(number)
    return change.complete({})[0]


def put_back(found: Interpretation, keys: Collection[str]) -> LedgerChange:
    """Opens the records of entries that were left or whose trades the user has deleted."""
    closed = {c.proposal.key: c.proposal for c in found.closed}
    change = LedgerChange()
    for key in keys:
        if key not in closed:
            raise AnswerError(key, "no such entry")
        change.decisions |= dict.fromkeys(closed[key].records)
    return change


def _booked(source: Source, found: Interpretation, request: Request) -> tuple[LedgerChange, _After]:
    """What the answers to the entries write, and what comes of it."""
    change = _Change(source, found)
    for said in _read(found, request):
        change.accept(said)
    change.conclude()
    return change.complete(request.costs)


# --- the answers -------------------------------------------------------------------------


class _Said(NamedTuple):
    """An entry with an answer that fits it."""

    entry: Proposal
    how: HandAnswer | None  # None: left out. An entry without a trade logged by hand is "both"
    trades: tuple[int, ...] = ()  # which trades logged by hand it is
    house: int | None = None
    sku: int | None = None
    plan: Plan | None = None


def _read(found: Interpretation, request: Request) -> list[_Said]:
    entries = {p.key: p for p in found.proposals}
    for key in request.answers:
        if key not in entries:
            raise AnswerError(key, "no such entry")
    answered = [(p, request.answers[key]) for key, p in entries.items() if key in request.answers]
    used: dict[int, HandAnswer] = {}  # trades logged by hand, and what becomes of them
    chosen = {}
    for p, answer in answered:
        if answer.do == "leave":
            continue
        how, trades = chosen[p.key] = _hand(p, answer)
        if how == "take" or how == "mine":
            for i in trades:
                if i in used and "take" in (how, used[i]):
                    raise AnswerError(p.key, "two entries take the same trade")
                used[i] = how
    _not_alone(found, request)
    unanswered = [p for p in found.proposals if p.key not in request.answers]
    waiting = {r for p in unanswered if p.kind == "correction" for r in p.records}
    out = []
    for p, answer in answered:
        if answer.do == "leave":
            # A line of buying back that a correction still asks for stays open.
            out.append(_Said(replace(p, records=[r for r in p.records if r not in waiting]), None))
            continue
        how, trades = chosen[p.key]
        if how is None:
            if p.hand is None or any(used.get(i) != "take" for i in p.hand.trades):
                raise AnswerError(p.key, "an answer is missing")
            how = "both"  # all of them are other entries: nothing is left to ask
        house, sku = _asked(p, answer) if how == "both" else (None, None)
        out.append(_Said(p, how, trades, house, sku, answer.plan))
    # What was left out comes first: a record that two entries share is booked when one of them is.
    return sorted(out, key=lambda said: said.how is not None)


def _not_alone(found: Interpretation, request: Request) -> None:
    """One line can buy back units of a sale that is open and of one that is booked, and it has
    one decision. Booked with the first, it would take units from the row of the second unasked; a
    trade logged by hand would keep them, and nobody would hear of it again. An entry that is not
    ticked may wait all the same: `review` books the others."""
    booked, waiting = set[str](), []
    for p in found.proposals:
        answer = request.answers.get(p.key)
        if answer and answer.do == "book":
            booked.update(p.records)
        elif p.kind == "correction" and p.ticked:
            waiting.append(p)
    for p in waiting:
        if not booked.isdisjoint(p.records):
            raise AnswerError(
                p.key, "book it together with the sale of the same goods, or neither of them"
            )


def _hand(p: Proposal, answer: Answer) -> tuple[HandAnswer | None, tuple[int, ...]]:
    """What becomes of which trades logged by hand; None when the user has to say it."""
    named = p.hand.trades if p.hand else ()
    unknown = answer.trade is not None and answer.trade not in named
    if unknown or (answer.hand and not named) or (answer.hand == "take" and p.kind == "craft"):
        raise AnswerError(p.key, "this trade cannot be chosen")
    if p.hand is None:
        return "both", ()
    if p.hand.answer:  # they fit: all of them together are the entry
        return answer.hand or p.hand.answer, named
    return answer.hand, (answer.trade or named[0],)


def _asked(p: Proposal, answer: Answer) -> tuple[int | None, int | None]:
    """House and item of the rows that did not know them."""
    asked = {q.what: q.choices for q in p.questions}
    for what, given in (("house", answer.house), ("sku", answer.sku)):
        if given is None:
            if what in asked:
                raise AnswerError(p.key, "an answer is missing")
        elif what not in asked:
            raise AnswerError(p.key, "this was not asked")
        elif asked[what] and given not in asked[what]:
            named = "house" if what == "house" else "item"
            raise AnswerError(p.key, f"this {named} cannot be chosen")
    return answer.house, answer.sku


# --- the change --------------------------------------------------------------------------


class _Change:
    """A booking or an undo in the making."""

    def __init__(self, source: Source, found: Interpretation) -> None:
        self.source, self.found = source, found
        self.out = LedgerChange()
        self.drafts: list[Draft] = []
        self.sales: dict[str, str] = {}  # sale to a merchant -> the entry that writes its rows
        self.links: defaultdict[int, dict[str, None]] = defaultdict(dict)  # trade -> new records
        # New records of rows that are made again: `_decide_merchants` sees what rests on them.
        self.later: set[str] = set()
        # The links to be written: trade -> record -> its link.
        self.ties: defaultdict[int, dict[str, Tie]] = defaultdict(dict)
        self.tied: set[str] = set()  # their records
        self.homes: dict[int, int] = {}  # linked trade -> home house of the entry's character
        self.skus: set[int] = set()  # items of which something was decided
        self._stand()

    def _stand(self) -> None:
        """Which trades are made again (3.8)."""
        source, bought = self.source, {b.record for b in self.found.bought}
        self.guesses: set[int] = set()
        self.bought: dict[str, Link] = {}  # purchase at a merchant -> the link with its trade
        self.sold: defaultdict[str, list[int]] = defaultdict(list)  # sale to one -> its trades
        # Record -> the trades by which the user says where its units went, "used by me" too. An
        # edited row that brings units was a guess, and is no part of a sale.
        self.edited: defaultdict[str, list[int]] = defaultdict(list)
        for i, t in source.trades.items():
            links = source.links_of.get(i, ())
            if t.source not in (GUESS, "addon"):
                for k in links if t.side in ("sell", "vendor_sell") or t.qty < 0 else ():
                    self.edited[k.record_id].append(i)
                continue
            if t.ts.timestamp() < source.since:
                continue
            if t.source == GUESS:
                # When the user has deleted the records, nobody could make it again.
                if not links or any(k.guid is not None for k in links):
                    self.guesses.add(i)
                continue
            for k in links:
                if k.record_id in self.found.sold:
                    self.sold[k.record_id].append(i)
                elif k.record_id in bought:
                    self.bought[k.record_id] = k
        self.brought = self.guesses | {k.trade_id for k in self.bought.values()}
        self.again = self.brought | {i for trades in self.sold.values() for i in trades}

    # --- the answers to the entries ---

    def accept(self, said: _Said) -> None:
        p = said.entry
        if said.how is None:
            self._decide(p.records, "left")
            return
        self._decide(p.records, "booked")
        records = _rests_on(p)
        if p.kind == "correction":
            self._correct(p, records)
        elif said.how == "take":
            self._take(p, said.trades, records)
        elif said.how == "mine":
            for i in said.trades:
                for each in self._craft(i):
                    self._link(each, p.home, records)
        elif p.kind == "merchant":
            self.sales[p.records[0]] = p.key
        else:
            for entry in p.parts or [p]:
                self._write(said, entry)

    def _correct(self, p: Proposal, records: list[str]) -> None:
        for c in p.changes:
            if c.trade_id in self.again:  # its units and links follow from what was bought back
                self.skus.add(self.source.trades[c.trade_id].sku_id)
                continue
            t = self._now(c.trade_id)
            qty = t.qty + c.qty
            after = [(t, max(0, t.total + c.total))]
            if c.qty and (move := self._moves.get(c.trade_id)):
                after.append((move, 0))  # it takes all units of the purchase
            for each, total in after:
                self._link(each.trade_id, p.home, records)
                if qty > 0:
                    self.out.update[each.trade_id] = _worth(each, qty, total)
                else:
                    self.out.delete.add(each.trade_id)
        if any(c.trade_id in self.again for c in p.changes):
            self.later.update(records)

    def _take(self, p: Proposal, trades: Sequence[int], records: list[str]) -> None:
        """The trades get the time and the money of the addon, one trade alone its units too."""
        units = sum(row.qty for row in p.rows)
        total, cut = sum(row.total for row in p.rows), sum(row.cut for row in p.rows)
        ts, done = datetime.fromtimestamp(p.ts, UTC), 0
        for i in trades:
            t = self.source.trades[i]
            n = units if len(trades) == 1 else t.qty
            money, fee = part(total, done, n, units), part(cut, done, n, units)
            self.out.update[i] = _worth(t, n, money, cut=fee, ts=ts)
            self._link(i, p.home, records)
            done += n
            if move := self._moves.get(i):
                self.out.update[move.trade_id] = _worth(move, n, move.total, ts=ts)
                self._link(move.trade_id, p.home, records)

    def _write(self, said: _Said, p: Proposal) -> None:
        plan, ties = said.plan, tuple(Tie(r) for r in _rests_on(p))
        for row in p.rows:
            house = said.house if row.house is None else row.house
            row = replace(row, house=house, sku=said.sku if row.sku is None else row.sku)
            if plan and row.side == "buy":
                row = replace(row, opp_id=plan.opp_id, strategy=plan.strategy)
            elif plan and row.side == "craft_out":
                row = replace(row, opp_id=plan.opp_id)
            self.drafts.append(Draft(row, said.entry.key, ties, p.home))
            if plan and plan.to_house and row.side == "buy":
                away = replace(row, side="move", total=0, to_house=plan.to_house, opp_id=None)
                self.drafts.append(Draft(away, said.entry.key, ties, p.home))

    def conclude(self) -> None:
        """What follows from all answers together."""
        self._join_lost()
        source, delete = self.source, self.out.delete
        # A correction that leaves nothing of a trade rests on the others of the same records.
        for i in delete:
            for k in source.links_of[i]:
                for other in source.trades_of.get(k.record_id, ()):
                    self.links[other] |= self.links[i]
        for i, records in self.links.items():
            if i in self.again:
                self.later |= records.keys()
            elif i not in delete:
                before = _before(source.trades[i], self._now(i))
                for r in records:
                    self._tie(i, Tie(r, before=before))
        for i in delete:
            gone = [*(k.record_id for k in source.links_of[i]), *self.links[i]]
            self._open(r for r in gone if r not in self.later)
        self._share()

    def _join_lost(self) -> None:
        """All lost deposits of an item, a house and a realm day are one row (3.5)."""
        days: defaultdict[tuple[int | None, int | None, date], list[Draft]] = defaultdict(list)
        rest = []
        for draft in self.drafts:
            row = draft.row
            if row.side == "deposit_lost":
                day = core.realm_day(datetime.fromtimestamp(row.ts, UTC))
                days[row.sku, row.house, day].append(draft)
            else:
                rest.append(draft)
        for lost in days.values():
            last = max(lost, key=lambda draft: draft.row.ts)
            qty, total = sum(d.row.qty for d in lost), sum(d.row.total for d in lost)
            ties = tuple(tie for d in lost for tie in d.ties)
            rest.append(replace(last, row=replace(last.row, qty=qty, total=total), ties=ties))
        self.drafts = rest

    def _share(self) -> None:
        """The second copy of something decided gets its decision and its links."""
        copies: defaultdict[str, list[str]] = defaultdict(list)
        for record, like in self.found.shares.items():
            if decision := self._decided(like):
                self._decide([record], decision)
                copies[like].append(record)
        for k in self.source.links if copies else ():
            for record in copies.get(k.record_id, ()):
                t = self.source.trades[k.trade_id]
                if t.source == GUESS or k.trade_id in self.out.delete:
                    continue
                if k.trade_id in self.again:
                    self.skus.add(t.sku_id)  # written again, it gets this link too
                else:
                    self._tie(k.trade_id, Tie(record, k.booking, k.booked_at, k.before))

    # --- the other way round ---

    def take_back(self, number: int) -> None:
        """What the booking and everything since then did to its trades (4, "Undo")."""
        opened: list[str] = []
        bare: set[int] = set()  # trades without a link now
        for i in dict.fromkeys(k.trade_id for k in self.source.links if k.booking == number):
            if i in self.brought:
                continue
            t = self.source.trades[i]
            links = sorted(self.source.links_of[i], key=lambda k: k.booking)
            gone = [k for k in links if k.booking >= number]
            opened += [k.record_id for k in gone]
            self.skus.add(t.sku_id)
            if len(gone) == len(links):
                bare.add(i)
                if gone[0].before is None:
                    self.out.delete.add(i)
                    continue
            found = next((k.before for k in gone if k.before), None)
            if found:
                self.out.update[i] = _as_it_was(t, found)
            self.out.untie |= {(i, k.record_id) for k in gone}
        for closed in self.found.closed:
            p = closed.proposal
            if p.changes and all(c.trade_id in bare for c in p.changes):
                opened += p.records  # a correction that was left out goes with its trades
        self._open(opened)

    # --- what both have in common ---

    def complete(self, costs: Mapping[tuple[int, int], int]) -> tuple[LedgerChange, _After]:
        """Makes the guesses and the rows of merchants again. `LedgerError` when the ledger does
        not hold afterwards."""
        source, out = self.source, self.out
        out.delete |= self.again
        out.update = {i: t for i, t in out.update.items() if i not in out.delete}
        drafts = [*self.drafts, *self._sales()]
        goods = self._goods()
        changed = {source.trades[i].sku_id for i in (*out.delete, *out.update)}
        today: dict[int, list[Trade]] = {sku: [] for sku in changed | _skus(drafts)}
        for i, t in source.trades.items():
            if t.sku_id in today and i not in self.brought:
                today[t.sku_id].append(t)
        rows = fill(source, today, out, drafts, goods, self._rests, costs)
        self.skus |= _skus(self.drafts) | {self.found.sold[r].sku for r in self.sales}
        same = self._same(rows)
        self._decide_merchants(rows, goods, same)
        out.rows = _without_plans([new for new in rows if new.row.sku not in same])
        out.delete -= {i for i in self.again if source.trades[i].sku_id in same}
        out.ties = [(i, tie) for i, ties in self.ties.items() for tie in ties.values()]
        out.decisions = {
            r: decision
            for r, decision in out.decisions.items()
            if source.decisions.get(r) != decision
        }
        return out, _replay(source, out)

    def _sales(self) -> list[Draft]:
        """The booked sales to merchants whose rows are written, each with the units that nobody
        bought back. What the user has made of a part of it stays."""
        source, out = self.source, []
        for record, sale in self.found.sold.items():
            rows = self.sold.get(record, [])
            if self._decided(record) != "booked" or not (rows or record in self.sales):
                continue
            back = {b.record: None for b in sale.back if self._decided(b.record) == "booked"}
            edited = [self._now(i) for i in self.edited[record] if i not in self.out.delete]
            units = sale.net(back) - sum(abs(t.qty) for t in edited)
            if edited:
                units = min(units, sum(source.trades[i].qty for i in rows))
            if units <= 0:
                continue
            old = {k.record_id: _kept(k) for i in rows for k in source.links_of[i]}
            ties = tuple(old.get(r) or Tie(r) for r in dict.fromkeys([record, *back]))
            row = Row(sale.ts, None, sale.sku, "vendor_sell", units, units * sale.price)
            avoid = frozenset(t.house_id for t in edited)
            out.append(Draft(row, self.sales.get(record, ""), ties, sale.home, avoid))
        return out

    def _goods(self) -> list[Goods]:
        """The purchases at merchants that nothing uses once their rows are taken out."""
        out: list[Goods] = []
        for buy in self.found.bought:
            if link := self.bought.get(buy.record):
                out.append((buy, _kept(link)))
            elif self._decided(buy.record) is None:
                out.append((buy, None))
        return out

    def _same(self, rows: Iterable[NewRow]) -> set[int]:
        """Items about which nothing was decided and whose rows come out as they are now: these
        rows stay, with their ids."""
        now: defaultdict[int, Counter[Trade]] = defaultdict(Counter)
        for i in self.again:
            t = self.source.trades[i]
            if t.sku_id not in self.skus:
                now[t.sku_id][replace(t, trade_id=0)] += 1
        made: defaultdict[int, Counter[Trade]] = defaultdict(Counter)
        for new in rows:
            if new.row.sku in now:
                t = new.row.trade(0)
                made[t.sku_id][t] += 1
        return {sku for sku, trades in now.items() if made[sku] == trades}

    def _decide_merchants(
        self, rows: Iterable[NewRow], goods: Iterable[Goods], same: Collection[int]
    ) -> None:
        """A visit to a merchant is booked as long as a row rests on it."""
        # A guess borrows the links of the trade that needs it, so it does not count.
        made = {tie.record_id for new in rows if new.why in ("", "merchant") for tie in new.ties}
        for buy, _ in goods:
            if buy.sku not in same:
                self._decide([buy.record], "booked" if buy.record in made else None)
        for record in dict.fromkeys([*self.sold, *self.sales]):
            sale = self.found.sold[record]
            if sale.sku in same:
                continue
            # What was bought back can belong to another sale by now, one of a later upload.
            gone = [k.record_id for i in self.sold[record] for k in self.source.links_of[i]]
            if record not in made:
                gone += (record, *(b.record for b in sale.back))
            self._open(r for r in gone if r not in made)

    def _now(self, trade_id: int) -> Trade:
        """A trade as far as the answers have changed it."""
        return self.out.update.get(trade_id, self.source.trades[trade_id])

    def _link(self, trade_id: int, home: int, records: Iterable[str]) -> None:
        self.links[trade_id] |= dict.fromkeys(records)
        self.homes[trade_id] = home
        self.skus.add(self.source.trades[trade_id].sku_id)

    def _tie(self, trade_id: int, tie: Tie) -> None:
        # The second copy of a letter can be news itself, and then it has this booking's link.
        self.ties[trade_id].setdefault(tie.record_id, tie)
        self.tied.add(tie.record_id)

    def _rests(self, t: Trade) -> tuple[int, tuple[Tie, ...]]:
        """The home house of a trade and its links afterwards, for the guesses that it needs."""
        i, source = t.trade_id, self.source
        kept = [k for k in source.links_of.get(i, ()) if (i, k.record_id) not in self.out.untie]
        new = (replace(tie, before=None) for tie in self.ties.get(i, {}).values())
        home = source.home_of(t)
        if t.house_id == BLACKWATER and not kept:
            home = self.homes.get(i, source.home)
        return home, (*map(_kept, kept), *new)

    def _decided(self, record: str) -> Decision | None:
        if record in self.out.decisions:
            return self.out.decisions[record]
        return self.source.decisions.get(record)

    def _decide(self, records: Iterable[str], decision: Decision | None) -> None:
        self.out.decisions |= dict.fromkeys(records, decision)

    def _open(self, records: Iterable[str]) -> None:
        """Opens records again, unless a trade that stays rests on them."""
        delete, untie = self.out.delete, self.out.untie
        for r in dict.fromkeys(records):
            trades = [*self.source.trades_of.get(r, ()), *self.edited.get(r, ())]
            if r not in self.tied and all(i in delete or (i, r) in untie for i in trades):
                self._decide([r], None)

    @cached_property
    def _moves(self) -> dict[int, Trade]:
        """Each purchase that was written with the move to the house where it is to be sold."""
        moves: defaultdict[object, list[Trade]] = defaultdict(list)
        for _, t in sorted(self.source.trades.items(), reverse=True):
            if t.side == "move" and t.source != GUESS:
                moves[_moment(t)].append(t)
        return {
            i: moves[_moment(t)].pop()
            for i, t in sorted(self.source.trades.items())
            if t.side == "buy" and moves.get(_moment(t))
        }

    @cached_property
    def _batches(self) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {}
        for i, t in self.source.trades.items():
            if t.batch is not None:
                out.setdefault(t.batch, []).append(i)
        return out

    def _craft(self, trade_id: int) -> Sequence[int]:
        """The trade, with the other rows of its craft when it is one of those."""
        batch = self.source.trades[trade_id].batch
        return (trade_id,) if batch is None else self._batches[batch]


def _skus(drafts: Iterable[Draft]) -> set[int]:
    return {draft.row.sku for draft in drafts if draft.row.sku is not None}


def _kept(link: Link) -> Tie:
    """The link of a row that is made again: it stays with its booking."""
    return Tie(link.record_id, link.booking, link.booked_at)


def _worth(t: Trade, qty: int, total: int, **other: Any) -> Trade:
    return replace(t, qty=qty, total=total, unit_price=(2 * total + qty) // (2 * qty), **other)


def _moment(t: Trade) -> tuple[int, int, int, int]:
    """What a purchase and the move that was written with it have in common."""
    return int(t.ts.timestamp()), t.sku_id, t.qty, t.house_id


def _rests_on(p: Proposal) -> list[str]:
    """The records that the trades of an entry are linked with."""
    return list(dict.fromkeys([*p.records, *p.evidence]))


def _before(old: Trade, new: Trade) -> Mapping[str, Any]:
    """What an undo gives back. All five values as soon as one is new, because units and money
    make sense only together; none when the trade was only linked."""
    if all(getattr(old, name) == getattr(new, name) for name in VALUES):
        return {}
    return {name: getattr(old, name) for name in VALUES} | {"ts": old.ts.isoformat()}


def _as_it_was(t: Trade, before: Mapping[str, Any]) -> Trade:
    """The trade with the values that a booking had found. The user can have made another kind of
    trade of it since: what he used himself has units below 0, and only a sale has a cut."""
    values = {**before, "ts": datetime.fromisoformat(before["ts"])}
    if t.qty < 0:
        values["qty"] = -before["qty"]
    if t.side != "sell":
        values["cut"] = 0
    return replace(t, **values)


def _without_plans(rows: Sequence[NewRow]) -> list[NewRow]:
    """A craft of units that cost nothing looks better than its plan, so it follows none (3.8)."""
    free = {new.key for new in rows if new.why == "unknown" and new.row.source == GUESS}
    return [
        replace(new, row=replace(new.row, opp_id=None)) if new.key in free else new for new in rows
    ]


class _After(NamedTuple):
    """The ledger as a change leaves it."""

    ledger: Ledger
    last: Mapping[int, Trade]  # of each item


def _replay(source: Source, change: LedgerChange) -> _After:
    """The whole ledger as it will be, which proves the change. A lost deposit gets the strategy
    of the oldest units that are held at that moment."""
    trades = [change.update.get(i, t) for i, t in source.trades.items() if i not in change.delete]
    first = max(source.trades, default=0) + 1
    batches: dict[str, int] = {}  # below 0, where the ledger has none
    for i, new in enumerate(change.rows, first):
        craft = new.row.craft
        batch = None if craft is None else batches.setdefault(craft, -1 - len(batches))
        trades.append(new.row.trade(i, batch))
    ledger, last = Ledger(), dict[int, Trade]()
    costs: dict[int, int] = {}  # of the crafts, as `core.replay` counts them
    finished: set[int] = set()
    try:
        for t in core.order(trades):
            core.apply(ledger, t, costs, finished)
            ledger.realized.clear()  # of a ledger of years these two are as large as the trades
            ledger.cash.clear()
            last[t.sku_id] = t
            if t.trade_id >= first and t.side == "deposit_lost":
                position = ledger.positions[t.house_id, t.sku_id]
                strategy = position.lots[0].strategy if position.lots else None
                new = change.rows[t.trade_id - first]
                change.rows[t.trade_id - first] = replace(
                    new, row=replace(new.row, strategy=strategy)
                )
    except LedgerError as error:
        # A row that is not written yet says nothing to the user.
        known = error.trade_id if error.trade_id in source.trades else None
        raise LedgerError(known, error.message) from error
    return _After(ledger, last)
