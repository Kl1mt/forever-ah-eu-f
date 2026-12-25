"""The auction letters of a character, each of them once (spec 13 sections 3.2, 3.5 and 4).

The addon knows a letter again that its own file has recorded. A second computer, or a file that
was put back, records it once more, and nothing in a letter tells: the game gives it no number.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right, insort
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from math import inf
from operator import attrgetter
from typing import Any, NamedTuple

from fah.addon.model import DAY, Letter, Reading, Session, Source, Stored, read_link
from fah.addon.where import visits_of

LIFE = 30 * DAY  # a letter tells how much of it is left [A13]
APART = 10  # seconds between the ends of life of one letter, as two files tell them
# Equal letters of one moment that are compared, each with each. A mailbox shows 100 at once [A25];
# without a bound a file made by hand would keep the server busy for hours, or take all its memory.
MANY = 200

INVOICES = {"buyer": "won", "seller": "sold", "seller_temp_invoice": "unpaid"}

Place = tuple[str, int]  # a session: file and number
Content = tuple[Any, ...]


def read(source: Source, guid: str) -> Reading:
    """The records of a character with its visits and letters."""
    who = source.characters[guid]
    records = source.records.get(guid, ())
    letters = [_letter(source, looks) for looks in _once(source, records)]
    letters.sort(key=lambda m: (m.at, m.first.place))
    return Reading(source, who, records, visits_of(records, who.home), letters)


def units_of(letter: Letter) -> int:
    """The units a letter names, and if it names none those that lie in it."""
    return letter.data.get("count") or letter.inside


def name_inside(letter: Letter) -> str | None:
    """What the goods in a letter are called."""
    return next((name for *_, name in letter.data.get("att", ()) if name), None)


def about(letter: Letter) -> str | None:
    """`won`, `sold`, `unpaid` (the money is still on its way), `outbid`, or that goods came back:
    `expired`, `cancelled`, or `returned` when the text is that of another letter [A15]. Without
    an invoice the subject tells it."""
    text, inside = letter.data.get("name"), name_inside(letter)
    if text and inside and text != inside:
        return "returned"
    invoice = letter.data.get("type")
    return INVOICES.get(invoice) if invoice else letter.data.get("what")


def goods_of(source: Source, item: int | None, link: str | None) -> tuple[int | None, int | None]:
    """Item and sku of goods as a record names them."""
    sku = source.catalogue.sku_of(item, link)
    if item is None and link is not None:
        item, _ = read_link(link) or (None, "")
    return item, sku


def copies(source: Source, letter: Letter) -> dict[str, str]:
    """The undecided looks at a letter that is decided, each with a decided one (4)."""
    known = next((i for i in letter.ids if i in source.decisions), None)
    if known is None:
        return {}
    return {i: known for i in letter.ids if i not in source.decisions}


def _letter(source: Source, looks: Sequence[Stored]) -> Letter:
    first = looks[0]
    slots = [s for s in first.data.get("att", ()) if s[0] is not None or s[1] is not None]
    item, link = slots[0][:2] if slots else (None, None)
    item, sku = goods_of(source, item, link)
    if sku is None and link is None:
        item = None  # nobody can tell which variant it was
    return Letter(
        first=first,
        ids=[look.id for look in looks],
        at=int(_end(first) - LIFE + 0.5),
        seen=min(look.ts for look in looks),
        item=item,
        sku=sku,
        inside=sum(units or 0 for _, _, units, _ in slots),
    )


# --- one letter, several looks -------------------------------------------------------------


class _Viewer(NamedTuple):
    """A session that shows letters. It knows those of its file that lie on its chain of `prev`:
    they are numbered so that whatever comes from a session starts inside its span. So no chain
    is followed twice, however long a file made by hand makes it."""

    locale: str | None
    start: int
    end: int
    # The header of this session is missing on the chain: it is older than 80 days, or was never
    # written. It and all before it count as known. 0: none is missing.
    gone: int


@dataclass(slots=True)
class _Kept:
    """A letter, and what decides whether a later session can have seen it too."""

    end: float
    locale: str | None
    seen: float = inf  # when a look first showed it
    taken: float = inf  # when it was taken out of the mailbox, if a record says so
    looks: list[Stored] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)  # sorted; none lies in another
    first: dict[str, int] = field(default_factory=dict)  # the first session in each file

    def add(self, look: Stored, viewer: _Viewer, taken: Mapping[str, int]) -> None:
        self.looks.append(look)
        self.seen = min(self.seen, look.ts)
        self.taken = min(self.taken, taken.get(look.id, inf))
        self.first.setdefault(look.db, look.session)
        if not self.is_known(viewer):
            insort(self.spans, (viewer.start, viewer.end))

    def is_in(self, look: Stored, viewer: _Viewer, taken: Mapping[str, int]) -> bool:
        """Can this look, of equal content and the same moment, have shown the letter?"""
        if self.taken < look.ts or taken.get(look.id, inf) < self.seen:
            return False
        other_language = viewer.locale and self.locale and viewer.locale != self.locale
        if not other_language and look.data.get("name") != self.looks[0].data.get("name"):
            return False
        if look.data.get("part"):
            # The addon compares a letter with those it knows once it has loaded, and this one was
            # gone before that. One that was seen to be taken itself is another letter.
            return self.taken == inf
        return self.first.get(look.db, inf) > viewer.gone and not self.is_known(viewer)

    def is_known(self, viewer: _Viewer) -> bool:
        """Has a session on the chain of this one shown the letter?"""
        nearest = bisect_right(self.spans, (viewer.start, inf)) - 1
        return nearest >= 0 and viewer.start < self.spans[nearest][1]


_by_end = attrgetter("end")


def _end(look: Stored) -> float:
    return float(look.data["seen"] + look.data["left"] * DAY)


def _content(look: Stored) -> Content:
    """What all looks at one letter have in common. Not the name: it depends on the language of
    the client."""
    data = look.data
    fields = ("type", "what", "count", "bid", "buyout", "dep", "cut")
    text = tuple(data.get(name) for name in fields)
    if data.get("type"):
        return text
    slots = data.get("att", ())
    goods = [((link and read_link(link)) or (item, ""), units) for item, link, units, _ in slots]
    return *text, *sorted(goods, key=repr)


def _viewers(sessions: Mapping[Place, Session], show: Iterable[Place]) -> dict[Place, _Viewer]:
    """`show`: the sessions that show letters of one character. The answer has those on their
    chains as well."""
    before: dict[Place, Place] = {}  # the last one it knows
    gone: dict[Place, int] = {}  # each session after the one it comes from
    for me in show:
        way = [me]
        while (at := way[-1]) not in gone:
            header = sessions.get(at)
            if header is None or not header.prev or header.prev >= at[1]:
                gone[at] = 0 if header else at[1]
            else:
                way.append((at[0], header.prev))
        for earlier, later in pairwise(reversed(way)):
            before[later], gone[later] = earlier, gone[earlier]
    size = dict.fromkeys(gone, 1)  # with all that come from it
    for me in reversed(gone):
        if me in before:
            size[before[me]] += size[me]
    out: dict[Place, _Viewer] = {}
    free: dict[Place | None, int] = {None: 0}  # where the next one that comes from it starts
    for me in gone:
        start = free[before.get(me)]
        free[before.get(me)] += size[me]
        free[me] = start + 1
        header = sessions.get(me)
        out[me] = _Viewer(header.locale if header else None, start, start + size[me], gone[me])
    return out


def _once(source: Source, records: Iterable[Stored]) -> list[list[Stored]]:
    """The looks at each letter, the first one in front. The sessions are read one after the
    other: what one shows can be a letter that an earlier one has shown, unless it knows it."""
    taken: dict[str, int] = {}
    shown: dict[Place, dict[Content, list[Stored]]] = {}
    for r in records:
        if r.kind == "taken":
            taken.setdefault(f"{r.db}-{r.data['of']}", r.ts)
        elif r.kind == "letter":
            shown.setdefault((r.db, r.session), {}).setdefault(_content(r), []).append(r)
            if r.data.get("part"):  # it was written because it was taken before it had loaded
                taken[r.id] = r.ts
    kept: dict[Content, list[_Kept]] = {}  # sorted by their ends
    viewers = _viewers(source.sessions, shown)
    for place in sorted(shown, key=lambda place: (place[1], place[0])):
        viewer = viewers[place]
        for content, looks in shown[place].items():
            there = kept.setdefault(content, [])
            again = _again(looks, there, viewer, taken)
            for look in looks:
                letter = again.get(look.id)
                if letter is None:
                    letter = _Kept(_end(look), viewer.locale)
                    insort(there, letter, key=_by_end)
                letter.add(look, viewer, taken)
    return [letter.looks for letters in kept.values() for letter in letters]


def _again(
    looks: Iterable[Stored], there: Sequence[_Kept], viewer: _Viewer, taken: Mapping[str, int]
) -> dict[str, _Kept]:
    """Those of the looks that show a letter which is there already: the closest ends first, each
    look and each letter once."""
    near = []
    for look in sorted(looks, key=_end):
        end = _end(look)
        first = bisect_left(there, end - APART, key=_by_end)
        near.append((look, end, first, bisect_right(there, end + APART, first, key=_by_end)))
    out: dict[str, _Kept] = {}
    if sum(last - first for *_, first, last in near) <= MANY * min(len(near), MANY):
        pairs = sorted(
            (abs(end - there[j].end), i, j)
            for i, (look, end, first, last) in enumerate(near)
            for j in range(first, last)
            if there[j].is_in(look, viewer, taken)
        )
        used = set()
        for _, i, j in pairs:
            look = near[i][0]
            if look.id not in out and j not in used:
                out[look.id] = there[j]
                used.add(j)
        return out
    j = 0  # too many to compare them all: one after the other, in the order of their ends
    for look, _, first, last in near:
        j = max(first, j)
        last = min(last, j + MANY)
        while j < last and not there[j].is_in(look, viewer, taken):
            j += 1
        if j < last:
            out[look.id] = there[j]
            j += 1
    return out
