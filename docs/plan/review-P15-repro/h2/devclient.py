"""A logged-in TestClient on a private copy of the dev dataset (database fah_dev_h2).

Usage: from devclient import client;  with client() as c: c.get("/api/market")
Run from <worktree>/backend with `uv run python <script>`.
"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))  # for `tests.`

import psycopg
from fastapi.testclient import TestClient

from fah.api import auth
from fah.api.app import create_app, make_pool
from fah.config import Secret, Settings

URL = os.environ.get("H2_DB", "postgresql://postgres@127.0.0.1:54329/fah_dev_h2")
PASSWORD = "correct horse battery staple"
BASE = "https://testserver"
CSRF = {"X-Requested-With": "fah"}


@contextlib.contextmanager
def client(url: str = URL, raise_server_exceptions: bool = False) -> Iterator[TestClient]:
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            "UPDATE app_user SET password_hash = %s, must_change_password = false"
            " WHERE username = 'admin'",
            (auth.hash_password(PASSWORD),),
        )
    tmp = Path(tempfile.mkdtemp(prefix="h2-"))
    settings = Settings(
        database_url=Secret(url),
        data_dir=tmp,
        app_password_hash=Secret(auth.hash_password(PASSWORD)),
        session_secret=Secret("s" * 48),
    )
    pool = make_pool(settings, open_now=True)
    try:
        app = create_app(settings, pool=pool)
        app.state.rate = auth.RateLimit(10**9)
        app.state.write_rate = auth.RateLimit(10**9)
        with TestClient(
            app, base_url=BASE, headers=CSRF, raise_server_exceptions=raise_server_exceptions
        ) as c:
            r = c.post("/api/login", json={"username": "admin", "password": PASSWORD})
            assert r.status_code == 200, r.text
            yield c
    finally:
        pool.close()
