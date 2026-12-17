"""P12: the setup wizard's state and the "getting started" steps (spec 09 section 2).

The state lives in the user setting `onboarding` (`fah.api.usersettings`). Whether a
step is done is computed from the real data where the data can say it, so the list
cannot drift from the settings: a budget saved on the Settings page ticks the budget
step. Only steps whose setting has a default (the house, the profile, the alert times)
or that leave no trace (reading the plan) need the user's confirmation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from fastapi import Query, Request
from fastapi.responses import Response

from fah.analytics import seasonality, stats
from fah.api.common import JSON
from fah.api.market import _house
from fah.api.routes import Conn, private, user_id
from fah.db import users

# (id, kind): setup steps first, in wizard order, then the three first actions.
STEPS: tuple[tuple[str, str], ...] = (
    ("house", "setup"),
    ("budget", "setup"),
    ("risk_profile", "setup"),
    ("characters", "setup"),
    ("wallet", "setup"),
    ("notifications", "setup"),
    ("plan", "action"),
    ("trade", "action"),
    ("alert", "action"),
)


@dataclass(frozen=True, slots=True)
class Facts:
    """What the user's data says, read by `read_facts`."""

    stored: frozenset[str]  # setting keys the user has saved (not defaults)
    budget: int
    profession_characters: int  # characters with at least one profession
    wallet_entries: int
    alert_rules: int
    trades: int


def step_done(step: str, facts: Facts, confirmed: frozenset[str]) -> bool:
    """One step's rule. `confirmed` is the user's `onboarding.confirmed`."""
    if step == "house":
        return "house" in confirmed or bool({"home_house", "time_zone"} & facts.stored)
    if step == "budget":
        return facts.budget > 0
    if step == "risk_profile":
        return "risk_profile" in confirmed or "risk_profile" in facts.stored
    if step == "characters":
        return facts.profession_characters > 0
    if step == "wallet":
        return facts.wallet_entries > 0
    if step == "notifications":
        return (
            "notifications" in confirmed
            or facts.alert_rules > 0
            or bool({"briefing_times", "discord"} & facts.stored)
        )
    if step == "plan":
        return "plan" in confirmed
    if step == "trade":
        return facts.trades > 0
    if step == "alert":
        return facts.alert_rules > 0
    raise ValueError(f"unknown step {step!r}")


def summarize(state: dict[str, Any], facts: Facts) -> dict[str, Any]:
    """The steps with their state, and whether the wizard and the card show."""
    confirmed = frozenset(state.get("confirmed") or ())
    steps = [{"id": s, "kind": k, "done": step_done(s, facts, confirmed)} for s, k in STEPS]
    open_steps = sum(not s["done"] for s in steps)
    return {
        "state": state,
        "steps": steps,
        "open": open_steps,
        "show_wizard": not state.get("wizard_done", False),
        "show_card": not state.get("dismissed", False) and open_steps > 0,
    }


def read_facts(conn: psycopg.Connection, uid: int) -> Facts:
    row = conn.execute(
        """
        SELECT
          (SELECT coalesce(array_agg(key), '{}') FROM user_setting WHERE user_id = %(u)s),
          (SELECT value FROM user_setting WHERE user_id = %(u)s AND key = 'budget'),
          (SELECT count(DISTINCT c.character_id) FROM character c
             JOIN character_profession p USING (character_id) WHERE c.user_id = %(u)s),
          (SELECT count(*) FROM wallet_log WHERE user_id = %(u)s),
          (SELECT count(*) FROM alert_rule WHERE user_id = %(u)s),
          (SELECT count(*) FROM trade WHERE user_id = %(u)s)
        """,
        {"u": uid},
    ).fetchone()
    assert row is not None
    budget = row[1] if isinstance(row[1], int) and not isinstance(row[1], bool) else 0
    return Facts(
        stored=frozenset(row[0]),
        budget=budget,
        profession_characters=int(row[2]),
        wallet_entries=int(row[3]),
        alert_rules=int(row[4]),
        trades=int(row[5]),
    )


@private.get("/onboarding")
def get_onboarding(request: Request, conn: Conn) -> Response:
    """The user's `onboarding` setting and the computed steps (spec 09 section 2)."""
    uid = user_id(request)
    houses = request.app.state.settings.houses
    state = users.read_settings(conn, uid, houses)["onboarding"]
    return JSON(summarize(dict(state), read_facts(conn, uid)))


# ---------------------------------------------------------------- data readiness

# What each length of history unlocks (spec 09 section 2, P12). The day counts are the
# analytics constants themselves, so the text the app shows cannot drift from the code;
# the words live in the web app, keyed by id.
MILESTONES: tuple[tuple[str, float], ...] = (
    ("now", 0.0),  # prices, order books, vendor flips, crafting at today's listing
    ("sales", max(stats.TierThresholds().min_covered_hours, stats.VOL_MIN_POINTS) / 24),
    ("fair_value", float(stats.FV_MIN_DAYS)),  # fair value, z, dip and route, crafting
    ("fair_value_full", float(stats.FV_DAYS)),  # the full fair-value window
    ("daily_cycle", float(seasonality.MIN_DAILY_DAYS)),
    ("weekly_cycle", float(seasonality.MIN_WEEKLY_DAYS)),
)


# The per-item sufficiency rules the Item page names (spec 06 sections 1 to 4).
RULES: dict[str, float] = {
    "covered_min": stats.COVERED_MIN,  # priced hourly snapshots that make a covered day
    "fv_min_days": stats.FV_MIN_DAYS,  # covered days for a fair value ...
    "fv_days": stats.FV_DAYS,  # ... in the last this many days
    "vol_min_points": stats.VOL_MIN_POINTS,  # hourly prices for volatility
    "rate_min_hours": stats.TierThresholds().min_covered_hours,  # for sales per day
    "min_daily_days": seasonality.MIN_DAILY_DAYS,
    "min_weekly_days": seasonality.MIN_WEEKLY_DAYS,
}


def readiness(first_ts: datetime | None, as_of: datetime | None) -> dict[str, Any]:
    """Days of history between the house's first and newest processed snapshot, and the
    milestones reached. An item needs these days of its own (a covered day has
    `stats.COVERED_MIN` priced snapshots), so a rarely listed item takes longer."""
    days = 0.0
    if first_ts is not None and as_of is not None:
        days = max(0.0, (as_of - first_ts).total_seconds() / 86400)
    out = [{"id": m, "days": d, "reached": days >= d} for m, d in MILESTONES]
    upcoming = next((m for m in out if not m["reached"]), None)
    return {
        "first_ts": first_ts,
        "as_of": as_of,
        "days": round(days, 2),
        "covered_min": stats.COVERED_MIN,
        "rules": RULES,
        "milestones": out,
        "next": upcoming["id"] if upcoming else None,
    }


@private.get("/readiness")
def get_readiness(request: Request, conn: Conn, house: int | None = Query(None)) -> Response:
    """How much history the house (default: the user's home house) has and what that
    unlocks (P12)."""
    h = _house(request, conn, house)
    row = conn.execute(
        "SELECT min(ts), max(ts) FROM snapshot WHERE house_id = %s AND processed_at IS NOT NULL",
        (h,),
    ).fetchone()
    first, last = (row[0], row[1]) if row else (None, None)
    return JSON({"house": h, **readiness(first, last)})
