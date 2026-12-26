"""P08 task 5: the generation job against the database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.db.jobs import job
from fah.db.migrate import migrate
from fah.strategy import generate
from fah.strategy import strategies as st
from fah.strategy.settings import StrategySettings

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 16, 20, 5, tzinfo=UTC)
SNAP = datetime(2026, 12, 16, 20, 3, tzinfo=UTC)

GOOD = {
    "tier": "A",
    "fv": 1_000,
    "fv_cons": 961,
    "vol": 0.08,
    "slope_7d": 0.01,
    "sold_per_day": 400.0,
    "days_seen": 14,
}
BOOK = [(600, 30), (700, 30), (1_000, 200)]


def _seed(db: psycopg.Connection) -> None:
    migrate(db)
    db.execute(
        "INSERT INTO user_setting (user_id, key, value)"
        " VALUES (1, 'risk_profile', %s), (1, 'budget', %s)",
        (Jsonb("balanced"), Jsonb(0)),
    )
    for h in (111, 114, 117):
        db.execute(
            "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
            " VALUES (%s, 'auctions', %s, %s)",
            (h, SNAP, SNAP),
        )
    # sku 1: eligible dip on 111; 2: tier D; 3: falling knife; 4: few days; 5: vendor flip;
    # 6: eligible on Blackwater, cheap on 111 (route 111 -> 117)
    items = [(1, 225), (2, 225), (3, 225), (4, 225), (5, 5_000), (6, 225)]
    for item_id, vs in items:
        db.execute(
            "INSERT INTO item (item_id, name, vendor_sell, class_id) VALUES (%s, %s, %s, 7)",
            (item_id, f"Item {item_id}", vs),
        )
        db.execute("INSERT INTO sku (sku_id, item_id) VALUES (%s, %s)", (item_id, item_id))
    stats: list[tuple[int, int, dict[str, Any]]] = [
        (111, 1, GOOD),
        (111, 2, {**GOOD, "tier": "D"}),
        (111, 3, {**GOOD, "slope_7d": -0.08}),
        (111, 4, {**GOOD, "days_seen": 3}),
        (117, 6, {**GOOD, "fv": 3_000, "fv_cons": 2_900}),
    ]
    for h, sku, s in stats:
        db.execute(
            "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons, vol,"
            " slope_7d, sold_per_day, days_seen)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                h,
                sku,
                NOW,
                SNAP,
                s["tier"],
                s["fv"],
                s["fv_cons"],
                s["vol"],
                s["slope_7d"],
                s["sold_per_day"],
                s["days_seen"],
            ),
        )
    books: list[tuple[int, int, list[tuple[int, int]]]] = [
        (111, 1, BOOK),
        (111, 2, BOOK),
        (111, 3, BOOK),
        (111, 4, BOOK),
        (111, 5, [(1_000, 10), (6_000, 5)]),
        (114, 5, [(1_000, 10)]),
        (111, 6, [(1_200, 20)]),
        (117, 6, [(3_100, 5)]),
    ]
    for h, sku, book in books:
        for p, q in book:
            db.execute(
                "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
                " VALUES (%s, 'auctions', %s, %s, %s, 1)",
                (h, sku, p, q),
            )


def _active(db: psycopg.Connection, profile: str = "balanced") -> list[tuple[Any, ...]]:
    return db.execute(
        "SELECT strategy, buy_house, sell_house, sku_id, qty FROM opportunity WHERE active"
        " AND (profile IS NULL OR profile = %s) ORDER BY strategy, sku_id",
        (profile,),
    ).fetchall()


def test_no_vendor_flip_with_an_item_no_vendor_takes(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 01 section 6: the sell price in the data stays, for the deposit."""
    _seed(db)
    monkeypatch.setattr(generate, "VENDOR_REFUSES", {5: "sku 5's item"})
    d = generate.run_house(db, 111, NOW)
    assert d["emitted"]["balanced"] == {"dip": 1, "route": 1}
    info = generate.load_items(db, {1, 5})
    assert not info[5].vendor_buys and info[5].vendor_sell and info[1].vendor_buys


def test_nothing_is_resold_for_more_than_a_vendor_asks(db: psycopg.Connection) -> None:
    """Spec 01 section 6: as a dip, cycle or route; a vendor flip still counts."""
    _seed(db)
    dip = st.Opportunity(
        strategy="dip", buy_house=111, sell_house=111, sku_id=1, qty=1, max_buy_price=1,
        buy_cost=1, sell_price=1, exp_profit=1, cons_profit=1, roi=1.0, days_to_sell=1.0,
        confidence=1.0, score=1.0,
    )  # fmt: skip
    settings = StrategySettings()
    plan = generate.Replanner(db, NOW).replan(dip, None, settings)
    assert plan is not None
    db.execute(
        "INSERT INTO vendor_item (item_id, price)"
        " SELECT DISTINCT item_id, %s FROM sku WHERE sku_id = ANY(%s)",
        (plan.sell_price + 1, [1]),
    )
    assert generate.Replanner(db, NOW).replan(dip, None, settings) == plan  # under the vendor
    db.execute("UPDATE vendor_item SET price = %s", (plan.sell_price,))
    assert generate.Replanner(db, NOW).replan(dip, None, settings) is None
    db.execute(
        "INSERT INTO vendor_item (item_id, price)"
        " SELECT DISTINCT item_id, 10 FROM sku WHERE sku_id = ANY(%s)",
        ([5, 6],),
    )
    d = generate.run_house(db, 111, NOW)
    assert d["emitted"]["balanced"] == {"vendor": 1}


def test_generation_rules_and_replace(db: psycopg.Connection) -> None:
    _seed(db)
    assert generate.generation_due(db, 111)
    d = generate.run_house(db, 111, NOW)
    # every profile, no budget; the vendor flip is stored once for all of them
    assert d["homes"] == [111] and d["rows"] == 7
    for p in ("conservative", "balanced", "aggressive"):
        assert d["emitted"][p] == {"dip": 1, "vendor": 1, "route": 1}
        assert _active(db, p) == [
            ("dip", 111, 111, 1, 60),
            ("route", 111, 117, 6, 20),
            ("vendor", 111, 111, 5, 10),
        ]
    assert db.execute(
        "SELECT count(*) FROM opportunity WHERE active AND strategy = 'vendor' AND profile IS NULL"
    ).fetchone() == (1,)
    rej = d["rejects"]
    assert rej["dip: falling knife"] == 1
    assert rej["dip: fewer than 5 days seen"] == 1
    # tier D is not loaded at all (not allowed by any profile)
    # Blackwater: vendor flips there; the route is regenerated, not duplicated
    generate.run_house(db, 117, NOW)
    assert db.execute(
        "SELECT count(*) FROM opportunity WHERE active AND strategy = 'route'"
    ).fetchone() == (3,)
    # the other faction's house: nothing
    d114 = generate.run_house(db, 114, NOW)
    assert d114["emitted"] == {} and d114["homes"] == []
    # a second run on 111 replaces its set
    n_before = db.execute("SELECT count(*) FROM opportunity").fetchone()
    generate.run_house(db, 111, NOW + timedelta(hours=1))
    assert len(_active(db)) == 3
    total = db.execute("SELECT count(*) FROM opportunity").fetchone()
    assert n_before is not None and total is not None and total[0] == n_before[0] + 7
    # the job only runs again after a newer snapshot
    with job(db, "opportunities") as jr:
        jr.detail = generate.run_house(db, 111, NOW)
    assert not generate.generation_due(db, 111)


def test_first_seen_is_carried_over_by_the_next_run(db: psycopg.Connection) -> None:
    """A recommendation keeps the time it first appeared while every run replaces its
    row; one that was absent for a run is new again (spec 02, `opportunity.first_seen`)."""

    def seen() -> dict[tuple[Any, ...], Any]:
        return {
            (r[0], r[1], r[2]): (r[3], r[4])
            for r in db.execute(
                "SELECT strategy, sku_id, profile, coalesce(first_seen, generated_at),"
                " generated_at FROM opportunity WHERE active"
            ).fetchall()
        }

    _seed(db)
    generate.run_house(db, 111, NOW)
    first = seen()
    assert len(first) == 7 and all(fs == NOW and g == NOW for fs, g in first.values())
    later = NOW + timedelta(hours=1)
    generate.run_house(db, 111, later)
    assert seen() == {k: (NOW, later) for k in first}
    # the dip is gone for one run (no row to carry from), then back: new again
    db.execute("UPDATE opportunity SET active = false WHERE active AND strategy = 'dip'")
    again = NOW + timedelta(hours=2)
    generate.run_house(db, 111, again)
    assert seen() == {k: (again if k[0] == "dip" else NOW, again) for k in first}


def test_a_route_to_blackwater_is_priced_with_its_cut_and_deposit(db: psycopg.Connection) -> None:
    """P15 D1-3: the suite passed with cut 5% and deposit multiplier 1 loaded for every
    house. The route of the seed sells 20 units of sku 6 on Blackwater at 3,000 (spec 05
    sections 1, 3 and 8): limit = proceeds(3,000) = 2,550 x 10000 // 11500 = 2,217;
    tau = 10 / 400 days, days to sell 0.0375, q(2 h) = 1 - exp(-2.2222) = 0.8916;
    deposit 225 x 20 x 5% x 5 = 1,125, loss 136.73; net = proceeds(60,000) = 51,000 -
    136.73 = 50,863; profit = 50,863 - 20 x 1,200."""
    _seed(db)
    generate.run_house(db, 111, NOW)
    row = db.execute(
        "SELECT max_buy_price, sell_price, qty, exp_profit, details->'duration',"
        " details->'deposit' FROM opportunity"
        " WHERE active AND strategy = 'route' AND profile = 'balanced'"
    ).fetchone()
    assert row == (2_217, 3_000, 20, 26_863, 120, 1_125)


def test_rows_do_not_depend_on_the_budget(db: psycopg.Connection) -> None:
    """P09B: generation ignores every user's budget; the API sizes per user."""
    _seed(db)
    db.execute(
        "UPDATE user_setting SET value = %s WHERE user_id = 1 AND key = 'budget'", (Jsonb(300_000),)
    )
    generate.run_house(db, 111, NOW)
    assert ("dip", 111, 111, 1, 60) in _active(db, "conservative")


def test_home_houses(db: psycopg.Connection) -> None:
    _seed(db)
    assert generate.home_houses(db) == [111]
    db.execute("INSERT INTO app_user (user_id, username) VALUES (2, 'h'), (3, 'off')")
    db.execute(
        "INSERT INTO user_setting (user_id, key, value) VALUES (2, 'home_house', '114'),"
        " (3, 'home_house', '117')"
    )
    db.execute("UPDATE app_user SET disabled = true WHERE user_id = 3")
    assert generate.home_houses(db) == [111, 114]
    # 114 is now a home house: dip on it, routes 114 <-> Blackwater, vendor flips
    d = generate.run_house(db, 114, NOW)
    assert d["homes"] == [114] and d["emitted"]["balanced"] == {"vendor": 1}


def test_prune(db: psycopg.Connection) -> None:
    _seed(db)
    generate.run_house(db, 111, NOW - timedelta(days=100))
    generate.run_house(db, 111, NOW)
    assert generate.prune(db, NOW) == 7
    assert len(_active(db)) == 3


def test_inactive_opportunities_are_kept_90_days(db: psycopg.Connection) -> None:
    """Spec 02 section 3: "Inactive rows are kept 90 days: they are the record of what
    the tool advised". (P15, area K: tested with 100 days against none; the suite passed
    with 9 and with 99.) Sets generated an hour more and an hour less than 90 days ago:
    the first goes, the second stays."""
    _seed(db)
    old, kept = NOW - timedelta(days=90, hours=1), NOW - timedelta(days=89, hours=23)
    for at in (old, kept, NOW):
        generate.run_house(db, 111, at)

    def left() -> dict[datetime, int]:
        rows = db.execute("SELECT generated_at, count(*) FROM opportunity GROUP BY 1")
        return dict(rows.fetchall())

    before = left()
    assert before[old] > 0 and before[kept] > 0 and before[NOW] > 0
    assert generate.prune(db, NOW) == before[old]
    assert left() == {kept: before[kept], NOW: before[NOW]}
    assert len(_active(db)) == 3  # the newest set is the active one
