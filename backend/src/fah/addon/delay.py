"""Time to act (spec 13 section 7, "Report"): how old the snapshot was when the user bought. Plans
count on `STALE_FILL` for what others buy in that time (spec 07)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from statistics import quantiles
from typing import NamedTuple

import psycopg

from fah.addon.model import Interpretation, Source
from fah.addon.report import REASONS, tally

FEW = 5  # purchases under which quarters say nothing


class Seen(NamedTuple):
    """What the user can have seen, in Unix seconds."""

    plans: Mapping[str, int]  # record of a purchase -> snapshot of the plan it is linked to
    # by house and kind: when the tool had a snapshot, and the time of the snapshot
    snapshots: Mapping[tuple[int, str], Sequence[tuple[int, int]]]


def load(conn: psycopg.Connection, uid: int) -> Seen:
    plans = conn.execute(
        "SELECT a.record_id, extract(epoch FROM d.snapshot_ts)::bigint"
        " FROM addon_trade a JOIN trade_advice d USING (trade_id)"
        " WHERE a.user_id = %s AND d.snapshot_ts IS NOT NULL",
        (uid,),
    ).fetchall()
    snapshots: dict[tuple[int, str], list[tuple[int, int]]] = {}
    for house, kind, had, ts in conn.execute(
        # `processed_at` is that of the last `fah replay`
        "SELECT house_id, kind, extract(epoch FROM coalesce(fetched_at, processed_at))::bigint,"
        " extract(epoch FROM ts)::bigint"
        " FROM snapshot WHERE processed_at IS NOT NULL"
    ):
        snapshots.setdefault((house, kind), []).append((had, ts))
    return Seen(dict(plans), snapshots)


def lines(source: Source, found: Interpretation, seen: Seen) -> Iterator[str]:
    """`found`: as if nothing had been booked."""
    by_plan: list[int] = []
    by_snapshot: list[int] = []
    left_out = Counter(REASONS[n.reason] for n in found.notes if n.kind == "purchase")
    for p in found.proposals:
        if p.kind != "purchase":
            continue
        if p.seen:  # perhaps a bid that won, placed hours before
            left_out["in letters alone"] += 1
            continue
        plan = max((seen.plans[r] for r in p.records if r in seen.plans), default=None)
        if plan is not None and plan <= p.ts:
            by_plan.append(p.ts - plan)
            continue
        [row] = p.rows
        stacks = source.catalogue.items.get(row.sku or 0) in source.catalogue.commodities
        stream = (row.house or 0, "commodities" if stacks else "auctions")
        snapshots = seen.snapshots.get(stream, ())
        newest = max((ts for had, ts in snapshots if had <= p.ts), default=None)
        if newest is None:
            left_out["house or snapshot not known"] += 1
        else:
            by_snapshot.append(p.ts - newest)
    yield f"time from the snapshot of the plan to the purchase: {_quarters(by_plan)}"
    yield f"time from the newest snapshot to any other purchase: {_quarters(by_snapshot)}"
    yield f"  not compared: {tally(left_out)}"


def _quarters(seconds: Sequence[int]) -> str:
    if len(seconds) < FEW:
        return f"too few purchases ({len(seconds)})"
    quarter, half, three = (round(s / 60) for s in quantiles(seconds, n=4, method="inclusive"))
    return (
        f"{len(seconds)} purchases, a quarter within {quarter} min, half within {half} min,"
        f" three quarters within {three} min, the longest {round(max(seconds) / 60)} min"
    )
