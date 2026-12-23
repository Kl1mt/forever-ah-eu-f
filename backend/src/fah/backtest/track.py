"""The track record of the advice (spec 11 section 5): from the finished runs into the
setting `track_record`, which the strategies read (`StrategySettings.track_factor`), and
the summary the pages show beside a recommendation.

A run counts only when it stands for what the tool advises: every strategy, no setting
changed, every inferred sale, and a simulator of the current version."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fah.backtest.metrics import MIN_TRADES, track_factor
from fah.strategy.settings import PROFILES, TRACK_SETTING, track_key

# Raised when a defect of the simulator made its numbers wrong: older runs are kept, and
# neither shown nor used. 1: craft cooldowns ignored; 2: fixed (2026-12-23).
SIM_VERSION = 2
# The version of a stored run; before `simulator` was stored, the fix of 2026-12-23 and the
# parameter `own_recipes` came in one commit.
VERSION_SQL = (
    "coalesce((params->>'simulator')::int, CASE WHEN params ? 'own_recipes' THEN 2 ELSE 1 END)"
)
STANDARD_SQL = (
    f"status = 'ok' AND {VERSION_SQL} >= {SIM_VERSION} AND params->'changed' = '{{}}'::jsonb"
    " AND NOT coalesce((params->>'certain_only')::bool, false)"
    ' AND params->\'strategies\' @> \'["dip", "route", "vendor", "cycle", "craft"]\'::jsonb'
)
PART = "test"  # the reported part of a run (spec 11 section 4)


def factors(groups: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per `strategy:tier` the factor and whether it is switched off, from the groups of
    the test part. Under 30 closed trades: factor 1.0, never off. Vendor flips have no
    tier and no selling risk: left out."""
    out: dict[str, dict[str, Any]] = {}
    for g in groups:
        if g["tier"] is None:
            continue
        closed, hits, roi = int(g["closed"]), int(g["hits"]), g["roi"]
        out[track_key(g["strategy"], g["tier"])] = {
            "closed": closed,
            "hits": hits,
            "roi": roi,
            "factor": track_factor(hits, closed),
            "off": closed >= MIN_TRADES and roi is not None and roi < 0,
        }
    return out


def latest(conn: psycopg.Connection, home: int) -> dict[str, dict[str, Any]]:
    """Per profile the newest standard run for a home house: what it covered and the
    groups of its test part."""
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT DISTINCT ON (params->>'profile') run_id, params->>'profile' AS profile,"  # noqa: S608
            " finished_at, lower(span) AS start, upper(span) AS until,"
            " (metrics->>'days')::float8 AS days, (metrics->>'preliminary')::bool AS preliminary,"
            " metrics->'parts'->%s->'groups' AS groups"
            f" FROM backtest_run WHERE {STANDARD_SQL} AND (params->>'home')::int = %s"
            " ORDER BY params->>'profile', run_id DESC",
            (PART, home),
        ).fetchall()
    return {r["profile"]: r for r in rows if r["profile"] in PROFILES}


def of_rows(run: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """What a recommendation of a strategy and tier shows: closed trades, how many made
    money, how many were still open at the end. `enough` false: under 30 closed trades,
    no share is shown."""
    if run is None:
        return {}
    return {
        track_key(g["strategy"], g["tier"]): {
            "closed": g["closed"],
            "hits": g["hits"],
            "open": g["open"],
            "enough": g["closed"] >= MIN_TRADES,
            "days": run["days"],
            "preliminary": run["preliminary"],
        }
        for g in run["groups"]
    }


def propose(conn: psycopg.Connection, home: int) -> dict[str, dict[str, Any]]:
    """Per profile what the newest standard run would set. A preliminary run sets
    nothing (spec 11 section 4)."""
    return {
        p: {
            "run_id": r["run_id"],
            "days": r["days"],
            "preliminary": r["preliminary"],
            "factors": factors(r["groups"]),
        }
        for p, r in latest(conn, home).items()
    }


def stored(conn: psycopg.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT value FROM setting WHERE key = %s", (TRACK_SETTING,)).fetchone()
    return dict(row[0]) if row and isinstance(row[0], dict) else {}


def apply(conn: psycopg.Connection, home: int, now: datetime | None = None) -> list[str]:
    """Store the factors of the newest runs for a home house; the profiles written.
    Preliminary runs are left out, and so are the profiles' stored values with them."""
    now = now or datetime.now(UTC)
    good = {p: v for p, v in propose(conn, home).items() if not v["preliminary"]}
    if not good:
        return []
    value = stored(conn)
    of_home = dict(value.get(str(home)) or {})
    for p, v in good.items():
        of_home[p] = {
            "run_id": v["run_id"],
            "days": v["days"],
            "applied_at": now.isoformat(),
            "factors": v["factors"],
        }
    value[str(home)] = of_home
    conn.execute(
        "INSERT INTO setting (key, value) VALUES (%s, %s)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()",
        (TRACK_SETTING, Jsonb(value)),
    )
    return sorted(good)


def clear(conn: psycopg.Connection) -> bool:
    """Back to no track record: every factor 1.0 and nothing switched off."""
    cur = conn.execute("DELETE FROM setting WHERE key = %s", (TRACK_SETTING,))
    return cur.rowcount > 0
