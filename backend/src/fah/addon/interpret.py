"""From records to proposals (spec 13 section 3).

Nothing is remembered between two visits of the page: every time all records are read again, and
what was decided about them stands in the `Source`. So a letter of a later upload, an item the
tool has got to know since, or a trade that was deleted change the result by themselves.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from heapq import merge
from itertools import islice

from fah.addon.auctions import auctions
from fah.addon.crafts import casts, crafts
from fah.addon.hand import match
from fah.addon.letters import read
from fah.addon.merchant import merchant
from fah.addon.model import Interpretation, Note, Proposal, Source
from fah.addon.purchases import purchases
from fah.addon.sales import sales

NAMED = 20  # open entries that a later one names as those it waits for
TAKES = ("sell", "craft_in", "vendor_sell")
BRINGS = ("buy", "craft_out")


def interpret(source: Source) -> Interpretation:
    """What the records of all included characters say. Nothing is proposed for a time before
    `source.since`, but what happened then still counts: a letter finds its purchase, a sale its
    auction."""
    out = Interpretation()
    for guid in sorted(source.records):
        reading = read(source, guid)
        own, done = auctions(reading), casts(reading)
        ordered, unseen = purchases(reading)
        shopped, bought, sold = merchant(reading, done)
        for found in (ordered, sales(reading, own), crafts(reading, done), shopped):
            out.proposals += (p for p in found.proposals if p.ts >= source.since)
            out.notes += (n for n in found.notes if n.ts >= source.since)
            out.closed += (c for c in found.closed if c.proposal.ts >= source.since)
            out.shares |= found.shares
        out.auctions[guid] = own
        out.unseen += unseen
        out.bought += (b for b in bought if b.ts >= source.since)
        out.sold |= sold
    out.bought.sort(key=lambda b: b.ts)
    # Sorted again: sale letters that are one trade logged by hand have the time of the last.
    out.proposals = _in_order(match(source, _in_order(out.proposals)))
    _wait(out.proposals, out.notes)
    return out


def _in_order(proposals: Iterable[Proposal]) -> list[Proposal]:
    return sorted(proposals, key=lambda p: (p.ts, p.place, p.key))


def _wait(proposals: Sequence[Proposal], notes: Iterable[Note]) -> None:
    """Gives every entry that takes units the open purchases and crafts of them before it, the
    oldest first (3.8). A craft that is only listed, because the tool does not know one of its
    items yet, is one of them."""
    # A purchase that is listed for this reason names no item: it is the one nobody knows.
    listed = [n for n in notes if n.reason == "item" and n.sku is not None]
    steps: list[Note | Proposal] = [*listed, *proposals]
    steps.sort(key=lambda x: x.ts)  # those of one second stay as they are: first what is listed
    waiting: dict[int | None, list[tuple[int, str]]] = defaultdict(list)
    for number, x in enumerate(steps):
        if isinstance(x, Note):
            brings = {x.sku}
        else:
            takes = {row.sku for row in x.rows if row.side in TAKES}
            before = merge(*(waiting.get(sku, ()) for sku in takes))
            x.after = [key for _, key in islice(before, NAMED)]
            brings = set() if x.ticked else {row.sku for row in x.rows if row.side in BRINGS}
        for sku in brings:
            waiting[sku].append((number, x.key))
