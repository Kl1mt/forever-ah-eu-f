"""P12: help values (every placeholder of the help articles is served, from the code) and
problem reports."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah.analytics import stats
from fah.api import auth, help
from fah.db import users
from fah.strategy import planner
from fah.strategy.settings import PROFILES
from tests.test_onboarding import BOB_PW, _client, app_db  # noqa: F401 (fixture)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"
HELP_DIR = FRONTEND / "help"
PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")
APP = "app_"  # the web app's own values (`APP_VALUES` in frontend/src/lib/help.ts)
HOUSE_KEYS = re.compile(r"^(cut|deposit_mult|house)_\d+$")


def test_words() -> None:
    assert help.pct(0.25) == "25%"
    assert help.pct(0.005) == "0.5%"
    assert help.num(7.0) == "7"
    assert help.num(0.8) == "0.8"
    assert help.gold_words(10_000) == "1 gold"
    assert help.gold_words(2_000) == "20 silver"
    assert help.gold_words(1_000_000) == "100 gold"
    assert help.gold_words(15_001) == "1 gold 50 silver 1 copper"
    assert help.gold_words(0) == "0 copper"
    assert help.tier_list(("A",)) == "A"
    assert help.tier_list(("A", "B")) == "A and B"
    assert help.tier_list(("A", "B", "C")) == "A to C"


def test_values_are_the_code_constants() -> None:
    v = help.code_values()
    t = stats.TierThresholds()
    assert v["tier_a_gold"] == f"{int(t.a_gold) // 10_000} gold"
    assert v["tier_a_sold"] == f"{t.a_sold:g}"
    assert v["history_full_days"] == str(planner.HISTORY_FULL_DAYS)
    assert v["roi_balanced"] == f"{PROFILES['balanced']['min_roi'] * 100:g}%"
    assert v["tiers_conservative"] == "A"
    assert v["tier_factor_b"] == "0.8"
    assert all(isinstance(x, str) and x for x in v.values())
    hv = help.house_values([(111, "Alliance", 500, 1), (117, "Blackwater", 1500, 5)])
    assert hv == {
        "cut_111": "5%",
        "deposit_mult_111": "1",
        "house_111": "Alliance",
        "cut_117": "15%",
        "deposit_mult_117": "5",
        "house_117": "Blackwater",
    }


def _articles() -> list[Path]:
    return sorted(HELP_DIR.glob("*.md"))


def test_every_placeholder_is_served() -> None:
    """A help article may only name values this API serves (house keys: see below)."""
    served = set(help.code_values())
    missing = []
    for f in _articles():
        for key in PLACEHOLDER.findall(f.read_text("utf8")):
            if key not in served and not HOUSE_KEYS.match(key) and not key.startswith(APP):
                missing.append(f"{f.name}: {key}")
    assert missing == []


def test_frontend_tier_and_regime_words_match_the_code() -> None:
    """`TIER_HELP` and `REGIME_HELP` in the web app type their numbers; they must be the
    code's (stats.TierThresholds, stats.REGIME_BAND)."""
    src = (FRONTEND / "lib" / "analytics.ts").read_text("utf8")
    t = stats.TierThresholds()
    v = help.code_values()
    assert f"at least {v['tier_a_gold']} and {v['tier_a_sold']} units sold a day" in src
    assert f"at least {v['tier_b_gold']} and {v['tier_b_sold']} units sold a day" in src
    assert t.c_sold == 1 and "at least one unit sold a day" in src
    band = f"{stats.REGIME_BAND * 100:g}%"
    assert f"below -{band} a day" in src and f"above +{band} a day" in src


# ---------------------------------------------------------------- endpoints


@pytest.mark.db
def test_help_values_endpoint(app_db: tuple[Any, psycopg.Connection]) -> None:  # noqa: F811
    app, db = app_db
    users.create_user(db, "bob", auth.hash_password(BOB_PW), must_change_password=False)
    with _client(app, "bob", BOB_PW) as b:
        v = b.get("/api/help/values").json()["values"]
    assert v["cut_111"] == "5%" and v["cut_117"] == "15%" and v["deposit_mult_117"] == "5"
    assert v["house_114"] == "Horde"
    for f in _articles():
        for key in PLACEHOLDER.findall(f.read_text("utf8")):
            assert key in v or key.startswith(APP), f"{f.name}: {key}"


@pytest.mark.db
def test_feedback_reaches_admins(app_db: tuple[Any, psycopg.Connection]) -> None:  # noqa: F811
    from tests.test_api import PASSWORD

    app, db = app_db
    users.create_user(db, "bob", auth.hash_password(BOB_PW), must_change_password=False)
    with _client(app, "bob", BOB_PW) as b:
        assert b.post("/api/feedback", json={"body": "  "}).status_code == 422
        assert b.post("/api/feedback", json={"body": "x", "who": 1}).status_code == 422
        assert b.post("/api/feedback", json={"body": "x" * 4001}).status_code == 422
        r = b.post("/api/feedback", json={"body": " The chart is empty ", "page": "/item/1"})
        assert r.status_code == 201, r.text
        assert b.get("/api/admin/feedback").status_code == 403
        for _ in range(help.FEEDBACK_PER_HOUR - 1):
            # P13: a page that is not a path of this site is not kept (no outside link)
            again = {"body": "again", "page": "//evil.example/login"}
            assert b.post("/api/feedback", json=again).status_code == 201
        r = b.post("/api/feedback", json={"body": "one too many"})
        assert r.status_code == 429 and r.headers["Retry-After"] == "3600"
    # one built-in event per report: admins only, its text never in it
    events = db.execute(
        "SELECT user_id, payload->>'text' FROM alert_event WHERE kind = 'feedback'"
    ).fetchall()
    assert len(events) == help.FEEDBACK_PER_HOUR
    assert all(u is None and "chart" not in t for u, t in events)
    admin_row = db.execute("SELECT username FROM app_user WHERE is_admin").fetchone()
    assert admin_row is not None
    admin_name = admin_row[0]
    with _client(app, admin_name, PASSWORD) as a:
        out = a.get("/api/admin/feedback").json()
        assert out["open"] == help.FEEDBACK_PER_HOUR
        assert {i["page"] for i in out["items"]} == {"", "/item/1"}
        first = out["items"][-1]
        assert first["body"] == "The chart is empty" and first["page"] == "/item/1"
        assert first["username"] == "bob" and first["resolved"] is False
        fid = first["feedback_id"]
        assert a.patch(f"/api/admin/feedback/{fid}", json={"resolved": 1}).status_code == 422
        assert a.patch(f"/api/admin/feedback/{fid}", json={"resolved": True}).status_code == 200
        assert a.patch("/api/admin/feedback/999999", json={"resolved": True}).status_code == 404
        assert a.get("/api/admin/feedback?resolved=false").json()["open"] == 4
        assert len(a.get("/api/admin/feedback?resolved=true").json()["items"]) == 1
