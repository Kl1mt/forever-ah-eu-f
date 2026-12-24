"""P16 endpoints: the finished backtests and how good the model is (spec 11, spec 09
section 1). Everything shown was stored by `fah backtest` and the weekly quality job; only
the check against the ledger's own sales is computed here."""

from __future__ import annotations

from typing import Annotated, Any

import psycopg
from fastapi import Path, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.analytics import quality
from fah.api.common import JSON, ApiError
from fah.api.market import _st, _uid
from fah.api.routes import Conn, private
from fah.backtest import track, truth
from fah.backtest.metrics import MIN_TRADES, PRELIMINARY_DAYS, TUNE_SHARE
from fah.strategy.generate import load_settings, profile_settings

MAX_RUNS = 100
MAX_POINTS = 600  # of the equity curve
_RUN_COLS = (
    f"run_id, started_at, finished_at, lower(span) AS start, upper(span) AS until,"
    f" params->>'profile' AS profile, params->'changed' AS changed,"
    f" params->'strategies' AS strategies, (params->>'home')::int AS home,"
    f" (params->>'budget')::bigint AS budget,"
    f" coalesce((params->>'certain_only')::bool, false) AS certain_only,"
    f" coalesce((params->>'own_recipes')::bool, false) AS own_recipes,"
    f" coalesce((params->>'blackwater')::bool, true) AS blackwater,"
    f" ({track.STANDARD_SQL}) AS standard, pipeline_version"
)
# runs of a simulator with a known defect are neither listed nor served
_VALID = f"status = 'ok' AND metrics IS NOT NULL AND {track.VERSION_SQL} >= {track.SIM_VERSION}"


@private.get("/backtests")
def backtests(conn: Conn) -> Response:
    """The finished runs, newest first, with the totals of the whole window; `outdated`
    counts the runs left out because the simulator had a defect when they were made."""
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"SELECT {_RUN_COLS}, (metrics->>'days')::float8 AS days,"  # noqa: S608
            " (metrics->>'preliminary')::bool AS preliminary, metrics->'items' AS items,"
            " metrics->'seconds' AS seconds, metrics->'parts'->'all'->'total' AS total"
            f" FROM backtest_run WHERE {_VALID} ORDER BY run_id DESC LIMIT %s",
            (MAX_RUNS,),
        ).fetchall()
    old = conn.execute(
        "SELECT count(*) FROM backtest_run WHERE status = 'ok'"  # noqa: S608
        f" AND {track.VERSION_SQL} < {track.SIM_VERSION}"
    ).fetchone()
    return JSON({"rows": rows, "outdated": old[0] if old else 0})


@private.get("/backtests/{run_id}")
def backtest(conn: Conn, run_id: Annotated[int, Path(ge=1, le=2_147_483_647)]) -> Response:
    """One run with its full report: per part (`all`, `tune`, `test`, `pause`, `steady`) the
    total and the groups per strategy and tier, the calibration and the equity curve."""
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            f"SELECT {_RUN_COLS}, metrics FROM backtest_run"  # noqa: S608
            f" WHERE {_VALID} AND run_id = %s",
            (run_id,),
        ).fetchone()
    if row is None:
        raise ApiError(404, "no such backtest")
    m = row["metrics"]
    m["equity"] = thin(m["equity"])
    return JSON({**row, "min_trades": MIN_TRADES, "tune_share": TUNE_SHARE})


def thin(points: list[Any]) -> list[Any]:
    """At most about `MAX_POINTS` evenly spaced points; the first and the last stay."""
    step = -(-len(points) // MAX_POINTS) or 1
    out = points[::step]
    if points and out[-1] is not points[-1]:
        out.append(points[-1])
    return out


@private.get("/model-quality")
def model_quality(request: Request, conn: Conn) -> Response:
    """How far the numbers can be trusted: the weekly forecast check per house, the
    inferred sales against the users' own (all users together), the track record in the
    confidence, and the settings in effect."""
    s = load_settings(conn, _uid(request))
    houses = _st(request).settings.houses
    stored = track.stored(conn).get(str(s.home_house)) or {}
    return JSON(
        {
            "home_house": s.home_house,
            "profile": s.profile,
            "trade_blackwater": s.trade_blackwater,
            "forecast": {
                "houses": forecast_checks(conn, houses),
                "min_n": quality.MIN_EVAL,
                "target": quality.COVER_TARGET,
                "low": quality.COVER_LO,
                "high": quality.COVER_HI,
            },
            "sales_check": truth.check(conn),
            "track": {
                "applied": stored,
                "newest": track.propose(conn, s.home_house, s.trade_blackwater),
                "min_trades": MIN_TRADES,
                "min_days": PRELIMINARY_DAYS,
            },
            "parameters": {
                "competition": s.competition,
                "stale_fill": s.stale_fill,
                "market_share": s.market_share,
                "hold_rate": s.hold_rate,
                "min_roi": {p: v.min_roi for p, v in profile_settings(conn, s.home_house).items()},
            },
        }
    )


def forecast_checks(conn: psycopg.Connection, houses: tuple[int, ...]) -> list[dict[str, Any]]:
    """The newest weekly forecast check of each house (spec 06 section 5)."""
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "SELECT DISTINCT ON (house_id) house_id, run_at, ok, result->'tiers' AS tiers"
            " FROM diagnostic WHERE name = 'forecast_quality' AND house_id = ANY(%s)"
            " ORDER BY house_id, run_at DESC",
            (list(houses),),
        ).fetchall()
