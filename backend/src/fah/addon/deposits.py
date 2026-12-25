"""Deposits against the formula of spec 05 section 3 (spec 13 section 7, "Report"): what the game
names at a posting and at every visit, and the gold that really leaves the purse.

Goods that do not stack become one auction a piece, and each deposit is rounded by itself [A6]: the
game names that of one piece.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import chain

import psycopg

from fah.addon.archive import some
from fah.addon.auctions import LASTS, posted
from fah.addon.letters import read
from fah.addon.model import ALLIANCE, BLACKWATER, HORDE, Reading, Source, Stored
from fah.addon.report import HOUSES
from fah.addon.report import _counts as tally
from fah.alerts.channels import gold
from fah.strategy import fees

MULTIPLIER = {ALLIANCE: 1, HORDE: 1, BLACKWATER: 5}  # `house.deposit_mult`; a file has no table
LINEN_CLOTH, PROBED = 2589, 1_000  # of so many the addon asks the deposit at every visit

# After these the gold in the purse can change, or nobody tells it any more.
CLICKS = frozenset({"post", "buy", "bid", "cancel", "close"})
QUIET = 2  # seconds without a record after which no answer is on its way

# What tells equal differences apart, whether the deposit is right, and the text if it is not
type _Post = tuple[Hashable, bool, str]


def load(conn: psycopg.Connection, uid: int, source: Source) -> Source:
    """The source with what the import has no use for: the `gold` records, and the vendor price of
    Linen Cloth, which perhaps no other record names."""
    records = {guid: list(mine) for guid, mine in source.records.items()}
    for record_id, guid, ts, payload in conn.execute(
        "SELECT record_id, guid, extract(epoch FROM ts)::bigint, payload"
        " FROM addon_record JOIN addon_character USING (user_id, guid)"
        " WHERE user_id = %s AND include AND payload IS NOT NULL AND kind = 'gold'",
        (uid,),
    ):
        db, session, n = record_id.split("-")
        r = Stored(record_id, db, int(session), int(n), 0, ts, "gold", payload)
        records.setdefault(guid, []).append(r)
    for mine in records.values():
        mine.sort(key=lambda r: r.place)
    price = conn.execute(
        "SELECT item_id, vendor_sell FROM item WHERE item_id = %s AND vendor_sell IS NOT NULL",
        (LINEN_CLOTH,),
    ).fetchall()
    vendor_sell = {**source.catalogue.vendor_sell, **dict(price)}
    catalogue = replace(source.catalogue, vendor_sell=vendor_sell)
    return replace(source, records=records, catalogue=catalogue)


def lines(source: Source) -> Iterator[str]:
    """A saved file has no vendor prices: then these are only the numbers of the game."""
    readings = [read(source, guid) for guid in source.records]
    yield from _named(source.catalogue.vendor_sell, readings)
    yield from _probed(source.catalogue.vendor_sell.get(LINEN_CLOTH), readings)
    yield from _paid(readings)


def _compared(title: str, posts: Sequence[_Post]) -> Iterator[str]:
    """The counts, and below them each difference once."""
    different: dict[Hashable, str] = {}
    for key, equal, text in posts:
        if not equal:
            different.setdefault(key, text)
    n = sum(equal for _, equal, _ in posts)
    yield f"{title}: {len(posts)} posts, {n} equal, {len(posts) - n} different"
    yield from some([*different.values()])


def _goods(units: int, name: str | None, item: int | None) -> str:
    return f"{units} x {name or '?'} (item {item or '?'})"


def _named(vendor_sell: Mapping[int, int], readings: Iterable[Reading]) -> Iterator[str]:
    """What the game named for each posting: a commodity as a whole, of other goods one piece."""
    posts: defaultdict[tuple[int, int], list[_Post]] = defaultdict(list)
    left_out: Counter[str] = Counter()
    for post in chain.from_iterable(map(posted, readings)):
        house = post.visit.house if post.visit else None
        lasts = LASTS.get(post.data.get("dur", 0))
        item = post.goods.item
        price = None if item is None else vendor_sell.get(item)
        if post.deposit is None or lasts is None:
            left_out["without a deposit or a duration"] += 1
        elif house is None:
            left_out["house not known"] += 1
        elif price is None:
            left_out["vendor price not known"] += 1
        else:
            right = fees.deposit(price, post.units, lasts // 60, MULTIPLIER[house])
            text = (
                f"{_goods(post.units, post.goods.name, item)}, vendor price {gold(price)}:"
                f" formula {gold(right)}, game {gold(post.deposit)}"
            )
            posts[house, lasts].append((item, post.deposit == right, text))
    for (house, lasts), mine in sorted(posts.items()):
        yield from _compared(f"deposits, {HOUSES[house]}, {lasts // 3600} h", mine)
    yield f"deposits not compared with the formula: {tally(left_out)}"


def _probed(price: int | None, readings: Iterable[Reading]) -> Iterator[str]:
    """What the game named for 1,000 Linen Cloth at each visit, over 2, 8 and 24 hours."""
    probes: dict[str, tuple[int | None, tuple[int | None, ...]]] = {}
    for reading in readings:
        for r in reading.records:
            if r.kind == "open":
                visit = reading.visits.during[r.id]  # one that is written twice is one visit
                probes[visit.id] = visit.house, tuple(r.data.get("probe") or (None,) * len(LASTS))
    for (house, probe), visits in Counter(probes.values()).most_common():
        verdict = "not compared"
        if price is not None and house is not None and None not in probe:
            right = tuple(
                fees.deposit(price, PROBED, lasts // 60, MULTIPLIER[house])
                for lasts in LASTS.values()
            )
            verdict = "equal to the formula" if probe == right else f"formula {_hours(right)}"
        yield (
            f"deposit of 1,000 Linen Cloth, {HOUSES[house]}, {visits} visits:"
            f" {_hours(probe)}; {verdict}"
        )


def _hours(deposits: Sequence[int | None]) -> str:
    each = zip(LASTS.values(), deposits, strict=True)
    return ", ".join(f"{lasts // 3600} h {gold(copper)}" for lasts, copper in each)


@dataclass(slots=True)
class _Run:
    """Posts without a pause between them, and what the game has told since the first click."""

    had: int | None  # gold in the purse before the first click
    has: int | None = None  # and what was told last since then
    at: int = 0  # time of its newest record
    posts: list[Stored] = field(default_factory=list)
    named: int = 0  # deposits of all their pieces
    waiting: int = 0  # pieces without an id
    other: bool = False  # other gold moves too, or what a post costs is not known

    def add(self, r: Stored) -> None:
        self.at = r.ts
        if r.kind == "post" and {"qty", "dep"} <= r.data.keys():
            pieces = 1 if r.data.get("com") else r.data["qty"]
            self.posts.append(r)
            self.named += r.data["dep"] * pieces
            self.waiting += pieces
        elif r.kind in CLICKS or r.kind == "post_no":
            self.other = True
        elif r.kind == "post_ok":
            self.waiting -= 1
            self.other |= self.waiting < 0  # the click was not recorded
        elif r.kind == "gold" and self.clicked:
            self.has = r.data.get("gold")
        elif r.kind == "gold":
            self.had = r.data.get("gold")

    @property
    def clicked(self) -> bool:
        return self.other or bool(self.posts)

    @property
    def paid(self) -> int | None:
        """What left the purse, None as long as nobody knows that it was for these posts alone."""
        if not self.posts or self.other or self.waiting or self.had is None or self.has is None:
            return None
        return self.had - self.has


def _paid(readings: Sequence[Reading]) -> Iterator[str]:
    """What the game named against the gold that left the purse. A quick player posts the next
    goods before the gold for the last ones is told. So posts are compared together until the
    purse shows what they were to cost, or a pause shows that nothing more comes."""
    posts: list[_Post] = []
    for reading in readings:
        run = _Run(None)
        for r in reading.records:
            if r.id not in reading.visits.during:
                continue
            if r.kind == "open":
                run = _Run(r.data.get("gold"))
            elif r.kind in CLICKS and run.clicked and r.ts - run.at >= QUIET:
                if run.paid is not None:
                    first, more = run.posts[0].data, len(run.posts) - 1
                    text = _goods(first["qty"], first.get("name"), first.get("item"))
                    text += f" and {more} more posts" if more else ""
                    text += f": named {gold(run.named)}, paid {gold(run.paid)}"
                    posts += [(text, False, text)] * len(run.posts)
                run = _Run(run.has)
            run.add(r)
            if run.paid == run.named:
                posts += [("", True, "")] * len(run.posts)
                run = _Run(run.has)
    yield from _compared("deposits and the gold that left the purse", posts)
    total = sum(r.kind == "post" for reading in readings for r in reading.records)
    yield (
        f"  not compared: {total - len(posts)} posts, where other gold moved or an id, the deposit"
        " or the gold is not known"
    )
