"""A player with the real addon (spec 13 section 11).

`Trader` plays one script of actions twice: in the fake client, where the addon itself writes the
records, and by hand with `records.Play`, as the tests of the import write theirs. What really
happened is kept beside both, in `rows`, `stock`, `held` and `gold`. Nothing of `fah.addon` is
used for that: the truth must not come from the code that it checks.

An action begins at `now`, in seconds after `records.T0`, and moves `now` to its end. The server
answers within the second, so that both files name the same seconds.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from itertools import count
from typing import Any, NamedTuple

from tests.addon.game import CLIENT, Game
from tests.addon.records import (
    ALDA,
    BAG,
    BOLT,
    CATALOGUE,
    CLOTH,
    HOUR,
    ITEMS,
    LEATHER,
    NAMES,
    ORK,
    POTION,
    SCALE,
    SKUS,
    STEW,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    called,
    link,
    saved,
)

type Good = tuple[int, str]  # an item and its bonus id, "" without one
type Entry = tuple[str, int, int, int, int, int]  # side, house, sku, units, total, cut

# What a merchant pays for one. Deposits are made of it: each of these numbers can be divided by
# 20, so that the share of every unit is a whole number, however the game rounds.
WORTH = {CLOTH: 20, LEATHER: 80, BAG: 500, SCALE: 220, BOLT: 40, THREAD: 20, STEW: 60, POTION: 100}
WORTH |= {SWORD: 5_000, TUNIC: 1_200}
THREADS, THREAD_PRICE = 5, 50  # units in a pack of the merchant, and what it costs
STACK, PLACES_IN_LETTER = 20, 16  # units of a commodity in one place, and places
DAY = 24 * HOUR
RATE = {1: 5, 2: 20, 3: 60}  # percent of the worth, by the game's number of a duration
LASTS = {1: 2 * HOUR, 2: 8 * HOUR, 3: DAY}
CUT = {111: 5, 114: 5, 117: 15}  # percent
SENDER = {
    111: "Alliance Auction House",
    114: "Horde Auction House",
    117: "Blackwater Auction House",
}
INVOICES = {"won": "buyer", "sold": "seller", "pending": "seller_temp_invoice"}
# The auctioneer of a house and the map he stands on, with its parents.
PLACES = {
    111: (8670, [1453, 1415, 947, 946]),
    114: (99999, [1454, 1414, 947, 946]),
    117: (15677, [1434, 1415, 947, 946]),
}


class Recipe(NamedTuple):
    item: int
    makes: int  # at least
    need: tuple[tuple[int, int], ...]


SEW_BOLT, SEW_BAG, BREW = 901, 902, 903
RECIPES = {
    SEW_BOLT: Recipe(BOLT, 1, ((CLOTH, 2),)),
    SEW_BAG: Recipe(BAG, 1, ((BOLT, 3), (THREAD, 1))),
    BREW: Recipe(POTION, 1, ((STEW, 2),)),  # one to three of them
}


@dataclass(eq=False)
class Person:
    guid: str
    home: int
    gold: int = 10_000_000  # more than anybody spends
    bags: Counter[Good] = field(default_factory=Counter)
    bank: Counter[Good] = field(default_factory=Counter)
    letters: list[Letter] = field(default_factory=list)  # in the order of arrival
    buyback: list[tuple[Good, int]] = field(default_factory=list)  # with units, the newest last
    sold: list[Sold] = field(default_factory=list)  # sales that no letter tells of yet


@dataclass(eq=False)
class Sold:
    """Goods that stack: their letter is written when the owner opens the mailbox [A13]."""

    good: Good
    unit: int
    house: int
    parts: Sequence[tuple[Auction, int]]
    paid: int  # when the money is there


@dataclass(eq=False)
class Auction:
    id: int
    owner: Person
    good: Good
    house: int
    units: int
    unit: int  # price of one
    start: int | None  # its starting bid
    fee: int  # the deposit for one unit, 0: nobody has seen it
    end: int
    cost: int = 0  # what the game took for cancelling it
    sales: list[tuple[int, int, int]] = field(default_factory=list)  # units, total, letter's time

    def __post_init__(self) -> None:
        self.left = self.units  # that nobody has bought
        self.open = self.units  # of which no letter has told the player


@dataclass(eq=False)
class Letter:
    number: int  # in client/trader.lua
    came: int
    dated: int  # the time that it bears
    what: str
    good: Good
    units: int
    house: int
    gold: int
    stacks: list[int]  # units in each place
    invoice: dict[str, int]
    settles: Sequence[tuple[Auction, int]]  # with units
    gone: int | None  # when the game takes it back
    read: bool = False
    records: dict[str, str] = field(default_factory=dict)  # computer -> its record there

    def is_there(self, now: int) -> bool:
        """Whether a mailbox that is opened now shows it. The game deletes an empty letter."""
        return self.came <= now and bool(now < self.gone if self.gone else self.gold or self.stacks)


@dataclass(eq=False)
class Shopping:
    """A visit to the merchant."""

    begin: int
    after: int  # number of the last record before it
    before: Counter[Good]
    paid: dict[Good, int]  # what he pays for one, as far as the player can see it
    changed: dict[Good, None] = field(default_factory=dict)
    rise: int = 0
    fall: int = 0


class Trader:
    def __init__(self, *, made_first: bool = False, **mailbox: float) -> None:
        """`made_first`: the game tells of a product before it tells of the craft (check C11).
        `mailbox`: settings of the fake client; without them nothing there loads late, and every
        opening brings a new list."""
        self.now, self.made_first = 0, made_first
        self.who = Person(ALDA, 111)
        self.people = {ALDA: self.who}
        self.auctions: list[Auction] = []
        self.saves: list[tuple[int, str, bytes]] = []  # each saved file: when, which computer
        self.sessions: dict[str, list[Play]] = {}  # what was written by hand, by computer
        self.computer, self.online = "home", False
        self.house: int | None = None  # whose window is open
        self._shop: Shopping | None = None
        self._booked: list[Entry] = []
        # Units of thread that a visit to a merchant brought: by home house and by its beginning.
        self._thread: dict[int, Counter[int]] = {111: Counter(), 114: Counter()}
        self._ids = count(628_000_001)
        # The rows of the own auctions that the addon knows, each with the session it was seen in.
        self._listed: dict[tuple[str, str], dict[tuple[int, ...], int]] = {}
        self.game = Game("\n".join(self._setup(mailbox)))
        self._begin()

    def _setup(self, mailbox: dict[str, float]) -> Iterator[str]:
        exact = {"fastest": 0.05, "slowest": 0.05, "pause": 0}
        exact |= {"lateInvoice": 0, "lateSubject": 0, "lateGoods": 0}
        yield f"game.now = {T0} + 0.25"
        yield (CLIENT / "trader.lua").read_text()
        yield f"trader.enter({self._player()})"
        yield "game.item(2589, 'Linen Cloth', 13)"  # the addon asks for its deposit
        for item, name in (ITEMS | {TUNIC: "Tunic"}).items():
            yield f"game.item({item}, '{name}', {WORTH[item]})"
        for spell, recipe in RECIPES.items():
            slots = [[1, units, [item]] for item, units in recipe.need]
            shown = {"name": f"Recipe {spell}", "ability": spell + 1000, "item": recipe.item}
            yield f"game.recipes[{spell}] = {_lua(shown | {'makes': recipe.makes, 'slots': slots})}"
        yield f"game.merchant.goods = {{ {{ {THREAD}, {THREAD_PRICE}, {THREADS} }} }}"
        yield "game.maps[1454], game.maps[1414] = 1414, 947"
        for name, value in (mailbox or exact).items():
            yield f"mail.settings.{name} = {_lua(value)}"

    def _player(self) -> str:
        name, surname = NAMES[self.who.guid].split(" ")
        faction = "Horde" if self.who.guid == ORK else "Alliance"
        return ", ".join(map(_lua, (self.who.guid, name, surname, faction, self.who.gold)))

    # --- the two sets of files ---

    @property
    def files(self) -> list[bytes]:
        """The addon's file of each computer as it is now."""
        return [*{computer: file for _, computer, file in self.saves}.values()]

    def by_hand(self) -> list[bytes]:
        """The same files as somebody would write them for a test."""
        return [saved(*plays) for plays in self.sessions.values() if plays]

    # --- what is true ---

    @property
    def rows(self) -> list[Entry]:
        """What the ledger has to say. Of the thread that merchants sold it knows only what crafts
        needed: the oldest purchases, each of them whole."""
        rows = [*self._booked]
        for home, bought in self._thread.items():
            used = [n for side, *of, n, _, _ in rows if [side, *of] == ["craft_in", home, THREAD]]
            needed = sum(used)
            for units in bought.values():
                if needed > 0:
                    total = units * THREAD_PRICE // THREADS
                    rows.append(("buy", home, THREAD, units, total, 0))
                needed -= units
        return rows

    @property
    def stock(self) -> Counter[int]:
        """Units by sku that the ledger holds then."""
        out: Counter[int] = Counter()
        for side, _, sku, units, _, _ in self.rows:
            if side != "deposit_lost":
                out[sku] += units if side in ("buy", "craft_out") else -units
        return out

    @property
    def held(self) -> Counter[int]:
        """Units by sku that the user has. What a letter tells counts once the player has seen it,
        only a purchase was seen before."""
        out: Counter[Good] = Counter()
        for who in self.people.values():
            out += who.bags + who.bank
            for letter in who.letters:
                if letter.read or letter.what == "won":
                    out[letter.good] += sum(letter.stacks)
        for auction in self.auctions:
            out[auction.good] += auction.open
        return Counter({SKUS[good]: units for good, units in out.items() if units})

    @property
    def gold(self) -> int:
        """The purses, the money in the letters, and the deposits that are still out."""
        letters = [letter for who in self.people.values() for letter in who.letters]
        purses = sum(who.gold for who in self.people.values())
        inside = sum(letter.gold for letter in letters if letter.read)
        return purses + inside + sum(auction.fee * auction.open for auction in self.auctions)

    def _book(self, side: str, good: Good, units: int, total: int, cut: int, house: int) -> None:
        self._booked.append((side, house, SKUS[good], units, total, cut))

    # --- both sides ---

    def _do(self, name: str, *values: Any, click: bool = False) -> Any:
        """Calls a function in the fake client."""
        call = f"{name}({', '.join(map(_lua, values))})"
        return self.game.do(f"game.click(function() {call} end)" if click else f"return {call}")

    def _pass(self, seconds: int) -> None:
        """Time goes by within an action."""
        self.now += seconds
        self._do("game.runTo", T0 + self.now + 0.25)

    def wait(self, seconds: int) -> None:
        """Time goes by between two actions, and auctions end."""
        stop = self.now + seconds
        while ending := [a for a in self.auctions if a.left and a.end <= stop]:
            auction = min(ending, key=lambda a: (a.end, a.id))
            self._pass(max(auction.end - self.now, 0))
            self._tell(5, auction)
            self._return(auction, "expired")
        self._pass(max(stop - self.now, 0))

    def _pay(self, copper: int) -> None:
        """Gold comes in or, with a negative number, leaves the purse."""
        self._purse(copper)
        self._do("game.setGold", self.who.gold)
        if self.house:
            self.play.add(self.now, "gold", gold=self.who.gold)

    def _purse(self, copper: int) -> None:
        self.who.gold += copper
        if self._shop:
            self._shop.rise += max(copper, 0)
            self._shop.fall -= min(copper, 0)

    def find(self, good: Good, units: int) -> None:
        """Goods come from somewhere that the addon does not record."""
        self._carry(good, units)

    def _carry(self, good: Good, units: int) -> None:
        """Goods come into the bags or, with a negative number, leave them."""
        self._do("trader.carry", 1, good[0], units, _bonus(good))
        self._count(good, units)

    def _count(self, good: Good, units: int) -> None:
        self.who.bags[good] += units
        if self._shop and self.who.bags[good] != self._shop.before[good]:
            self._shop.changed[good] = None

    def _enter(self, how: str, *window: str) -> None:
        """Opens a window. That of a merchant closes only then, when the player is still there."""
        self._do(how, *window)
        if self._shop:
            self._do("game.close", "merchant")
            self._note_visit()

    # --- sessions ---

    def _begin(self) -> None:
        before = self.sessions.setdefault(self.computer, [])
        db = self.game.db[b"db"].decode()
        start = max(self.now, before[-1].number - T0 + 1 if before else 0)
        prev = before[-1] if before else None
        header = {"build": "1.60.1.71619", "addon": self.game.version}
        self.play = Play(start, self.who.guid, db, prev, **header)
        self._recipes: set[int] = set()  # those of which this session has a record
        self._saw_bank = self._saw_letters = False
        self.online = True
        self._pass(3)

    def _leave_world(self) -> None:
        """Every visit ends."""
        if self.house:
            self.play.close(self.now)
            self.house = None
        if self._shop:
            self._note_visit()

    def _end(self, how: str) -> None:
        self._leave_world()
        self._write_states()
        self.play.add(self.now, "end")
        self.sessions[self.computer].append(self.play)
        self._do(f"game.{how}")
        self.saves.append((self.now, self.computer, self.game.saved))

    def reload(self) -> None:
        self._end("reload")
        self._begin()

    def logout(self) -> None:
        self._end("logout")
        self.online, self.who.buyback = False, []

    def crash(self) -> None:
        """The client dies: what it recorded since the last login or /reload is lost."""
        self._do("game.crash")
        lost, self.house, self._shop, self.online = self.play.number, None, None, False
        for letter in self.who.letters:
            if f"-{lost}-" in letter.records.get(self.computer, ""):
                del letter.records[self.computer]
        listed = self._listed.get((self.computer, self.who.guid), {})
        for row in [row for row, session in listed.items() if session == lost]:
            del listed[row]
        self.who.buyback = []

    def login(self, guid: str = ALDA, computer: str = "home") -> None:
        self.who = self.people.setdefault(guid, Person(guid, 114 if guid == ORK else 111))
        self.computer = computer
        old = next((file for _, name, file in reversed(self.saves) if name == computer), b"")
        self.game.do(f"trader.enter({self._player()})")
        self.game.do("game.saved = options.saved", saved=old)
        self._do("game.start")
        self._begin()

    def travel(self) -> None:
        """Through a portal."""
        self._leave_world()
        self._do("game.travel", 5)
        self._pass(5)

    def _write_states(self) -> None:
        """What the character holds, as `Play.look` writes it, but with the variants of goods."""

        def rows(goods: Counter[Good]) -> list[list[Any]]:
            return [[item, link(item, bonus), n] for (item, bonus), n in goods.items() if n]

        state = self.play.state
        state["gold"] = {"t": T0 + self.now, "gold": self.who.gold}
        state["bags"] = {"t": T0 + self.now, "rows": rows(self.who.bags)}
        if self._saw_bank:
            state["bank"] = {"t": T0 + self.now, "rows": rows(self.who.bank)}
        if self._saw_letters:
            inside: Counter[Good] = Counter()
            for letter in self.who.letters:
                inside[letter.good] += sum(letter.stacks) if letter.read else 0
            gold = sum(letter.gold for letter in self.who.letters if letter.read)
            state["mail"] = {"t": T0 + self.now, "rows": rows(inside), "gold": gold, "more": 0}

    # --- the auction house ---

    def open(self, house: int | None = None, *, late: bool = False) -> None:
        """Two seconds later the addon asks for the list of the own auctions. `late`: the client
        has not loaded the map yet, so the addon looks at it again."""
        self.house = house or self.who.home
        npc, maps = PLACES[self.house]
        guid = _lua(f"Creature-0-4711-0-1-{npc}-000012AB")
        self.game.do(f"game.map, game.npc.guid = {'nil' if late else maps[0]}, {guid}")
        self._enter("game.open", "auction")
        self.game.do(f"game.map = {maps[0]}")
        for shown in (None, maps) if late else (maps,):
            self.play.open(self.now, npc=npc, maps=shown)
        self._pass(2)
        self._list()
        self._pass(1)

    def close(self) -> None:
        self._do("game.close", "auction")
        self.play.close(self.now)
        self.house = None

    def look_at_own(self) -> None:
        """The player opens the tab with their own auctions."""
        self._list()
        self._do("game.fire", "OWNED_AUCTIONS_UPDATED")

    def _list(self) -> None:
        """The rows of the own auctions. The addon writes each of them once."""
        known = self._listed.setdefault((self.computer, self.who.guid), {})
        rows = []
        for a in self.auctions:
            if a.owner is not self.who or a.house != self.house:
                continue
            runs = a.left and a.end > self.now  # it can have ended within an action
            parts = [(a.left, a.unit, a.end, 0)] if runs else []
            parts += [(*sale, 1) for sale in a.sales if sale[2] > self.now]
            for units, price, end, sold in parts:
                bid, left = None if sold else a.start, end - self.now
                row = {"auctionID": a.id, "itemKey": {"itemID": a.good[0]}, "quantity": units}
                row |= {"buyoutAmount": price, "bidAmount": bid, "status": sold}
                rows.append(row | {"timeLeftSeconds": left, "itemLink": self._shown(a.good)})
                if (a.id, units, price, end) not in known:
                    known[a.id, units, price, end] = self.play.number
                    more: dict[str, Any] = {"bonus": a.good[1], "sold": sold, "bid": bid}
                    self.play.own(self.now, a.id, units, price, left, a.good[0], **more)
        self.game.do(f"game.auction.own = {_lua(rows)}")

    def _describe(self, number: int, good: Good, unit: int) -> None:
        """What the client can tell of an auction."""
        info = {"itemKey": {"itemID": good[0]}, "itemLink": self._shown(good), "buyoutAmount": unit}
        self.game.do(f"game.auction.info[{number}] = {_lua(info)}")

    def _shown(self, good: Good) -> str:
        """The link by which the client shows goods."""
        suffix = called(*good).removeprefix("Tunic") if good[1] else ""
        text: bytes = self._do("game.link", good[0], _bonus(good), suffix)
        return text.decode()

    def buy(self, item: int, units: int, *totals: int, answer: str = "yes") -> None:
        """A purchase of a commodity. `totals`: the prices that the game names one after the other;
        the last one is paid. `answer`: "no", "late" (the player closes the window before it
        comes) or "none" (the addon sees none, but the units were bought)."""
        house, total, t, play = self.house, totals[-1], self.now, self.play
        assert house is not None
        self._do("C_AuctionHouse.StartCommoditiesPurchase", item, units, click=True)
        for price in totals:
            self._do("game.fire", "COMMODITY_PRICE_UPDATED", price // units, price)
        self._pass(1)
        self._do("C_AuctionHouse.ConfirmCommoditiesPurchase", item, units)
        if len(totals) == 1 and answer == "yes":
            play.buy(t, units, total, item)
        else:
            play.add(t, "buy", item=item, qty=units)
            for price in totals:
                play.add(t, "quote", unit=price // units, total=price)
            play.add(t + 1, "buy_yes", item=item, qty=units)
            if answer == "late":
                self.close()
            if answer != "none":
                play.add(t + 2, "buy_no" if answer == "no" else "buy_ok")
        self._pass(1)
        if answer == "no":
            self._do("game.fire", "COMMODITY_PURCHASE_FAILED")
            return
        if answer != "none":
            self._do("game.fire", "COMMODITY_PURCHASE_SUCCEEDED")
            self._do("game.fire", "AUCTION_HOUSE_PURCHASE_COMPLETED", 0)
        self._pay(-total)
        self._won((item, ""), units, total, house)

    def buy_at_once(self, *orders: tuple[int, int, int]) -> None:
        """Purchases (item, units, total) that are all confirmed before the first answer comes."""
        assert self.house is not None
        for item, units, total in orders:
            self.play.add(self.now, "buy", item=item, qty=units)
            self.play.add(self.now, "quote", unit=total // units, total=total)
            self._do("C_AuctionHouse.StartCommoditiesPurchase", item, units, click=True)
            self._do("game.fire", "COMMODITY_PRICE_UPDATED", total // units, total)
            self._pass(1)
            self.play.add(self.now, "buy_yes", item=item, qty=units)
            self._do("C_AuctionHouse.ConfirmCommoditiesPurchase", item, units)
        for item, units, total in orders:
            self._pass(1)
            self.play.add(self.now, "buy_ok")
            self._do("game.fire", "COMMODITY_PURCHASE_SUCCEEDED")
            self._pay(-total)
            self._won((item, ""), units, total, self.house)

    def _won(self, good: Good, units: int, total: int, house: int) -> None:
        """The letters of a purchase: more than one when there are too many stacks for it."""
        self._book("buy", good, units, total, 0, house)
        done = paid = 0
        while done < units:
            n = min(units - done, PLACES_IN_LETTER * STACK)
            price = total * (done + n) // units - paid
            invoice = {"bid": price, "buyout": n if good[0] in CATALOGUE.commodities else price}
            self._send(self.who, "won", good, n, house, invoice=invoice)
            done, paid = done + n, paid + price

    def bid(
        self,
        good: Good,
        amount: int,
        buyout: int,
        *,
        back: str = "",
        known: bool = True,
        answered: bool = False,
    ) -> None:
        """A bid on goods that do not stack. At the buyout it buys. An hour after a lower one the
        player wins, or gets the gold `back`: "outbid" or, by a seller who gives up, "cancelled".
        `known`: the client can tell what the auction is. `answered`: the game confirms a lower one
        too. Whether it ever does nobody knows [A4]."""
        number, house, play = next(self._ids), self.house, self.play
        assert house is not None
        about: dict[str, Any] = {"id": number, "amount": amount}
        if known:
            self._describe(number, good, buyout)
            about |= {"buyout": buyout, **_named(good)}
        self._do("C_AuctionHouse.PlaceBid", number, amount, click=True)
        if amount < buyout:
            play.add(self.now, "bid", **about)
            self._pass(1)
            if answered:
                self._do("game.fire", "AUCTION_HOUSE_PURCHASE_COMPLETED", number)
                play.add(self.now, "bid_ok", id=number)
            self._pay(-amount)
            if back:
                self._send(self.who, back, good, 0, house, gold=amount, later=HOUR)
            else:
                self._book("buy", good, 1, amount, 0, house)
                invoice = {"bid": amount, "buyout": buyout}
                self._send(self.who, "won", good, 1, house, invoice=invoice, later=HOUR)
            return
        if known:
            play.bid(self.now, number, amount, buyout, good[0], bonus=good[1])
        else:
            play.add(self.now, "bid", **about)
            play.add(self.now + 1, "bid_ok", id=number)
        self._pass(1)
        self._do("game.fire", "AUCTION_HOUSE_PURCHASE_COMPLETED", number)
        self._pay(-amount)
        self._won(good, 1, amount, house)

    def post(self, good: Good, units: int, unit: int, **how: Any) -> list[Auction]:
        """One offer. `how`: as `posts` takes it."""
        return self.posts((good, units, unit), **how)[0]

    def posts(
        self,
        *offers: tuple[Good, int, int],
        lasts: int = 3,
        start: int | None = None,
        made: int | None = None,
        known: bool = True,
        asked: bool = False,
        leaves: bool = False,
    ) -> list[list[Auction]]:
        """Puts goods up, one offer (goods, units, price of one) right after the other; the answers
        come a second after the last click. `start`: the starting bid, not for commodities. `made`:
        the game makes so many auctions of the last offer and refuses the others. `known`: the
        client can tell what a new auction is. `asked`: the game asks whether the player means it.
        `leaves`: the player closes the window with the last click."""
        house, play, clicks = self.house, self.play, []
        assert house is not None
        plain = len(offers) == 1 and not asked and not leaves  # one call of `Play` writes it all
        for good, units, unit in offers:
            com = good[0] in CATALOGUE.commodities
            size, least = (units, None) if com else (1, start)
            fee = WORTH[good[0]] * RATE[lasts] // 100
            fields: dict[str, Any] = {"bonus": good[1], "dur": lasts, "dep": size * fee}
            fields["bid"] = least
            slot = self._do("trader.part", good[0], units, _bonus(good))
            self._count(good, -units)
            clicks.append((slot, size, fee, fields))
            kind, prices = ("Commodity", (unit,)) if com else ("Item", (start, unit))
            values = ({"bagID": 2, "slotIndex": slot}, lasts, units, *prices)
            self._do(f"C_AuctionHouse.Post{kind}", *values, click=True)
            if not plain:
                play.post(self.now, units, unit, good[0], **fields)
            if asked:
                self._do("game.fire", "AUCTION_HOUSE_POST_WARNING", 1, 0)
                play.add(self.now, "post_ask")
                self._pass(2)
                self._do(f"C_AuctionHouse.ConfirmPost{kind}", *values, click=True)
                play.post(self.now, units, unit, good[0], kind="post_yes", **fields)
        if leaves:
            self.close()
        self._pass(1)
        out = []
        for offer, (slot, size, fee, fields) in zip(offers, clicks, strict=True):
            good, units, unit = offer
            refused = 0 if made is None or offer is not offers[-1] else units // size - made
            end = self.now + LASTS[lasts]
            about = (self.who, good, house, size, unit, fields["bid"], fee, end)
            new = [Auction(next(self._ids), *about) for _ in range(units // size - refused)]
            ids = [a.id for a in new]
            if plain:
                play.post(self.now - 1, units, unit, good[0], ids, named=known, **fields)
            else:
                named = {**_named(good), "unit": unit} if known else {}
                for number in ids:
                    play.add(self.now, "post_ok", id=number, **named)
            for number in ids:
                if known:
                    self._describe(number, good, unit)
                self._do("game.fire", "AUCTION_HOUSE_AUCTION_CREATED", number)
            if refused:
                play.add(self.now, "post_no")
                self._do("game.fire", "AUCTION_MULTISELL_FAILURE")
                self.who.bags[good] += refused * size
            if new:
                self._do("trader.spend", slot, len(new) * size)
                self._pay(-len(new) * size * fee)
            self.auctions += new
            out.append(new)
        self._do("trader.join")
        return out

    def cancel(self, auction: Auction, cost: int = 0) -> None:
        """`cost`: what the game takes for it when somebody has bid."""
        auction.cost = cost
        self.game.do(f"game.auction.cancelCost[{auction.id}] = {cost}")
        self._do("C_AuctionHouse.CancelAuction", auction.id, click=True)
        self.play.add(self.now, "cancel", id=auction.id, cost=cost)
        self._pass(1)
        if cost:
            self._pay(-cost)
        self._tell(1, auction, auction.house)  # the answer names the house instead [A7]
        self._return(auction, "cancelled")

    def sell(self, *parts: tuple[Auction, int], price: int | None = None) -> None:
        """Somebody buys units of own auctions of one price, or wins them for `price` each. The
        money takes an hour. For goods that do not stack a letter says so at once [A11], and that
        with the money has the time of the sale; for the others see `_write_sales`."""
        first = parts[0][0]
        unit = price or first.unit
        for auction, n in parts:
            auction.left -= n
            assert auction.left >= 0
            self._tell(4, auction)
            auction.sales.append((n, n * unit, self.now + HOUR))
        if first.good[0] in CATALOGUE.commodities:
            sold = Sold(first.good, unit, first.house, parts, self.now + HOUR)
            first.owner.sold.append(sold)
        else:
            now, about = self.now, (first.good, unit, parts)
            self._send_sale(first.owner, "pending", *about, gone=now + HOUR)
            self._send_sale(first.owner, "sold", *about, later=HOUR, dated=now)

    def _write_sales(self) -> None:
        """The player is about to open the mailbox: one letter for all that is paid out by now of
        one item and price [A14]."""
        paid = [x for x in self.who.sold if x.paid <= self.now]
        self.who.sold = [x for x in self.who.sold if x.paid > self.now]
        groups: dict[tuple[Good, int, int], list[tuple[Auction, int]]] = {}
        for x in paid:
            groups.setdefault((x.good, x.unit, x.house), []).extend(x.parts)
        for (good, unit, _), parts in groups.items():
            self._send_sale(self.who, "sold", good, unit, parts, dated=self.now)
        if paid:
            self._pass(1)

    def _send_sale(
        self,
        owner: Person,
        what: str,
        good: Good,
        unit: int,
        parts: Sequence[tuple[Auction, int]],
        **when: Any,
    ) -> None:
        first, units = parts[0][0], sum(n for _, n in parts)
        total, deposit = units * unit, sum(n * auction.fee for auction, n in parts)
        cut = total * CUT[first.house] // 100
        com = good[0] in CATALOGUE.commodities
        invoice = {"bid": total, "buyout": units if com else units * first.unit}
        invoice |= {"dep": deposit, "cut": cut}
        more: dict[str, Any] = {"invoice": invoice}
        if what == "sold":
            more |= {"gold": total + deposit - cut, "settles": parts}
        self._send(owner, what, good, units, first.house, **more, **when)

    def _tell(self, what: int, auction: Auction, number: int | None = None) -> None:
        """The game tells the owner that an auction was cancelled (1), sold (4) or ended (5)."""
        if self.online and auction.owner is self.who:
            show, number = "AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", number or auction.id
            self._do("game.fire", show, what, "Fremder Spieler", number)
            self._do("game.fire", "AUCTION_CANCELED", number)
            self.play.add(self.now, "notice", what=what, id=number)
            self.play.add(self.now, "gone", id=number)

    def _return(self, auction: Auction, what: str) -> None:
        """The letters with what nobody bought. The deposit for it is lost."""
        while auction.left:
            n = min(auction.left, PLACES_IN_LETTER * STACK)
            auction.left -= n
            settles = [(auction, n)]
            self._send(auction.owner, what, auction.good, n, auction.house, settles=settles)

    # --- letters ---

    def _send(
        self,
        owner: Person,
        what: str,
        good: Good,
        units: int,
        house: int,
        *,
        invoice: dict[str, int] | None = None,
        gold: int = 0,
        settles: Sequence[tuple[Auction, int]] = (),
        later: int = 0,
        dated: int | None = None,
        gone: int | None = None,
    ) -> Letter:
        """A letter comes. No two of a character bear the same second: nobody can say in which
        order the addon writes such letters."""
        came, used = self.now + later, {letter.dated for letter in owner.letters}
        while dated is None and came in used:
            came += 1
        while dated in used:
            dated -= 1
        size = STACK if good[0] in CATALOGUE.commodities else 1
        inside = 0 if what in ("sold", "pending", "outbid") else units
        stacks = [min(size, inside - i) for i in range(0, inside, size)]
        text: dict[str, Any] = {"what": what, "item": good[0], "bonus": _bonus(good), "gold": gold}
        text |= {"goods": [[good[0], n, _bonus(good)] for n in stacks], "sender": SENDER[house]}
        invoice = {"dep": 0, "cut": 0} | invoice if invoice else {}
        if invoice:
            text |= invoice | {"type": INVOICES[what]}
        if units:
            text["count"] = units
        if dated is not None:
            text["dated"] = T0 + dated + 0.25
        end = gone and T0 + gone + 0.25
        number = self._do("trader.send", owner.guid, text, T0 + came + 0.25, end)
        about = (what, good, units, house, gold, stacks, invoice, settles, gone)
        letter = Letter(number, came, came if dated is None else dated, *about)
        owner.letters.append(letter)
        owner.letters.sort(key=lambda letter: letter.came)
        return letter

    def mail(self, take: int | None = None) -> None:
        """Opens the mailbox, takes so many letters, all of them without `take`, the newest first,
        and closes it."""
        self._write_sales()
        self._enter("mail.open")
        self._saw_letters = True
        shown = [x for x in self.who.letters if x.is_there(self.now)]
        for letter in sorted(shown, key=lambda letter: letter.dated):  # as the addon does
            if self.computer not in letter.records:
                letter.records[self.computer] = self._write(letter)
            self._read(letter)
        self._pass(1)
        for letter in [x for x in reversed(shown) if not x.gone][:take]:
            for _ in range(bool(letter.gold) + len(letter.stacks)):  # a click for each
                self._do("trader.take", letter.number)
                self._pass(1)
                self._empty(letter)
            self.play.taken(self.now - 1, letter.records.pop(self.computer))
        self._do("mail.close")
        self._pass(1)

    def open_all(self, seconds: int) -> None:
        """The same with an addon that takes all letters as fast as the server lets it. What the
        client has shown and what was taken is up to the fake client, so from here on the files
        written by hand tell nothing."""
        self._write_sales()
        self._enter("mail.open")
        self._do("mail.openAll", 0.35, T0 + self.now + seconds, 0)
        self._pass(seconds)
        self._do("mail.close")
        self._pass(2)
        for letter in self.who.letters:
            if letter.came <= self.now and self._do("trader.inside", letter.number)[2]:
                self._read(letter)
            self._empty(letter)

    def _read(self, letter: Letter) -> None:
        """The player has seen it, so from now on the ledger can know."""
        if letter.read:
            return
        letter.read = True
        if letter.what == "sold":
            total, cut = letter.invoice["bid"], letter.invoice["cut"]
            self._book("sell", letter.good, letter.units, total, cut, letter.house)
        for auction, units in letter.settles:
            auction.open -= units
            if letter.what != "sold" and auction.fee:
                lost = units * auction.fee + auction.cost
                self._book("deposit_lost", letter.good, units, lost, 0, letter.house)

    def _empty(self, letter: Letter) -> None:
        """What was taken from a letter comes into the purse and into the bags."""
        gold, stacks, _ = self._do("trader.inside", letter.number)
        if letter.gold > gold:
            self._pay(letter.gold - gold)
            letter.gold = gold
        while len(letter.stacks) > stacks:
            self._carry(letter.good, letter.stacks.pop())

    def _write(self, letter: Letter) -> str:
        """The record of a letter, by hand."""
        play, t, came, units = self.play, self.now, letter.dated, letter.units
        item, bonus = letter.good
        goods = [(item, n) for n in letter.stacks]
        fields: dict[str, Any] = {"from": SENDER[letter.house], "bonus": bonus}
        if letter.invoice:
            fields |= letter.invoice
            total, cut = fields.pop("bid"), fields.pop("cut")
            if letter.what == "won":
                return play.won(t, came, units, total, item, cut=cut, goods=goods, **fields)
            if letter.what == "pending":
                fields |= {"what": None, "type": INVOICES["pending"]}
            return play.sold(t, came, units, total, cut, item, gold=letter.gold, **fields)
        many = units if units > 1 else None  # the subject names one unit only by the item
        if len(goods) == 1:
            return play.back(t, came, units, item, letter.what, count=many, **fields)
        fields |= {"what": letter.what, "name": called(item, bonus), "gold": letter.gold}
        return play.letter(t, came, goods=goods, count=many, **fields)

    # --- crafts, merchant and bank ---

    def craft(self, spell: int, *made: int, back: Sequence[tuple[int, int]] = ()) -> None:
        """Crafts one after the other. `made`: how many units come out of each, 0 when it is
        broken off. `back`: reagents that the last one leaves over."""
        recipe = RECIPES[spell]
        for i, units in enumerate(made, 1):
            self._do("game.fire", "TRADE_SKILL_CRAFT_BEGIN", spell)
            if spell not in self._recipes:
                self._recipes.add(spell)
                self.play.recipe(self.now, spell, recipe.item, recipe.makes, recipe.need)
            self._pass(3)
            if not units:
                continue
            left = back if i == len(made) else ()
            guid = f"Cast-3-4711-0-1-{spell}"
            cast = ("game.fire", "UNIT_SPELLCAST_SUCCEEDED", "player", guid, spell, 1)
            result = ("game.made", recipe.item, units, [list(row) for row in left])
            for event in (result, cast) if self.made_first else (cast, result):
                self._do(*event)
            self.play.cast(self.now, spell, units, recipe.item, left, first=self.made_first)
            used = Counter(dict(recipe.need)) - Counter(dict(left))
            for item, n in used.items():
                self._carry((item, ""), -n)
                self._book("craft_in", (item, ""), n, 0, 0, self.who.home)
            self._carry((recipe.item, ""), units)
            self._book("craft_out", (recipe.item, ""), units, 0, 0, self.who.home)

    def shop(self) -> None:
        """Opens the window of a merchant. The buyback list still shows what was sold before."""
        paid = {good: WORTH[good[0]] for good, _ in self.who.buyback}
        self._shop = Shopping(self.now, self.play.n, self.who.bags.copy(), paid)
        self._do("game.open", "merchant")

    def sell_to_merchant(self, good: Good, units: int) -> None:
        price = units * WORTH[good[0]]
        slot = self._do("trader.part", good[0], units, _bonus(good))
        self._trade(good, -units, price, "game.sell", slot)
        self._book("vendor_sell", good, units, price, 0, self.who.home)
        self.who.buyback = [*self.who.buyback, (good, units)][-12:]

    def buy_back(self) -> None:
        """The goods that were sold last."""
        good, units = self.who.buyback.pop()
        price = units * WORTH[good[0]]
        self._trade(good, units, -price, "game.buyBack", 1)
        self._book("vendor_sell", good, -units, -price, 0, self.who.home)

    def buy_thread(self, packs: int) -> None:
        units, price = packs * THREADS, packs * THREAD_PRICE
        visit = self._trade((THREAD, ""), units, -price, "game.restock", 1, 1, packs)
        self._thread[self.who.home][visit.begin] += units

    def _trade(self, good: Good, units: int, copper: int, how: str, *where: int) -> Shopping:
        """A click at the merchant. The fake client changes bags and gold by itself."""
        self._do(how, 2, *where)
        self._pass(1)
        self._do("trader.join")
        self._count(good, units)
        self._purse(copper)
        assert self._shop is not None
        if units < 0:
            self._shop.paid[good] = WORTH[good[0]]
        return self._shop

    def repair(self, copper: int) -> None:
        self._pay(-copper)

    def leave_shop(self) -> None:
        self._do("game.close", "merchant")
        self._pass(1)
        self._note_visit()

    def _note_visit(self) -> None:
        """The record of the visit, by hand."""
        visit, self._shop = self._shop, None
        assert visit is not None
        rows = []
        for good in visit.changed:
            price, pack = (THREAD_PRICE, THREADS) if good[0] == THREAD else (0, 0)
            units = self.who.bags[good] - visit.before[good]
            rows.append((good[0], units, visit.paid.get(good, 0), price, pack))
        if rows:
            gold = {"rise": visit.rise, "fall": visit.fall}
            long = self.now - visit.begin
            self.play.shop(self.now, *rows, long=long, after=visit.after, **gold)

    def bank(self, good: Good, units: int) -> None:
        """Puts goods into the bank or, with a negative number, takes them out."""
        self._enter("game.open", "bank")
        self._pass(2)
        self._carry(good, -units)
        self._do("trader.carry", 6, good[0], units, _bonus(good))
        self.who.bank[good] += units
        self._saw_bank = True
        self._do("game.close", "bank")
        self._pass(1)


def _bonus(good: Good) -> int | None:
    return int(good[1]) if good[1] else None


def _named(good: Good) -> dict[str, Any]:
    return {"item": good[0], "link": link(*good), "name": called(*good)}


def _lua(value: Any) -> str:
    """A value as Lua code."""
    if isinstance(value, dict):
        return f"{{ {', '.join(f'{name} = {_lua(v)}' for name, v in value.items())} }}"
    if isinstance(value, (list, tuple)):
        return f"{{ {', '.join(map(_lua, value))} }}"
    if value is None:
        return "nil"
    return json.dumps(value)
