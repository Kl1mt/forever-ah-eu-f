"""P12: forced password change, the onboarding setting, readiness and problem reports."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah import cli
from fah.api import auth, routes
from fah.api.app import create_app, make_pool
from fah.db import users
from fah.db.migrate import MIGRATIONS_DIR, migrate
from tests import conftest
from tests.test_api import BASE, CSRF, PASSWORD, _private_routes, _settings

BOB_PW = "bob's given password"
BOB_NEW = "bob's very own password"


@pytest.fixture
def app_db(tmp_path: Path) -> Iterator[tuple[Any, psycopg.Connection]]:
    """A migrated, empty database and the app on it (the admin logs in with PASSWORD)."""
    db_url = conftest.require_db_url()
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(db)
        settings = _settings(tmp_path, db_url)
        pool: ConnectionPool = make_pool(settings, open_now=True)
        try:
            yield create_app(settings, pool=pool), db
        finally:
            pool.close()


def _client(app: Any, name: str, pw: str) -> TestClient:
    c = TestClient(app, base_url=BASE, headers=CSRF)
    r = c.post("/api/login", json={"username": name, "password": pw})
    assert r.status_code == 200, r.text
    return c


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


# ---------------------------------------------------------------- task 1


@pytest.mark.db
def test_migration_flags_existing_non_admins(db: psycopg.Connection, tmp_path: Path) -> None:
    before = tmp_path / "p11"
    before.mkdir()
    for f in MIGRATIONS_DIR.glob("*.sql"):
        if int(f.name[:4]) <= 14:
            (before / f.name).write_bytes(f.read_bytes())
    migrate(db, before)
    db.execute("UPDATE app_user SET password_hash = 'x' WHERE user_id = 1")
    for name, admin in (("bob", False), ("eve", True)):
        db.execute(
            "INSERT INTO app_user (username, password_hash, is_admin) VALUES (%s, 'y', %s)",
            (name, admin),
        )
    assert migrate(db) == [15]
    flags: dict[str, bool] = dict(
        db.execute("SELECT username, must_change_password FROM app_user").fetchall()
    )
    assert flags == {"admin": False, "bob": True, "eve": False}


@pytest.mark.db
def test_created_user_must_change_password(app_db: tuple[Any, psycopg.Connection]) -> None:
    app, db = app_db
    with _client(app, "admin", PASSWORD) as a:
        r = a.post("/api/admin/users", json={"username": "bob", "password": BOB_PW})
        assert r.status_code == 201, r.text
        assert r.json()["user"]["must_change_password"] is True
        with _client(app, "bob", BOB_PW) as b:
            s = b.get("/api/session").json()
            assert s["user"]["must_change_password"] is True
            # Every endpoint but the session check, the password change and logout is
            # refused, the admin ones included.
            checked = 0
            for path, method in _private_routes():
                if path in routes.PASSWORD_CHANGE_PATHS:
                    continue
                r = b.request(method, _concrete(path), json={"x": 1})
                assert r.status_code == 403, (path, method, r.text)
                assert r.json() == {"error": "password_change_required"}, (path, method)
                checked += 1
            assert checked > 40
            # The same password again is refused; a new one clears the flag.
            r = b.post("/api/password", json={"current": BOB_PW, "new": BOB_PW})
            assert r.status_code == 422
            r = b.post("/api/password", json={"current": BOB_PW, "new": BOB_NEW})
            assert r.status_code == 200, r.text
            assert b.get("/api/session").json()["user"]["must_change_password"] is False
            assert b.get("/api/settings").status_code == 200
            assert b.get("/api/houses").status_code == 200

            # An admin reset sets the flag again and ends bob's session.
            bob = users.find_user(db, "bob")
            assert bob is not None and not bob.must_change_password
            r = a.patch(f"/api/admin/users/{bob.user_id}", json={"password": "reset by admin 1"})
            assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
            assert b.get("/api/session").status_code == 401
        with _client(app, "bob", "reset by admin 1") as b:
            assert b.get("/api/settings").status_code == 403
            assert b.post("/api/logout").status_code == 200

        # An admin setting their own password through the panel is not forced.
        r = a.patch("/api/admin/users/1", json={"password": PASSWORD + " 2"})
        assert r.status_code == 200 and r.json()["user"]["must_change_password"] is False


@pytest.mark.db
def test_cli_sets_the_flag_unless_kept(
    app_db: tuple[Any, psycopg.Connection], monkeypatch: Any
) -> None:
    _, db = app_db
    monkeypatch.setenv("DATABASE_URL", conftest.require_db_url())
    monkeypatch.setattr("sys.stdin", io.StringIO("dave password 1\n"))
    assert cli.main(["users", "add", "dave", "--stdin"]) == 0
    assert users.find_user(db, "dave").must_change_password  # type: ignore[union-attr]
    monkeypatch.setattr("sys.stdin", io.StringIO("admin password 12\n"))
    assert cli.main(["users", "reset", "admin", "--stdin", "--keep"]) == 0
    assert not users.find_user(db, "admin").must_change_password  # type: ignore[union-attr]
    monkeypatch.setattr("sys.stdin", io.StringIO("admin password 13\n"))
    assert cli.main(["users", "reset", "admin", "--stdin"]) == 0
    assert users.find_user(db, "admin").must_change_password  # type: ignore[union-attr]
    assert auth.verify_password(users.find_user(db, "admin").password_hash, "admin password 13")  # type: ignore[union-attr]
