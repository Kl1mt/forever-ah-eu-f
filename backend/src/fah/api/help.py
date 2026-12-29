"""P12: values for the help articles, and "report a problem" (spec 09 sections 1 and 2).

Every number a help article states comes from here, read from the constants the
analytics and strategy code use and from the `house` table, so the text cannot drift
from the code. The articles (`frontend/src/help/*.md`) name them as `{{key}}`; a test
fails on a key this module does not serve.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import Query, Request
from fastapi.responses import Response

from fah.alerts import channels, engine, rules
from fah.analytics import seasonality, stats
from fah.api import auth, timing
from fah.api.common import JSON, ApiError, RawBody, parse_json
from fah.api.routes import Conn, admin, private, user_id
from fah.api.usersettings import MAX_BRIEFINGS, MAX_VIEWS
from fah.backtest import truth
from fah.backtest.metrics import MIN_TRADES, PRELIMINARY_DAYS, TUNE_SHARE
from fah.db import jobs
from fah.pipeline.lifecycle import DEFAULT_PARAMS
from fah.strategy import advisor, allocator, crafting, fees, planner
from fah.strategy.generate import SALES_WINDOW_DAYS
from fah.strategy.settings import PROFILES, StrategySettings

FEEDBACK_PER_HOUR = 5  # problem reports one user may send in an hour
FEEDBACK_MAX_BODY = 4000  # the `feedback.body` check
FEEDBACK_MAX_PAGE = 200  # the `feedback.page` check


# ---------------------------------------------------------------- words (pure)


def pct(share: float) -> str:
    """0.25 -> "25%", 0.005 -> "0.5%"."""
    v = round(share * 100, 2)
    return f"{v:g}%"


def num(v: float) -> str:
    """7.0 -> "7", 0.8 -> "0.8"."""
    return f"{round(v, 4):g}"


def gold_words(copper: int) -> str:
    """Integer copper in words: "1 gold", "20 silver", "1 gold 50 silver", "5 copper"."""
    g, s, c = copper // 10_000, copper // 100 % 100, copper % 100
    parts = [f"{g:,} gold" if g else "", f"{s} silver" if s else "", f"{c} copper" if c else ""]
    return " ".join(p for p in parts if p) or "0 copper"


def tier_list(tiers: tuple[str, ...]) -> str:
    """("A",) -> "A"; ("A", "B") -> "A and B"; ("A", "B", "C") -> "A to C"."""
    if len(tiers) <= 1:
        return "".join(tiers)
    if len(tiers) == 2:
        return f"{tiers[0]} and {tiers[1]}"
    return f"{tiers[0]} to {tiers[-1]}"


def _duration(seconds: int) -> str:
    """15 minutes, 1 hour, 6 hours."""
    if seconds % 3600 == 0:
        h = seconds // 3600
        return f"{h} hour" if h == 1 else f"{h} hours"
    return f"{seconds // 60} minutes"


def code_values() -> dict[str, str]:
    """The values that live in the code (no database)."""
    d = StrategySettings()
    t = stats.TierThresholds()
    v: dict[str, str] = {
        # fees (spec 05)
        "deposit_2h": f"{fees.DEPOSIT_RATE_PCT[120]}%",
        "deposit_8h": f"{fees.DEPOSIT_RATE_PCT[480]}%",
        "deposit_24h": f"{fees.DEPOSIT_RATE_PCT[1440]}%",
        "hold_rate": pct(fees.HOLD_RATE),
        # plans (spec 07)
        "min_profit": gold_words(d.min_profit),
        "vendor_min_profit": gold_words(d.vendor_min_profit),
        "market_share": pct(d.market_share),
        "horizon_days": num(d.horizon_days),
        "stale_fill": pct(d.stale_fill),
        "max_days_to_sell": num(d.max_days_to_sell),
        "falling_knife": pct(-d.falling_knife),
        "undercut": gold_words(d.undercut),
        "class_share": pct(allocator.CLASS_SHARE),
        "finish_share": pct(allocator.FINISH_SHARE),
        "sales_window_days": num(SALES_WINDOW_DAYS),
        "max_views": num(MAX_VIEWS),  # saved views per page (Market, Flips)
        # confidence (spec 07 section 3)
        "history_full_days": num(planner.HISTORY_FULL_DAYS),
        "unknown_deposit": num(planner.UNKNOWN_DEPOSIT),
        # the backtest (spec 11)
        "backtest_min_days": num(PRELIMINARY_DAYS),
        "backtest_min_trades": num(MIN_TRADES),
        "backtest_test_share": pct(1 - TUNE_SHARE),
        "sales_check_min": num(truth.MIN_SALES),
        "sales_check_price": pct(truth.PRICE_TOL),
        # liquidity tiers and regime (spec 06 section 3)
        "tier_a_gold": gold_words(int(t.a_gold)),
        "tier_a_sold": num(t.a_sold),
        "tier_b_gold": gold_words(int(t.b_gold)),
        "tier_b_sold": num(t.b_sold),
        "tier_c_sold": num(t.c_sold),
        "tier_min_hours": num(t.min_covered_hours),
        "regime_band": pct(stats.REGIME_BAND),
        # history rules (spec 06 sections 1 to 4)
        "covered_min": num(stats.COVERED_MIN),
        "fv_days": num(stats.FV_DAYS),
        "fv_min_days": num(stats.FV_MIN_DAYS),
        "vol_min_points": num(stats.VOL_MIN_POINTS),
        "min_daily_days": num(seasonality.MIN_DAILY_DAYS),
        "min_weekly_days": num(seasonality.MIN_WEEKLY_DAYS),
        # crafting (spec 08)
        "craft_ah_risk": pct(crafting.AH_RISK),
        "craft_max_depth": num(crafting.MAX_DEPTH),
        # sales inference (spec 04 section 1)
        "price_guard": num(DEFAULT_PARAMS.price_guard_bp / 10000),
        # sell advice (spec 09 section 3)
        "advisor_falling_slope": pct(-advisor.FALLING_SLOPE),
        "advisor_falling_margin": num(advisor.FALLING_MARGIN),
        # alerts (spec 09 section 4)
        "stale_minutes": num(rules.STALE_MINUTES),
        "disk_pct": f"{rules.DISK_PCT:g}%",
        "job_fails": num(rules.JOB_FAILS),
        "digest_items": num(channels.DIGEST_ITEMS),
        "max_briefings": num(MAX_BRIEFINGS),
        "opp_alert_profit": gold_words(rules.DEFAULT_OPP_PROFIT),
        "opp_alert_confidence": num(rules.DEFAULT_OPP_CONFIDENCE),
        # problem reports
        "feedback_per_hour": num(FEEDBACK_PER_HOUR),
        # operations (P13)
        "route_times_keep": num(timing.KEEP),
        "lockout_steps": ", ".join(_duration(s) for s in auth.LOCKOUT_STEPS),
        "lockout_day_failures": num(auth.DAY_FAILURES),
        # log retention (spec 02 section 7)
        "log_retention_days": num(jobs.LOG_RETENTION_DAYS),
    }
    for tier, f in planner.TIER_FACTOR.items():
        v[f"tier_factor_{tier.lower()}"] = f"{f:.1f}"
    for name, p in PROFILES.items():
        v[f"roi_{name}"] = pct(p["min_roi"])
        v[f"position_{name}"] = pct(p["max_position_pct"])
        v[f"tiers_{name}"] = tier_list(tuple(p["tiers"]))
    return v


def house_values(rows: list[tuple[int, str, int, int]]) -> dict[str, str]:
    """`cut_<house>`, `deposit_mult_<house>` and `house_<house>` from the `house` table."""
    v: dict[str, str] = {}
    for house_id, name, cut_bps, mult in rows:
        v[f"cut_{house_id}"] = pct(cut_bps / 10000)
        v[f"deposit_mult_{house_id}"] = num(mult)
        v[f"house_{house_id}"] = name
    return v


@private.get("/help/values")
def get_help_values(request: Request, conn: Conn) -> Response:
    """Every value a help article names, as display text, keyed by name."""
    houses = request.app.state.settings.houses
    rows = conn.execute(
        "SELECT house_id, name, cut_bps, deposit_mult FROM house WHERE house_id = ANY(%s)"
        " ORDER BY house_id",
        (list(houses),),
    ).fetchall()
    return JSON({"values": {**code_values(), **house_values([tuple(r) for r in rows])}})


# ---------------------------------------------------------------- problem reports


def _body(raw: bytes) -> dict[str, Any]:
    try:
        body = parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise ApiError(400, "body must be a JSON object")
    return body


def check_feedback(body: dict[str, Any]) -> tuple[str, str]:
    """`{"body", "page"?}` -> (text, page), trimmed; ApiError 422 when invalid."""
    if set(body) - {"body", "page"}:
        raise ApiError(422, "body takes body and page")
    text, page = body.get("body"), body.get("page", "")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(422, "write what went wrong")
    if not isinstance(page, str):
        raise ApiError(422, "page must be text")
    text = text.strip()
    if len(text) > FEEDBACK_MAX_BODY:
        raise ApiError(422, f"at most {FEEDBACK_MAX_BODY} characters")
    page = page.strip()[:FEEDBACK_MAX_PAGE]
    # Only a path of this site: "//host" or "/\\host" would be an outside link in the
    # admin panel (P13 security review).
    if not re.match(r"^/(?![/\\])", page):
        page = ""
    return text, page


@private.post("/feedback")
def post_feedback(request: Request, raw: RawBody, conn: Conn) -> Response:
    """Store a problem report; admins see it in the admin panel, and Discord gets one
    line without the text, in the admins' channel."""
    text, page = check_feedback(_body(raw))
    uid = user_id(request)
    row = conn.execute(
        "SELECT count(*) FROM feedback"
        " WHERE user_id = %s AND created_at > now() - interval '1 hour'",
        (uid,),
    ).fetchone()
    if row and int(row[0]) >= FEEDBACK_PER_HOUR:
        raise ApiError(
            429, f"at most {FEEDBACK_PER_HOUR} reports an hour", headers={"Retry-After": "3600"}
        )
    row = conn.execute(
        "INSERT INTO feedback (user_id, page, body) VALUES (%s, %s, %s) RETURNING feedback_id",
        (uid, page, text),
    ).fetchone()
    assert row is not None
    st = request.app.state
    webhook = engine.channels_of(st).admin is not None
    open_n = conn.execute("SELECT count(*) FROM feedback WHERE NOT resolved").fetchone()
    n = int(open_n[0]) if open_n else 1
    link = f" {st.settings.app_url}/admin/feedback" if st.settings.app_url else ""
    engine.add_event(
        conn,
        None,  # built in: admins only, in the app and in Discord
        "feedback",
        {"text": f"**Problem report**: a new report arrived ({n} open).{link}"},
        discord=webhook,
    )
    return JSON({"feedback_id": int(row[0])}, status_code=201)


@admin.get("/admin/feedback")
def list_feedback(conn: Conn, resolved: bool | None = Query(None)) -> Response:
    """Problem reports, newest first (at most 200)."""
    rows = conn.execute(
        "SELECT f.feedback_id, f.user_id, u.username, f.created_at, f.page, f.body, f.resolved"
        " FROM feedback f LEFT JOIN app_user u USING (user_id)"
        " WHERE %(r)s::bool IS NULL OR f.resolved = %(r)s"
        " ORDER BY f.created_at DESC, f.feedback_id DESC LIMIT 200",
        {"r": resolved},
    ).fetchall()
    keys = ("feedback_id", "user_id", "username", "created_at", "page", "body", "resolved")
    items = [dict(zip(keys, r, strict=True)) for r in rows]
    open_row = conn.execute("SELECT count(*) FROM feedback WHERE NOT resolved").fetchone()
    return JSON({"items": items, "open": int(open_row[0]) if open_row else 0})


@admin.patch("/admin/feedback/{fid}")
def update_feedback(raw: RawBody, conn: Conn, fid: int) -> Response:
    """`{"resolved": bool}`."""
    body = _body(raw)
    if set(body) != {"resolved"} or not isinstance(body["resolved"], bool):
        raise ApiError(422, "body takes resolved (true or false)")
    row = conn.execute(
        "UPDATE feedback SET resolved = %s WHERE feedback_id = %s RETURNING feedback_id",
        (body["resolved"], fid),
    ).fetchone()
    if row is None:
        raise ApiError(404, "no such report")
    return JSON({"feedback_id": fid, "resolved": body["resolved"]})
