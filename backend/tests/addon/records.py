"""Records written by hand, for the tests of the import (spec 13).

`Play` is one session of one character on one computer: its methods write what the addon would
have written. `World` holds what the database would hold: `World(play).source()` is what
`store.load` gives, and `apply` does what `store.apply` does, so that rules can be tested without
a database. `entry` is a proposal written by hand. Times are seconds after `T0`.
"""

from __future__ import annotations

import base64
import json
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from fah.addon.chunks import Part, read_parts
from fah.addon.model import (
    DAY,
    DECIDING,
    Catalogue,
    Character,
    Decision,
    Kind,
    LedgerChange,
    Link,
    Proposal,
    Reading,
    Row,
    Session,
    Source,
    Stored,
    Tie,
    Visits,
    stored,
)
from fah.ledger import core

T0 = int(datetime(2026, 12, 28, 18, 0, tzinfo=UTC).timestamp())  # a Monday, 19:00 in Paris
HOUR = 3600
NOW = T0 + 12 * DAY

ALDA = "Player-1-0000000A"  # an Alliance character
BERT = "Player-1-0000000B"
ORK = "Player-1-0000000C"  # a Horde character
NAMES = {ALDA: "Testalda Beispiel", BERT: "Testbert Beispiel", ORK: "Testork Beispiel"}

# item: name. Every item has a sku of its own number, but the tunic has two, one per suffix.
CLOTH, LEATHER, BAG, SCALE, BOLT, THREAD, STEW, POTION, SWORD = 1, 2, 3, 4, 5, 50, 60, 90, 91
TUNIC = 9809
ITEMS = {
    CLOTH: "Cloth",
    LEATHER: "Leather",
    BAG: "Bag",
    SCALE: "Scale",
    BOLT: "Bolt",
    THREAD: "Thread",
    STEW: "Stew",
    POTION: "Potion",
    SWORD: "Sword",
}
AGILITY, HEALING = "12728", "12735"  # bonus ids of the tunic
SUFFIXES = {AGILITY: (101, "Tunic of Agility"), HEALING: (102, "Tunic of Healing")}
SKUS = {(i, ""): i for i in ITEMS} | {(TUNIC, b): sku for b, (sku, _) in SUFFIXES.items()}
CATALOGUE = Catalogue(
    skus=SKUS,
    items={sku: item for (item, _), sku in SKUS.items()},
    commodities=frozenset({CLOTH, LEATHER, SCALE, BOLT, THREAD, STEW, POTION}),
    names={name.lower(): {i} for i, name in ITEMS.items()}
    | {name.lower(): {sku} for sku, name in SUFFIXES.values()},
    begins={"tunic of the owl": {sku for sku, _ in SUFFIXES.values()}},  # a suffix nobody knows
    vendor_prices={THREAD: 10},
    vendor_sell={SWORD: 5_000},
)


def link(item: int, bonus: str = "") -> str:
    ids = bonus.split(".") if bonus else []
    return f"item:{item}::::::::29:1485::1:{len(ids) or ''}:{':'.join(ids)}::::"


def called(item: int, bonus: str = "") -> str:
    return SUFFIXES[bonus][1] if bonus else ITEMS[item]


class Play:
    """One session. `s` is its beginning; `prev` is the session before it in the same file."""

    def __init__(
        self,
        s: int = 0,
        guid: str = ALDA,
        db: str = "AAAA0001",
        prev: Play | None = None,
        **header: Any,
    ) -> None:
        self.db, self.number, self.n = db, T0 + s, 0
        self.header: dict[str, Any] = {
            "guid": guid,
            "name": NAMES.get(guid, "Fremder Spieler"),
            "faction": "Horde" if guid == ORK else "Alliance",
            "region": "EU",
            "mode": 15,
            "pvp": 0,
            "rp": 0,
            "hc": 0,
            "locale": "enUS",
            "build": "71619",
            "addon": "1.0",
        } | header
        if prev is not None:
            self.header |= {"prev": prev.number, "prev_n": prev.n}
        self.records: list[dict[str, Any]] = []
        self.state: dict[str, dict[str, Any]] = {}

    def add(self, t: int, kind: str, **fields: Any) -> str:
        """Writes a record and returns its id. A field that is None is left out."""
        self.n += 1
        given = {name: value for name, value in fields.items() if value is not None}
        self.records.append({"n": self.n, "s": self.number, "t": T0 + t, "k": kind, **given})
        return f"{self.db}-{self.number}-{self.n}"

    # --- auction house ---

    def open(
        self, t: int = 0, npc: int = 8670, maps: Sequence[int] | None = (1453, 1415), **fields: Any
    ) -> str:
        return self.add(t, "open", npc=npc, maps=maps and list(maps), gold=0, **fields)

    def close(self, t: int) -> str:
        return self.add(t, "close")

    def buy(self, t: int, qty: int, total: int, item: int = CLOTH) -> str:
        """A purchase from the first click to the answer, two seconds later."""
        self.add(t, "buy", item=item, qty=qty)
        self.add(t, "quote", unit=total // qty, total=total)
        self.add(t + 1, "buy_yes", item=item, qty=qty)
        return self.add(t + 2, "buy_ok")

    def bid(
        self,
        t: int,
        auction: int,
        amount: int,
        buyout: int | None,
        item: int = BAG,
        *,
        bonus: str = "",
    ) -> str:
        """A bid with its answer; at the buyout it buys."""
        named = {"item": item, "link": link(item, bonus), "name": called(item, bonus)}
        self.add(t, "bid", id=auction, amount=amount, buyout=buyout, **named)
        return self.add(t + 1, "bid_ok", id=auction)

    def post(
        self,
        t: int,
        qty: int,
        unit: int | None,
        item: int = CLOTH,
        ids: Iterable[int] = (),
        *,
        bonus: str = "",
        dur: int = 3,
        dep: int | None = 0,
        bid: int | None = None,
        named: bool = True,
        kind: str = "post",
    ) -> str:
        """A posting and, a second later, the ids it got (`named`: with item and price)."""
        goods = {"item": item, "link": link(item, bonus), "name": called(item, bonus)}
        com = 1 if item in CATALOGUE.commodities else None
        out = self.add(t, kind, com=com, qty=qty, unit=unit, bid=bid, dur=dur, dep=dep, **goods)
        for auction in ids:
            self.add(t + 1, "post_ok", id=auction, **(goods | {"unit": unit} if named else {}))
        return out

    def own(
        self,
        t: int,
        auction: int,
        qty: int,
        price: int | None,
        left: int | None,
        item: int = CLOTH,
        *,
        bonus: str = "",
        sold: int = 0,
        bid: int | None = None,
    ) -> str:
        """A row of the own auctions. The price of a sold row is the total of that sale."""
        goods = {"item": item, "link": link(item, bonus), "name": called(item, bonus)}
        return self.add(
            t, "own", id=auction, sold=sold, qty=qty, price=price, bid=bid, left=left, **goods
        )

    # --- letters ---

    def letter(
        self,
        t: int,
        came: int,
        *,
        what: str | None,
        type: str | None = None,
        name: str | None = None,
        goods: Sequence[tuple[int, int]] = (),
        bonus: str = "",
        inside: str | None = None,
        **fields: Any,
    ) -> str:
        """A letter seen at `t` that came at `came`. `goods`: (item, units) of each slot;
        `inside`: their name, when it is not the right one."""
        slots = [[i, link(i, bonus), n, inside or called(i, bonus)] for i, n in goods]
        return self.add(
            t,
            "letter",
            type=type,
            what=what,
            name=name,
            gold=fields.pop("gold", 0),
            seen=T0 + t,
            left=round(30 - (t - came) / DAY, 5),
            att=slots or None,
            **fields,
        )

    def won(
        self, t: int, came: int, count: int, total: int, item: int = CLOTH, **fields: Any
    ) -> str:
        """The letter of a purchase."""
        fields = {"name": called(item, fields.get("bonus", ""))} | fields
        goods = fields.pop("goods", [(item, count)])
        return self.letter(
            t, came, what="won", type="buyer", goods=goods, count=count, bid=total, **fields
        )

    def sold(
        self,
        t: int,
        came: int,
        count: int,
        total: int,
        cut: int | None = None,
        item: int = CLOTH,
        *,
        bonus: str = "",
        **fields: Any,
    ) -> str:
        """The letter of a sale; without `cut` the 5% of a faction house."""
        cut = total * 5 // 100 if cut is None else cut
        fields = {"type": "seller", "what": "sold", "name": called(item, bonus)} | fields
        return self.letter(t, came, count=count, bid=total, cut=cut, **fields)

    def back(
        self, t: int, came: int, units: int, item: int = CLOTH, what: str = "expired", **fields: Any
    ) -> str:
        """A letter that returns goods."""
        name = called(item, fields.get("bonus", ""))
        return self.letter(t, came, what=what, name=name, goods=[(item, units)], **fields)

    def taken(self, t: int, record: str) -> str:
        return self.add(t, "taken", of=record.split("-", 1)[1])

    # --- merchant and crafts ---

    def shop(
        self,
        t: int,
        *rows: tuple[int, int, int, int, int],
        long: int = 60,
        rise: int | None = None,
        fall: int | None = None,
        after: int | None = None,
    ) -> str:
        """A visit that ended at `t`. A row is (item, units, sell, price, pack). `after`: the last
        record before the visit. Without `rise` and `fall` all of the rows was traded: gold for what
        was sold, bought and bought back, less what the crafts of the visit used and made."""
        begin = T0 + t - long
        if after is None:
            after = max((r["n"] for r in self.records if r["t"] < begin), default=0)
        crafted = self._crafted(after)
        came = went = 0
        for item, units, sell, price, pack in rows:
            net = units - crafted[item]
            if net < 0:
                came -= net * sell
            elif price and pack:
                went += (2 * net * price + pack) // (2 * pack)
            else:
                went += net * sell
        gold = {"rise": came if rise is None else rise, "fall": went if fall is None else fall}
        seen = [[i, link(i), units, sell, price, pack] for i, units, sell, price, pack in rows]
        return self.add(t, "shop", **{"from": begin, "after": after, "npc": 1, "rows": seen} | gold)

    def _crafted(self, after: int) -> Counter[int]:
        """What the crafts after this record made, less what they used, by item."""
        need = {r["spell"]: r.get("need", ()) for r in self.records if r["k"] == "recipe"}
        out: Counter[int] = Counter()
        for r in self.records[after:]:
            if r["k"] == "cast":
                for item, units in need.get(r["spell"], ()):
                    out[item] -= units
            elif r["k"] == "made" and not r.get("ench") and not r.get("extra"):
                out[r["item"]] += r["qty"]
                for item, units in r.get("back", ()):
                    out[item] += units
        return out

    def recipe(
        self,
        t: int,
        spell: int,
        item: int | None,
        makes: int | None,
        need: Sequence[tuple[int, int]],
    ) -> str:
        reagents = [list(row) for row in need]
        return self.add(
            t, "recipe", spell=spell, ability=spell + 1000, item=item, makes=makes, need=reagents
        )

    def cast(
        self,
        t: int,
        spell: int,
        made: int = 0,
        item: int = BAG,
        back: Sequence[tuple[int, int]] = (),
        *,
        first: bool = False,
    ) -> str:
        """A craft and, unless `made` is 0, the record of its product: after the craft's, or with
        `first` before it, because nobody knows yet which the game sends first (check C11)."""
        given = [list(row) for row in back] or None
        product = {"item": item, "link": link(item), "qty": made, "op": self.n + 1, "back": given}
        if made and first:
            self.add(t, "made", **product)
        out = self.add(t, "cast", spell=spell)
        if made and not first:
            self.add(t, "made", **product)
        return out

    # --- what the character holds ---

    def look(
        self,
        t: int,
        *,
        gold: int | None = None,
        bags: Sequence[tuple[int, int]] | None = None,
        bank: Sequence[tuple[int, int]] | None = None,
        mail: Sequence[tuple[int, int]] | None = None,
        purse: int = 0,
        more: int = 0,
    ) -> None:
        """What was read at `t`; goods as (item, units), `purse` = money in auction letters."""
        if gold is not None:
            self.state["gold"] = {"t": T0 + t, "gold": gold}
        for part, goods in (("bags", bags), ("bank", bank), ("mail", mail)):
            if goods is not None:
                rows = [[i, link(i), n] for i, n in goods]
                self.state[part] = {"t": T0 + t, "rows": rows}
        if mail is not None:
            self.state["mail"] |= {"gold": purse, "more": more}


def saved(*plays: Play, form: int = 1) -> bytes:
    """The saved file with these sessions, one part per file id."""
    out = []
    for db in dict.fromkeys(p.db for p in plays):
        mine = [p for p in plays if p.db == db]
        states: dict[str, dict[str, Any]] = {}
        for p in mine:
            if p.state:
                states.setdefault(p.header["guid"], {}).update(p.state)
        part = {
            "f": form,
            "a": "1.0",
            "db": db,
            "s": {str(p.number): p.header for p in mine},
            "r": [r for p in mine for r in p.records],
            "st": states,
        }
        packed = base64.b64encode(zlib.compress(json.dumps(part).encode())).decode()
        out.append(f'"FAHT1!{packed}",')
    return "\n".join(out).encode()


def parts(*plays: Play, now: int = NOW) -> list[Part]:
    """What the reader makes of these sessions. A record it would skip is a mistake of the test."""
    out = []
    for part in read_parts(saved(*plays), now):
        assert part is not None and not part.skipped, part and part.skipped
        out.append(part)
    return out


def trade(
    trade_id: int,
    t: int,
    side: str,
    qty: int,
    total: int,
    *,
    house: int = 111,
    sku: int = CLOTH,
    **fields: Any,
) -> core.Trade:
    """A trade of the ledger; logged by hand unless a link says something else."""
    n = abs(qty)
    unit = (2 * total + n) // (2 * n)
    ts = datetime.fromtimestamp(T0 + t, UTC)
    return core.Trade(trade_id, ts, house, sku, side, qty, unit, total, **fields)


def entry(kind: Kind, n: int, *rows: Row, guid: str = ALDA, **fields: Any) -> Proposal:
    """A proposal on record `n` of a session that began at `T0`."""
    record = f"AAAA0001-{T0}-{n}"
    given: dict[str, Any] = {"records": [record], "ts": rows[0].ts if rows else T0} | fields
    home = 114 if guid == ORK else 111
    place = (T0, n, 0, "AAAA0001")
    return Proposal(f"{kind}:{record}", kind, guid, home, place=place, rows=list(rows), **given)


class World:
    """The tables of one user, in memory."""

    def __init__(
        self,
        *plays: Play,
        trades: Iterable[core.Trade] = (),
        home_house: int = 111,
        asks_house: bool = True,
        catalogue: Catalogue = CATALOGUE,
    ) -> None:
        self.home_house, self.asks_house, self.catalogue = home_house, asks_house, catalogue
        self.trades = {t.trade_id: t for t in trades}
        self.characters: dict[str, Character] = {}
        self.sessions: dict[tuple[str, int], Session] = {}
        self.records: dict[str, tuple[str, Stored]] = {}  # with the character's GUID
        self.decisions: dict[str, Decision] = {}
        self.links: list[Link] = []
        self.wallet: tuple[int, int] | None = None
        self.next_id = max(self.trades, default=0) + 1
        self.next_batch = max((t.batch or 0 for t in self.trades.values()), default=0) + 1
        self.add(*plays)

    def add(self, *plays: Play, now: int = NOW) -> int:
        """Stores an upload; returns how many records are new."""
        return sum(self.save(part) for part in parts(*plays, now=now)) if plays else 0

    def save(self, part: Part) -> int:
        linked = {k.record_id for k in self.links}
        for number, header in part.sessions.items():
            self.sessions[part.db, number] = Session.of(part.db, number, header)
            guid, faction = header["guid"], header["faction"]
            home = 114 if faction == "Horde" else 111
            old = self.characters.get(guid)
            self.characters[guid] = old or Character(guid, header["name"], faction, home, True, {})
        for guid, state in part.states.items():
            who = self.characters[guid]
            newer = {p: v for p, v in state.items() if v["t"] > who.seen(p)}
            self.characters[guid] = replace(who, state={**who.state, **newer})
        new = [r for r in stored(part) if r.id not in self.records]
        for r in new:
            self.records[r.id] = (self.sessions[r.db, r.session].guid, r)
            if r.kind in DECIDING and r.id in linked:
                self.decisions[r.id] = "booked"
        return len(new)

    def source(self, now: int = NOW, since: int | None = None) -> Source:
        records: dict[str, list[Stored]] = {}
        for guid, r in sorted(self.records.values(), key=lambda x: x[1].place):
            if r.kind != "session" and self.characters[guid].include:
                records.setdefault(guid, []).append(r)
        return Source(
            now=now,
            since=now - 80 * DAY if since is None else since,
            home_house=self.home_house,
            asks_house=self.asks_house,
            wallet_ts=self.wallet[1] if self.wallet else 0,
            characters=dict(self.characters),
            sessions=dict(self.sessions),
            records=records,
            decisions=dict(self.decisions),
            links=[self._joined(k) for k in self.links],
            trades=dict(self.trades),
            catalogue=self.catalogue,
        )

    def _joined(self, k: Link) -> Link:
        """A link with what its record says, as the LEFT JOIN of `store.load` gives it."""
        guid, r = self.records.get(k.record_id, (None, None))
        return replace(k, guid=guid, kind=r.kind if r else None)

    def delete_data(self) -> None:
        """What `store.delete_data` does: the trades and their links stay."""
        self.characters, self.sessions, self.records, self.decisions = {}, {}, {}, {}

    def reading(self, guid: str = ALDA) -> Reading:
        """One character's records, without visits and letters: crafts and merchants need none.
        `fah.addon.letters.read` makes the whole reading."""
        source = self.source()
        records = source.records.get(guid, ())
        return Reading(source, source.characters[guid], records, Visits((), {}), ())

    def apply(self, change: LedgerChange, number: int | None = None, now: int = NOW) -> int:
        """Writes a booking, or with its number an undo. Returns the booking's number."""
        number = number or max((k.booking for k in self.links), default=0) + 1
        at = datetime.fromtimestamp(now, UTC)

        def tie(trade_id: int, t: Tie) -> None:
            booking, booked_at = t.booking or number, t.booked_at or at
            self.links.append(Link(trade_id, t.record_id, None, None, booking, booked_at, t.before))

        for trade_id in change.delete:
            del self.trades[trade_id]
        self.links = [
            k
            for k in self.links
            if k.trade_id in self.trades and (k.trade_id, k.record_id) not in change.untie
        ]
        self.trades |= change.update
        batches: dict[str, int] = {}
        for new in change.rows:
            label = new.row.craft
            if label is not None and label not in batches:
                batches[label] = self.next_batch
                self.next_batch += 1
            batch = None if label is None else batches[label]
            self.trades[self.next_id] = new.row.trade(self.next_id, batch)
            for t in new.ties:
                tie(self.next_id, t)
            self.next_id += 1
        for trade_id, t in change.ties:
            tie(trade_id, t)
        for record, decision in change.decisions.items():
            if decision is None:
                self.decisions.pop(record, None)
            else:
                self.decisions[record] = decision
        self.wallet = change.wallet or self.wallet
        core.validate(self.trades.values())
        assert len({(k.trade_id, k.record_id) for k in self.links}) == len(self.links)
        return number

    # --- what the tests look at ---

    def rows(self, *sides: str) -> list[tuple[str, int, int, int, int, int]]:
        """(side, house, sku, units, total, cut) of the ledger in its order."""
        return [
            (t.side, t.house_id, t.sku_id, t.qty, t.total, t.cut)
            for t in core.order(self.trades.values())
            if not sides or t.side in sides
        ]

    def held(self) -> Mapping[tuple[int, int], tuple[int, int]]:
        """(units, cost) by (house, sku)."""
        led = core.replay(self.trades.values())
        return {(p.house_id, p.sku_id): (p.qty, p.cost_basis) for p in led.open_positions()}

    def profits(self) -> list[int]:
        return [r.profit for r in core.replay(self.trades.values()).realized]
