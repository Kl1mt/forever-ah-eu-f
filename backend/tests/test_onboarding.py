"""P12: forced password change, the onboarding setting, readiness and problem reports."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah import cli
from fah.analytics import seasonality, stats
from fah.api import auth, onboarding, routes, usersettings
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
    assert migrate(db)[0] == 15  # and any later migrations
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


# ---------------------------------------------------------------- task 2


def _facts(**kw: Any) -> onboarding.Facts:
    base: dict[str, Any] = {
        "stored": frozenset(),
        "budget": 0,
        "profession_characters": 0,
        "wallet_entries": 0,
        "alert_rules": 0,
        "trades": 0,
    }
    return onboarding.Facts(**{**base, **kw})


def _done(facts: onboarding.Facts, confirmed: tuple[str, ...] = ()) -> set[str]:
    return {s for s, _ in onboarding.STEPS if onboarding.step_done(s, facts, frozenset(confirmed))}


def test_step_rules_new_user_has_nothing_done() -> None:
    assert _done(_facts()) == set()
    out = onboarding.summarize(usersettings.DEFAULTS["onboarding"], _facts())
    assert out["open"] == len(onboarding.STEPS) == 9
    assert out["show_wizard"] and out["show_card"]


def test_step_rules_follow_the_data() -> None:
    assert _done(_facts(budget=1)) == {"budget"}
    assert _done(_facts(stored=frozenset({"budget"}), budget=0)) == set()  # 0 = not set
    assert _done(_facts(stored=frozenset({"home_house"}))) == {"house"}
    assert _done(_facts(stored=frozenset({"time_zone"}))) == {"house"}
    assert _done(_facts(stored=frozenset({"risk_profile"}))) == {"risk_profile"}
    assert _done(_facts(profession_characters=1)) == {"characters"}
    assert _done(_facts(wallet_entries=2)) == {"wallet"}
    assert _done(_facts(alert_rules=1)) == {"notifications", "alert"}
    assert _done(_facts(stored=frozenset({"briefing_times"}))) == {"notifications"}
    assert _done(_facts(stored=frozenset({"discord"}))) == {"notifications"}
    assert _done(_facts(trades=3)) == {"trade"}


def test_step_rules_confirmations() -> None:
    confirmed = ("house", "risk_profile", "notifications", "plan")
    assert set(confirmed) == set(usersettings.CONFIRMABLE_STEPS)
    assert _done(_facts(), confirmed) == set(confirmed)
    # budget, characters, wallet, trade and alert cannot be confirmed: only data ticks them
    with pytest.raises(usersettings.SettingError):
        usersettings.validate_value(
            "onboarding",
            {"wizard_done": False, "dismissed": False, "confirmed": ["budget"], "seen_news": None},
            (111,),
        )


def test_summary_card_and_wizard() -> None:
    state = {"wizard_done": True, "dismissed": False, "confirmed": [], "seen_news": None}
    everything = _facts(
        stored=frozenset({"home_house", "risk_profile", "discord"}),
        budget=5,
        profession_characters=1,
        wallet_entries=1,
        alert_rules=1,
        trades=1,
    )
    out = onboarding.summarize(state, everything)
    assert not out["show_wizard"]
    assert out["open"] == 1 and out["show_card"] is True  # "plan" still open
    out = onboarding.summarize({**state, "confirmed": ["plan"]}, everything)
    assert out["open"] == 0 and out["show_card"] is False  # all done: the card goes
    out = onboarding.summarize({**state, "dismissed": True}, _facts())
    assert out["show_card"] is False


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {"wizard_done": True},
        {"wizard_done": 1, "dismissed": False, "confirmed": [], "seen_news": None},
        {"wizard_done": True, "dismissed": False, "confirmed": "plan", "seen_news": None},
        {"wizard_done": True, "dismissed": False, "confirmed": [], "seen_news": "yesterday"},
        {"wizard_done": True, "dismissed": False, "confirmed": [], "seen_news": "2026-13-01"},
        {"wizard_done": True, "dismissed": False, "confirmed": [], "seen_news": None, "x": 1},
    ],
)
def test_onboarding_setting_rejects(value: Any) -> None:
    with pytest.raises(usersettings.SettingError):
        usersettings.validate_value("onboarding", value, (111,))


def test_onboarding_setting_normalizes() -> None:
    got = usersettings.validate_value(
        "onboarding",
        {
            "wizard_done": True,
            "dismissed": False,
            "confirmed": ["plan", "house", "plan"],
            "seen_news": "2026-12-17",
        },
        (111,),
    )
    assert got["confirmed"] == ["house", "plan"]  # known order, no duplicates
    assert got["seen_news"] == "2026-12-17"


@pytest.mark.db
def test_onboarding_endpoint_follows_settings(app_db: tuple[Any, psycopg.Connection]) -> None:
    app, db = app_db
    users.create_user(db, "bob", auth.hash_password(BOB_PW))
    with _client(app, "bob", BOB_PW) as b:
        out = b.get("/api/onboarding").json()
        assert [s["id"] for s in out["steps"]] == [s for s, _ in onboarding.STEPS]
        assert out["open"] == 9 and out["show_wizard"] and out["show_card"]

        # A budget saved on the Settings page ticks the budget step.
        assert b.put("/api/settings", json={"budget": 3_000_000}).status_code == 200
        done = {s["id"] for s in b.get("/api/onboarding").json()["steps"] if s["done"]}
        assert done == {"budget"}
        chars = [{"name": "Main", "house_id": 111, "professions": [{"id": 165, "skill": 250}]}]
        db.execute("INSERT INTO profession (profession_id, name) VALUES (165, 'Leatherworking')")
        assert b.put("/api/settings", json={"characters": chars}).status_code == 200
        assert b.put("/api/wallet", json={"copper": 1_000_000}).status_code == 200
        state = {"wizard_done": True, "dismissed": False, "confirmed": ["house"], "seen_news": None}
        assert b.put("/api/settings", json={"onboarding": state}).status_code == 200
        out = b.get("/api/onboarding").json()
        done = {s["id"] for s in out["steps"] if s["done"]}
        assert done == {"budget", "characters", "wallet", "house"}
        assert out["show_wizard"] is False and out["state"] == state
        assert b.get("/api/settings").json()["settings"]["onboarding"] == state
        bad = {**state, "confirmed": ["trade"]}
        assert b.put("/api/settings", json={"onboarding": bad}).status_code == 422


# ---------------------------------------------------------------- task 4


def test_readiness_thresholds_are_the_code_constants() -> None:
    days = dict(onboarding.MILESTONES)
    assert days["now"] == 0
    assert days["sales"] == stats.TierThresholds().min_covered_hours / 24 == 2
    assert days["sales"] >= stats.VOL_MIN_POINTS / 24
    assert days["fair_value"] == stats.FV_MIN_DAYS == 3
    assert days["fair_value_full"] == stats.FV_DAYS == 7
    assert days["daily_cycle"] == seasonality.MIN_DAILY_DAYS == 10
    assert days["weekly_cycle"] == seasonality.MIN_WEEKLY_DAYS == 21
    assert list(days.values()) == sorted(days.values())


def test_readiness_counts_days() -> None:
    t0 = datetime(2026, 12, 15, 13, 3, tzinfo=UTC)
    out = onboarding.readiness(t0, t0 + timedelta(days=2, hours=12))
    assert out["days"] == 2.5
    assert {m["id"]: m["reached"] for m in out["milestones"]} == {
        "now": True,
        "sales": True,
        "fair_value": False,
        "fair_value_full": False,
        "daily_cycle": False,
        "weekly_cycle": False,
    }
    assert out["next"] == "fair_value"
    assert out["covered_min"] == stats.COVERED_MIN
    assert out["rules"]["fv_min_days"] == stats.FV_MIN_DAYS
    assert out["rules"]["vol_min_points"] == stats.VOL_MIN_POINTS
    empty = onboarding.readiness(None, None)
    assert empty["days"] == 0 and empty["next"] == "sales"
    done = onboarding.readiness(t0, t0 + timedelta(days=30))
    assert done["next"] is None


@pytest.mark.db
def test_readiness_endpoint(app_db: tuple[Any, psycopg.Connection]) -> None:
    app, _ = app_db
    with _client(app, "admin", PASSWORD) as a:
        out = a.get("/api/readiness").json()
        assert out["house"] == 111 and out["days"] == 0 and out["first_ts"] is None
        assert a.get("/api/readiness?house=999").status_code == 400
