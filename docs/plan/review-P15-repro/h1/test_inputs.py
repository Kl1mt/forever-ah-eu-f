"""h1 review: hostile values on settings, admin, feedback, login and password bodies.
The spec (09 section 1) promises 4xx `{"error": ...}`; a 500 is a finding.
Run: cd wt/backend && PYTHONPATH=<repro> uv run pytest <repro>/test_inputs.py -q -p no:cacheprovider -s"""
from __future__ import annotations

from pathlib import Path

import h1common as H
import pytest

LEAK = ("Traceback", 'File "', "psycopg", "SELECT ", "INSERT ", "/src/fah", "site-packages")


def _show(label, r):
    text = r.text.replace("\n", " ")[:90]
    print(f"{r.status_code} {label}: {text}")
    assert not any(x in r.text for x in LEAK), (label, r.text)
    return r.status_code


def _char(name="A", **kw):
    return {"characters": [{"name": name, "house_id": 111, "professions": [], **kw}]}


SETTINGS_CASES = {
    "budget -1": {"budget": -1},
    "budget 1.5": {"budget": 1.5},
    "budget '100'": {"budget": "100"},
    "budget true": {"budget": True},
    "budget 10^15+1": {"budget": 10**15 + 1},
    "home_house 999": {"home_house": 999},
    "home_house '111'": {"home_house": "111"},
    "risk_profile list": {"risk_profile": []},
    "time_zone path": {"time_zone": "../../etc/passwd"},
    "time_zone newline": {"time_zone": "Europe/Berlin\n"},
    "unknown key": {"is_admin": True},
    "character name NUL": _char("a\x00b"),
    "character profession id 2^40": _char(professions=[{"id": 2**40, "skill": 1}]),
    "character name lone surrogate": _char("a\ud800b"),
    "view name NUL": {"views": {"market": [{"name": "a\x00b", "query": "", "hidden": []}], "flips": []}},
    "view query NUL": {"views": {"market": [{"name": "v", "query": "q=\x00", "hidden": []}], "flips": []}},
}


def test_settings_values(tmp_path: Path) -> None:
    with H.env(tmp_path) as e:
        bob = e["bob"]
        codes = {}
        for label, body in SETTINGS_CASES.items():
            import json
            r = bob.put("/api/settings", content=json.dumps(body), headers={"content-type": "application/json"})
            codes[label] = _show(label, r)
        assert bob.put("/api/settings", json={"budget": 10**15}).status_code == 200
        assert bob.put("/api/settings", json={"time_zone": "UTC"}).status_code == 200
        for raw in ("[]", '"x"', "null", "5", "{", "NaN", '{"budget": 1e400}'):
            codes["raw " + raw] = _show("raw " + raw, bob.put("/api/settings", content=raw))
        codes["nested 5000 deep"] = _show("nested 5000 deep", bob.put("/api/settings", content="[" * 5000))
        bad = {k: v for k, v in codes.items() if v >= 500}
        assert not bad, bad


def test_login_body_nested(tmp_path: Path) -> None:
    """No session needed; 12 KB passes Caddy's 16 KB limit for /api/login."""
    with H.env(tmp_path) as e:
        codes = {}
        for label, raw in (("nested 12000 deep", "[" * 12000), ("not utf-8", b"\xff\xfe{"), ("huge int", '{"username": ' + "9" * 9000 + "}")):
            codes[label] = _show("login " + label, e["anon"].post("/api/login", content=raw))
        bad = {k: v for k, v in codes.items() if v >= 500}
        assert not bad, bad


def test_admin_user_inputs(tmp_path: Path) -> None:
    with H.env(tmp_path) as e:
        admin = e["admin"]
        pw = "a long password!"
        want = {
            "newline after the name": ({"username": "eve\n", "password": pw}, 422),
            "same name, other case": ({"username": "BOB", "password": pw}, 409),
            "33 characters": ({"username": "a" * 33, "password": pw}, 422),
            "empty": ({"username": "", "password": pw}, 422),
            "space inside": ({"username": "a b", "password": pw}, 422),
            "number": ({"username": 5, "password": pw}, 422),
            "non-ASCII": ({"username": "b\u00f6b", "password": pw}, 422),
            "password 11": ({"username": "eve1", "password": "a" * 11}, 422),
            "password number": ({"username": "eve2", "password": 123456789012}, 422),
            "password 1025 bytes": ({"username": "eve3", "password": "a" * 1025}, 422),
            "is_admin text": ({"username": "eve4", "password": pw, "is_admin": "yes"}, 422),
            "good": ({"username": "eve5", "password": pw}, 201),
        }
        got = {}
        for label, (body, _) in want.items():
            r = admin.post("/api/admin/users", json=body)
            got[label] = _show("create " + label, r)
            assert "argon2" not in r.text and "password_hash" not in r.text
        for label, (url, body) in {
            "reset short": ("/api/admin/users/2", {"password": "short"}),
            "huge id": ("/api/admin/users/99999999999999999999999", {"disabled": True}),
            "list body": ("/api/admin/users/2", []),
            "unknown key": ("/api/admin/users/2", {"username": "x"}),
            "feedback huge id": ("/api/admin/feedback/99999999999999999999999", {"resolved": True}),
        }.items():
            got["patch " + label] = _show("patch " + label, admin.patch(url, json=body))
        listing = admin.get("/api/admin/users").text + admin.get("/api/admin/users/2").text
        assert "argon2" not in listing and "password_hash" not in listing
        wrong = {k: (got[k], w) for k, (_, w) in want.items() if got[k] != w}
        assert not wrong and not [k for k, v in got.items() if v >= 500], (wrong, got)


def test_feedback_inputs(tmp_path: Path) -> None:
    with H.env(tmp_path) as e:
        bob, admin = e["bob"], e["admin"]
        codes = {}
        for label, body in {
            "4001 characters": {"body": "x" * 4001},
            "NUL in the text": {"body": "it broke\x00 here"},
            "script text, outside link": {"body": "<img src=x onerror=alert(1)> @everyone", "page": "//evil.example/x"},
            "javascript link": {"body": "x", "page": "javascript:alert(1)"},
            "backslash link": {"body": "x", "page": "/\\evil.example"},
        }.items():
            codes[label] = _show("feedback " + label, bob.post("/api/feedback", json=body))
        items = admin.get("/api/admin/feedback").json()["items"]
        print("stored pages:", [i["page"] for i in items])
        assert all(i["page"] == "" for i in items)
        ev = e["db"].execute("SELECT payload->>'text' FROM alert_event WHERE kind='feedback'").fetchall()
        print("event text:", ev[0][0])
        assert all("alert(1)" not in t[0] and "@everyone" not in t[0] for t in ev)
        assert not [k for k, v in codes.items() if v >= 500], codes


def test_current_password_can_be_guessed_without_limit(tmp_path: Path) -> None:
    """POST /api/password checks `current` but never counts failures: with a session
    (a stolen cookie, an unlocked laptop) 60 guesses a minute, no lock, no alert."""
    with H.env(tmp_path) as e:
        bob = e["bob"]
        codes = [bob.post("/api/password", json={"current": f"guess number {i:04d}", "new": "whatever long one"}).status_code for i in range(40)]
        events = e["db"].execute("SELECT count(*) FROM alert_event").fetchone()[0]
        print("40 wrong current passwords ->", sorted(set(codes)), "events:", events)
        assert 429 in codes, "40 wrong guesses of the current password, none refused"
