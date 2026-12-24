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
# neither shown nor used. 1: runs from before the version was stored (craft cooldowns
# ignored, unsold stock valued at the lowest listing however dear); 2: both fixed; 3:
# Blinding Powder is no longer sold to a vendor who does not take it; 4: the big transmutes
# share one cooldown, nothing is resold over a vendor's price, plans that never sold are judged.
SIM_VERSION = 4
VERSION_SQL = "coalesce((params->>'simulator')::int, 1)"
STANDARD_SQL = (
    f"status = 'ok' AND {VERSION_SQL} >= {SIM_VERSION} AND params->'changed' = '{{}}'::jsonb"
    " AND NOT coalesce((params->>'certain_only')::bool, false)"
    ' AND params->\'strategies\' @> \'["dip", "route", "vendor", "cycle", "craft"]\'::jsonb'
)
PART = "test"  # the reported part of a run (spec 11 section 4)


def factors(groups: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per `strategy:tier` the factor and whether it is switched off, from the groups of
    the test part. Under 30 closed or overdue trades: factor 1.0, never off. Vendor flips have no
    tier and no selling risk: left out."""
    out: dict[str, dict[str, Any]] = {}
    for g in groups:
        if g["tier"] is None:
            continue
        closed, hits, roi = int(g["closed"]), int(g["hits"]), g["roi"]
        late = int(g["overdue"])
        out[track_key(g["strategy"], g["tier"])] = {
            "closed": closed,
            "overdue": late,
            "hits": hits,
            "roi": roi,
            "factor": track_factor(hits, closed + late),
            "off": closed + late >= MIN_TRADES and roi is not None and roi < 0,
        }
    return out


def latest(
    conn: psycopg.Connection, home: int, blackwater: bool = False
) -> dict[str, dict[str, Any]]:
    """Per profile the newest standard run for a home house, with or without trades on
    Blackwater: what it covered and the groups of its test part."""
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT DISTINCT ON (params->>'profile') run_id, params->>'profile' AS profile,"  # noqa: S608
            " finished_at, lower(span) AS start, upper(span) AS until,"
            " (metrics->>'days')::float8 AS days, (metrics->>'preliminary')::bool AS preliminary,"
            " metrics->'parts'->%s->'groups' AS groups"
            f" FROM backtest_run WHERE {STANDARD_SQL} AND (params->>'home')::int = %s"
            " AND coalesce((params->>'blackwater')::bool, true) = %s"
            " ORDER BY params->>'profile', run_id DESC",
            (PART, home, blackwater),
        ).fetchall()
    return {r["profile"]: r for r in rows if r["profile"] in PROFILES}


def of_rows(run: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """What a recommendation of a strategy and tier shows: closed trades, how many made
    money, how many were still open at the end and how many of those are overdue. `enough`
    false: under 30 closed or overdue trades, no share is shown."""
    if run is None:
        return {}
    return {
        track_key(g["strategy"], g["tier"]): {
            "closed": g["closed"],
            "hits": g["hits"],
            "open": g["open"],
            "overdue": g["overdue"],
            "enough": g["closed"] + g["overdue"] >= MIN_TRADES,
            "days": run["days"],
            "preliminary": run["preliminary"],
        }
        for g in run["groups"]
    }


def propose(
    conn: psycopg.Connection, home: int, blackwater: bool = False
) -> dict[str, dict[str, Any]]:
    """Per profile what the newest standard run would set. A preliminary run sets
    nothing (spec 11 section 4)."""
    return {
        p: {
            "run_id": r["run_id"],
            "days": r["days"],
            "preliminary": r["preliminary"],
            "factors": factors(r["groups"]),
        }
        for p, r in latest(conn, home, blackwater).items()
    }


def stored(conn: psycopg.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT value FROM setting WHERE key = %s", (TRACK_SETTING,)).fetchone()
    return dict(row[0]) if row and isinstance(row[0], dict) else {}


def apply(
    conn: psycopg.Connection, home: int, blackwater: bool = False, now: datetime | None = None
) -> list[str]:
    """Store the factors of the newest runs for a home house; the profiles written.
    Preliminary runs are left out, and so are the profiles' stored values with them. All
    users of a home house share its plans and so this record: with a user who trades on
    Blackwater, take the runs that do (`blackwater`), which cover the routes as well."""
    now = now or datetime.now(UTC)
    good = {p: v for p, v in propose(conn, home, blackwater).items() if not v["preliminary"]}
    if not good:
        return []
    value = stored(conn)
    of_home = dict(value.get(str(home)) or {})
    for p, v in good.items():
        of_home[p] = {
            "run_id": v["run_id"],
            "days": v["days"],
            "blackwater": blackwater,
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
