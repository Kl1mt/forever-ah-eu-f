"""P15 code review, area G2 (alerts) and finding l-3: one test per finding, taken from the
reviewers' reproductions. No test sends to a real webhook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.alerts import engine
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
