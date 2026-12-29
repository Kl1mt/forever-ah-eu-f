"""Regression tests for the P15 review of opportunity generation and the per-user feed
(area D2 of `docs/plan/review-P15.md`). Each failed before its fix for the reason its
docstring names, except the two under "test gaps", which cover untested rules."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.alerts import engine
from fah.api import auth
from fah.api.app import create_app, make_pool
from fah.config import Settings
from fah.db import users
from fah.db.jobs import job
from fah.strategy import craft_job, generate, personal
from fah.strategy.allocator import allocate
from fah.strategy.settings import StrategySettings
from tests import conftest
from tests.test_allocator import opp
from tests.test_api import BASE, CSRF, PASSWORD, _settings
from tests.test_generate import BOOK, GOOD, NOW, SNAP, _seed
from tests.test_planner import STATS, plan

BOB_PW = "bob's long password"
Two = tuple[TestClient, TestClient, psycopg.Connection]


@pytest.fixture
def two(tmp_path: Path) -> Iterator[Two]:
    """Admin and bob (home 111, balanced, no budget) signed in on the generation seed,
    with two things as on the live realm: Blackwater's snapshot is 23 seconds older than
    111's (FACTS section 2: the houses are rebuilt seconds apart, 117 first), and sku 6 is
    cheap enough on 111 to be a dip there besides the route 111 -> 117."""
    db_url = conftest.require_db_url()
    with psycopg.connect(db_url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        _seed(db)
        db.execute(
            "UPDATE snapshot SET ts = %s WHERE house_id = 117", (SNAP - timedelta(seconds=23),)
        )
        db.execute(
            "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons,"
            " vol, slope_7d, sold_per_day, days_seen)"
            " VALUES (111, 6, %s, %s, 'A', 3000, 2900, %s, %s, %s, %s)",
            (NOW, SNAP, GOOD["vol"], GOOD["slope_7d"], GOOD["sold_per_day"], GOOD["days_seen"]),
        )
        for h in (111, 114, 117):  # the worker's order (`run_generation`)
            generate.run_house(db, h, NOW)
        users.create_user(db, "bob", auth.hash_password(BOB_PW))
        settings = _settings(tmp_path, db_url)
        pool = make_pool(settings, open_now=True)
        try:
            app = create_app(settings, pool=pool)
            with (
                TestClient(app, base_url=BASE, headers=CSRF) as a,
                TestClient(app, base_url=BASE, headers=CSRF) as b,
            ):
                for c, name, pw in ((a, "admin", PASSWORD), (b, "bob", BOB_PW)):
                    r = c.post("/api/login", json={"username": name, "password": pw})
                    assert r.status_code == 200, r.text
                    r = c.put("/api/settings", json={"trade_blackwater": True})
                    assert r.status_code == 200, r.text
                yield a, b, db
        finally:
            pool.close()


def _get(c: TestClient, url: str) -> Any:
    r = c.get(url)
    assert r.status_code == 200, r.text
    return r.json()


# -- D2-1 (b): the second stream of an hour ----------------------------------------------


def _dips(db: psycopg.Connection) -> list[tuple[int, int]]:
    return db.execute(
        "SELECT sku_id, qty FROM opportunity WHERE active AND strategy = 'dip'"
        " AND profile = 'balanced' ORDER BY sku_id"
    ).fetchall()


def _commodities_arrive(db: psycopg.Connection) -> None:
    """The commodities snapshot of the same time as the auctions one is processed."""
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'commodities', %s, now())",
        (SNAP,),
    )


@pytest.mark.db
def test_generation_runs_again_for_the_second_stream_of_an_hour(db: psycopg.Connection) -> None:
    """D2-1 (b): both streams of a house carry the same snapshot time (FACTS section 2).
    When they were processed in different poll cycles, generation ran after the first and
    was "not due" after the second, so the rows of the second stream stayed on last
    hour's book for an hour."""
    _seed(db)
    # sku 1 is a commodity; its stored book is still last hour's, without a bargain
    db.execute("DELETE FROM book_level WHERE house_id = 111 AND sku_id = 1")
    db.execute(
        "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
        " VALUES (111, 'commodities', 1, 1000, 200, 1)"
    )
    generate.run_generation(db, (111,))
    assert _dips(db) == []
    assert not generate.generation_due(db, 111)
    # the next poll cycle: the commodities stream of the same time, with the dip
    _commodities_arrive(db)
    db.execute("DELETE FROM book_level WHERE house_id = 111 AND sku_id = 1")
    for p, q in BOOK:
        db.execute(
            "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
            " VALUES (111, 'commodities', 1, %s, %s, 1)",
            (p, q),
        )
    assert generate.generation_due(db, 111)
    generate.run_generation(db, (111,))
    assert _dips(db) == [(1, 60)]
    assert not generate.generation_due(db, 111)  # both streams seen: once per stream
    # a newer snapshot of one stream alone is due as before
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'auctions', %s, now())",
        (SNAP + timedelta(hours=1),),
    )
    assert generate.generation_due(db, 111)


@pytest.mark.db
def test_crafting_runs_again_for_the_second_stream_of_an_hour(db: psycopg.Connection) -> None:
    """D2-1 (b): the crafting job compared the same way (the house's newest snapshot time
    against the last run's), so reagent prices of the stream processed second were not
    used until the next hour."""
    _seed(db)
    with job(db, "crafting") as jr:
        jr.detail = craft_job.run_house(db, 111, NOW)
    assert not craft_job.craft_due(db, 111)
    _commodities_arrive(db)
    assert craft_job.craft_due(db, 111)
    with job(db, "crafting") as jr:
        jr.detail = craft_job.run_house(db, 111, NOW)
    assert not craft_job.craft_due(db, 111)


@pytest.mark.db
def test_alert_rules_run_again_for_the_second_stream_of_an_hour(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D2-1 (b): the user rules were evaluated once per newest snapshot time of all
    streams, so a stream processed in a later cycle (same time, or a house whose time is
    seconds older) was not evaluated until the next hour."""
    _seed(db)
    runs: list[int] = []

    def rules(*_: object, **__: object) -> dict[str, int]:
        runs.append(1)
        return {}

    monkeypatch.setattr(engine, "run_user_rules", rules)
    monkeypatch.setattr(engine, "run_digests", lambda *a, **k: 0)
    engine.after_snapshot(db, Settings(), NOW)
    engine.after_snapshot(db, Settings(), NOW)
    assert len(runs) == 1  # nothing new: not evaluated twice
    _commodities_arrive(db)
    engine.after_snapshot(db, Settings(), NOW)
    assert len(runs) == 2
    engine.after_snapshot(db, Settings(), NOW)
    assert len(runs) == 2


# -- D2-1 (a): the age of a house's data -------------------------------------------------


@pytest.mark.db
def test_a_stream_stuck_for_hours_makes_the_house_stale(two: Two) -> None:
    """D2-1 (a): the age and the stale flag came from the newest snapshot of either
    stream. With commodities stuck for 6 hours and auctions 5 minutes old, the pages said
    "5 minutes old, not stale" while half their rows came from the 6-hour-old book."""
    a, _, db = two
    now = datetime.now(UTC)
    fresh, old = now - timedelta(minutes=5), now - timedelta(hours=6)
    db.execute("UPDATE snapshot SET ts = %s, processed_at = %s", (fresh, fresh))
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'commodities', %s, %s)",
        (old, old),
    )
    for url in ("/api/opportunities", "/api/plan"):
        snaps = {s["house_id"]: s for s in _get(a, url)["snapshots"]}
        assert snaps[111]["stale"] is True, url
        assert datetime.fromisoformat(snaps[111]["ts"]) == old
        assert 359.9 <= snaps[111]["age_minutes"] <= 360.5
        # a stream that never had a snapshot is ignored: 117 goes by its auctions alone
        assert snaps[117]["stale"] is False and 4.9 <= snaps[117]["age_minutes"] <= 5.5
    # the Crafting page shows the same age
    assert datetime.fromisoformat(_get(a, "/api/crafting?house=111")["snapshot"]) == old
    # both streams fresh again: the house is fresh
    db.execute("UPDATE snapshot SET ts = %s WHERE kind = 'commodities'", (fresh,))
    snap = next(s for s in _get(a, "/api/opportunities")["snapshots"] if s["house_id"] == 111)
    assert snap["stale"] is False and datetime.fromisoformat(snap["ts"]) == fresh


# -- D2-2: units another user bought -----------------------------------------------------


def _sku6(c: TestClient) -> dict[str, tuple[int, int | None]]:
    """The user's rows for sku 6 on the Flips page (the whole list, no filter):
    (quantity, units others took) per strategy."""
    rows = _get(c, "/api/opportunities")["rows"]
    return {r["strategy"]: (r["qty"], r.get("taken")) for r in rows if r["sku_id"] == 6}


def _buy(c: TestClient, db: psycopg.Connection, strategy: str, qty: int) -> None:
    """Log "I bought this": `qty` units of sku 6 on 111 from the active `strategy` row."""
    opp = db.execute(
        "SELECT opp_id FROM opportunity WHERE active AND sku_id = 6 AND buy_house = 111"
        " AND strategy = %s AND profile = 'balanced'",
        (strategy,),
    ).fetchone()
    assert opp is not None
    trade = {"side": "buy", "qty": qty, "unit_price": 1200, "house_id": 111, "sku_id": 6}
    r = c.post("/api/trades", json={**trade, "ts": "2026-12-16T20:10:00Z", "opp_id": opp[0]})
    assert r.status_code == 201, r.text


@pytest.mark.db
def test_units_another_user_bought_leave_the_route_out_of_the_same_book(two: Two) -> None:
    """D2-2: spec 07 section 6b takes units another user bought off every flip that buys
    from the same book, matched by buy house, sku and snapshot time. Every row of a run
    carried the time of the house the run was for, so the route 111 -> 117 carried
    Blackwater's time, the dip on 111 carried 111's, and the route kept the units."""
    a, b, db = two
    assert _sku6(b) == {"dip": (20, None), "route": (20, None)}
    _buy(a, db, "dip", 5)
    assert _sku6(b) == {"dip": (15, 5), "route": (15, 5)}
    assert _sku6(a) == {"dip": (20, None), "route": (20, None)}  # the buyer's own rows
    # a row carries the snapshot time of the house it buys on
    stamps = db.execute(
        "SELECT DISTINCT buy_house, snapshot_ts FROM opportunity WHERE active ORDER BY 1"
    ).fetchall()
    assert stamps == [(111, SNAP)]


@pytest.mark.db
def test_units_bought_from_two_rows_of_one_book_add_up(two: Two) -> None:
    """D2-2 (`rp.taken`, read by the reviewer, confirmed): units logged against the dip
    and against the route out of the same book were two entries, one per snapshot time;
    each row showed its own entry and the book lost whichever entry came last, instead
    of both rows losing the sum."""
    a, b, db = two
    _buy(a, db, "dip", 5)
    _buy(a, db, "route", 3)
    assert _sku6(b) == {"dip": (12, 8), "route": (12, 8)}


@pytest.mark.db
def test_units_bought_from_last_hours_book_stay_in_the_new_one(two: Two) -> None:
    """D2-2 (`rp.taken`, read by the reviewer, confirmed): the units taken were handed to
    the re-planner per (house, sku) without the snapshot time. Units logged against last
    hour's book came off the new book of a row sized to the budget whenever another of
    the user's rows still carried the old time (here Blackwater, whose snapshot had the
    same second as 111's and was not renewed yet). Spec 07 section 6b: the next snapshot
    shows the real book and ends the adjustment."""
    a, b, db = two
    db.execute("UPDATE snapshot SET ts = %s WHERE house_id = 117", (SNAP,))
    db.execute(
        "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
        " VALUES (117, 'auctions', 5, 1000, 10, 1)"  # a vendor flip on Blackwater
    )
    generate.run_house(db, 117, NOW)
    _buy(a, db, "dip", 5)
    # bob's cap: 0.2 x 100,000 = 20,000, 16 units at 1,200; 15 are left in this book
    assert b.put("/api/settings", json={"budget": 100_000}).status_code == 200
    assert _sku6(b) == {"dip": (15, 5), "route": (15, 5)}
    # the next snapshot of 111 (the same 20 units listed) ends the adjustment
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at)"
        " VALUES (111, 'auctions', %s, now())",
        (SNAP + timedelta(hours=1),),
    )
    generate.run_house(db, 111, NOW + timedelta(hours=1))
    assert _sku6(b) == {"dip": (16, None), "route": (16, None)}


# -- test gaps (these passed before; the rules had no test that needs them) --------------


def test_the_position_cap_when_the_share_of_the_budget_falls_just_under_a_copper() -> None:
    """Test gap: a floor of a float expression is `floor(x + 1e-9)` (spec 07 section 1).
    The tested cases (0.2 x 30, 0.2 x 30 x 2) are exact in binary and pass without the
    epsilon. 0.35 x 180 is 62.99999999999999: the aggressive cap of that budget is 63
    with it and 62 without; so are budgets a user sets, such as 18 g."""
    assert 0.35 * 180 < 63 and 0.35 * 180_000 < 63_000  # the cases that need it
    for budget, cap in ((180, 63), (180_000, 63_000)):
        aggressive = StrategySettings.for_profile("aggressive", budget=budget)
        # the sizing of a stored row to the user's budget (spec 07 section 6b)
        assert personal.position_cap(aggressive) == cap
        # the planner, section 2 step 4: 100 units cost the cap to the copper and fit
        price = cap // 100 if cap >= 100 else 1
        p = plan(book=[(price, 200)], stats=replace(STATS, sold_per_day=400), settings=aggressive)
        assert (p.qty, p.buy_cost) == (cap // price, cap)


@pytest.mark.db
def test_a_house_is_stale_from_75_minutes(two: Two) -> None:
    """Test gap: an age of 75 minutes or more is shown as stale (spec 07 section 7). The
    only test compared the flag on a snapshot days old, which any threshold passes."""
    a, _, db = two
    now = datetime.now(UTC)
    for house, minutes in ((111, 74), (117, 76)):
        db.execute(
            "UPDATE snapshot SET ts = %s WHERE house_id = %s",
            (now - timedelta(minutes=minutes), house),
        )
    db.execute("DELETE FROM snapshot WHERE house_id = 114")
    snaps = {s["house_id"]: s for s in _get(a, "/api/opportunities")["snapshots"]}
    assert snaps[111]["stale"] is False and 74 <= snaps[111]["age_minutes"] < 75
    assert snaps[117]["stale"] is True and 76 <= snaps[117]["age_minutes"] < 77
    assert snaps[114] == {"house_id": 114, "ts": None, "age_minutes": None, "stale": True}


# -- the budget and the stock held (decided by the user in the review) --------------------


def _plan(c: TestClient) -> tuple[dict[str, int], dict[int, tuple[int, int]]]:
    """The user's plan: its totals, and (quantity, cost) of each row by sku."""
    d = _get(c, "/api/plan")
    return d["totals"], {r["sku_id"]: (r["qty"], r["buy_cost"]) for r in d["buys"]}


def _stock(c: TestClient, copper: int) -> None:
    """Stock bought outside the tool: one unit of sku 3 for `copper`."""
    trade = {"side": "buy", "qty": 1, "unit_price": copper, "house_id": 111, "sku_id": 3}
    r = c.post("/api/trades", json={**trade, "ts": "2026-12-15T20:10:00Z"})
    assert r.status_code == 201, r.text


@pytest.mark.db
def test_the_stock_held_counts_against_the_budget(two: Two) -> None:
    """Spec 07 section 6 names the open positions as an input of the plan, and the help
    says the plan never ties up more than the budget. The plan ignored them: with 15 g
    of a 20 g budget in stock it still spent 7.3 g, 22.3 g in all."""
    _, b, _ = two
    assert b.put("/api/settings", json={"budget": 200_000}).status_code == 200
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (20, 24_000), 1: (60, 39_000)}
    assert (totals["held"], totals["capital"], totals["used"]) == (0, 73_000, 73_000)
    _stock(b, 150_000)
    totals, rows = _plan(b)
    # the best two fit the 50,000. For the 16,000 that are left the third would be 26 units for
    # 15,600, with a profit of 9,028, which is under the minimum
    assert rows == {5: (10, 10_000), 6: (20, 24_000)}
    assert (totals["held"], totals["used"]) == (150_000, 184_000)
    _stock(b, 60_000)  # more in stock than the budget: nothing to buy
    totals, rows = _plan(b)
    assert rows == {} and (totals["held"], totals["used"]) == (210_000, 210_000)


@pytest.mark.db
def test_a_purchase_logged_from_a_row_is_not_counted_twice(two: Two) -> None:
    """Until the next snapshot the book still shows the units the user bought, so the
    row stays in the plan. Its cost is then in the stock too; counted in both, every
    logged purchase would push the last rows out of the plan for the rest of the hour."""
    _, b, db = two
    assert b.put("/api/settings", json={"budget": 200_000}).status_code == 200
    _stock(b, 127_000)  # leaves 73,000: the three rows fit to the copper
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (20, 24_000), 1: (60, 39_000)}
    assert totals["used"] == 200_000
    _buy(b, db, "dip", 20)  # the dip on sku 6: 20 units at 1,200
    totals, rows = _plan(b)
    assert totals["held"] == 151_000
    assert rows[5] == (10, 10_000) and rows[1] == (60, 39_000)  # the others stay whole
    assert totals["used"] == 200_000  # stock 151,000, vendor 10,000 and dip 39,000


def _tight(b: TestClient, db: psycopg.Connection, budget: int, stock: int) -> None:
    """Bob's budget and stock, so that the vendor flip and the flip of sku 6 take the rest to the
    copper. Any other row would come in with the smallest profit."""
    assert b.put("/api/settings", json={"budget": budget}).status_code == 200
    db.execute(
        "INSERT INTO user_setting (user_id, key, value)"
        " SELECT user_id, 'min_profit', '1' FROM app_user WHERE username = 'bob'"
    )
    _stock(b, stock)


@pytest.mark.db
def test_the_rest_of_a_row_at_the_position_cap_costs_what_it_costs(two: Two) -> None:
    """The cap had taken the bought units off the row, and the row was credited with them as
    well: its rest cost the budget nothing, and the dip on sku 1 came in for the same gold."""
    _, b, db = two
    _tight(b, db, 110_000, 78_400)
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (18, 21_600)}  # 18 of the 20 offered: the cap is 22,000
    assert totals["used"] == 110_000
    _buy(b, db, "dip", 9)  # half of the row, for 10,800
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (9, 10_800)}  # the other half, and nothing else
    assert (totals["held"], totals["used"]) == (89_200, 110_000)


@pytest.mark.db
def test_a_row_that_the_position_cap_cut_in_part_is_credited_with_the_rest(two: Two) -> None:
    """10 of 20 units are bought, and the cap leaves 15 of them in the row: 5 of those are bought
    already, so the row takes the cost of 10."""
    _, b, db = two
    _tight(b, db, 150_000, 116_000)
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (20, 24_000)} and totals["used"] == 150_000
    _buy(b, db, "dip", 10)
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (15, 18_000)}  # the cap: 30,000 less the 12,000 held
    assert (totals["held"], totals["used"]) == (128_000, 150_000)  # 10,000 and 12,000 on top


@pytest.mark.db
def test_units_that_others_bought_are_not_what_the_cap_took_off(two: Two) -> None:
    """The row offers 15 units after another user's 5, and the cap leaves all of them: the 10 that
    were bought are in the row, so it takes the cost of 5."""
    a, b, db = two
    _tight(b, db, 150_000, 122_000)
    _buy(a, db, "dip", 5)
    _buy(b, db, "dip", 10)
    totals, rows = _plan(b)
    assert rows == {5: (10, 10_000), 6: (15, 18_000)}
    assert (totals["held"], totals["used"]) == (134_000, 150_000)


def test_a_row_is_charged_for_what_was_not_paid_yet() -> None:
    """The allocator's rule behind it: `paid` of a row is inside `spent`."""
    opps = [opp(1, 300, 0.9), opp(2, 300, 0.8), opp(3, 300, 0.7)]
    paid = {1: 300, 2: 100, 3: 0}
    plan = allocate(opps, 1_000, lambda s: s, spent=400, paid=lambda o: paid[o.sku_id])
    # 600 left: row 1 takes nothing more, row 2 takes 200, row 3 takes 300
    assert [p.opp.sku_id for p in plan.buys] == [1, 2, 3]
    assert (plan.spent, plan.charged, plan.used, plan.capital) == (400, 500, 900, 900)
    plain = allocate(opps, 1_000, lambda s: s, spent=400)
    assert [p.opp.sku_id for p in plain.buys] == [1, 2] and plain.used == 1_000
