"""P12: the setup wizard's state and the "getting started" steps (spec 09 section 2).

The state lives in the user setting `onboarding` (`fah.api.usersettings`). Whether a
step is done is computed from the real data where the data can say it, so the list
cannot drift from the settings: a budget saved on the Settings page ticks the budget
step. Only steps whose setting has a default (the house, the profile, the alert times)
or that leave no trace (reading the plan) need the user's confirmation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg
from fastapi import Request
from fastapi.responses import Response

from fah.api.common import JSON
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
