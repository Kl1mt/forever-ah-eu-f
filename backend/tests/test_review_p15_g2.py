"""P15 code review, area G2 (alerts) and finding l-3: one test per finding, taken from the
reviewers' reproductions. No test sends to a real webhook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from fah import status as fah_status
from fah.alerts import channels as ch
from fah.alerts import engine, timer
from fah.alerts import rules as r
from fah.api import alerts as alerts_api
from fah.api.app import create_app
from fah.collector import poller
from fah.config import Settings
from tests.test_alerts import _discord
from tests.test_api import BASE
from tests.test_users import two  # noqa: F401 - the fixture: admin, bob, a P08 house

Two = tuple[TestClient, TestClient, psycopg.Connection]
NOW = datetime(2026, 12, 16, 20, 5, tzinfo=UTC)
HOUSES = (111, 114, 117)


def _all(channel: ch.Channel) -> ch.Channels:
    """Every destination of the tests (the admins, admin, bob) on one test channel."""
    return ch.Channels(channel, {"admin": channel, "bob": channel})


EVERYONE = _all(ch.FakeChannel())  # every account has a Discord channel
NOBODY = ch.Channels()  # no Discord channel is set up


def _send(c: TestClient, method: str, url: str, body: Any, status: int) -> Any:
    resp = c.request(method, url, json=body)
    assert resp.status_code == status, resp.text
    return resp.json() if resp.content else None


def _get(c: TestClient, url: str) -> Any:
    resp = c.get(url)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ------------------------------------------------------------------ G2-1


def _price_rule(c: TestClient) -> int:
    body = {"kind": "price_below", "params": {"house_id": 111, "sku_id": 1, "price": 2000}}
    return int(_send(c, "POST", "/api/alerts", body, 201)["rule_id"])


@pytest.mark.db
def test_a_rule_turned_off_while_holding_rearms(two: Two) -> None:  # noqa: F811
    """Spec 09 section 4: "A rule fires once, then again only after its condition has
    been false at least once." The condition is false while the rule is off; turned on
    again with the condition true, the rule must fire."""
    a, _, db = two
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    rid = _price_rule(a)
    assert engine.run_user_rules(db, HOUSES, NOW, channels=NOBODY)["fired"] == 1
    # the same value again changes nothing: the rule keeps holding and does not fire twice
    assert _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": True}, 200)["active"] == 1
    assert engine.run_user_rules(db, HOUSES, NOW, channels=NOBODY)["fired"] == 0
    _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": False}, 200)
    # the price recovers for a day while the rule is off: the condition is false
    db.execute("UPDATE sku_latest SET min_price = 2500 WHERE sku_id = 1")
    for h in range(1, 25):
        engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=h), channels=NOBODY)
    # the price drops under the level again; the user turns the rule back on
    db.execute("UPDATE sku_latest SET min_price = 1900 WHERE sku_id = 1")
    on = _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": True}, 200)
    out = engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=25), channels=NOBODY)
    assert (on["active"], out["fired"]) == (0, 1), (on["active"], out)


@pytest.mark.db
def test_the_rules_of_a_disabled_account_rearm(two: Two) -> None:  # noqa: F811
    """The same for an account that the admin disables and enables again: its rules are
    not evaluated meanwhile, so what held before says nothing about now."""
    _, b, db = two
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    _price_rule(b)
    assert engine.run_user_rules(db, HOUSES, NOW, channels=NOBODY)["fired"] == 1
    db.execute("UPDATE app_user SET disabled = true WHERE username = 'bob'")
    assert (
        engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=1), channels=NOBODY)["fired"] == 0
    )
    db.execute("UPDATE app_user SET disabled = false WHERE username = 'bob'")
    assert (
        engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=2), channels=NOBODY)["fired"] == 1
    )


# ------------------------------------------------------------------ G2-2


def _opp(key: str, sku: int = 1, strategy: str = "dip") -> r.Opp:
    return r.Opp(key, strategy, 3041, f"Thing {key}", 111, 111, sku, 5, 10_000, 15_000, 20_000, 0.9)


@pytest.mark.db
def test_the_digest_follows_the_second_stream_of_an_hour(
    two: Two,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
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
    rule = {"kind": "opportunity", "params": {"min_profit": 0, "min_confidence": 0}}
    _send(a, "POST", "/api/alerts", rule, 201)
    db.execute("UPDATE app_user SET last_seen_at = now() WHERE username = 'admin'")
    db.execute("DELETE FROM snapshot")
    ts = datetime(2026, 12, 16, 20, 3, tzinfo=UTC)
    insert = "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, %s, %s, %s)"
    opps: list[r.Opp] = [_opp("A")]
    monkeypatch.setattr(engine, "load_opportunities", lambda conn, uid: tuple(opps))
    settings = Settings(houses=HOUSES)
    # poll cycle 1: only the auctions stream of 20:03 is processed
    db.execute(insert, ("auctions", ts, ts))
    engine.after_snapshot(db, settings, ts + timedelta(minutes=1))
    # a cycle without a new snapshot stores no second digest
    engine.run_digests(db, HOUSES, ts + timedelta(minutes=2), channels=NOBODY)
    # poll cycle 2: the commodities stream of the same hour; it brings opportunity B
    db.execute(insert, ("commodities", ts, ts + timedelta(minutes=4)))
    opps.append(_opp("B", sku=2))
    out = engine.after_snapshot(db, settings, ts + timedelta(minutes=5))
    assert out["fired"] == 1  # the opportunity rule did see B (finding D2-1 is fixed)
    digests = db.execute(
        "SELECT payload->'items' FROM alert_event WHERE kind = 'digest' ORDER BY event_id"
    ).fetchall()
    listed = [[x["name"] for x in items] for (items,) in digests]
    assert listed == [["Thing A"], ["Thing B"]], listed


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
        engine.add_event(db, 1, "opportunity", r.opp_payload(_opp(f"K{i:02d}")), discord=True)
    s = Settings(app_url="https://fah.example.ts.net")
    flaky = _SecondMessageFails()
    assert (
        engine.deliver_pending(db, _all(flaky), s, datetime.now(UTC)) > 0
    )  # message 1 arrives, message 2 does not
    tries = db.execute("SELECT delivered, attempts, count(*) FROM alert_event GROUP BY 1, 2")
    counts = {(d, a): n for d, a, n in tries}
    # every event was tried once: those of message 1 are sent, the others wait
    assert set(counts) == {(True, 1), (False, 1)} and sum(counts.values()) == 12, counts
    engine.deliver_pending(
        db, _all(flaky), s, datetime.now(UTC)
    )  # the next run (five minutes later)
    text = "\n".join(flaky.sent)
    posted = {f"K{i:02d}": text.count(f"Thing K{i:02d}") for i in range(12)}
    assert all(n == 1 for n in posted.values()), posted
    assert db.execute("SELECT count(*) FROM alert_event WHERE delivered").fetchone() == (12,)


@pytest.mark.db
def test_delivery_stops_at_the_first_message_that_fails(two: Two) -> None:  # noqa: F811
    """A message after a failed one is not tried in the same run (Discord is down: every
    further message would wait through its retries too), and no try is counted for it."""
    _, _, db = two
    ids = [engine.add_event(db, 1, "test", {"text": f"t{i}"}, discord=True) for i in range(3)]
    flaky = _SecondMessageFails()
    assert engine.deliver_pending(db, _all(flaky), Settings(), datetime.now(UTC)) == 1
    assert flaky.calls == 2 and flaky.sent == ["[admin] t0"]
    rows = db.execute("SELECT event_id, delivered, attempts FROM alert_event ORDER BY 1").fetchall()
    assert rows == [(ids[0], True, 1), (ids[1], False, 1), (ids[2], False, 0)]


# ------------------------------------------------------------------ G2-4

NAMES = [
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


def _digest_of_ten() -> dict[str, Any]:
    items = [
        r.opp_payload(
            r.Opp(
                f"route:111:117:{i}:",
                "route",
                3000 + i,
                n,
                111,
                117,
                20000 + i,
                20,
                1_234_567,
                2_345_678,
                12_345_678,
                0.85,
            )
        )
        for i, n in enumerate(NAMES)
    ]
    return {"items": items, "keys": [], "n": 14}


@pytest.mark.db
def test_a_digest_of_ten_opportunities_is_sent_whole(two: Two) -> None:  # noqa: F811
    """Spec 09: a digest lists "at most ten opportunities"; more than 2,000 characters
    are "split", not cut."""
    _, _, db = two
    eid = engine.add_event(db, 1, "digest", _digest_of_ten(), subject="s", discord=True)
    fake = ch.FakeChannel()
    assert (
        engine.deliver_pending(
            db, _all(fake), Settings(app_url="https://fah.example.ts.net"), datetime.now(UTC)
        )
        == 1
    )
    text = "\n".join(fake.sent)
    missing = [n for n in NAMES if ch.escape(n) not in text]
    assert not missing and "and 4 more" in text, (missing, [len(m) for m in fake.sent])
    # split between two rows: every message starts a row and none is cut
    assert len(fake.sent) == 2 and all(len(m) <= ch.MAX_CHARS for m in fake.sent)
    assert fake.sent[1].startswith("- New route: ") and "…" not in text
    row = db.execute("SELECT delivered, attempts FROM alert_event WHERE event_id = %s", (eid,))
    assert row.fetchone() == (True, 1)


def test_long_text_is_split_between_events_and_rows() -> None:
    """An event that fits into one message is never torn apart; the event ids of a
    message are the events that end in it."""
    digest = ch.Event(1, "digest", _digest_of_ten(), "bob")
    short = [ch.Event(i, "test", {"text": "x" * 600}, "bob") for i in range(2, 8)]
    url = "https://fah.example.ts.net"
    # one event over 2,000 characters: two messages, the event ends in the second
    assert [m.event_ids for m in ch.plan([digest], url, {})] == [(), (1,)]
    # six events of about 610 characters under the head "**6 alerts**": three a message
    batch = ch.plan(short, "", {})
    assert [m.event_ids for m in batch] == [(2, 3, 4), (5, 6, 7)]
    assert batch[0].text.startswith("**6 alerts**\n- [bob] xxx")
    assert all(len(m.text) <= ch.MAX_CHARS for m in batch)
    # a short event after a long one starts its own message; nothing is lost
    both = ch.plan([digest, short[0]], url, {})
    assert [m.event_ids for m in both] == [(), (1,), (2,)]
    assert ch.messages([digest, short[0]], url, {}) == [m.text for m in both]


# ------------------------------------------------------------------ G2-6


def test_plain_text_keeps_underscores_and_stars_of_the_payload() -> None:
    """The in-app list shows the event text without markdown (`plain`). Text that is not
    markdown (an error message, an item name) must come through unchanged."""
    err = "TypeError: Foo.__init__() got an unexpected keyword argument 'a' (**kw, C:\\x)"
    for kind, key in (("job_failed", "job"), ("schema_drift", "stream")):
        text = ch.line(ch.Event(1, kind, {key: "stats", "error": err}), "", {})
        assert ch.escape(err) in text  # Discord shows it as it is, not underlined
        assert err in alerts_api.plain(text)
    item = ch.Event(2, "price_below", {"name": "A__b**c", "house_id": 111, "price": 1, "level": 2})
    assert alerts_api.plain(ch.line(item, "", {})).startswith("A__b**c on 111: lowest price 1c")
    linked = ch.line(ch.Event(3, "price_below", {**item.payload, "sku_id": 7}), "https://x", {})
    assert alerts_api.plain(linked).startswith("A__b**c on 111")


@pytest.mark.db
def test_an_account_name_is_escaped_in_every_discord_text(two: Two) -> None:  # noqa: F811
    """`[name]` in front of a message is escaped; the same name inside the test message
    and the lockout line was not (`__x__` underlines in Discord, and the app showed
    "sent by bob")."""
    a, b, db = two
    name = "__bob__"  # allowed by users.USERNAME_RE
    db.execute("UPDATE app_user SET username = %s WHERE username = 'bob'", (name,))
    _send(b, "POST", "/api/alerts/test", {}, 200)
    for _ in range(5):
        a.post("/api/login", json={"username": name, "password": "wrong"})
    stored: dict[str, str] = dict(
        db.execute(
            "SELECT kind, payload->>'text' FROM alert_event WHERE kind IN ('test', 'login_lockout')"
        ).fetchall()
    )
    assert set(stored) == {"test", "login_lockout"}
    for text in stored.values():
        assert ch.escape(name) in text and name not in text, text
    assert _get(b, "/api/alerts/events")["events"][0]["text"].endswith(f"sent by {name}.")
    lock = next(e for e in _get(a, "/api/alerts/events")["events"] if e["kind"] == "login_lockout")
    assert lock["text"].startswith(f"Login lockout: the account {name} is locked for 15 min")


# ------------------------------------------------------------------ l-3


def test_a_vendor_flip_and_a_craft_are_not_told_to_buy_and_list() -> None:
    """A vendor flip is sold to a vendor and never listed; for a craft the reagents are
    bought and the product is crafted (`qty` products, `limit` the highest reagent limit)."""
    base = {
        "house_id": 111,
        "sell_house": 111,
        "sku_id": 1,
        "item_id": 2589,
        "name": "Linen Cloth",
        "qty": 20,
        "limit": 12,
        "sell_price": 13,
        "cons_profit": 20,
        "confidence": 1.0,
    }

    def text(**more: Any) -> str:
        return ch.line(ch.Event(1, "opportunity", {**base, **more}), "", {111: "Alliance"})

    tail = "; profit 20c (conservative), confidence 1.0"
    assert text(strategy="vendor") == (
        "New vendor: **Linen Cloth** on Alliance: buy up to 20 at or below 12c,"
        " sell to a vendor for 13c each" + tail
    )
    assert text(strategy="craft", buy_cost=180) == (
        "New craft: **Linen Cloth** on Alliance: craft 20, reagents up to 1s 80c in all,"
        " list at 13c" + tail
    )
    # an event stored before the reagent cost was in the payload
    assert text(strategy="craft") == (
        "New craft: **Linen Cloth** on Alliance: craft 20, list at 13c" + tail
    )
    assert text(strategy="dip") == (
        "New dip: **Linen Cloth** on Alliance: buy up to 20 at or below 12c, list at 13c" + tail
    )
    # the payload of a craft carries what its reagents cost
    craft = r.Opp("k", "craft", 2589, "Bolt", 111, 111, 1, 20, 12, 13, 20, 1.0, buy_cost=180)
    assert r.opp_payload(craft)["buy_cost"] == 180
    assert "buy_cost" not in r.opp_payload(_opp("A"))


def test_the_daily_plan_sends_a_vendor_flip_to_the_vendor() -> None:
    row = {"qty": 3, "name": "Wool", "item_id": 1, "max_buy_price": 120, "sell_price": 300}
    plan = {"buys": [{**row, "strategy": "vendor"}, {**row, "strategy": "dip"}]}
    assert engine.briefing_text("bob", plan, 0).splitlines()[1:4] == [
        "__Buy__",
        "- 3 x Wool at or below 1s 20c, sell to a vendor for 3s each",
        "- 3 x Wool at or below 1s 20c, list at 3s",
    ]


# ------------------------------------------------------------------ G2-5 (answer Q7)

PLAN: dict[str, Any] = {
    "buys": [
        {"qty": 3, "name": "Wool", "max_buy_price": 120, "sell_price": 300, "buy_house": 111}
        | {"sell_house": 111, "strategy": "dip"},
        {"qty": 2, "name": "Silk", "max_buy_price": 500, "sell_price": 900, "buy_house": 111}
        | {"sell_house": 114, "strategy": "route"},
    ],
    "crafts": [
        {"qty": 1, "name": "Bolt", "buy_cost": 700, "sell_price": 990, "buy_house": 114}
        | {"sell_house": 114, "strategy": "craft"},
    ],
    "sells": [
        {"qty": 2, "name": "Hide", "house_id": 111, "advice": {"option": {"price": 5000}}},
        {"qty": 4, "name": "Ore", "house_id": 114, "advice": {"option": {"price": 80}}},
    ],
}
NAMES_OF = {111: "Alliance", 114: "Horde", 117: "Blackwater"}


def _plan_at(**ages: int | None) -> dict[str, Any]:
    """`PLAN` with a snapshot of each house that is `ages` minutes old at `NOW`."""
    snaps = [
        {"house_id": int(h[1:]), "ts": None if m is None else NOW - timedelta(minutes=m)}
        for h, m in ages.items()
    ]
    return {**PLAN, "snapshots": snaps}


def test_the_daily_plan_leaves_out_limits_built_on_stale_data() -> None:
    """The user's answer Q7: from the age at which the pages say "stale" (75 minutes,
    spec 07 section 7) the daily plan gives no limits for that house, and says why."""
    fresh = _plan_at(h111=74, h114=10)
    assert engine.stale_houses(fresh, NOW) == {}
    assert engine.briefing_text("bob", fresh, 0, {}, NAMES_OF).splitlines() == [
        "**Daily plan for bob**",
        "__Buy__",
        "- 3 x Wool at or below 1s 20c, list at 3s",
        "- 2 x Silk at or below 5s, list at 9s",
        "__Craft__",
        "- 1 x Bolt: reagents up to 7s, list at 9s 90c",
        "__Sell__",
        "- 2 x Hide: list at 50s",
        "- 4 x Ore: list at 80c",
        "Realized profit yesterday: 0c",
    ]
    # reagents that are held are not bought again (spec 07 section 6)
    for to_buy, words in {
        700: "reagents up to 7s",
        30: "missing reagents up to 30c",
        0: "you hold the reagents",
    }.items():
        held = {**fresh, "crafts": [{**PLAN["crafts"][0], "to_buy": to_buy}]}
        text = engine.briefing_text("bob", held, 0, {}, NAMES_OF)
        assert f"- 1 x Bolt: {words}, list at 9s 90c" in text.splitlines()
    # Horde is 75 minutes old: its craft, its sale and the route that sells there go
    one = _plan_at(h111=74, h114=75)
    stale = engine.stale_houses(one, NOW)
    assert stale == {114: 75.0}
    assert engine.briefing_text("bob", one, 0, stale, NAMES_OF).splitlines() == [
        "**Daily plan for bob**",
        "No limits for Horde: its market data is 75 min old.",
        "__Buy__",
        "- 3 x Wool at or below 1s 20c, list at 3s",
        "__Sell__",
        "- 2 x Hide: list at 50s",
        "Realized profit yesterday: 0c",
    ]
    # nothing new for two days, and a house that never had data: no limit at all
    old = _plan_at(h111=2 * 1440 + 5, h114=6 * 60, h117=None)
    stale = engine.stale_houses(old, NOW)
    assert engine.briefing_text("bob", old, 1500, stale, NAMES_OF).splitlines() == [
        "**Daily plan for bob**",
        "No limits for Alliance: its market data is 2 days old.",
        "No limits for Horde: its market data is 6 h old.",
        "No limits for Blackwater: it has no market data yet.",
        "Realized profit yesterday: 15s",
    ]


@pytest.mark.db
def test_a_briefing_from_old_snapshots_says_so(two: Two) -> None:  # noqa: F811
    """The briefing is built by the api timer, also while the worker is stopped: with no
    snapshot for two days it must not send limits as if they were fresh."""
    a, _, db = two
    _send(a, "PUT", "/api/settings", {"budget": 10_000_000, "time_zone": "UTC"}, 200)
    db.execute("UPDATE app_user SET last_seen_at = now() WHERE username = 'admin'")
    newest = db.execute("SELECT max(ts) FROM snapshot WHERE house_id = 111").fetchone()
    assert newest is not None and newest[0] is not None
    at = (newest[0] + timedelta(minutes=30)).replace(second=0, microsecond=0)
    _send(a, "PUT", "/api/settings", {"briefing_times": [at.strftime("%H:%M")]}, 200)

    def briefing(now: datetime) -> str:
        assert engine.run_briefings(db, HOUSES, now, channels=EVERYONE) == 1
        row = db.execute(
            "SELECT payload->>'text' FROM alert_event WHERE kind = 'briefing'"
            " ORDER BY event_id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        return str(row[0])

    text = briefing(at + timedelta(minutes=1))  # the data is half an hour old
    assert "__Buy__" in text and "No limits for Alliance" not in text, text
    text = briefing(at + timedelta(days=2, minutes=1))  # the same data, two days later
    assert "No limits for Alliance: its market data is 2 days old." in text, text
    assert "__Buy__" not in text and "at or below" not in text and "list at" not in text, text


# ------------------------------------------------------------------ answer Q10


@pytest.mark.db
def test_the_digest_waits_for_the_end_of_the_quiet_hours(
    two: Two,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The user's answer Q10: the digest respects the quiet hours as the rules do. None
    is stored or sent during them; the first one after them lists what came meanwhile."""
    a, _, db = two
    quiet = {"start": "20:00", "end": "08:00"}  # NOW is 20:05 UTC
    _send(
        a,
        "PUT",
        "/api/settings",
        {"digest": True, "digest_min_profit": 0, "digest_min_confidence": 0}
        | {"time_zone": "UTC", "quiet_hours": quiet},
        200,
    )
    db.execute("UPDATE app_user SET last_seen_at = now() WHERE username = 'admin'")
    opps: list[r.Opp] = [_opp("A")]
    monkeypatch.setattr(engine, "load_opportunities", lambda conn, uid: tuple(opps))
    insert = "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, %s, %s, %s)"

    def digests() -> list[list[str]]:
        rows = db.execute(
            "SELECT payload->'items' FROM alert_event WHERE kind = 'digest' ORDER BY event_id"
        ).fetchall()
        return [[x["name"] for x in items] for (items,) in rows]

    assert engine.run_digests(db, HOUSES, NOW, channels=EVERYONE) == 0 and digests() == []
    night = NOW + timedelta(hours=6)  # 02:05: a new snapshot brings B
    db.execute(insert, ("auctions", night, night))
    opps.append(_opp("B", sku=2))
    assert engine.run_digests(db, HOUSES, night, channels=EVERYONE) == 0 and digests() == []
    morning = NOW + timedelta(hours=12)  # 08:05: the quiet hours are over
    db.execute(insert, ("auctions", morning, morning))
    assert engine.run_digests(db, HOUSES, morning, channels=EVERYONE) == 1
    assert digests() == [["Thing A", "Thing B"]]


# ------------------------------------------------------------------ collector_stale


def _snap(db: psycopg.Connection, house: int, kind: str, ts: datetime, done: bool = True) -> None:
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, n_rows, bytes, processed_at)"
        " VALUES (%s, %s, %s, 10, 1000, %s)",
        (house, kind, ts, ts if done else None),
    )


def _stale_views(a: TestClient, db: psycopg.Connection, now: datetime) -> dict[str, Any]:
    """Every place that says whether the collector is stale, with house 111 configured."""
    st = a.app.state  # type: ignore[attr-defined]
    settings = Settings(**{**st.settings.__dict__, "houses": (111,), "alert_timer": False})
    db.execute("DELETE FROM alert_state; DELETE FROM alert_event")
    timer.tick(st.pool, settings, now, NOBODY)
    with TestClient(create_app(settings, pool=st.pool), base_url=BASE) as c:
        health = c.get("/api/health").json()
    status = fah_status.gather(db, settings)
    return {
        "alert": sorted(
            x["subject"] for x in engine.active_builtin(db) if x["kind"] == "collector_stale"
        ),
        "poller": sorted(poller.collector_stale(db, (111,), now).streams),
        "health": health["stale_streams"],
        "health_flags": (health["ok"], health["collector_stale"]),
        "status": status["stale_streams"],
        "status_flag": status["collector_stale"],
        "status_text": next(
            x for x in fah_status.render(status).splitlines() if x.startswith("collector_stale")
        ),
    }


@pytest.mark.db
def test_health_status_and_the_poller_agree_with_the_alert_on_stale(
    two: Two,  # noqa: F811
) -> None:
    """Spec 01 section 2: a stream is `collector_stale` when its newest processed
    snapshot is 100 minutes old or older, or when it has none. The alert rule, the
    poller, `/api/health` and `fah status` name the same streams."""
    a, _, db = two
    now = datetime.now(UTC)
    fresh, old = now - timedelta(minutes=5), now - timedelta(hours=6)

    def same(v: dict[str, Any], streams: list[str]) -> None:
        assert v["alert"] == v["poller"] == v["health"] == v["status"] == streams, v
        assert v["health_flags"] == (not streams, bool(streams)), v
        assert v["status_flag"] is bool(streams), v

    # every stream of the configured house is fresh: nothing is stale
    db.execute("DELETE FROM snapshot")
    _snap(db, 111, "auctions", fresh)
    _snap(db, 111, "commodities", fresh)
    v = _stale_views(a, db, now)
    same(v, [])
    assert v["status_text"] == "collector_stale: False"

    # (a) one stream stuck for six hours, the other fresh
    db.execute("DELETE FROM snapshot")
    _snap(db, 111, "auctions", fresh)
    _snap(db, 111, "commodities", old)
    v = _stale_views(a, db, now)
    same(v, ["111:commodities"])
    assert v["status_text"] == "collector_stale: True (111/commodities)"

    # (b) both streams fetched five minutes ago, but nothing processed for six hours
    db.execute("DELETE FROM snapshot")
    for kind in ("auctions", "commodities"):
        _snap(db, 111, kind, old)
        _snap(db, 111, kind, fresh, done=False)
    same(_stale_views(a, db, now), ["111:auctions", "111:commodities"])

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
    same(_stale_views(a, db, now), ["111:auctions", "111:commodities"])

    # no processed snapshot at all
    db.execute("DELETE FROM snapshot")
    same(_stale_views(a, db, now), ["111:auctions", "111:commodities"])


def test_a_stream_is_stale_at_exactly_100_minutes() -> None:
    """Spec 01 section 2, the worked example: 100 minutes old is stale, 99 is not, a
    stream without a processed snapshot is. The poller's limit is the rule's."""
    now = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)
    newest = {
        "111:auctions": now - timedelta(minutes=100),
        "111:commodities": now - timedelta(minutes=99, seconds=59),
        "114:auctions": None,
        "114:commodities": now - timedelta(minutes=101),
    }
    assert r.stale_streams(newest, now) == {
        "111:auctions": 100.0,
        "114:auctions": None,
        "114:commodities": 101.0,
    }
    state = r.SystemState(now, newest, None, {}, {})
    assert sorted(r.builtin_conditions("collector_stale", state)) == [
        "111:auctions",
        "114:auctions",
        "114:commodities",
    ]
    assert timedelta(minutes=r.STALE_MINUTES) == poller.STALE_AFTER


# ------------------------------------------------------------------ retention_refused


def test_a_refused_retention_is_a_built_in_condition() -> None:
    """Spec 10 section 5: one subject per refused piece; nothing while the newest
    `hourly_retention` diagnostic is fine."""
    now = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)
    fine = r.SystemState(now, {}, None, {}, {})
    assert r.builtin_conditions("retention_refused", fine) == {}
    why = "no daily rows for house/day 111/2026-10-05"
    held = r.SystemState(now, {}, None, {}, {}, {"sku_hour_20261005": why})
    assert r.builtin_conditions("retention_refused", held) == {
        "sku_hour_20261005": {"piece": "sku_hour_20261005", "why": why}
    }
    event = ch.Event(1, "retention_refused", {"piece": "sku_hour_20261005", "why": why})
    text = ch.line(event, "", {})
    assert text == (
        "**Retention refused**: the daily maintenance did not drop sku\\_hour\\_20261005:"
        " no daily rows for house/day 111/2026-10-05. No newer piece is dropped before it"
    )


def _retention(db: psycopg.Connection, refused: dict[str, list[str]], at: datetime) -> None:
    db.execute(
        "INSERT INTO diagnostic (name, run_at, ok, result) VALUES ('hourly_retention', %s, %s, %s)",
        (at, not refused, psycopg.types.json.Jsonb({"dropped": [], "refused": refused})),
    )


@pytest.mark.db
def test_a_refused_hourly_retention_alerts_the_admins(two: Two) -> None:  # noqa: F811
    """The daily maintenance stores the diagnostic `hourly_retention` with `ok` false
    when it could not drop a piece. Until P15 nothing but a mark on the System page said
    so. Now a built-in rule fires once per refused piece, to the admins only."""
    a, b, db = two
    st = a.app.state  # type: ignore[attr-defined]
    admins, bob = ch.FakeChannel(), ch.FakeChannel()
    channels = ch.Channels(admins, {"bob": bob})
    day = timedelta(days=1)

    def events() -> list[tuple[str, int | None, bool | None]]:
        return db.execute(
            "SELECT subject, user_id, delivered FROM alert_event WHERE kind = 'retention_refused'"
            " ORDER BY event_id"
        ).fetchall()

    assert "retention_refused" in [x["kind"] for x in _get(a, "/api/alerts")["builtin"]]
    db.execute("DELETE FROM alert_event")
    _retention(db, {}, NOW - 2 * day)
    timer.tick(st.pool, st.settings, NOW - 2 * day, channels)
    assert events() == []

    _retention(db, {"sku_hour_20261005": ["111/2026-10-05", "114/2026-10-06"]}, NOW - day)
    timer.tick(st.pool, st.settings, NOW - day, channels)
    assert events() == [("sku_hour_20261005", None, True)]
    assert bob.sent == [] and [x for x in admins.sent if "Retention" in x] == [
        "**Retention refused**: the daily maintenance did not drop sku\\_hour\\_20261005:"
        " no daily rows for house/day 111/2026-10-05, 114/2026-10-06. No newer piece is"
        " dropped before it"
    ]
    active = [x for x in _get(a, "/api/alerts/events")["active"] if x["kind"] != "collector_stale"]
    assert [(x["kind"], x["subject"]) for x in active] == [
        ("retention_refused", "sku_hour_20261005")
    ]
    assert _get(b, "/api/alerts/events")["active"] == []  # not an admin

    # the same piece refused again the next day: no second alert
    _retention(db, {"sku_hour_20261005": ["111/2026-10-05"]}, NOW)
    timer.tick(st.pool, st.settings, NOW, channels)
    assert len(events()) == 1

    # dropped at last, then another piece is held by a lock: the rule fires again
    _retention(db, {}, NOW + day)
    timer.tick(st.pool, st.settings, NOW + day, channels)
    assert len(events()) == 1 and not [
        x for x in engine.active_builtin(db) if x["kind"] == "retention_refused"
    ]
    _retention(db, {"sku_hour_20261012": ["no lock within 10s"]}, NOW + 2 * day)
    timer.tick(st.pool, st.settings, NOW + 2 * day, channels)
    assert [x[0] for x in events()] == ["sku_hour_20261005", "sku_hour_20261012"]
    assert admins.sent[-1].endswith(
        "did not drop sku\\_hour\\_20261012: no lock within 10s. No newer piece is dropped"
        " before it"
    )


# ------------------------------------------------------------------ the "to check" list


def _another_snapshot(db: psycopg.Connection, ts: datetime) -> None:
    """A new processed snapshot, so that the worker's hook evaluates the user rules."""
    _snap(db, 111, "commodities", ts)


@pytest.mark.db
def test_a_rule_deleted_during_the_evaluation_does_not_stop_the_users_other_rules(
    two: Two,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The user deletes a rule while the worker evaluates it: storing its state hit a
    foreign key, the error ended the user's evaluation, and the rules after it waited
    for the next snapshot."""
    a, _, db = two
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    first, second = _price_rule(a), _price_rule(a)
    real = engine.user_state

    def state_then_delete(*args: Any, **kw: Any) -> Any:
        state = real(*args, **kw)
        db.execute("DELETE FROM alert_rule WHERE rule_id = %s", (first,))
        return state

    monkeypatch.setattr(engine, "user_state", state_then_delete)
    out = engine.run_user_rules(db, HOUSES, NOW, channels=NOBODY)
    assert (out["failed"], out["fired"]) == (0, 1), out
    assert db.execute("SELECT rule_id FROM alert_event").fetchall() == [(second,)]


@pytest.mark.db
def test_a_users_evaluation_that_fails_twice_reaches_job_failed(
    two: Two,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One user's rules raise at every snapshot. The `alerts` job said `ok` each time
    (the failure was only counted in its detail), so the built-in `job_failed` never
    told the admins. The other users' rules are still evaluated."""
    a, b, db = two
    st = a.app.state  # type: ignore[attr-defined]
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    _price_rule(a)
    _price_rule(b)
    bob = db.execute("SELECT user_id FROM app_user WHERE username = 'bob'").fetchone()
    assert bob is not None
    real = engine.user_state

    def broken_for_bob(conn: psycopg.Connection, uid: int, rules: Any) -> Any:
        if uid == bob[0]:
            raise RuntimeError("broken state")
        return real(conn, uid, rules)

    monkeypatch.setattr(engine, "user_state", broken_for_bob)
    db.execute("DELETE FROM job_run WHERE job = 'alerts'")
    out = engine.after_snapshot(db, st.settings, NOW, NOBODY)
    assert (out["failed"], out["fired"]) == (1, 1), out
    assert db.execute("SELECT status, error FROM job_run WHERE job = 'alerts'").fetchall() == [
        ("failed", "EvaluationError: the rules of 1 user could not be evaluated")
    ]
    assert "alerts" not in engine.system_state(db, st.settings, NOW).failed_jobs  # once
    # the evaluation is not repeated before the next snapshot
    assert "failed" not in engine.after_snapshot(db, st.settings, NOW, NOBODY)
    _another_snapshot(db, datetime.now(UTC))
    assert engine.after_snapshot(db, st.settings, NOW + timedelta(hours=1), NOBODY)["failed"] == 1
    failed = engine.system_state(db, st.settings, NOW + timedelta(hours=1)).failed_jobs
    assert failed["alerts"] == "EvaluationError: the rules of 1 user could not be evaluated"


def test_a_429_without_a_usable_wait_does_not_raise() -> None:
    """Discord answers 429 with `retry_after` in seconds. A null, a text, a negative
    number or a body that is no object raised (`TypeError`, or `ValueError` from the
    sleep), the delivery rolled back and no try was counted."""
    for body, waited in [
        ({"retry_after": None}, 1.0),
        ({"retry_after": "soon"}, 1.0),
        ({"retry_after": "NaN"}, 1.0),
        ({"message": "slow down"}, 1.0),
        ([1, 2], 1.0),
        ({"retry_after": -5}, 0.0),
        ({"retry_after": 0.25}, 0.25),
        ({"retry_after": 120}, 30.0),
    ]:
        d, calls, sleeps = _discord([httpx.Response(429, json=body), httpx.Response(204)])
        assert d.send("x") is True and len(calls) == 2, body
        assert sleeps == [waited], (body, sleeps)
    d, _, sleeps = _discord([httpx.Response(429, text="<html>"), httpx.Response(204)])
    assert d.send("x") is True and sleeps == [1.0]


def test_a_house_of_a_rule_is_a_whole_number() -> None:
    """`house_id: 111.0` was accepted and stored as `111.0`, the one number of a rule
    that was not checked to be an integer."""
    ok = r.validate("price_below", {"house_id": 111, "sku_id": 7, "price": 5}, HOUSES)
    assert ok["house_id"] == 111 and type(ok["house_id"]) is int
    for wrong in (111.0, "111", True, 999, None):
        with pytest.raises(r.RuleError, match="house_id must be one of 111, 114, 117"):
            r.validate("price_below", {"house_id": wrong, "sku_id": 7, "price": 5}, HOUSES)
    with pytest.raises(r.RuleError, match="house_id"):
        r.validate("position", {"house_id": 111.0, "sku_id": 7, "loss_pct": 10}, HOUSES)


def test_an_opportunity_at_the_levels_of_its_rule_fires() -> None:
    """Spec 09 section 4, the rule table: "at or over the given levels" (it said "over";
    the code and the page's "or more" were right)."""
    rule = r.Rule(1, 5, "opportunity", {"min_profit": 10_000, "min_confidence": 0.6})

    def opp(key: str, profit: int, conf: float) -> r.Opp:
        return r.Opp(key, "dip", 3041, "Thing", 111, 111, 7, 4, 900, 1500, profit, conf)

    state = r.UserState(
        market={},
        opportunities=(
            opp("at", 10_000, 0.6),
            opp("poor", 9_999, 0.6),
            opp("unsure", 10_000, 0.59),
        ),
    )
    assert sorted(r.conditions(rule, state)) == ["at"]
