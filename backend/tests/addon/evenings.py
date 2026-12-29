"""Simulated evenings (spec 13 section 11).

A `Player` plays `truth.Realm` for four evenings, uploads what the addon recorded, answers what the
tool asks and logs some trades by hand. They know what happened, so in the end the ledger must be
the one that `truth.ledger` makes of the events alone. The checks at the end of this file play an
evening and name what is wrong; the seeds of which no rule can know the truth stand in `KNOWN`.

    uv run python -m tests.addon.evenings exact 1 5
    uv run python -m tests.addon.evenings exact 3 --first 55 --seeds 1 --show 20
"""

from __future__ import annotations

import argparse
import copy
import itertools
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, Literal, NamedTuple

from fah.addon import booking
from fah.addon.chunks import read_parts
from fah.addon.interpret import interpret
from fah.addon.model import (
    DECIDING,
    GUESS,
    Answer,
    Catalogue,
    LedgerChange,
    NewRow,
    Opened,
    Proposal,
    Request,
    Row,
    Source,
    StockAnswer,
)
from fah.ledger import core
from fah.strategy import fees
from tests.addon import truth
from tests.addon.records import World
from tests.addon.truth import (
    AGILITY,
    BAG,
    BLACKWATER,
    BOLT,
    BREAD,
    BY_SKU,
    CLOTH,
    DAY,
    DUST,
    GLOVES,
    HEALING,
    HERB,
    HIDE,
    ITEMS,
    KIT,
    LEATHER,
    PEARL,
    T0,
    THREAD,
    Auction,
    Char,
    Computer,
    Event,
    Item,
    Letter,
    Payment,
    Post,
    Realm,
    Recipe,
    Step,
)

LEAVE = Answer("leave")
FEW = 3  # copper of an item that may differ: one of two small deposits, a cost that was rounded


@dataclass(frozen=True, slots=True)
class Style:
    """What a user does. A number from 0 to 1 says how often."""

    pcs: int = 1
    horde: bool = False  # has a Horde character too
    blackwater: bool = False
    mixed: bool = False  # gathers what they also buy
    uses: bool = False  # uses goods up
    bids: bool = False  # below the buyout too
    shuffles: bool = False  # does things at a merchant in any order
    made_first: int = 0  # as `Realm` has it
    keeps: float = 0  # leaves a letter in the mailbox
    returns: float = 0  # a craft gives a reagent back
    quick: float = 0  # posts several goods one after the other
    unseen: float = 0  # the addon does not see a posting ...
    blind: float = 0  # ... or not its item
    buys_back: float = 0
    crafts_there: float = 0  # crafts, or finds something, while the merchant's window is open
    wears: float = 0  # uses up or finds there what the merchant has a price for
    old_file: float = 0  # puts an older saved file back
    logs: float = 0  # logs a purchase or a sale by hand
    logs_craft: float = 0
    logs_early: float = 0  # logs a sale before its letter comes
    logs_sum: float = 0  # logs the letters of an item and a price as one sale
    logs_plan: float = 0  # buys in several goes what was planned and logged as one purchase
    waits: float = 0  # puts an entry off
    for_me: float = 0  # leaves a purchase out
    undoes: float = 0


_WAITS = Style(
    pcs=2,
    horde=True,
    blackwater=True,
    uses=True,
    bids=True,
    keeps=0.3,
    quick=0.2,
    waits=0.1,
    for_me=0.05,
)
_CRAFTS = Style(mixed=True, shuffles=True, buys_back=0.3, crafts_there=0.3, logs_craft=0.3)
_BACK = replace(_CRAFTS, pcs=2, uses=True, returns=0.1, logs_craft=0)
SETS: dict[int, Style] = {
    1: _WAITS,
    2: Style(
        pcs=2, blackwater=True, mixed=True, logs=0.6, logs_early=0.2, logs_sum=0.5, logs_plan=0.3
    ),
    3: _CRAFTS,
    4: _BACK,
    5: Style(pcs=2, blackwater=True, logs=0.3, undoes=0.3),
    6: Style(pcs=2, keeps=0.3, old_file=0.3),
    7: Style(quick=0.2, unseen=0.1, blind=0.1),
    8: replace(
        _WAITS,
        mixed=True,
        shuffles=True,
        returns=0.1,
        buys_back=0.3,
        crafts_there=0.3,
        logs=0.3,
        logs_craft=0.3,
        logs_early=0.2,
        logs_sum=0.3,
        logs_plan=0.2,
    ),
    9: replace(_BACK, made_first=1),
    10: replace(_CRAFTS, made_first=2),
    11: replace(_CRAFTS, wears=0.1),
    12: replace(_BACK, wears=0.1),
}
# The seeds up to 100 whose ledger is not the true one, because the records do not tell it.
KNOWN = {
    7: {56, 79, 94},  # the addon has not seen one of the postings
    8: {9, 27, 60},  # which run a craft logged by hand stands for
    # Goods used up or found while a merchant's window is open; two auctions of one item that were
    # cancelled within two seconds, or that came back at one moment.
    11: {3, 33, 34, 38, 53, 61, 79, 89, 90},
    12: {11, 77, 79, 80, 82, 89},
}

CATALOGUE = Catalogue(
    skus={(i.id, i.bonus): i.sku for i in ITEMS},
    items={i.sku: i.id for i in ITEMS},
    commodities=frozenset(i.id for i in ITEMS if i.commodity),
    names={i.name.lower(): {i.sku} for i in ITEMS},
    begins={},
    vendor_prices={i.id: i.price for i in ITEMS if i.price},
    vendor_sell={i.id: i.sells for i in ITEMS},
)


class Job(NamedTuple):
    guid: str
    faction: str
    gathers: tuple[Item, ...]
    also: tuple[Item, ...]  # with `Style.mixed`
    crafts: tuple[Recipe, ...]


JOBS = {
    "Testalda Beispiel": Job(
        "Player-1-0000000B", "Alliance", (HIDE,), (LEATHER,), (truth.MAKE_GLOVES, truth.MAKE_KIT)
    ),
    "Testalda": Job(
        "Player-1-0000000D", "Alliance", (), (CLOTH,), (truth.MAKE_BOLT, truth.MAKE_BAG)
    ),
    "Testbert Beispiel": Job("Player-1-0000000A", "Alliance", (HERB,), (BOLT,), ()),
    "Testork Beispiel": Job("Player-1-0000000C", "Horde", (HERB,), (CLOTH,), (truth.MAKE_KIT,)),
}
# From and to which price of one they buy and sell.
BUYS = {CLOTH: (18, 24), LEATHER: (180, 260), DUST: (300, 500), BOLT: (60, 80)}
SELLS = {
    CLOTH: (28, 40),
    LEATHER: (280, 380),
    BAG: (4000, 6000),
    GLOVES: (3000, 4200),
    KIT: (900, 1300),
    DUST: (600, 900),
    HERB: (150, 260),
    HIDE: (900, 1500),
    BOLT: (90, 130),
    PEARL: (700, 900),
    AGILITY: (30000, 50000),
    HEALING: (30000, 50000),
    THREAD: (12, 15),
    BREAD: (30, 40),
}


# --- the tool ------------------------------------------------------------------------------


class Tool:
    """The web tool of one user, in memory. `problems`: what should never happen."""

    def __init__(self) -> None:
        self.world = World(catalogue=CATALOGUE)
        self.problems: list[str] = []

    def upload(self, data: bytes, now: int) -> int:
        """Returns how many records were too many for one upload."""
        for part in read_parts(data, now):
            assert part is not None and not part.skipped
            self.world.save(part)
        return 0

    def source(self, now: int) -> Source:
        return self.world.source(now)

    def open(self, now: int) -> Opened:
        source = self.source(now)
        return booking.review(source, interpret(source))

    def write(self, change: LedgerChange, now: int, number: int | None = None) -> int:
        """Returns the number of the booking."""
        return self.world.apply(change, number, now)

    def book(self, opened: Opened, answers: Mapping[str, Answer], now: int) -> int | None:
        """Returns the number of the booking, None when no trade rests on it."""
        change = booking.book(opened, Request(answers, {}, {}, False))
        number = self.write(change, now)
        return number if any(k.booking == number for k in self.world.links) else None

    def undo(self, number: int, now: int) -> None:
        """`LedgerError` when a trade logged by hand needs the units."""
        source = self.source(now)
        self.write(booking.undo(source, interpret(source), number), now, number)

    def edit(self, change: LedgerChange, now: int) -> bool:
        """What the user does in the trade log. False: the ledger refuses it."""
        trades = {**self.world.trades, **change.update}
        kept = [t for i, t in trades.items() if i not in change.delete]
        added = [new.row.trade(self.world.next_id + n, -1) for n, new in enumerate(change.rows)]
        try:
            core.validate([*kept, *added])
        except core.LedgerError:
            return False
        self.write(change, now)
        return True


class Careful(Tool):
    """Proves two sentences of section 4 with every booking: what is booked is linked, and an undo
    gives back the ledger and the decisions of before."""

    def book(self, opened: Opened, answers: Mapping[str, Answer], now: int) -> int | None:
        before, shares = _copy(self.world), opened.found.shares
        number = super().book(opened, answers, now)
        linked, was_linked = _linked(self.world), _linked(before)
        booked, was_booked = _booked(self.world), _booked(before)
        for record in booked - linked:  # but for those whose trade the user has deleted
            if shares.get(record, record) not in was_booked - was_linked:
                self.problems.append(f"booking {number}: {record} is booked, but not linked")
        for record in linked - booked:
            if self.world.records[record][1].kind in DECIDING:
                self.problems.append(f"booking {number}: {record} is linked, but not booked")
        # What the booking itself has taken out of the ledger is not written again.
        if number is not None and booked >= was_booked:
            left = [p.records for p in opened.found.proposals if answers.get(p.key) == LEAVE]
            before.decisions |= dict.fromkeys(itertools.chain(*left), "left")
            # Every booking makes the guesses again, and since the last one trades were edited.
            before.apply(booking.book(opened, Request({}, {}, {}, wallet=False)), None, now)
            self._undo_at_once(number, before, shares, now)
        return number

    def _undo_at_once(self, number: int, before: World, copies: Collection[str], now: int) -> None:
        """On a copy of the ledger. Nobody asks whether a record of `copies` is decided: they
        follow what they are copies of."""
        after, self.world = self.world, _copy(self.world)
        try:
            self.undo(number, now)
        except core.LedgerError as error:
            self.problems.append(f"booking {number} cannot be undone at once: {error}")
        else:
            have, want = (
                {r: d for r, d in w.decisions.items() if r not in copies}
                for w in (self.world, before)
            )
            if have != want or _values(self.world) != _values(before):
                self.problems.append(f"the undo of booking {number} does not give back what was")
        self.world = after


def _booked(world: World) -> set[str]:
    return {record for record, decision in world.decisions.items() if decision == "booked"}


def _linked(world: World) -> set[str]:
    """The records that a trade rests on. A guess only borrows them."""
    return {k.record_id for k in world.links if world.trades[k.trade_id].source != GUESS}


def _copy(world: World) -> World:
    out = copy.copy(world)
    out.trades, out.decisions = dict(world.trades), dict(world.decisions)
    return out


def _values(world: World) -> Counter[core.Trade]:
    """The ledger without the ids of the trades."""
    return Counter(replace(t, trade_id=0) for t in world.trades.values())


# --- the user ------------------------------------------------------------------------------


class Player:
    """Plays an evening of the seed. One call of `random` more or less makes another one."""

    def __init__(self, seed: int, style: Style, tool: Tool | None = None) -> None:
        self.rng = random.Random(seed * 7919 + 1)
        self.style, self.tool = style, tool or Tool()
        self.chars = [
            Char(name, job.guid, job.faction)
            for name, job in JOBS.items()
            if style.horde or job.faction == "Alliance"
        ]
        self.realm = Realm(seed, self.chars, style.made_first)
        if style.logs_early:
            self.realm.on_sale = self._log_early
        self.pcs = [Computer(f"PC{i}AAAAA") for i in range(style.pcs)]
        self.left: set[int] = set()  # events that the ledger shall not have
        self.logged: dict[int, set[int]] = {}  # trade logged by hand -> the events it stands for
        self.written: dict[int, core.Trade] = {}  # every row logged by hand, as it was then
        self.kept: dict[int, set[int]] = {}  # the same of those that stay as they were logged
        self.bookings: list[int | None] = []  # None: it is undone, or no trade rests on it
        self.taken: set[int] = set()  # what this booking makes of trades logged by hand: used, ...
        self.replaced: list[int] = []  # ... or deleted afterwards, because it has the addon's rows

    # --- the game ---

    def play(self) -> None:
        """Four evenings; three days later everybody empties the mailbox."""
        rng, realm, style = self.rng, self.realm, self.style
        olds: dict[int, Computer] = {}
        for _ in range(4):
            for char in rng.sample(self.chars, len(self.chars)):
                if rng.random() < 0.85:
                    i = rng.randrange(len(self.pcs))
                    if style.old_file and i in olds and rng.random() < style.old_file:
                        self._upload(self.pcs[i])
                        self.pcs[i] = olds.pop(i)
                    elif style.old_file and rng.random() < 0.3:
                        olds[i] = copy.deepcopy(self.pcs[i])
                    self._session(char, self.pcs[i])
                    realm.go(rng.randint(30, 900))
                    if rng.random() < 0.3:
                        self.save()
            if rng.random() < 0.6:
                self.save()
            realm.go(DAY - (realm.now - T0) % DAY)
        realm.go(3 * DAY)
        for char in self.chars:
            realm.login(char, self.pcs[0])
            realm.go(5)
            realm.take(char)
            realm.go(30)
            realm.logout(char)
        while self.save(final=True):  # until the tool has taken every record
            pass
        for _ in range(3):  # what stayed open because something before it was open
            if any(p.kind != "merchant" for p in self.tool.open(realm.now).found.proposals):
                self.save(final=True)

    def _session(self, char: Char, pc: Computer) -> None:
        rng, realm = self.rng, self.realm
        realm.login(char, pc)
        for _ in range(rng.randint(5, 14)):
            realm.go(rng.randint(10, 400))
            act = rng.choice(
                (
                    self._mail,
                    self._auctions,
                    self._auctions,
                    self._craft,
                    self._craft,
                    self._gather,
                    self._merchant,
                    self._give,
                    self._use,
                )
            )
            act(char)
            if rng.random() < 0.05:
                realm.reload(char)
                self.save()
        realm.logout(char)

    def _gather(self, char: Char) -> None:
        job = JOBS[char.name]
        if goods := job.gathers + (job.also if self.style.mixed else ()):
            self.realm.gather(char, self.rng.choice(goods), self.rng.randint(3, 25))

    def _use(self, char: Char) -> None:
        goods = [item for item, units in char.bags.items() if units]
        if self.style.uses and goods:
            self.realm.use(char, self.rng.choice(goods), self.rng.randint(1, 5))

    def _give(self, char: Char) -> None:
        rng = self.rng
        if others := [x for x in self.chars if x is not char and x.faction == char.faction]:
            other = rng.choice(others)
            for item, units in list(char.bags.items()):
                if units and rng.random() < 0.4:
                    self.realm.give(char, other, item, rng.randint(1, units))

    def _craft(self, char: Char) -> None:
        rng, realm, crafts = self.rng, self.realm, JOBS[char.name].crafts
        for recipe in rng.sample(crafts, len(crafts)) * rng.randint(1, 2):
            times, gap = rng.randint(1, 8), rng.randint(2, 6)
            made = realm.craft(char, recipe, times, gap=gap, back=self.style.returns)
            if made and char.faction == "Alliance" and rng.random() < self.style.logs_craft:
                realm.go(rng.randint(5, 60))
                if not self._booked().intersection(made):  # nobody logs what the tool has
                    self._log_craft(recipe, made)
            if rng.random() < 0.1:
                self.save()
            realm.go(rng.randint(2, 60))

    def _merchant(self, char: Char) -> None:
        rng, style, crafts = self.rng, self.style, JOBS[char.name].crafts
        steps = []
        if crafts and rng.random() < 0.7:
            steps.append(Step("buy", THREAD, rng.choice([5, 20, 20, 40])))
        if rng.random() < 0.2:
            steps.append(Step("buy", BREAD, 20))
        for item, units in char.bags.items():
            if units and item.sells and not item.price and rng.random() < 0.2:
                steps.append(Step("sell", item, rng.randint(1, units)))
        if style.buys_back:
            for _ in range(rng.randint(0, 2)):
                if rng.random() < style.buys_back:
                    steps.append(Step("back", n=rng.randint(-3, -1)))
        if style.crafts_there and crafts and rng.random() < style.crafts_there:
            steps.append(Step("craft", rng.choice(crafts), rng.randint(1, 3)))
        if style.crafts_there and rng.random() < style.crafts_there:
            steps.append(Step("find", PEARL, rng.randint(1, 3)))
        if style.wears and rng.random() < style.wears:
            known = sorted({THREAD, BREAD} | {item for item, *_ in char.sold}, key=lambda i: i.name)
            for _ in range(rng.randint(1, 2)):
                what: Literal["use", "find"] = rng.choice(("use", "find"))
                steps.append(Step(what, rng.choice(known), rng.randint(1, 4)))
        if style.shuffles:
            rng.shuffle(steps)
        if steps:
            self.realm.merchant(char, steps)

    def _auctions(self, char: Char) -> None:
        """A visit to the auction house."""
        rng, realm, style = self.rng, self.realm, self.style
        away = style.blackwater and char.faction == "Alliance" and rng.random() < 0.15
        realm.open(char, BLACKWATER if away else char.home, look=rng.random() < 0.95)
        for more in reversed(range(rng.randint(2, 9))):
            realm.go(rng.randint(3, 90))
            x = rng.random()
            if x < 0.3:
                self._buy(char)
            elif x < 0.34:
                item, price = rng.choice((AGILITY, HEALING)), rng.randint(15000, 25000)
                realm.bid(char, item, price, answer=rng.random() >= truth.NO_ANSWER)
            elif x < 0.36 and style.bids:
                amount, wins = rng.randint(9000, 14000), rng.random() < 0.5
                realm.bid_low(char, HEALING, amount, wins=wins, hours=rng.uniform(0.1, 20))
            elif x < 0.9:
                self._sell(char, leaves=not more and realm.now % 2 == 0)
            else:
                self._cancel(char)
        realm.close(char)

    def _buy(self, char: Char) -> None:
        rng, realm = self.rng, self.realm
        item, units = rng.choice(list(BUYS)), rng.choice([1, 5, 10, 20, 40, 60, 100, 200, 330, 480])
        total = self._price(item, units)
        if units >= 5 and rng.random() < self.style.logs_plan:
            self._buy_planned(char, item, units)
            return
        how: Literal["ok", "refused", "no answer", "lost answer"] = "ok"
        upload = rng.random() < 0.05
        if upload:
            pass
        elif rng.random() < 0.05:
            how = "refused"
        elif rng.random() < truth.NO_ANSWER:
            how = "no answer"
        elif rng.random() < truth.LOST_ANSWER:
            how = "lost answer"
        event = realm.buy(
            char,
            item,
            units,
            total,
            late_quote=rng.random() < 0.2,
            how=how,
            before=rng.choice(list(BUYS)) if rng.random() < 0.05 else None,
            meanwhile=partial(self.save, only=char.pc) if upload else lambda: None,
        )
        if event is not None and rng.random() < self.style.logs:
            realm.go(rng.randint(5, 60))
            total = realm.events[event].total
            if rng.random() >= 0.7:
                total = total // units * units
            self._log("buy", item, units, total, char.house, {event})

    def _price(self, item: Item, units: int) -> int:
        return units * self.rng.randint(*BUYS[item]) + self.rng.randint(0, units - 1)

    def _buy_planned(self, char: Char, item: Item, units: int) -> None:
        rng, realm = self.rng, self.realm
        cuts = sorted(rng.sample(range(1, units), min(units - 1, rng.randint(1, 2))))
        events = set()
        for begin, end in itertools.pairwise([0, *cuts, units]):
            event = realm.buy(char, item, end - begin, self._price(item, end - begin))
            assert event is not None
            events.add(event)
            realm.go(rng.randint(3, 40))
        plan = {"opp_id": 5, "strategy": "dip"}
        self._log("buy", item, units, units * BUYS[item][1], char.house, events, **plan)

    def _sell(self, char: Char, *, leaves: bool) -> None:
        rng, style = self.rng, self.style
        have = [i for i, n in char.bags.items() if n and (not i.price or rng.random() < 0.1)]
        if not have:
            return
        k = min(len(have), rng.randint(2, 3)) if rng.random() < style.quick else 1
        posts = []
        for item in rng.sample(have, k):
            most = rng.randint(1, 200) if item.commodity else rng.randint(1, 5)
            unit = rng.randint(*SELLS[item]) // 10 * 10
            posts.append(Post(item, min(char.bags[item], most), unit, rng.choice([1, 2, 3, 3])))
        if k > 1:
            self.realm.post(char, posts, mixed=rng.random() < 0.5, leaves=leaves)
            return
        item, units, *_ = posts[0]
        some = not item.commodity and units > 1 and rng.random() < 0.1
        self.realm.post(
            char,
            posts,
            missing=rng.randint(1, units - 1) if some else 0,
            asks=rng.random() < 0.1,
            hook=rng.random() >= style.unseen,
            blind=rng.random() < style.blind,
            leaves=leaves,
        )

    def _cancel(self, char: Char) -> None:
        rng, realm = self.rng, self.realm
        mine = [
            a
            for a in realm.auctions
            if a.char is char and a.left and a.end > realm.now and a.house == char.house
        ]
        if mine:
            realm.own(char)  # whoever cancels has looked at the list
            realm.go(rng.randint(1, 4))
        for a in rng.sample(mine, min(len(mine), 3)):
            realm.cancel(char, a)

    def _mail(self, char: Char) -> None:
        rng, style, trades = self.rng, self.style, self.tool.world.trades
        letters = self.realm.take(char, lambda: bool(style.keeps) and rng.random() < style.keeps)
        known = self._booked().union(self.left, *(e for i, e in self.logged.items() if i in trades))
        sales = [x for x in letters if x.what == "sold" and x.event not in known]
        if style.logs_sum:
            same: dict[tuple[Item, int, int], list[Letter]] = {}
            for x in sales:
                same.setdefault((x.item, x.bid // x.count, x.house), []).append(x)
            for some in same.values():
                if len(some) > 1 and rng.random() < style.logs_sum:
                    self._log_letters(some)
                    sales = [x for x in sales if x not in some]
        for x in sales:
            if rng.random() < style.logs:
                self._log_letters([x])

    # --- the trade log ---

    def _log(
        self,
        side: str,
        item: Item,
        units: int,
        total: int,
        house: int,
        events: set[int],
        **other: Any,
    ) -> int | None:
        row = Row(self.realm.now, house, item.sku, side, units, total, source="form", **other)
        return self._log_rows([row], events)

    def _log_rows(self, rows: Sequence[Row], events: set[int]) -> int | None:
        """Returns the last trade, None when the ledger refuses them."""
        world, first = self.tool.world, self.tool.world.next_id
        change = LedgerChange(rows=[NewRow(row, "", "", ()) for row in rows])
        if not self.tool.edit(change, self.realm.now):
            return None
        last = first + len(rows) - 1
        self.logged[last] = events
        self.written |= {i: world.trades[i] for i in range(first, last + 1)}
        return last

    def _log_letters(self, letters: Sequence[Letter]) -> None:
        """One sale for all of them, logged while they read the letters."""
        self.realm.go(self.rng.randint(5, 60))
        units, total = sum(x.count for x in letters), sum(x.bid for x in letters)
        events = {x.event for x in letters if x.event is not None}
        first, cut = letters[0], sum(x.cut for x in letters)
        self._log("sell", first.item, units, total, first.house, events, cut=cut)

    def _log_early(self, a: Auction, units: int, payment: Payment) -> None:
        if self.rng.random() < self.style.logs_early:
            total = units * a.unit
            cut = fees.cut(total, 1500 if a.house == BLACKWATER else 500)
            self._log("sell", a.item, units, total, a.house, payment.events, cut=cut)

    def _log_craft(self, recipe: Recipe, events: Sequence[int]) -> None:
        used: Counter[int] = Counter()
        for e in events:
            used.update(self.realm.events[e].need)
        about: dict[str, Any] = {"strategy": "craft", "craft": "craft", "source": "form"}
        now = self.realm.now
        rows = [
            Row(now, truth.ALLIANCE, sku, "craft_in", n, 0, **about)
            for sku, n in sorted(used.items())
            if n
        ]
        sku, units = recipe.product.sku, recipe.makes * len(events)
        rows.append(Row(now, truth.ALLIANCE, sku, "craft_out", units, 0, **about))
        self._log_rows(rows, set(events))

    def _delete(self, trade: int) -> bool:
        """A craft goes with all its rows."""
        trades = self.tool.world.trades
        batch = trades[trade].batch
        rows = {i for i, t in trades.items() if i == trade or (batch and t.batch == batch)}
        return self.tool.edit(LedgerChange(delete=rows), self.realm.now)

    # --- uploads and bookings ---

    def _events(self, records: Iterable[str]) -> set[int]:
        return {e for r in records for e in self.realm.told.get(r, ())}

    def _booked(self) -> set[int]:
        return self._events(k.record_id for k in self.tool.world.links)

    def _upload(self, pc: Computer) -> int:
        return self.tool.upload(pc.file(), self.realm.now) if pc.records else 0

    def save(self, *, final: bool = False, only: Computer | None = None) -> int:
        """Uploads the saved files and books what the tool proposes, with `final` all of it. Returns
        how many records were too many."""
        rng, realm = self.rng, self.realm
        too_many = sum(self._upload(pc) for pc in self.pcs if only is None or pc is only)
        opened = self.tool.open(realm.now)
        hides = self.style.unseen or self.style.blind  # so the addon cannot count what is up
        if realm.online is None and not too_many and (final or not hides):
            self.tool.problems += _wrong_stock(self, opened)
        self._book(opened, final=final)
        if self.style.undoes and self.bookings and rng.random() < self.style.undoes:
            number = self.bookings[-1] if rng.random() < 0.7 else rng.choice(self.bookings)
            if number is not None:
                try:
                    self.tool.undo(number, realm.now)
                except core.LedgerError:
                    return too_many
                self.bookings = [None if b == number else b for b in self.bookings]
            if rng.random() < 0.7:
                self._book(self.tool.open(realm.now), final=final, hurry=True)
        return too_many

    def _book(self, opened: Opened, *, final: bool, hurry: bool = False) -> None:
        """Answers with the truth. `hurry`: puts nothing off."""
        now, trades = self.realm.now, self.tool.world.trades
        dropped = False
        for p in opened.found.proposals:  # with a craft of their own that does not fit
            if p.kind == "craft" and p.hand and not p.hand.answer:
                events = self._events(p.records)
                for trade in p.hand.trades:  # they want the numbers of the addon
                    if trade in trades and self.logged[trade] & events:
                        dropped |= self._delete(trade)
        if dropped:
            opened = self.tool.open(now)
        self.taken, self.replaced = set(), []
        answers, before = {}, (set(self.left), dict(self.kept))
        for p in opened.found.proposals:
            left = set(self.left)
            answer = self._decide(p, final=final, hurry=hurry)
            if p.key in opened.hidden:  # nobody sees it
                self.left = left
            elif answer:
                answers[p.key] = answer
        if not answers:
            return
        try:
            self.bookings.append(self.tool.book(opened, answers, now))
        except core.LedgerError as error:
            self.tool.problems.append(f"refused: {error}")
            self.left, self.kept = before
            return
        for trade in self.replaced:
            if trade in trades and not self._delete(trade):
                self.tool.problems.append(f"trade {trade} cannot be deleted")

    def _decide(self, p: Proposal, *, final: bool, hurry: bool) -> Answer | None:
        """None: the entry stays open."""
        mood = None if final or hurry else self._mood(p)
        if mood == "leave":
            self.left |= self._events(p.records)
            return LEAVE
        asks = p.questions or (p.hand and not p.hand.answer)
        return self._answer(p) if mood is None and (final or p.ticked or asks) else None

    def _mood(self, p: Proposal) -> Literal["leave", "later"] | None:
        style = self.style
        mood: Literal["leave", "later"] | None = None
        for _ in {row.craft for row in p.rows} or {None}:  # one call for each run of crafts
            x = self.rng.random()
            if p.kind == "purchase" and x < style.for_me and not p.hand and self._is_whole(p):
                mood = "leave"
            elif x < style.for_me + style.waits:
                mood = "later"
        return mood

    def _is_whole(self, p: Proposal) -> bool:
        """Whether the entry has all units of its events, and no trade logged by hand stands for
        one of them."""
        ids, trades = self._events(p.records), self.tool.world.trades
        if any(ids & events for i, events in self.logged.items() if i in trades):
            return False
        return sum(self.realm.events[e].units for e in ids) == sum(row.qty for row in p.rows)

    def _answer(self, p: Proposal) -> Answer:
        """What somebody says who knows what happened."""
        events = [self.realm.events[e] for e in sorted(self._events(p.records))]
        if p.short:
            says = sum(c.qty for c in p.changes) if p.changes else p.rows[0].qty
            back = sum(e.units for e in events if e.kind == "vendor_back")
            sold = sum(e.units for e in events if e.kind == "vendor_sell")
            if says != (-back if p.changes else sold - back):
                if not p.changes:
                    self.left |= {e.id for e in events if e.kind == "vendor_sell"}
                return LEAVE
        if p.hand is None:
            return self._write(p, events)
        ids = {e.id for e in events}
        named = [
            i for i in p.hand.trades if self.logged.get(i, set()) & ids and i not in self.taken
        ]
        if p.hand.answer:
            self.taken |= set(p.hand.trades)
            if p.hand.answer == "mine":
                self.kept |= dict.fromkeys(p.hand.trades, ids)
            return Answer("book")
        if not named:
            return self._write(p, events, "both")
        if p.kind == "craft":
            self.replaced.append(named[0])
            return self._write(p, events, "both")
        self.taken.add(named[0])
        return Answer("book", hand="take", trade=named[0])

    def _write(
        self, p: Proposal, events: Sequence[Event], hand: Literal["both"] | None = None
    ) -> Answer:
        """Books the rows of the entry, with the house and the item that it asks for."""
        asked = {q.what for q in p.questions}
        house = next((e.house for e in events if e.house), p.home)
        sku = events[0].sku if "sku" in asked else None
        return Answer("book", house if "house" in asked else None, sku, hand)


class Editor(Player):
    """Changes and deletes trades of the addon in the trade log, right before a booking. What they
    say there is the truth from then on. The evenings are those of `Player`."""

    def __init__(self, seed: int, style: Style, tool: Tool | None = None) -> None:
        super().__init__(seed, style, tool)
        self.edits = random.Random(seed)

    def _book(self, opened: Opened, *, final: bool, hurry: bool = False) -> None:
        x = self.edits.random()
        if x < 0.5 and self._edit(delete=x < 0.25):
            opened = self.tool.open(self.realm.now)
        super()._book(opened, final=final, hurry=hurry)

    def _edit(self, *, delete: bool) -> bool:
        world, now, stands = self.tool.world, self.realm.now, _meaning(self)
        some = [i for i in sorted(stands) if world.trades[i].source == "addon"]
        some = [i for i in some if world.trades[i].side in ("buy", "sell", "vendor_sell")]
        if not some:
            return False
        t = world.trades[self.edits.choice(some)]
        if delete:
            rows = {t.trade_id}
            if t.side == "vendor_sell":  # all rows of a sale to a merchant go together
                rows = {i for i in some if stands[i] == stands[t.trade_id]}
            done = self.tool.edit(LedgerChange(delete=rows), now)
            if done:
                self.left |= stands[t.trade_id]
            return done
        events = [self.realm.events[e] for e in stands[t.trade_id]]
        if t.qty == 1 or t.side == "vendor_sell" or [e.units for e in events] != [t.qty]:
            return False
        total = core.share(t.total, t.qty - 1, t.qty)
        new = replace(t, qty=t.qty - 1, total=total, source="form")
        new = replace(new, unit_price=core.share(total, 1, new.qty))
        done = self.tool.edit(LedgerChange(update={t.trade_id: new}), now)
        if done:
            events[0].units, events[0].total = new.qty, events[0].total + total - t.total
        return done


class Chooser(Player):
    """Answers otherwise than the page proposes, and is right too: keeps a trade as they logged it,
    says that it is another one, puts a tenth off, leaves out what the ledger shall not have, and
    puts some of that back. They also buy goods from other players, which the addon never sees."""

    def save(self, *, final: bool = False, only: Computer | None = None) -> int:
        too_many = super().save(final=final, only=only)
        found = self.tool.open(self.realm.now).found
        left = [c.proposal for c in found.closed if self._events(c.proposal.records) & self.left]
        if left and not final and self.rng.random() < 0.3:
            p = self.rng.choice(left)
            self.tool.write(booking.put_back(found, [p.key]), self.realm.now)
            self.left -= self._events(p.records)
        return too_many

    def _buy(self, char: Char) -> None:
        super()._buy(char)
        last = next((e for e in reversed(self.realm.events) if e.kind == "buy"), None)
        if last and self.rng.random() < 0.2:  # the same goods for the same money
            item, house = BY_SKU[last.sku], char.house
            event = self.realm.trade(char, item, last.units, last.total)
            self.realm.go(self.rng.randint(5, 60))
            trade = self._log("buy", item, last.units, last.total, house, {event})
            assert trade is not None
            self.kept[trade] = {event}

    def _decide(self, p: Proposal, *, final: bool, hurry: bool) -> Answer | None:
        kept = (events for i, events in self.kept.items() if i in self.tool.world.trades)
        if self._events(p.records) <= set[int]().union(*kept):
            return LEAVE  # a trade that they have kept stands for it
        return super()._decide(p, final=final, hurry=hurry)

    def _mood(self, p: Proposal) -> Literal["leave", "later"] | None:
        x = self.rng.random()
        if x < 0.1:
            return "later"
        alone = not (p.hand or p.changes or p.short)
        return "leave" if x < 0.2 and alone and self._is_whole(p) else None

    def _answer(self, p: Proposal) -> Answer:
        trades, ids = self.tool.world.trades, self._events(p.records)
        events = [self.realm.events[e] for e in sorted(ids)]
        if p.short or p.changes:
            if any(e.of in self.left for e in events):
                return LEAVE
            return super()._answer(p)
        used = self.taken.union(self.kept, self.replaced)
        free = trades.keys() - used - {k.trade_id for k in self.tool.world.links}
        mine = {i for i in free & self.logged.keys() if self.logged[i] & ids}
        named = p.hand.trades if p.hand else ()
        fits = ids == set[int]().union(*(self.logged.get(i, ()) for i in named))
        if not mine.intersection(named) or (p.hand and p.hand.answer and not fits):
            self.replaced += sorted(mine)  # they want the rows of the addon
            return self._write(p, events, "both" if p.hand else None)
        first = next(i for i in named if i in mine)
        if len(mine) == 1 and self._is_right(first, ids) and self.rng.random() < 0.5:
            self.taken.add(first)
            self.kept[first] = self.logged[first]
            return Answer("book", hand="mine", trade=first)
        return super()._answer(p)

    def _is_right(self, trade: int, ids: set[int]) -> bool:
        """Whether a trade that they logged says what happened, and all of this."""
        t, said = self.tool.world.trades[trade], [self.realm.events[e] for e in self.logged[trade]]
        true = [sum(e.units for e in said), sum(e.total for e in said), sum(e.cut for e in said)]
        return ids <= self.logged[trade] and [t.qty, t.total, t.cut] == true


# --- the comparison with the truth ---------------------------------------------------------

KINDS = {  # what happened -> what stands in the ledger for it
    "buy": "buy",
    "vendor_buy": "buy",
    "sell": "sell",
    "vendor_sell": "vendor_sell",
    "craft": "craft_out",
    "lost": "deposit_lost",
}


def differences(player: Player) -> list[str]:
    """What is wrong when the evenings are over."""
    opened = player.tool.open(player.realm.now)
    again = [p for p in opened.found.proposals if p.kind != "merchant" and not p.short]
    return [
        *player.tool.problems,
        *(f"{p.key} is proposed again" for p in again),
        *_unequal(player.tool.world.trades.values(), _true_ledger(player)),
        *_wrong_rows(player),
        *_wrong_count(player, opened),
    ]


def _meaning(player: Player) -> dict[int, set[int]]:
    """The events that a trade stands for, as its records say it or, when it was kept, the user."""
    trades, events = player.tool.world.trades, player.realm.events
    out: defaultdict[int, set[int]] = defaultdict(set)
    for k in player.tool.world.links:
        t = trades[k.trade_id]
        if t.source != GUESS and t.side in KINDS.values():
            told = player.realm.told.get(k.record_id, ())
            out[k.trade_id] |= {e for e in told if KINDS.get(events[e].kind) == t.side}
    return {**out, **{i: events for i, events in player.kept.items() if i in trades}}


def _true_ledger(player: Player) -> list[core.Trade]:
    """What the user logged decides which events are one trade and, if they kept it, when it was."""
    trades, events = player.tool.world.trades, player.realm.events
    one, at, found = dict[int, int](), dict[int, int](), set[int]()
    for i, stands in _meaning(player).items():
        if trades[i].side == "deposit_lost":
            found |= stands
        elif trades[i].side == "craft_out" or trades[i].source == "form":
            one |= dict.fromkeys(stands, i)
        if i in player.kept:
            at[i] = int(trades[i].ts.timestamp())
    unknown = {e.id for e in events if e.unknown and e.id not in found}
    return truth.ledger(events, player.left | unknown, one, at)


def _unequal(
    have: Collection[core.Trade], want: Collection[core.Trade], few: int = FEW
) -> Iterator[str]:
    """Where the sums of two ledgers differ. Units of lost deposits do not count: a loss of no
    copper is no row."""
    a, b = _sums(have), _sums(want)
    for key in sorted(a.keys() | b.keys()):
        what, house, sku = key
        (units, money, cut), (true_units, true_money, true_cut) = a[key], b[key]
        rough = few if what in ("deposit_lost", "profit", "stock", "gold") else 0
        if (
            (units != true_units and what != "deposit_lost")
            or abs(money - true_money) > rough
            or cut != true_cut
        ):
            name = f"{BY_SKU[sku].name} on {house}" if sku else "in all"
            yield f"{what} {name}: {units, money, cut}, true {true_units, true_money, true_cut}"


def _sums(trades: Collection[core.Trade]) -> defaultdict[tuple[str, int, int], list[int]]:
    """Units, money and cut by side, house and item. In the same way the profits, the stock with
    its cost, and the gold."""
    out: defaultdict[tuple[str, int, int], list[int]] = defaultdict(lambda: [0, 0, 0])

    def add(what: str, house: int, sku: int, *numbers: int) -> None:
        for n, number in enumerate(numbers):
            out[what, house, sku][n] += number

    for t in trades:
        add(t.side, t.house_id, t.sku_id, t.qty, t.total, t.cut)
    led = core.replay(trades)
    for r in led.realized:
        add("profit", r.house_id, r.sku_id, 0, r.profit)
    for p in led.open_positions():
        add("stock", p.house_id, p.sku_id, p.qty, p.cost_basis)
    add("gold", 0, 0, 0, sum(copper for _, copper in led.cash))
    return out


def _wrong_rows(player: Player) -> Iterator[str]:
    """Every trade against the events that it stands for, and the events without a trade."""
    trades, events = player.tool.world.trades, player.realm.events
    groups: list[tuple[set[int], set[int]]] = []  # trades and events that belong together
    for i, stands in _meaning(player).items():
        ts, late = trades[i].ts.timestamp(), 1
        if trades[i].side == "buy":  # perhaps only its letter tells of it, a minute later
            late = 61
        if i not in player.kept and all(abs(events[e].ts - ts) > late for e in stands):
            yield f"{trades[i]} is not of the time of {[events[e] for e in stands]}"
        if trades[i].side != "vendor_sell":  # their units lack what was bought back
            same = [group for group in groups if group[1] & stands]
            groups = [group for group in groups if group not in same]
            ids = {i}.union(*(group[0] for group in same))
            groups.append((ids, stands.union(*(group[1] for group in same))))
    for ids, stands in groups:
        booked, true = [trades[i] for i in sorted(ids)], [events[e] for e in sorted(stands)]
        a = [sum(n) for n in zip(*((t.qty, t.total, t.cut) for t in booked), strict=True)]
        b = [sum(n) for n in zip(*((e.units, e.total, e.cut) for e in true), strict=True)]
        rough = FEW if booked[0].side == "deposit_lost" else 0
        places = {(t.house_id, t.sku_id) for t in booked}
        if (
            not true
            or a[0] != b[0]
            or abs(a[1] - b[1]) > rough
            or a[2] != b[2]
            or (true[0].house and places != {(e.house, e.sku) for e in true})
        ):
            yield f"{booked} stands for {true}"
    done = player.left.union(*(stands for _, stands in groups))
    for e in events:
        nothing = e.kind == "lost" and (e.unknown or e.total <= FEW)
        if e.kind in ("buy", "sell", "craft", "lost") and e.id not in done and not nothing:
            yield f"{e} is not in the ledger"


def _wrong_stock(player: Player, opened: Opened) -> Iterator[str]:
    """What the stock table and the purse say about the game (5), when all files are uploaded."""
    when, (units, gold, out) = player.realm.now - T0, player.realm.shown()
    game = Counter({line.sku: line.game for line in opened.stock})
    for sku in sorted(units.keys() | game.keys()):
        if units[sku] != game[sku]:
            yield f"stock at {when}: {game[sku]} {BY_SKU[sku].name}, true {units[sku]}"
    lines = opened.purse.lines if opened.purse else ()
    if sum(line.gold + line.letters for line in lines) != gold:
        yield f"gold at {when}: {lines}, true {gold}"
    if out is not None and abs(sum(line.deposits for line in lines) - out) > FEW:
        yield f"deposits at {when}: {lines}, true {out}"


def _wrong_count(player: Player, opened: Opened) -> Iterator[str]:
    """The user settles every difference of the stock table: then the ledger has what they have,
    but for the items that wait for an answer."""
    lines = [line for line in opened.stock if line.ledger != line.game and not line.open]
    answers = {x.sku: StockAnswer("add" if x.ledger < x.game else "used") for x in lines}
    world, held = _copy(player.tool.world), Counter[int]()
    change = booking.book(opened, Request({}, {}, answers, wallet=True))
    world.apply(change, None, opened.source.now)
    for p in core.replay(world.trades.values()).open_positions():
        held[p.sku_id] += p.qty
    true, waiting = player.realm.units(), {line.sku for line in opened.stock if line.open}
    for sku in sorted((held.keys() | true.keys()) - waiting):
        if held[sku] != true[sku]:
            yield f"after the stock count: {held[sku]} {BY_SKU[sku].name}, true {true[sku]}"


# --- the checks ----------------------------------------------------------------------------


def exact(seed: int, style: Style, kind: type[Player] = Player) -> list[str]:
    """The ledger is the true one."""
    player = kind(seed, style, Careful())
    player.play()
    return differences(player)


def undone(seed: int, style: Style) -> list[str]:
    """Every booking is taken back, in any order: what stays is what was logged by hand. Where one
    of these trades needs the units, the user deletes it, or first what they made of it."""
    player = Player(seed, style)
    player.play()
    tool, now, rng = player.tool, player.realm.now, random.Random(seed)
    numbers = sorted({k.booking for k in tool.world.links})
    while numbers:
        refused = {}
        for number in rng.sample(numbers, len(numbers)):
            try:
                tool.undo(number, now)
            except core.LedgerError as error:
                refused[number] = error.trade_id
        if len(refused) == len(numbers):
            mine = [i for i in player.written if i in tool.world.trades]
            needs = set(refused.values())
            if not needs <= set(mine):
                return [f"no trade logged by hand needs the units: {refused}"]
            mine.sort(key=lambda i: (i not in needs, -i))
            assert any(player._delete(i) for i in mine)
        numbers = sorted(refused)
    closed = tool.open(now).found.closed
    deleted = [c.proposal.key for c in closed if c.state == "deleted"]
    tool.write(booking.put_back(tool.open(now).found, deleted), now)
    out, newest = [], dict[tuple[str, int], int]()
    for i, t in sorted(tool.world.trades.items(), key=lambda x: x[1].ts):
        if i not in player.written:
            newest[t.side, t.sku_id] = i
        elif t != player.written[i]:
            out.append(f"{t} was {player.written[i]}")
    # The import takes the oldest goods of a merchant, each purchase whole, until they are enough:
    # the newest must be needed.
    for i in newest.values():
        t = tool.world.trades[i]
        if tool.edit(LedgerChange(delete={i}), now):
            out.append(f"{t} is left, and no trade needs it")
    still = _booked(tool.world) - _linked(tool.world)
    return out + [f"{record} is still booked" for record in still]


def in_one_go(seed: int, style: Style) -> list[str]:
    """All records are booked at once. While the evenings run nothing is logged by hand or left
    out: afterwards nobody would know of it."""
    plain = replace(style, logs=0, logs_craft=0, logs_early=0, logs_sum=0, logs_plan=0, for_me=0)
    played, player = Player(seed, plain), Player(seed, plain, Careful())
    played.play()
    player.realm, player.tool.world = played.realm, copy.copy(played.tool.world)
    world, now = player.tool.world, played.realm.now
    world.trades, world.decisions, world.links = {}, {}, []
    for _ in range(4):  # some entries wait for others
        player._book(player.tool.open(now), final=True)
    return differences(player)


CHECKS: dict[str, Callable[[int, Style], list[str]]] = {
    "exact": exact,
    "chosen": partial(exact, kind=Chooser),
    "edited": partial(exact, kind=Editor),
    "undone": undone,
    "in_one_go": in_one_go,
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Plays simulated evenings and names what is wrong."
    )
    parser.add_argument("check", choices=CHECKS)
    parser.add_argument("sets", type=int, nargs="+", choices=SETS)
    parser.add_argument("--first", type=int, default=1, help="seed")
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--show", type=int, default=5, help="lines of a seed")
    args = parser.parse_args()
    for number in args.sets:
        wrong = []
        for seed in range(args.first, args.first + args.seeds):
            if found := CHECKS[args.check](seed, SETS[number]):
                wrong.append(seed)
                print(f"set {number}, seed {seed}:", *found[: args.show], sep="\n    ", flush=True)
        print(f"set {number}: {len(wrong)} of {args.seeds} differ {wrong}")
        if args.check == "exact" and (new := set(wrong) - KNOWN.get(number, set())):
            print(f"    not known before: {sorted(new)}")


if __name__ == "__main__":
    main()
