"""API base, auth and P05 endpoints (spec 09 section 1)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fah.api import auth, routes, usersettings
from fah.api.app import create_app, make_pool
from fah.api.common import ApiError, Page, to_json
from fah.config import Secret, Settings
from fah.db.migrate import migrate

PASSWORD = "correct horse battery staple"
HASH = auth.hash_password(PASSWORD)
SECRET = "s" * 48
BASE = "https://testserver"  # the cookie is Secure: httpx only sends it over https
PUBLIC = {("/api/health", "GET"), ("/api/login", "POST")}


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
    codec = auth.SessionCodec(SECRET, HASH, now=lambda: clock[0])
    value = codec.issue()
    assert codec.valid(value)
    assert value != codec.issue()
    assert not codec.valid(None)
    assert not codec.valid("")
    assert not codec.valid(value[:-2] + "xx")
    assert not auth.SessionCodec("t" * 48, HASH).valid(value)
    # A new password ends old sessions.
    assert not auth.SessionCodec(SECRET, auth.hash_password("another one!")).valid(value)


def test_session_expires_after_30_days() -> None:
    clock = [1_800_000_000.0]
    codec = auth.SessionCodec(SECRET, HASH, now=lambda: clock[0])
    value = codec.issue()
    clock[0] += auth.SESSION_SECONDS - 5
    assert codec.valid(value)
    clock[0] += 10
    assert not codec.valid(value)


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


def test_settings_validation() -> None:
    houses = (111, 114, 117)
    assert usersettings.merged({}, houses) == {
        "home_house": 111,
        "budget": 0,
        "risk_profile": "balanced",
        "time_zone": "Europe/Berlin",
        "characters": [],
        "allow_subcraft": True,
        "cooldowns_ready": False,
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
    assert page.order_by({"name": "n"}, "name") == "n ASC NULLS FIRST"
    assert Page(10, 0, None, "desc").order_by({"t": "ts"}, "t") == "ts DESC NULLS LAST"
    with pytest.raises(ApiError):
        Page(10, 0, "x; DROP TABLE item", "asc").order_by({"name": "n"}, "name")


def test_json_times_are_utc_z_and_money_int() -> None:
    paris = datetime(2026, 12, 15, 14, 3, tzinfo=UTC).astimezone(
        __import__("zoneinfo").ZoneInfo("Europe/Paris")
    )
    out = to_json({"ts": paris, "naive": datetime(2026, 1, 1), "price": 1_234_567})  # noqa: DTZ001
    assert (
        out == b'{"ts":"2026-12-15T15:03:00+01:00","naive":"2026-01-01T00:00:00Z","price":1234567}'
    )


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


# ---------------------------------------------------------------- auth over HTTP (no db)


@pytest.fixture
def nodb_client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(_settings(tmp_path, "postgresql://unused"), pool=_NoPool())  # type: ignore[arg-type]
    with TestClient(app, base_url=BASE) as client:
        yield client


def _private_routes() -> list[tuple[str, str]]:
    # Every route the app includes comes from these two routers (app.routes wraps them).
    out = []
    for route in [*routes.public.routes, *routes.private.routes]:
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
        r = nodb_client.request(method, path, json={"x": 1})
        assert r.status_code == 401, (path, method, r.text)
        assert r.json() == {"error": "not logged in"}
        # A forged or foreign cookie is no better.
        nodb_client.cookies.set(auth.COOKIE_NAME, "forged.value.sig")
        assert nodb_client.request(method, path).status_code == 401
        nodb_client.cookies.clear()


def test_login_paths(nodb_client: TestClient) -> None:
    c = nodb_client
    assert c.post("/api/login", content=b"not json").status_code == 400
    assert c.post("/api/login", json={}).status_code == 400
    assert c.post("/api/login", json={"password": 5}).status_code == 400
    r = c.post("/api/login", json={"password": "wrong"})
    assert r.status_code == 401 and r.json() == {"error": "wrong password"}
    assert auth.COOKIE_NAME not in r.cookies

    r = c.post("/api/login", json={"password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert f"Max-Age={30 * 24 * 3600}" in cookie
    assert c.get("/api/session").json() == {"authenticated": True}

    r = c.post("/api/logout")
    assert r.status_code == 200
    assert c.get("/api/session").status_code == 401


def test_login_lockout_over_http(nodb_client: TestClient) -> None:
    c = nodb_client
    for _ in range(4):
        assert c.post("/api/login", json={"password": "bad"}).status_code == 401
    r = c.post("/api/login", json={"password": "bad"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) == 900
    # Locked: even the right password is refused.
    r = c.post("/api/login", json={"password": PASSWORD})
    assert r.status_code == 429
    # Another address (Caddy's X-Real-IP) is not affected.
    r = c.post("/api/login", json={"password": PASSWORD}, headers={"X-Real-IP": "100.64.0.9"})
    assert r.status_code == 200


def test_unknown_api_path_is_json_404(nodb_client: TestClient) -> None:
    r = nodb_client.get("/api/nope")
    assert r.status_code == 404 and r.json() == {"error": "no such endpoint"}


def test_health_without_database_is_503(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path, "postgresql://unused"), pool=_NoPool())  # type: ignore[arg-type]
    with TestClient(app, base_url=BASE, raise_server_exceptions=False) as client:
        r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["database"] is False


# ---------------------------------------------------------------- endpoints (db)


@pytest.fixture
def api(db: psycopg.Connection, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    migrate(db)
    settings = _settings(tmp_path, db_url)
    pool: ConnectionPool = make_pool(settings, open_now=True)
    try:
        with TestClient(create_app(settings, pool=pool), base_url=BASE) as client:
            assert client.post("/api/login", json={"password": PASSWORD}).status_code == 200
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
    stored = db.execute("SELECT value FROM setting WHERE key = 'budget'").fetchone()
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
    assert body["pipeline_version"] == 2
    assert {"table", "bytes", "rows_estimate"} <= set(body["tables"][0])
    assert "sku_hour" in {t["table"] for t in body["tables"]}
    jobs = {j["job"]: j for j in body["jobs"]}
    assert jobs["maintenance"]["failed_24h"] == 1 and jobs["pipeline"]["last_status"] == "ok"
    assert body["coverage"]["skus"] == 0
    assert body["snapshots_by_version"] == [
        {"pipeline_version": 2, "snapshots": 12, "with_flows": 6}
    ]
    assert body["disk"]["total"] > 0


@pytest.mark.db
def test_settings_jsonb_from_other_writer(api: TestClient, db: psycopg.Connection) -> None:
    db.execute("INSERT INTO setting (key, value) VALUES ('time_zone', %s)", (Jsonb("Asia/Tokyo"),))
    assert api.get("/api/settings").json()["settings"]["time_zone"] == "Asia/Tokyo"


def test_api_settings_from_env(tmp_path: Path) -> None:
    from fah.config import ConfigError, load_settings

    env = {"APP_PASSWORD_HASH": HASH, "SESSION_SECRET": SECRET, "COOKIE_SECURE": "false"}
    s = load_settings(env, env_file=tmp_path / "none")
    assert s.app_password_hash.get() == HASH and not s.cookie_secure and not s.serve_icons
    assert "argon2" not in repr(s)
    with pytest.raises(ConfigError):
        load_settings({"COOKIE_SECURE": "maybe"}, env_file=tmp_path / "none")
