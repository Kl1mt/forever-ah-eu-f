"""Hand-made stored backtests for the tests of what reads them."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from psycopg.types.range import Range

from fah.backtest import track
from fah.backtest.decide import STRATEGIES


def group(
    strategy: str, tier: str | None, closed: int, hits: int, roi: float | None, overdue: int = 0
) -> Any:
    return {
        "strategy": strategy, "tier": tier, "closed": closed, "hits": hits, "roi": roi,
        "open": 2 + overdue, "overdue": overdue,
    }  # fmt: skip


def store_run(
    conn: psycopg.Connection,
    groups: list[Any],
    *,
    prelim: bool = False,
    total: Any = None,
    equity: Any = None,
    **params: Any,
) -> int:
    """A finished run with these groups in its test part; a parameter of None is left out."""
    p = {
        "profile": "balanced", "changed": {}, "strategies": list(STRATEGIES), "home": 111,
        "budget": 1_000_000, "certain_only": False, "own_recipes": False,
        "blackwater": False, "simulator": track.SIM_VERSION, **params,
    }  # fmt: skip
    p = {k: v for k, v in p.items() if v is not None}
    span = Range(datetime(2026, 12, 15, tzinfo=UTC), datetime(2027, 1, 6, tzinfo=UTC), "[]")
    metrics: dict[str, Any] = {
        "days": 8.0 if prelim else 22.0,
        "preliminary": prelim,
        "parts": {"test": {"groups": groups}, "all": {"total": total or {}, "groups": []}},
        "calibration": {"q": [], "days": [], "duration": [], "profit": {}},
        "equity": equity or [],
    }
    row = conn.execute(
        "INSERT INTO backtest_run (params, span, metrics, status, finished_at, pipeline_version)"
        " VALUES (%s, %s, %s, 'ok', now(), 4) RETURNING run_id",
        (Jsonb(p), span, Jsonb(metrics)),
    ).fetchone()
    assert row is not None
    return int(row[0])
