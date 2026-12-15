"""FastAPI application factory. Run with `fah api` (uvicorn, one process)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import psycopg
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool

from fah.api import auth, market, routes
from fah.api.common import EXCEPTION_HANDLERS, JSON, error_response
from fah.config import Settings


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
        open=open_now,
        name="fah-api",
    )


def create_app(settings: Settings, pool: ConnectionPool | None = None) -> FastAPI:
    settings.require_api()
    own_pool = pool is None
    the_pool = pool or make_pool(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if own_pool:
            the_pool.open()
        try:
            yield
        finally:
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
    app.state.settings = settings
    app.state.pool = the_pool
    app.state.sessions = auth.SessionCodec(
        settings.session_secret.get(), settings.app_password_hash.get()
    )
    app.state.lockout = auth.Lockout()
    assert market.MAX_POINTS  # the P06 routes register on routes.private at import
    app.include_router(routes.public)
    app.include_router(routes.private)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
    def unknown(path: str) -> Any:
        return error_response(404, "no such endpoint")

    if settings.serve_icons:
        # Development only; in production Caddy serves /icons from data/icons.
        icons = settings.data_dir / "icons"
        icons.mkdir(parents=True, exist_ok=True)
        app.mount("/icons", StaticFiles(directory=icons), name="icons")
    return app
