"""Alert rules (P11 task 1): each kind fires, does not repeat, re-arms after the condition
clears; quiet hours hold user rules and pass built-in ones."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from fah.alerts import rules as r

HOUSES = (111, 114, 117)


def _market(**kw: Any) -> r.UserState:
    m = r.Market(3041, "Thing", kw.get("min_price"), kw.get("mkt_price"), kw.get("z"))
    return r.UserState(market={(111, 7): m})


def _run(rule: r.Rule, states: list[r.UserState]) -> list[int]:
    """Number of events fired after each state, carrying the active set."""
    active: set[str] = set()
    out = []
    for s in states:
        fired, active = r.step(r.conditions(rule, s), active)
        out.append(len(fired))
    return out


def test_price_below_fires_once_and_rearms() -> None:
    rule = r.Rule(1, 5, "price_below", {"house_id": 111, "sku_id": 7, "price": 100, "field": "min"})
    seq = [_market(min_price=p) for p in (150, 100, 90, 120, 80, None, 70)]
    # 150 no; 100 fires (at or below); 90 still active; 120 clears; 80 fires again;
    # unlisted clears; 70 fires.
    assert _run(rule, seq) == [0, 1, 0, 0, 1, 0, 1]


def test_price_above_uses_the_market_field() -> None:
    rule = r.Rule(
        1, 5, "price_above", {"house_id": 111, "sku_id": 7, "price": 200, "field": "market"}
    )
    seq = [_market(min_price=500, mkt_price=150), _market(min_price=10, mkt_price=210)]
    assert _run(rule, seq) == [0, 1]
    fired, _ = r.step(r.conditions(rule, seq[1]), set())
    assert fired[0][1]["price"] == 210 and fired[0][1]["level"] == 200


def test_z_below_needs_enough_history() -> None:
    rule = r.Rule(1, 5, "z_below", {"house_id": 111, "sku_id": 7, "z": -2.0})
    seq = [_market(z=None), _market(z=-2.5), _market(z=-3.0), _market(z=-1.0), _market(z=-2.1)]
    assert _run(rule, seq) == [0, 1, 0, 0, 1]


def _opp(key: str, profit: int, conf: float, strategy: str = "dip") -> r.Opp:
    return r.Opp(key, strategy, 3041, "Thing", 111, 111, 7, 4, 900, 1500, profit, conf)


def test_opportunity_fires_per_new_opportunity() -> None:
    rule = r.Rule(1, 5, "opportunity", {"min_profit": 10_000, "min_confidence": 0.6})
    s1 = r.UserState(market={}, opportunities=(_opp("a", 20_000, 0.7), _opp("b", 5_000, 0.9)))
    s2 = r.UserState(market={}, opportunities=(_opp("a", 21_000, 0.7), _opp("c", 30_000, 0.8)))
    s3 = r.UserState(market={}, opportunities=(_opp("c", 30_000, 0.8),))
    s4 = r.UserState(market={}, opportunities=(_opp("a", 20_000, 0.7), _opp("c", 30_000, 0.8)))
    assert _run(rule, [s1, s2, s3, s4]) == [1, 1, 0, 1]
    fired, _ = r.step(r.conditions(rule, s1), set())
    assert fired[0][1]["limit"] == 900 and fired[0][1]["cons_profit"] == 20_000
    only_craft = r.Rule(2, 5, "opportunity", {**rule.params, "strategy": "craft"})
    assert r.conditions(only_craft, s1) == {}


def _pos(liq: int | None, regime: str | None = None) -> r.UserState:
    p = r.Position(111, 7, 3041, "Thing", 10, 10_000, liq, regime, 1_300)
    return r.UserState(market={}, positions=(p,))


def test_position_take_profit_stop_loss_and_falling() -> None:
    rule = r.Rule(1, 5, "position", {"gain_pct": 20.0, "loss_pct": 10.0, "falling": True})
    assert sorted(r.conditions(rule, _pos(12_500))) == ["111:7:gain"]
    assert sorted(r.conditions(rule, _pos(9_000))) == ["111:7:loss"]
    assert sorted(r.conditions(rule, _pos(10_500, "falling"))) == ["111:7:falling"]
    assert r.conditions(rule, _pos(None)) == {}
    # 25% gain fires once, stays quiet while it holds, re-arms below 20%
    assert _run(rule, [_pos(12_500), _pos(13_000), _pos(11_000), _pos(12_000)]) == [1, 0, 0, 1]
    other = r.Rule(2, 5, "position", {"house_id": 114, "sku_id": 7, "gain_pct": 1.0})
    assert r.conditions(other, _pos(20_000)) == {}


def test_gain_pct() -> None:
    p = r.Position(111, 7, 1, "x", 1, 10_000, 12_500, None, None)
    assert r.gain_pct(p) == 25.0
    assert r.gain_pct(r.Position(111, 7, 1, "x", 1, 0, 100, None, None)) is None


NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _sys(**kw: Any) -> r.SystemState:
    base: dict[str, Any] = {
        "now": NOW,
        "newest": {"111:auctions": NOW - timedelta(minutes=30)},
        "disk_used_pct": 50.0,
        "drift": {},
        "failed_jobs": {},
    }
    return r.SystemState(**{**base, **kw})


def test_builtin_kinds() -> None:
    stale = _sys(
        newest={
            "111:auctions": NOW - timedelta(minutes=100),
            "114:auctions": None,
            "117:auctions": NOW - timedelta(minutes=99),
        }
    )
    assert sorted(r.builtin_conditions("collector_stale", stale)) == [
        "111:auctions",
        "114:auctions",
    ]
    assert r.builtin_conditions("collector_stale", _sys()) == {}
    assert r.builtin_conditions("disk", _sys(disk_used_pct=80.0)) == {}
    assert r.builtin_conditions("disk", _sys(disk_used_pct=80.5))[""]["used_pct"] == 80.5
    assert r.builtin_conditions("disk", _sys(disk_used_pct=None)) == {}
    assert list(r.builtin_conditions("schema_drift", _sys(drift={"111:auctions": "x"}))) == [
        "111:auctions"
    ]
    assert list(r.builtin_conditions("job_failed", _sys(failed_jobs={"daily": "boom"}))) == [
        "daily"
    ]


def test_stale_after_100_minutes_fires_once_then_rearms() -> None:
    last = NOW
    active: set[str] = set()
    fired_at = []
    for minute in range(0, 240, 5):  # the api timer: every five minutes
        now = NOW + timedelta(minutes=minute)
        if minute == 180:
            last = now  # the worker is back
        s = _sys(now=now, newest={"111:auctions": last})
        fired, active = r.step(r.builtin_conditions("collector_stale", s), active)
        fired_at += [minute] * len(fired)
    assert fired_at == [100]
    assert active == set()


def test_quiet_hours() -> None:
    q = {"start": "23:00", "end": "07:00"}
    tz = "Europe/Berlin"  # UTC+1 in December
    assert r.in_quiet_hours(datetime(2026, 12, 16, 22, 30, tzinfo=UTC), q, tz)  # 23:30
    assert r.in_quiet_hours(datetime(2026, 12, 16, 5, 59, tzinfo=UTC), q, tz)  # 06:59
    assert not r.in_quiet_hours(datetime(2026, 12, 16, 6, 0, tzinfo=UTC), q, tz)  # 07:00
    assert not r.in_quiet_hours(datetime(2026, 12, 16, 12, 0, tzinfo=UTC), q, tz)
    day = {"start": "09:00", "end": "17:00"}
    assert r.in_quiet_hours(datetime(2026, 12, 16, 8, 0, tzinfo=UTC), day, tz)
    assert not r.in_quiet_hours(datetime(2026, 12, 16, 7, 59, tzinfo=UTC), day, tz)
    assert not r.in_quiet_hours(NOW, None, tz)
    assert not r.in_quiet_hours(NOW, {"start": "10:00", "end": "10:00"}, tz)


def test_hold_keeps_user_rules_quiet_and_fires_after() -> None:
    rule = r.Rule(1, 5, "price_below", {"house_id": 111, "sku_id": 7, "price": 100})
    below = r.conditions(rule, _market(min_price=50))
    fired, active = r.step(below, set(), hold=True)
    assert fired == [] and active == set()
    fired, active = r.step(below, active)  # quiet hours over, still below: fires now
    assert len(fired) == 1
    # an active subject that clears during quiet hours re-arms
    _, active = r.step({}, active, hold=True)
    assert active == set()


def test_validate() -> None:
    ok = r.validate("price_below", {"house_id": 111, "sku_id": 7, "price": 5}, HOUSES)
    assert ok == {"house_id": 111, "sku_id": 7, "price": 5, "field": "min"}
    assert r.validate("opportunity", {"min_profit": 0, "min_confidence": 0.5}, HOUSES) == {
        "min_profit": 0,
        "min_confidence": 0.5,
    }
    assert r.validate("position", {"loss_pct": 10, "note": "sl"}, HOUSES) == {
        "loss_pct": 10.0,
        "note": "sl",
    }
    for kind, params in [
        ("collector_stale", {}),
        ("price_below", {"house_id": 999, "sku_id": 7, "price": 5}),
        ("price_below", {"house_id": 111, "sku_id": 7, "price": 1.5}),
        ("price_below", {"house_id": 111, "sku_id": 7, "price": 5, "field": "avg"}),
        ("z_below", {"house_id": 111, "sku_id": 7, "z": "low"}),
        ("opportunity", {"min_profit": 1, "min_confidence": 2}),
        ("position", {}),
        ("position", {"house_id": 111, "gain_pct": 5}),
        ("position", {"falling": "yes"}),
        ("price_below", []),
    ]:
        with pytest.raises(r.RuleError):
            r.validate(kind, params, HOUSES)


def test_an_opportunity_rule_starts_at_1_gold_and_0_6() -> None:
    """Spec 09 section 4: an `opportunity` rule's parameters, "defaults 1 g and 0.6":
    the values the Alerts form starts with and the help text names. (P15, area K: the
    tests pass their own numbers; the suite passed with 2 g.)"""
    assert (r.DEFAULT_OPP_PROFIT, r.DEFAULT_OPP_CONFIDENCE) == (10_000, 0.6)
