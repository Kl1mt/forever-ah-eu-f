"""What the auction house takes (spec 13 section 7, "Report"): the deposits that the game names
against the formula of spec 05 section 3, and the gold that left the purse at each visit against
what the game had named there.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from itertools import chain, pairwise

import psycopg

from fah.addon.auctions import LASTS, Post, answered, posted
from fah.addon.letters import read
from fah.addon.model import ALLIANCE, BLACKWATER, HORDE, Reading, Source, Stored
from fah.addon.report import HOUSES, merchants, quotes, some, tally, verdict, when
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


def lines(source: Source) -> Iterator[str]:
    """`source` is as if nothing had been booked. A saved file has no vendor prices: then nothing
    is compared with the formula."""
    readings = [read(source, guid) for guid in source.records]
    posts = list(chain.from_iterable(map(_posts, readings)))
    vendor_sell = source.catalogue.vendor_sell
    paid = merchants(chain.from_iterable(reading.records for reading in readings))
    equal, purse = _purse(readings, posts)
    yield from _named(vendor_sell, paid, posts, equal)
    yield from _probed(vendor_sell.get(LINEN_CLOTH), readings)
    yield from purse


def _posts(reading: Reading) -> list[Post]:
    """Without the ids that came after the window had closed: the addon records gold only while it
    is open."""
    during = reading.visits.during
    records = [r for r in reading.records if r.kind != "post_ok" or r.id in during]
    return posted(replace(reading, records=records))


# --- the formula ---------------------------------------------------------------------------


def _formula(price: int, units: int, lasts: int, house: int) -> int:
    copper = fees.deposit(price, units, lasts // 60, MULTIPLIER[house])
    assert copper is not None  # only without a price
    return copper


def _named(
    vendor_sell: Mapping[int, int],
    paid: Mapping[int, set[int]],
    posts: Iterable[Post],
    equal: Collection[str],
) -> Iterator[str]:
    """What the game named at each posting. Goods that do not stack become one auction a piece, and
    of these it names the deposit of one. That it takes as much for every piece, and does not round
    their sum [A6], only the purse shows: `equal` are the visits at which it lost what the records
    say."""
    results: defaultdict[tuple[int, int], Counter[str]] = defaultdict(Counter)  # by house and time
    texts: defaultdict[tuple[int, int], dict[int, str]] = defaultdict(dict)  # one for each item
    left_out: Counter[str] = Counter()
    rounded: Counter[str] = Counter()
    for post in posts:
        house = post.visit.house if post.visit else None
        lasts = LASTS.get(post.data.get("dur", 0))
        item = post.data.get("item")  # an id can name the goods of another quick post
        price = vendor_sell.get(item) if item else None
        if post.deposit is None or lasts is None:
            left_out["without a deposit or a duration"] += 1
            continue
        if post.visit is None or house is None:
            left_out["house not known"] += 1
            continue
        if item is None or price is None:
            left_out["vendor price not known"] += 1
            continue
        right = _formula(price, post.units, lasts, house)
        if post.deposit != right:
            results[house, lasts]["different"] += 1
            text = (
                f"{post.units} x {post.goods.name or '?'} (item {item}), vendor price"
                f" {gold(price)}: formula {gold(right)}, game {gold(post.deposit)}"
            )
            for other in sorted(paid.get(item, set()) - {price}):  # the item data can be wrong
                text += f"; a merchant pays {gold(other)}: formula"
                text += f" {gold(_formula(other, post.units, lasts, house))}"
            texts[house, lasts].setdefault(item, text)
            continue
        hundredths = _formula(price, 100 * post.units, lasts, house)  # never with a fraction
        if hundredths < 100:
            results[house, lasts]["equal to the minimum of 1 copper"] += 1
        elif hundredths % 100 >= 50:
            results[house, lasts]["equal only when rounded down"] += 1
        else:
            results[house, lasts]["equal"] += 1
        if post.ids and post.ids * right != _formula(price, post.ids * post.units, lasts, house):
            rounded["shown by the purse" if post.visit.id in equal else "not shown by it"] += 1
    if not results:
        yield f"deposits against the formula: {verdict(0, 0)}"
    for (house, lasts), result in sorted(results.items()):
        yield f"deposits, {HOUSES[house]}, {lasts // 3600} h: {tally(result)}"
        yield from some([*texts[house, lasts].values()])
    yield f"deposits not compared with the formula: {tally(left_out)}"
    each = tally(rounded) if rounded else verdict(0, 0)
    yield f"posts of several pieces, each of them rounded by itself: {each}"


def _probed(price: int | None, readings: Iterable[Reading]) -> Iterator[str]:
    """What the game named for 1,000 Linen Cloth at each visit, over 2, 8 and 24 hours. The formula
    that fits can be that of another house than the visit was taken for [A16]."""
    formulas: dict[tuple[int | None, ...], str] = {}
    if price is not None:
        for name, house in (("a faction house", ALLIANCE), ("Blackwater", BLACKWATER)):
            right = tuple(_formula(price, PROBED, lasts, house) for lasts in LASTS.values())
            formulas[right] = f"formula of {name}"
    probes: dict[str, tuple[int | None, tuple[int | None, ...]]] = {}
    for reading in readings:
        for r in reading.records:
            if r.kind == "open":
                visit = reading.visits.during[r.id]  # one that is written twice is one visit
                probes[visit.id] = visit.house, tuple(r.data.get("probe") or (None,) * len(LASTS))
    for (taken_for, probe), visits in Counter(probes.values()).most_common():
        if not formulas or None in probe:
            result = "not compared"
        elif probe in formulas:
            result = f"equal to the {formulas[probe]}"
        else:
            result = "; ".join(f"{name} {_hours(right)}" for right, name in formulas.items())
        yield (
            f"deposit of 1,000 Linen Cloth, {HOUSES[taken_for]}: {_hours(probe)}; {result};"
            f" visits: {visits}"
        )


def _hours(deposits: Sequence[int | None]) -> str:
    each = zip(LASTS.values(), deposits, strict=True)
    return ", ".join(f"{lasts // 3600} h {gold(copper)}" for lasts, copper in each)


# --- the purse -----------------------------------------------------------------------------


def _purse(readings: Sequence[Reading], posts: Iterable[Post]) -> tuple[set[str], list[str]]:
    """The visits at which it lost what the records say, and the lines about all visits. Where the
    two differ, the game took another price than it had named, or the addon missed something."""
    named = quotes(readings)
    records: defaultdict[str, list[Stored]] = defaultdict(list)  # by visit, as the next one
    own: defaultdict[str, list[Post]] = defaultdict(list)
    for post in posts:
        if post.visit:
            own[post.visit.id].append(post)
    equal: set[str] = set()
    different: list[str] = []
    left_out: Counter[str] = Counter()
    for reading in readings:
        for r in reading.records:
            if at := reading.visits.during.get(r.id):
                records[at.id].append(r)
        for visit in reading.visits.visits:
            here = records[visit.id], own[visit.id], named
            purse = [r.data.get("gold") for r in here[0] if r.kind in ("open", "gold")]
            before, after, paid = purse[0], purse[-1], _paid(*here)
            if before is None or after is None:
                left_out["gold not known"] += 1
            elif (left := before - after) == paid.total():
                if left:
                    equal.add(visit.id)
                else:
                    left_out["without a payment"] += 1
            elif doubt := _doubt(*here):
                left_out[doubt] += 1
            else:
                names = ", ".join(f"{name} {gold(n)}" for name, n in paid.items() if n)
                different.append(
                    f"{when(visit.start)} UTC, {HOUSES[visit.house]}: purse {gold(left)},"
                    f" records {gold(paid.total())} ({names or 'no payment'})"
                )
    result = verdict(len(equal), len(different))
    return equal, [
        f"gold paid at each visit, purse against records: {result}",
        *some(different),
        f"  not compared: {tally(left_out)}",
    ]


def _paid(
    records: Iterable[Stored], posts: Iterable[Post], named: Mapping[str, int]
) -> Counter[str]:
    """What a visit has cost, as the game named it."""
    paid: Counter[str] = Counter()
    at_buyout: dict[int, int] = {}  # auction -> bid
    for r in records:
        if r.kind == "buy_ok":
            paid["purchases"] += named.get(r.id, 0)
        elif r.kind == "bid":
            amount, buyout = r.data["amount"], r.data.get("buyout")
            if buyout and amount >= buyout:  # it buys when the answer comes, or costs nothing
                at_buyout[r.data["id"]] = amount
            else:
                paid["bids"] += amount
        elif r.kind == "bid_ok":
            paid["purchases"] += at_buyout.pop(r.data["id"], 0)
        elif r.kind == "cancel":
            paid["cancelling"] += r.data.get("cost", 0)
    paid["deposits"] = sum((post.deposit or 0) * post.ids for post in posts)
    return paid


def _doubt(
    records: Sequence[Stored], posts: Sequence[Post], named: Mapping[str, int]
) -> str | None:
    """Why the records may not tell all that a visit has cost."""
    if any(b.n - a.n > 1 for a, b in pairwise(records)):
        return "with records missing"

    def auctions(kind: str) -> set[int]:
        return {r.data["id"] for r in records if r.kind == kind}

    kinds = Counter(r.kind for r in records)
    ended = {number for r, number in answered(records) if r.kind == "gone"}
    pieces = sum(post.data["qty"] // post.units for post in posts if post.ids or not post.refused)
    if (
        kinds["buy_yes"] != kinds["buy_ok"] + kinds["buy_no"]
        or auctions("bid") != auctions("bid_ok")  # one below the buyout never has an answer
        or kinds["cancel"] != len(auctions("cancel") & ended)
        or kinds["post_ok"] != pieces
        or kinds["post_no"]  # a series broke off, and one of its ids can be that of another post
    ):
        return "with clicks and answers that do not match"
    prices = [post.deposit for post in posts]
    prices += [named.get(r.id) for r in records if r.kind == "buy_ok"]
    prices += [r.data.get("cost") for r in records if r.kind == "cancel"]
    if None in prices:
        return "with a price not known"
    clicked = max(r.ts for r in records if r.kind not in ("gold", "close", "end"))
    return "closed right after the last click" if records[-1].ts - clicked < QUIET else None
