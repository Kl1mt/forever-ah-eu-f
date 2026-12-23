"""Spec 11 sections 4 and 5: the track record in the advice, and the tuning rule."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg.types.range import Range

from fah.backtest import runner, track, tune
from fah.backtest.decide import STRATEGIES
from fah.db.migrate import migrate
from fah.strategy import personal
from fah.strategy import strategies as st
from fah.strategy.planner import House, Reject, SellStats, confidence
from fah.strategy.settings import StrategySettings
from fah.strategy.strategies import Opportunity


def group(strategy: str, tier: str | None, closed: int, hits: int, roi: float | None) -> Any:
    return {
        "strategy": strategy, "tier": tier, "closed": closed, "hits": hits, "roi": roi, "open": 2,
    }  # fmt: skip


GROUPS = [
    group("dip", "A", 40, 12, -0.02),
    group("dip", "B", 29, 0, -0.5),
    group("route", "A", 60, 45, 0.3),
    group("route", "B", 30, 9, 0.01),
    group("vendor", None, 90, 90, 0.07),
]


def test_factors_from_the_test_part() -> None:
    f = track.factors(GROUPS)
    assert set(f) == {"dip:A", "dip:B", "route:A", "route:B"}  # a vendor flip has no risk
    assert f["dip:A"]["off"] and f["dip:A"]["factor"] == pytest.approx(0.5)  # 0.3 / 0.6
    assert not f["dip:B"]["off"] and f["dip:B"]["factor"] == 1.0  # 29 trades: too few
    assert f["route:A"]["factor"] == pytest.approx(1.2)  # 0.75 / 0.6 = 1.25, clipped
    assert f["route:B"]["factor"] == pytest.approx(0.5) and not f["route:B"]["off"]


def _settings(profile: str = "balanced", home: int = 111) -> StrategySettings:
    stored = {"111": {"balanced": {"run_id": 1, "factors": track.factors(GROUPS)}}}
    return StrategySettings.from_rows(
        {"track_record": stored, "profile": profile, "home_house": home}
    )


def test_the_setting_is_read_per_home_house_and_profile() -> None:
    s = _settings()
    assert s.track_factor("route", "A") == pytest.approx(1.2)
    assert s.track_factor("dip", "A") == 0  # switched off
    assert s.track_factor("cycle", "A") == 1.0
    assert _settings("aggressive").track == () and _settings(home=114).track == ()
    for bad in (None, 3, "x", {"111": 1}, {"111": {"balanced": {"factors": {"dip:A": 1}}}}):
        assert StrategySettings.from_rows({"track_record": bad}).track == ()


STATS = SellStats(
    tier="A", fv=1_000, fv_cons=961, vol=0.08, days_seen=14, sold_per_day=100.0, slope_7d=0.01,
    sold_qty_7d=100, sold_certain_qty_7d=100,
)  # fmt: skip
BOOK = [(600, 30), (700, 15), (900, 40), (1000, 200)]
HOUSE = House(111, 500, 1)
BW = House(117, 500, 1)


def test_the_track_record_in_a_plan() -> None:
    plain = StrategySettings()
    a = st.route(1, BOOK, HOUSE, [], STATS, BW, 225, plain)
    b = st.route(1, BOOK, HOUSE, [], replace(STATS, days_seen=7), BW, 225, _settings())
    assert isinstance(a, Opportunity) and isinstance(b, Opportunity)
    assert a.confidence == pytest.approx(1.0) and a.details["tier"] == "A"
    assert b.confidence == pytest.approx(0.5 * 1.2)
    assert isinstance(
        st.dip(1, BOOK, STATS, HOUSE, 225, replace(plain, min_profit=5_000)), Opportunity
    )
    off = st.dip(1, BOOK, STATS, HOUSE, 225, replace(_settings(), min_profit=5_000))
    assert isinstance(off, Reject) and off.reason == st.SWITCHED_OFF


def test_confidence_is_at_most_one() -> None:
    assert confidence(14, "A", 10, 10, 0.05, True, 1.2) == 1.0
    assert confidence(7, "A", 10, 10, 0.05, True, 1.2) == pytest.approx(0.6)


def test_a_craft_gets_the_record_of_the_users_profile() -> None:
    o = Opportunity("craft", 111, 111, 5, 5, 120, 10_000, 599, 20_000, 1_500, 2.0, 1, 0.5, 0.3)
    s = StrategySettings()
    assert personal.craft_for(o, "A", s) is o
    r = personal.craft_for(o, "A", replace(s, track=(("craft:A", 0.8),)))
    assert r is not None
    assert r.confidence == pytest.approx(0.4) and r.score == pytest.approx(0.24)
    assert personal.craft_for(o, "A", replace(s, track=(("craft:A", 0.0),))) is None


def _run(
    conn: psycopg.Connection, groups: list[Any], *, prelim: bool = False, **params: Any
) -> int:
    p = {
        "profile": "balanced", "changed": {}, "strategies": list(STRATEGIES), "home": 111,
        "budget": 1_000_000, "certain_only": False, "own_recipes": False,
        "simulator": track.SIM_VERSION, **params,
    }  # fmt: skip
    p = {k: v for k, v in p.items() if v is not None}
    span = Range(datetime(2026, 12, 15, tzinfo=UTC), datetime(2027, 1, 6, tzinfo=UTC), "[]")
    metrics = {
        "days": 8.0 if prelim else 22.0, "preliminary": prelim,
        "parts": {"test": {"groups": groups}},
    }  # fmt: skip
    row = conn.execute(
        "INSERT INTO backtest_run (params, span, metrics, status, finished_at, pipeline_version)"
        " VALUES (%s, %s, %s, 'ok', now(), 4) RETURNING run_id",
        (Jsonb(p), span, Jsonb(metrics)),
    ).fetchone()
    assert row is not None
    return int(row[0])


@pytest.mark.db
def test_only_standard_runs_of_the_current_simulator_count(db: psycopg.Connection) -> None:
    migrate(db)
    assert track.latest(db, 111) == {}
    good = _run(db, GROUPS, simulator=None)  # stored before the version was: own_recipes says 2
    _run(db, [], changed={"competition": 2.0})
    _run(db, [], certain_only=True)
    _run(db, [], strategies=["dip", "route"])
    _run(db, [], simulator=1)
    _run(db, [], simulator=None, own_recipes=None)  # the runs that ignored cooldowns
    _run(db, [], home=114)
    found = track.latest(db, 111)
    assert {p: r["run_id"] for p, r in found.items()} == {"balanced": good}
    rows = track.of_rows(found["balanced"])
    assert rows["route:A"]["hits"] == 45 and rows["route:A"]["enough"] is True
    assert rows["dip:B"]["enough"] is False and rows["vendor:-"]["closed"] == 90


@pytest.mark.db
def test_a_preliminary_run_sets_nothing(db: psycopg.Connection) -> None:
    migrate(db)
    _run(db, GROUPS, prelim=True)
    assert track.apply(db, 111) == [] and track.stored(db) == {}
    _run(db, GROUPS)
    _run(db, GROUPS, prelim=True, profile="aggressive")
    assert track.apply(db, 111) == ["balanced"]
    rows: dict[str, Any] = dict(db.execute("SELECT key, value FROM setting").fetchall())
    s = StrategySettings.from_rows(rows)
    assert s.track_factor("dip", "A") == 0 and s.track_factor("route", "A") == pytest.approx(1.2)
    # a backtest measures every strategy, whatever the runs before it found
    assert runner.run_settings(db, 111, 1_000_000, runner.RunSpec("balanced")).track == ()
    assert track.clear(db) is True and track.clear(db) is False


# -- tuning --------------------------------------------------------------------------------


def part(gain: int, closed: int = 50) -> dict[str, Any]:
    return {"profit": gain + 5, "unrealized": -5, "closed": closed}


def outcome(value: float, a: int, b: int, *, default: bool = False, closed: int = 50) -> Any:
    return tune.Outcome("competition", value, default, part(a, closed), part(b, closed))


def test_a_setting_changes_only_when_better_on_both_parts() -> None:
    base = outcome(1.5, 100, 100, default=True)
    c = tune.choose([outcome(1.0, 90, 300), base, outcome(2.0, 120, 110)], False)
    assert c.change and c.value == 2.0
    # better on the tuning part only; the value best on the test part is not looked at
    c = tune.choose([outcome(1.0, 90, 300), base, outcome(2.0, 120, 100)], False)
    assert not c.change and "not on the test part" in c.why
    c = tune.choose([base, outcome(2.0, 100, 500)], False)
    assert not c.change and "default is the best" in c.why
    c = tune.choose([base, outcome(2.0, 120, 110, closed=29)], False)
    assert not c.change and "29 closed trades" in c.why
    c = tune.choose([base, outcome(2.0, 120, 110)], True)
    assert not c.change and "under 21 days" in c.why


def test_the_measured_fill_share() -> None:
    groups = [
        {"strategy": "route", "orders": 30, "fill_share": 0.9},
        {"strategy": "dip", "orders": 10, "fill_share": 0.5},
        {"strategy": "vendor", "orders": 500, "fill_share": 0.04},
        {"strategy": "cycle", "orders": 0, "fill_share": None},
    ]
    share, n = tune.measured_fill(groups)
    assert share == pytest.approx(0.8) and n == 40
    assert tune.choose_fill(0.6, groups, False).value == 0.8
    assert tune.choose_fill(0.6, groups, True).change is False
    assert tune.choose_fill(0.6, groups[2:], False).why == "no orders on the tuning part"
