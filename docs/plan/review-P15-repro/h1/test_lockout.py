"""h1 review: the login lockout through the running app (spec 09 section 1, P13 text).
Run: cd wt/backend && PYTHONPATH=<repro> uv run pytest <repro>/test_lockout.py -q -p no:cacheprovider -s"""
from __future__ import annotations

import time
from pathlib import Path

import h1common as H
from fastapi.testclient import TestClient

from fah.api import auth


def _client(app, **headers):
    return TestClient(app, base_url=H.BASE, headers={**H.CSRF, **headers}, raise_server_exceptions=False)


def _events(db):
    return db.execute("SELECT count(*) FROM alert_event WHERE kind = 'login_lockout'").fetchone()[0]


def _fake_clock(app):
    clock = [1_000_000.0]
    app.state.lockout = auth.Lockout(now=lambda: clock[0])
    return clock


def test_escalation_follows_the_spec(tmp_path: Path) -> None:
    """15 min, 1 h, 6 h, 24 h, 24 h; one login_lockout event per lockout; a correct
    password during the lock is refused like a wrong one."""
    with H.env(tmp_path) as e, _client(e["app"], **{"X-Real-IP": "203.0.113.9"}) as c:
        clock = _fake_clock(e["app"])
        seen = []
        for n, expected in enumerate((900, 3600, 21600, 86400, 86400), start=1):
            codes = [H.login(c, "bob", f"wrong password {i}").status_code for i in range(5)]
            assert codes == [401, 401, 401, 401, 429], codes
            r = H.login(c, "bob", H.BOB_PW)  # the right password while locked
            assert r.status_code == 429 and int(r.headers["retry-after"]) == expected
            for _ in range(3):  # hammering during the lock adds no event and no time
                assert H.login(c, "bob", "x" * 12).status_code == 429
            seen.append(int(r.headers["retry-after"]))
            assert _events(e["db"]) == n
            clock[0] += expected + 1
        assert seen == [900, 3600, 21600, 86400, 86400]
        text = e["db"].execute(
            "SELECT payload->>'text', user_id FROM alert_event WHERE kind='login_lockout' ORDER BY 1"
        ).fetchall()
        assert all("203.0.113.9" not in t for t, _ in text) and all(u is None for _, u in text)
        print(text[0])


def test_spellings_share_one_username_lock(tmp_path: Path) -> None:
    with H.env(tmp_path) as e:
        _fake_clock(e["app"])
        names = ["bob", "BOB", " Bob ", "bOb\t", "\nbob"]
        for i, name in enumerate(names):  # five addresses, five spellings
            with _client(e["app"], **{"X-Real-IP": f"198.51.100.{i}"}) as c:
                r = H.login(c, name, "wrong password!")
            assert r.status_code == (401 if i < 4 else 429), (i, r.status_code)
        with _client(e["app"], **{"X-Real-IP": "198.51.100.77"}) as c:
            assert H.login(c, "Bob", H.BOB_PW).status_code == 429


def test_unknown_username_behaves_like_a_known_one(tmp_path: Path) -> None:
    with H.env(tmp_path) as e:
        _fake_clock(e["app"])
        out = {}
        for name in ("bob", "nobody-here", "b\u00f6b", "bob bob"):
            with _client(e["app"], **{"X-Real-IP": "192.0.2." + str(len(out) + 1)}) as c:
                rs = [H.login(c, name, "wrong password!") for _ in range(6)]
                out[name] = [(r.status_code, r.json()["error"], r.headers.get("retry-after")) for r in rs]
        assert out["bob"] == out["nobody-here"] == out["b\u00f6b"] == out["bob bob"], out
        assert _events(e["db"]) == 1  # only the existing account is reported
        # timing: an unknown name still costs one argon2 check
        def timed(name, net):
            best = 9.0
            for i in range(4):
                with _client(e["app"], **{"X-Real-IP": f"192.0.{net}.{i}"}) as c:
                    t0 = time.perf_counter()
                    H.login(c, name, "wrong password!")
                    best = min(best, time.perf_counter() - t0)
            return best
        e["app"].state.lockout = auth.Lockout()
        known, unknown, odd = timed("carol", 7), timed("zed-unknown", 8), timed("\u00e7arol", 9)
        print(f"login time known {known*1000:.0f} ms, unknown {unknown*1000:.0f} ms, non-ASCII {odd*1000:.0f} ms")
        assert unknown > 0.5 * known and odd > 0.5 * known


def test_spec_says_about_20_guesses_a_day_per_username(tmp_path: Path) -> None:
    """Spec 09 section 1: 'That leaves about 20 guesses a day per username.' An attacker
    who stops at four wrong passwords per 15 minutes is never locked."""
    with H.env(tmp_path) as e:
        clock = _fake_clock(e["app"])
        start = clock[0]
        guesses = locked = 0
        i = 0
        while clock[0] - start < 24 * 3600:
            # a new address each time, so only the username counter is at work
            with _client(e["app"], **{"X-Real-IP": f"10.{i // 65536 % 256}.{i // 256 % 256}.{i % 256}"}) as c:
                r = H.login(c, "bob", "wrong password!")
            i += 1
            if r.status_code == 429:
                locked += 1
            else:
                assert r.status_code == 401
                guesses += 1
            if guesses % 4 == 0:
                clock[0] += 900.5  # wait out the 15-minute window after every 4th guess
        print(f"guesses against 'bob' in 24 h: {guesses}; 429 answers: {locked}; login_lockout events: {_events(e['db'])}")
        assert guesses <= 30, f"{guesses} guesses in a day, no lockout, no alert"


def test_one_address_many_usernames(tmp_path: Path) -> None:
    with H.env(tmp_path) as e, _client(e["app"], **{"X-Real-IP": "203.0.113.50"}) as c:
        _fake_clock(e["app"])
        codes = [H.login(c, f"user{i}", "wrong password!").status_code for i in range(6)]
        assert codes == [401, 401, 401, 401, 429, 429]


def test_forged_x_real_ip_reaches_the_app_only_past_caddy(tmp_path: Path) -> None:
    """The app believes X-Real-IP (spec: Caddy sets it). Shown here: a caller that can
    set the header itself moves the address lock at will; and an address value of
    'user:<name>' is the username's own lock key."""
    with H.env(tmp_path) as e:
        _fake_clock(e["app"])
        for i in range(5):
            with _client(e["app"], **{"X-Real-IP": "user:bob"}) as c:
                H.login(c, f"nobody{i}", "wrong password!")
        with _client(e["app"], **{"X-Real-IP": "192.0.2.200"}) as c:
            r = H.login(c, "bob", H.BOB_PW)
        print("bob with the right password after 5 failures 'from address user:bob' ->", r.status_code)
