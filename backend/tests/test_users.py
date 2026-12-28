"""P09B: accounts, the upgrade from P09, per-user scoping and the admin routes."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fah import cli
from fah.api import auth, usersettings
from fah.api.app import create_app, make_pool
from fah.db import users
from fah.db.migrate import MIGRATIONS_DIR, migrate
from fah.strategy import craft_job, generate
from tests import conftest
from tests.test_api import BASE, CSRF, HASH, PASSWORD, _settings
from tests.test_generate import NOW, _seed

pytestmark = pytest.mark.db

BOB_PW = "bob's long password"
CHARS = [
    {
        "name": "Main",
        "house_id": 111,
        "professions": [{"id": 165, "skill": 250}, {"id": 393, "skill": 300}],
    },
    {"name": "Alt", "house_id": 114, "professions": [{"id": 197, "skill": None}]},
]


# ---------------------------------------------------------------- task 1: the upgrade


def test_upgrade_from_p09_keeps_everything(db: psycopg.Connection, tmp_path: Path) -> None:
    p09 = tmp_path / "p09"
    p09.mkdir()
    for f in MIGRATIONS_DIR.glob("*.sql"):
        if int(f.name[:4]) <= 10:
            shutil.copy(f, p09 / f.name)
    assert migrate(db, p09)[-1] == 10
    values = {
        "home_house": 114,
        "budget": 3_000_000,
        "risk_profile": "conservative",
        "time_zone": "Europe/Paris",
        "characters": CHARS,
        "allow_subcraft": False,
        "cooldowns_ready": True,
        "min_profit": 500,  # a strategy override: installation-wide, stays
    }
    for k, v in values.items():
        db.execute("INSERT INTO setting (key, value) VALUES (%s, %s)", (k, Jsonb(v)))
    db.execute("INSERT INTO setting (key, value) VALUES ('collector', '{\"newest_ts\": null}')")
    db.execute("INSERT INTO watchlist (sku_id, house_id, note) VALUES (5, 111, 'farm')")
    db.execute(
        "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
        " sku_id, qty, max_buy_price, buy_cost, sell_price, exp_profit, cons_profit, roi,"
        " days_to_sell, confidence, score) VALUES"
        " (now(), now(), 'dip', 111, 111, 5, 3, 100, 300, 200, 150, 100, 0.5, 1, 0.8, 9)"
    )

    assert migrate(db)[:2] == [11, 12]

    houses = (111, 114, 117)
    got = users.read_settings(db, 1, houses)
    later = (*usersettings.ALERT_KEYS, "onboarding", "views", "trade_blackwater")
    for key in later:  # defaults
        assert got.pop(key) == usersettings.DEFAULTS[key]
    assert got == {k: v for k, v in values.items() if k != "min_profit"}
    assert usersettings.validate_value("characters", got["characters"], houses) == CHARS
    left: dict[str, Any] = dict(db.execute("SELECT key, value FROM setting").fetchall())
    assert left == {"min_profit": 500, "collector": {"newest_ts": None}}
    assert db.execute("SELECT user_id, sku_id, note FROM watchlist").fetchall() == [(1, 5, "farm")]
    # the flip row keeps its place, as the admin's profile's (migration 0012)
    assert db.execute("SELECT profile FROM opportunity WHERE active").fetchall() == [
        ("conservative",)
    ]
    # The strategy settings in effect are the same as before the upgrade.
    s = generate.load_settings(db, 1)
    assert (s.profile, s.budget, s.home_house, s.min_profit) == (
        "conservative",
        3_000_000,
        114,
        500,
    )
    # crafting on a house takes the characters entered for it (spec 08 section 2)
    cs = craft_job.load_craft_settings(db, 1)
    assert cs.professions == {197: None}
    assert craft_job.load_craft_settings(db, 1, 111).professions == {165: 250, 393: 300}
    assert (cs.allow_subcraft, cs.cooldowns_ready) == (False, True)

    # The admin exists; the API start (or `fah migrate`) gives it its name and password.
    admin = users.get_user(db, 1)
    assert admin is not None and admin.is_admin and admin.password_hash == ""
    assert users.bootstrap_admin(db, HASH, "Owner")
    admin = users.get_user(db, 1)
    assert admin is not None and (admin.username, admin.password_hash) == ("Owner", HASH)
    assert not users.bootstrap_admin(db, auth.hash_password("x" * 12), "Other")


def test_fresh_database_has_one_admin(db: psycopg.Connection) -> None:
    migrate(db)
    assert [(u.user_id, u.username, u.is_admin) for u in users.list_users(db)] == [
        (1, "admin", True)
    ]
    assert users.read_settings(db, 1, (111,)) == usersettings.DEFAULTS
    with pytest.raises(users.UserError):
        users.create_user(db, "ADMIN", HASH)  # names ignore case
    with pytest.raises(users.UserError):
        users.create_user(db, "no spaces", HASH)
    with pytest.raises(users.UserError):
        users.update_flags(db, 1, disabled=True)  # the last admin stays
    bob = users.create_user(db, "bob", HASH, is_admin=True)
    users.update_flags(db, 1, is_admin=False)
    with pytest.raises(users.UserError):
        users.update_flags(db, bob.user_id, is_admin=False)


# ---------------------------------------------------------------- two users over HTTP


@pytest.fixture
def two(tmp_path: Path) -> Iterator[tuple[TestClient, TestClient, psycopg.Connection]]:
    db_url = conftest.require_db_url()
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        _seed(db)
        generate.run_house(db, 111, NOW)
        db.execute(
            "INSERT INTO sku_latest (house_id, sku_id, kind, ts, snapshot_id, qty, n_auctions,"
            " qty_5pct, qty_10pct, qty_25pct) VALUES (111, 1, 'commodities', now(), 1, 5, 1,"
            " 5, 5, 5)"
        )
        users.create_user(db, "bob", auth.hash_password(BOB_PW))
        settings = _settings(tmp_path, db_url)
        pool: ConnectionPool = make_pool(settings, open_now=True)
        try:
            app = create_app(settings, pool=pool)
            with (
                TestClient(app, base_url=BASE, headers=CSRF) as a,
                TestClient(app, base_url=BASE, headers=CSRF) as b,
            ):
                for c, name, pw in ((a, "admin", PASSWORD), (b, "bob", BOB_PW)):
                    r = c.post("/api/login", json={"username": name, "password": pw})
                    assert r.status_code == 200, r.text
                yield a, b, db
        finally:
            pool.close()


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, (url, r.text)
    return r.json()


def test_user_data_is_private(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    a, b, _ = two
    r = b.put(
        "/api/settings",
        json={
            "budget": 100_000,
            "risk_profile": "aggressive",
            "home_house": 114,
            "characters": CHARS,
        },
    )
    assert r.status_code == 200 and r.json()["recalculated"] is False  # not the admin
    # settings
    sa, sb = _get(a, "/api/settings"), _get(b, "/api/settings")
    assert sa["settings"] == usersettings.DEFAULTS
    assert sb["settings"]["budget"] == 100_000 and sb["settings"]["characters"] == CHARS
    assert sa["professions"] == [] and sb["professions"] == [{"id": 197, "skill": None}]
    # the home house is each user's default house
    assert _get(a, "/api/market/classes")["house_id"] == 111
    assert _get(b, "/api/market/classes")["house_id"] == 114
    # watchlist, the market's watch filter and the sku's watched flag
    assert b.put("/api/watchlist", json={"sku_id": 1, "house_id": 111}).status_code == 200
    assert _get(a, "/api/watchlist")["total"] == 0
    assert _get(b, "/api/watchlist")["total"] == 1
    assert _get(a, "/api/market?house=111&watch=true")["total"] == 0
    assert _get(b, "/api/market?house=111&watch=true")["total"] == 1
    assert _get(a, "/api/sku/1?house=111")["watched"] is False
    assert _get(b, "/api/sku/1?house=111")["watched"] is True
    assert a.delete("/api/watchlist?sku_id=1&house=111").status_code == 404
    # strategy settings and the plan
    assert _get(a, "/api/opportunities")["settings"]["budget"] is None
    ob = _get(b, "/api/opportunities")["settings"]
    assert (ob["budget"], ob["profile"], ob["home_house"]) == (100_000, "aggressive", 114)
    assert _get(a, "/api/plan")["needs_budget"] is True
    pb = _get(b, "/api/plan")
    assert pb["needs_budget"] is False and pb["totals"]["budget"] == 100_000
    # crafting: "mine" is the union of professions of the user's characters on the house
    assert _get(a, "/api/crafting?house=111")["mine"] == []
    assert {p["id"] for p in _get(b, "/api/crafting?house=111")["mine"]} == {165, 393}
    assert {p["id"] for p in _get(b, "/api/crafting")["mine"]} == {197}


ADMIN_ONLY = [
    ("GET", "/api/system"),
    ("GET", "/api/jobs"),
    ("GET", "/api/diagnostics"),
    ("GET", "/api/admin/users"),
    ("POST", "/api/admin/users"),
    ("GET", "/api/admin/users/1"),
    ("PATCH", "/api/admin/users/1"),
]


def test_admin_routes(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    a, b, db = two
    for method, path in ADMIN_ONLY:
        r = b.request(method, path, json={"disabled": True})
        assert r.status_code == 403 and r.json() == {"error": "admin only"}, (method, path)
    assert _get(a, "/api/system")["pipeline_version"] >= 1
    assert _get(a, "/api/jobs")["total"] >= 0
    assert _get(a, "/api/diagnostics")["total"] >= 0

    listed = _get(a, "/api/admin/users")["items"]
    assert [(u["username"], u["is_admin"]) for u in listed] == [("admin", True), ("bob", False)]
    assert "password_hash" not in listed[0]

    # create
    r = a.post("/api/admin/users", json={"username": "carol", "password": "short"})
    assert r.status_code == 422
    r = a.post("/api/admin/users", json={"username": "Bob", "password": "x" * 12})
    assert r.status_code == 409
    r = a.post("/api/admin/users", json={"username": "carol", "password": "carol password"})
    assert r.status_code == 201
    carol = r.json()["user"]["user_id"]

    # insight: bob's settings and plan, read-only
    b.put("/api/settings", json={"budget": 100_000, "characters": CHARS})
    bob = next(u["user_id"] for u in listed if u["username"] == "bob")
    view = _get(a, f"/api/admin/users/{bob}")
    assert view["user"]["username"] == "bob"
    assert view["settings"]["budget"] == 100_000 and view["settings"]["characters"] == CHARS
    assert view["plan"]["totals"]["budget"] == 100_000
    assert view["plan"] == _get(b, "/api/plan") | {"snapshots": view["plan"]["snapshots"]}
    _get(a, "/api/admin/users/999", 404)

    # reset a password: bob's session ends, the new password works
    assert (
        a.patch(f"/api/admin/users/{bob}", json={"password": "a new bob password"}).status_code
        == 200
    )
    assert b.get("/api/session").status_code == 401
    r = b.post("/api/login", json={"username": "bob", "password": "a new bob password"})
    assert r.status_code == 200
    # disable, make admin
    assert a.patch(f"/api/admin/users/{bob}", json={"disabled": True}).json()["user"]["disabled"]
    assert b.get("/api/session").status_code == 401
    r = a.patch(f"/api/admin/users/{carol}", json={"is_admin": True})
    assert r.json()["user"]["is_admin"] is True
    # an admin cannot lock themself out
    assert a.patch("/api/admin/users/1", json={"disabled": True}).status_code == 422
    assert a.patch("/api/admin/users/1", json={"is_admin": False}).status_code == 422
    assert a.patch("/api/admin/users/1", json={"nope": 1}).status_code == 422
    assert a.patch("/api/admin/users/1", json={"disabled": "yes"}).status_code == 422
    assert users.get_user(db, 1).is_admin  # type: ignore[union-attr]


def test_cli_users(
    two: tuple[TestClient, TestClient, psycopg.Connection], monkeypatch: Any, capsys: Any
) -> None:
    import io

    _, b, db = two
    monkeypatch.setenv("DATABASE_URL", conftest.require_db_url())
    monkeypatch.setattr("sys.stdin", io.StringIO("dave password 1\n"))
    assert cli.main(["users", "add", "dave", "--stdin"]) == 0
    assert users.find_user(db, "dave") is not None
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert cli.main(["users", "add", "erin", "--stdin"]) == 1
    monkeypatch.setattr("sys.stdin", io.StringIO("bob new password\n"))
    assert cli.main(["users", "reset", "bob", "--stdin"]) == 0
    assert b.get("/api/session").status_code == 401
    assert cli.main(["users", "disable", "dave"]) == 0
    assert users.find_user(db, "dave").disabled  # type: ignore[union-attr]
    assert cli.main(["users", "enable", "dave"]) == 0
    assert cli.main(["users", "disable", "admin"]) == 1  # the last admin
    assert cli.main(["users", "reset", "nobody", "--stdin"]) == 1
    capsys.readouterr()
    assert cli.main(["users", "list"]) == 0
    out = capsys.readouterr().out
    assert "dave" in out and "bob" in out and "admin" in out


# ---------------------------------------------------------------- tasks 4 and 6b: advice


def _plan_rows(c: TestClient) -> dict[str, tuple[int, int, int]]:
    """strategy -> (qty, buy cost, others) of the plan's buys."""
    return {
        r["strategy"]: (r["qty"], r["buy_cost"], r["others"]) for r in _get(c, "/api/plan")["buys"]
    }


def test_two_users_get_their_own_plans(
    two: tuple[TestClient, TestClient, psycopg.Connection],
) -> None:
    """Same market data, different budgets and profiles: different plans. The counter
    shows how many other active users have a row in their plan."""
    a, b, db = two
    for c in (a, b):
        assert c.put("/api/settings", json={"trade_blackwater": True}).status_code == 200
    assert (
        a.put("/api/settings", json={"budget": 1_000_000, "risk_profile": "aggressive"}).status_code
        == 200
    )
    assert (
        b.put("/api/settings", json={"budget": 300_000, "risk_profile": "conservative"}).status_code
        == 200
    )
    # the admin (aggressive, 100 g): the dip unsized, 60 units for 39,000
    assert _plan_rows(a) == {
        "dip": (60, 39_000, 1),
        "route": (20, 24_000, 1),
        "vendor": (10, 10_000, 1),
    }
    # bob (conservative, 30 g): 10% = 30,000 per sku -> 30 x 600 + 17 x 700 = 29,900
    assert _plan_rows(b) == {
        "dip": (47, 29_900, 1),
        "route": (20, 24_000, 1),
        "vendor": (10, 10_000, 1),
    }
    listed = {r["strategy"]: r for r in _get(b, "/api/opportunities")["rows"]}
    assert listed["dip"]["qty"] == 47 and listed["dip"]["sized"] is True
    assert listed["dip"]["others"] == 1
    assert _get(b, "/api/opportunities")["settings"]["profile"] == "conservative"
    # an inactive user (not seen for 8 days) is not counted
    db.execute("UPDATE app_user SET last_seen_at = now() - interval '8 days' WHERE user_id = 1")
    assert {k: v[2] for k, v in _plan_rows(b).items()} == {"dip": 0, "route": 0, "vendor": 0}
    # nor is one without a budget
    db.execute("UPDATE app_user SET last_seen_at = now() WHERE user_id = 1")
    assert _plan_rows(b)["dip"][2] == 1
    assert a.put("/api/settings", json={"budget": 0}).status_code == 200
    assert _plan_rows(b)["dip"][2] == 0
    # the admin reads bob's plan with bob's counter
    bob = users.find_user(db, "bob")
    assert bob is not None
    view = _get(a, f"/api/admin/users/{bob.user_id}")["plan"]
    assert [(r["strategy"], r["qty"], r["others"]) for r in view["buys"]] == [
        (r["strategy"], r["qty"], r["others"]) for r in _get(b, "/api/plan")["buys"]
    ]


def test_home_house_selects_houses(
    two: tuple[TestClient, TestClient, psycopg.Connection],
) -> None:
    """A user whose home house is the other faction's sees nothing generated for 111."""
    _, b, db = two
    assert b.put("/api/settings", json={"budget": 300_000, "home_house": 114}).status_code == 200
    rows = _get(b, "/api/opportunities")["rows"]
    assert rows == []
    generate.run_house(db, 114, NOW)  # 114 is now a home house: its vendor flip appears
    rows = _get(b, "/api/opportunities")["rows"]
    assert [(r["strategy"], r["buy_house"]) for r in rows] == [("vendor", 114)]


# ---------------------------------------------------------------- task 8: public-domain readiness


def test_csrf_and_rate_limits(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    a, b, _ = two
    # a state-changing request without the header, or from another origin, is refused
    a.headers.pop("X-Requested-With")
    r = a.put("/api/settings", json={"budget": 5})
    assert r.status_code == 403 and "X-Requested-With" in r.json()["error"]
    r = a.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 403  # the login too (login CSRF)
    assert a.get("/api/settings").status_code == 200  # reads need no header
    a.headers["X-Requested-With"] = "fah"
    evil = {"Origin": "https://evil.example"}
    assert a.put("/api/settings", json={"budget": 5}, headers=evil).status_code == 403
    assert a.put("/api/settings", json={"budget": 5}, headers={"Origin": "null"}).status_code == 403
    same = {"Origin": "https://testserver"}
    assert a.put("/api/settings", json={"budget": 5}, headers=same).status_code == 200
    # rate limits per user: bob's limit does not touch the admin
    app: Any = b.app
    app.state.write_rate = auth.RateLimit(2)
    assert b.put("/api/settings", json={"budget": 1}).status_code == 200
    assert b.put("/api/settings", json={"budget": 2}).status_code == 200
    r = b.put("/api/settings", json={"budget": 3})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    assert b.get("/api/settings").status_code == 200  # reads have their own limit
    assert a.put("/api/settings", json={"budget": 4}).status_code == 200
    app.state.rate = auth.RateLimit(1)
    assert b.get("/api/settings").status_code == 200
    assert b.get("/api/settings").status_code == 429


def test_rate_limit_window() -> None:
    t = [0.0]
    rl = auth.RateLimit(2, now=lambda: t[0])
    assert (rl.hit(1), rl.hit(1), rl.hit(2)) == (0, 0, 0)
    assert rl.hit(1) == 60
    t[0] = 59.5
    assert rl.hit(1) == 1
    t[0] = 60.0
    assert rl.hit(1) == 0


def test_the_request_limits_are_600_and_60_a_minute(
    two: tuple[TestClient, TestClient, psycopg.Connection],
) -> None:
    """Spec 09 section 1: "Each logged-in user may make 600 API requests a minute, of
    which 60 state-changing". (P15, area K: the test of the limits sets its own, 1 and
    2; the suite passed with 700 and 70.) The app as it starts, and the 601st request of
    a minute on a limit of 600."""
    a, _, _ = two
    state = a.app.state  # type: ignore[attr-defined]
    assert (state.rate.per_minute, state.write_rate.per_minute) == (600, 60)
    clock = [0.0]
    limit = auth.RateLimit(600, now=lambda: clock[0])
    assert [limit.hit("u") for _ in range(600)] == [0] * 600
    assert limit.hit("u") == 60  # refused, for the rest of the minute
    clock[0] = 60.0
    assert limit.hit("u") == 0
