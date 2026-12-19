"""P15 code review, area G2 (alerts) and finding l-3: one test per finding, taken from the
reviewers' reproductions. No test sends to a real webhook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.alerts import engine
from fah.alerts import rules as r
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
    assert engine.run_user_rules(db, HOUSES, NOW, webhook=False)["fired"] == 1
    # the same value again changes nothing: the rule keeps holding and does not fire twice
    assert _send(a, "PUT", f"/api/alerts/{rid}", {"enabled": True}, 200)["active"] == 1
    assert engine.run_user_rules(db, HOUSES, NOW, webhook=False)["fired"] == 0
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


@pytest.mark.db
def test_the_rules_of_a_disabled_account_rearm(two: Two) -> None:  # noqa: F811
    """The same for an account that the admin disables and enables again: its rules are
    not evaluated meanwhile, so what held before says nothing about now."""
    _, b, db = two
    db.execute("UPDATE sku_latest SET min_price = 1500, mkt_price = 1800 WHERE sku_id = 1")
    _price_rule(b)
    assert engine.run_user_rules(db, HOUSES, NOW, webhook=False)["fired"] == 1
    db.execute("UPDATE app_user SET disabled = true WHERE username = 'bob'")
    assert engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=1), webhook=False)["fired"] == 0
    db.execute("UPDATE app_user SET disabled = false WHERE username = 'bob'")
    assert engine.run_user_rules(db, HOUSES, NOW + timedelta(hours=2), webhook=False)["fired"] == 1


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
    engine.run_digests(db, HOUSES, ts + timedelta(minutes=2), webhook=False)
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
