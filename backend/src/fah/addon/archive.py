"""Own auctions in the tool's snapshots (spec 13 section 7, "Report").

Is the auction id of the game the `id` of the API [A10], and are the bonus ids of a link its
`bonus_lists` [A17]? An own auction is looked for by its id in the snapshots after its posting, and
what the addon recorded about it is compared with what stands there. To which post an id belongs the
import only guesses. So a difference counts when the game itself had named the goods with the id.
Files only, no database.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from itertools import chain
from pathlib import Path
from typing import NamedTuple

import polars as pl

from fah.addon.model import Auction, Interpretation, Source, read_link
from fah.addon.report import HOUSES, some, tally, verdict, when
from fah.alerts.channels import gold
from fah.collector.archive import ArchivedSnapshot, list_snapshots

# Snapshots in which an auction is looked for. The first one after its posting shows it, unless it
# was sold by then or that snapshot was already being made.
SNAPSHOTS = 3
COLUMNS = ("auction_id", "item_id", "bonus_key", "unit_price", "qty")
OTHER = "perhaps of another post"


class _Goods(NamedTuple):
    item: int
    bonus: str
    unit: int | None  # price of one; None: a starting bid only


class _Listed(NamedTuple):
    """An auction as a snapshot has it."""

    ts: int  # of the snapshot
    goods: _Goods
    units: int


def lines(source: Source, found: Interpretation, root: Path) -> Iterator[str]:
    """The own auctions of all characters against the normalized archive under `root`."""
    every, named = list(chain.from_iterable(found.auctions.values())), _named(source)
    # No letter names the auction. When one of the same item may have been sold, it can be any.
    perhaps_sold = {a.item for a in every if not a.returned}
    left_out: Counter[str] = Counter()
    posted: dict[int, _Goods] = {}  # by auction
    streams: defaultdict[tuple[int, str], list[Auction]] = defaultdict(list)
    for a in every:
        goods = _goods(source, a.item, a.link, a.unit)
        if not a.recorded:  # its units come from a later look
            left_out["posted without a record"] += 1
        elif a.house is None:
            left_out["house not known"] += 1
        elif goods is None:
            left_out["item not known"] += 1
        elif goods.unit is None:  # the archive has none of these on which nobody has bid
            left_out["without a buyout"] += 1
        elif goods != named.get(a.id, goods):  # nor are its units and letters its own
            left_out["taken for another post"] += 1
            perhaps_sold.add(named[a.id].item)
        else:
            posted[a.id] = goods
            stacks = goods.item in source.catalogue.commodities
            streams[a.house, "commodities" if stacks else "auctions"].append(a)
    results: defaultdict[int, Counter[str]] = defaultdict(Counter)  # by house, as the next one
    texts: defaultdict[int, list[str]] = defaultdict(list)
    bonus: Counter[bool] = Counter()  # are they the same, of auctions that have any
    for (house, kind), own in sorted(streams.items()):
        for a, there in _look(list_snapshots(root, "norm", house, kind), own, left_out):
            mine, units, sure, text = posted[a.id], a.units or 0, a.id in named, ""
            if there is None and not perhaps_sold.isdisjoint((a.item, None)):
                result = "not there and perhaps sold before"
            elif there is None:
                text = "not there"
                result = "not there though it came back unsold" if sure else OTHER
            elif text := _differences(mine, units, there):
                # The import mixes up two stacks of one price without noticing it. Of other goods
                # every auction is one piece [A5].
                sure = sure and (kind == "auctions" or there.goods != mine)
                result = "different" if sure else OTHER
            else:
                result = "as posted" if there.units == units else "with fewer units"
            results[house][result] += 1
            if text:
                moment = f"posted {when(a.posted)}" if there is None else when(there.ts)
                texts[house].append(f"auction {a.id} (item {a.item}), {moment} UTC: {text}")
            if there and there.goods.item == mine.item and (mine.bonus or there.goods.bonus):
                same = mine.bonus == there.goods.bonus
                if same or sure:
                    bonus[same] += 1
    if not results:
        yield f"own auctions in the snapshots: {verdict(0, 0)}"
    for house, tallied in sorted(results.items()):
        yield f"own auctions in the snapshots, {HOUSES[house]}: {tally(tallied)}"
        yield from some(texts[house])
    yield f"bonus ids of own auctions: {verdict(bonus[True], bonus[False])}"
    yield f"own auctions not looked for in the snapshots: {tally(left_out)}"


def _goods(source: Source, item: int | None, link: str | None, unit: int | None) -> _Goods | None:
    """None when nobody knows what it is. The API names no bonus ids of commodities."""
    stacks = item in source.catalogue.commodities
    variant = (item, "") if stacks else read_link(link or "")
    return None if item is None or variant is None else _Goods(item, variant[1], unit)


def _named(source: Source) -> dict[int, _Goods]:
    """The goods that the game named with an auction id. Whether the price in the `post_ok` of a
    stack is that of one unit or of all is not known, so there only the list of the own auctions
    counts [A9]."""
    out: dict[int, _Goods] = {}
    for r in chain.from_iterable(source.records.values()):
        item, unit = r.data.get("item"), None
        if r.kind == "own" and not r.data["sold"]:
            unit = r.data.get("price")
        elif r.kind == "post_ok" and item not in source.catalogue.commodities:
            unit = r.data.get("unit")
        if unit and (goods := _goods(source, item, r.data.get("link"), unit)):
            out[r.data["id"]] = goods
    return out


def _differences(mine: _Goods, units: int, there: _Listed) -> str:
    """What the snapshot says otherwise. Fewer units there are no difference: some were sold."""
    other, out = there.goods, []
    if mine.item != other.item:
        out.append(f"item {mine.item}, there {other.item}")
    if mine.bonus != other.bonus:
        out.append(f"bonus ids {mine.bonus or 'none'}, there {other.bonus or 'none'}")
    if there.units > units:
        out.append(f"units {units}, there {there.units}")
    if mine.unit != other.unit:
        price = "none" if other.unit is None else gold(other.unit)
        out.append(f"price {gold(mine.unit)}, there {price}")
    return "; ".join(out)


def _look(
    snapshots: Sequence[ArchivedSnapshot], own: Sequence[Auction], left_out: Counter[str]
) -> Iterator[tuple[Auction, _Listed | None]]:
    """Each auction with its row in the first snapshot that has it, None when none has. Those that
    the archive cannot tell about are counted in `left_out`. Reads each file once at most."""
    times = [int(s.ts.timestamp()) for s in snapshots]
    places = {a.id: _after(a, times) for a in own}
    waiting: defaultdict[int, list[int]] = defaultdict(list)
    for number, mine in places.items():
        for place in mine:
            waiting[place].append(number)
    listed: dict[int, _Listed] = {}
    broken = set()
    for place, ids in sorted(waiting.items()):
        rows = _rows(snapshots[place].path, [i for i in ids if i not in listed])
        if rows is None:
            broken.add(place)
            continue
        for number, item, bonus, unit, units in rows:
            listed[number] = _Listed(times[place], _Goods(item, bonus, unit), units)
    for a in own:
        mine = places[a.id]
        if a.id in listed:
            yield a, listed[a.id]
        elif not broken.isdisjoint(mine):
            left_out["in a file that cannot be read"] += 1
        elif mine.start and mine.stop == len(times) and len(mine) < SNAPSHOTS:
            left_out["too new"] += 1  # with `start` 0 it is too old
        elif len(mine) < 2:
            left_out["without two snapshots of that time"] += 1
        else:
            yield a, None


def _after(a: Auction, times: Sequence[int]) -> range:
    """The places of the snapshots that can show the auction. Empty when it is older than the first
    one: what stood in those before that is not known any more."""
    first = bisect_right(times, a.posted)
    if first == 0:
        return range(0)
    until = a.end if a.cancelled is None else a.cancelled
    return range(first, min(first + SNAPSHOTS, bisect_right(times, until)))


def _rows(path: Path, ids: Sequence[int]) -> list[tuple[int, int, str, int | None, int]] | None:
    """The rows with these ids. None: the file is damaged, or the daily maintenance has deleted it
    since the list was made."""
    if not ids:
        return []
    wanted = pl.col("auction_id").is_in(ids)
    try:
        return pl.scan_parquet(path).select(COLUMNS).filter(wanted).collect().rows()
    except (OSError, pl.exceptions.PolarsError, pl.exceptions.PanicException):
        return None
