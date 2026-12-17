from __future__ import annotations

import pytest

from fah.api.timing import KEEP, RouteTimes, percentile


def test_percentile_nearest_rank() -> None:
    ms = [float(x) for x in range(1, 21)]  # 1..20
    assert percentile(ms, 0.5) == 10.0
    assert percentile(ms, 0.95) == 19.0
    assert percentile([7.0], 0.95) == 7.0
    with pytest.raises(ValueError):
        percentile([], 0.5)


def test_route_times_slowest_first_and_bounded() -> None:
    rt = RouteTimes()
    for ms in range(1, 101):
        rt.record("GET", "/api/items/{item_id}", float(ms))
    rt.record("GET", "/api/health", 2.0)
    for _ in range(KEEP + 10):
        rt.record("POST", "/api/login", 50.0)
    rows = rt.slowest(2)
    assert [r["route"] for r in rows] == ["/api/items/{item_id}", "/api/login"]
    assert rows[0] == {
        "method": "GET",
        "route": "/api/items/{item_id}",
        "count": 100,
        "p50_ms": 50.0,
        "p95_ms": 95.0,
        "max_ms": 100.0,
    }
    assert rows[1]["count"] == KEEP + 10  # counted in full, durations kept bounded
