"""P05 endpoints: health, login, houses, settings, diagnostics, system, job runs."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Annotated, Any

import orjson
import psycopg
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from psycopg.types.json import Jsonb

from fah.api import auth, usersettings
from fah.api.common import JSON, ApiError, Page, page_params, paged, utc_now
from fah.collector import archive
from fah.collector.maintenance import disk_use
from fah.collector.poller import STALE_AFTER, collector_stale, streams
from fah.metadata.coverage import coverage
from fah.pipeline.run import PIPELINE_VERSION
from fah.strategy import craft_job

SNAPSHOT_INTERVAL = timedelta(hours=1)
COVERAGE_TTL_S = 600.0


def _state(request: Request) -> Any:
    return request.app.state


def get_conn(request: Request) -> Any:
    """A pooled connection for the request (autocommit, time zone UTC)."""
    pool = _state(request).pool
    with pool.connection() as conn:
        yield conn


def require_session(request: Request) -> None:
    codec: auth.SessionCodec = _state(request).sessions
    if not codec.valid(request.cookies.get(auth.COOKIE_NAME)):
        raise ApiError(401, "not logged in")


Conn = Annotated[Any, Depends(get_conn)]
PageQ = Annotated[Page, Depends(page_params)]

public = APIRouter(prefix="/api")
private = APIRouter(prefix="/api", dependencies=[Depends(require_session)])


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
            stale = collector_stale(conn)
            stream_rows = _streams(conn, settings.houses)
    except Exception as exc:
        return JSON({"ok": False, "database": False, "error": type(exc).__name__}, status_code=503)
    return JSON(
        {
            "ok": not stale.stale,
            "database": True,
            "collector_stale": stale.stale,
            "stale_after_minutes": int(STALE_AFTER.total_seconds() // 60),
            "snapshot_ts": stale.newest_ts,
            "streams": stream_rows,
            "now": utc_now(),
        }
    )


@public.post("/login")
async def login(request: Request) -> Response:
    st = _state(request)
    addr = auth.client_addr(request)
    wait = st.lockout.retry_after(addr)
    if wait:
        raise ApiError(429, "too many failed logins; try again later", {"Retry-After": str(wait)})
    try:
        body = orjson.loads(await request.body())
    except orjson.JSONDecodeError as exc:
        raise ApiError(400, 'body must be JSON: {"password": "..."}') from exc
    password = body.get("password") if isinstance(body, dict) else None
    if not isinstance(password, str) or not password:
        raise ApiError(400, "password is required")
    if not auth.verify_password(st.settings.app_password_hash.get(), password):
        locked = st.lockout.fail(addr)
        if locked:
            raise ApiError(
                429, "too many failed logins; try again later", {"Retry-After": str(locked)}
            )
        raise ApiError(401, "wrong password")
    st.lockout.succeed(addr)
    resp = JSON({"ok": True})
    resp.set_cookie(
        auth.COOKIE_NAME,
        st.sessions.issue(),
        max_age=auth.SESSION_SECONDS,
        httponly=True,
        secure=st.settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return resp


@private.post("/logout")
def logout(request: Request) -> Response:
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
def session() -> Response:
    return JSON({"authenticated": True})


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


def _read_settings(conn: psycopg.Connection, houses: tuple[int, ...]) -> dict[str, Any]:
    keys = list(usersettings.DEFAULTS)
    stored: dict[str, Any] = dict(
        conn.execute("SELECT key, value FROM setting WHERE key = ANY(%s)", (keys,)).fetchall()
    )
    return usersettings.merged(stored, houses)


@private.get("/settings")
def get_settings(request: Request, conn: Conn) -> Response:
    houses_ = _state(request).settings.houses
    settings = _read_settings(conn, houses_)
    profs = conn.execute("SELECT profession_id, name FROM profession ORDER BY name").fetchall()
    return JSON(
        {
            "settings": settings,
            "professions": usersettings.professions_of(settings["characters"]),
            "defaults": usersettings.DEFAULTS,
            "options": {
                "home_house": list(houses_),
                "risk_profile": list(usersettings.RISK_PROFILES),
                "professions": [{"id": r[0], "name": r[1]} for r in profs],
            },
        }
    )


@private.put("/settings")
async def put_settings(request: Request, conn: Conn) -> Response:
    houses_ = _state(request).settings.houses
    try:
        body = orjson.loads(await request.body())
    except orjson.JSONDecodeError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    try:
        values = usersettings.validate_update(body, houses_)
    except usersettings.SettingError as exc:
        raise ApiError(422, str(exc)) from exc
    with conn.transaction():
        for key, value in values.items():
            conn.execute(
                "INSERT INTO setting (key, value, updated_at) VALUES (%s, %s, now())"
                " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
                (key, Jsonb(value)),
            )
    settings = _read_settings(conn, houses_)
    recalculated = False
    if craft_job.RECALC_KEYS & values.keys():
        # Recipes otherwise wait for the next snapshot (up to an hour) to see the change.
        craft_job.run_crafting(conn, settings["home_house"], force=True)
        recalculated = True
    return JSON(
        {
            "settings": settings,
            "professions": usersettings.professions_of(settings["characters"]),
            "recalculated": recalculated,
        }
    )


# ---------------------------------------------------------------- diagnostics, system

DIAG_SORT = {"run_at": "run_at", "name": "name", "house_id": "house_id"}


@private.get("/diagnostics")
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


@private.get("/jobs")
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


@private.get("/system")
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
            "coverage": _cached_coverage(request, conn),
            "retention": {
                "hourly_days": settings.hourly_retention_days,
                "raw_days": settings.raw_retention_days,
            },
        }
    )
