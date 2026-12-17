"""Response times per API route, kept in memory since the api started (P13 task 5).

The System page shows the slowest routes by their 95th percentile, so a slow endpoint is
visible without reading logs. Only the last `KEEP` durations of each route are kept.
"""

from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass, field

KEEP = 500  # durations kept per route


def percentile(sorted_ms: list[float], q: float) -> float:
    """Nearest-rank percentile of an ascending list (`q` in 0..1)."""
    if not sorted_ms:
        raise ValueError("no durations")
    rank = max(1, min(len(sorted_ms), math.ceil(q * len(sorted_ms))))
    return sorted_ms[rank - 1]


@dataclass
class _Route:
    count: int = 0
    recent: deque[float] = field(default_factory=lambda: deque(maxlen=KEEP))


class RouteTimes:
    def __init__(self) -> None:
        self._routes: dict[tuple[str, str], _Route] = {}
        self._lock = threading.Lock()

    def record(self, method: str, route: str, ms: float) -> None:
        with self._lock:
            r = self._routes.setdefault((method, route), _Route())
            r.count += 1
            r.recent.append(ms)

    def slowest(self, limit: int = 10) -> list[dict[str, object]]:
        """Routes by the 95th percentile of their recent durations, slowest first."""
        with self._lock:
            items = [(k, r.count, sorted(r.recent)) for k, r in self._routes.items()]
        rows = [
            {
                "method": method,
                "route": route,
                "count": count,
                "p50_ms": round(percentile(ms, 0.5), 1),
                "p95_ms": round(percentile(ms, 0.95), 1),
                "max_ms": round(ms[-1], 1),
            }
            for (method, route), count, ms in items
            if ms
        ]
        rows.sort(key=lambda r: (-float(r["p95_ms"]), str(r["route"])))  # type: ignore[arg-type]
        return rows[:limit]
