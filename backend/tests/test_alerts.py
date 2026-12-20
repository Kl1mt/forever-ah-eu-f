"""Alerts with a database and over HTTP (P11 tasks 1 to 6): evaluation, built-in rules on
the api timer, channels, briefing, digest, endpoints. No test sends to a real webhook."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from fah.alerts import channels as ch
from fah.alerts import engine, rules, timer
from fah.api import alerts as alerts_api
from fah.api import auth
from fah.api.app import create_app, make_pool
from fah.config import Secret, Settings
from tests import conftest
from tests.test_api import _settings
from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]
URL = "https://discord.com/api/webhooks/123/very-secret-token"
NOW = datetime(2026, 12, 16, 20, 5, tzinfo=UTC)


def _all(channel: ch.Channel) -> ch.Channels:
    """Every destination of the tests (the admins, admin, bob) on one test channel."""
    return ch.Channels(channel, {"admin": channel, "bob": channel})


EVERYONE = _all(ch.FakeChannel())  # every account has a Discord channel
NOBODY = ch.Channels()  # no Discord channel is set up

# ---------------------------------------------------------------- channels (no database)


def _ev(i: int, kind: str = "price_below", **p: Any) -> ch.Event:
    base = {
        "house_id": 111,
        "sku_id": 7,
        "item_id": 3041,
        "name": "Thing",
        "price": 12_345,
        "level": 15_000,
        "field": "min",
    }
    return ch.Event(i, kind, {**base, **p}, "bob")


def test_gold() -> None:
    assert ch.gold(0) == "0c"
    assert ch.gold(12_345) == "1g 23s 45c"
    assert ch.gold(10_000) == "1g"
    assert ch.gold(12_340_005) == "1,234g 5c"
    assert ch.gold(-150) == "-1s 50c"
    assert ch.gold(None) == "?"


def test_message_has_item_house_prices_limit_and_link() -> None:
    (msg,) = ch.messages([_ev(1)], "https://fah.example.ts.net", {111: "Alliance"})
    assert msg == (
        "[bob] [**Thing**](<https://fah.example.ts.net/item/7?house=111>) on Alliance:"
        " lowest price 1g 23s 45c, at or below your level 1g 50s."
        " Limit: buy at or below 1g 50s"
    )
    opp = ch.Event(
        2,
        "opportunity",
        {
            "house_id": 111,
            "sku_id": 7,
            "item_id": 1,
            "name": "A*b",
            "strategy": "route",
            "sell_house": 114,
            "qty": 4,
            "limit": 900,
            "sell_price": 1500,
            "cons_profit": 20_000,
            "confidence": 0.7,
        },
    )
    text = ch.line(opp, "", {111: "Alliance", 114: "Horde"})
    assert text == (
        "New route: **A\\*b** on Alliance: buy up to 4 at or below 9s, list at 15s, sell on"
        " Horde; profit 2g (conservative), confidence 0.7"
    )


def test_more_than_five_events_are_batched() -> None:
    assert len(ch.messages([_ev(i) for i in range(5)], "", {})) == 5
    batch = ch.messages([_ev(i) for i in range(6)], "", {})
    assert len(batch) == 1 and batch[0].startswith("**6 alerts**\n- [bob]")
    many = ch.messages([_ev(i, name="x" * 300) for i in range(40)], "", {})
    assert len(many) > 1 and all(len(m) <= ch.MAX_CHARS for m in many)


def _discord(responses: list[Any]) -> tuple[ch.DiscordChannel, list[Any], list[float]]:
    calls: list[Any] = []
    sleeps: list[float] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        assert isinstance(r, httpx.Response)
        return r

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return ch.DiscordChannel(Secret(URL), client, sleeps.append), calls, sleeps


def test_discord_retries_and_never_logs_the_url(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="httpx")  # `cli.main` in another test quiets it
    d, calls, sleeps = _discord(
        [httpx.Response(500), httpx.ConnectError("boom"), httpx.Response(204)]
    )
    assert d.send("hi") is True
    assert len(calls) == 3 and sleeps == [1.0, 2.0]
    assert calls[0].url == URL
    import orjson

    body = orjson.loads(calls[0].content)
    assert body["content"] == "hi" and body["allowed_mentions"] == {"parse": []}
    d, calls, sleeps = _discord(
        [httpx.Response(429, json={"retry_after": 0.5}), httpx.Response(200)]
    )
    assert d.send("x") and sleeps == [0.5]
    d, calls, _ = _discord([httpx.Response(404)])
    assert d.send("x") is False and len(calls) == 1  # a deleted webhook: no retries
    d, calls, _ = _discord([httpx.Response(502)] * 3)
    assert d.send("x") is False and len(calls) == 3
    assert "very-secret-token" not in caplog.text
    assert "/api/webhooks/[redacted]" in caplog.text  # httpx's own request log line
    hooks = Settings(
        discord_admin_webhook_url=Secret(URL), discord_user_webhooks={"bob": Secret(URL)}
    )
    assert "very-secret-token" not in repr(hooks)


def test_due_briefing_and_text() -> None:
    tz = "Europe/Berlin"  # 18:00 Berlin = 17:00 UTC in December
    assert engine.due_briefing(datetime(2026, 12, 16, 16, 59, tzinfo=UTC), ["18:00"], tz) is None
    at = engine.due_briefing(datetime(2026, 12, 16, 17, 3, tzinfo=UTC), ["18:00"], tz)
    assert at is not None and at.astimezone(UTC) == datetime(2026, 12, 16, 17, 0, tzinfo=UTC)
    assert engine.due_briefing(datetime(2026, 12, 16, 19, 1, tzinfo=UTC), ["18:00"], tz) is None
    late = engine.due_briefing(datetime(2026, 12, 16, 23, 30, tzinfo=UTC), ["00:15", "18:00"], tz)
    assert late is not None and late.hour == 0 and late.minute == 15
    text = engine.briefing_text(
        "bob",
        {
            "buys": [
                {"qty": 3, "name": "Wool", "item_id": 1, "max_buy_price": 120, "sell_price": 300}
            ]
            * 6,
            "crafts": [],
            "sells": [
                {"qty": 2, "name": "Hide", "item_id": 2, "advice": {"option": {"price": 5000}}}
            ],
        },
        15_000,
    )
    assert text.splitlines() == [
        "**Daily plan for bob**",
        "__Buy__",
        *["- 3 x Wool at or below 1s 20c, list at 3s"] * 5,
        "- and 1 more",
        "__Sell__",
        "- 2 x Hide: list at 50s",
        "Realized profit yesterday: 1g 50s",
    ]


# ---------------------------------------------------------------- database


def _snap(db: psycopg.Connection, ts: datetime, house: int = 111, kind: str = "auctions") -> None:
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT DO NOTHING",
        (house, kind, ts, ts),
    )


@pytest.fixture
def api(tmp_path: Path) -> Any:
    """An app on an empty, migrated database with the timer off, and its pool."""
    url = conftest.require_db_url()
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        from fah.db.migrate import migrate

        migrate(db)
        settings = _settings(tmp_path, url)
        pool: ConnectionPool = make_pool(settings, open_now=True)
        try:
            yield db, pool, settings
        finally:
            pool.close()


@pytest.mark.db
def test_stale_alert_from_the_api_timer_without_a_worker(api: Any) -> None:
    """P11 acceptance: 100 minutes without a snapshot raise `collector_stale` from the api
    process's own timer (the worker is not running in this test at all)."""
    db, pool, settings = api
    settings = Settings(**{**settings.__dict__, "houses": (111,)})
    for kind in ("auctions", "commodities"):
        _snap(db, NOW - timedelta(minutes=5), kind=kind)
    fake = ch.FakeChannel()
    sent: list[str] = []
    for minute in range(0, 200, 5):  # the timer: every five minutes
        out = timer.tick(pool, settings, NOW + timedelta(minutes=minute), _all(fake))
        if out["fired"]:
            sent.append(f"{minute}")
    # newest snapshot NOW-5: stale from NOW+95; both streams fire once, in one tick
    assert sent == ["95"]
    assert len(fake.sent) == 2 and all("Collector stale" in m for m in fake.sent)
    rows = db.execute(
        "SELECT kind, subject, delivered, user_id FROM alert_event ORDER BY subject"
    ).fetchall()
    assert rows == [
        ("collector_stale", "111:auctions", True, None),
        ("collector_stale", "111:commodities", True, None),
    ]
    assert {a["kind"] for a in engine.active_builtin(db)} == {"collector_stale"}
    # the worker is back: the alert clears and re-arms
    _snap(db, NOW + timedelta(minutes=200))
    _snap(db, NOW + timedelta(minutes=200), kind="commodities")
    out = timer.tick(pool, settings, NOW + timedelta(minutes=201), _all(fake))
    assert out["fired"] == 0 and engine.active_builtin(db) == []


@pytest.mark.db
def test_the_api_starts_its_own_alert_timer(api: Any) -> None:
    _, pool, settings = api

    async def check() -> None:
        app = create_app(settings, pool=pool)
        async with app.router.lifespan_context(app):
            task = app.state.alert_timer
            assert isinstance(task, asyncio.Task) and not task.done()
            assert task.get_name() == "alert-timer"
        assert task.done()  # stopped with the api

    asyncio.run(check())
    off = create_app(Settings(**{**settings.__dict__, "alert_timer": False}), pool=pool)

    async def check_off() -> None:
        async with off.router.lifespan_context(off):
            assert off.state.alert_timer is None

    asyncio.run(check_off())


@pytest.mark.db
def test_other_builtins(api: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    db, pool, settings = api
    settings = Settings(**{**settings.__dict__, "houses": (111,)})
    for kind in ("auctions", "commodities"):
        _snap(db, NOW, kind=kind)
    db.execute(
        "INSERT INTO diagnostic (name, house_id, result) VALUES ('schema_drift', 111, %s)",
        (
            Jsonb(
                {
                    "kind": "auctions",
                    "ts": (NOW + timedelta(hours=1)).isoformat(),
                    "error": "row 3 lacks required key 'id'",
                }
            ),
        ),
    )
    for status in ("failed", "ok", "failed", "failed"):
        db.execute(
            "INSERT INTO job_run (job, status, error, finished_at) VALUES"
            " ('daily', %s, 'disk full', now())",
            (status,),
        )
    db.execute("INSERT INTO job_run (job, status) VALUES ('stats', 'failed'), ('stats', 'ok')")
    monkeypatch.setattr(engine, "disk_use", lambda _: {"used_pct": 85.2})
    fake = ch.FakeChannel()
    timer.tick(pool, settings, NOW + timedelta(minutes=10), _all(fake))
    kinds = sorted(k for (k,) in db.execute("SELECT kind FROM alert_event"))
    assert kinds == ["disk", "job_failed", "schema_drift"]
    assert any("Disk" in m and "85.2%" in m for m in fake.sent)
    # a later processed snapshot resolves the drift
    _snap(db, NOW + timedelta(hours=2))
    _snap(db, NOW + timedelta(hours=2), kind="commodities")
    timer.tick(pool, settings, NOW + timedelta(hours=2, minutes=5), _all(fake))
    assert sorted(a["kind"] for a in engine.active_builtin(db)) == ["disk", "job_failed"]


# ---------------------------------------------------------------- user rules, over HTTP


def _get(c: TestClient, url: str, status: int = 200) -> Any:
    r = c.get(url)
    assert r.status_code == status, r.text
    return r.json()


def _send(c: TestClient, method: str, url: str, body: Any, status: int) -> Any:
    r = c.request(method, url, json=body)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


@pytest.mark.db
def test_rule_endpoints_and_privacy(two: Two) -> None:  # noqa: F811
    a, b, _ = two
    body = {"kind": "price_below", "params": {"house_id": 111, "sku_id": 1, "price": 2000}}
    rule = _send(a, "POST", "/api/alerts", body, 201)
    assert rule["kind"] == "price_below" and rule["enabled"] and rule["active"] == 0
    assert rule["params"] == {"house_id": 111, "sku_id": 1, "price": 2000, "field": "min"}
    _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "price_below", "params": {"house_id": 111, "sku_id": 999_999, "price": 1}},
        422,
    )
    _send(a, "POST", "/api/alerts", {"kind": "disk", "params": {}}, 422)
    _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "z_below", "params": {"house_id": 111, "sku_id": 1, "z": "x"}},
        422,
    )
    rid = rule["rule_id"]
    got = _get(a, "/api/alerts")
    assert [x["rule_id"] for x in got["rules"]] == [rid]
    assert got["discord"] is False and got["builtin"][0]["kind"] == "collector_stale"
    bob = _get(b, "/api/alerts")
    assert bob["rules"] == [] and "builtin" not in bob
    _send(b, "PUT", f"/api/alerts/{rid}", {"enabled": False}, 404)
    _send(b, "DELETE", f"/api/alerts/{rid}", None, 404)
    off = _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": False}, 200)
    assert off["enabled"] is False
    _send(a, "PUT", f"/api/alerts/{rid}", {"kind": "price_above"}, 422)
    new = _send(
        a,
        "PUT",
        f"/api/alerts/{rid}",
        {"params": {"house_id": 111, "sku_id": 1, "price": 3000}},
        200,
    )
    assert new["params"]["price"] == 3000
    _send(a, "DELETE", f"/api/alerts/{rid}", None, 204)
    assert _get(a, "/api/alerts")["rules"] == []


@pytest.mark.db
def test_user_rules_fire_once_hold_in_quiet_hours_and_reach_discord(two: Two) -> None:  # noqa: F811
    a, b, db = two
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "price_below", "params": {"house_id": 111, "sku_id": 1, "price": 2000}},
        201,
    )
    _send(
        b,
        "POST",
        "/api/alerts",
        {
            "kind": "price_above",
            "params": {"house_id": 111, "sku_id": 1, "price": 1000, "field": "market"},
        },
        201,
    )
    # bob sleeps from 20:00 to 08:00 Berlin; NOW is 21:05 Berlin
    _send(
        b,
        "PUT",
        "/api/settings",
        {"quiet_hours": {"start": "20:00", "end": "08:00"}, "discord": False},
        200,
    )
    houses = (111, 114, 117)
    out = engine.run_user_rules(db, houses, NOW, channels=EVERYONE)
    assert out["fired"] == 1 and out["held"] == 1
    assert (
        engine.run_user_rules(db, houses, NOW + timedelta(hours=1), channels=EVERYONE)["fired"] == 0
    )
    morning = NOW + timedelta(hours=12)  # 09:05 Berlin: bob's rule fires now
    assert engine.run_user_rules(db, houses, morning, channels=EVERYONE)["fired"] == 1
    rows = db.execute(
        "SELECT u.username, e.kind, e.delivered FROM alert_event e JOIN app_user u"
        " USING (user_id) ORDER BY e.event_id"
    ).fetchall()
    assert rows == [("admin", "price_below", False), ("bob", "price_above", None)]
    fake = ch.FakeChannel()
    s = Settings(app_url="https://fah.example.ts.net")
    assert engine.deliver_pending(db, _all(fake), s, NOW) == 1
    assert fake.sent[0].startswith("[admin] [**")
    assert "/item/1?house=111" in fake.sent[0] and "15s" in fake.sent[0]
    assert engine.deliver_pending(db, _all(fake), s, NOW) == 0  # sent once
    # the price recovers, then drops again: re-armed
    db.execute("UPDATE sku_latest SET min_price = 2500 WHERE sku_id = 1")
    engine.run_user_rules(db, houses, morning, channels=NOBODY)
    db.execute("UPDATE sku_latest SET min_price = 1900 WHERE sku_id = 1")
    assert engine.run_user_rules(db, houses, morning, channels=NOBODY)["fired"] == 1
    # the in-app list: own events only, plain text
    ev = _get(a, "/api/alerts/events")["events"]
    assert [e["kind"] for e in ev] == ["price_below", "price_below"]
    assert ev[0]["text"].startswith(ev[0]["payload"]["name"]) and "**" not in ev[0]["text"]
    assert [e["kind"] for e in _get(b, "/api/alerts/events")["events"]] == ["price_above"]


@pytest.mark.db
def test_failed_delivery_is_retried_later(two: Two) -> None:  # noqa: F811
    _, _, db = two
    eid = engine.add_event(db, 1, "test", {"text": "hi"}, discord=True)
    bad = ch.FakeChannel(fail=True)
    assert engine.deliver_pending(db, _all(bad), Settings(), datetime.now(UTC)) == 0
    good = ch.FakeChannel()
    assert engine.deliver_pending(db, _all(good), Settings(), datetime.now(UTC)) == 1
    assert good.sent == ["[admin] hi"]
    row = db.execute("SELECT delivered, attempts FROM alert_event WHERE event_id = %s", (eid,))
    assert row.fetchone() == (True, 2)


@pytest.mark.db
def test_opportunity_and_position_rules(two: Two) -> None:  # noqa: F811
    a, _, db = two
    _send(a, "PUT", "/api/settings", {"budget": 10_000_000}, 200)
    _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "opportunity", "params": {"min_profit": 0, "min_confidence": 0}},
        201,
    )
    plan = _get(a, "/api/opportunities")["rows"]
    assert plan, "the seeded house has opportunities"
    out = engine.run_user_rules(db, (111, 114, 117), NOW, channels=NOBODY)
    assert out["fired"] == len(plan) and out["failed"] == 0
    assert engine.run_user_rules(db, (111, 114, 117), NOW, channels=NOBODY)["fired"] == 0
    p = db.execute("SELECT payload FROM alert_event WHERE kind = 'opportunity' LIMIT 1")
    payload = p.fetchone()[0]  # type: ignore[index]
    assert payload["limit"] > 0 and payload["qty"] > 0 and payload["name"]
    # a position bought at 10s each, rule: stop loss at 10%
    trade = {
        "side": "buy",
        "house_id": 111,
        "sku_id": 1,
        "qty": 5,
        "unit_price": 10_000,
        "ts": "2026-12-16T12:00:00Z",
    }
    _send(a, "POST", "/api/trades", trade, 201)
    _send(
        a,
        "POST",
        "/api/alerts",
        {"kind": "position", "params": {"house_id": 111, "sku_id": 1, "loss_pct": 10}},
        201,
    )
    out = engine.run_user_rules(db, (111, 114, 117), NOW, channels=NOBODY)
    assert out["failed"] == 0
    pos = engine.load_positions(db, 1)
    assert len(pos) == 1 and pos[0].cost_basis == 50_000
    loss = db.execute("SELECT count(*) FROM alert_event WHERE kind = 'position'").fetchone()
    g = rules.gain_pct(pos[0])
    assert loss == ((1,) if g is not None and g <= -10 else (0,))


@pytest.mark.db
def test_briefing_and_digest(two: Two) -> None:  # noqa: F811
    a, b, db = two
    _send(
        a,
        "PUT",
        "/api/settings",
        {"budget": 10_000_000, "digest": True, "digest_min_profit": 0, "digest_min_confidence": 0},
        200,
    )
    _send(b, "PUT", "/api/settings", {"briefing_times": []}, 200)
    at = datetime(2026, 12, 16, 17, 2, tzinfo=UTC)  # 18:02 Berlin
    assert engine.run_briefings(db, (111, 114, 117), at, channels=EVERYONE) == 1
    assert (
        engine.run_briefings(db, (111, 114, 117), at + timedelta(minutes=5), channels=EVERYONE) == 0
    )
    text = db.execute("SELECT payload->>'text' FROM alert_event WHERE kind = 'briefing'")
    assert text.fetchone()[0].startswith("**Daily plan for admin**")  # type: ignore[index]
    fake = ch.FakeChannel()
    # each message is sent by the run after it was made: one that waited over two hours
    # would not be sent any more (P15)
    engine.deliver_pending(db, _all(fake), Settings(), at + timedelta(minutes=5))
    assert engine.run_digests(db, (111, 114, 117), NOW, channels=EVERYONE) == 1
    assert engine.run_digests(db, (111, 114, 117), NOW, channels=EVERYONE) == 0  # same snapshot
    _snap(db, NOW + timedelta(hours=1), kind="commodities")
    engine.run_digests(db, (111, 114, 117), NOW + timedelta(hours=1), channels=EVERYONE)
    n = db.execute("SELECT payload->>'n' FROM alert_event WHERE kind = 'digest' ORDER BY event_id")
    assert [int(x) for (x,) in n.fetchall()][1] == 0  # nothing new since the last digest
    engine.deliver_pending(db, _all(fake), Settings(), NOW + timedelta(hours=1))
    assert len(fake.sent) == 2 and fake.sent[1].startswith("[admin] **New opportunities**")
    kinds = [e["kind"] for e in _get(a, "/api/alerts/events")["events"]]
    assert kinds == ["digest", "briefing"]  # the empty digest is not listed


@pytest.mark.db
def test_test_message(two: Two) -> None:  # noqa: F811
    a, b, _ = two
    assert _send(b, "POST", "/api/alerts/test", {}, 200)["discord"] == "off"
    fake = ch.FakeChannel()
    a.app.state.alert_channels = ch.Channels(users={"admin": fake})  # type: ignore[attr-defined]
    try:
        assert _send(a, "POST", "/api/alerts/test", {}, 200)["discord"] == "sent"
        assert fake.sent == ["[admin] Test message from Forever AH Trader, sent by admin."]
        # P13: one test a minute per user (the channel is shared)
        assert _send(a, "POST", "/api/alerts/test", {}, 429)
        a.app.state.test_rate = auth.RateLimit(alerts_api.TESTS_PER_MINUTE)  # type: ignore[attr-defined]
        fake.fail = True
        assert _send(a, "POST", "/api/alerts/test", {}, 200)["discord"] == "failed"
    finally:
        a.app.state.alert_channels = None  # type: ignore[attr-defined]
    ev = _get(b, "/api/alerts/events")
    assert [e["kind"] for e in ev["events"]] == ["test"] and ev["active"] == []
    assert ev["stale"] is False
