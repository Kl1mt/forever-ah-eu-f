"""P15 session 3, area G2: observations that PASS on the code as it is. They pin down
what each place really does (the `collector_stale` task, the rule limit under real
concurrency, the briefing on the clock-change days, Discord down). Run like
test_g2_alerts.py."""

from __future__ import annotations

import logging
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient

from fah import status as fah_status
from fah.alerts import channels as ch
from fah.alerts import engine, timer
from fah.alerts import rules as r
from fah.api.app import create_app
from fah.collector import poller
from fah.config import Secret, Settings
from tests.test_api import CSRF, PASSWORD
from tests.test_users import two  # noqa: F401

Two = tuple[TestClient, TestClient, psycopg.Connection]


def _snap(db: psycopg.Connection, house: int, kind: str, ts: datetime, done: bool = True) -> None:
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (%s, %s, %s, %s)",
        (house, kind, ts, ts if done else None),
    )


def _views(a: TestClient, db: psycopg.Connection, now: datetime) -> dict[str, Any]:
    """Every place that says whether the collector is stale."""
    st = a.app.state  # type: ignore[attr-defined]
    settings = Settings(**{**st.settings.__dict__, "houses": (111,)})
    db.execute("DELETE FROM alert_state; DELETE FROM alert_event")
    timer.tick(st.pool, settings, now, ch.FakeChannel())
    health = a.get("/api/health").json()
    return {
        "poller": poller.collector_stale(db, now).stale,
        "health_stale": health["collector_stale"],
        "health_ok": health["ok"],
        "fah_status": fah_status.gather(db, settings)["collector_stale"],
        "alert": sorted(x["subject"] for x in engine.active_builtin(db)
                        if x["kind"] == "collector_stale"),
        "banner": a.get("/api/alerts/events").json()["stale"],
    }


@pytest.mark.db
def test_collector_stale_one_global_state_against_one_per_stream(two: Two) -> None:  # noqa: F811
    a, _, db = two
    now = datetime.now(UTC)
    fresh, old = now - timedelta(minutes=5), now - timedelta(hours=6)

    # (a) one stream stuck for six hours, the other fresh
    db.execute("DELETE FROM snapshot")
    _snap(db, 111, "auctions", fresh)
    _snap(db, 111, "commodities", old)
    v = _views(a, db, now)
    assert v == {
        "poller": False, "health_stale": False, "health_ok": True, "fah_status": False,
        "alert": ["111:commodities"], "banner": True,
    }, v

    # (b) both streams fetched five minutes ago, but nothing processed for six hours
    db.execute("DELETE FROM snapshot")
    for kind in ("auctions", "commodities"):
        _snap(db, 111, kind, old)
        _snap(db, 111, kind, fresh, done=False)
    v = _views(a, db, now)
    assert (v["poller"], v["health_ok"], v["fah_status"]) == (False, True, False), v
    assert v["alert"] == ["111:auctions", "111:commodities"] and v["banner"], v

    # (c) the configured house silent for six hours, a house that is not configured fresh
    db.execute("DELETE FROM snapshot")
    db.execute(
        "INSERT INTO house (house_id, ruleset, faction, name, cut_bps, deposit_mult)"
        " SELECT 999, ruleset, faction, 'Other', cut_bps, deposit_mult"
        " FROM house WHERE house_id = 111"
    )
    _snap(db, 111, "auctions", old)
    _snap(db, 111, "commodities", old)
    _snap(db, 999, "auctions", fresh)
    v = _views(a, db, now)
    assert (v["poller"], v["health_ok"], v["fah_status"]) == (False, True, False), v
    assert v["alert"] == ["111:auctions", "111:commodities"] and v["banner"], v


def test_collector_stale_at_exactly_100_minutes() -> None:
    """The poller: over 100 minutes. The alert rule: 100 minutes or more."""
    now = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)
    ts = now - timedelta(minutes=100)
    assert not (now - ts > poller.STALE_AFTER)  # poller.py:217
    s = r.SystemState(now, {"111:auctions": ts}, None, {}, {})
    assert list(r.builtin_conditions("collector_stale", s)) == ["111:auctions"]  # rules.py:290


# ------------------------------------------------------------------ the rule limit


@pytest.mark.db
def test_rule_limit_holds_under_concurrent_requests(two: Two) -> None:  # noqa: F811
    """`create_rule` counts and then inserts. It is an `async def` without an await
    between the two statements, and the api is one process with one event loop
    (`fah api`, compose): 24 requests at once cannot pass the limit of 200."""
    a, _, db = two
    st = a.app.state  # type: ignore[attr-defined]
    settings = Settings(**{**st.settings.__dict__, "alert_timer": False, "cookie_secure": False})
    app = create_app(settings, pool=st.pool)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        body = {"kind": "price_below", "params": {"house_id": 111, "sku_id": 1, "price": 5}}
        for round_ in range(3):
            db.execute("DELETE FROM alert_rule WHERE user_id = 1")
            db.execute(
                "INSERT INTO alert_rule (user_id, kind, params) SELECT 1, 'price_below',"
                " '{\"house_id\": 111, \"sku_id\": 1, \"price\": 5, \"field\": \"min\"}'"
                " FROM generate_series(1, 199)"
            )
            clients = []
            for _ in range(24):
                c = httpx.Client(base_url=base, headers=CSRF, timeout=30)
                login = c.post("/api/login", json={"username": "admin", "password": PASSWORD})
                assert login.status_code == 200, login.text
                clients.append(c)
            gate = threading.Barrier(len(clients))
            codes: list[int] = []

            def post(c: httpx.Client) -> None:
                gate.wait()
                codes.append(c.post("/api/alerts", json=body).status_code)

            threads = [threading.Thread(target=post, args=(c,)) for c in clients]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            for c in clients:
                c.close()
            (n,) = db.execute("SELECT count(*) FROM alert_rule WHERE user_id = 1").fetchone()  # type: ignore[misc]
            # 422: over the limit; 429: the api's own request limit per user
            assert n == 200 and codes.count(201) == 1, (round_, n, sorted(codes))
            assert set(codes) <= {201, 422, 429}, sorted(codes)
    finally:
        server.should_exit = True
        thread.join(timeout=10)


# ------------------------------------------------------------------ briefing and the clock


def test_briefing_on_the_two_clock_change_days() -> None:
    paris = "Europe/Paris"
    # 2027-03-28: 02:00 becomes 03:00. A briefing set to 02:30 (a time that does not
    # exist) goes out at 03:30 summer time, once.
    spring = [
        (m, engine.due_briefing(datetime(2027, 3, 28, 0, 0, tzinfo=UTC) + timedelta(minutes=m),
                                ["02:30"], paris))
        for m in range(0, 300, 5)
    ]
    first = next(m for m, at in spring if at is not None)
    subjects = {at.isoformat() for _, at in spring if at is not None}
    assert first == 90 and subjects == {"2027-03-28T02:30:00+01:00"}  # 01:30 UTC = 03:30 CEST
    # 2027-10-31: 03:00 becomes 02:00. 02:30 happens twice; the briefing goes out at the
    # first one (00:30 UTC) and keeps one subject through the second.
    autumn = [
        (m, engine.due_briefing(datetime(2027, 10, 30, 23, 0, tzinfo=UTC) + timedelta(minutes=m),
                                ["02:30"], paris))
        for m in range(0, 300, 5)
    ]
    first = next(m for m, at in autumn if at is not None)
    subjects = {at.isoformat() for _, at in autumn if at is not None}
    assert first == 90 and subjects == {"2027-10-31T02:30:00+02:00"}
    # the 18:00 briefing: once on each of the 23- and 25-hour days
    for day, utc_hour in ((datetime(2027, 3, 28, tzinfo=UTC), 16), (datetime(2027, 10, 31, tzinfo=UTC), 17)):
        due = {
            engine.due_briefing(day + timedelta(minutes=m), ["18:00"], paris)
            for m in range(0, 24 * 60, 5)
        } - {None}
        assert len({d.date() for d in due if d.date() == day.date()}) == 1
        assert min(d for d in due if d.date() == day.date()).astimezone(UTC).hour == utc_hour
    # down at the time: sent up to two hours late, skipped after that
    at = datetime(2026, 12, 16, 17, 0, tzinfo=UTC)  # 18:00 Paris
    assert engine.due_briefing(at + timedelta(minutes=120), ["18:00"], paris) is not None
    assert engine.due_briefing(at + timedelta(minutes=121), ["18:00"], paris) is None


# ------------------------------------------------------------------ Discord down


def test_discord_down_blocks_the_caller_for_minutes_and_the_url_stays_out_of_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """50 waiting events go out as one batch of several messages. With Discord down
    every message is tried three times (10 s timeout each, 1 s and 2 s between): the
    caller (the worker cycle, the api timer thread or `POST /api/alerts/test`) waits
    while a database transaction with row locks stays open."""
    calls: list[float] = []
    sleeps: list[float] = []

    def down(request: httpx.Request) -> httpx.Response:
        calls.append(10.0)  # a connect timeout costs the client's 10 s
        raise httpx.ConnectTimeout("timed out", request=request)

    url = "https://discord.com/api/webhooks/123/very-secret-token"
    channel = ch.DiscordChannel(
        Secret(url), client=httpx.Client(transport=httpx.MockTransport(down)), sleep=sleeps.append
    )
    events = [
        ch.Event(i, "opportunity", r.opp_payload(
            r.Opp(f"k{i}", "route", 3000 + i, "Hyper Deluxe Sniper Rifle Mk XVII", 111, 117,
                  20000 + i, 20, 1_234_567, 2_345_678, 12_345_678, 0.85)), "admin")
        for i in range(50)
    ]
    msgs = ch.messages(events, "https://fah.example.ts.net", {111: "Alliance", 117: "Blackwater"})
    with caplog.at_level(logging.DEBUG):
        results = [channel.send(m) for m in msgs]  # engine.py:585 sends every message
    assert not any(results)
    waited = sum(calls) + sum(sleeps)
    print(f"\n{len(msgs)} messages, {len(calls)} requests, about {waited:.0f} s blocked")
    assert len(msgs) >= 6 and len(calls) == 3 * len(msgs) and waited >= 198
    assert "very-secret-token" not in caplog.text and "webhooks/123" not in caplog.text


def test_the_url_stays_out_of_the_log_with_a_real_connection(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """httpx and httpcore at DEBUG over a real socket (a local server that answers 204,
    then 429, then 500): no log line carries the webhook path."""
    import http.server

    codes = iter([204, 429, 500, 500, 500])

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            code = next(codes, 204)
            body = b'{"retry_after": 0.01}' if code == 429 else b""
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a: Any) -> None:
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}/api/webhooks/123/very-secret-token"
        channel = ch.DiscordChannel(Secret(url), sleep=lambda s: None)
        with caplog.at_level(logging.DEBUG):
            assert channel.send("one") is True
            assert channel.send("two") is False  # 429, 500, 500
            assert f"{channel!r} {channel.__dict__!r}".count("very-secret-token") == 0
    finally:
        srv.shutdown()
    assert caplog.records, "nothing was logged: the check would be empty"
    assert "very-secret-token" not in caplog.text and "webhooks/123" not in caplog.text
    assert "/api/webhooks/[redacted]" in caplog.text
