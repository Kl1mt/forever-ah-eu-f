"""FastAPI application factory. Run with `fah api` (uvicorn, one process)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio.to_thread
import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool

from fah.addon.chunks import MAX_FILE
from fah.alerts import timer
from fah.api import (
    addon,
    admin,
    alerts,
    analytics,
    auth,
    backtests,
    crafting,
    help,
    ledger,
    market,
    onboarding,
    opportunities,
    routes,
    tooltip,
)
from fah.api.common import EXCEPTION_HANDLERS, JSON, error_response, query_refusal
from fah.api.timing import RouteTimes
from fah.config import Settings
from fah.db import users

log = logging.getLogger(__name__)
SLOW_MS = 300.0
# Largest request body accepted (spec 10 section 8): little on every path, more only on the three
# that need it. Those have an `OwnPlace` (places.py), because a body stays in memory until its
# request ends. Caddy has the same numbers (deploy/Caddyfile), also for a body without a
# Content-Length.
MAX_BODY_BYTES = 256_000
MAX_BODIES = {
    "/api/addon/upload": MAX_FILE,
    "/api/addon/book": 5_000_000,  # a list has at most 60,000 entries, whose answers are 4.9 MB
    "/api/trades/import": 6_000_000,  # the import itself allows a CSV of 5 MB
}
# Worker threads at most. A request waits in one for its connection and needs one again to go on,
# so there must be more of them than requests that come at once: with anyio's 40, sixty requests
# waited for each other until the pool's timeout (P18).
THREADS = 400


def _configure(conn: psycopg.Connection) -> None:
    conn.execute("SET TIME ZONE 'UTC'")
    conn.execute("SET statement_timeout = '30s'")


def make_pool(settings: Settings, *, open_now: bool = False) -> ConnectionPool:
    settings.require_database()
    return ConnectionPool(
        settings.database_url.get(),
        min_size=1,
        max_size=4,
        kwargs={"autocommit": True},
        configure=_configure,
        # A connection broken by a database restart is replaced before use (P13 drill).
        check=ConnectionPool.check_connection,
        open=open_now,
        name="fah-api",
    )


def _bootstrap(settings: Settings, pool: ConnectionPool) -> None:
    """Give the migrated admin account its password from APP_PASSWORD_HASH (P09B)."""
    if not settings.app_password_hash:
        return
    try:
        with pool.connection(timeout=10) as conn:
            users.bootstrap_admin(conn, settings.app_password_hash.get(), settings.admin_username)
    except Exception:  # the API still starts; login fails until the database is back
        log.exception("admin bootstrap failed")


def create_app(settings: Settings, pool: ConnectionPool | None = None) -> FastAPI:
    settings.require_api()
    own_pool = pool is None
    the_pool = pool or make_pool(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        anyio.to_thread.current_default_thread_limiter().total_tokens = THREADS
        if own_pool:
            the_pool.open()
        _bootstrap(settings, the_pool)
        stop = asyncio.Event()
        task = None
        if settings.alert_timer:
            task = asyncio.create_task(timer.run(the_pool, settings, stop), name="alert-timer")
        app.state.alert_timer = task
        try:
            yield
        finally:
            stop.set()
            if task is not None:
                await task
            if own_pool:
                the_pool.close()

    app = FastAPI(
        title="Forever AH Trader",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        default_response_class=JSON,
        lifespan=lifespan,
        exception_handlers=EXCEPTION_HANDLERS,  # type: ignore[arg-type]
    )

    @app.middleware("http")
    async def csrf(request: Request, call_next: Any) -> Response:
        # Every state-changing API call, the login included (P09B task 8, spec 10).
        if request.url.path.startswith("/api/"):
            size = request.headers.get("content-length", "")
            most = MAX_BODIES.get(request.url.path, MAX_BODY_BYTES)
            if size.isdigit() and int(size) > most:
                return error_response(413, "request body too large")
            problem = auth.csrf_problem(request)
            if problem is not None:
                log.warning("refused %s %r: %s", request.method, request.url.path, problem)
                return error_response(403, "request refused: " + problem)
            refusal = query_refusal(request)
            if refusal is not None:
                return refusal
        response: Response = await call_next(request)
        return response

    @app.middleware("http")
    async def timing(request: Request, call_next: Any) -> Response:
        # Server-Timing on every response, and a log line for slow API calls (P06).
        t0 = time.perf_counter()
        response: Response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
        route = getattr(request.scope.get("route"), "path", None)
        if route is not None and request.url.path.startswith("/api/"):
            request.app.state.route_times.record(request.method, route, ms)
        if request.url.path.startswith("/api/") and ms > SLOW_MS:
            path, status = request.url.path, response.status_code
            log.info("slow %s %r %d %.0f ms", request.method, path, status, ms)
        return response

    app.state.settings = settings
    app.state.pool = the_pool
    app.state.sessions = auth.SessionCodec(settings.session_secret.get())
    app.state.route_times = RouteTimes()
    app.state.lockout = auth.Lockout()
    app.state.rate = auth.RateLimit(auth.RATE_PER_MINUTE)
    app.state.write_rate = auth.RateLimit(auth.WRITE_RATE_PER_MINUTE)
    assert market.MAX_POINTS  # the P06 routes register on routes.private at import
    assert analytics.WINDOW_HOURS  # and the P07 ones
    assert opportunities.STRATEGIES  # and the P08 ones
    assert tooltip.CACHE
    assert crafting.RECIPE_CLASS  # and the P09 ones
    assert backtests.MAX_RUNS  # and the P16 ones
    assert admin.INSIGHT  # and the P09B ones
    assert ledger.STRATEGIES  # and the P10 ones
    assert alerts.MAX_EVENTS  # and the P11 ones
    assert onboarding.STEPS  # and the P12 ones
    assert help.FEEDBACK_PER_HOUR
    assert addon.NAME  # and the P18 ones
    app.include_router(routes.public)
    app.include_router(routes.private)
    app.include_router(routes.admin)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def unknown(path: str) -> Any:
        return error_response(404, "no such endpoint")

    if settings.serve_icons:
        # Development only; in production Caddy serves /icons from data/icons.
        icons = settings.data_dir / "icons"
        icons.mkdir(parents=True, exist_ok=True)
        app.mount("/icons", StaticFiles(directory=icons), name="icons")
    return app
