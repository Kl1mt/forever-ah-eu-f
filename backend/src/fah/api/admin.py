"""P09B admin endpoints: accounts and read-only insight into a user's data (spec 09).

Every route is on `routes.admin`: non-admins get 403. Admins cannot see passwords; a
reset sets a new one, which ends that user's sessions. A created account and a reset
password must be changed by the user at the next login (P12).
"""

from __future__ import annotations

from typing import Any

import psycopg
from fastapi import Request
from fastapi.responses import Response

from fah.api import auth
from fah.api.common import JSON, ApiError, RawBody, parse_json
from fah.api.opportunities import plan_with_others
from fah.api.routes import Conn, admin, settings_body, user_id
from fah.db import users

INSIGHT = ("settings", "plan")


def _body(raw: bytes) -> dict[str, Any]:
    try:
        body = parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise ApiError(400, "body must be a JSON object")
    return body


def _user_or_404(conn: psycopg.Connection, uid: int) -> users.User:
    user = users.get_user(conn, uid)
    if user is None:
        raise ApiError(404, f"no user {uid}")
    return user


def _summary(conn: psycopg.Connection) -> dict[int, dict[str, Any]]:
    """Per user: budget, profile, home house and number of characters."""
    out: dict[int, dict[str, Any]] = {}
    for uid, key, value in conn.execute(
        "SELECT user_id, key, value FROM user_setting"
        " WHERE key IN ('budget', 'risk_profile', 'home_house')"
    ).fetchall():
        out.setdefault(int(uid), {})[key] = value
    for uid, n in conn.execute(
        "SELECT user_id, count(*) FROM character GROUP BY user_id"
    ).fetchall():
        out.setdefault(int(uid), {})["characters"] = int(n)
    return out


@admin.get("/admin/users")
def list_users(conn: Conn) -> Response:
    summary = _summary(conn)
    items = [
        {
            **u.public(),
            "budget": summary.get(u.user_id, {}).get("budget"),
            "risk_profile": summary.get(u.user_id, {}).get("risk_profile"),
            "home_house": summary.get(u.user_id, {}).get("home_house"),
            "characters": summary.get(u.user_id, {}).get("characters", 0),
        }
        for u in users.list_users(conn)
    ]
    return JSON({"items": items, "total": len(items)})


@admin.post("/admin/users")
def create_user(raw: RawBody, conn: Conn) -> Response:
    """Body `{"username", "password", "is_admin"?}`; 409 when the name is taken."""
    body = _body(raw)
    is_admin = body.get("is_admin", False)
    if not isinstance(is_admin, bool):
        raise ApiError(422, "is_admin must be true or false")
    try:
        name = users.check_username(body.get("username"))
        password = users.check_password(body.get("password"))
        if users.find_user(conn, name) is not None:
            raise users.UsernameTakenError(f"username {name!r} is taken")
        user = users.create_user(
            conn, name, auth.hash_password(password), is_admin=is_admin, must_change_password=True
        )
    except users.UsernameTakenError as exc:
        raise ApiError(409, str(exc)) from exc
    except users.UserError as exc:
        raise ApiError(422, str(exc)) from exc
    return JSON({"user": user.public()}, status_code=201)


@admin.patch("/admin/users/{uid}")
def update_user(request: Request, raw: RawBody, conn: Conn, uid: int) -> Response:
    """Body with any of `disabled`, `is_admin` (booleans) and `password` (a new one).
    An admin cannot disable or demote themself, and the last admin stays."""
    body = _body(raw)
    if not body or set(body) - {"disabled", "is_admin", "password"}:
        raise ApiError(422, "body takes disabled, is_admin and password")
    for key in ("disabled", "is_admin"):
        if key in body and not isinstance(body[key], bool):
            raise ApiError(422, f"{key} must be true or false")
    _user_or_404(conn, uid)
    if uid == user_id(request) and (body.get("disabled") or body.get("is_admin") is False):
        raise ApiError(422, "you cannot disable yourself or remove your own admin rights")
    try:
        if "password" in body:
            password = users.check_password(body["password"])
            # Another user's new password is the admin's choice: they replace it at
            # their next login (P12). An admin setting their own does not.
            users.set_password_hash(
                conn,
                uid,
                auth.hash_password(password),
                must_change_password=uid != user_id(request),
            )
        if "disabled" in body or "is_admin" in body:
            users.update_flags(
                conn, uid, disabled=body.get("disabled"), is_admin=body.get("is_admin")
            )
    except users.UserError as exc:
        raise ApiError(422, str(exc)) from exc
    return JSON({"user": _user_or_404(conn, uid).public()})


@admin.get("/admin/users/{uid}")
def user_insight(request: Request, conn: Conn, uid: int) -> Response:
    """Read-only view of a user's settings, characters and today's plan (decision 2)."""
    user = _user_or_404(conn, uid)
    houses = request.app.state.settings.houses
    body = settings_body(conn, uid, houses)
    return JSON(
        {
            "user": user.public(),
            "settings": body["settings"],
            "professions": body["professions"],
            "options": body["options"],
            "plan": plan_with_others(conn, houses, uid),
        }
    )
