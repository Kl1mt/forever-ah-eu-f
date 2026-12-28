"""P05 endpoints: health, login, houses, settings, diagnostics, system, job runs.

P09B: sessions belong to a user (`request.state.user`); settings are the user's own;
diagnostics, system and job runs are on the `admin` router."""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from fah.api import auth, usersettings
from fah.api.common import (
    JSON,
    ApiError,
    Page,
    RawBody,
    page_params,
    paged,
    parse_json,
    utc_now,
)
from fah.collector import archive
from fah.collector.maintenance import disk_use
from fah.collector.poller import STALE_AFTER, collector_stale, streams
from fah.db import users
from fah.metadata.coverage import coverage
from fah.pipeline.run import PIPELINE_VERSION
from fah.strategy import craft_job, generate

log = logging.getLogger(__name__)
SNAPSHOT_INTERVAL = timedelta(hours=1)
COVERAGE_TTL_S = 600.0


def _state(request: Request) -> Any:
    return request.app.state


def get_conn(request: Request) -> Any:
    """A pooled connection for the request (autocommit, time zone UTC)."""
    pool = _state(request).pool
    with pool.connection() as conn:
        yield conn


# P12: while an account's password was set by someone else, only these paths answer;
# everything else is a 403 with this message (the web app shows the password step).
PASSWORD_CHANGE_REQUIRED = "password_change_required"  # noqa: S105 (an error code)
PASSWORD_CHANGE_PATHS = frozenset({"/api/session", "/api/password", "/api/logout"})


def require_session(request: Request) -> users.User:
    """The logged-in user, or 401. The cookie must be valid, the user exist and be
    enabled, and neither the password changed nor the user logged out or been disabled
    since the cookie was issued. A user who must change their password gets 403
    `password_change_required` outside `PASSWORD_CHANGE_PATHS`."""
    st = _state(request)
    got = st.sessions.read(request.cookies.get(auth.COOKIE_NAME))
    if got is None:
        raise ApiError(401, "not logged in")
    uid, fp = got
    with st.pool.connection() as conn:
        user = users.get_user(conn, uid)
        if (
            user is None
            or user.disabled
            or not auth.SessionCodec.matches(fp, user.password_hash, user.session_epoch)
        ):
            raise ApiError(401, "not logged in")
        users.touch_seen(conn, uid)
    if user.must_change_password and request.url.path not in PASSWORD_CHANGE_PATHS:
        raise ApiError(403, PASSWORD_CHANGE_REQUIRED)
    wait = st.rate.hit(uid)
    if not wait and request.method in auth.UNSAFE_METHODS:
        wait = st.write_rate.hit(uid)
    if wait:
        raise ApiError(
            429, "too many requests; try again shortly", headers={"Retry-After": str(wait)}
        )
    request.state.user = user
    return user


def require_admin(user: Annotated[users.User, Depends(require_session)]) -> users.User:
    if not user.is_admin:
        raise ApiError(403, "admin only")
    return user


def user_id(request: Request) -> int:
    """The session user's id (set by `require_session` on every private route)."""
    return int(request.state.user.user_id)


Conn = Annotated[Any, Depends(get_conn)]
PageQ = Annotated[Page, Depends(page_params)]
UserDep = Annotated[users.User, Depends(require_session)]

public = APIRouter(prefix="/api")
private = APIRouter(prefix="/api", dependencies=[Depends(require_session)])
admin = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])


# ---------------------------------------------------------------- health, login


def _streams(conn: psycopg.Connection, houses: tuple[int, ...]) -> list[dict[str, Any]]:
    now = utc_now()
    rows = conn.execute(
        "SELECT DISTINCT ON (house_id, kind) house_id, kind, ts, n_rows, processed_at,"
        " pipeline_version, flows_done FROM snapshot ORDER BY house_id, kind, ts DESC"
    ).fetchall()
    latest = {(r[0], r[1]): r for r in rows}
    counts = dict(
        ((h, k), n)
        for h, k, n in conn.execute(
            "SELECT house_id, kind, count(*) FROM snapshot"
            " WHERE ts > now() - interval '24 hours' GROUP BY 1, 2"
        ).fetchall()
    )
    out = []
    for house, kind in streams(houses):
        r = latest.get((house, kind))
        if r is None:
            out.append({"house_id": house, "kind": kind, "latest_ts": None})
            continue
        ts = r[2]
        out.append(
            {
                "house_id": house,
                "kind": kind,
                "latest_ts": ts,
                "age_minutes": round((now - ts).total_seconds() / 60, 1),
                "next_expected_ts": ts + SNAPSHOT_INTERVAL,
                "n_rows": r[3],
                "processed_at": r[4],
                "pipeline_version": r[5],
                "flows_done": r[6],
                "snapshots_24h": counts.get((house, kind), 0),
            }
        )
    return out


@public.get("/health")
def health(request: Request) -> Response:
    settings = _state(request).settings
    try:
        with _state(request).pool.connection(timeout=5) as conn:
            stale = collector_stale(conn, settings.houses)
            stream_rows = _streams(conn, settings.houses)
    except Exception as exc:
        return JSON({"ok": False, "database": False, "error": type(exc).__name__}, status_code=503)
    return JSON(
        {
            "ok": not stale.stale,
            "database": True,
            "collector_stale": stale.stale,
            "stale_streams": sorted(stale.streams),
            "stale_after_minutes": int(STALE_AFTER.total_seconds() // 60),
            "snapshot_ts": stale.newest_ts,
            "streams": stream_rows,
            "now": utc_now(),
        }
    )


def _set_session(request: Request, resp: Response, user: users.User) -> None:
    st = _state(request)
    resp.set_cookie(
        auth.COOKIE_NAME,
        st.sessions.issue(user.user_id, user.password_hash, user.session_epoch),
        max_age=auth.SESSION_SECONDS,
        httponly=True,
        secure=st.settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _json_body(raw: bytes, hint: str) -> Any:
    try:
        return parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, f"body must be JSON: {hint}") from exc


def _locked(wait: int, what: str = "failed logins") -> ApiError:
    return ApiError(429, f"too many {what}; try again later", {"Retry-After": str(wait)})


@public.post("/login")
def login(request: Request, raw: RawBody) -> Response:
    """Body `{"username", "password"}`. Five failures in 15 minutes, or twenty in a day,
    lock the address and the username (429 with Retry-After): 15 minutes, longer on
    repeated lockouts (`auth.LOCKOUT_STEPS`), a day after twenty; a locked account is
    reported to the admins."""
    st = _state(request)
    # The prefix keeps an address apart from the usernames' keys ("user:...").
    addr = "addr:" + auth.client_addr(request)
    body = _json_body(raw, '{"username": "...", "password": "..."}')
    body = body if isinstance(body, dict) else {}
    username, password = body.get("username"), body.get("password")
    if not isinstance(username, str) or not username.strip():
        raise ApiError(400, "username is required")
    if not isinstance(password, str) or not password:
        raise ApiError(400, "password is required")
    name = username.strip()
    name_key = _name_key(name)
    with st.pool.connection() as conn:
        if st.settings.app_password_hash:
            # Also here, not only at start: the API may start before `fah migrate`.
            users.bootstrap_admin(
                conn, st.settings.app_password_hash.get(), st.settings.admin_username
            )
        # Every account name is ASCII (users.USERNAME_RE). Anything else cannot be an
        # account, and is not looked up: PostgreSQL's lower() and Python's casefold()
        # differ outside ASCII, so a look-alike name could find an account under a
        # lockout key of its own (P13 security review).
        user = users.find_user(conn, name) if users.USERNAME_RE.match(name) else None
        if user is not None:
            _lift_on_request(st, conn, user)
    # The try is counted before the password is checked, and no pooled connection is
    # held while argon2 runs: logins run in threads, several at a time (P15 h1-2).
    wait, (name_locked, addr_locked) = st.lockout.attempt(name_key, addr)
    if wait:
        raise _locked(wait)
    ok = auth.verify_password(user.password_hash if user else "", password)
    if not ok or user is None:
        if name_locked and user is not None:
            with st.pool.connection() as conn:
                _lockout_alert(request, conn, user.username, name_locked, name_key)
        locked = max(name_locked, addr_locked)
        if locked:
            raise _locked(locked)
        raise ApiError(401, "wrong username or password")
    st.lockout.succeed(addr)
    st.lockout.succeed(name_key)
    if user.disabled:
        raise ApiError(403, "this account is disabled")
    with st.pool.connection() as conn:
        users.touch_login(conn, user.user_id)
    resp = JSON({"ok": True, "user": _session_user(user)})
    _set_session(request, resp, user)
    return resp


def _name_key(username: str) -> str:
    """The lockout key of a username: one for every spelling."""
    return "user:" + username.strip().casefold()[:64]


def _lift_on_request(st: Any, conn: psycopg.Connection, user: users.User) -> None:
    """`fah users unlock <name>` cannot reach the lockout, which is in this process's
    memory: it sets a flag on the account, and the next login for the name ends here."""
    if user.unlock_requested and users.take_unlock(conn, user.user_id):
        was_locked = st.lockout.lift(_name_key(user.username))
        log.info(
            "login lock of %s lifted on request (%s)",
            user.username,
            "it was locked" if was_locked else "no lock was in force",
        )


def _lockout_alert(
    request: Request, conn: psycopg.Connection, username: str, seconds: int, key: str
) -> None:
    """Tell the admins (in the app and in the admins' Discord channel) that an account
    was locked. No address."""
    from fah.alerts import engine
    from fah.alerts.channels import escape

    st = _state(request)
    webhook = engine.channels_of(st).admin is not None
    span = f"{seconds // 3600} h" if seconds >= 3600 else f"{seconds // 60} min"
    n = st.lockout.strikes(key)
    engine.add_event(
        conn,
        None,
        "login_lockout",
        {
            "text": f"**Login lockout**: the account {escape(username)} is locked for {span}"
            f" after repeated wrong passwords (lockout {n} in a row)."
        },
        subject=username,
        discord=webhook,
    )


def _session_user(user: users.User) -> dict[str, Any]:
    return {
        "user_id": user.user_id,
        "username": user.username,
        "is_admin": user.is_admin,
        "must_change_password": user.must_change_password,
    }


@private.post("/password")
def change_password(request: Request, user: UserDep, raw: RawBody) -> Response:
    """Body `{"current", "new"}`. Ends every other session of the user; this one gets a
    new cookie. A wrong `current` counts on the username's lock like a wrong login
    (P15 h1-3): whoever holds a session cannot guess the password without limit."""
    st = _state(request)
    body = _json_body(raw, '{"current": "...", "new": "..."}')
    body = body if isinstance(body, dict) else {}
    current, new = body.get("current"), body.get("new")
    name_key = _name_key(user.username)
    if user.unlock_requested:
        with st.pool.connection() as conn:
            _lift_on_request(st, conn, user)
    wait, (locked,) = st.lockout.attempt(name_key)
    if wait:
        raise _locked(wait, "wrong passwords")
    if not isinstance(current, str) or not auth.verify_password(user.password_hash, current):
        if locked:
            with st.pool.connection() as conn:
                _lockout_alert(request, conn, user.username, locked, name_key)
            raise _locked(locked, "wrong passwords")
        raise ApiError(403, "the current password is wrong")
    st.lockout.succeed(name_key)
    try:
        new = users.check_password(new)
    except users.UserError as exc:
        raise ApiError(422, str(exc)) from exc
    if user.must_change_password and new == current:
        raise ApiError(422, "choose a password different from the one you were given")
    new_hash = auth.hash_password(new)  # before a pooled connection is taken
    with st.pool.connection() as conn:
        users.set_password_hash(conn, user.user_id, new_hash)
        fresh = users.get_user(conn, user.user_id)
    assert fresh is not None
    resp = JSON({"ok": True})
    _set_session(request, resp, fresh)
    return resp


@private.post("/logout")
def logout(request: Request, conn: Conn) -> Response:
    """Ends every session of the user on the server, on the other devices too (P15, the
    user's answer Q5), and clears this browser's cookie."""
    users.end_sessions(conn, user_id(request))
    resp = JSON({"ok": True})
    resp.delete_cookie(
        auth.COOKIE_NAME,
        path="/",
        httponly=True,
        secure=_state(request).settings.cookie_secure,
        samesite="lax",
    )
    return resp


@private.get("/session")
def session(user: UserDep) -> Response:
    return JSON({"authenticated": True, "user": _session_user(user)})


# ---------------------------------------------------------------- houses, settings


@private.get("/houses")
def houses(request: Request, conn: Conn) -> Response:
    enabled = set(_state(request).settings.houses)
    rows = conn.execute(
        "SELECT h.house_id, h.name, h.faction, h.cut_bps, h.deposit_mult,"
        " (SELECT max(ts) FROM snapshot s WHERE s.house_id = h.house_id AND kind = 'auctions'),"
        " (SELECT max(ts) FROM snapshot s WHERE s.house_id = h.house_id"
        "  AND kind = 'commodities')"
        " FROM house h ORDER BY h.house_id"
    ).fetchall()
    items = [
        {
            "house_id": r[0],
            "name": r[1],
            "faction": r[2],
            "cut_bps": r[3],
            "deposit_mult": r[4],
            "collected": r[0] in enabled,
            "latest_ts": {"auctions": r[5], "commodities": r[6]},
        }
        for r in rows
    ]
    newest = [t for r in rows for t in (r[5], r[6]) if t is not None]
    return JSON({"items": items, "snapshot_ts": max(newest) if newest else None})


def _crafting_professions(
    conn: psycopg.Connection, settings: dict[str, Any]
) -> list[dict[str, Any]]:
    """What the characters can craft for the home house (spec 08 section 2)."""
    neutral = generate.blackwater(generate.load_houses(conn))
    return usersettings.professions_of(
        usersettings.crafters(settings["characters"], settings["home_house"], neutral)
    )


def settings_body(conn: psycopg.Connection, uid: int, houses: tuple[int, ...]) -> dict[str, Any]:
    """A user's settings with defaults, options and the union of professions."""
    settings = users.read_settings(conn, uid, houses)
    profs = conn.execute("SELECT profession_id, name FROM profession ORDER BY name").fetchall()
    # P12: what each profile trades, as generation runs it (defaults plus the
    # installation's overrides), so the wizard and Settings never restate the numbers.
    profiles = {
        name: {
            "min_roi": s.min_roi,
            "tiers": list(s.tiers),
            "max_position_pct": s.max_position_pct,
            "min_profit": s.min_profit,
        }
        for name, s in generate.profile_settings(conn, settings["home_house"]).items()
    }
    return {
        "settings": settings,
        "professions": _crafting_professions(conn, settings),
        "defaults": usersettings.DEFAULTS,
        "options": {
            "home_house": list(houses),
            "risk_profile": list(usersettings.RISK_PROFILES),
            "professions": [{"id": r[0], "name": r[1]} for r in profs],
            "profiles": profiles,
        },
    }


@private.get("/settings")
def get_settings(request: Request, conn: Conn) -> Response:
    return JSON(settings_body(conn, user_id(request), _state(request).settings.houses))


@private.put("/settings")
def put_settings(request: Request, raw: RawBody, conn: Conn) -> Response:
    houses_ = _state(request).settings.houses
    uid = user_id(request)
    try:
        body = parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    try:
        values = usersettings.validate_update(body, houses_)
    except usersettings.SettingError as exc:
        raise ApiError(422, str(exc)) from exc
    try:
        users.write_settings(conn, uid, values)
    except psycopg.errors.UniqueViolation as exc:
        # The table's index compares names with lower(), the check with casefold():
        # a capital I with a dot and "i" are two names for the check and one for the index.
        raise ApiError(422, "two characters have the same name") from exc
    settings = users.read_settings(conn, uid, houses_)
    recalculated = False
    if (
        craft_job.RECALC_KEYS & values.keys()
        and conn.execute("SELECT 1 FROM recipe WHERE status = 'ok' LIMIT 1").fetchone()
    ):
        # Recipes otherwise wait for the next snapshot (up to an hour) to see the change.
        craft_job.run_user(conn, uid)
        recalculated = True
    return JSON(
        {
            "settings": settings,
            "professions": _crafting_professions(conn, settings),
            "recalculated": recalculated,
        }
    )


# ---------------------------------------------------------------- diagnostics, system

DIAG_SORT = {"run_at": "run_at", "name": "name", "house_id": "house_id"}


@admin.get("/diagnostics")
def diagnostics(
    conn: Conn,
    page: PageQ,
    name: str | None = Query(None, max_length=60),
    house: int | None = Query(None),
    latest: bool = Query(True, description="only the newest row per name and house"),
) -> Response:
    where: list[str] = []
    args: list[Any] = []
    if name:
        where.append("name = %s")
        args.append(name)
    if house is not None:
        where.append("house_id = %s")
        args.append(house)
    cond = ("WHERE " + " AND ".join(where)) if where else ""
    base = (
        f"SELECT DISTINCT ON (name, house_id) * FROM diagnostic {cond}"  # noqa: S608
        " ORDER BY name, house_id, run_at DESC"
        if latest
        else f"SELECT * FROM diagnostic {cond}"  # noqa: S608
    )
    order = page.order_by(DIAG_SORT, "run_at")
    total = conn.execute(f"SELECT count(*) FROM ({base}) d", args).fetchone()[0]  # noqa: S608
    rows = conn.execute(
        f"SELECT name, run_at, house_id, ok, result FROM ({base}) d"  # noqa: S608
        f" ORDER BY {order}, diagnostic_id DESC LIMIT %s OFFSET %s",
        [*args, page.limit, page.offset],
    ).fetchall()
    items = [
        {"name": r[0], "run_at": r[1], "house_id": r[2], "ok": r[3], "result": r[4]} for r in rows
    ]
    return JSON(paged(items, total, page))


JOB_SORT = {"started_at": "started_at", "job": "job", "status": "status", "duration": "dur"}


@admin.get("/jobs")
def jobs(
    conn: Conn,
    page: PageQ,
    job: str | None = Query(None, max_length=60),
    status: str | None = Query(None, pattern="^(running|ok|failed|skipped)$"),
) -> Response:
    where: list[str] = []
    args: list[Any] = []
    if job:
        where.append("job = %s")
        args.append(job)
    if status:
        where.append("status = %s")
        args.append(status)
    cond = ("WHERE " + " AND ".join(where)) if where else ""
    order = page.order_by(JOB_SORT, "started_at")
    total = conn.execute(f"SELECT count(*) FROM job_run {cond}", args).fetchone()[0]  # noqa: S608
    rows = conn.execute(
        "SELECT job_run_id, job, started_at, finished_at, status, detail, error,"  # noqa: S608
        " extract(epoch FROM finished_at - started_at) AS dur"
        f" FROM job_run {cond} ORDER BY {order}, job_run_id DESC"
        " LIMIT %s OFFSET %s",
        [*args, page.limit, page.offset],
    ).fetchall()
    items = [
        {
            "id": r[0],
            "job": r[1],
            "started_at": r[2],
            "finished_at": r[3],
            "status": r[4],
            "detail": r[5],
            "error": r[6],
            "duration_s": round(float(r[7]), 2) if r[7] is not None else None,
        }
        for r in rows
    ]
    return JSON(paged(items, total, page))


def _cached_coverage(request: Request, conn: psycopg.Connection) -> dict[str, Any]:
    st = _state(request)
    cached = getattr(st, "coverage_cache", None)
    now = time.monotonic()
    if cached is None or now - cached[0] > COVERAGE_TTL_S:
        cached = (now, coverage(conn), utc_now())
        st.coverage_cache = cached
    return {**cached[1], "computed_at": cached[2]}


@admin.get("/system")
def system(request: Request, conn: Conn) -> Response:
    settings = _state(request).settings
    tables = conn.execute(
        "SELECT c.relname,"
        " coalesce((SELECT sum(pg_total_relation_size(t.relid))"
        "   FROM pg_partition_tree(c.oid) t), pg_total_relation_size(c.oid)) AS bytes,"
        " CASE WHEN c.relkind = 'p' THEN (SELECT sum(greatest(k.reltuples, 0))"
        "   FROM pg_partition_tree(c.oid) t JOIN pg_class k ON k.oid = t.relid)"
        "   ELSE greatest(c.reltuples, 0) END AS rows"
        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition"
        " ORDER BY bytes DESC"
    ).fetchall()
    last_jobs = conn.execute(
        "SELECT DISTINCT ON (job) job, started_at, finished_at, status, error,"
        " extract(epoch FROM finished_at - started_at)"
        " FROM job_run ORDER BY job, started_at DESC"
    ).fetchall()
    fails = dict(
        conn.execute(
            "SELECT job, count(*) FROM job_run WHERE status = 'failed'"
            " AND started_at > now() - interval '24 hours' GROUP BY job"
        ).fetchall()
    )
    job_times = conn.execute(
        "SELECT job, count(*), percentile_disc(0.5) WITHIN GROUP (ORDER BY d),"
        " percentile_disc(0.95) WITHIN GROUP (ORDER BY d), max(d) FROM"
        " (SELECT job, extract(epoch FROM finished_at - started_at) AS d FROM job_run"
        "  WHERE status = 'ok' AND started_at > now() - interval '7 days') j"
        " GROUP BY job ORDER BY 4 DESC"
    ).fetchall()
    versions = conn.execute(
        "SELECT pipeline_version, count(*), count(*) FILTER (WHERE flows_done)"
        " FROM snapshot GROUP BY 1 ORDER BY 1"
    ).fetchall()
    db_bytes = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    root = archive.archive_root(settings.data_dir)
    return JSON(
        {
            "pipeline_version": PIPELINE_VERSION,
            "snapshots_by_version": [
                {"pipeline_version": v, "snapshots": n, "with_flows": f} for v, n, f in versions
            ],
            "disk": disk_use(settings.data_dir),
            "archive_bytes": {f: archive.dir_size(root / f) for f in ("json", "norm")},
            "database_bytes": db_bytes,
            "tables": [
                {"table": t, "bytes": int(b or 0), "rows_estimate": int(n or 0)}
                for t, b, n in tables
            ],
            "jobs": [
                {
                    "job": j,
                    "last_started_at": s,
                    "last_finished_at": f,
                    "last_status": st,
                    "last_error": e,
                    "last_duration_s": round(float(d), 2) if d is not None else None,
                    "failed_24h": fails.get(j, 0),
                }
                for j, s, f, st, e, d in last_jobs
            ],
            # P13 task 5: response times since the api started, and job durations
            "endpoints": _state(request).route_times.slowest(10),
            "job_durations_7d": [
                {
                    "job": j,
                    "runs": n,
                    "p50_s": round(float(p50), 2),
                    "p95_s": round(float(p95), 2),
                    "max_s": round(float(mx), 2),
                }
                for j, n, p50, p95, mx in job_times
            ],
            "coverage": _cached_coverage(request, conn),
            "retention": {
                "hourly_days": settings.hourly_retention_days,
                "raw_days": settings.raw_retention_days,
            },
        }
    )
