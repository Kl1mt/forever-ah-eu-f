"""h1 review: sessions, cookie flags, forced password change. Each test states what the
spec (09 section 1) says; a failure is a finding, a pass is 'checked and right'.
Run: cd wt/backend && PYTHONPATH=<repro> uv run pytest <repro>/test_sessions.py -q -p no:cacheprovider"""
from __future__ import annotations

from pathlib import Path

import h1common as H
from fastapi.testclient import TestClient

from fah.api import auth


def _client(app):  # a new browser
    return TestClient(app, base_url=H.BASE, headers=H.CSRF, raise_server_exceptions=False)


def test_cookie_flags_and_lifetime(tmp_path: Path) -> None:
    with H.env(tmp_path) as e, _client(e["app"]) as c:
        r = H.login(c, "bob", H.BOB_PW)
        sc = r.headers["set-cookie"]
        low = sc.lower()
        assert sc.startswith("fah_session=")
        assert "httponly" in low and "secure" in low and "samesite=lax" in low
        assert "max-age=2592000" in low and "path=/" in low
        assert "domain=" not in low
        # the body never carries the hash
        assert "argon2" not in r.text and "password_hash" not in r.text


def test_two_logins_give_two_cookies_and_no_hash_in_cookie(tmp_path: Path) -> None:
    with H.env(tmp_path) as e, _client(e["app"]) as c1, _client(e["app"]) as c2:
        H.login(c1, "bob", H.BOB_PW)
        H.login(c2, "bob", H.BOB_PW)
        v1, v2 = c1.cookies.get(auth.COOKIE_NAME), c2.cookies.get(auth.COOKIE_NAME)
        assert v1 != v2
        row = e["db"].execute("SELECT password_hash FROM app_user WHERE username='bob'").fetchone()
        assert row[0] not in v1 and "argon2" not in v1


def test_logout_does_not_end_the_cookie_value(tmp_path: Path) -> None:
    """Observation (the spec says nothing is stored server side): the cookie value keeps
    working after logout until its 30 days are over."""
    with H.env(tmp_path) as e, _client(e["app"]) as c:
        H.login(c, "bob", H.BOB_PW)
        value = c.cookies.get(auth.COOKIE_NAME)
        r = c.post("/api/logout")
        assert r.status_code == 200 and "max-age=0" in r.headers["set-cookie"].lower()
        c.cookies.clear()
        assert c.get("/api/session").status_code == 401
        c.cookies.set(auth.COOKIE_NAME, value)
        replay = c.get("/api/settings").status_code
        print("replayed cookie after logout ->", replay)
        assert replay == 200  # documents the behaviour; not what a user expects of "log out"


def test_password_change_reset_disable_end_sessions(tmp_path: Path) -> None:
    with H.env(tmp_path) as e, _client(e["app"]) as other:
        bob, admin = e["bob"], e["admin"]
        H.login(other, "bob", H.BOB_PW)
        assert other.get("/api/session").status_code == 200
        # own change: the other session ends, this one continues with a new cookie
        old = bob.cookies.get(auth.COOKIE_NAME)
        r = bob.post("/api/password", json={"current": H.BOB_PW, "new": "a new long password"})
        assert r.status_code == 200
        assert bob.cookies.get(auth.COOKIE_NAME) != old
        assert bob.get("/api/session").status_code == 200
        assert other.get("/api/session").status_code == 401
        # admin reset: every session of bob ends, and bob is flagged
        uid = bob.get("/api/session").json()["user"]["user_id"]
        r = admin.patch(f"/api/admin/users/{uid}", json={"password": "given by the admin"})
        assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True
        assert bob.get("/api/session").status_code == 401
        assert H.login(bob, "bob", "given by the admin").json()["user"]["must_change_password"]
        assert bob.get("/api/settings").status_code == 403
        assert bob.post("/api/password", json={"current": "given by the admin", "new": "given by the admin"}).status_code == 422
        assert bob.post("/api/password", json={"current": "given by the admin", "new": "short"}).status_code == 422
        assert bob.get("/api/settings").status_code == 403  # still flagged
        assert bob.post("/api/password", json={"current": "given by the admin", "new": "mine now, long one"}).status_code == 200
        assert bob.get("/api/settings").status_code == 200
        # disable: 401 on the next request; login says disabled only with the right password
        keep = bob.cookies.get(auth.COOKIE_NAME)
        assert admin.patch(f"/api/admin/users/{uid}", json={"disabled": True}).status_code == 200
        assert bob.get("/api/session").status_code == 401
        assert H.login(other, "bob", "wrong wrong wrong").status_code == 401
        assert H.login(other, "bob", "mine now, long one").status_code == 403
        # enable again: the old cookie works again (observation)
        assert admin.patch(f"/api/admin/users/{uid}", json={"disabled": False}).status_code == 200
        bob.cookies.set(auth.COOKIE_NAME, keep)
        print("old cookie after disable+enable ->", bob.get("/api/session").status_code)


def test_tampered_and_foreign_cookies(tmp_path: Path) -> None:
    with H.env(tmp_path) as e, _client(e["app"]) as c:
        H.login(c, "bob", H.BOB_PW)
        value = c.cookies.get(auth.COOKIE_NAME)
        payload, ts, sig = value.rsplit(".", 2)
        uid, fp, rnd = payload.split(":")
        forged = f"1:{fp}:{rnd}.{ts}.{sig}"  # bob claims to be user 1
        c.cookies.clear()
        c.cookies.set(auth.COOKIE_NAME, forged)
        assert c.get("/api/session").status_code == 401
        # a cookie signed with another secret
        other = auth.SessionCodec("t" * 48)
        row = e["db"].execute("SELECT password_hash FROM app_user WHERE user_id=1").fetchone()
        c.cookies.clear()
        c.cookies.set(auth.COOKIE_NAME, other.issue(1, row[0]))
        assert c.get("/api/session").status_code == 401


def test_admin_own_password_patch(tmp_path: Path) -> None:
    """Observation: an admin who sets their own password through the admin route needs no
    current password and is logged out by it (no new cookie)."""
    with H.env(tmp_path) as e:
        admin = e["admin"]
        r = admin.patch("/api/admin/users/1", json={"password": "another admin password"})
        print("own patch ->", r.status_code, "set-cookie" in r.headers, "then session ->",
              admin.get("/api/session").status_code)
        assert r.status_code == 200
