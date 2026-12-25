"""The types that the modules of the import share (spec 13).

`store` reads a `Source`, `interpret` makes an `Interpretation` of it, `booking` turns that
and the user's `Request` into a `LedgerChange`, and `store` writes it. Between these two ends
nothing touches the database. Times are Unix seconds, as the addon writes them; only trades of
the ledger and links have a `datetime`. Money is integer copper.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property, lru_cache
from typing import Any, Literal

from fah.addon.chunks import Part
from fah.ledger.core import LedgerError, Trade, replay
from fah.pipeline.normalize import SchemaDriftError, bonus_key

DAY = 86_400
INT, BIGINT = 2**31 - 1, 2**63 - 1  # what the columns of the ledger hold
ALLIANCE, HORDE, BLACKWATER = 111, 114, 117  # houses
HOME = {"Alliance": ALLIANCE, "Horde": HORDE}  # faction, as the game names it -> home house
PREVIEW = 3524  # a bonus id that marks the link and says nothing about the goods [A17]

# The kinds of record that carry a decision (spec 13 section 4). One posting serves several
# sales, so `post`, `own` and the others never do.
DECIDING = frozenset({"buy_ok", "bid_ok", "letter", "cast", "shop"})

GUESS = "addon-fill"  # `source` of a trade that every booking makes again (3.8)
LAG = 600  # seconds between a character's newest record and a look at what it holds

Decision = Literal["booked", "left"]
# What became of the thing a few records stand for. `deleted`: it was booked, and the user has
# deleted its trade since.
State = Literal["open", "booked", "left", "deleted"]
Kind = Literal["purchase", "sale", "craft", "merchant", "lost", "correction"]
HandAnswer = Literal["take", "mine", "both"]
# Why something is listed and not booked (3.11).
Reason = Literal[
    "item",  # no sku yet
    "deposit",
    "unpaid",
    "no_quote",
    "no_answer",
    "no_product",
    "no_reagents",
    "hidden",  # the client does not show all reagents
    "other_product",
    "no_price",  # left the bags at a merchant, and nobody paid for it
    "not_loaded",  # a letter taken before the game had loaded it
]
# Why a row is written that no entry asked for: the four rules of 3.8, or the stock table (5).
Why = Literal["", "move", "merchant", "vendor", "unknown", "stock"]


# --- what the database holds -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Stored:
    """A record. A visit to a merchant is stored line by line, because each line is decided by
    itself: `line` counts from 1, and `data` has the line as `row` in place of `rows`."""

    id: str
    db: str  # id of the saved file
    session: int
    n: int
    line: int  # 0 for every kind but `shop`
    ts: int
    kind: str
    data: Mapping[str, Any]  # as `chunks.KINDS` lets it through: any field may be missing

    @property
    def place(self) -> tuple[int, int, int, str]:
        """The order in which the records of a character are read."""
        return self.session, self.n, self.line, self.db


def stored(part: Part) -> Iterator[Stored]:
    """The records of a part as they are stored. The header of a session is its record 0, of
    kind `session`."""
    for number, header in part.sessions.items():
        yield Stored(f"{part.db}-{number}-0", part.db, number, 0, 0, number, "session", header)
    for r in part.records:
        if r.kind != "shop":
            yield Stored(r.id, r.db, r.session, r.n, 0, r.ts, r.kind, r.data)
            continue
        visit = {name: value for name, value in r.data.items() if name != "rows"}
        for line, row in enumerate(r.data["rows"], 1):
            data = {**visit, "row": row}
            yield Stored(f"{r.id}-{line}", r.db, r.session, r.n, line, r.ts, r.kind, data)


@dataclass(frozen=True, slots=True)
class Session:
    """The header of a session, also of a character that is not ours."""

    db: str
    number: int  # the server's time when it began
    guid: str
    prev: int | None  # the session before it, as the saved file knew it
    prev_n: int  # number of that session's last record
    locale: str | None
    version: str | None  # of the addon

    @classmethod
    def of(cls, db: str, number: int, header: Mapping[str, Any]) -> Session:
        return cls(
            db=db,
            number=number,
            guid=header["guid"],
            prev=header.get("prev"),
            prev_n=header.get("prev_n", 0),
            locale=header.get("locale"),
            version=header.get("addon"),
        )


@dataclass(frozen=True, slots=True)
class Character:
    guid: str
    name: str
    faction: str
    home: int  # its home house, 111 or 114
    include: bool
    state: Mapping[str, Mapping[str, Any]]  # `gold`, `bags`, `bank`, `mail` of `chunks.STATE`

    def seen(self, part: str) -> int:
        """When this part of the state was read last, 0 for never."""
        return int(self.state[part]["t"]) if part in self.state else 0


@dataclass(frozen=True, slots=True)
class Link:
    """A row of `addon_trade`."""

    trade_id: int
    record_id: str
    guid: str | None  # whose record it is; None: the record is gone, only its link is left
    kind: str | None  # of the record; None as above
    booking: int
    booked_at: datetime
    # None: the booking wrote the trade. Else the trade was there before: {} when the booking
    # only linked it; when it changed it the old `ts` (ISO text), `qty`, `unit_price`, `total`
    # and `cut`, always all five, because units and money make sense only together.
    before: Mapping[str, Any] | None


@lru_cache(maxsize=20_000)  # the same goods stand in thousands of records
def read_link(link: str) -> tuple[int, str] | None:
    """Item id and `bonus_key` of an item string (spec 13 section 2): field 13 is the number of
    bonus ids, which follow it. None for a text that is no item string."""
    fields = link.split(":")
    try:
        item, n = int(fields[1]), int(fields[13] or 0) if len(fields) > 13 else 0
        ids = [int(bonus) for bonus in fields[14 : 14 + n]]
        return item, bonus_key([bonus for bonus in ids if bonus != PREVIEW])
    except (ValueError, IndexError, SchemaDriftError):
        return None


@dataclass(frozen=True, slots=True)
class Catalogue:
    """What the tool knows about the items that the records name."""

    skus: Mapping[tuple[int, str], int]  # (item, bonus_key) -> sku
    items: Mapping[int, int]  # sku -> item
    commodities: Collection[int]  # items
    names: Mapping[str, Collection[int]]  # name of a sale letter, lower case -> skus called so
    # For a name that no sku has: the skus of the item with the longest name that it begins with.
    # Which of them it is (its suffix) nobody knows here, so the user is always asked.
    begins: Mapping[str, Collection[int]]
    vendor_prices: Mapping[int, int]  # item -> list price of one
    vendor_sell: Mapping[int, int]  # item -> what a merchant pays for one, as far as we know

    def sku_of(self, item: int | None, link: str | None) -> int | None:
        """The sku of goods, None when the tool has never seen them. Goods without a link are
        known by their id alone."""
        key = ""
        if link is not None:
            read = read_link(link)
            if read is None:
                return None
            item, key = read
        if item is None:
            return None
        return self.skus.get((item, "" if item in self.commodities else key))


@dataclass(frozen=True)
class Source:
    """Everything `interpret` and the booking know: the records with content of the included
    characters, the decisions about records with content, all characters of the user, and the
    whole ledger."""

    now: int
    since: int  # nothing is proposed, and no guess made again, for a time before this one (9)
    home_house: int  # the user's setting; may be Blackwater
    asks_house: bool  # the user trades on Blackwater: an unknown house is asked (2)
    wallet_ts: int  # time of the newest entry of the wallet, 0 without one
    characters: Mapping[str, Character]
    sessions: Mapping[tuple[str, int], Session]  # one that a `prev` names may be missing
    records: Mapping[str, Sequence[Stored]]  # by character, in the order of `place`
    decisions: Mapping[str, Decision]
    # Of every record with content, and of every trade from two days before `since` on. An older
    # trade without a link here is not one that was logged by hand.
    links: Sequence[Link]
    trades: Mapping[int, Trade]
    catalogue: Catalogue

    @cached_property
    def home(self) -> int:
        """The house of the user's faction, for trades that no record belongs to."""
        if self.home_house != BLACKWATER:
            return self.home_house
        return next((c.home for c in self.characters.values() if c.include), ALLIANCE)

    @cached_property
    def held(self) -> Mapping[int, int]:
        """Units of each sku that the ledger holds now, over all houses."""
        out: dict[int, int] = {}
        for position in replay(self.trades.values()).open_positions():
            out[position.sku_id] = out.get(position.sku_id, 0) + position.qty
        return out

    @cached_property
    def links_of(self) -> Mapping[int, Sequence[Link]]:
        """The links of each trade."""
        out: dict[int, list[Link]] = {}
        for link in self.links:
            out.setdefault(link.trade_id, []).append(link)
        return out

    @cached_property
    def linked(self) -> Collection[str]:
        """The records that belong to a trade."""
        return {link.record_id for link in self.links}

    @cached_property
    def by_hand(self) -> Collection[int]:
        """The trades that the user logged: no record belongs to them, and `fill` did not write
        them. As far back as `links` reaches."""
        first = self.since - 2 * DAY
        return {
            i
            for i, t in self.trades.items()
            if t.source != GUESS and i not in self.links_of and t.ts.timestamp() >= first
        }

    @cached_property
    def trades_of(self) -> Mapping[str, Sequence[int]]:
        """The trades that rest on a record. One that only brought the units for another trade
        (3.8) does not: it can outlive the trade it served, also as a row the user has edited.
        An `adjust` below 0 is a trade that the user has turned into "used by me"."""
        out: dict[str, list[int]] = {}
        for link in self.links:
            trade = self.trades[link.trade_id]
            brought = trade.source == GUESS or trade.side == "move"
            brought |= trade.side == "adjust" and trade.qty > 0
            if not brought and (link.kind != "cast" or trade.side in ("craft_in", "craft_out")):
                out.setdefault(link.record_id, []).append(link.trade_id)
        return out

    @cached_property
    def behind(self) -> bool:
        """An included character was looked at after its newest record: the rest of its records
        did not fit into the upload or came in a damaged part. What it holds cannot be compared
        with the ledger then (5)."""
        for guid, who in self.characters.items():
            seen = max((who.seen(part) for part in who.state), default=0)
            newest = max((r.ts for r in self.records.get(guid, ())), default=0)
            if who.include and seen >= self.since and seen > newest + LAG:
                return True
        return False

    def home_of(self, trade: Trade) -> int:
        """The home house that belongs to a trade: its own, on Blackwater its character's."""
        if trade.house_id != BLACKWATER:
            return trade.house_id
        for link in self.links_of.get(trade.trade_id, ()):
            if link.guid and link.guid in self.characters:
                return self.characters[link.guid].home
        return self.home

    def state(self, records: Iterable[str]) -> State:
        """What was decided about something that rests on these records."""
        decided = {r: self.decisions[r] for r in records if r in self.decisions}
        if not decided:
            return "open"
        if any(r in self.trades_of for r in decided):
            return "booked"
        return "deleted" if "booked" in decided.values() else "left"


# --- the records of one character --------------------------------------------------------


@dataclass(slots=True)
class Visit:
    """A visit to the auction house."""

    id: str  # its first `open` record
    start: int
    end: int
    house: int | None  # None: not known


@dataclass(frozen=True, slots=True)
class Visits:
    visits: Sequence[Visit]  # in the order of time
    during: Mapping[str, Visit]  # the visit in which a record was written

    def house(self, record: str) -> int | None:
        visit = self.during.get(record)
        return visit.house if visit else None


@dataclass(slots=True)
class Letter:
    """An auction letter. Equal ones of sessions that did not know each other are one (4)."""

    first: Stored  # its fields are those of the letter
    ids: list[str]  # all its records, `first` in front
    at: int  # arrival: its end of life less 30 days
    seen: int  # when a look first showed it
    item: int | None  # the goods inside; None: none, or the game had not loaded them
    sku: int | None
    inside: int  # units inside, all slots

    @property
    def data(self) -> Mapping[str, Any]:
        return self.first.data


@dataclass(frozen=True, slots=True)
class Reading:
    """What every reader of one character's records needs."""

    source: Source
    who: Character
    records: Sequence[Stored]
    visits: Visits
    letters: Sequence[Letter]  # in the order of arrival


@dataclass(slots=True)
class Auction:
    """An own auction (3.3). Letters take units from it, so the readers change it."""

    id: int
    visit: Visit | None  # in which it was posted, or first seen without its `post`
    house: int | None
    item: int | None
    link: str | None
    sku: int | None
    name: str | None
    units: int | None  # posted; None: a commodity of which only the `post_ok` is known
    unit: int | None  # price of one; None: a starting bid only
    bid: int | None  # starting bid of one
    posted: int
    end: int
    deposit: int | None  # paid for all units; None: not known
    recorded: bool  # its `post` was recorded
    left: int  # units that no letter has settled yet
    looked: int = 0  # `units` come from a look at this time: letters before it take none
    cancelled: int | None = None  # time of the `cancel` record
    cost: int = 0  # what the game names at the `cancel`, on top of the deposit
    gone: list[int] = field(default_factory=list)  # times of the `gone` records after it
    returned: bool = False  # a letter brought its last units back


@dataclass(frozen=True, slots=True)
class Unseen:
    """Units of a purchase that no letter has shown: they count as stock (5)."""

    guid: str
    sku: int
    units: int
    ts: int


@dataclass(frozen=True, slots=True)
class ShopBuy:
    """Goods bought at a merchant. Booked only when a sale or a craft needs them (3.8)."""

    record: str
    guid: str
    home: int
    ts: int  # the beginning of the visit
    sku: int
    units: int
    total: int


@dataclass(frozen=True, slots=True)
class ShopBack:
    """Units of a sale that one line of a later visit bought back."""

    record: str
    units: int
    sure: bool  # the gold of that visit pays for all lines that were bought


@dataclass(slots=True)
class ShopSale:
    """Goods sold to a merchant, and which of them were bought back at a later visit."""

    record: str
    guid: str
    home: int
    ts: int  # the end of the visit
    sku: int
    units: int  # as many as the gold of the visit pays for
    price: int  # of one
    sure: bool  # that gold pays for all lines that were sold
    back: list[ShopBack] = field(default_factory=list)

    def net(self, counted: Collection[str]) -> int:
        """Units that stay sold when only these records of buying back count."""
        return self.units - sum(b.units for b in self.back if b.record in counted)


# --- proposals ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Row:
    """A row of the ledger to be. House or sku is None while the user is asked for it; the
    house also for a sale to a merchant, which `fill` gives the units that are held."""

    ts: int
    house: int | None
    sku: int | None
    side: str
    qty: int
    total: int
    cut: int = 0
    to_house: int | None = None
    craft: str | None = None  # rows with the same text are one craft and get one `batch`
    strategy: str | None = None
    opp_id: int | None = None
    note: str = ""
    source: str = "addon"

    def trade(self, trade_id: int, batch: int | None = None) -> Trade:
        if self.house is None or self.sku is None:
            raise ValueError("a row without house or sku cannot be booked")
        n = abs(self.qty)
        return Trade(
            trade_id=trade_id,
            ts=datetime.fromtimestamp(self.ts, UTC),
            house_id=self.house,
            sku_id=self.sku,
            side=self.side,
            qty=self.qty,
            unit_price=(2 * self.total + n) // (2 * n),
            total=self.total,
            cut=self.cut,
            strategy=self.strategy,
            opp_id=self.opp_id,
            batch=batch,
            to_house=self.to_house,
            note=self.note,
            source=self.source,
        )


@dataclass(frozen=True, slots=True)
class Question:
    """Entries whose question has the same cause carry the same id, and one answer is for all."""

    id: str  # made of what is asked, the cause (a visit, else the name) and the choices
    what: Literal["house", "sku"]
    choices: tuple[int, ...]  # houses or skus; no sku: the user searches for the item
    guid: str
    ts: int
    name: str | None  # the item as the letter names it


@dataclass(frozen=True, slots=True)
class Hand:
    """Trades logged by hand that may be the proposal (3.9). When units fit, `trades` together
    are the same trade and `answer` is chosen beforehand. When they do not, each of them may be
    it, the best one first, and the user must answer."""

    trades: tuple[int, ...]
    answer: HandAnswer | None


@dataclass(frozen=True, slots=True)
class Correction:
    """What changes on a trade that is booked already: differences, not new values."""

    trade_id: int
    qty: int
    total: int


@dataclass(slots=True)
class Proposal:
    """One entry of the page. `rows` are written as they are, unless trades logged by hand take
    their place; several purchases, letters or crafts that are one such trade are one proposal
    and keep their rows apart."""

    key: str  # kind and first deciding record
    kind: Kind
    guid: str
    home: int  # home house of the character
    ts: int
    place: tuple[int, int, int, str]  # of its record: orders what happened in one second
    rows: list[Row]
    records: list[str]  # these get the decision
    name: str | None = None  # what a letter calls the goods, when they are asked for
    # Of letters alone: when the last of them was first seen, because the user may have logged it
    # only then. 0 for a purchase that was seen live, with or without its letters.
    seen: int = 0
    shown: int | None = None  # purchase: units that letters have shown; None: all of them
    evidence: list[str] = field(default_factory=list)  # sale: `notice` or `own` to link (3.4)
    ability: int | None = None  # craft: the recipe's id in the API
    crafts: int = 0
    # They stay when a trade logged by hand answers them: with `both` the entry's own rows are
    # written, and then somebody has to say what that trade would have said.
    questions: list[Question] = field(default_factory=list)
    hand: Hand | None = None
    # The entries that such a trade has made one. If it is another trade after all, each of them is
    # written for itself.
    parts: list[Proposal] = field(default_factory=list)
    changes: list[Correction] = field(default_factory=list)
    # Keys of open purchases and crafts of what it takes (3.8), at most 20, the oldest first.
    after: list[str] = field(default_factory=list)
    # A sale to a merchant, or a correction of one: the gold of a visit does not pay for all its
    # lines, and nobody can say which of them were sold or bought back (3.7).
    short: bool = False

    @property
    def ticked(self) -> bool:
        """Booked unless the user says something else. With a trade logged by hand that fits, no
        row of its own is written, so nothing else has to be answered or booked before it."""
        if self.short:
            return False
        if self.hand is not None:
            return self.hand.answer is not None
        return not self.questions and not self.after


@dataclass(frozen=True, slots=True)
class Note:
    """Something the page lists and does not book."""

    key: str
    reason: Reason
    kind: Kind
    guid: str
    ts: int
    sku: int | None
    name: str | None
    qty: int
    total: int


@dataclass(frozen=True, slots=True)
class Closed:
    """Decided and without a trade: listed with "Put back". Of a correction that was left out the
    `records` are those that were left, and `changes` what they would have changed on the trade,
    which is still there."""

    proposal: Proposal
    state: Literal["left", "deleted"]


@dataclass(slots=True)
class Found:
    """What a reader finds."""

    proposals: list[Proposal] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    closed: list[Closed] = field(default_factory=list)
    # Undecided records of something that is decided: the second copy of a letter, the letter
    # of a purchase booked before. The next booking gives them the decision of the other one.
    shares: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Interpretation(Found):
    """What the records of all included characters say; proposals in the order of time."""

    auctions: dict[str, list[Auction]] = field(default_factory=dict)  # by character
    unseen: list[Unseen] = field(default_factory=list)
    bought: list[ShopBuy] = field(default_factory=list)  # the oldest first
    sold: dict[str, ShopSale] = field(default_factory=dict)  # by record


# --- stock and gold (5) ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StockLine:
    sku: int
    ledger: int  # units over all houses
    game: int  # units over all included characters
    open: bool  # an entry with this item is open: no difference is offered
    home: int  # home house of the character who holds most of them
    seen: int  # time of the reading


@dataclass(frozen=True, slots=True)
class PurseLine:
    guid: str
    seen: int  # last look at gold or mailbox, 0 for never
    gold: int
    letters: int
    deposits: int


@dataclass(frozen=True, slots=True)
class Purse:
    copper: int
    ts: int
    lines: tuple[PurseLine, ...]


# --- booking (4) -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Plan:
    """The opportunity a purchase or craft may have followed (3.10)."""

    opp_id: int
    strategy: str
    to_house: int | None = None  # where a purchase is sold, if that is another house


@dataclass(frozen=True, slots=True)
class Answer:
    do: Literal["book", "leave"]
    house: int | None = None
    sku: int | None = None
    hand: HandAnswer | None = None
    trade: int | None = None  # which of several trades logged by hand it is
    plan: Plan | None = None


@dataclass(frozen=True, slots=True)
class StockAnswer:
    do: Literal["used", "lost", "add"]
    cost: int = 0  # of one unit that is added


@dataclass(frozen=True, slots=True)
class Request:
    answers: Mapping[str, Answer]
    costs: Mapping[tuple[int, int], int]  # (house, sku) -> cost of one without a purchase
    stock: Mapping[int, StockAnswer]
    wallet: bool


class AnswerError(ValueError):
    """An answer that cannot be booked. The text is for the user, `key` names the entry."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key


@dataclass(frozen=True, slots=True)
class Tie:
    """A link to write. A row that is made again keeps number and time of its booking; without
    them it belongs to the booking at hand. `before` as in `Link`."""

    record_id: str
    booking: int | None = None
    booked_at: datetime | None = None
    before: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class NewRow:
    row: Row  # with house and sku
    key: str  # the entry it belongs to; "" for a trade that was there, and for the stock table
    why: Why
    ties: tuple[Tie, ...]


@dataclass(slots=True)
class LedgerChange:
    """What one booking or undo writes, in one transaction. `rows` go in in this order: it
    decides among trades of one second."""

    rows: list[NewRow] = field(default_factory=list)
    update: dict[int, Trade] = field(default_factory=dict)
    delete: set[int] = field(default_factory=set)
    ties: list[tuple[int, Tie]] = field(default_factory=list)  # for trades that were there
    untie: set[tuple[int, str]] = field(default_factory=set)  # (trade, record)
    decisions: dict[str, Decision | None] = field(default_factory=dict)  # None: open again
    wallet: tuple[int, int] | None = None  # (copper, ts)


@dataclass(frozen=True, slots=True)
class Opened:
    """What the page shows and a booking starts from. Two with the same `rev` offer the user
    the same things."""

    source: Source
    found: Interpretation
    first: LedgerChange | None  # what a booking of all ticked entries writes
    refused: LedgerError | None  # or why the ledger refuses that
    hidden: Collection[str]  # sales to a merchant of which the ledger holds nothing (3.7)
    stock: Sequence[StockLine]
    purse: Purse | None
    rev: str
