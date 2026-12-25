"""What the addon recorded, as text (`fah addon-check`).

`describe` and `lists` need no more than a saved file: the user compares them with what they did
in the game and with their letters, and a session that builds or checks the addon sees what it
recorded. `counts` shows how well the records fit together, which settles what is only assumed
about the game (docs/plan/FACTS.md section 4b).

The user shows this to others: characters have a number here, and no line has a GUID.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from fah.addon.auctions import Post, posted
from fah.addon.chunks import Part, Record, missing_numbers
from fah.addon.letters import read
from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    HOME,
    HORDE,
    Auction,
    Catalogue,
    Character,
    Interpretation,
    Letter,
    Proposal,
    Reading,
    Reason,
    Session,
    Source,
    Stored,
    read_link,
    stored,
)
from fah.addon.where import HOUSE_NAMES, house_of_letter
from fah.alerts.channels import gold

HOUSES = {ALLIANCE: "Alliance", HORDE: "Horde", BLACKWATER: "Blackwater", None: "house not known"}
MOST = 30  # lines below a count
TITLES = {
    "purchase": "purchases",
    "posting": "postings",
    "sale": "sales",
    "lost": "lost deposits",
}
REASONS: Mapping[Reason, str] = {  # why one of these is not booked
    "item": "item not known",
    "deposit": "deposit not known",
    "unpaid": "not paid out yet",
    "no_quote": "without a quote",
    "no_answer": "without an answer",
    "not_loaded": "taken before the game had loaded it",
}


def when(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:%M:%S")


def tally(counter: Counter[str]) -> str:
    return ", ".join(f"{n} {name}" for name, n in counter.most_common()) or "none"


def some(lines: Sequence[str]) -> Iterator[str]:
    """What stands below a count, and how many more there are."""
    yield from (f"  {line}" for line in lines[:MOST])
    if len(lines) > MOST:
        yield f"  and {len(lines) - MOST} more"


def _numbered(guids: Iterable[str]) -> dict[str, str]:
    """What the lines call each character. `guids`: those of all sessions in the order of time."""
    return {guid: f"character {n}" for n, guid in enumerate(dict.fromkeys(guids), 1)}


# --- a saved file, record by record ---------------------------------------------------------


def _shown(record: Record) -> str:
    fields = " ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in record.data.items())
    return f"{when(record.ts)}  {record.session}-{record.n:<5} {record.kind:9} {fields}".rstrip()


def describe(parts: Iterable[Part | None], *, records: bool = False) -> Iterator[str]:
    """Lines for the terminal: the sessions with their gaps, the kinds of record, what was
    skipped, what each character holds, and with `records` every record in its order."""
    found: dict[tuple[str, int, int], Record] = {}
    headers: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
    states: dict[str, dict[str, Any]] = {}
    skipped: Counter[str] = Counter()
    versions: set[str] = set()
    intact = damaged = 0
    for part in parts:
        if part is None:
            damaged += 1
            continue
        intact += 1
        versions.add(part.version)
        headers[part.db] |= part.sessions
        states |= part.states
        skipped += part.skipped
        for r in part.records:
            found.setdefault((r.db, r.session, r.n), r)
    ordered = [found[key] for key in sorted(found)]
    times = sorted((number, db) for db, sessions in headers.items() for number in sessions)
    names = _numbered(headers[db][number]["guid"] for number, db in times)

    yield f"parts: {intact} read, {damaged} damaged; addon {', '.join(sorted(versions)) or '-'}"
    yield f"records: {len(ordered)}; skipped: {tally(skipped)}"
    yield f"kinds: {tally(Counter(r.kind for r in ordered))}"
    for db, sessions in headers.items():
        numbers: dict[int, list[int]] = defaultdict(list)
        for r in ordered:
            if r.db == db:
                numbers[r.session].append(r.n)
        missing = missing_numbers(sessions, numbers)
        yield f"file {db}: {len(sessions)} sessions"
        for number, header in sorted(sessions.items()):
            gap = f", {missing[number]} missing" if number in missing else ""
            yield (
                f"  {when(number)}  {names[header['guid']]} ({header.get('faction', '?')}, "
                f"{header.get('locale', '?')}): {len(numbers[number])} records{gap}"
            )
        for number in sorted(missing.keys() - sessions.keys()):
            yield f"  {when(number)}  a session without any record here: {missing[number]} missing"
    for guid, state in states.items():
        yield f"holds {names.get(guid, 'a character without a session here')}: " + "; ".join(
            f"{name} at {when(value['t'])}: "
            + (f"{len(value['rows'])} goods" if "rows" in value else f"{value.get('gold')} copper")
            for name, value in state.items()
        )
    if records:
        yield from (_shown(r) for r in ordered)


# --- a saved file, as the import reads it ----------------------------------------------------


def source_of(parts: Iterable[Part], now: int) -> Source:
    """The records of a saved file as if they were those of a user who has booked nothing. Every
    character counts, also one that the import would refuse, and every item that a record names.
    The characters are called as `describe` calls them."""
    told: dict[str, Stored] = {}
    for part in parts:
        for r in stored(part):
            told.setdefault(r.id, r)
    ordered = sorted(told.values(), key=lambda r: r.place)
    heads = [r for r in ordered if r.kind == "session"]
    names = _numbered(h.data["guid"] for h in heads)
    characters = {
        h.data["guid"]: Character(
            guid=h.data["guid"],
            name=names[h.data["guid"]],
            faction=h.data["faction"],
            home=HOME[h.data["faction"]],
            include=True,
            state={},
        )
        for h in heads
        if h.data.get("faction") in HOME
    }
    whose = {(h.db, h.session): h.data["guid"] for h in heads}
    records: dict[str, list[Stored]] = {guid: [] for guid in characters}
    for r in ordered:
        guid = whose[r.db, r.session]
        if r.kind != "session" and guid in records:
            records[guid].append(r)
    return Source(
        now=now,
        since=0,
        home_house=ALLIANCE,
        asks_house=True,
        wallet_ts=0,
        characters=characters,
        sessions={(h.db, h.session): Session.of(h.db, h.session, h.data) for h in heads},
        records=records,
        decisions={},
        links=(),
        trades={},
        catalogue=_catalogue(r for mine in records.values() for r in mine),
    )


def _catalogue(records: Iterable[Stored]) -> Catalogue:
    named = []
    for r in records:
        for item, link, name in _goods(r.data):
            variant = read_link(link) if link is not None else (item, "") if item else None
            if variant:
                named.append((*variant, name, r.kind == "buy" or r.data.get("com")))
    commodities = {item for item, _, _, commodity in named if commodity}
    skus: dict[tuple[int, str], int] = {}
    names: defaultdict[str, set[int]] = defaultdict(set)
    for item, bonus, name, _ in named:
        sku = skus.setdefault((item, "" if item in commodities else bonus), len(skus) + 1)
        if name:
            names[name.lower()].add(sku)
    return Catalogue(
        skus=skus,
        items={sku: item for (item, _), sku in skus.items()},
        commodities=commodities,
        names=names,
        begins={},
        vendor_prices={},
        vendor_sell={},
    )


def _goods(data: Mapping[str, Any]) -> Iterator[tuple[int | None, str | None, str | None]]:
    """Item, link and name of everything that a record names."""
    yield data.get("item"), data.get("link"), data.get("name")
    yield from ((item, link, name) for item, link, _, name in data.get("att", ()))
    if "row" in data:
        item, link, *_ = data["row"]
        yield item, link, None
    yield from ((item, None, None) for item, _ in (*data.get("need", ()), *data.get("back", ())))


def lists(source: Source, found: Interpretation) -> Iterator[str]:
    """Purchases, postings, sales and lost deposits, for the user to compare with the letters in
    the game."""
    lines: dict[str, list[tuple[int, str, str]]] = {kind: [] for kind in TITLES}
    for kind, ts, who, text in _lines(source, found):
        lines[kind].append((ts, who, text))
    yield "all times are UTC"
    for kind, title in TITLES.items():
        yield f"{title}: {len(lines[kind])}"
        for ts, who, text in sorted(lines[kind]):
            yield f"  {when(ts)}  {who}: {text}"


def _lines(source: Source, found: Interpretation) -> Iterator[tuple[str, int, str, str]]:
    """Kind, time, character and text of what is listed."""
    called = _called(source)
    names = {guid: who.name for guid, who in source.characters.items()}

    def goods(units: int | None, sku: int | None, name: str | None) -> str:
        item = "item not known" if sku is None else f"item {source.catalogue.items[sku]}"
        name = name if sku is None else called.get(sku)
        return f"{units or '?'} x {name} ({item})" if name else f"{units or '?'} x {item}"

    for p in found.proposals:
        if p.kind in TITLES:
            for row in p.rows:
                text = f"{goods(row.qty, row.sku, p.name)}, {gold(row.total)}, {HOUSES[row.house]}"
                if p.kind == "purchase":
                    text += f", {_seen(p)}"
                elif p.kind == "sale":
                    text += f", cut {gold(row.cut)}"
                yield p.kind, p.ts, names[p.guid], text
    for n in found.notes:
        if n.kind in TITLES:
            money = f", {gold(n.total)}" if n.total else ""
            text = f"{goods(n.qty, n.sku, n.name)}{money}, {REASONS[n.reason]}"
            yield n.kind, n.ts, names[n.guid], text
    for guid, own in found.auctions.items():
        alike: defaultdict[tuple[str | None, str], list[int]] = defaultdict(list)
        for a in own:  # of goods that do not stack every piece is an auction
            text = f"{goods(a.units, a.sku, a.name)}, {_posting(a)}"
            alike[a.visit.id if a.visit else None, text].append(a.posted)
        for (_, text), times in alike.items():
            often = f"{len(times)} times " if len(times) > 1 else ""
            yield "posting", times[0], names[guid], often + text
    for guid in source.records:
        for post in posted(read(source, guid)):
            if post.missing:
                text = goods(post.missing, post.goods.sku, post.goods.name)
                text += f", {_price(post.unit, post.data.get('bid'))}, {_without_id(post)}"
                yield "posting", post.ts, names[guid], text


def _called(source: Source) -> dict[int, str]:
    """What the records call the goods of each sku."""
    out: dict[int, str] = {}
    for mine in source.records.values():
        for r in mine:
            for item, link, name in _goods(r.data):
                sku = source.catalogue.sku_of(item, link)
                if name and sku is not None:
                    out.setdefault(sku, name)
    return out


def _posting(a: Auction) -> str:
    rest = f" ({a.left} left)" if 0 < a.left < (a.units or 0) else ""
    return (
        f"{_price(a.unit, a.bid)}, {HOUSES[a.house]}, {_lasts(_hours(a))}, "
        f"deposit {gold(a.deposit)}, {outcome(a)}{rest}"
    )


def _price(unit: int | None, bid: int | None) -> str:
    start = f"from {gold(bid)}, " if bid else ""
    return start + (f"at {gold(unit)}" if unit or not bid else "without a buyout")


# --- how the records fit together ----------------------------------------------------------


def counts(source: Source, found: Interpretation) -> Iterator[str]:
    """The first part of the report (spec 13 section 7). `found` is made as if nothing had been
    booked and with every unknown house asked: else it says what is still open, not what the
    addon saw."""
    readings = [read(source, guid) for guid in source.records]
    records = [r for reading in readings for r in reading.records]
    bought = Counter(_seen(p) for p in found.proposals if p.kind == "purchase")
    bought.update(REASONS[n.reason] for n in found.notes if n.kind == "purchase")
    yield f"purchases: {tally(bought)}"
    yield f"posts: {tally(Counter(_ids(p) for reading in readings for p in posted(reading)))}"
    yield from _own_auctions(found)
    yield from _houses(readings, found)
    sessions = {(r.db, r.session) for r in records}
    ended = {(r.db, r.session) for r in records if r.kind == "end"}
    yield f"sessions: {len(ended)} with an end, {len(sessions - ended)} without"
    yield from _vendor_prices(source.catalogue, records)
    errors = Counter(
        f"{r.data.get('where', '?')}: {r.data.get('text', '?')}"
        for r in records
        if r.kind == "error"
    )
    yield f"errors: {errors.total()}"
    yield from some([f"{n} x {text}" for text, n in errors.most_common()])


def _seen(p: Proposal) -> str:
    if p.seen:
        return "in letters alone"
    if p.shown is None:
        return "live and in letters"
    return "live and partly in letters" if p.shown else "live and in no letter yet"


def _ids(post: Post) -> str:
    if not post.missing:
        return "with all ids"
    return "with some ids" if post.ids else _without_id(post)


def _without_id(post: Post) -> str:
    return "refused" if post.refused else "without an id"


def _own_auctions(found: Interpretation) -> Iterator[str]:
    kinds: defaultdict[int, Counter[str]] = defaultdict(Counter)
    for own in found.auctions.values():
        for a in own:
            kinds[_hours(a)][outcome(a)] += 1
    for hours, outcomes in sorted(kinds.items()):
        yield f"own auctions, {_lasts(hours)}: {tally(outcomes)}"


def _hours(a: Auction) -> int:
    """How long it was put up for, 0 when its `post` was not recorded."""
    return (a.end - a.posted) // 3600 if a.recorded else 0


def _lasts(hours: int) -> str:
    return f"{hours} h" if hours else "posted without a record"


def outcome(a: Auction) -> str:
    if a.units is not None and not a.left and not a.returned:
        return "sold"
    if a.cancelled is not None:
        return "cancelled"
    return "expired" if a.returned else "open"


def _houses(readings: Sequence[Reading], found: Interpretation) -> Iterator[str]:
    """Which rule of section 2 found the houses, and the senders that no rule knows."""
    asked = {
        record: any(q.what == "house" for q in p.questions)
        for p in found.proposals
        for record in p.records
    }
    letters = [(m, reading.who.home) for reading in readings for m in reading.letters]
    rules = Counter(_rule(m, home, asked.get(m.first.id)) for m, home in letters)
    senders = Counter(m.data.get("from", "without a name") for m, _ in letters)
    strangers = Counter({name: n for name, n in senders.items() if name not in HOUSE_NAMES})
    visits = Counter(HOUSES[v.house] for reading in readings for v in reading.visits.visits)
    yield f"houses of visits: {tally(visits)}"
    yield f"houses of letters: {tally(rules)}"
    yield f"senders that are none of the houses: {tally(strangers)}"


def _rule(m: Letter, home: int, asked: bool | None) -> str:
    """`asked`: whether the entry of the letter asks for its house, None without an entry."""
    if m.data.get("from") in HOUSE_NAMES:
        return "by the sender"
    if house_of_letter(m.data, home) is not None:
        return "by the cut"
    if asked is None:
        return "not needed"
    return "not known" if asked else "by the auction or the visit"


def _vendor_prices(catalogue: Catalogue, records: Iterable[Stored]) -> Iterator[str]:
    """What merchants paid against the price in the item data, which is wrong for some [A19]."""
    paid = set()
    for r in records:
        if r.kind == "shop":
            item, _, _, sell, *_ = r.data["row"]
            if sell and item in catalogue.vendor_sell:
                paid.add((item, sell))
    others = [
        f"item {item}: {gold(sell)}, in the item data {gold(catalogue.vendor_sell[item])}"
        for item, sell in sorted(paid)
        if sell != catalogue.vendor_sell[item]
    ]
    yield f"prices of merchants: {len(paid)} compared, {len(others)} other than in the item data"
    yield from some(others)
