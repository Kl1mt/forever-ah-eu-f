"""Worked examples of the poll timing rule (spec 01 section 2)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from fah.collector.poller import next_poll_at


def t(hms: str) -> datetime:
    h, m, s = (int(x) for x in hms.split(":"))
    return datetime(2026, 12, 15, h, m, s, tzinfo=UTC)


@pytest.mark.parametrize(
    ("started", "newest", "expected"),
    [
        # Quiet part of the hour: every 3 minutes.
        ("14:10:00", ["14:03:29"], "14:13:00"),
        # The 3-minute step would pass the fast window's start: wake at its start.
        ("15:00:00", ["14:03:29"], "15:02:29"),
        ("14:01:00", ["13:03:29"], "14:02:29"),
        # Inside the window: every 20 s.
        ("14:02:29", ["13:03:29"], "14:02:49"),
        ("14:03:49", ["13:03:29"], "14:04:09"),
        # Snapshot 10 min late: the window has closed, back to 3 minutes.
        ("14:13:20", ["13:03:29"], "14:16:20"),
        # The new snapshot arrived: the next window is an hour later.
        ("14:04:09", ["14:03:29"], "14:07:09"),
        # Several streams: any stream in its window makes the poll fast.
        ("14:03:50", ["14:03:29", "13:03:43"], "14:04:10"),
        # No snapshot yet, or a stream stuck for hours: every 3 minutes.
        ("14:03:50", [None], "14:06:50"),
        ("14:03:50", [None, "09:03:29"], "14:06:50"),
    ],
)
def test_next_poll_at(started: str, newest: list[str | None], expected: str) -> None:
    got = next_poll_at(t(started), [t(x) if x else None for x in newest])
    assert got == t(expected)
