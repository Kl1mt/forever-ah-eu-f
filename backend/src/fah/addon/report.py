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
from dataclasses import replace
from datetime import UTC, datetime
from math import inf
from typing import Any

from fah.addon.auctions import LATE, Post, posted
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
    Reading,
    Reason,
    Session,
    Source,
    Stored,
    read_link,
    stored,
)
from fah.addon.purchases import purchases
from fah.addon.where import HOUSE_NAMES, house_of_letter
from fah.alerts.channels import gold

HOUSES = {ALLIANCE: "Alliance", HORDE: "Horde", BLACKWATER: "Blackwater", None: "house not known"}
MOST = 30  # lines below a count
NOTHING = "nothing to report: there is no record of a character that counts here"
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


def verdict(equal: int, different: int) -> str:
    """Two zeros would read like a proof."""
    return f"{equal} equal, {different} different" if equal or different else "nothing to compare"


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
    lines: dict[str, list[tuple[int, str, str, int]]] = {kind: [] for kind in TITLES}
    for kind, ts, who, text, times in _lines(source, found):
        lines[kind].append((ts, who, text, times))
    yield "all times are UTC"
    for kind, title in TITLES.items():
        yield f"{title}: {sum(times for *_, times in lines[kind])}"
        for ts, who, text, times in sorted(lines[kind]):
            yield f"  {when(ts)}  {who}: {f'{times} times ' if times > 1 else ''}{text}"


def _lines(source: Source, found: Interpretation) -> Iterator[tuple[str, int, str, str, int]]:
    """Kind, time, character and text of what is listed, and how many are alike."""
    readings = [read(source, guid) for guid in source.records]
    seen, called = _seen(found, readings), _called(source)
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
                    text += f", {seen[p.key]}"
                elif p.kind == "sale":
                    text += f", cut {gold(row.cut)}"
                yield p.kind, p.ts, names[p.guid], text, 1
    for n in found.notes:
        if n.kind in TITLES:
            money = f", {gold(n.total)}" if n.total else ""
            text = f"{goods(n.qty, n.sku, n.name)}{money}, {REASONS[n.reason]}"
            yield n.kind, n.ts, names[n.guid], text, 1
    for guid, own in found.auctions.items():
        alike: defaultdict[tuple[str | None, str], list[int]] = defaultdict(list)
        for a in own:  # of goods that do not stack every piece is an auction
            text = f"{goods(a.units, a.sku, a.name)}, {_posting(a, source.now)}"
            alike[a.visit.id if a.visit else None, text].append(a.posted)
        for (_, text), times in alike.items():
            yield "posting", times[0], names[guid], text, len(times)
    for reading in readings:
        for post in posted(reading):
            if post.missing:
                text = goods(post.units, post.goods.sku, post.goods.name)
                text += f", {_price(post.unit, post.data.get('bid'))}, {_without_id(post)}"
                yield "posting", post.ts, reading.who.name, text, post.missing // post.units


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


def _posting(a: Auction, now: int) -> str:
    rest = f" ({a.left} left)" if 0 < a.left < (a.units or 0) else ""
    return (
        f"{_price(a.unit, a.bid)}, {HOUSES[a.house]}, {_lasts(_hours(a))}, "
        f"deposit {gold(a.deposit)}, {outcome(a, now)}{rest}"
    )


def _price(unit: int | None, bid: int | None) -> str:
    start = f"from {gold(bid)}, " if bid else ""
    return start + (f"at {gold(unit)}" if unit or not bid else "without a buyout")


# --- how the records fit together ----------------------------------------------------------


def head(source: Source, missing: int) -> Iterator[str]:
    """What the report about stored records rests on, as `describe` tells it of a file. `missing`:
    records that were written and never came."""
    times = [r.ts for mine in source.records.values() for r in mine if r.line < 2]
    yield f"records: {len(times)}, {when(min(times))} to {when(max(times))} UTC; missing: {missing}"


def counts(source: Source, found: Interpretation) -> Iterator[str]:
    """The first part of the report (spec 13 section 7). `found` is made as if nothing had been
    booked and with every unknown house asked: else it says what is still open, not what the
    addon saw."""
    readings = [read(source, guid) for guid in source.records]
    records = [r for reading in readings for r in reading.records]
    mine = {guid for guid, who in source.characters.items() if who.include}
    others = {session.guid for session in source.sessions.values()} - mine
    yield (
        f"characters: {sum(map(bool, source.records.values()))};"
        f" others, whose records do not count here: {len(others)}"
    )
    bought = Counter(_seen(found, readings).values())
    bought.update(REASONS[n.reason] for n in found.notes if n.kind == "purchase")
    yield f"purchases: {tally(bought)}"
    yield from _posts(readings)
    yield from _own_auctions(found, source.now)
    costs = Counter(_cost(r.data.get("cost")) for r in records if r.kind == "cancel")
    yield f"cancellations: {tally(costs)}"
    yield from _houses(readings, found)
    sessions = {(r.db, r.session) for r in records}
    ended = {(r.db, r.session) for r in records if r.kind == "end"}
    yield f"sessions: {len(ended)} with an end, {len(sessions - ended)} without"
    yield from _vendor_prices(source.catalogue.vendor_sell, merchants(records))
    errors = Counter(
        f"{r.data.get('where', '?')}: {r.data.get('text', '?')}"
        for r in records
        if r.kind == "error"
    )
    yield f"errors, at most 20 a session: {errors.total()}"
    yield from some([f"{n} x {text}" for text, n in errors.most_common()])


def quotes(readings: Iterable[Reading]) -> dict[str, int]:
    """What the game named for each purchase that was seen, by the record of its answer. An entry
    has the total of its letters instead, once they are here."""
    out: dict[str, int] = {}
    for reading in readings:
        seen, _ = purchases(replace(reading, letters=()))
        out |= {p.records[0]: p.rows[0].total for p in seen.proposals}
        out |= {n.key.removeprefix("purchase:"): n.total for n in seen.notes if n.reason == "item"}
    return out


def _seen(found: Interpretation, readings: Sequence[Reading]) -> dict[str, str]:
    """Where each purchase was seen, by the key of its entry."""
    named = quotes(readings)
    bids: defaultdict[tuple[str, int | None, int], list[int]] = defaultdict(list)
    for reading in readings:
        for r in reading.records:
            # one at the buyout buys at once, and then it was seen live
            if r.kind == "bid" and r.data["amount"] < r.data.get("buyout", inf):
                sku = reading.source.catalogue.sku_of(r.data.get("item"), r.data.get("link"))
                bids[reading.who.guid, sku, r.data["amount"]].append(r.ts)
    out = {}
    for p in found.proposals:
        if p.kind != "purchase":
            continue
        [row] = p.rows
        if p.seen:
            mine = bids[p.guid, row.sku, row.total]
            won = bool(mine) and mine[0] <= p.ts
            if won:
                del mine[0]  # it wins once
            out[p.key] = "won with a bid" if won else "in letters alone"
        elif p.shown is not None:
            out[p.key] = f"live and {'partly in letters' if p.shown else 'in no letter yet'}"
        else:
            same = sum(named.get(r, 0) for r in p.records) == row.total
            out[p.key] = "live and in letters" + ("" if same else " that say otherwise")
    return out


def _posts(readings: Sequence[Reading]) -> Iterator[str]:
    """Goods that do not stack become one auction a piece, and each of them gets an id [A5]."""
    posts = [post for reading in readings for post in posted(reading)]
    several = [post for post in posts if post.data["qty"] > post.units]
    ids = late = 0
    for reading in readings:
        closed = -inf
        for r in reading.records:
            if r.kind in ("open", "close"):
                closed = r.ts if r.kind == "close" else -inf
            elif r.kind == "post_ok":
                ids += 1
                late += r.ts - closed <= LATE
    yield f"posts: {tally(Counter(map(_ids, posts)))}"
    yield f"  of several pieces: {tally(Counter(map(_ids, several)))}"
    yield (
        f"  ids: {ids}, without a post: {ids - sum(post.ids for post in posts)},"
        f" up to {LATE} s after the window had closed: {late}"
    )


def _ids(post: Post) -> str:
    if not post.missing:
        return "with all ids"
    return "with some ids" if post.ids else _without_id(post)


def _without_id(post: Post) -> str:
    return "refused" if post.refused else "without an id"


def _own_auctions(found: Interpretation, now: int) -> Iterator[str]:
    kinds: defaultdict[int, Counter[str]] = defaultdict(Counter)
    for own in found.auctions.values():
        for a in own:
            kinds[_hours(a)][outcome(a, now)] += 1
    for hours, outcomes in sorted(kinds.items()):
        yield f"own auctions, {_lasts(hours)}: {tally(outcomes)}"


def _hours(a: Auction) -> int:
    """How long it was put up for, 0 when its `post` was not recorded."""
    return (a.end - a.posted) // 3600 if a.recorded else 0


def _lasts(hours: int) -> str:
    return f"{hours} h" if hours else "posted without a record"


def outcome(a: Auction, now: int) -> str:
    """As the letters tell it. Of several alike they do not say which one was sold."""
    if a.units is not None and not a.left and not a.returned:
        return "sold"
    if a.cancelled is not None and (a.returned or a.gone):  # the server can refuse it
        return "cancelled"
    if a.returned:
        return "expired"
    return "running" if a.end > now else "ended with no letter yet"


def _cost(copper: int | None) -> str:
    """What the game names for a cancellation [A29]."""
    if copper is None:
        return "at a cost not known"
    return "at a cost" if copper else "at no cost"


def _houses(readings: Sequence[Reading], found: Interpretation) -> Iterator[str]:
    """Which rule of section 2 found the houses, and the senders that no rule knows."""
    asked = {
        record: any(q.what == "house" for q in p.questions)
        for p in found.proposals
        for record in p.records
    }
    letters = [(m, reading.who.home) for reading in readings for m in reading.letters]
    rules = Counter(_rule(m, home, asked.get(m.first.id)) for m, home in letters)
    # Only the auction house writes an invoice, so none of these can be the name of a player.
    senders = Counter(m.data.get("from", "without a name") for m, _ in letters if "type" in m.data)
    strangers = Counter({name: n for name, n in senders.items() if name not in HOUSE_NAMES})
    visits = Counter(HOUSES[v.house] for reading in readings for v in reading.visits.visits)
    yield f"houses of visits: {tally(visits)}"
    yield f"houses of letters: {tally(rules)}"
    yield f"senders of invoices that are none of the houses: {tally(strangers)}"


def _rule(m: Letter, home: int, asked: bool | None) -> str:
    """`asked`: whether the entry of the letter asks for its house, None without an entry."""
    if m.data.get("from") in HOUSE_NAMES:
        return "by the sender"
    if house_of_letter(m.data, home) is not None:
        return "by the cut"
    if asked is None:
        return "not needed"
    return "not known" if asked else "by the auction or the visit"


def merchants(records: Iterable[Stored]) -> dict[int, set[int]]:
    """What merchants paid for one of each item."""
    paid: defaultdict[int, set[int]] = defaultdict(set)
    for r in records:
        if r.kind == "shop":
            item, _, _, sell, *_ = r.data["row"]
            if item and sell:
                paid[item].add(sell)
    return paid


def _vendor_prices(known: Mapping[int, int], paid: Mapping[int, set[int]]) -> Iterator[str]:
    """What merchants paid against the price in the item data, which is wrong for some [A19]."""
    prices = [(item, sell) for item in sorted(paid) for sell in sorted(paid[item])]
    others = [
        f"item {item}: {gold(sell)}, in the item data {gold(known[item])}"
        for item, sell in prices
        if item in known and sell != known[item]
    ]
    unknown = sum(item not in known for item, _ in prices)
    result = verdict(len(prices) - unknown - len(others), len(others))
    yield f"prices of merchants against the item data: {result}; without a price there: {unknown}"
    yield from some(others)
