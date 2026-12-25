"""What the auction house takes (spec 13 section 7, "Report"): the deposits that the game names
against the formula of spec 05 section 3, and the gold that left the purse at each visit against
what the records say was paid there.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from itertools import chain

import psycopg

from fah.addon.auctions import LASTS, posted
from fah.addon.letters import read
from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    HORDE,
    Interpretation,
    Reading,
    Source,
    Stored,
)
from fah.addon.report import HOUSES, some, tally, when
from fah.alerts.channels import gold
from fah.strategy import fees

MULTIPLIER = {ALLIANCE: 1, HORDE: 1, BLACKWATER: 5}  # `house.deposit_mult`; a file has no table
LINEN_CLOTH, PROBED = 2589, 1_000  # of so many the addon asks the deposit at every visit
# Seconds. The game tells of the gold a moment after the click that cost it. When a visit ends
# sooner than this after its last click, the addon may have missed it.
QUIET = 2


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


def lines(source: Source, found: Interpretation) -> Iterator[str]:
    """A saved file has no vendor prices: then nothing is compared with the formula."""
    readings = [read(source, guid) for guid in source.records]
    yield from _named(source.catalogue.vendor_sell, readings)
    yield from _probed(source.catalogue.vendor_sell.get(LINEN_CLOTH), readings)
    yield from _purse(readings, found)


# --- the formula ---------------------------------------------------------------------------


def _named(vendor_sell: Mapping[int, int], readings: Iterable[Reading]) -> Iterator[str]:
    """What the game named at each posting. Goods that do not stack become one auction a piece,
    and each deposit is rounded by itself [A6]: of these it names that of one piece."""
    equal: Counter[tuple[int, int]] = Counter()  # by house and hours, as the next two
    different: Counter[tuple[int, int]] = Counter()
    texts: defaultdict[tuple[int, int], dict[int, str]] = defaultdict(dict)  # one for each item
    left_out: Counter[str] = Counter()
    for post in chain.from_iterable(map(posted, readings)):
        house = post.visit.house if post.visit else None
        lasts = LASTS.get(post.data.get("dur", 0))
        item = post.goods.item
        price = vendor_sell.get(item) if item else None
        if post.deposit is None or lasts is None:
            left_out["without a deposit or a duration"] += 1
            continue
        if house is None:
            left_out["house not known"] += 1
            continue
        if item is None or price is None:
            left_out["vendor price not known"] += 1
            continue
        right = fees.deposit(price, post.units, lasts // 60, MULTIPLIER[house])
        if post.deposit == right:
            equal[house, lasts // 3600] += 1
            continue
        different[house, lasts // 3600] += 1
        texts[house, lasts // 3600].setdefault(
            item,
            f"{post.units} x {post.goods.name or '?'} (item {item}), vendor price {gold(price)}:"
            f" formula {gold(right)}, game {gold(post.deposit)}",
        )
    for house, hours in sorted(equal.keys() | different.keys()):
        yield (
            f"deposits, {HOUSES[house]}, {hours} h: {equal[house, hours]} equal,"
            f" {different[house, hours]} different"
        )
        yield from some([*texts[house, hours].values()])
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
            f"deposit of 1,000 Linen Cloth, {HOUSES[house]}: {_hours(probe)}; {verdict};"
            f" visits: {visits}"
        )


def _hours(deposits: Sequence[int | None]) -> str:
    each = zip(LASTS.values(), deposits, strict=True)
    return ", ".join(f"{lasts // 3600} h {gold(copper)}" for lasts, copper in each)


# --- the purse -----------------------------------------------------------------------------


def _purse(readings: Iterable[Reading], found: Interpretation) -> Iterator[str]:
    """Where the two differ the addon has missed something, or the game took another price than it
    had named."""
    bought = {p.key: sum(row.total for row in p.rows) for p in found.proposals}
    bought |= {n.key: n.total for n in found.notes if n.reason == "item"}
    equal = 0
    different: list[str] = []
    left_out: Counter[str] = Counter()
    for reading in readings:
        paid = _paid(reading, bought)
        purse: defaultdict[str, list[int | None]] = defaultdict(list)  # by visit, as `newest`
        newest: dict[str, int] = {}  # record, those of the gold and of the end left out
        for r in reading.records:
            if visit := reading.visits.during.get(r.id):
                if r.kind in ("open", "gold"):
                    purse[visit.id].append(r.data.get("gold"))
                if r.kind not in ("gold", "close", "end"):
                    newest[visit.id] = r.ts
        for visit in reading.visits.visits:
            before, after = purse[visit.id][0], purse[visit.id][-1]
            here = paid[visit.id]
            if before is None or after is None:
                left_out["gold not known"] += 1
            elif (left := before - after) == here.total():
                equal += left > 0  # a visit without a payment proves nothing
            elif visit.end - newest[visit.id] < QUIET:
                left_out["closed right after the last click"] += 1
            else:
                names = ", ".join(f"{name} {gold(n)}" for name, n in here.items() if n)
                different.append(
                    f"{when(visit.start)} UTC, {HOUSES[visit.house]}: purse {gold(left)},"
                    f" records {gold(here.total())} ({names or 'no payment'})"
                )
    yield (
        f"gold paid at each visit, purse against records: {equal} equal, {len(different)} different"
    )
    yield from some(different)
    yield f"  not compared: {tally(left_out)}"


def _paid(reading: Reading, bought: Mapping[str, int]) -> defaultdict[str, Counter[str]]:
    """What was paid at each visit, as the records have it."""
    paid: defaultdict[str, Counter[str]] = defaultdict(Counter)
    at_buyout: dict[int, int] = {}  # auction -> bid
    for r in reading.records:
        visit = reading.visits.during.get(r.id)
        if visit is None:
            continue
        here = paid[visit.id]
        if r.kind == "buy_ok":
            here["purchases"] += bought.get(f"purchase:{r.id}", 0)
        elif r.kind == "bid":
            amount, buyout = r.data["amount"], r.data.get("buyout")
            if buyout and amount >= buyout:  # it buys when the answer comes, or costs nothing
                at_buyout[r.data["id"]] = amount
            else:
                here["bids"] += amount
        elif r.kind == "bid_ok":
            here["purchases"] += at_buyout.pop(r.data["id"], 0)
        elif r.kind == "cancel":
            here["cancelling"] += r.data.get("cost", 0)
    for post in posted(reading):
        if post.visit and post.deposit:
            paid[post.visit.id]["deposits"] += post.deposit * post.ids
    return paid
