"""P15 session 3: what sessions 1 and 2 left open in the collector, the worker, the
pipeline and the statistics job. Each test failed before its fix."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from fah import worker
from fah.analytics import forecast as fc
from fah.analytics import rollup, stats_job
from tests.synth_house import SkuSpec, seed
from tests.test_review_p15_collector import (  # noqa: F401 - `cycle` and `url` are fixtures
    cycle,
    url,
)

REAL_RUN_STATS = stats_job.run_stats  # the `cycle` fixture replaces it with a recorder
MONDAY = datetime(2026, 12, 21, 4, 3, tzinfo=UTC)  # 05:03 realm time: the full recompute

# ---------------------------------------------------------------- the heartbeat


@pytest.mark.db
def test_heartbeat_is_written_during_the_monday_recompute(
    cycle: tuple[worker.Worker, list[str]],  # noqa: F811
    url: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The worker wrote its heartbeat at the start and the end of a cycle only. The
    Monday recompute of the residuals (12 minutes on the VPS with two days of history,
    more with every day) ran without one, and the container's health check (a
    heartbeat of the last 10 minutes) reported a working worker as unhealthy."""
    w, _calls = cycle
    with psycopg.connect(url, autocommit=True) as db:
        seed(db, MONDAY, 41 * 24, [SkuSpec(i, 40, 2_000_000, sold_per_hour=2) for i in (1, 2, 3)])
        rollup.rollup_range(db, (MONDAY - timedelta(days=42)).date(), MONDAY.date(), pad_days=1)
    beats: list[str] = []
    real_walk = fc.walk_forward

    def walk(*args: Any, **kw: Any) -> Any:  # once per chunk of the recompute
        beats.append(worker.heartbeat_path(w.settings).read_text())
        return real_walk(*args, **kw)

    monkeypatch.setattr(stats_job, "CHUNK", 1)
    monkeypatch.setattr(fc, "walk_forward", walk)
    monkeypatch.setattr(stats_job, "run_stats", REAL_RUN_STATS)
    assert w.run(once=True) == 0
    assert len(beats) == 3  # three skus, three chunks
    assert len(set(beats)) == 3  # and a heartbeat of its own before each
