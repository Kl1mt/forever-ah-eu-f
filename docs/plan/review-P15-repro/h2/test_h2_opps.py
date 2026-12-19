"""H2 reproductions on /api/opportunities and /api/plan (seeded like tests/test_users.py)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from fah.api import opportunities
from fah.strategy import generate
from tests.test_generate import BOOK, GOOD, NOW, SNAP
from tests.test_users import _get, two  # noqa: F401  (the fixture: admin and bob)

pytestmark = pytest.mark.db


def _insert_opp(db: psycopg.Connection, strategy: str, sku: int, score: float, n: int = 1,
                profile: str | None = "balanced", user_id: int | None = None,
                recipe_id: int | None = None, details: dict[str, Any] | None = None) -> None:
    db.execute(
        "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
        " sku_id, recipe_id, qty, max_buy_price, buy_cost, sell_price, exp_profit, cons_profit,"
        " roi, days_to_sell, confidence, score, details, profile, user_id)"
        " SELECT %s, %s, %s, 111, 111, %s, %s, 10, 100, 1000, 200, 900, 800, 0.9, 1, 1, %s,"
        " %s, %s, %s FROM generate_series(1, %s)",
        (NOW, SNAP, strategy, sku, recipe_id, score, Jsonb(details or {}), profile, user_id, n),
    )


def test_counts_are_of_the_first_1000_rows(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    """1,000 dips with a high score and 5 vendor flips with a lower one: the vendor tab
    lists 5 rows, the counts of the same page say there is none."""
    a, _, db = two
    db.execute("UPDATE opportunity SET active = false")
    _insert_opp(db, "dip", 1, score=5.0, n=1000)
    _insert_opp(db, "vendor", 5, score=1.0, n=5, profile=None)
    all_ = _get(a, "/api/opportunities")
    vendor = _get(a, "/api/opportunities?strategy=vendor")
    assert len(vendor["rows"]) == 5
    assert all_["counts"].get("vendor", 0) == 5, all_["counts"]
    assert vendor["counts"].get("vendor", 0) == 5, vendor["counts"]


def test_rows_a_user_cannot_see_use_up_the_1000(two: tuple[TestClient, TestClient, psycopg.Connection]) -> None:
    """1,000 craft rows of the shared owner that fail the user's profile (tier C, the
    default profile takes A and B) score above the one dip: the user's list is empty and
    the plan has no buy, though the dip is active and fits."""
    a, _, db = two
    db.execute("INSERT INTO profession (profession_id, name) VALUES (1, 'Alchemy')")
    db.execute("INSERT INTO recipe (recipe_id, profession_id, name, source, status) VALUES (1, 1, 'Recipe 1', 'blizzard', 'ok')")
    _insert_opp(db, "craft", 1, score=50.0, n=1000, profile=None, user_id=0, recipe_id=1,
                details={"tier": "C"})
    rows = _get(a, "/api/opportunities")["rows"]
    assert "dip" in {r["strategy"] for r in rows}, [r["strategy"] for r in rows]


def test_a_blackwater_home_of_another_user_changes_my_feed(
    two: tuple[TestClient, TestClient, psycopg.Connection],
) -> None:
    """Spec 07 section 4 (as built, P08): "Dip and cycle trades run on the home house."
    The admin's home is 111. A dip on Blackwater (117) appears in the admin's list as soon
    as bob chooses 117 as his home house."""
    a, b, db = two
    db.execute("INSERT INTO item (item_id, name, vendor_sell, class_id) VALUES (7, 'Item 7', 225, 7)")
    db.execute("INSERT INTO sku (sku_id, item_id) VALUES (7, 7)")
    db.execute(
        "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons, vol,"
        " slope_7d, sold_per_day, days_seen) VALUES (117, 7, %s, %s, 'A', %s, %s, %s, %s, %s, %s)",
        (NOW, SNAP, GOOD["fv"], GOOD["fv_cons"], GOOD["vol"], GOOD["slope_7d"],
         GOOD["sold_per_day"], GOOD["days_seen"]),
    )
    for p, q in BOOK:
        db.execute("INSERT INTO book_level VALUES (117, 'auctions', 7, %s, %s, 1)", (p, q))

    def dips_on_117() -> list[tuple[str, int, int]]:
        rows = _get(a, "/api/opportunities")["rows"]
        return [(r["strategy"], r["buy_house"], r["sku_id"]) for r in rows
                if r["strategy"] in ("dip", "cycle") and r["buy_house"] == 117]

    generate.run_house(db, 117, NOW)
    assert dips_on_117() == []  # every user's home is 111: no dip is generated on 117
    assert b.put("/api/settings", json={"home_house": 117}).status_code == 200
    generate.run_house(db, 117, NOW)
    assert dips_on_117() == [], "the admin's list changed with bob's home house"


def _seed_cycle(db: psycopg.Connection, now: datetime) -> None:
    """Sku 1 on 111 gets a tradable daily cycle whose buy window holds `now`."""
    from fah.strategy import strategies as st

    hour = st.realm_hour(now, "daily")
    db.execute(
        "UPDATE sku_stats SET seas_kind = 'daily', seas_amp = 0.5, seas_consistency = 1.0,"
        " seas_buy_how = %s, seas_sell_how = %s, forecast = %s WHERE house_id = 111 AND sku_id = 1",
        (hour, (hour + 12) % 24, Jsonb({"level": 6.9})),  # exp(6.9) is about 992 copper
    )
    for how in range(168):
        db.execute(
            "INSERT INTO seasonal_profile (house_id, sku_id, how, effect, n) VALUES (111, 1, %s, %s, 5)",
            (how, 0.1 if (how % 24) in {(hour + 12 + k) % 24 for k in range(3)} else -0.05),
        )


def test_a_sized_cycle_row_disappears_when_the_buy_window_ends(
    two: tuple[TestClient, TestClient, psycopg.Connection], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cycle row is generated inside its buy window and stays active until the next
    generation. A request after the window ended (here 5 hours later, as when snapshots
    stop coming) still shows it to a user without a budget, and drops it for a user whose
    budget makes sizing necessary: the re-plan checks the window against the wall clock."""
    a, b, db = two
    _seed_cycle(db, NOW)
    generate.run_house(db, 111, NOW)
    real = generate.Replanner

    def at(when: datetime) -> None:
        monkeypatch.setattr(opportunities.generate, "Replanner", lambda conn: real(conn, now=when))

    def cycle_rows(c: TestClient) -> list[tuple[int, bool]]:
        return [(r["qty"], bool(r.get("sized"))) for r in _get(c, "/api/opportunities")["rows"]
                if r["strategy"] == "cycle"]

    assert b.put("/api/settings", json={"budget": 100_000}).status_code == 200  # cap 20,000
    at(NOW)
    assert len(cycle_rows(a)) == 1 and cycle_rows(a)[0][1] is False  # no budget: as stored
    assert len(cycle_rows(b)) == 1 and cycle_rows(b)[0][1] is True  # sized to bob's cap
    at(NOW + timedelta(hours=5))  # same stored row, the window is over
    assert len(cycle_rows(a)) == 1
    assert len(cycle_rows(b)) == 1, "bob lost the row the admin still sees"
