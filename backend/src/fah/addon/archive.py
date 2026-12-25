"""Own auctions in the tool's snapshots (spec 13 section 7, "Report").

Is the auction id of the game the `id` of the API [A10], and are the bonus ids of a link its
`bonus_lists` [A17]? An own auction is looked for by its id in the snapshots after its posting, and
what the addon recorded about it is compared with what stands there. Files only, no database.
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
from fah.addon.report import HOUSES
from fah.addon.report import _counts as tally
from fah.addon.report import _outcome as outcome
from fah.addon.report import _when as when
from fah.alerts.channels import gold
from fah.collector.archive import ArchivedSnapshot, list_snapshots

# Snapshots in which an auction is looked for. The first one after its posting shows it, unless it
# was sold by then or that snapshot was already being made.
SNAPSHOTS = 3
COLUMNS = ("auction_id", "item_id", "bonus_key", "qty", "unit_price")
MOST = 30  # differences that are printed


def some(lines: Sequence[str]) -> Iterator[str]:
    yield from (f"  {line}" for line in lines[:MOST])
    if len(lines) > MOST:
        yield f"  and {len(lines) - MOST} more"


class _Listed(NamedTuple):
    """An auction as a snapshot has it."""

    ts: int  # of the snapshot
    item: int
    bonus: str
    units: int
    unit: int | None  # price of one; None: a starting bid only


def lines(source: Source, found: Interpretation, root: Path) -> Iterator[str]:
    """The own auctions of all characters against the normalized archive under `root`. One whose
    `post` was not recorded is no proof: its units and price come from a later look."""
    left_out: Counter[str] = Counter()
    streams: defaultdict[tuple[int, str], list[Auction]] = defaultdict(list)
    for a in chain.from_iterable(found.auctions.values()):
        if not a.recorded:
            left_out["posted without a record"] += 1
        elif a.house is None:
            left_out["house not known"] += 1
        elif a.item is None:
            left_out["item not known"] += 1
        else:
            stacks = a.item in source.catalogue.commodities
            streams[a.house, "commodities" if stacks else "auctions"].append(a)
    never: Counter[str] = Counter()
    fields: Counter[str] = Counter()
    different: list[tuple[bool, str]] = []
    n = linkless = 0
    for (house, kind), own in sorted(streams.items()):
        for a, there in _look(list_snapshots(root, "norm", house, kind), own, left_out):
            if there is None:
                never[outcome(a)] += 1
                continue
            n += 1
            bonus = "" if kind == "commodities" else _bonus_key(a)
            linkless += bonus is None
            other = _differences(a, there, bonus)
            fields.update(other.keys())
            if other:
                head = f"auction {a.id} (item {a.item}), {HOUSES[house]}, {when(there.ts)} UTC"
                sold = other.keys() == {"units"}  # often some were sold by then
                different.append((sold, f"{head}: {'; '.join(other.values())}"))
    yield (
        f"own auctions in the snapshots: {n + never.total()} looked for, {n} found,"
        f" {n - len(different)} equal in item, bonus ids, units and price"
    )
    yield f"  different: {tally(fields)}"
    yield from some([text for _, text in sorted(different, key=lambda x: x[0])])
    if linkless:
        yield f"  bonus ids not compared: {linkless} without a link"
    yield f"  never in a snapshot: {tally(never)}"
    yield f"  not compared: {tally(left_out)}"


def _bonus_key(a: Auction) -> str | None:
    read = read_link(a.link) if a.link is not None else None
    return read[1] if read else None


def _differences(a: Auction, there: _Listed, bonus: str | None) -> dict[str, str]:
    """By field, what the snapshot says otherwise. `bonus` None: the addon does not say."""
    out = {}
    if a.item != there.item:
        out["item"] = f"item {a.item}, there {there.item}"
    if bonus not in (None, there.bonus):
        out["bonus ids"] = f"bonus ids {bonus or 'none'}, there {there.bonus or 'none'}"
    if a.units != there.units:
        out["units"] = f"units {a.units}, there {there.units}"
    if a.unit != there.unit:
        ours, theirs = ("none" if unit is None else gold(unit) for unit in (a.unit, there.unit))
        out["price"] = f"price {ours}, there {theirs}"
    return out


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
        for number, item, bonus, units, unit in rows:
            listed[number] = _Listed(times[place], item, bonus, units, unit)
    for a in own:
        mine = places[a.id]
        if a.id in listed:
            yield a, listed[a.id]
        elif not broken.isdisjoint(mine):
            left_out["in a file that cannot be read"] += 1
        elif mine.start and len(mine) < SNAPSHOTS and a.end > times[-1]:
            left_out["too new"] += 1
        elif not mine:
            left_out["without a snapshot of that time"] += 1
        else:
            yield a, None


def _after(a: Auction, times: Sequence[int]) -> range:
    """The places of the snapshots that can show the auction. Empty when it is older than the first
    one: what stood in those before that is not known any more."""
    first = bisect_right(times, a.posted)
    if first == 0:
        return range(0)
    return range(first, min(first + SNAPSHOTS, bisect_right(times, a.end)))


def _rows(path: Path, ids: Sequence[int]) -> list[tuple[int, int, str, int, int | None]] | None:
    """The rows with these ids. None: the file is damaged, or the daily maintenance has deleted it
    since the list was made."""
    if not ids:
        return []
    wanted = pl.col("auction_id").is_in(ids)
    try:
        return pl.scan_parquet(path).select(COLUMNS).filter(wanted).collect().rows()
    except (OSError, pl.exceptions.PolarsError, pl.exceptions.PanicException):
        return None
