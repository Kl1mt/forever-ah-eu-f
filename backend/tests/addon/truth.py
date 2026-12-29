"""A small game that knows the truth (spec 13 section 11).

`Realm` plays the auction house, the mailbox, crafts and merchants for the characters of one user.
What happens is written down twice: as the addon would record it (spec 12), with everything that is
known to go wrong there, and as an `Event` that says how it really was. `ledger` makes the trades of
somebody who saw all events.

Nothing of `fah.addon` is used here: a mistake that both sides share would prove itself. The seed
decides everything, so one call of `random` more or less makes other evenings of every seed.
"""

from __future__ import annotations

import base64
import heapq
import itertools
import json
import random
import zlib
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import Any, Literal, NamedTuple

from fah.ledger import core
from fah.strategy import fees

DAY = 86_400
T0 = int(datetime(2027, 1, 4, 18, 0, tzinfo=UTC).timestamp())  # a Monday, 19:00 in Paris
MAINTENANCE = T0 + 34 * 3600  # Wednesday, 05:00 in Paris
ALLIANCE, HORDE, BLACKWATER = 111, 114, 117
SENDER = {ALLIANCE: "Alliance", HORDE: "Horde", BLACKWATER: "Blackwater"}
HOURS = {1: 2, 2: 8, 3: 24}  # how long an auction lasts, by the number the game has for it
KEPT = 12  # so many stacks a merchant sells back
PAID = 3600  # seconds from a sale to its money

# How often the odd things happen that the records of others and the game's own code show.
QUOTE_OFF = 0.011  # a purchase costs another sum than its quote
NAMED = 0.8  # the client knows what an auction is when its posting is confirmed
WRONG_TEXT = 0.01  # a letter that returns goods has the text of another auction
SENDER_KNOWN = 0.5
MAPS_LATE = 0.03  # the window knows its maps only a second later
NO_ANSWER = 0.03  # a bid or a purchase gets no answer, and nothing was bought
LOST_ANSWER = 0.01  # a purchase gets no answer, and it was one
LETTER_LATE = 0.017  # the letter of a purchase comes a minute later
LATENCY = 0.3  # seconds from the server to the client
MADE_SEEN = 0.97  # the client tells what a craft made


@dataclass(frozen=True, slots=True)
class Item:
    id: int
    name: str
    sku: int
    stack: int  # 1: it does not stack, and is no commodity
    sells: int  # what a merchant pays for one
    price: int | None = None  # what a merchant asks for one
    bonus: str = ""

    @property
    def link(self) -> str:
        bonus = f"1:1:{self.bonus}:1:28:4512:::::" if self.bonus else ":::::"
        return f"item:{self.id}::::::::29:1485::{bonus}"

    @property
    def commodity(self) -> bool:
        return self.stack > 1

    @property
    def fields(self) -> dict[str, Any]:
        return {"item": self.id, "link": self.link, "name": self.name}

    def stacks(self, units: int) -> list[tuple[Item, int]]:
        return [(self, min(units - n, self.stack)) for n in range(0, units, self.stack)]


CLOTH, LEATHER = Item(1, "Cloth", 1, 20, 13), Item(2, "Leather", 2, 20, 75)
BAG, BOLT = Item(3, "Bag", 3, 1, 500), Item(5, "Bolt", 5, 20, 40)
GLOVES, KIT = Item(6, "Gloves", 6, 1, 861), Item(7, "Kit", 7, 10, 60)
THREAD = Item(50, "Thread", 50, 20, 2, price=10)
DUST, HERB = Item(60, "Dust", 60, 20, 0), Item(70, "Herb", 70, 20, 25)
HIDE = Item(80, "Hide", 80, 20, 225)
BREAD = Item(90, "Bread", 90, 20, 6, price=25)
PEARL = Item(95, "Pearl", 95, 20, 100)
AGILITY = Item(9809, "Tunic of Agility", 101, 1, 1200, bonus="12728")
HEALING = Item(9809, "Tunic of Healing", 102, 1, 1200, bonus="12735")
ITEMS = (
    *(CLOTH, LEATHER, BAG, BOLT, GLOVES, KIT, THREAD, DUST),
    *(HERB, HIDE, BREAD, PEARL, AGILITY, HEALING),
)
BY_SKU = {item.sku: item for item in ITEMS}


@dataclass(frozen=True, slots=True, eq=False)
class Recipe:
    spell: int
    product: Item
    makes: int
    need: Mapping[Item, int]


MAKE_BOLT = Recipe(901, BOLT, 1, {CLOTH: 2})
MAKE_BAG = Recipe(902, BAG, 1, {BOLT: 3, THREAD: 1})
MAKE_GLOVES = Recipe(903, GLOVES, 1, {LEATHER: 5, THREAD: 1})
MAKE_KIT = Recipe(904, KIT, 2, {LEATHER: 3})

Kind = Literal["buy", "sell", "lost", "craft", "vendor_buy", "vendor_sell", "vendor_back"]


@dataclass(slots=True)
class Event:
    """Something that really happened."""

    id: int
    ts: int
    kind: Kind
    home: int  # home house of the character
    sku: int  # of a craft its product
    units: int
    total: int = 0
    cut: int = 0
    house: int = 0  # 0 at a merchant
    need: Mapping[int, int] = field(default_factory=dict)  # of a craft: units used, by sku
    of: int | None = None  # goods bought back: the event of their sale
    unknown: bool = False  # lost: no record tells the deposit


@dataclass(slots=True, eq=False)
class Letter:
    number: int
    came: float
    what: str  # sold, won, expired, cancelled, outbid, or given by another own character
    item: Item
    house: int = 0
    count: int = 0
    bid: int = 0
    deposit: int = 0  # so much of it came back with a sale, or is lost with returned goods
    cut: int = 0
    gold: int = 0
    goods: Sequence[tuple[Item, int]] = ()
    event: int | None = None
    text_of: Item | None = None  # the known mistake of the game: the text of another auction
    seen: bool = False  # by the addon
    taken: bool = False


@dataclass(slots=True, eq=False)
class Auction:
    id: int
    char: Char
    item: Item
    house: int
    units: int
    left: int
    unit: int  # price of one
    deposit: int
    posted: int
    end: int
    unknown: bool  # as in `Event`
    refunded: int = 0  # of the deposit
    sold: list[tuple[int, int, int]] = field(default_factory=list)  # units, money, when it comes


@dataclass(slots=True, eq=False)
class Payment:
    """Money of a sale on its way."""

    char: Char
    item: Item
    unit: int
    house: int
    units: int
    deposit: int
    sold: int  # when
    events: set[int] = field(default_factory=set)  # its event, as soon as the letter is there


@dataclass(slots=True)
class Computer:
    """The saved file of the addon on one computer, and what the addon remembers there."""

    db: str
    records: list[dict[str, Any]] = field(default_factory=list)
    headers: dict[int, dict[str, Any]] = field(default_factory=dict)  # by session
    states: dict[str, dict[str, Any]] = field(default_factory=dict)  # by GUID, as the next two
    letters: dict[str, dict[int, str]] = field(default_factory=dict)  # number -> its record
    rows: dict[str, list[tuple[tuple[int, ...], int]]] = field(default_factory=dict)  # own auctions
    session: int = 0  # the last one, and the number of its last record
    n: int = 0

    def file(self) -> bytes:
        parts: list[dict[str, Any]] = []
        told = {self.headers[r["s"]]["guid"] for r in self.records}
        for some in itertools.batched(self.records, 500, strict=False):
            headers = {r["s"]: self.headers[r["s"]] for r in some}
            parts.append({"f": 1, "a": "1.0", "db": self.db, "s": headers, "r": some})
        parts[-1]["st"] = {guid: state for guid, state in self.states.items() if guid in told}
        packed = (base64.b64encode(zlib.compress(json.dumps(part).encode())) for part in parts)
        return b"\n".join(b"FAHT1!" + part for part in packed)


@dataclass(slots=True, eq=False)
class Char:
    name: str
    guid: str
    faction: str
    bags: Counter[Item] = field(default_factory=Counter)
    gold: int = 5_000_000
    letters: list[Letter] = field(default_factory=list)
    # What a merchant would sell back: units, money and the event of the sale.
    sold: list[tuple[Item, int, int, int]] = field(default_factory=list)
    rewarded: set[Recipe] = field(default_factory=set)  # their first craft has brought its reward
    # Of the running session:
    pc: Computer = field(init=False)
    session: int = 0
    n: int = 0
    house: int = 0  # whose window is open
    recipes: set[Recipe] = field(default_factory=set)  # those that have a record
    listed: set[int] = field(default_factory=set)  # the letters that the client was sent ...
    listed_at: int = 0
    shown: set[int] = field(default_factory=set)  # ... and those there at the last look

    @property
    def home(self) -> int:
        return ALLIANCE if self.faction == "Alliance" else HORDE


class Post(NamedTuple):
    item: Item
    units: int
    unit: int
    lasts: int  # as in `HOURS`


class Step(NamedTuple):
    """What somebody does at a merchant."""

    what: Literal["buy", "sell", "back", "use", "find", "craft"]
    goods: Item | Recipe | None = None  # none for `back`
    n: int = 1  # units, crafts, or the place in the list of what can be bought back


class Realm:
    """`made_first`: the record of a product comes after that of its craft (0), before it (1), or
    now so and now so (2). Nobody knows yet what the game does (check C11)."""

    def __init__(self, seed: int, chars: Sequence[Char], made_first: int = 0) -> None:
        self.rng = random.Random(seed)
        self.chars, self.made_first = chars, made_first
        self.now = T0
        self.online: Char | None = None
        self.events: list[Event] = []
        self.told: dict[str, set[int]] = {}  # record -> the events it tells of
        self.auctions: list[Auction] = []
        self.payments: list[Payment] = []
        # Called when units are sold while their owner is online.
        self.on_sale: Callable[[Auction, int, Payment], None] | None = None
        self._later: list[tuple[int, int, Callable[[], None]]] = []
        self._order = itertools.count()
        self._auction = itertools.count(628_000_000)
        self._number = itertools.count(1)
        self._at(MAINTENANCE, self._maintenance)

    # --- time, events and records ---

    def go(self, seconds: int) -> None:
        """Lets time pass."""
        stop = self.now + seconds
        while self._later and self._later[0][0] <= stop:
            ts, _, happen = heapq.heappop(self._later)
            self.now = max(self.now, ts)
            happen()
        self.now = stop

    def _at(self, ts: int, happen: Callable[[], None]) -> None:
        heapq.heappush(self._later, (ts, next(self._order), happen))

    def _happened(self, kind: Kind, char: Char, item: Item, units: int, **fields: Any) -> int:
        event = Event(len(self.events), self.now, kind, char.home, item.sku, units, **fields)
        self.events.append(event)
        return event.id

    def _record(self, char: Char, kind: str, event: int | None = None, **fields: Any) -> str:
        """Writes a record of the addon and returns its id. What has no value is left out."""
        char.n += 1
        given = {name: value for name, value in fields.items() if value is not None}
        char.pc.records.append({"n": char.n, "s": char.session, "t": self.now, "k": kind, **given})
        record = f"{char.pc.db}-{char.session}-{char.n}"
        if event is not None:
            self.told[record] = {event}
        return record

    def _state(self, char: Char, part: str, **fields: Any) -> None:
        char.pc.states.setdefault(char.guid, {})[part] = {"t": self.now, **fields}

    def _bags(self, char: Char) -> None:
        self._state(char, "bags", rows=[[i.id, i.link, n] for i, n in char.bags.items() if n])
        self._state(char, "gold", gold=char.gold)

    def login(self, char: Char, pc: Computer) -> None:
        self.online = char
        char.pc, char.n, char.recipes = pc, 0, set()
        char.session = max(self.now, pc.session + 1)
        header = {"guid": char.guid, "name": char.name, "faction": char.faction, "region": "EU"}
        header |= {"locale": "enUS", "build": "71619", "addon": "1.0"}
        before = {"prev": pc.session, "prev_n": pc.n} if pc.session else {}
        pc.headers[char.session] = {**header, "mode": 15, "pvp": 0, "rp": 0, "hc": 0, **before}
        pc.session, pc.n = char.session, 0
        self.go(2)
        self._bags(char)

    def logout(self, char: Char) -> None:
        self._record(char, "end")
        char.pc.n = char.n
        char.sold = []  # assumed: after a logout no merchant sells anything back
        self.online = None

    def reload(self, char: Char) -> None:
        sold = char.sold
        self.logout(char)
        self.go(8)
        self.login(char, char.pc)
        char.sold = sold

    # --- auction house ---

    def open(self, char: Char, house: int, *, look: bool) -> None:
        """`look`: the client is sent the list of the own auctions."""
        rng = self.rng
        char.house = house
        maps, npc = [1454, 1414], 99999
        if house == BLACKWATER:
            maps, npc = rng.choice(([1434, 1415], [1446, 1414])), rng.choice((15677, 9858, 77777))
        elif house == ALLIANCE:
            maps, npc = rng.choice(([1453, 1415], [1455, 1415])), rng.choice((8670, 8669, 99999))
        if rng.random() < MAPS_LATE:
            self._record(char, "open", npc=npc, gold=char.gold)
            self.go(1)
        self._record(char, "open", npc=npc, gold=char.gold, maps=maps)
        if look:
            self.go(3)
            self.own(char)

    def close(self, char: Char) -> None:
        if char.house:
            self._record(char, "close")
            char.house = 0

    def own(self, char: Char) -> None:
        """The list of the own auctions. The addon records the rows that it has not seen yet."""
        rows = []
        for a in self.auctions:
            if a.char is char and a.house == char.house:
                if a.left and a.end > self.now:
                    rows.append((a, 0, a.left, a.unit, a.end - self.now))
                for units, total, ts in a.sold:
                    if ts > self.now:
                        rows.append((a, 1, units, total, ts - self.now))
        seen = [row for row in char.pc.rows.get(char.guid, ()) if row[1] + 2 * DAY > self.now]
        free = [key for key, _ in seen]
        for a, sold, units, price, left in rows:
            # A sold row is known by the minute in which its letter comes, give or take one.
            key = (a.id, sold, units, price, (self.now + left) // 60 if sold else 0)
            old = next((k for k in free if k[:4] == key[:4] and abs(k[4] - key[4]) <= 1), None)
            if old is not None:
                free.remove(old)
                continue
            seen.append((key, self.now))
            about = {"id": a.id, "sold": sold, "qty": units, "price": price, "left": left}
            self._record(char, "own", **about, **a.item.fields)
        char.pc.rows[char.guid] = seen

    def _pay(self, char: Char, money: int) -> None:
        char.gold -= money
        self._state(char, "gold", gold=char.gold)

    def buy(
        self,
        char: Char,
        item: Item,
        units: int,
        total: int,
        *,
        how: Literal["ok", "refused", "no answer", "lost answer"] = "ok",
        late_quote: bool = False,
        before: Item | None = None,
        meanwhile: Callable[[], object] = lambda: None,
    ) -> int | None:
        """Buys a commodity and returns the event, None when nothing was bought. `before`: a
        purchase that was begun and dropped. `meanwhile`: what happens before the answer comes."""
        rng = self.rng
        if before:
            self._record(char, "buy", item=before.id, qty=units + 1)
            self._record(char, "quote", unit=7, total=7 * (units + 1))
            self.go(1)
        quote = partial(self._record, char, "quote", unit=total // units, total=total)
        self._record(char, "buy", item=item.id, qty=units)
        if not late_quote:
            self.go(1)
            quote()
        self.go(rng.randint(0, 3))
        self._record(char, "buy_yes", item=item.id, qty=units)
        if late_quote:
            quote()
        meanwhile()
        self.go(rng.randint(1, 3))
        if how == "refused":
            self._record(char, "buy_no")
        if how in ("refused", "no answer"):
            return None
        if rng.random() < QUOTE_OFF:
            total += rng.randint(1, units)
        event = self._happened("buy", char, item, units, total=total, house=char.house)
        if how == "ok":
            self._record(char, "buy_ok", event)
        self._pay(char, total)
        whole = 16 * item.stack  # so much goes into one letter
        for done in range(0, units, whole):
            n = min(units - done, whole)
            bid = total * (done + n) // units - total * done // units
            late = 60 if rng.random() < LETTER_LATE else 0
            self._won(char, item, n, bid, char.house, event, late)
        return event

    def bid(self, char: Char, item: Item, price: int, *, answer: bool) -> None:
        """Buys an auction at its buyout. Without an answer nothing was bought."""
        auction = next(self._auction)
        self._record(char, "bid", id=auction, amount=price, buyout=price, **item.fields)
        self.go(1)
        if answer:
            event = self._happened("buy", char, item, 1, total=price, house=char.house)
            self._record(char, "bid_ok", event, id=auction)
            self._pay(char, price)
            self._won(char, item, 1, price, char.house, event)

    def bid_low(self, char: Char, item: Item, amount: int, *, wins: bool, hours: float) -> None:
        """Bids half of the buyout."""
        house = char.house
        about = {"id": next(self._auction), "amount": amount, "buyout": 2 * amount}
        self._record(char, "bid", **about, **item.fields)
        self._pay(char, amount)

        def end() -> None:
            if wins:
                event = self._happened("buy", char, item, 1, total=amount, house=house)
                self._won(char, item, 1, amount, house, event)
            else:
                self._mail(char, self.now, "outbid", item, house=house, gold=amount)

        self._at(self.now + int(hours * 3600), end)

    def _won(
        self, char: Char, item: Item, units: int, bid: int, house: int, event: int, late: int = 0
    ) -> None:
        came, goods = self.now + self.rng.random() + late, item.stacks(units)
        self._mail(
            char, came, "won", item, house=house, count=units, bid=bid, goods=goods, event=event
        )

    def post(
        self,
        char: Char,
        posts: Sequence[Post],
        *,
        asks: bool = False,
        missing: int = 0,
        hook: bool = True,
        blind: bool = False,
        mixed: bool = False,
        leaves: bool = False,
    ) -> None:
        """Posts one after the other. The answers come after the last one, `mixed` in any order.
        `asks`: the game asks first. `missing`: so many auctions are not made. Without `hook` the
        addon did not see the post; `blind`: it could not read the item. `leaves`: the window is
        closed before the last answer comes."""
        rng, house = self.rng, char.house
        answers = []
        for post in posts:
            item, units, unit, lasts = post
            assert char.bags[item] >= units
            char.bags[item] -= units
            one = units if item.commodity else 1  # in an auction
            minutes, times = HOURS[lasts] * 60, 5 if house == BLACKWATER else 1
            deposit = fees.deposit(item.sells, one, minutes, times)
            assert deposit is not None
            known = {} if blind else {**item.fields, "dep": deposit}
            if item.commodity:
                known |= {"com": 1, "dep": deposit}
            fields = {**known, "qty": units, "unit": unit, "dur": lasts}
            if hook:
                self._record(char, "post", **fields)
                if asks:
                    self._record(char, "post_ask")
                    self.go(rng.randint(2, 20))
                    self._record(char, "post_yes", **fields)
            answers += [(post, one, deposit)] * (units // one - missing)
        if mixed and len(answers) > 1:
            rng.shuffle(answers)
        for n, ((item, _, unit, lasts), one, deposit) in enumerate(answers, 1):
            if leaves and n == len(answers):
                self.close(char)
            self.go(1 if rng.random() < 0.7 else 0)
            named = rng.random() < NAMED
            a = Auction(
                id=next(self._auction),
                char=char,
                item=item,
                house=house,
                units=one,
                left=one,
                unit=unit,
                deposit=deposit,
                posted=self.now,
                end=self.now + HOURS[lasts] * 3600,
                unknown=not hook or (blind and not (item.commodity and named)),
            )
            self.auctions.append(a)
            char.gold -= deposit
            fields = {**item.fields, "unit": unit} if named else {}
            self._record(char, "post_ok", id=a.id, **fields)
            self._at(a.end, partial(self._expire, a))
            self._will_sell(a)
        if missing:
            self.go(1)
            self._record(char, "post_no")
            char.bags[posts[0].item] += missing
        self._bags(char)

    def _will_sell(self, a: Auction) -> None:
        rng, left = self.rng, a.left
        sales = []
        for _ in range(rng.randint(0, 3 if a.item.commodity else 1)):
            n = left if rng.random() < 0.4 else rng.randint(1, max(1, left))
            if n:
                sales.append((rng.randint(120, a.end - a.posted + 7200), n))
                left -= n
        for seconds, n in sales:
            self._at(self.now + seconds, partial(self._sell, a, n))

    def _notice(self, a: Auction, what: int) -> None:
        if self.online is a.char:
            self._record(a.char, "notice", what=what, id=a.id)
            self._record(a.char, "gone", id=a.id)

    def _sell(self, a: Auction, units: int) -> None:
        """Somebody buys. Of commodities at one price the newest go first (FACTS section 1)."""
        same = (a.char, a.item, a.unit, a.house)
        if a.item.commodity:
            up = (b for b in self.auctions if b.left and self.now < b.end)
            alike = (b for b in up if (b.char, b.item, b.unit, b.house) == same)
            a = max(alike, key=lambda b: b.id, default=a)
        rng, units = self.rng, min(units, a.left)
        if units <= 0 or self.now >= a.end:
            return
        a.left -= units
        deposit = core.share(a.deposit, a.units - a.left, a.units) - a.refunded
        a.refunded += deposit
        a.sold.append((units, units * a.unit, self.now + PAID))
        self._notice(a, 4)
        payment = Payment(*same, units, deposit, self.now)
        self.payments.append(payment)
        if not a.item.commodity:  # its letter is dated at the sale and comes when the money does
            self._at(self.now + PAID, partial(self._pay_out, [payment], self.now))
        if self.on_sale and self.online is a.char:
            self.on_sale(a, units, payment)

    def _pay_out(self, some: Sequence[Payment], ts: int) -> None:
        """One letter for sales of one price."""
        p = some[0]
        units, deposit = sum(x.units for x in some), sum(x.deposit for x in some)
        bid = units * p.unit
        cut = fees.cut(bid, 1500 if p.house == BLACKWATER else 500)
        fields: dict[str, Any] = {"house": p.house, "cut": cut}
        event = self._happened("sell", p.char, p.item, units, total=bid, **fields)
        self.events[event].ts = ts
        for payment in some:
            self.payments.remove(payment)
            payment.events.add(event)
        fields |= {"count": units, "bid": bid, "deposit": deposit, "event": event}
        self._mail(p.char, float(ts), "sold", p.item, gold=bid + deposit - cut, **fields)

    def _write_sales(self, char: Char) -> None:
        """What sold of goods that stack has no letter until the player opens the mailbox: then
        all that is paid out by now becomes one letter for each item and price."""
        paid: dict[tuple[Item, int, int], list[Payment]] = {}
        for p in self.payments:
            if p.char is char and p.item.commodity and p.sold + PAID <= self.now:
                paid.setdefault((p.item, p.unit, p.house), []).append(p)
        for some in paid.values():
            self._pay_out(some, self.now)

    def _return(self, a: Auction, what: str, cost: int = 0) -> None:
        units, a.left = a.left, 0
        if not units:
            return
        rng, lost = self.rng, a.deposit - a.refunded
        about: dict[str, Any] = {"total": lost + cost, "house": a.house, "unknown": a.unknown}
        event = self._happened("lost", a.char, a.item, units, **about)
        others = [item for item in ITEMS if item is not a.item]
        about = {"text_of": rng.choice(others) if rng.random() < WRONG_TEXT else None}
        about |= {"house": a.house, "goods": a.item.stacks(units), "event": event}
        self._mail(a.char, self.now + rng.random(), what, a.item, deposit=lost, **about)

    def _expire(self, a: Auction) -> None:
        if a.left:
            self._notice(a, 5)
        self._return(a, "expired")

    def _maintenance(self) -> None:
        """The weekly restart returns every auction."""
        for a in self.auctions:
            if a.end > self.now:
                self._return(a, "expired")

    def cancel(self, char: Char, a: Auction) -> None:
        if not a.left or a.end <= self.now + 2:
            return
        # Assumed (A29): it costs a share of the bid that somebody has made on a single piece.
        cost = 0 if a.item.commodity or a.id % 3 else a.unit // 20
        self._record(char, "cancel", id=a.id, cost=cost)
        self.go(1)
        if not a.left:  # sold in this second
            return
        self._pay(char, cost)
        self._return(a, "cancelled", cost)
        if char.letters[-1].came + LATENCY >= self.now + 1:  # the client hears of it a second later
            self.go(1)
        self._record(char, "notice", what=1, id=a.house)  # both name the house, not the auction
        self._record(char, "gone", id=a.house)

    # --- mailbox ---

    def _mail(self, char: Char, came: float, what: str, item: Item, **fields: Any) -> None:
        char.letters.append(Letter(next(self._number), came, what, item, **fields))

    def take(self, char: Char, keeps: Callable[[], bool] = lambda: False) -> list[Letter]:
        """Opens the mailbox and takes the letters out, one by one."""
        self._write_sales(char)
        there = (x for x in char.letters if not x.taken and x.came <= self.now)
        char.listed, char.listed_at, char.shown = {x.number for x in there}, self.now, set()
        out = []
        for x in self._look(char):
            if keeps():
                continue
            if self.rng.random() < 0.6:
                self.go(1)
            for item, units in x.goods:
                char.bags[item] += units
            char.gold += x.gold
            x.taken = True
            out.append(x)
            self._look(char)
        self._bags(char)
        return out

    def _look(self, char: Char) -> list[Letter]:
        """What the addon sees in the list that the client was sent: letters that are new to it,
        and those that are gone since the last look."""
        there = [x for x in char.letters if x.number in char.listed and not x.taken]
        # The server made the list within that second, and with it the letters of sales.
        real = char.listed_at + self.rng.random()
        known = char.pc.letters.setdefault(char.guid, {})
        for number in char.shown - {x.number for x in there}:
            if number in known:
                self._record(char, "taken", of=known.pop(number))
        for x in there:
            x.seen = True
            if x.what != "given" and x.number not in known:
                known[x.number] = self._letter(char, x, real).split("-", 1)[1]
        char.shown = {x.number for x in there}
        goods: Counter[Item] = Counter()
        for item, units in itertools.chain.from_iterable(x.goods for x in there):
            goods[item] += units
        rows = [[item.id, item.link, units] for item, units in goods.items()]
        self._state(char, "mail", rows=rows, gold=sum(x.gold for x in there), more=0)
        return there

    def _letter(self, char: Char, x: Letter, real: float) -> str:
        fields: dict[str, Any] = {"what": x.what, "name": x.item.name}
        if self.rng.random() < SENDER_KNOWN:
            fields["from"] = f"{SENDER[x.house]} Auction House"
        if x.text_of:
            fields |= {"what": "won", "name": x.text_of.name, "type": "buyer", "dep": 0, "cut": 0}
            fields |= {"count": 1 + x.number % 20, "bid": 10 + x.number * 37 % 9999}
        elif x.what in ("sold", "won"):
            fields |= {"type": "seller" if x.what == "sold" else "buyer", "buyout": x.count}
            fields |= {"count": x.count, "bid": x.bid, "dep": x.deposit, "cut": x.cut}
        goods = [[item.id, item.link, units, item.name] for item, units in x.goods]
        left = 30 if x.came == char.listed_at else round(30 - (real - x.came) / DAY, 5)
        fields |= {"gold": x.gold, "seen": char.listed_at, "left": left, "att": goods or None}
        return self._record(char, "letter", x.event, **fields)

    # --- goods without an auction ---

    def trade(self, char: Char, item: Item, units: int, total: int) -> int:
        """Buys from another player, face to face. The addon records nothing of it."""
        char.bags[item] += units
        char.gold -= total
        self._bags(char)
        return self._happened("buy", char, item, units, total=total, house=char.house)

    def gather(self, char: Char, item: Item, units: int) -> None:
        char.bags[item] += units
        self._bags(char)

    def use(self, char: Char, item: Item, units: int) -> None:
        char.bags[item] -= min(units, char.bags[item])
        self._bags(char)

    def give(self, char: Char, other: Char, item: Item, units: int) -> None:
        """By mail. The addon records no letter of a character."""
        char.bags[item] -= units
        self._mail(other, self.now + self.rng.random(), "given", item, goods=item.stacks(units))
        self._bags(char)

    def craft(
        self, char: Char, recipe: Recipe, times: int, *, gap: int, back: float = 0
    ) -> list[int]:
        """Crafts as often as the bags allow and returns the events. `back`: how often one unit of
        the first reagent comes back."""
        rng, out = self.rng, []
        product, makes = recipe.product, recipe.makes
        for _ in range(times):
            if any(char.bags[item] < units for item, units in recipe.need.items()):
                break
            if recipe not in char.recipes:
                char.recipes.add(recipe)
                need = [[item.id, units] for item, units in recipe.need.items()]
                ids = {"spell": recipe.spell, "ability": recipe.spell + 1000, "item": product.id}
                self._record(char, "recipe", **ids, makes=makes, need=need)
            self.go(gap)
            used, returned = dict(recipe.need), None
            if back and rng.random() < back:
                first = next(iter(used))
                used[first] -= 1
                returned = [[first.id, 1]]
            char.bags.subtract(used)
            char.bags[product] += makes
            by_sku = {item.sku: units for item, units in used.items()}
            event = self._happened("craft", char, product, makes, house=char.home, need=by_sku)
            out.append(event)
            made: list[dict[str, Any]] = []
            number = 0
            if rng.random() < MADE_SEEN or returned:
                number = next(self._number)
                made.append({"item": product.id, "link": product.link, "qty": makes})
                made[0]["back"] = returned
            if recipe not in char.rewarded:
                char.rewarded.add(recipe)
                made.append({"item": 424242, "link": "item:424242", "qty": 1, "extra": 1})
            before = self.made_first == 1 or (self.made_first == 2 and char.n % 2 == 1)
            if not before:
                self._record(char, "cast", event, spell=recipe.spell)
            for fields in made:
                self._record(char, "made", op=number, **fields)
            if before:
                self._record(char, "cast", event, spell=recipe.spell)
        self._bags(char)
        return out

    def merchant(self, char: Char, steps: Iterable[Step]) -> None:
        """A visit to a merchant. At its end the addon records one line for each item."""
        begin, after, held = self.now, char.n, Counter(char.bags)
        prices: dict[Item, int] = {}  # what one brought, of all that could be bought back
        lines: dict[Item, set[int]] = {}  # with their events
        rise = fall = 0

        def trade(kind: Kind, item: Item, units: int, total: int, of: int | None = None) -> int:
            char.bags[item] += -units if kind == "vendor_sell" else units
            char.gold += total if kind == "vendor_sell" else -total
            event = self._happened(kind, char, item, units, total=total, of=of)
            lines.setdefault(item, set()).add(event)
            return event

        for what, goods, n in steps:
            prices |= {item: money // units for item, units, money, _ in char.sold}
            self.go(self.rng.randint(1, 4))
            purse = char.gold
            if isinstance(goods, Recipe):
                self.craft(char, goods, n, gap=3)
            elif goods is None:
                if char.sold:
                    item, units, money, sale = char.sold.pop(n % len(char.sold))
                    trade("vendor_back", item, units, money, sale)
            elif what == "buy":
                trade("vendor_buy", goods, n, n * (goods.price or 0))
            elif what == "sell":
                n = min(n, char.bags[goods])
                if n and goods.sells:
                    sale = trade("vendor_sell", goods, n, n * goods.sells)
                    char.sold += [(goods, k, k * goods.sells, sale) for _, k in goods.stacks(n)]
                    del char.sold[:-KEPT]
            else:
                lines.setdefault(goods, set())
                char.bags[goods] += n if what == "find" else -min(n, char.bags[goods])
            rise += max(0, char.gold - purse)
            fall += max(0, purse - char.gold)
        prices |= {item: money // units for item, units, money, _ in char.sold}
        self.go(1)
        for event in itertools.chain(*lines.values()):  # a purchase counts at the beginning
            e = self.events[event]
            e.ts = begin if e.kind == "vendor_buy" else self.now
        self._bags(char)
        rows, told = [], []
        for item in ITEMS:
            units = char.bags[item] - held[item]
            if units or item in lines:
                offer = (item.price, 1) if item.price else (0, 0)
                rows.append([item.id, item.link, units, prices.get(item, 0), *offer])
                told.append(lines.get(item, set()))
        if rows:
            visit: dict[str, Any] = {"from": begin, "after": after, "npc": 5, "rows": rows}
            record = self._record(char, "shop", **visit, rise=rise, fall=fall)
            self.told |= {f"{record}-{n}": events for n, events in enumerate(told, 1)}

    # --- what is true now ---

    def units(self) -> Counter[int]:
        """What the user owns of every sku: in bags, letters and auctions."""
        out: Counter[int] = Counter()
        for char in self.chars:
            letters = (x.goods for x in char.letters if not x.taken)
            for item, units in itertools.chain(char.bags.items(), *letters):
                out[item.sku] += units
        for a in self.auctions:
            out[a.item.sku] += a.left
        return +out

    def shown(self) -> tuple[Counter[int], int, int | None]:
        """These units, the gold in purses and letters, and the deposits that are still out, as the
        addon can know them: goods are up until it sees the letter of their sale, and nothing tells
        of goods from an own character, or of a purchase without an answer, before their letter."""
        units, told = self.units(), set[int]().union(*self.told.values())
        gold = sum(char.gold for char in self.chars if char.session)
        out = sum(a.deposit for a in self.auctions)
        for p in self.payments:
            units[p.item.sku] += p.units
        for x in itertools.chain.from_iterable(char.letters for char in self.chars):
            if x.seen:
                gold += 0 if x.taken else x.gold
                out -= x.deposit
            elif x.what == "sold":
                units[x.item.sku] += x.count
            elif x.what not in ("expired", "cancelled") and x.event not in told:
                for item, n in x.goods:
                    units[item.sku] -= n
        # Which of two auctions of one price has sold, no letter tells.
        prices = {(a.char.guid, a.item, a.house, a.unit): a.end - a.posted for a in self.auctions}
        same = all(
            prices[a.char.guid, a.item, a.house, a.unit] == a.end - a.posted for a in self.auctions
        )
        return +units, gold, out if same else None


# --- the ledger of somebody who saw everything ---------------------------------------------

SIDE = {"lost": "deposit_lost", "craft": "craft_out", "vendor_buy": "buy"}  # else its own name
RANK = {"vendor_buy": 0, "craft": 2, "vendor_sell": 3}  # else 1: the order within a second


class _Row(NamedTuple):
    """A trade to be."""

    ts: int
    rank: int
    side: str
    home: int  # home house of the character
    house: int  # 0 at a merchant: where the units are, or where somebody needs them
    sku: int
    units: int
    total: int
    cut: int = 0
    craft: int | None = None
    to_house: int | None = None
    added: bool = False  # because units were missing


def ledger(
    events: Iterable[Event], left: Collection[int], one: Mapping[int, int], at: Mapping[int, int]
) -> list[core.Trade]:
    """The trades of all events but those in `left`, with the conventions of spec 13 (3.6 to 3.8).
    Events of one kind with the same number in `one` are one trade, and `at` can say when."""
    back: Counter[int] = Counter()
    groups: dict[tuple[Kind, int], list[Event]] = {}
    for e in events:
        if e.of is not None:
            back[e.of] += e.units
        elif e.id not in left:
            groups.setdefault((e.kind, one.get(e.id, -1 - e.id)), []).append(e)
    rows, offers = list[_Row](), list[_Row]()
    for number, ((kind, name), group) in enumerate(groups.items(), 1):
        first, last = group[0], group[-1]
        units, total = sum(e.units for e in group), sum(e.total for e in group)
        ts, rank = at.get(name, first.ts if kind == "buy" else last.ts), RANK.get(kind, 1)
        where = (first.home, first.house, first.sku)
        row = _Row(ts, rank, SIDE.get(kind, kind), *where, units, total)
        if kind == "craft":
            row = row._replace(craft=number)
            used = sum((Counter(e.need) for e in group), Counter[int]())
            rows += [row._replace(side="craft_in", sku=sku, units=n) for sku, n in used.items()]
            rows.append(row)
        elif kind == "vendor_buy":
            offers.append(row)
        elif kind == "vendor_sell":
            if n := units - back[first.id]:
                rows.append(row._replace(units=n, total=total // units * n))
        elif kind != "lost" or total:
            rows.append(row._replace(cut=sum(e.cut for e in group)))
    out = sorted(_filled(rows, offers), key=lambda row: (row.ts, not row.added))
    return [
        core.Trade(
            trade_id=i,
            ts=datetime.fromtimestamp(row.ts, UTC),
            house_id=row.house,
            sku_id=row.sku,
            side=row.side,
            qty=row.units,
            unit_price=core.share(row.total, 1, row.units),
            total=row.total,
            cut=row.cut,
            batch=row.craft,
            to_house=row.to_house,
        )
        for i, row in enumerate(out, 1)
    ]


def _filled(rows: Sequence[_Row], offers: Sequence[_Row]) -> list[_Row]:
    """Adds what the rows lack (3.8). `offers`: goods bought at a merchant. One that somebody needs
    becomes a trade, and then all is counted again from the beginning."""
    out: list[_Row] = []
    held: Counter[tuple[int, int]] = Counter()  # by house and sku
    for row in sorted(rows, key=lambda row: (row.ts, row.rank)):
        if row.side == "vendor_sell":  # only what the ledger holds: the rest was loot
            one, rest = row.total // row.units, row.units
            for house in (row.home, BLACKWATER):
                if n := min(rest, held[house, row.sku]):
                    out.append(row._replace(house=house, units=n, total=n * one))
                    held[house, row.sku] -= n
                    rest -= n
            continue
        here, takes = (row.house, row.sku), row.side in ("sell", "craft_in")
        lack = row.units - held[here] if takes else 0
        if lack > 0:
            other = row.home if row.house == BLACKWATER else BLACKWATER
            moved = min(lack, held[other, row.sku])
            new = row._replace(ts=row.ts - 1, total=0, cut=0, craft=None, added=True)
            if moved:
                out.append(new._replace(side="move", house=other, to_house=row.house, units=moved))
                held[other, row.sku] -= moved
            if unknown := lack - moved:
                for n, offer in enumerate(offers):
                    if (offer.home, offer.sku) == (row.home, row.sku) and offer.ts < row.ts:
                        bought = offer._replace(house=row.house)
                        return _filled([*rows, bought], [*offers[:n], *offers[n + 1 :]])
                price = BY_SKU[row.sku].price if row.side == "craft_in" else None
                side = "buy" if price else "adjust"
                out.append(new._replace(side=side, units=unknown, total=unknown * (price or 0)))
            held[here] += lack
        if takes:
            held[here] -= row.units
        elif row.side in ("buy", "craft_out"):
            held[here] += row.units
        out.append(row)
    return out
