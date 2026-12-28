"""API base, auth and P05 endpoints (spec 09 section 1)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fah.api import auth, places, routes, usersettings
from fah.api.app import MAX_BODIES, MAX_BODY_BYTES, create_app, make_pool
from fah.api.common import ApiError, Page, read_body, to_json
from fah.config import Secret, Settings
from fah.db import users
from fah.db.migrate import migrate
from fah.pipeline.run import PIPELINE_VERSION

PASSWORD = "correct horse battery staple"
HASH = auth.hash_password(PASSWORD)
SECRET = "s" * 48
BASE = "https://testserver"  # the cookie is Secure: httpx only sends it over https
CSRF = {"X-Requested-With": "fah"}  # required on state-changing requests (P09B)
PUBLIC = {("/api/health", "GET"), ("/api/login", "POST")}
CADDYFILE = Path(__file__).resolve().parents[2] / "deploy" / "Caddyfile"


def _settings(tmp_path: Path, db_url: str = "") -> Settings:
    return Settings(
        database_url=Secret(db_url),
        data_dir=tmp_path,
        app_password_hash=Secret(HASH),
        session_secret=Secret(SECRET),
    )


class _NoPool:
    """Fails the test if a route touches the database."""

    def connection(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("route reached the database without a session")

    def open(self) -> None: ...
    def close(self) -> None: ...


# ---------------------------------------------------------------- pure pieces


def test_password_hash_round_trip() -> None:
    assert HASH.startswith("$argon2id$")
    assert auth.verify_password(HASH, PASSWORD)
    assert not auth.verify_password(HASH, PASSWORD + "x")
    assert not auth.verify_password("", PASSWORD)
    assert not auth.verify_password("not-a-hash", PASSWORD)
    assert not auth.verify_password(HASH, "x" * 2000)


def test_session_codec() -> None:
    clock = [1_000_000.0]
    codec = auth.SessionCodec(SECRET, now=lambda: clock[0])
    value = codec.issue(7, HASH)
    got = codec.read(value)
    assert got is not None and got[0] == 7
    assert auth.SessionCodec.matches(got[1], HASH)
    assert value != codec.issue(7, HASH)
    assert codec.read(None) is None
    assert codec.read("") is None
    assert codec.read(value[:-2] + "xx") is None
    assert auth.SessionCodec("t" * 48).read(value) is None
    # A new password ends old sessions; an empty hash never matches.
    assert not auth.SessionCodec.matches(got[1], auth.hash_password("another one!"))
    assert not auth.SessionCodec.matches(got[1], "")


def test_session_expires_after_30_days() -> None:
    clock = [1_800_000_000.0]
    codec = auth.SessionCodec(SECRET, now=lambda: clock[0])
    value = codec.issue(1, HASH)
    clock[0] += auth.SESSION_SECONDS - 5
    assert codec.read(value) is not None
    clock[0] += 10
    assert codec.read(value) is None


def test_lockout_after_five_failures_for_15_minutes() -> None:
    clock = [0.0]
    lock = auth.Lockout(now=lambda: clock[0])
    for _ in range(4):
        assert lock.fail("a") == 0
    assert lock.retry_after("a") == 0
    assert lock.fail("a") == 900
    assert lock.retry_after("a") == 900
    assert lock.retry_after("b") == 0  # per address
    clock[0] = 899.5
    assert lock.retry_after("a") == 1
    clock[0] = 900.0
    assert lock.retry_after("a") == 0


def test_lockout_window_and_success_reset() -> None:
    clock = [0.0]
    lock = auth.Lockout(now=lambda: clock[0])
    for _ in range(4):
        lock.fail("a")
    clock[0] = 901.0  # older failures leave the window
    assert lock.fail("a") == 0
    for _ in range(3):
        lock.fail("a")
    assert lock.fail("a") == 900
    clock[0] = 2000.0
    for _ in range(4):
        lock.fail("b")
    lock.succeed("b")
    assert lock.fail("b") == 0


def test_lockout_escalates_on_repeated_lockouts() -> None:
    """P13: 15 min, 1 h, 6 h, then 24 h for each lockout within 24 h of the end of the
    previous one."""
    clock = [0.0]
    lock = auth.Lockout(now=lambda: clock[0])

    def five() -> int:
        return max(lock.fail("user:bob") for _ in range(5))

    assert five() == 900  # t 0: first lockout
    clock[0] = 900.0
    assert five() == 3600  # t 15 min: second
    clock[0] = 4500.0
    assert five() == 21600  # t 1 h 15: third
    clock[0] = 26100.0
    assert five() == 86400  # t 7 h 15: fourth
    clock[0] = 112500.0
    assert five() == 86400  # t 31 h 15, as the fourth ends: still 24 h
    assert lock.strikes("user:bob") == 5
    clock[0] = 112500.0 + 86400 + 86400  # 24 h after the fifth ended: starts over
    assert five() == 900
    lock.succeed("user:bob")  # a success forgets everything
    assert lock.strikes("user:bob") == 0
    # about 20 guesses in the first day: 4 lockouts of 5 failures
    assert sum(auth.LOCKOUT_STEPS[:3]) < 24 * 3600


def test_saved_views_validation() -> None:
    houses = (111, 114, 117)
    view = {"name": " Cheap herbs ", "query": "class=7&max_z=-1.5&sort=z", "hidden": ["qty", "fv"]}
    got = usersettings.validate_value("views", {"market": [view]}, houses)
    assert got == {
        "market": [
            {"name": "Cheap herbs", "query": "class=7&max_z=-1.5&sort=z", "hidden": ["fv", "qty"]}
        ],
        "flips": [],
    }
    ok = {"name": "a", "query": "", "hidden": []}
    wrong: Any
    for wrong in (
        [],
        {"crafting": []},
        {"market": "x"},
        {"market": [{"name": "a", "query": ""}]},
        {"market": [{**ok, "extra": 1}]},
        {"market": [{**ok, "name": " "}]},
        {"market": [{**ok, "name": "x" * 41}]},
        {"market": [ok, {**ok, "name": "A"}]},
        {"market": [{**ok, "query": "q" * 401}]},
        {"market": [{**ok, "query": 5}]},
        {"market": [{**ok, "hidden": "qty"}]},
        {"market": [{**ok, "hidden": [1]}]},
        {"flips": [{**ok, "name": str(i)} for i in range(13)]},
    ):
        with pytest.raises(usersettings.SettingError):
            usersettings.validate_value("views", wrong, houses)
    # the same name on the two pages is fine
    assert usersettings.validate_value("views", {"market": [ok], "flips": [ok]}, houses) == {
        "market": [ok],
        "flips": [ok],
    }


def test_settings_validation() -> None:
    houses = (111, 114, 117)
    assert usersettings.merged({}, houses) == {
        "home_house": 111,
        "budget": 0,
        "risk_profile": "balanced",
        "trade_blackwater": False,
        "time_zone": "Europe/Berlin",
        "characters": [],
        "allow_subcraft": True,
        "cooldowns_ready": False,
        "quiet_hours": None,
        "briefing_times": ["18:00"],
        "digest": False,
        "digest_min_profit": 10_000,
        "digest_min_confidence": 0.6,
        "discord": True,
        "onboarding": {
            "wizard_done": False,
            "dismissed": False,
            "confirmed": [],
            "seen_news": None,
        },
        "views": {"market": [], "flips": []},
    }
    chars = usersettings.validate_update(
        {
            "characters": [
                {
                    "name": " Main ",
                    "house_id": 111,
                    "professions": [{"id": 197, "skill": 300}, {"id": 164}, {"id": 197}],
                },
                {"name": "Alt", "house_id": 114, "professions": [{"id": 164, "skill": 120}]},
                {"name": "Bank", "house_id": 111},
            ],
            "allow_subcraft": False,
        },
        houses,
    )
    assert chars == {
        "characters": [
            {
                "name": "Main",
                "house_id": 111,
                "professions": [{"id": 164, "skill": None}, {"id": 197, "skill": None}],
            },
            {"name": "Alt", "house_id": 114, "professions": [{"id": 164, "skill": 120}]},
            {"name": "Bank", "house_id": 111, "professions": []},
        ],
        "allow_subcraft": False,
    }
    # the union keeps the highest skill; a skill beats none
    assert usersettings.professions_of(chars["characters"]) == [
        {"id": 164, "skill": 120},
        {"id": 197, "skill": None},
    ]
    assert usersettings.professions_of(None) == []
    char = {"name": "A", "house_id": 111}
    for wrong in (
        {"characters": "Main"},
        {"characters": [{**char, "professions": "Tailoring"}]},
        {"characters": [{**char, "professions": [{"id": 197, "skill": 301}]}]},
        {"characters": [{**char, "professions": [{"id": "197"}]}]},
        {"characters": [{**char, "professions": [{"id": 197, "level": 3}]}]},
        {"characters": [{**char, "house_id": 999}]},
        {"characters": [{**char, "name": "  "}]},
        {"characters": [{**char, "name": "x" * 41}]},
        {"characters": [char, {**char, "name": "a"}]},
        {"characters": [{**char, "class": "Druid"}]},
        {"professions": [{"id": 197}]},
        {"allow_subcraft": "yes"},
        {"cooldowns_ready": 1},
    ):
        with pytest.raises(usersettings.SettingError):
            usersettings.validate_update(wrong, houses)
    ok = usersettings.validate_update(
        {
            "home_house": 114,
            "budget": 5_000_000,
            "risk_profile": "aggressive",
            "time_zone": "America/New_York",
        },
        houses,
    )
    assert ok["budget"] == 5_000_000
    bad: list[dict[str, Any]] = [
        {},
        {"home_house": 999},
        {"home_house": "111"},
        {"home_house": True},
        {"budget": -1},
        {"budget": 1.5},
        {"budget": 10**16},
        {"risk_profile": "yolo"},
        {"time_zone": "Mars/Base"},
        {"time_zone": 3},
        {"nope": 1},
    ]
    for body in bad:
        with pytest.raises(usersettings.SettingError):
            usersettings.validate_update(body, houses)
    with pytest.raises(usersettings.SettingError):
        usersettings.validate_update([1], houses)
    # A stored value that no longer validates falls back to the default.
    assert usersettings.merged({"home_house": 999, "budget": 7}, houses)["home_house"] == 111
    assert usersettings.merged({"home_house": 999, "budget": 7}, houses)["budget"] == 7


def test_page_order_by_whitelist() -> None:
    page = Page(limit=10, offset=0, sort="name", order="asc")
    assert page.order_by({"name": "n"}, "name") == "n ASC NULLS LAST"  # P15, h2-1
    assert Page(10, 0, None, "desc").order_by({"t": "ts"}, "t") == "ts DESC NULLS LAST"
    with pytest.raises(ApiError):
        Page(10, 0, "x; DROP TABLE item", "asc").order_by({"name": "n"}, "name")


def test_json_times_are_utc_z_and_money_int() -> None:
    paris = datetime(2026, 12, 15, 14, 3, tzinfo=UTC).astimezone(
        __import__("zoneinfo").ZoneInfo("Europe/Paris")
    )
    out = to_json({"ts": paris, "naive": datetime(2026, 1, 1), "price": 1_234_567})  # noqa: DTZ001
    # same values as before P13; indented since P13 (orjson advisories, see to_json)
    assert out.replace(b"\n", b"").replace(b" ", b"") == (
        b'{"ts":"2026-12-15T15:03:00+01:00","naive":"2026-01-01T00:00:00Z","price":1234567}'
    )
    assert out.startswith(b"{\n  ")


def test_request_bodies_are_parsed_without_orjson() -> None:
    from fah.api.common import parse_json

    assert parse_json(b'{"a": [1, "x"], "b": null}') == {"a": [1, "x"], "b": None}
    for bad in (b'{"a": NaN}', b'{"a": Infinity}', b"{", b"\xff"):
        with pytest.raises(ValueError):
            parse_json(bad)


def test_require_api_settings(tmp_path: Path) -> None:
    from fah.config import ConfigError

    with pytest.raises(ConfigError):
        create_app(Settings(database_url=Secret("postgresql://x"), data_dir=tmp_path))
    with pytest.raises(ConfigError):
        create_app(
            Settings(
                database_url=Secret("postgresql://x"),
                app_password_hash=Secret(HASH),
                session_secret=Secret("short"),
            )
        )
    # Since P09B the password hash only bootstraps the admin: not required.
    create_app(
        Settings(database_url=Secret("postgresql://x"), session_secret=Secret(SECRET)),
        pool=_NoPool(),  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------- auth over HTTP (no db)


@pytest.fixture
def nodb_client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(_settings(tmp_path, "postgresql://unused"), pool=_NoPool())  # type: ignore[arg-type]
    with TestClient(app, base_url=BASE, headers=CSRF) as client:
        yield client


def _private_routes() -> list[tuple[str, str]]:
    # Every route the app includes comes from these two routers (app.routes wraps them).
    out = []
    for route in [*routes.public.routes, *routes.private.routes, *routes.admin.routes]:
        assert isinstance(route, APIRoute) and route.path.startswith("/api/")
        for method in route.methods or ():
            if (route.path, method) not in PUBLIC:
                out.append((route.path, method))
    return out


def test_every_route_but_health_and_login_needs_a_session(nodb_client: TestClient) -> None:
    api_routes = _private_routes()
    paths = {p for p, _ in api_routes}
    assert {
        "/api/houses",
        "/api/settings",
        "/api/diagnostics",
        "/api/system",
        "/api/jobs",
        "/api/logout",
        "/api/session",
    } <= paths
    for path, method in api_routes:
        path = re.sub(r"\{[^}]+\}", "1", path)
        r = nodb_client.request(method, path, json={"x": 1})
        assert r.status_code == 401, (path, method, r.text)
        assert r.json() == {"error": "not logged in"}
        # A forged or foreign cookie is no better.
        nodb_client.cookies.set(auth.COOKIE_NAME, "forged.value.sig")
        assert nodb_client.request(method, path).status_code == 401
        nodb_client.cookies.clear()


def test_login_body_checks_need_no_database(nodb_client: TestClient) -> None:
    c = nodb_client
    assert c.post("/api/login", content=b"not json").status_code == 400
    assert c.post("/api/login", json={}).status_code == 400
    assert c.post("/api/login", json={"username": "admin"}).status_code == 400
    assert c.post("/api/login", json={"username": "admin", "password": 5}).status_code == 400
    assert c.post("/api/login", json={"username": " ", "password": "x"}).status_code == 400
    # P13: a body over the limit is refused before it is read
    big = c.post("/api/login", content=b"[" * 16, headers={"content-length": str(7 * 1024 * 1024)})
    assert big.status_code == 413 and big.json() == {"error": "request body too large"}


def test_an_address_cannot_steer_the_terminal_that_shows_the_log(
    nodb_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    r = nodb_client.post("/api/%1b%5B31mred", headers={auth.CSRF_HEADER: ""})
    assert r.status_code == 403
    (line,) = [r.getMessage() for r in caplog.records]
    assert "red" in line and line.isprintable()


def test_only_three_paths_take_a_large_body(nodb_client: TestClient) -> None:
    """Every other one takes at most 256,000 bytes. With 6 MB for all of them one user filled the
    container's memory, by not finishing the requests that they may send in a minute."""

    def refused(path: str, size: int) -> bool:
        r = nodb_client.post(path, content=b"x", headers={"content-length": str(size)})
        assert r.status_code != 413 or r.json() == {"error": "request body too large"}
        return r.status_code == 413

    for path, most in {
        "/api/addon/upload": 8_000_000,
        "/api/trades/import": 6_000_000,
        "/api/addon/book": 5_000_000,
        "/api/addon/undo": 256_000,
        "/api/trades": 256_000,
        "/api/login": 256_000,
        "/api/trades/import/": 256_000,  # no such path
    }.items():
        assert (refused(path, most), refused(path, most + 1)) == (False, True), path


def _api_routes() -> list[APIRoute]:
    routers = (routes.public, routes.private, routes.admin)
    return [r for router in routers for r in router.routes if isinstance(r, APIRoute)]


def test_who_takes_a_large_body_takes_one_of_each_user() -> None:
    """Whatever route a path leads to, with any method: the limit asks for the path alone. A place
    that comes after the body is of no use, because by then it is in memory."""
    large = set()
    for route in _api_routes():
        order = [dep.call for dep in route.dependant.dependencies]
        for path in MAX_BODIES:
            if route.path_regex.match(path) and read_body in order:
                assert places.own_place in order[: order.index(read_body)], (route.methods, path)
                large.add(path)
    assert large == set(MAX_BODIES)


def test_caddy_has_the_same_limits_as_the_api() -> None:
    """P18: every `request_body` that matches a request limits it, so the smallest one wins."""
    text = CADDYFILE.read_text()
    named = dict(re.findall(r"^\t(@\w+) \{\n(.*?)^\t\}", text, re.M | re.S))
    rules = re.findall(r"^\trequest_body (\S+) \{\n\t\tmax_size (\d+)([KM])B\n\t\}", text, re.M)
    assert len(rules) == text.count("max_size")

    def limit(path: str) -> int:
        sizes = []
        for matcher, size, unit in rules:
            lines = re.findall(r"(not )?path (.+)", named.get(matcher, f"path {matcher}"))
            if all(any(fnmatch(path, p) for p in paths.split()) != bool(no) for no, paths in lines):
                sizes.append(int(size) * {"K": 1_000, "M": 1_000_000}[unit])
        return min(sizes)

    paths = {r.path for r in _api_routes()} - {"/api/login"}
    assert {path: limit(path) for path in paths} == {
        path: MAX_BODIES.get(path, MAX_BODY_BYTES) for path in paths
    }
    assert limit("/api/login") == 16_000  # without a session, so Caddy lets even less through


def test_caddy_gives_a_whole_body_a_few_minutes() -> None:
    """By itself it ends only a body of which nothing comes, so a byte now and then would keep any
    number of them in memory. The time is a compromise between the two lines below: a longer one
    lets more of them pile up, a shorter one shuts out slow lines (spec 10 section 8)."""
    times = r"\t\ttimeouts \{\n\t\t\tread_body (\d+)m\n\t\t\twrite (\d+)m\n\t\t\}"
    block = rf"^\tservers \{{\n(?:\t\t.*\n)*?{times}"
    (found,) = re.findall(block, CADDYFILE.read_text(), re.M)
    minutes, answer = int(found[0]), int(found[1])
    # It runs from the start of the request: the slowest upload waits 25 s and is then worked on.
    assert answer >= minutes + 2
    # The largest file gets through on a line of 27 kB a second.
    assert max(MAX_BODIES.values()) / (minutes * 60) <= 27_000
    # One user can leave as many unfinished as were measured to fit into the api's memory: 360.
    # The writes are counted in windows of a minute, and that time touches one more of them.
    assert auth.WRITE_RATE_PER_MINUTE * (minutes + 1) <= 360


def test_caddy_limits_connections_and_running_requests() -> None:
    """Spec 10 section 8. Behind Tailscale every connection has the same address, so there only
    their sum is limited."""
    text = CADDYFILE.read_text()

    def limits(block: str) -> list[dict[str, int]]:
        found = re.findall(rf"^\t+{block} \{{\n(.*?)^\t+\}}", text, re.M | re.S)
        return [{k: int(n) for k, n in re.findall(r"(\w+) (\d+)", body)} for body in found]

    assert limits("conn_limit") == [{"total": 400}, {"per_address": 64, "total": 400}]
    assert limits("active_limit") == [{"per_address": 100, "total": 250}]
    assert "protocols h1 h2\n" in text  # conn_limit counts TCP only
    # The frontend's files are compressed in the image, and only the api's answers by Caddy.
    assert re.findall(r"^(\t+)encode (.+)$", text, re.M) == [("\t\t", "gzip")]
    assert text.count("precompressed br gzip") == 2


def test_unknown_api_path_is_json_404(nodb_client: TestClient) -> None:
    r = nodb_client.get("/api/nope")
    assert r.status_code == 404 and r.json() == {"error": "no such endpoint"}


def test_health_without_database_is_503(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, "postgresql://unused"), pool=_NoPool())  # type: ignore[arg-type]
    with TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False) as client:
        r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["database"] is False


# ---------------------------------------------------------------- endpoints (db)


def _login(c: TestClient, username: str, password: str, **kw: Any) -> Any:
    return c.post("/api/login", json={"username": username, "password": password}, **kw)


@pytest.mark.db
def test_login_paths(api: TestClient) -> None:
    c = api
    c.cookies.clear()
    r = _login(c, "admin", "wrong")
    assert r.status_code == 401 and r.json() == {"error": "wrong username or password"}
    assert auth.COOKIE_NAME not in r.cookies
    assert _login(c, "nobody", PASSWORD).status_code == 401
    # a non-ASCII look-alike of "admin" (U+0130) is no account, whatever lower() does
    assert _login(c, "adm\u0130n", PASSWORD).status_code == 401

    r = _login(c, "ADMIN", PASSWORD)  # usernames ignore case
    assert r.status_code == 200
    assert r.json()["user"] == {
        "user_id": 1,
        "username": "admin",
        "is_admin": True,
        "must_change_password": False,
    }
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert f"Max-Age={30 * 24 * 3600}" in cookie
    body = c.get("/api/session").json()
    assert body == {
        "authenticated": True,
        "user": {
            "user_id": 1,
            "username": "admin",
            "is_admin": True,
            "must_change_password": False,
        },
    }

    r = c.post("/api/logout")
    assert r.status_code == 200
    assert c.get("/api/session").status_code == 401


@pytest.mark.db
def test_login_lockout_per_address_and_username(api: TestClient, db: psycopg.Connection) -> None:
    c = api
    users.create_user(db, "bob", auth.hash_password("bob password 12"))
    for _ in range(4):
        assert _login(c, "admin", "bad").status_code == 401
    r = _login(c, "admin", "bad")
    assert r.status_code == 429 and int(r.headers["retry-after"]) == 900
    # Locked: even the right password is refused, from this address ...
    assert _login(c, "admin", PASSWORD).status_code == 429
    assert _login(c, "bob", "bob password 12").status_code == 429
    # ... and for this username from another address (Caddy's X-Real-IP).
    other = {"X-Real-IP": "100.64.0.9"}
    assert _login(c, "admin", PASSWORD, headers=other).status_code == 429
    assert _login(c, "bob", "bob password 12", headers=other).status_code == 200
    # P13: the admins hear of a locked account, without the address
    ev = db.execute("SELECT user_id, kind, subject, payload->>'text' FROM alert_event").fetchall()
    assert len(ev) == 1 and ev[0][:3] == (None, "login_lockout", "admin")
    assert "locked for 15 min" in ev[0][3] and "testclient" not in ev[0][3]


@pytest.mark.db
def test_upgrade_bootstrap_and_disabled_user(api: TestClient, db: psycopg.Connection) -> None:
    # The migrated admin got the hash and the name from the settings at start.
    admin = users.get_user(db, 1)
    assert admin is not None and admin.username == "admin" and admin.password_hash == HASH
    # A set hash is never replaced by APP_PASSWORD_HASH again.
    assert not users.bootstrap_admin(db, auth.hash_password("other one 1234"), "x")
    # A migration applied after the API started: the login bootstraps.
    db.execute("UPDATE app_user SET password_hash = '' WHERE user_id = 1")
    api.cookies.clear()
    assert _login(api, "admin", PASSWORD).status_code == 200

    users.create_user(db, "carol", auth.hash_password("carol password"))
    c = api
    c.cookies.clear()
    assert _login(c, "carol", "carol password").status_code == 200
    assert c.get("/api/session").json()["user"]["is_admin"] is False
    uid = users.find_user(db, "carol").user_id  # type: ignore[union-attr]
    users.update_flags(db, uid, disabled=True)
    assert c.get("/api/session").status_code == 401  # the session ends at once
    r = _login(c, "carol", "carol password")
    assert r.status_code == 403 and r.json() == {"error": "this account is disabled"}
    assert _login(c, "carol", "wrong").status_code == 401  # no hint without the password


@pytest.mark.db
def test_password_change_ends_other_sessions(api: TestClient, tmp_path: Path) -> None:
    c = api
    old_cookie = c.cookies.get(auth.COOKIE_NAME)
    r = c.post("/api/password", json={"current": "nope", "new": "x" * 12})
    assert r.status_code == 403
    r = c.post("/api/password", json={"current": PASSWORD, "new": "short"})
    assert r.status_code == 422 and "12 characters" in r.json()["error"]
    r = c.post("/api/password", json={"current": PASSWORD, "new": "a brand new password"})
    assert r.status_code == 200
    assert c.get("/api/session").status_code == 200  # this session got a new cookie
    c.cookies.clear()  # or the client sends both cookies and their order decides
    c.cookies.set(auth.COOKIE_NAME, old_cookie or "")
    assert c.get("/api/session").status_code == 401  # the old cookie is dead
    c.cookies.clear()
    assert _login(c, "admin", PASSWORD).status_code == 401
    assert _login(c, "admin", "a brand new password").status_code == 200


@pytest.fixture
def api(db: psycopg.Connection, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    migrate(db)
    settings = _settings(tmp_path, db_url)
    pool: ConnectionPool = make_pool(settings, open_now=True)
    try:
        with TestClient(create_app(settings, pool=pool), base_url=BASE, headers=CSRF) as client:
            assert (
                client.post(
                    "/api/login", json={"username": "admin", "password": PASSWORD}
                ).status_code
                == 200
            )
            yield client
    finally:
        pool.close()


def _seed(db: psycopg.Connection) -> datetime:
    now = datetime.now(UTC).replace(microsecond=0)
    ts = now - timedelta(minutes=20)
    for house in (111, 114, 117):
        for kind in ("auctions", "commodities"):
            for back in (0, 1):
                db.execute(
                    "INSERT INTO snapshot (house_id, kind, ts, n_rows, processed_at,"
                    " pipeline_version, flows_done) VALUES (%s, %s, %s, 100, %s, 2, %s)",
                    (house, kind, ts - timedelta(hours=back), ts, back == 0),
                )
    db.execute(
        "INSERT INTO job_run (job, started_at, finished_at, status, detail) VALUES"
        " ('pipeline', now() - interval '5 min', now() - interval '4 min', 'ok', '{}'),"
        " ('maintenance', now() - interval '2 hours', now() - interval '2 hours', 'failed',"
        '  \'{"error": "x"}\')'
    )
    db.execute(
        "INSERT INTO diagnostic (name, run_at, house_id, ok, result) VALUES"
        " ('D1', now() - interval '1 day', 111, true, '{\"n\": 1}'),"
        " ('D1', now(), 111, false, '{\"n\": 2}'),"
        " ('D3', now(), NULL, true, '{\"both\": 0}')"
    )
    return ts


@pytest.mark.db
def test_health_houses_and_stream_ages(api: TestClient, db: psycopg.Connection) -> None:
    ts = _seed(db)
    r = api.get("/api/health")
    body = r.json()
    assert r.status_code == 200 and body["ok"] and body["database"]
    assert body["snapshot_ts"] == ts.isoformat().replace("+00:00", "Z")
    assert len(body["streams"]) == 6
    s = body["streams"][0]
    assert (s["house_id"], s["kind"]) == (111, "auctions")
    assert 19 <= s["age_minutes"] <= 22
    assert s["next_expected_ts"] == (ts + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    assert s["snapshots_24h"] == 2 and s["flows_done"] is True

    # Health stays public.
    api.cookies.clear()
    assert api.get("/api/health").status_code == 200


@pytest.mark.db
def test_health_with_no_snapshots_is_stale(api: TestClient) -> None:
    body = api.get("/api/health").json()
    assert body["ok"] is False and body["collector_stale"] is True
    assert all(s["latest_ts"] is None for s in body["streams"])


@pytest.mark.db
def test_houses(api: TestClient, db: psycopg.Connection) -> None:
    ts = _seed(db)
    body = api.get("/api/houses").json()
    assert [h["house_id"] for h in body["items"]] == [111, 114, 117]
    assert body["items"][2]["cut_bps"] == 1500
    assert body["items"][0]["latest_ts"]["auctions"] == ts.isoformat().replace("+00:00", "Z")
    assert body["snapshot_ts"] is not None


@pytest.mark.db
def test_settings_get_put(api: TestClient, db: psycopg.Connection) -> None:
    body = api.get("/api/settings").json()
    assert body["settings"] == usersettings.DEFAULTS
    assert body["options"]["home_house"] == [111, 114, 117]

    r = api.put("/api/settings", json={"budget": 12_345_678, "risk_profile": "conservative"})
    assert r.status_code == 200
    assert r.json()["settings"]["budget"] == 12_345_678
    stored = db.execute(
        "SELECT value FROM user_setting WHERE user_id = 1 AND key = 'budget'"
    ).fetchone()
    assert stored is not None and stored[0] == 12_345_678

    r = api.put("/api/settings", json={"budget": -5})
    assert r.status_code == 422 and "budget" in r.json()["error"]
    r = api.put("/api/settings", json={"home_house": 114, "time_zone": "Nowhere/City"})
    assert r.status_code == 422
    # Nothing of a rejected update is written.
    assert api.get("/api/settings").json()["settings"]["home_house"] == 111
    assert api.put("/api/settings", content=b"[").status_code == 400
    assert api.get("/api/settings").json()["settings"]["risk_profile"] == "conservative"

    chars = [
        {"name": "Main", "house_id": 111, "professions": [{"id": 165, "skill": 250}]},
        {"name": "Alt", "house_id": 111, "professions": [{"id": 165, "skill": None}]},
    ]
    r = api.put("/api/settings", json={"characters": chars})
    assert r.status_code == 200 and r.json()["settings"]["characters"] == chars
    assert r.json()["professions"] == [{"id": 165, "skill": 250}]
    assert api.get("/api/settings").json()["professions"] == [{"id": 165, "skill": 250}]


@pytest.mark.db
def test_diagnostics_latest_and_history(api: TestClient, db: psycopg.Connection) -> None:
    _seed(db)
    body = api.get("/api/diagnostics").json()
    assert body["total"] == 2
    d1 = next(i for i in body["items"] if i["name"] == "D1")
    assert d1["result"] == {"n": 2} and d1["ok"] is False
    body = api.get("/api/diagnostics", params={"latest": "false", "name": "D1"}).json()
    assert body["total"] == 2
    body = api.get("/api/diagnostics", params={"sort": "name", "order": "asc", "limit": 1}).json()
    assert [i["name"] for i in body["items"]] == ["D1"] and body["limit"] == 1
    assert api.get("/api/diagnostics", params={"sort": "bogus"}).status_code == 400
    assert api.get("/api/diagnostics", params={"limit": 201}).status_code == 422
    assert "error" in api.get("/api/diagnostics", params={"limit": 0}).json()


@pytest.mark.db
def test_jobs_and_system(api: TestClient, db: psycopg.Connection) -> None:
    _seed(db)
    body = api.get("/api/jobs", params={"status": "failed"}).json()
    assert body["total"] == 1 and body["items"][0]["job"] == "maintenance"
    body = api.get("/api/jobs", params={"sort": "job", "order": "asc"}).json()
    assert [i["job"] for i in body["items"]] == ["maintenance", "pipeline"]
    assert body["items"][1]["duration_s"] == 60.0

    body = api.get("/api/system").json()
    assert body["pipeline_version"] == PIPELINE_VERSION  # the seeded snapshots are at 2
    assert {"table", "bytes", "rows_estimate"} <= set(body["tables"][0])
    assert "sku_hour" in {t["table"] for t in body["tables"]}
    jobs = {j["job"]: j for j in body["jobs"]}
    assert jobs["maintenance"]["failed_24h"] == 1 and jobs["pipeline"]["last_status"] == "ok"
    assert body["coverage"]["skus"] == 0
    assert body["snapshots_by_version"] == [
        {"pipeline_version": 2, "snapshots": 12, "with_flows": 6}
    ]
    assert body["disk"]["total"] > 0
    # P13: response times per route template since the api started
    routes = {(e["method"], e["route"]): e for e in body["endpoints"]}
    assert routes[("GET", "/api/jobs")]["count"] == 2
    assert isinstance(body["job_durations_7d"], list)


@pytest.mark.db
def test_settings_jsonb_from_other_writer(api: TestClient, db: psycopg.Connection) -> None:
    db.execute(
        "INSERT INTO user_setting (user_id, key, value) VALUES (1, 'time_zone', %s)",
        (Jsonb("Asia/Tokyo"),),
    )
    assert api.get("/api/settings").json()["settings"]["time_zone"] == "Asia/Tokyo"


def test_api_settings_from_env(tmp_path: Path) -> None:
    from fah.config import ConfigError, load_settings

    env = {"APP_PASSWORD_HASH": HASH, "SESSION_SECRET": SECRET, "COOKIE_SECURE": "false"}
    s = load_settings(env, env_file=tmp_path / "none")
    assert s.app_password_hash.get() == HASH and not s.cookie_secure and not s.serve_icons
    assert s.admin_username == "admin"
    assert (
        load_settings({"ADMIN_USERNAME": "Niclas"}, env_file=tmp_path / "none").admin_username
        == "Niclas"
    )
    assert "argon2" not in repr(s)
    with pytest.raises(ConfigError):
        load_settings({"COOKIE_SECURE": "maybe"}, env_file=tmp_path / "none")
