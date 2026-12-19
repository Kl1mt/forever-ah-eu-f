"""G1 review: how long a replay and the net worth series take on a plausible ledger.
cd wt/backend && uv run python /tmp/claude-0/s/086641157894/scratchpad/g1/repro/time_ledger.py
A user who logs `per_day` trades a day for `days` days over 200 items, buying 20 and
selling 20 in turn (few open lots per item)."""
import random, sys, time
from datetime import UTC, datetime, timedelta
from fah.ledger import core

def ledger(days: int, per_day: int) -> list[core.Trade]:
    rnd = random.Random(1)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    held: dict[int, int] = {}
    out = []
    for i in range(days * per_day):
        ts = t0 + timedelta(days=i // per_day, minutes=(i % per_day) * 5)
        sku = rnd.randrange(200)
        if held.get(sku, 0) >= 20 and rnd.random() < 0.5:
            out.append(core.Trade(i + 1, ts, 111, sku, "sell", 20, 150, 3000, 150)); held[sku] -= 20
        else:
            out.append(core.Trade(i + 1, ts, 111, sku, "buy", 20, 100, 2000)); held[sku] = held.get(sku, 0) + 20
    return out

for days, per_day in ((90, 30), (365, 30), (365, 60)):
    tr = ledger(days, per_day)
    a = time.perf_counter(); led = core.replay(tr); b = time.perf_counter()
    first = core.realm_day(tr[0].ts); last = core.realm_day(tr[-1].ts)
    first = max(first, last - timedelta(days=399))
    pts = core.net_worth_series(tr, [], lambda d, h, s: 120, {111: 500}, first, last)
    c = time.perf_counter()
    lots = max(len(p.lots) for p in led.positions.values())
    print(f"{len(tr):6d} trades over {days} days: replay {b-a:5.2f} s, net worth ({len(pts)} points) {c-b:6.2f} s, most open lots in one item {lots}")
