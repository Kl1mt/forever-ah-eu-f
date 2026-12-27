"""P15 review, area h1: login, sessions, users, admin, settings (spec 09 section 1), and
the input findings h2-3, h2-4 and h2-6 of area H2 (one central place: `api/common.py`)."""

from __future__ import annotations

import asyncio
import inspect
import io
import json
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from fah.api import addon, auth, common, places, routes
from fah.api.app import create_app, make_pool
from fah.config import Secret, Settings
from fah.db import users
from fah.db.migrate import migrate
from tests.test_api_market import mapi  # noqa: F401 - the fixture: a seeded market

PASSWORD = "correct horse battery staple"
HASH = auth.hash_password(PASSWORD)
BOB_PW = "bob's long password"
BOB_HASH = auth.hash_password(BOB_PW)
SECRET = "s" * 48
BASE = "https://testserver"  # the cookie is Secure: httpx only sends it over https
CSRF = {"X-Requested-With": "fah"}


def _settings(tmp_path: Path, db_url: str = "postgresql://unused") -> Settings:
    return Settings(
        database_url=Secret(db_url),
        data_dir=tmp_path,
        app_password_hash=Secret(HASH),
        session_secret=Secret(SECRET),
    )


def _login(c: TestClient, username: str, password: str, **kw: Any) -> Any:
    return c.post("/api/login", json={"username": username, "password": password}, **kw)


def _client(app: Any) -> TestClient:
    """Server errors come back as 500 responses instead of being raised in the test."""
    return TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False)


@pytest.fixture
def app_db(db: psycopg.Connection, db_url: str, tmp_path: Path) -> Iterator[Any]:
    """The app on a migrated database with the users admin and bob (no client yet)."""
    migrate(db)
    users.create_user(db, "bob", BOB_HASH)
    settings = _settings(tmp_path, db_url)
    pool = make_pool(settings, open_now=True)
    try:
        yield create_app(settings, pool=pool)
    finally:
        pool.close()


@pytest.fixture
def api(app_db: Any) -> Iterator[TestClient]:
    """A client logged in as admin."""
    with _client(app_db) as c:
        assert _login(c, "admin", PASSWORD).status_code == 200
        yield c


# ---------------------------------------------------------------- h1-2: the event loop


def _calls(dependant: Any) -> Iterator[Any]:
    for dep in dependant.dependencies:
        yield dep.call
        yield from _calls(dep)


def test_no_route_runs_on_the_event_loop(tmp_path: Path) -> None:
    """h1-2: every handler and every dependency is a plain `def` (FastAPI runs those in
    worker threads), so the pool, argon2 and SQL never block the event loop. Four only wait,
    and do that on the loop: `common.read_body` for the request body, `places.own_place`, and
    `turn` and `body_place` of `fah.api.addon` for other requests."""
    create_app(_settings(tmp_path), pool=object())  # type: ignore[arg-type]
    seen, waiting = 0, set()
    for route in [*routes.public.routes, *routes.private.routes, *routes.admin.routes]:
        assert isinstance(route, APIRoute)
        seen += 1
        assert not inspect.iscoroutinefunction(route.endpoint), f"async handler: {route.path}"
        for call in _calls(route.dependant):
            if inspect.iscoroutinefunction(call) or inspect.isasyncgenfunction(call):
                waiting.add(call)
    assert seen > 50
    assert waiting == {common.read_body, places.own_place, addon.turn, addon.body_place}


def test_a_client_that_goes_away_while_it_sends_is_no_error(tmp_path: Path) -> None:
    """P18: a file of 8 MB over a slow line is often broken off, and each time the log got 190
    lines of a traceback."""
    app = create_app(_settings(tmp_path), pool=object())  # type: ignore[arg-type]
    head = [(b"content-type", b"application/json"), (b"x-requested-with", b"fah")]
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": "/api/login",
        "raw_path": b"/api/login",
        "root_path": "",
        "query_string": b"",
        "headers": head,
        "client": ("192.0.2.1", 1),
        "server": ("testserver", 443),
    }
    sent = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    async def send(message: Any) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))  # `ClientDisconnect` does not come out of it
    assert sent[0]["status"] == 499


@pytest.mark.db
def test_a_login_does_not_freeze_the_api_when_the_pool_is_busy(
    app_db: Any, db_url: str, db: psycopg.Connection
) -> None:
    """h1-2 (`loop_freeze.py`): four slow queries hold the four pooled connections and a
    login arrives. The login used to wait for a connection on the event loop, which the
    four requests needed to give theirs back: nobody moved until the pool's timeout, the
    login answered 500 and everything else hung meanwhile."""
    app_db.state.pool.timeout = 4.0  # the default is 30 s; long enough to tell apart
    took: dict[str, tuple[int, float]] = {}

    def call(name: str, fn: Any) -> None:
        t0 = time.perf_counter()
        r = fn()
        took[name] = (r.status_code, time.perf_counter() - t0)

    # One client: its requests share one event loop, as the requests of a server do.
    with _client(app_db) as c:
        r = _login(c, "bob", BOB_PW)
        assert r.status_code == 200
        bob = {"Cookie": f"{auth.COOKIE_NAME}={r.cookies[auth.COOKIE_NAME]}"}
        c.cookies.clear()
        with psycopg.connect(db_url) as lock:
            lock.execute("LOCK TABLE house IN ACCESS EXCLUSIVE MODE")  # held until commit
            slow = [
                threading.Thread(
                    target=call, args=(f"houses{i}", lambda: c.get("/api/houses", headers=bob))
                )
                for i in range(4)
            ]
            for t in slow:
                t.start()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:  # until all four wait in SQL
                n = db.execute("SELECT count(*) FROM pg_locks WHERE NOT granted").fetchone()
                if n is not None and n[0] >= 4:
                    break
                time.sleep(0.05)
            login = threading.Thread(
                target=call, args=("login", lambda: _login(c, "admin", PASSWORD))
            )
            login.start()
            time.sleep(0.5)  # the login now waits for a pooled connection
            released = time.perf_counter()
            lock.commit()  # the four slow queries finish now
            for t in [*slow, login]:
                t.join(timeout=30)
            done = time.perf_counter() - released
        health = c.get("/api/health")
    assert [took[f"houses{i}"][0] for i in range(4)] == [200] * 4
    assert took["login"][0] == 200, took
    assert done < 3.0, f"answered {done:.1f} s after the slow queries ended"
    assert health.status_code == 200


@pytest.mark.db
def test_many_requests_at_once_do_not_wait_for_each_other(app_db: Any) -> None:
    """P18: a request waits in a thread for its connection and needs a thread again to go on. With
    anyio's 40 threads sixty requests stood still until the pool's timeout: four had a connection
    and no thread, and forty of the others had a thread and no connection."""
    app_db.state.pool.timeout = 4.0  # as above
    start = threading.Barrier(60)

    def call(_: int) -> int:
        start.wait()
        return c.get("/api/houses").status_code

    with _client(app_db) as c, ThreadPoolExecutor(60) as pool:
        assert _login(c, "bob", BOB_PW).status_code == 200
        assert list(pool.map(call, range(60))) == [200] * 60


def test_argon2_runs_two_at_a_time_at_most(monkeypatch: pytest.MonkeyPatch) -> None:
    """h1-2: with handlers in worker threads, logins verify in parallel; each argon2
    computation takes 64 MiB, so their number at one time is bounded."""
    running, most = 0, 0
    guard = threading.Lock()

    class Slow:
        def verify(self, stored: str, password: str) -> bool:
            nonlocal running, most
            with guard:
                running += 1
                most = max(most, running)
            time.sleep(0.05)
            with guard:
                running -= 1
            return True

    monkeypatch.setattr(auth, "_hasher", Slow())
    threads = [threading.Thread(target=auth.verify_password, args=("h", "p")) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most == 2


@pytest.mark.db
def test_logins_at_the_same_moment_get_five_guesses_not_one_each(
    app_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """h1-2 (b): the lock was checked, the password verified and only then the failure
    counted. In threads, twelve wrong passwords sent together were twelve guesses. A try
    is counted before the password is checked now."""
    checked: list[str] = []

    def slow_verify(stored: str, password: str) -> bool:
        checked.append(password)
        time.sleep(0.4)  # every request is past the lock check before the first ends
        return False

    monkeypatch.setattr(auth, "verify_password", slow_verify)
    codes: list[int] = []
    with _client(app_db) as c:
        threads = [
            threading.Thread(
                target=lambda i=i: codes.append(_login(c, "bob", f"guess number {i}").status_code)
            )
            for i in range(12)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
    assert len(checked) == auth.MAX_FAILURES, f"{len(checked)} passwords were checked"
    assert sorted(codes) == [401] * 4 + [429] * 8


@pytest.mark.db
def test_a_username_created_meanwhile_is_a_409(
    api: TestClient, db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """h1-2 (a), `create_race.py`: two requests that create one name both pass the check
    "is the name free"; the second insert hit the unique index and answered 500."""
    monkeypatch.setattr(users, "find_user", lambda conn, name: None)  # the check just passed
    r = api.post("/api/admin/users", json={"username": "Bob", "password": "a long password!"})
    assert (r.status_code, r.json()) == (409, {"error": "username 'Bob' is taken"})
    with pytest.raises(users.UsernameTakenError):
        users.create_user(db, "BOB", BOB_HASH)
    assert db.execute("SELECT count(*) FROM app_user").fetchone() == (2,)


# ---------------------------------------------------------------- h1-1: twenty a day


def test_twenty_failures_in_a_day_lock_for_a_day() -> None:
    """h1-1, the worked example of `auth.Lockout`: four wrong passwords every 15 minutes
    and 1 second never made five in the window, so nothing ever locked (384 guesses a
    day). The twentieth failure within 24 hours now locks the key for 24 hours."""
    clock = [0.0]
    lock = auth.Lockout(now=lambda: clock[0])
    got = []
    for _ in range(5):
        got += [lock.fail("user:bob") for _ in range(4)]
        clock[0] += 901.0
    assert got == [0] * 19 + [86400]
    assert got.index(86400) == 19 and clock[0] - 901.0 == 3604.0  # 60 min 4 s after the first
    assert lock.strikes("user:bob") == 1
    assert lock.retry_after("user:bob") == 86400 - 901
    clock[0] = 3604.0 + 86400  # the day is over: a new day's count starts
    assert [lock.fail("user:bob") for _ in range(4)] == [0] * 4
    # a success forgets the day's failures too
    lock = auth.Lockout(now=lambda: clock[0])
    for _ in range(4):
        got = [lock.fail("a") for _ in range(4)]
        clock[0] += 901.0
    lock.succeed("a")
    assert [lock.fail("a") for _ in range(4)] == [0] * 4


def test_a_flood_of_one_off_keys_does_not_fill_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    """h1-1: a key now lives a day after its last failure. Above the cap only locked keys
    and keys with a lockout behind them are kept."""
    monkeypatch.setattr(auth, "PRUNE_ABOVE", 100)
    monkeypatch.setattr(auth, "ENTRY_CAP", 300)
    clock = [0.0]
    lock = auth.Lockout(now=lambda: clock[0])
    lock._prune_above = 100
    for _ in range(5):
        lock.fail("user:locked")
    most = 0
    for i in range(5000):
        lock.fail(f"addr:{i}")
        most = max(most, len(lock._entries))
    assert most <= 2 * 300 + 2
    assert lock.retry_after("user:locked") == 900


@pytest.mark.db
def test_about_20_guesses_a_day_per_username(app_db: Any, db: psycopg.Connection) -> None:
    """h1-1 (`test_lockout.py`): spec 09 section 1 says "about 20 guesses a day per
    username". Stopping at four wrong passwords per 15 minutes, each from a new address,
    was 384 guesses in a day without a lockout or an alert."""
    clock = [1_000_000.0]
    app_db.state.lockout = auth.Lockout(now=lambda: clock[0])
    start, guesses, refused, i = clock[0], 0, 0, 0
    with _client(app_db) as c:
        while clock[0] - start < 24 * 3600:
            r = _login(
                c, "bob", "wrong password!", headers={"X-Real-IP": f"10.0.{i // 256}.{i % 256}"}
            )
            i += 1
            if r.status_code == 401:
                guesses += 1
            else:
                assert r.status_code == 429
                refused += 1
            if (guesses + refused) % 4 == 0:
                clock[0] += 900.5  # wait out the 15-minute window after every 4th try
        # the 20th is told "locked for a day"; the right password is refused meanwhile
        assert (guesses, refused) == (19, 365)
        r = _login(c, "bob", BOB_PW, headers={"X-Real-IP": "10.9.9.9"})
        assert r.status_code == 429
    ev = db.execute(
        "SELECT subject, payload->>'text' FROM alert_event WHERE kind = 'login_lockout'"
    ).fetchall()
    assert len(ev) == 1 and ev[0][0] == "bob" and "locked for 24 h" in ev[0][1]


@pytest.mark.db
def test_an_address_named_like_a_username_key_locks_no_account(app_db: Any) -> None:
    """h1 "To check": address keys shared one name space with the usernames' keys, so
    five failures "from the address" `user:bob` locked the account bob. Nothing can send
    that address past Caddy; the prefix `addr:` makes it impossible for good."""
    with _client(app_db) as c:
        for i in range(5):
            _login(c, f"nobody{i}", "wrong password!", headers={"X-Real-IP": "user:bob"})
        assert _login(c, "bob", BOB_PW, headers={"X-Real-IP": "192.0.2.200"}).status_code == 200


# ---------------------------------------------------------------- Q4: lifting a lock


def test_lift_forgets_the_username_and_the_addresses_of_its_failures() -> None:
    clock = [0.0]
    lock = auth.Lockout(now=lambda: clock[0])
    for _ in range(5):
        lock.attempt("user:bob", "addr:1.1.1.1")
    lock.attempt("user:carol", "addr:2.2.2.2")
    assert lock.retry_after("user:bob") == lock.retry_after("addr:1.1.1.1") == 900
    assert lock.lift("user:bob") is True
    assert lock.retry_after("user:bob") == lock.retry_after("addr:1.1.1.1") == 0
    assert lock.strikes("user:bob") == 0
    assert lock.attempt("user:bob", "addr:1.1.1.1") == (0, (0, 0))  # a new count
    assert lock.lift("user:nobody") is False
    assert lock.lift("user:carol") is False  # counted, not locked
    assert "addr:2.2.2.2" not in lock._entries


@pytest.mark.db
def test_fah_users_unlock_lifts_a_lock_without_a_restart(
    app_db: Any, db: psycopg.Connection, db_url: str, monkeypatch: Any, capsys: Any
) -> None:
    """The user's answer Q4: the lock stays per login name, and the admin can lift it
    with a command. The command runs in another process than the api, so it leaves a
    request on the account, which the api takes at the next login for that name."""
    from fah import cli

    monkeypatch.setenv("DATABASE_URL", db_url)
    home, other = {"X-Real-IP": "198.51.100.7"}, {"X-Real-IP": "203.0.113.9"}
    with _client(app_db) as c:
        codes = [_login(c, "Bob", "wrong password!", headers=home).status_code for _ in range(5)]
        assert codes == [401, 401, 401, 401, 429]
        assert _login(c, "bob", BOB_PW, headers=home).status_code == 429
        assert _login(c, "bob", BOB_PW, headers=other).status_code == 429  # the name is locked

        assert cli.main(["users", "unlock", "nobody"]) == 1
        assert cli.main(["users", "unlock", "BOB"]) == 0
        assert "bob may try again" in capsys.readouterr().out
        # bob's own address was locked by the same five failures: it is lifted with it
        r = _login(c, "bob", BOB_PW, headers=home)
        assert r.status_code == 200
        assert db.execute(
            "SELECT unlock_requested FROM app_user WHERE username = 'bob'"
        ).fetchone() == (False,)
        # the request is used up: a later lock holds
        c.cookies.clear()
        for _ in range(5):
            _login(c, "bob", "wrong password!", headers=home)
        assert _login(c, "bob", BOB_PW, headers=home).status_code == 429

        # a request left when nothing was locked is taken by the next login, not kept
        assert cli.main(["users", "unlock", "admin"]) == 0
        assert _login(c, "admin", PASSWORD, headers=other).status_code == 200
        c.cookies.clear()
        for _ in range(5):
            _login(c, "admin", "wrong password!", headers=other)
        assert _login(c, "admin", PASSWORD, headers=other).status_code == 429


# ---------------------------------------------------------------- Q5: ending sessions


def test_the_fingerprint_carries_the_session_counter() -> None:
    codec = auth.SessionCodec(SECRET)
    got = codec.read(codec.issue(7, HASH, 3))
    assert got is not None and got[0] == 7
    assert auth.SessionCodec.matches(got[1], HASH, 3)
    assert not auth.SessionCodec.matches(got[1], HASH, 4)
    assert not auth.SessionCodec.matches(got[1], HASH)
    # counter 0 is the fingerprint of the cookies issued before migration 0019
    assert auth.fingerprint(HASH, 0) == auth.fingerprint(HASH)
    assert auth.fingerprint(HASH, 1) != auth.fingerprint(HASH)


@pytest.mark.db
def test_logout_ends_every_session_of_the_user(app_db: Any) -> None:
    """The user's answer Q5 (`test_sessions.py::test_logout_does_not_end_the_cookie_value`):
    logout only deleted the cookie in the browser, a copy of its value worked for the
    rest of its 30 days. The server now refuses every cookie issued to the user before
    the logout, on the other devices too (accepted by the user)."""
    with _client(app_db) as c, _client(app_db) as phone, _client(app_db) as carol:
        _login(c, "bob", BOB_PW)
        _login(phone, "bob", BOB_PW)
        _login(carol, "admin", PASSWORD)  # another user
        value = c.cookies.get(auth.COOKIE_NAME)
        assert value is not None
        r = c.post("/api/logout")
        assert r.status_code == 200 and "max-age=0" in r.headers["set-cookie"].lower()
        c.cookies.clear()
        assert c.get("/api/session").status_code == 401
        c.cookies.set(auth.COOKIE_NAME, value)  # the copied cookie
        assert c.get("/api/settings").status_code == 401
        assert phone.get("/api/session").status_code == 401
        assert carol.get("/api/session").status_code == 200
        # a new login works, and its cookie too
        c.cookies.clear()
        assert _login(c, "bob", BOB_PW).status_code == 200
        assert c.get("/api/session").status_code == 200


@pytest.mark.db
def test_disabling_ends_the_sessions_for_good(
    api: TestClient, app_db: Any, db_url: str, monkeypatch: Any
) -> None:
    """Q5 (`test_sessions.py::test_password_change_reset_disable_end_sessions`): after an
    admin disabled and enabled a user, the user's old cookies worked again."""
    from fah import cli

    with _client(app_db) as bob:
        uid = _login(bob, "bob", BOB_PW).json()["user"]["user_id"]
        assert api.patch(f"/api/admin/users/{uid}", json={"disabled": True}).status_code == 200
        assert bob.get("/api/session").status_code == 401
        assert api.patch(f"/api/admin/users/{uid}", json={"disabled": False}).status_code == 200
        assert bob.get("/api/session").status_code == 401  # the old cookie stays refused
        assert _login(bob, "bob", BOB_PW).status_code == 200
        # enabling an enabled user, or changing admin rights, ends nothing
        assert api.patch(f"/api/admin/users/{uid}", json={"disabled": False}).status_code == 200
        assert api.patch(f"/api/admin/users/{uid}", json={"is_admin": True}).status_code == 200
        assert bob.get("/api/session").status_code == 200
        # the command line disables the same way
        monkeypatch.setenv("DATABASE_URL", db_url)
        assert cli.main(["users", "disable", "bob"]) == 0
        assert cli.main(["users", "enable", "bob"]) == 0
        assert bob.get("/api/session").status_code == 401


@pytest.mark.db
def test_a_password_change_still_ends_the_other_sessions(app_db: Any) -> None:
    with _client(app_db) as c, _client(app_db) as other:
        _login(c, "bob", BOB_PW)
        _login(other, "bob", BOB_PW)
        old = c.cookies.get(auth.COOKIE_NAME)
        r = c.post("/api/password", json={"current": BOB_PW, "new": "a new long password"})
        assert r.status_code == 200 and c.cookies.get(auth.COOKIE_NAME) != old
        assert c.get("/api/session").status_code == 200  # this one goes on with a new cookie
        assert other.get("/api/session").status_code == 401


# ---------------------------------------------------------------- h1-3: the current password


@pytest.mark.db
def test_the_current_password_cannot_be_guessed_without_limit(
    app_db: Any, db: psycopg.Connection
) -> None:
    """h1-3 (`test_inputs.py::test_current_password_can_be_guessed_without_limit`): with a
    session (a stolen cookie, an unlocked browser) `POST /api/password` took any number
    of wrong values of `current`: 403 each time, nothing counted, nobody told. A wrong
    `current` now counts on the username's lock like a wrong login."""
    clock = [1_000_000.0]
    app_db.state.lockout = auth.Lockout(now=lambda: clock[0])

    def change(c: TestClient, current: Any, new: str = "another long password") -> Any:
        return c.post("/api/password", json={"current": current, "new": new})

    with _client(app_db) as c, _client(app_db) as fresh:
        assert _login(c, "bob", BOB_PW).status_code == 200
        rs = [change(c, f"guess number {i:04d}") for i in range(12)]
        assert [r.status_code for r in rs] == [403] * 4 + [429] * 8
        assert rs[4].headers["retry-after"] == "900"
        assert rs[4].json() == {"error": "too many wrong passwords; try again later"}
        ev = db.execute("SELECT subject, payload->>'text' FROM alert_event").fetchall()
        assert len(ev) == 1 and ev[0][0] == "bob" and "locked for 15 min" in ev[0][1]
        # locked: the right current password is refused too, and so is a login by name;
        # the open session goes on
        assert change(c, BOB_PW).status_code == 429
        assert _login(fresh, "bob", BOB_PW).status_code == 429
        assert c.get("/api/session").status_code == 200
        hashed = db.execute("SELECT password_hash FROM app_user WHERE username = 'bob'").fetchone()
        assert hashed is not None and auth.verify_password(hashed[0], BOB_PW)  # unchanged
        clock[0] += 901
        # a right password clears the count: four wrong, one right, four wrong again
        assert [change(c, "wrong " * 3).status_code for _ in range(4)] == [403] * 4
        assert change(c, BOB_PW, "short").status_code == 422
        assert [change(c, "wrong " * 3).status_code for _ in range(4)] == [403] * 4
        assert change(c, BOB_PW).status_code == 200
        assert _login(fresh, "bob", "another long password").status_code == 200


# ---------------------------------------------------------------- h1-4, h2-3, h2-4, h2-6: inputs

LEAK = ("Traceback", 'File "', "psycopg", "SELECT ", "INSERT ", "/src/fah", "site-packages")


def _refused(r: Any, status: int | None = None) -> str:
    """The error text of a 4xx answer that gives nothing of the server away."""
    assert 400 <= r.status_code < 500, (r.status_code, r.text[:200])
    assert status is None or r.status_code == status, (r.status_code, r.text[:200])
    assert not any(x in r.text for x in LEAK), r.text[:200]
    return str(r.json()["error"])


def test_parse_json_refuses_what_no_table_can_hold() -> None:
    """h2-6, h2-3: `parse_json` is the one door for JSON bodies."""
    assert common.parse_json(b'{"a": [1, "x", {"b": null}]}') == {"a": [1, "x", {"b": None}]}
    with pytest.raises(ValueError, match="nested too deep"):
        common.parse_json(b"[" * 100_000)
    for raw in (b'{"note": "a\\u0000b"}', b'{"a\\u0000": 1}', b'[[{"x": ["\\u0000"]}]]'):
        with pytest.raises(common.ApiError) as err:
            common.parse_json(raw)
        assert (err.value.status_code, err.value.detail) == (400, common.NUL_REFUSED)
    for raw in (b'{"note": "\\ud800"}', b'{"\\udfff": 1}', b'["a\xed\xa0\x80b"]'):
        with pytest.raises(common.ApiError) as err:
            common.parse_json(raw)
        assert (err.value.status_code, err.value.detail) == (400, common.UNICODE_REFUSED)
    # a pair of surrogates is one character, and the six letters "\\u0000" are a text
    assert common.parse_json(b'["\\ud83d\\ude00", "\\\\u0000"]') == ["\U0001f600", "\\u0000"]
    deep = common.parse_json(b"[" * 900 + b'"x"' + b"]" * 900)  # deep, and walked without recursion
    assert isinstance(deep, list)


@pytest.mark.db
@pytest.mark.parametrize(
    "url",
    [
        "/api/market?q=%00",  # h2-3: a NUL in a text parameter
        "/api/items/search?q=a%00b",
        "/api/crafting?q=%00",
        "/api/market?offset=9223372036854775808",  # h2-4: one over bigint
        "/api/sku/1/book?offset=9223372036854775808",
        "/api/watchlist?offset=9223372036854775808",
        "/api/watchlist?offset=10000001",
        "/api/sku/1/book?offset=" + "9" * 5000,
    ],
)
def test_a_bad_query_is_a_4xx_not_a_500(mapi: TestClient, url: str) -> None:  # noqa: F811
    """`test_h2_market.py::test_bad_input_is_a_4xx_not_a_500`, the NUL and offset cases."""
    text = _refused(mapi.get(url), 400 if "%00" in url else 422)
    assert ("NUL" in text) == ("%00" in url)


@pytest.mark.db
def test_the_largest_offset_is_served(mapi: TestClient) -> None:  # noqa: F811
    for url in ("/api/market", "/api/watchlist", "/api/sku/1/book"):
        r = mapi.get(f"{url}?offset={common.MAX_OFFSET}")
        assert r.status_code == 200 and r.json()["items"] == [], url


@pytest.mark.db
@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("PUT", "/api/watchlist", b'{"sku_id": 1, "note": "a\\u0000b"}'),
        ("PUT", "/api/watchlist", b'{"sku_id": 1, "note": "\\ud800"}'),
        ("PUT", "/api/watchlist", b"[" * 100_000),
        ("POST", "/api/feedback", b'{"body": "a\\u0000b"}'),
        ("POST", "/api/feedback", b'{"body": "ok", "page": "/x\\u0000y"}'),
        ("POST", "/api/feedback", b'{"body": "\\ud800"}'),
        ("POST", "/api/alerts", b'{"kind": "price_below", "params": {"x": "a\\u0000"}}'),
        (
            "POST",
            "/api/trades",
            b'{"side": "buy", "qty": 1, "unit_price": 1, "house_id": 111, "sku_id": 1,'
            b' "ts": "2026-12-10T12:00:00Z", "note": "a\\u0000b"}',
        ),
    ],
)
def test_a_bad_body_is_a_400_not_a_500(
    mapi: TestClient,  # noqa: F811
    method: str,
    url: str,
    body: bytes,
) -> None:
    """`test_h2_market.py::test_bad_body_is_a_4xx_not_a_500`, and the same text in the
    bodies of the alerts and the ledger (their endpoints read the body the same way)."""
    r = mapi.request(method, url, content=body, headers={"content-type": "application/json"})
    _refused(r, 400)


def _char(name: str = "A", **kw: Any) -> dict[str, Any]:
    return {"characters": [{"name": name, "house_id": 111, "professions": [], **kw}]}


@pytest.mark.db
def test_settings_values_are_refused_not_a_500(api: TestClient, db: psycopg.Connection) -> None:
    """h1-4 (2) (`test_inputs.py::test_settings_values`)."""
    view = {"name": "v", "query": "", "hidden": []}
    cases = {
        "character name NUL": (_char("a\x00b"), 400),
        "character name lone surrogate": (_char("a\ud800b"), 400),
        "view name NUL": ({"views": {"market": [{**view, "name": "a\x00b"}], "flips": []}}, 400),
        "view query NUL": ({"views": {"market": [{**view, "query": "q=\x00"}], "flips": []}}, 400),
        "profession id 2^40": (_char(professions=[{"id": 2**40, "skill": 1}]), 422),
        "profession id 2^31": (_char(professions=[{"id": 2**31, "skill": 1}]), 422),
    }
    for label, (body, status) in cases.items():
        r = api.put("/api/settings", content=json.dumps(body))
        assert r.status_code == status, (label, r.status_code, r.text[:200])
        _refused(r)
    for raw in ("[" * 5000, "[" * 100_000):
        _refused(api.put("/api/settings", content=raw), 400)
    assert db.execute("SELECT count(*) FROM character").fetchone() == (0,)
    ok = api.put("/api/settings", json=_char(professions=[{"id": 2**31 - 1, "skill": 1}]))
    assert ok.status_code == 200


@pytest.mark.db
def test_login_and_admin_inputs_are_refused_not_a_500(app_db: Any, api: TestClient) -> None:
    """h1-4 (1) and (4) (`test_inputs.py::test_login_body_nested`, `::test_admin_user_inputs`)."""
    with _client(app_db) as anon:  # no session needed for the login
        for raw in ("[" * 12000, b"\xff\xfe{", '{"username": ' + "9" * 9000 + "}"):
            _refused(anon.post("/api/login", content=raw), 400)
        r = _login(anon, "bob\x00", "wrong password!")
        assert _refused(r, 400) == common.NUL_REFUSED
    pw = "a long password!"
    r = api.post("/api/admin/users", json={"username": "eve\n", "password": pw})
    assert _refused(r, 422).startswith("username must be")
    assert users.USERNAME_RE.match("eve\n") is None and users.USERNAME_RE.match("eve")
    with pytest.raises(users.UserError):
        users.check_username("eve\n")
    assert api.post("/api/admin/users", json={"username": "eve", "password": pw}).status_code == 201
    _refused(api.post("/api/admin/users", json={"username": "e\x00e", "password": pw}), 400)


@pytest.mark.db
def test_feedback_inputs_are_refused_not_a_500(api: TestClient, db: psycopg.Connection) -> None:
    """h1-4 (3) (`test_inputs.py::test_feedback_inputs`)."""
    assert _refused(api.post("/api/feedback", json={"body": "it broke\x00 here"}), 400)
    _refused(api.post("/api/feedback", json={"body": "x", "page": "/a\x00b"}), 400)
    _refused(api.patch("/api/admin/feedback/99999999999999999999999", json={"resolved": True}))
    assert db.execute("SELECT count(*) FROM feedback").fetchone() == (0,)


# ---------------------------------------------------------------- the "To check" list


@pytest.mark.db
def test_two_characters_the_database_takes_for_one_name(
    api: TestClient, db: psycopg.Connection
) -> None:
    """h1 "To check": the check compares names with Python's `casefold()`, the table's
    unique index with `lower(name)`. "\u0130" (a capital I with a dot) and "i" differ for
    the first and are one name for the second: the index refused them, a 500."""
    assert db.execute("SELECT lower('\u0130') = 'i'").fetchone() == (True,)
    assert "\u0130".casefold() != "i"
    two = [
        {"name": "\u0130", "house_id": 111, "professions": []},
        {"name": "i", "house_id": 111, "professions": []},
    ]
    assert api.put("/api/settings", json=_char("Keeper")).status_code == 200
    r = api.put("/api/settings", json={"characters": two})
    assert _refused(r, 422) == "two characters have the same name"
    # nothing of the refused request was written
    assert db.execute("SELECT name FROM character").fetchall() == [("Keeper",)]


def test_set_password_refuses_a_password_the_login_would_never_take(
    monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """h1 "To check": `fah set-password` printed a hash for a first admin password of
    more than 1024 bytes, which `auth.verify_password` refuses at every login."""
    from fah import cli

    monkeypatch.setattr("sys.stdin", io.StringIO("x" * 1025 + "\n"))
    assert cli.main(["set-password", "--stdin"]) == 1
    out = capsys.readouterr()
    assert "APP_PASSWORD_HASH" not in out.out and "too long" in out.err
    monkeypatch.setattr("sys.stdin", io.StringIO("x" * 11 + "\n"))
    assert cli.main(["set-password", "--stdin"]) == 1
    monkeypatch.setattr("sys.stdin", io.StringIO("x" * 1024 + "\n"))
    assert cli.main(["set-password", "--stdin"]) == 0
    assert "APP_PASSWORD_HASH='$argon2id$" in capsys.readouterr().out


@pytest.mark.db
def test_an_admin_who_resets_their_own_password_is_logged_out(api: TestClient) -> None:
    """Spec 09 section 1, `PATCH /api/admin/users/{id}` (h1 "Spec to correct"): no current
    password is asked, the flag is not set, and the admin's own session ends too."""
    r = api.patch("/api/admin/users/1", json={"password": "another admin password"})
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is False
    assert "set-cookie" not in r.headers
    assert api.get("/api/session").status_code == 401
    assert _login(api, "admin", "another admin password").status_code == 200
