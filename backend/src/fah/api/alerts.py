"""P11 endpoints: alert rules, event history, the test message (spec 09 sections 1, 4).

Rules and events are per user. Built-in rules and their events (`user_id` NULL) are
visible to admins only; every user sees whether the collector is stale (the banner).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import psycopg
from fastapi import Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fah.alerts import channels as ch
from fah.alerts import engine
from fah.alerts import rules as r
from fah.api import auth
from fah.api.common import JSON, ApiError, RawBody, parse_json
from fah.api.market import _st, _uid
from fah.api.routes import Conn, private

TESTS_PER_MINUTE = 1  # test messages per user (P13)

MAX_RULES = 200  # per user
MAX_EVENTS = 200  # per page


def _admin(request: Request) -> bool:
    return bool(request.state.user.is_admin)


def _body(raw: bytes) -> dict[str, Any]:
    try:
        body = parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise ApiError(400, "body must be a JSON object")
    return body


_LINK = re.compile(r"\[(\*\*.*?\*\*)\]\(<[^>]*>\)")
_MARK = re.compile(r"\\(.)|\*\*|__")


def plain(markdown: str) -> str:
    """Discord markdown as plain text for the in-app list: links, bold and underline
    marks go, and an escaped character (`channels.escape`: part of a name or an error
    text, not markdown) comes back as it was."""
    return _MARK.sub(lambda m: m.group(1) or "", _LINK.sub(r"\1", markdown))


def _rules(conn: psycopg.Connection, uid: int, rule_id: int | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT a.rule_id, a.kind, a.params, a.enabled, a.created_at, a.updated_at,"
            " i.item_id, i.name, s.suffix_name, i.icon, i.quality,"
            " (SELECT count(*) FROM alert_state t WHERE t.rule_id = a.rule_id) AS active,"
            " (SELECT max(fired_at) FROM alert_event e WHERE e.rule_id = a.rule_id) AS last_fired"
            " FROM alert_rule a LEFT JOIN sku s ON s.sku_id = (a.params->>'sku_id')::int"
            " LEFT JOIN item i ON i.item_id = s.item_id"
            " WHERE a.user_id = %s AND (%s::int IS NULL OR a.rule_id = %s) ORDER BY a.rule_id",
            (uid, rule_id, rule_id),
        ).fetchall()
    return rows


def _one(conn: psycopg.Connection, uid: int, rule_id: int) -> dict[str, Any]:
    rows = _rules(conn, uid, rule_id)
    if not rows:
        raise ApiError(404, "no such alert rule")
    return rows[0]


@private.get("/alerts")
def list_rules(request: Request, conn: Conn) -> Response:
    uid = _uid(request)
    body: dict[str, Any] = {
        "rules": _rules(conn, uid),
        # a Discord channel is set up for my account (the admin lists them in `.env`)
        "discord": engine.channels_of(_st(request)).of(request.state.user.username) is not None,
        "options": {
            "kinds": list(r.USER_KINDS),
            "fields": list(r.PRICE_FIELDS),
            "strategies": ["dip", "route", "vendor", "cycle", "craft"],
            "houses": list(_st(request).settings.houses),
        },
        "defaults": {
            "min_profit": r.DEFAULT_OPP_PROFIT,
            "min_confidence": r.DEFAULT_OPP_CONFIDENCE,
        },
    }
    if _admin(request):
        body["builtin"] = [
            {"kind": k, "enabled": e}
            for k, e in conn.execute(
                "SELECT kind, enabled FROM alert_rule WHERE user_id IS NULL ORDER BY rule_id"
            )
        ]
    return JSON(body)


def _check(kind: Any, params: Any, request: Request) -> dict[str, Any]:
    try:
        return r.validate(kind, params, _st(request).settings.houses)
    except r.RuleError as exc:
        raise ApiError(422, str(exc)) from exc


def _sku_known(conn: psycopg.Connection, params: dict[str, Any]) -> None:
    if (
        "sku_id" in params
        and not conn.execute("SELECT 1 FROM sku WHERE sku_id = %s", (params["sku_id"],)).fetchone()
    ):
        raise ApiError(422, "no such sku")


@private.post("/alerts")
def create_rule(request: Request, raw: RawBody, conn: Conn) -> Response:
    uid = _uid(request)
    body = _body(raw)
    params = _check(body.get("kind"), body.get("params"), request)
    enabled = body.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ApiError(422, "enabled must be true or false")
    _sku_known(conn, params)
    n = conn.execute("SELECT count(*) FROM alert_rule WHERE user_id = %s", (uid,)).fetchone()
    if n is not None and n[0] >= MAX_RULES:
        raise ApiError(422, f"at most {MAX_RULES} alert rules per user")
    row = conn.execute(
        "INSERT INTO alert_rule (user_id, kind, params, enabled) VALUES (%s, %s, %s, %s)"
        " RETURNING rule_id",
        (uid, body["kind"], Jsonb(params), enabled),
    ).fetchone()
    assert row is not None
    return JSON(_one(conn, uid, int(row[0])), status_code=201)


@private.put("/alerts/{rule_id}")
def update_rule(request: Request, raw: RawBody, conn: Conn, rule_id: int) -> Response:
    """Change params and/or enabled. New params re-arm the rule (its state is cleared),
    and so does turning it off or on: a rule that is off is not evaluated, so what held
    before says nothing about now (P15, G2-1)."""
    uid = _uid(request)
    old = _one(conn, uid, rule_id)
    body = _body(raw)
    if "kind" in body and body["kind"] != old["kind"]:
        raise ApiError(422, "the kind of a rule cannot change; create a new rule")
    with conn.transaction():
        if "params" in body:
            params = _check(old["kind"], body["params"], request)
            _sku_known(conn, params)
            conn.execute(
                "UPDATE alert_rule SET params = %s, updated_at = now() WHERE rule_id = %s",
                (Jsonb(params), rule_id),
            )
            conn.execute("DELETE FROM alert_state WHERE rule_id = %s", (rule_id,))
        if "enabled" in body:
            if not isinstance(body["enabled"], bool):
                raise ApiError(422, "enabled must be true or false")
            conn.execute(
                "UPDATE alert_rule SET enabled = %s, updated_at = now() WHERE rule_id = %s",
                (body["enabled"], rule_id),
            )
            if body["enabled"] != old["enabled"]:
                conn.execute("DELETE FROM alert_state WHERE rule_id = %s", (rule_id,))
    return JSON(_one(conn, uid, rule_id))


@private.delete("/alerts/{rule_id}")
def delete_rule(request: Request, conn: Conn, rule_id: int) -> Response:
    uid = _uid(request)
    _one(conn, uid, rule_id)
    conn.execute("DELETE FROM alert_rule WHERE rule_id = %s AND user_id = %s", (rule_id, uid))
    return Response(status_code=204)


@private.get("/alerts/events")
def events(
    request: Request,
    conn: Conn,
    limit: int = Query(50, ge=1, le=MAX_EVENTS),
    before: int | None = Query(None, ge=1),
) -> Response:
    """The user's events, newest first (admins also see built-in ones); `before` pages by
    event id. `active`: built-in alerts that hold now (admins); `stale`: the collector
    is stale (everyone, for the banner)."""
    uid, admin = _uid(request), _admin(request)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT e.event_id, e.rule_id, e.kind, e.subject, e.fired_at, e.payload,"
            " e.delivered, e.sent_at, e.user_id IS NULL AS builtin FROM alert_event e"
            " WHERE (e.user_id = %s OR (%s AND e.user_id IS NULL))"
            " AND (%s::bigint IS NULL OR e.event_id < %s)"
            " AND NOT (e.kind = 'digest' AND coalesce((e.payload->>'n')::int, 0) = 0)"
            " ORDER BY e.event_id DESC LIMIT %s",
            (uid, admin, before, before, limit),
        ).fetchall()
    names = engine.house_names(conn)
    for x in rows:
        x["text"] = plain(ch.line(ch.Event(x["event_id"], x["kind"], x["payload"]), "", names))
        x["payload"].pop("keys", None)
    active = engine.active_builtin(conn)
    return JSON(
        {
            "events": rows,
            "next_before": rows[-1]["event_id"] if len(rows) == limit else None,
            "active": active if admin else [],
            "stale": any(a["kind"] == "collector_stale" for a in active),
        }
    )


@private.post("/alerts/test")
def send_test(request: Request, conn: Conn) -> Response:
    """An in-app test event, and a Discord message to the caller's own channel when the
    account has one."""
    st = _st(request)
    user = request.state.user
    if not hasattr(st, "test_rate"):
        st.test_rate = auth.RateLimit(TESTS_PER_MINUTE)
    wait = st.test_rate.hit(user.user_id)
    if wait:
        raise ApiError(
            429, "one test message a minute; try again shortly", headers={"Retry-After": str(wait)}
        )
    channel = engine.channels_of(st).of(user.username)
    text = f"Test message from Forever AH Trader, sent by {ch.escape(user.username)}."
    eid = engine.add_event(conn, user.user_id, "test", {"text": text}, discord=channel is not None)
    result = "off"
    if channel is not None:
        engine.deliver_to(
            conn, user.user_id, user.username, channel, st.settings, datetime.now(UTC)
        )
        row = conn.execute(
            "SELECT delivered FROM alert_event WHERE event_id = %s", (eid,)
        ).fetchone()
        result = "sent" if row and row[0] else "failed"
    return JSON({"event_id": eid, "discord": result})
