"""Own auctions (spec 13 section 3.3): what the player put up, at which price and for how long.

The game gives an auction its id a moment after the post and does not say which post it was. So
an id goes to one of the posts that wait for it, and the list of the own auctions corrects that.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from operator import attrgetter
from typing import Any, NamedTuple

from fah.addon.letters import goods_of
from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    DAY,
    HORDE,
    Auction,
    Reading,
    Source,
    Stored,
    Visit,
    read_link,
)
from fah.addon.where import agree

LASTS = {1: 2 * 3600, 2: 8 * 3600, 3: DAY}  # seconds, by the game's number of the duration
WAIT = 60  # seconds after its last sign of life in which a post still gets an id
LATE = 10  # and after the window has closed or a `post_no` has ended it
ASKED = 2  # seconds between a post and the question whether the user means it
REFUSED = 5  # seconds between a post and the error that refuses it
LOOK = 2  # seconds between two rows of one look at the own auctions
MIXED = 60  # seconds between an id and the post it really belongs to
ANSWER = 30  # seconds the server has to answer a cancellation
HOUSES = (ALLIANCE, HORDE, BLACKWATER)  # numbers that no auction has
# Posts of a visit that wait at once, and posts on each side of a moment that an id is compared
# with. Nobody clicks so fast, but a file made by hand would keep the server busy.
MANY = 200
NEAR = 50


def auctions(reading: Reading) -> list[Auction]:
    """The own auctions of a character, the oldest first."""
    posts, looks = _Posts(reading), _looks(reading)
    posts.correct(looks)
    out: dict[int, Auction] = {}
    for number in posts.created.keys() | looks.keys():
        ok, post = posts.created.get(number, (None, None))
        look = looks.get(number)
        if ok and post and (look is None or post.is_in(look)):
            out[number] = _of_post(number, ok, post, look)
        elif seen := look or (ok and _announced(reading.source, ok)):
            out[number] = _without_post(number, ok, seen, reading.visits.during)
    for r, number in answered(reading.records):
        if auction := out.get(number):
            if r.kind == "cancel":
                auction.cancelled, auction.cost = r.ts, r.data.get("cost", 0)
            elif auction.cancelled is not None:  # else some of it was sold [A7]
                auction.gone.append(r.ts)
    return sorted(out.values(), key=lambda a: (a.posted, a.id))


def answered(records: Iterable[Stored]) -> Iterator[tuple[Stored, int]]:
    """Every `cancel` and `gone` with its auction. The answer to a cancellation names the house
    instead [A7]: it is about the oldest one of the session that waits for it."""
    waiting: list[Stored] = []
    for r in records:
        number = r.data.get("id") if r.kind in ("cancel", "gone") else None
        if number is None:
            continue
        waiting = [
            c for c in waiting if (c.db, c.session) == (r.db, r.session) and r.ts - c.ts <= ANSWER
        ]
        if r.kind == "cancel":
            waiting = [*waiting[1 - MANY :], r]
        elif number in HOUSES:
            if not waiting:
                continue
            number = waiting.pop(0).data["id"]
        else:  # it sold in that moment: another cancellation is answered before this one
            waiting.sort(key=lambda c: c.data["id"] == number)
        yield r, number


def posted(reading: Reading) -> list[Post]:
    """What the player posted, with the ids that came for it."""
    return [post for post in _Posts(reading).all if post.meant]


def _of_post(number: int, ok: Stored, post: Post, look: _Look | None) -> Auction:
    goods = post.goods.otherwise(look.goods) if look else post.goods
    return Auction(
        id=number,
        visit=post.visit,
        house=post.visit.house if post.visit else None,
        item=goods.item,
        link=goods.link,
        sku=goods.sku,
        name=goods.name,
        units=post.units,
        unit=post.unit,
        bid=post.data.get("bid") or None,
        posted=ok.ts,
        end=ok.ts + LASTS[post.data.get("dur", 3)],
        deposit=post.deposit,
        recorded=True,
        left=post.units,
    )


def _without_post(
    number: int, ok: Stored | None, look: _Look, during: Mapping[str, Visit]
) -> Auction:
    """An auction that was up before the addon was there, that was posted past its hook, or that
    lost its `post` in a crash."""
    visits = [during.get(r.id) for r in (ok, look.record) if r]
    visit = next((v for v in visits if v), None)
    return Auction(
        id=number,
        visit=visit,
        house=visit.house if visit else None,
        item=look.goods.item,
        link=look.goods.link,
        sku=look.goods.sku,
        name=look.goods.name,
        units=look.units,
        unit=look.unit,
        bid=look.bid,
        posted=ok.ts if ok else look.end - DAY,
        end=look.end,
        deposit=None,
        recorded=False,
        left=look.units or 0,
        looked=look.ts,
    )


# --- what the client says about an auction -------------------------------------------------


class _Goods(NamedTuple):
    item: int | None  # None: the client could not tell it
    link: str | None
    sku: int | None
    name: str | None
    bonus: str | None  # its `bonus_key`; without a link nobody knows the variant

    def same(self, other: _Goods) -> bool:
        return self.item is not None and self.item == other.item and agree(self.bonus, other.bonus)

    def otherwise(self, other: _Goods) -> _Goods:
        """What these leave out of the same goods, the others tell."""
        if self.item is None:
            return other
        if not self.same(other):
            return self
        return (self if self.link else other)._replace(name=self.name or other.name)


def _goods(source: Source, data: Mapping[str, Any]) -> _Goods:
    link = data.get("link")
    item, sku = goods_of(source, data.get("item"), link)
    _, bonus = (read_link(link) if link else None) or (item, None)
    return _Goods(item, link, sku, data.get("name"), bonus)


class _Look(NamedTuple):
    """An auction as the list of the own ones shows it, or as its `post_ok` alone names it."""

    record: Stored
    goods: _Goods
    units: int | None
    unit: int | None
    bid: int | None
    end: int
    ts: int  # of the look at the list, 0 without one


def _announced(source: Source, ok: Stored) -> _Look | None:
    """An auction of which nothing but the `post_ok` is known: one unit, for 24 hours."""
    goods = _goods(source, ok.data)
    if goods.item is None:
        return None
    units = None if goods.item in source.catalogue.commodities else 1
    return _Look(ok, goods, units, ok.data.get("unit") or None, None, ok.ts + DAY, 0)


def _looks(reading: Reading) -> dict[int, _Look]:
    """The first look at every auction that was running then."""
    first: dict[int, tuple[Stored, _Goods]] = {}
    sold: defaultdict[tuple[str, int, int], list[Stored]] = defaultdict(list)
    for r in reading.records:
        if r.kind != "own":
            continue
        if r.data["sold"]:
            sold[r.db, r.session, r.data["id"]].append(r)
        elif (goods := _goods(reading.source, r.data)).item is not None:
            first.setdefault(r.data["id"], (r, goods))
    looks = {}
    for number, (r, goods) in first.items():
        # Units that were sold just before: their letters are still on the way.
        beside = (s for s in sold[r.db, r.session, number] if abs(s.ts - r.ts) <= LOOK)
        units = r.data["qty"] + sum(s.data["qty"] for s in beside)
        unit, bid = r.data.get("price") or None, r.data.get("bid") or None
        end = r.ts + min(r.data.get("left", DAY), DAY)
        looks[number] = _Look(r, goods, units, unit, bid, end, r.ts)
    return looks


# --- posts and their ids -------------------------------------------------------------------


@dataclass(slots=True, eq=False)
class Post:
    """One click on "post", or two when the game asks whether the user means it."""

    data: Mapping[str, Any]
    ts: int
    visit: Visit | None
    goods: _Goods
    deposit: int | None  # of the whole post for a commodity, else of one piece
    last: int  # its newest sign of life
    asked: bool = False
    confirmed: bool = False
    refused: bool = False
    ended: int | None = None  # when the window closed or a `post_no` came
    ids: int = 0

    @property
    def unit(self) -> int | None:
        return self.data.get("unit") or None

    @property
    def units(self) -> int:
        """Of each auction: a commodity is posted as one, of other goods every piece alone."""
        return self.data["qty"] if self.data.get("com") else 1

    @property
    def meant(self) -> bool:
        """The game did not ask, or the user said yes. Otherwise nothing was posted."""
        return self.asked == self.confirmed

    @property
    def missing(self) -> int:
        """Units for which no id has come."""
        return int(self.data["qty"]) - self.ids * self.units

    def waits(self, ts: int) -> bool:
        """Can an id of this moment be its own? The answer to the last click may come late."""
        late = self.ended is not None and ts - self.ended > LATE
        return self.meant and not late and ts - self.last <= WAIT

    def is_in(self, look: _Look) -> bool:
        """Can the auction in the list be one of this post? One with a starting bid only has no
        price there, and before the first bid perhaps nothing at all [A9]."""
        silent = look.unit is None and look.bid is None
        price = silent or look.unit == self.unit
        return price and (self.goods.item is None or self.goods.same(look.goods))


class _Posts:
    """The posts of a character, and which of them got which id."""

    def __init__(self, reading: Reading) -> None:
        self.reading = reading
        self.all: list[Post] = []
        self.created: dict[int, tuple[Stored, Post | None]] = {}  # auction -> `post_ok`, post
        self.waiting: list[Post] = []  # posts that miss ids, the oldest first
        self.question: int | None = None  # a `post_ask` whose post has not come yet
        session: tuple[str, int] | None = None
        for r in reading.records:
            if (r.db, r.session) != session:
                self.waiting, self.question, session = [], None, (r.db, r.session)
            if r.kind == "close":  # what the player did not confirm by now was not posted
                self.waiting, self.question = self._ready(r.ts), None
                for post in self.waiting:
                    post.ended = post.ended or r.ts
            elif r.kind == "post" and "qty" in r.data:
                self._post(r)
            elif r.kind == "post_ask":
                self._ask(r.ts)
            elif r.kind == "post_yes" and "qty" in r.data:
                self._confirm(r)
            elif r.kind == "post_ok":
                self._create(r)
            elif r.kind == "post_no":  # like an id it can come after the window has closed
                running = (p for p in self._ready(r.ts) if p.ended is None or not p.refused)
                if stopped := next(running, None):
                    stopped.refused, stopped.ended = True, stopped.ended or r.ts
            elif r.kind == "refused":
                self._refuse(r.ts)
        self.same: defaultdict[_Same, list[Post]] = defaultdict(list)
        for post in self.all:
            if post.meant:
                self.same[post.goods.item, post.unit].append(post)
        for posts in self.same.values():
            posts.sort(key=attrgetter("last"))

    def correct(self, looks: Mapping[int, _Look]) -> None:
        """The ids of two quick posts can be mixed up. One that the list, or its `post_ok`, shows
        with the goods and the price of another post goes there. An id of that post which nothing
        confirms takes the free place."""
        shown = {
            number: looks.get(number) or _announced(self.reading.source, ok)
            for number, (ok, _) in self.created.items()
        }
        loose: defaultdict[Post, dict[int, None]] = defaultdict(dict)  # ids that nothing confirms

        def put(number: int, post: Post) -> None:
            self.created[number] = self.created[number][0], post
            look = shown[number]
            if look is None or not post.is_in(look):
                loose[post][number] = None

        for number, (_, post) in self.created.items():
            if post:
                put(number, post)
        for number, look in shown.items():
            ok, post = self.created[number]
            if post is None or look is None or post.is_in(look):
                continue
            if real := self._nearest(look, ok.ts):
                del loose[post][number]
                put(number, real)
                if loose[real]:
                    put(loose[real].popitem()[0], post)

    def _nearest(self, look: _Look, ts: int) -> Post | None:
        """The post that can really have got the id at `ts`."""
        posts = self.same.get((look.goods.item, look.unit), [])
        at = bisect_left(posts, ts, key=attrgetter("last"))
        near = [p for p in posts[max(0, at - NEAR) : at + NEAR] if p.goods.same(look.goods)]
        best = min(near, key=lambda p: abs(p.last - ts), default=None)
        return best if best and abs(best.last - ts) <= MIXED else None

    def _ready(self, ts: int) -> list[Post]:
        return [p for p in self.waiting if p.waits(ts)]

    def _post(self, r: Stored) -> Post:
        visit = self.reading.visits.during.get(r.id)
        goods = _goods(self.reading.source, r.data)
        post = Post(r.data, r.ts, visit, goods, r.data.get("dep"), last=r.ts)
        if self.question is not None and r.ts - self.question <= ASKED:
            post.asked, self.question = True, None
        self.all.append(post)
        self.waiting.append(post)
        del self.waiting[:-MANY]
        return post

    def _ask(self, ts: int) -> None:
        running = (p for p in reversed(self.waiting) if p.ended is None and not p.ids)
        newest = next((p for p in running if not p.asked and ts - p.ts <= ASKED), None)
        if newest:
            newest.asked = True
        else:
            self.question = ts

    def _confirm(self, r: Stored) -> None:
        """The second click, which names the same goods again. Alone it is a post too."""
        asked = (p for p in reversed(self.waiting) if not p.meant)
        post = next((p for p in asked if _clicked(p.data) == _clicked(r.data)), None)
        if post is None:
            post = self._post(r)
            post.asked = True
        post.confirmed, post.last = True, r.ts
        post.goods = post.goods.otherwise(_goods(self.reading.source, r.data))
        if post.deposit is None:
            post.deposit = r.data.get("dep")

    def _create(self, r: Stored) -> None:
        goods, unit = _goods(self.reading.source, r.data), r.data.get("unit") or None

        def misfit(p: Post) -> tuple[bool, bool, bool]:
            other = not p.goods.same(goods)
            return other, other or p.unit != unit, p.refused

        post = min(self._ready(r.ts), key=misfit, default=None)  # the oldest of the best
        if post and goods.item and post.goods.item not in (None, goods.item):
            # `correct` puts it right when such goods were posted just before. Else they went past
            # our hook [A2].
            lately = (p for p in self.all[-MANY:] if r.ts - p.last <= MIXED)
            if not any(p.goods.same(goods) for p in lately):
                post = None
        if post:
            post.ids, post.last = post.ids + 1, r.ts
            post.goods = post.goods.otherwise(goods)
            if not post.missing:
                self.waiting.remove(post)
        self.created[r.data["id"]] = r, post

    def _refuse(self, ts: int) -> None:
        """Marks the post that the error is most likely about."""
        fresh = (p for p in self._ready(ts) if not p.ids and ts - p.last <= REFUSED)
        post = next((p for p in fresh if not p.refused), None)
        if post:
            post.refused = True


type _Same = tuple[int | None, int | None]  # item and price: such posts can be mixed up


def _clicked(data: Mapping[str, Any]) -> tuple[Any, ...]:
    """What the player chose, as both clicks name it."""
    return tuple(data.get(name) for name in ("com", "qty", "unit", "dur"))
