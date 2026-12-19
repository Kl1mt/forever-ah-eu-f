"""P15 session 3, area G2 (alerts): reproductions. Each test asserts what the spec says
and FAILS on the code as it is (commit 0630346). Run from a worktree's `backend/`:

    cp <this file> tests/test_g2_alerts.py
    DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_rev_g2 \
        uv run pytest tests/test_g2_alerts.py -q
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.alerts import channels as ch
from fah.alerts import engine
from fah.alerts import rules as r
from fah.api import alerts as alerts_api
from fah.config import Settings
from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]
NOW = datetime(2026, 12, 16, 20, 5, tzinfo=UTC)
HOUSES = (111, 114, 117)


def _send(c: TestClient, method: str, url: str, body: Any, status: int) -> Any:
    resp = c.request(method, url, json=body)
    assert resp.status_code == status, resp.text
    return resp.json() if resp.content else None


def _get(c: TestClient, url: str) -> Any:
    resp = c.get(url)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ------------------------------------------------------------------ G2-1


@pytest.mark.db
def test_a_rule_turned_off_while_holding_rearms(two: Two) -> None:  # noqa: F811
    """Spec 09 section 4: "A rule fires once, then again only after its condition has
    been false at least once." The condition is false while the rule is off; turned on
    again with the condition true, the rule must fire."""
    a, _, db = two
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    rule = _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "price_below", "params": {"house_id": 111, "sku_id": 1, "price": 2000}},
        201,
    )
    rid = rule["rule_id"]
    assert engine.run_user_rules(db, HOUSES, NOW, webhook=False)["fired"] == 1
    _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": False}, 200)
    # the price recovers for a day while the rule is off: the condition is false
    db.execute("UPDATE sku_latest SET min_price = 2500 WHERE sku_id = 1")
    for h in range(1, 25):
        engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=h), webhook=False)
    # the price drops under the level again; the user turns the rule back on
    db.execute("UPDATE sku_latest SET min_price = 1900 WHERE sku_id = 1")
    on = _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": True}, 200)
    out = engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=25), webhook=False)
    assert (on["active"], out["fired"]) == (0, 1), (on["active"], out)


# ------------------------------------------------------------------ G2-2


def _opp(key: str, sku: int = 1) -> r.Opp:
    return r.Opp(key, "dip", 3041, f"Thing {key}", 111, 111, sku, 5, 10_000, 15_000, 20_000, 0.9)


@pytest.mark.db
def test_the_digest_follows_the_second_stream_of_an_hour(  # noqa: F811
    two: Two, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D2-1 (b) for the digest: the two streams of a house carry the same snapshot time
    and may be processed in two poll cycles. The rules run again for the second stream;
    the digest must list the opportunity that only the second stream brought."""
    a, _, db = two
    _send(
        a,
        "PUT",
        "/api/settings",
        {"digest": True, "digest_min_profit": 0, "digest_min_confidence": 0},
        200,
    )
    _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "opportunity", "params": {"min_profit": 0, "min_confidence": 0}},
        201,
    )
    db.execute("UPDATE app_user SET last_seen_at = now() WHERE username = 'admin'")
    db.execute("DELETE FROM snapshot")
    ts = datetime(2026, 12, 16, 20, 3, tzinfo=UTC)
    insert = (
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, %s, %s, %s)"
    )
    opps: list[r.Opp] = [_opp("A")]
    monkeypatch.setattr(engine, "load_opportunities", lambda conn, uid: tuple(opps))
    settings = Settings(houses=HOUSES)
    # poll cycle 1: only the auctions stream of 20:03 is processed
    db.execute(insert, ("auctions", ts, ts))
    engine.after_snapshot(db, settings, ts + timedelta(minutes=1))
    # poll cycle 2: the commodities stream of the same hour; it brings opportunity B
    db.execute(insert, ("commodities", ts, ts + timedelta(minutes=4)))
    opps.append(_opp("B", sku=2))
    out = engine.after_snapshot(db, settings, ts + timedelta(minutes=5))
    assert out["fired"] == 1  # the opportunity rule did see B (finding D2-1 is fixed)
    listed = [
        x["name"]
        for (items,) in db.execute(
            "SELECT payload->'items' FROM alert_event WHERE kind = 'digest' ORDER BY event_id"
        )
        for x in items
    ]
    assert listed == ["Thing A", "Thing B"], listed


# ------------------------------------------------------------------ G2-3


class _SecondMessageFails:
    """Discord takes the first message of a run and refuses the second (an outage or a
    rate limit that begins between two messages)."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.calls = 0

    def send(self, text: str) -> bool:
        self.calls += 1
        if self.calls == 2:
            return False
        self.sent.append(text)
        return True


@pytest.mark.db
def test_a_batch_cut_in_two_messages_is_not_sent_twice(two: Two) -> None:  # noqa: F811
    """Spec 09: "A failed event is retried by the next run". An event that Discord
    accepted must not be posted again because another message of the batch failed."""
    _, _, db = two
    for i in range(12):  # 12 waiting events of about 230 characters: two messages
        engine.add_event(db, 1, "opportunity", r.opp_payload(_opp(f"K{i:02d}", sku=1)), discord=True)
    s = Settings(app_url="https://fah.example.ts.net")
    flaky = _SecondMessageFails()
    engine.deliver_pending(db, flaky, s)  # message 1 arrives, message 2 does not
    engine.deliver_pending(db, flaky, s)  # the next run (five minutes later)
    text = "\n".join(flaky.sent)
    posted = {f"K{i:02d}": text.count(f"Thing K{i:02d}") for i in range(12)}
    assert all(n == 1 for n in posted.values()), posted


# ------------------------------------------------------------------ G2-4


@pytest.mark.db
def test_a_digest_of_ten_opportunities_is_sent_whole(two: Two) -> None:  # noqa: F811
    """Spec 09: a digest lists "at most ten opportunities"; more than 2,000 characters
    are "split", not cut."""
    _, _, db = two
    names = [
        "Hyper Deluxe Sniper Rifle Mk XVII",
        "Teebu's Blazing Longsword",
        "Spiritcaller Leggings of the Eagle",
        "Gleaming Claymore of the Bear",
        "Greater Mystic Essence",
        "Essence of Undeath",
        "Large Brilliant Shard",
        "Thick Spider's Silk",
        "Elixir of the Mongoose",
        "Flask of Supreme Power",
    ]
    items = [
        r.opp_payload(
            r.Opp(f"route:111:117:{i}:", "route", 3000 + i, n, 111, 117, 20000 + i, 20,
                  1_234_567, 2_345_678, 12_345_678, 0.85)
        )
        for i, n in enumerate(names)
    ]
    engine.add_event(db, 1, "digest", {"items": items, "keys": [], "n": 14}, subject="s",
                     discord=True)
    fake = ch.FakeChannel()
    engine.deliver_pending(db, fake, Settings(app_url="https://fah.example.ts.net"))
    text = "\n".join(fake.sent)
    missing = [n for n in names if ch.escape(n) not in text]
    assert not missing and "and 4 more" in text, (missing, [len(m) for m in fake.sent], text[-160:])


# ------------------------------------------------------------------ G2-5


@pytest.mark.db
def test_a_briefing_from_old_snapshots_says_so(two: Two) -> None:  # noqa: F811
    """Specs 07 section 7 and 09 section 2: a plan whose house data is 75 minutes old or
    older is shown as stale. The briefing is the same plan, sent by the api timer also
    while the worker is stopped."""
    a, _, db = two
    _send(a, "PUT", "/api/settings", {"budget": 10_000_000}, 200)
    db.execute("UPDATE app_user SET last_seen_at = now() WHERE username = 'admin'")
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    db.execute("UPDATE snapshot SET ts = ts - interval '2 days'")  # nothing new for 2 days
    _send(a, "PUT", "/api/settings", {"time_zone": "UTC", "briefing_times": [now.strftime("%H:%M")]}, 200)
    plan = _get(a, "/api/plan") if a.get("/api/plan").status_code == 200 else None
    assert engine.run_briefings(db, HOUSES, now + timedelta(minutes=1), webhook=True) == 1
    (text,) = db.execute("SELECT payload->>'text' FROM alert_event WHERE kind = 'briefing'").fetchone()  # type: ignore[misc]
    assert "__Buy__" in text or "__Sell__" in text, text  # the test needs advice in it
    assert plan is None or any(x["stale"] for x in plan["snapshots"])
    assert "stale" in text.lower() or "old" in text.lower(), text


# ------------------------------------------------------------------ G2-6


def test_plain_text_keeps_underscores_and_stars_of_the_payload() -> None:
    """The in-app list shows the event text without markdown (`plain`). Text that is not
    markdown (an error message, an account name) must come through unchanged."""
    err = "TypeError: Foo.__init__() got an unexpected keyword argument 'a'"
    ev = ch.Event(1, "job_failed", {"job": "stats", "error": err})
    assert err in alerts_api.plain(ch.line(ev, "", {}))


def test_a_user_name_is_escaped_in_every_discord_text() -> None:
    """`[username]` is escaped; the same name inside the test message and the lockout
    line is not (`__x__` underlines, `_x_` is italic in Discord)."""
    name = "__bob__"  # allowed by users.USERNAME_RE
    text = f"Test message from Forever AH Trader, sent by {name}."  # api/alerts.py:227
    line = ch.line(ch.Event(1, "test", {"text": text}, name), "", {})
    assert line.count(ch.escape(name)) == 2, line
