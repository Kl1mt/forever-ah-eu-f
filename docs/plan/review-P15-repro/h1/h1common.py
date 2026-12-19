"""Shared setup for the h1 review reproductions (own database fah_rev_h1, own worktree)."""
from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

WT = "/tmp/claude-0/s/086641157894/scratchpad/h1/wt/backend"
if WT not in sys.path:
    sys.path.insert(0, WT)
DB_URL = "postgresql://postgres@127.0.0.1:54329/fah_rev_h1"
os.environ["DATABASE_URL"] = DB_URL

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from fah.api import auth  # noqa: E402
from fah.api.app import create_app, make_pool  # noqa: E402
from fah.config import Secret, Settings  # noqa: E402
from fah.db import users  # noqa: E402
from fah.db.migrate import migrate  # noqa: E402

ADMIN_PW = "correct horse battery staple"
ADMIN_HASH = auth.hash_password(ADMIN_PW)
BOB_PW = "bob's long password"
CAROL_PW = "carol's given password"
SECRET = "s" * 48
BASE = "https://testserver"
CSRF = {"X-Requested-With": "fah"}


def settings(tmp: Path, **kw: Any) -> Settings:
    return Settings(
        database_url=Secret(DB_URL),
        data_dir=tmp,
        app_password_hash=Secret(ADMIN_HASH),
        session_secret=Secret(SECRET),
        **kw,
    )


def fresh_db() -> psycopg.Connection:
    db = psycopg.connect(DB_URL, autocommit=True)
    db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    migrate(db)
    users.create_user(db, "bob", auth.hash_password(BOB_PW))
    users.create_user(db, "carol", auth.hash_password(CAROL_PW), must_change_password=True)
    return db


def login(c: TestClient, name: str, pw: str, **kw: Any) -> Any:
    return c.post("/api/login", json={"username": name, "password": pw}, **kw)


@contextmanager
def env(tmp: Path, **kw: Any) -> Iterator[dict[str, Any]]:
    """A fresh database, the app, and clients: anon, admin, bob (normal), carol (flagged)."""
    db = fresh_db()
    st = settings(tmp, **kw)
    pool = make_pool(st, open_now=True)
    try:
        app = create_app(st, pool=pool)
        with (
            TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False) as anon,
            TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False) as admin,
            TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False) as bob,
            TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False) as carol,
        ):
            assert login(admin, "admin", ADMIN_PW).status_code == 200
            assert login(bob, "bob", BOB_PW).status_code == 200
            r = login(carol, "carol", CAROL_PW)
            assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
            yield {
                "app": app, "db": db, "anon": anon, "admin": admin, "bob": bob,
                "carol": carol, "pool": pool, "settings": st,
            }
    finally:
        pool.close()
        db.close()
