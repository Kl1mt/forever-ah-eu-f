"""The Discord channels (P15, the owner's decision of 2026-12-19): no shared channel.
Built-in alerts go to the admins' channel, a user's alerts to that user's own channel,
and a destination without a channel gets nothing. No test sends to a real webhook; every
URL here is made up."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah import cli, config
from fah.alerts import channels as ch
from fah.alerts import engine, timer
from fah.config import ConfigError, Settings, load_settings
from fah.db import users
from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]
NOW = datetime(2026, 12, 16, 20, 5, tzinfo=UTC)
HOUSES = (111, 114, 117)
HOOK = "https://discord.com/api/webhooks"
ADMIN_URL = f"{HOOK}/1/token-of-the-admins"
ALICE_URL = f"{HOOK}/2/token-of-alice"
BOB_URL = "https://discordapp.com/api/webhooks/3/token-of-bob?thread_id=7"


def _load(tmp_path: Path, **env: str) -> Settings:
    return load_settings(env, env_file=tmp_path / "missing.env")


# ---------------------------------------------------------------- settings


def test_the_admin_and_the_user_webhooks_are_read_from_the_environment(tmp_path: Path) -> None:
    s = _load(
        tmp_path,
        DISCORD_ADMIN_WEBHOOK_URL=ADMIN_URL,
        DISCORD_USER_WEBHOOKS=f" Alice={ALICE_URL} , bob = {BOB_URL},",
    )
    assert s.discord_admin_webhook_url.get() == ADMIN_URL
    assert sorted(s.discord_user_webhooks) == ["alice", "bob"]
    # found as the login finds an account: the case of the name does not matter
    for name in ("alice", "Alice", "ALICE"):
        hook = s.user_webhook(name)
        assert hook is not None and hook.get() == ALICE_URL
    bob = s.user_webhook("bob")
    assert bob is not None and bob.get() == BOB_URL  # a "=" inside the URL is kept
    assert s.user_webhook("carol") is None
    assert "token-of" not in repr(s) and "token-of" not in str(s.discord_user_webhooks)
    # nothing is set: no channel at all, and nothing to say at start
    empty = _load(tmp_path)
    assert not empty.discord_admin_webhook_url and empty.discord_user_webhooks == {}
    assert empty.discord_notice() is None
    # a login name here may hold what an account name may hold
    assert config.LOGIN_NAME.pattern == users.USERNAME_RE.pattern


@pytest.mark.parametrize(
    ("env", "says"),
    [
        ({"DISCORD_ADMIN_WEBHOOK_URL": "https://example.com/hook/secret-1"}, "must start with"),
        ({"DISCORD_USER_WEBHOOKS": "alice=https://example.com/hook/secret-1"}, "webhook of alice"),
        ({"DISCORD_USER_WEBHOOKS": f"{HOOK}/9/secret-1"}, "login=webhook pairs"),
        ({"DISCORD_USER_WEBHOOKS": f"a b={HOOK}/9/secret-1"}, "login=webhook pairs"),
        ({"DISCORD_USER_WEBHOOKS": f"alice={HOOK}/9/secret-1,en"}, "login=webhook pairs"),
        ({"DISCORD_USER_WEBHOOKS": "alice="}, "alice has no webhook"),
        (
            {"DISCORD_USER_WEBHOOKS": f"alice={HOOK}/9/secret-1,ALICE={HOOK}/8/secret-2"},
            "names ALICE twice",
        ),
    ],
)
def test_a_bad_discord_setting_is_refused_without_showing_it(
    tmp_path: Path, env: dict[str, str], says: str
) -> None:
    with pytest.raises(ConfigError) as err:
        _load(tmp_path, **env)
    assert says in str(err.value) and "secret-" not in str(err.value), str(err.value)


def test_the_old_webhook_is_not_used_and_the_start_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """`DISCORD_WEBHOOK_URL` was the one shared channel. It is no longer used: nothing is
    sent to it, and the worker and the api say so once at start."""
    old = _load(tmp_path, DISCORD_WEBHOOK_URL=f"{HOOK}/4/token-of-the-old-channel")
    channels = engine.channels_for(old)
    assert channels.admin is None and channels.users == {}
    assert "token-of" not in repr(old)
    notice = old.discord_notice()
    assert notice is not None and "token-of" not in notice
    assert "DISCORD_ADMIN_WEBHOOK_URL" in notice and "DISCORD_USER_WEBHOOKS" in notice
    # with one of the new variables the admin has moved on: nothing to say
    for more in (
        {"DISCORD_ADMIN_WEBHOOK_URL": ADMIN_URL},
        {"DISCORD_USER_WEBHOOKS": f"bob={BOB_URL}"},
    ):
        assert _load(tmp_path, DISCORD_WEBHOOK_URL=ADMIN_URL, **more).discord_notice() is None
    # the worker and the api log the sentence when they start
    monkeypatch.setattr(cli, "load_settings", lambda: old)
    started: list[str] = []

    def worker(self: object) -> int:
        started.append("worker")
        return 0

    def serve(app: object, **kw: object) -> None:
        started.append("api")

    monkeypatch.setattr("fah.worker.Worker.run", worker)
    monkeypatch.setattr("uvicorn.run", serve)
    monkeypatch.setattr("fah.api.app.create_app", lambda settings: object())
    monkeypatch.setattr(logging.getLogger("httpx"), "level", logging.NOTSET)  # main sets it
    caplog.set_level(logging.WARNING)
    assert cli.main(["worker"]) == 0 and cli.main(["api"]) == 0
    assert started == ["worker", "api"]
    said = [r.getMessage() for r in caplog.records if "DISCORD_WEBHOOK_URL" in r.getMessage()]
    assert said == [notice, notice]


def test_channels_route_by_destination() -> None:
    admin, alice = ch.FakeChannel(), ch.FakeChannel()
    channels = ch.Channels(admin, {"alice": alice})
    assert channels.of(None) is admin
    assert channels.of("alice") is alice and channels.of("Alice") is alice
    assert channels.of("bob") is None  # no entry: nothing, never another channel
    assert ch.Channels().of(None) is None and ch.Channels().of("alice") is None
    built = engine.channels_for(
        Settings(
            discord_admin_webhook_url=config.Secret(ADMIN_URL),
            discord_user_webhooks={"alice": config.Secret(ALICE_URL)},
        )
    )
    assert built.admin is not None and sorted(built.users) == ["alice"]


def test_fah_discord_test_sends_to_the_admin_or_to_one_user(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    admin, bob = ch.FakeChannel(), ch.FakeChannel()
    monkeypatch.setattr(cli, "load_settings", lambda: Settings())
    monkeypatch.setattr(engine, "channels_for", lambda s: ch.Channels(admin, {"bob": bob}))
    assert cli.main(["discord-test"]) == 0
    assert len(admin.sent) == 1 and "the admins' Discord channel" in admin.sent[0] and not bob.sent
    assert cli.main(["discord-test", "--user", "Bob"]) == 0
    assert len(bob.sent) == 1 and "the Discord channel of Bob" in bob.sent[0]
    assert len(admin.sent) == 1
    assert capsys.readouterr().out.splitlines() == [
        "sent to the admins' Discord channel",
        "sent to the Discord channel of Bob",
    ]
    # no entry, and a webhook that Discord refuses
    assert cli.main(["discord-test", "--user", "carol"]) == 1
    assert "DISCORD_USER_WEBHOOKS has no entry for carol" in capsys.readouterr().err
    admin.fail = True
    assert cli.main(["discord-test"]) == 1
    assert "did not accept" in capsys.readouterr().err
    monkeypatch.setattr(engine, "channels_for", lambda s: ch.Channels())
    assert cli.main(["discord-test"]) == 1
    assert "DISCORD_ADMIN_WEBHOOK_URL is not set" in capsys.readouterr().err


# ---------------------------------------------------------------- queuing and delivery


def _send(c: TestClient, method: str, url: str, body: Any, status: int) -> Any:
    resp = c.request(method, url, json=body)
    assert resp.status_code == status, resp.text
    return resp.json() if resp.content else None


def _get(c: TestClient, url: str) -> Any:
    resp = c.get(url)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _price_rules(a: TestClient, b: TestClient, db: psycopg.Connection) -> None:
    """A rule of admin and a rule of bob that both hold now."""
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    body = {"kind": "price_below", "params": {"house_id": 111, "sku_id": 1, "price": 2000}}
    for c in (a, b):
        _send(c, "POST", "/api/alerts", body, 201)


def _events(db: psycopg.Connection) -> list[tuple[Any, ...]]:
    return db.execute(
        "SELECT u.username, e.kind, e.delivered, e.attempts FROM alert_event e"
        " LEFT JOIN app_user u USING (user_id) ORDER BY e.event_id"
    ).fetchall()


@pytest.mark.db
def test_each_alert_goes_to_its_own_channel_and_nowhere_else(two: Two) -> None:  # noqa: F811
    """A user's rule alert goes to that user's channel; a built-in alert to the admins'
    channel; a user without an entry gets the alert in the app only (not queued)."""
    a, b, db = two
    _price_rules(a, b, db)
    admins, own = ch.FakeChannel(), ch.FakeChannel()
    channels = ch.Channels(admins, {"admin": own})  # bob has no entry
    assert engine.run_user_rules(db, HOUSES, NOW, channels=channels)["fired"] == 2
    engine.add_event(db, None, "disk", {"used_pct": 91.0, "level": 80.0}, discord=True, now=NOW)
    assert _events(db) == [
        ("admin", "price_below", False, 0),
        ("bob", "price_below", None, 0),  # in the app only
        (None, "disk", False, 0),
    ]
    assert engine.deliver_pending(db, channels, Settings(), NOW) == 2
    assert len(own.sent) == 1 and own.sent[0].startswith("[admin] **Item")
    assert len(admins.sent) == 1 and admins.sent[0].startswith("**Disk**: 91.0%")
    assert [e[2] for e in _events(db)] == [True, None, True]
    # the page is told per account whether a channel is set up
    a.app.state.alert_channels = channels  # type: ignore[attr-defined]
    try:
        assert _get(a, "/api/alerts")["discord"] is True
        assert _get(b, "/api/alerts")["discord"] is False
    finally:
        a.app.state.alert_channels = None  # type: ignore[attr-defined]


@pytest.mark.db
def test_a_user_who_turned_discord_off_or_has_no_channel_is_not_queued(two: Two) -> None:  # noqa: F811
    """Also the digest and the daily plan: queued for the user's own channel only."""
    a, b, db = two
    for c in (a, b):
        _send(c, "PUT", "/api/settings", {"time_zone": "UTC", "briefing_times": ["20:00"]}, 200)
    db.execute("UPDATE app_user SET last_seen_at = now()")
    channels = ch.Channels(ch.FakeChannel(), {"admin": ch.FakeChannel()})
    assert engine.run_briefings(db, HOUSES, NOW, channels=channels) == 2
    assert [e[:3] for e in _events(db)] == [
        ("admin", "briefing", False),
        ("bob", "briefing", None),
    ]
    # admin turns Discord off: the next message stays in the app too
    _send(a, "PUT", "/api/settings", {"discord": False, "briefing_times": ["20:02"]}, 200)
    assert engine.run_briefings(db, HOUSES, NOW, channels=channels) == 1
    assert _events(db)[-1][:3] == ("admin", "briefing", None)


@pytest.mark.db
def test_one_webhook_that_fails_holds_back_nobody_else(two: Two) -> None:  # noqa: F811
    a, b, db = two
    _price_rules(a, b, db)
    admins, broken, fine = ch.FakeChannel(), ch.FakeChannel(fail=True), ch.FakeChannel()
    channels = ch.Channels(admins, {"admin": broken, "bob": fine})
    engine.add_event(db, None, "disk", {"used_pct": 91.0, "level": 80.0}, discord=True, now=NOW)
    assert engine.run_user_rules(db, HOUSES, NOW, channels=channels)["fired"] == 2
    assert engine.deliver_pending(db, channels, Settings(), NOW) == 2
    assert _events(db) == [
        (None, "disk", True, 1),
        ("admin", "price_below", False, 1),  # waits for the next run
        ("bob", "price_below", True, 1),
    ]
    assert len(fine.sent) == 1 and fine.sent[0].startswith("[bob] ")
    assert len(admins.sent) == 1 and broken.sent == []


@pytest.mark.db
def test_an_alert_whose_channel_was_removed_stays_in_the_app(two: Two) -> None:  # noqa: F811
    """Queued while bob had a channel; the admin removes bob's entry before it is sent.
    The alert is taken off the queue and never goes to another channel."""
    a, b, db = two
    _price_rules(a, b, db)
    admins, own, bobs = ch.FakeChannel(), ch.FakeChannel(), ch.FakeChannel()
    before = ch.Channels(admins, {"admin": own, "bob": bobs})
    assert engine.run_user_rules(db, HOUSES, NOW, channels=before)["fired"] == 2
    after = ch.Channels(admins, {"admin": own})
    assert engine.deliver_pending(db, after, Settings(), NOW) == 1
    assert _events(db) == [("admin", "price_below", True, 1), ("bob", "price_below", None, 0)]
    assert len(own.sent) == 1 and admins.sent == [] and bobs.sent == []
    # no admins' channel: a built-in alert is not queued by the timer, and one that
    # waits from before is taken off the queue as well
    engine.add_event(db, None, "disk", {"used_pct": 91.0, "level": 80.0}, discord=True, now=NOW)
    assert engine.deliver_pending(db, ch.Channels(users={"admin": own}), Settings(), NOW) == 0
    assert _events(db)[-1] == (None, "disk", None, 0) and len(own.sent) == 1


@pytest.mark.db
def test_a_slow_run_leaves_the_other_destinations_for_the_next_one(two: Two) -> None:  # noqa: F811
    _, _, db = two
    for uid in (1, 2):
        engine.add_event(db, uid, "test", {"text": "hi"}, discord=True)
    one = ch.FakeChannel()
    channels = ch.Channels(users={"admin": one, "bob": one})
    ticks = iter([0.0, 0.0, engine.RUN_BUDGET_S + 1])  # the first destination was slow
    assert (
        engine.deliver_pending(
            db, channels, Settings(), datetime.now(UTC), clock=lambda: next(ticks)
        )
        == 1
    )
    assert one.sent == ["[admin] hi"]
    assert engine.deliver_pending(db, channels, Settings(), datetime.now(UTC)) == 1  # the next run
    assert one.sent == ["[admin] hi", "[bob] hi"]


@pytest.mark.db
def test_built_in_alerts_of_the_api_go_to_the_admins_channel_only(two: Two) -> None:  # noqa: F811
    """A problem report and a login lockout: queued for the admins' channel when there is
    one, else in the app only, also when users have channels."""
    a, b, db = two
    admins, bobs = ch.FakeChannel(), ch.FakeChannel()
    state: Any = a.app.state  # type: ignore[attr-defined]

    def report_and_lockout(name: str, addr: str) -> None:
        _send(b, "POST", "/api/feedback", {"body": "the chart is empty"}, 201)
        for _ in range(5):
            body = {"username": name, "password": "wrong"}
            a.post("/api/login", json=body, headers={"X-Real-IP": addr})

    try:
        state.alert_channels = ch.Channels(users={"bob": bobs})  # no admins' channel
        report_and_lockout("bob", "100.64.0.1")
        assert [e[:3] for e in _events(db)] == [
            (None, "feedback", None),
            (None, "login_lockout", None),
        ]
        state.alert_channels = ch.Channels(admins, {"bob": bobs})
        db.execute("DELETE FROM alert_event")
        report_and_lockout("admin", "100.64.0.2")
        assert [e[:3] for e in _events(db)] == [
            (None, "feedback", False),
            (None, "login_lockout", False),
        ]
        assert engine.deliver_pending(db, state.alert_channels, Settings(), datetime.now(UTC)) == 2
        assert len(admins.sent) == 2 and bobs.sent == []
        assert admins.sent[0].startswith("**Problem report**")
        assert "the chart is empty" not in "".join(admins.sent)
    finally:
        state.alert_channels = None


@pytest.mark.db
def test_the_test_message_goes_to_the_callers_own_channel(two: Two) -> None:  # noqa: F811
    a, b, db = two
    admins, own = ch.FakeChannel(), ch.FakeChannel()
    a.app.state.alert_channels = ch.Channels(admins, {"admin": own})  # type: ignore[attr-defined]
    try:
        # another user's alert is waiting: the test does not send it along
        engine.add_event(db, 2, "test", {"text": "bob's"}, discord=True)
        assert _send(a, "POST", "/api/alerts/test", {}, 200)["discord"] == "sent"
        assert own.sent == ["[admin] Test message from Forever AH Trader, sent by admin."]
        assert admins.sent == []
        assert _send(b, "POST", "/api/alerts/test", {}, 200)["discord"] == "off"
        assert len(own.sent) == 1 and admins.sent == []
    finally:
        a.app.state.alert_channels = None  # type: ignore[attr-defined]


@pytest.mark.db
def test_the_timer_and_the_worker_use_the_channels_they_are_given(two: Two) -> None:  # noqa: F811
    """The api timer queues built-in alerts for the admins' channel only when there is
    one; the worker hook delivers what waits."""
    a, _, db = two
    pool = a.app.state.pool  # type: ignore[attr-defined]
    settings = Settings(houses=(111,))
    # every stream is stale by then; a fixed hour, because a briefing that is due then is
    # delivered too (the test failed when it ran in the two hours after the briefing's time)
    late = (datetime.now(UTC) + timedelta(days=1)).replace(hour=3, minute=0)
    out = timer.tick(pool, settings, late, ch.Channels(users={"admin": ch.FakeChannel()}))
    assert out["fired"] >= 1 and out["delivered"] == 0
    assert {e[2] for e in _events(db)} == {None}
    db.execute("DELETE FROM alert_state; DELETE FROM alert_event")
    admins = ch.FakeChannel()
    out = timer.tick(pool, settings, late, ch.Channels(admins))
    assert out["fired"] >= 1 and out["delivered"] == out["fired"] == len(admins.sent)
    # the worker: nothing new to evaluate, but a waiting alert goes out
    disk = {"used_pct": 91.0, "level": 80.0}
    engine.add_event(db, None, "disk", disk, discord=True, now=late)
    engine._put_setting(db, engine.EVAL_KEY, engine.newest_snapshots(db))
    assert engine.after_snapshot(db, settings, late, ch.Channels(admins)) == {"delivered": 1}


# ---------------------------------------------------------------- old alerts


@pytest.mark.db
def test_an_alert_that_waited_over_two_hours_is_not_sent_any_more(two: Two) -> None:  # noqa: F811
    """Spec 09 section 4: an event that could not be sent within two hours stays in the
    app and is taken off the Discord queue. Before, it was sent whenever the webhook came
    back, however old: market advice of yesterday arriving as if it were new."""
    a, _, db = two
    own = ch.FakeChannel()
    channels = ch.Channels(users={"admin": own})
    old = engine.add_event(db, 1, "test", {"text": "old"}, discord=True, now=NOW)
    # the spec's examples: fired at 20:05, a run at 22:05 still sends it ...
    assert engine.MAX_DISCORD_AGE.total_seconds() == 2 * 3600
    assert engine.deliver_pending(db, channels, Settings(), NOW + timedelta(hours=2)) == 1
    assert own.sent == ["[admin] old"]
    # ... and a run at 22:06 does not: the event leaves the queue untried
    late = engine.add_event(db, 1, "test", {"text": "late"}, discord=True, now=NOW)
    gone = engine.add_event(db, 1, "test", {"text": "given up"}, discord=True, now=NOW)
    db.execute("UPDATE alert_event SET attempts = %s WHERE event_id = %s", (5, gone))
    new = engine.add_event(
        db, 1, "test", {"text": "new"}, discord=True, now=NOW + timedelta(hours=2)
    )
    at = NOW + timedelta(hours=2, minutes=1)
    assert engine.deliver_pending(db, channels, Settings(), at) == 1
    assert own.sent == ["[admin] old", "[admin] new"]
    rows = db.execute("SELECT event_id, delivered, attempts FROM alert_event ORDER BY 1").fetchall()
    assert rows == [(old, True, 1), (late, None, 0), (gone, None, 5), (new, True, 1)]
    # it stays in the app
    texts = [e["text"] for e in _get(a, "/api/alerts/events")["events"]]
    assert texts == ["new", "given up", "late", "old"]
