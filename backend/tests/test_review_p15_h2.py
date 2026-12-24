"""Regression tests for the P15 review of the data endpoints (area H2 of
`docs/plan/review-P15-session3.md`, with g1-1 and X-4). Each failed before its fix for the
reason its docstring names."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from fah.api.opportunities import taken_by_others
from fah.db.migrate import migrate
from fah.metadata import recipes
from fah.metadata.tooltip import sanitize
from fah.strategy import crafting as cr
from fah.strategy import generate
from fah.strategy import strategies as st
from tests.craft_seed import RECIPE, SUB_RECIPE
from tests.test_api_crafting import ctx  # noqa: F401  (the fixture)
from tests.test_api_market import T, _get, mapi  # noqa: F401  (the fixture)
from tests.test_generate import BOOK, GOOD, NOW, SNAP
from tests.test_users import two  # noqa: F401  (the fixture: admin and bob)

pytestmark = pytest.mark.db

Two = tuple[TestClient, TestClient, psycopg.Connection]


# ---------------------------------------------------------------- h2-1: NULLs last


def test_ascending_sort_keeps_rows_without_the_value_last(mapi: TestClient) -> None:  # noqa: F811
    """Spec 09 section 1: "NULLs last". Sku 1 is the only one with a sales rate; the
    ascending order started with the rows that have none (`NULLS FIRST`)."""
    for sort in ("sold_per_day", "days_supply", "chg_24h"):
        for order in ("asc", "desc"):
            rows = _get(mapi, f"/api/market?sort={sort}&order={order}")["items"]
            values = [r[sort] for r in rows]
            assert values[0] is not None, (sort, order, values)
            known = [v for v in values if v is not None]
            assert values == known + [None] * (len(values) - len(known)), (sort, order, values)
            assert known == sorted(known, reverse=order == "desc")


# ---------------------------------------------------------------- h2-2: digits int() refuses


@pytest.mark.parametrize(
    "url",
    [
        "/api/market?q=%C2%B2",  # "²": str.isdigit() is true, int() refuses it
        "/api/market?q=%E2%91%A0",  # "①"
        "/api/items/search?q=%C2%B2",
        "/api/items/search?q=%E2%91%A0",
        "/api/items/search?q=%D9%A1%D9%A0%D9%A0",  # Arabic-Indic "100": int() reads it
    ],
)
def test_a_search_text_of_non_ascii_digits_is_a_name_search(mapi: TestClient, url: str) -> None:  # noqa: F811
    """`q.isdigit()` is true for superscripts and circled digits, which `int()` refuses:
    the request ended as an HTTP 500. Only ASCII digits are an item id (the last case was
    read as item 100)."""
    body = _get(mapi, url)
    assert body["items"] == []


def test_ascii_digits_still_find_the_item_by_id(mapi: TestClient) -> None:  # noqa: F811
    assert [r["item_id"] for r in _get(mapi, "/api/items/search?q=100")["items"]] == [100]
    assert [r["sku_id"] for r in _get(mapi, "/api/market?q=100")["items"]] == [1]


# ---------------------------------------------------------------- h2-5: a huge item id


@pytest.mark.parametrize("item_id", ["1000000000000000000000000000000", "2147483648", "0", "-1"])
def test_an_item_id_no_item_can_have_is_a_422(mapi: TestClient, item_id: str) -> None:  # noqa: F811
    """`/api/items/{id}/recipes` echoes the id and never looks the item up: an id over 64
    bits was an HTTP 500 (orjson cannot write it)."""
    r = mapi.get(f"/api/items/{item_id}/recipes")
    assert r.status_code == 422, (r.status_code, r.text)


def test_an_item_without_recipes_still_answers_empty_lists(mapi: TestClient) -> None:  # noqa: F811
    body = _get(mapi, "/api/items/2147483647/recipes")
    assert (body["item_id"], body["made_by"], body["used_in"]) == (2147483647, [], [])


# ---------------------------------------------------------------- h2-11: search ties


def test_search_with_a_smaller_limit_is_the_start_of_the_longer_list(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
) -> None:
    """Twelve items share one name (the game has such pairs). The search ordered by
    `rank, sim, name` and nothing unique, so which of them a short list held depended on
    the limit: `[5007]` for one row, `[5003, 5007]` for two."""
    for k in (7, 3, 11, 1, 9, 5, 12, 2, 10, 4, 8, 6):
        db.execute(
            "INSERT INTO item (item_id, name, status) VALUES (%s, 'Twin Blade', 'ok')", (5000 + k,)
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, '')",
            (5000 + k, 5000 + k),
        )
    lists = {
        n: [r["item_id"] for r in _get(mapi, f"/api/items/search?q=twin+blade&limit={n}")["items"]]
        for n in (1, 2, 3, 5, 8, 12)
    }
    assert lists[12] == [5000 + k for k in range(1, 13)]
    for n, got in lists.items():
        assert got == lists[12][:n], lists


# ---------------------------------------------------------------- h2-7: the cut at 1,000 rows


def _insert_opp(
    db: psycopg.Connection,
    strategy: str,
    sku: int,
    score: float,
    n: int = 1,
    *,
    profile: str | None = "balanced",
    user_id: int | None = None,
    recipe_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """`n` active rows of one kind on house 111 (10 units at 100, sold at 200)."""
    db.execute(
        "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
        " sku_id, recipe_id, qty, max_buy_price, buy_cost, sell_price, exp_profit, cons_profit,"
        " roi, days_to_sell, confidence, score, details, profile, user_id)"
        " SELECT %s, %s, %s, 111, 111, %s, %s, 10, 100, 1000, 200, 900, 800, 0.9, 1, 1, %s,"
        " %s, %s, %s FROM generate_series(1, %s)",
        (NOW, SNAP, strategy, sku, recipe_id, score, Jsonb(details or {}), profile, user_id, n),
    )


def test_counts_are_of_all_the_users_rows(two: Two) -> None:  # noqa: F811
    """1,000 dips with a high score and 5 vendor flips with a lower one. The list was cut
    to the 1,000 best stored rows before anything else: the counts had no vendor flip,
    on the page that lists five of them."""
    a, _, db = two
    db.execute("UPDATE opportunity SET active = false")
    _insert_opp(db, "dip", 1, score=5.0, n=1000)
    _insert_opp(db, "vendor", 5, score=1.0, n=5, profile=None)
    all_ = _get(a, "/api/opportunities")
    vendor = _get(a, "/api/opportunities?strategy=vendor")
    assert all_["counts"] == {"dip": 1000, "vendor": 5}
    assert vendor["counts"] == {"dip": 1000, "vendor": 5}
    assert (len(vendor["rows"]), vendor["truncated"]) == (5, False)
    # the answer itself stays bounded, and says that it was cut
    assert (len(all_["rows"]), all_["truncated"]) == (1000, True)
    assert {r["strategy"] for r in all_["rows"]} == {"dip"}


def test_rows_a_user_is_never_shown_do_not_use_up_the_list(two: Two) -> None:  # noqa: F811
    """1,000 craft rows of the shared owner that fail the user's profile (tier C; the
    balanced profile takes A and B) score above the dips: the user's list was empty and
    the plan had no buy, though the dips are active and fit."""
    a, _, db = two
    db.execute("INSERT INTO profession (profession_id, name) VALUES (1, 'Alchemy')")
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, source, status)"
        " VALUES (1, 1, 'Recipe 1', 'blizzard', 'ok')"
    )
    before = _get(a, "/api/opportunities")
    assert "dip" in before["counts"]
    _insert_opp(
        db, "craft", 1, 50.0, 1000, profile=None, user_id=0, recipe_id=1, details={"tier": "C"}
    )
    after = _get(a, "/api/opportunities")
    assert after["counts"] == before["counts"]
    assert [r["opp_id"] for r in after["rows"]] == [r["opp_id"] for r in before["rows"]]
    assert after["truncated"] is False
    assert a.put("/api/settings", json={"budget": 1_000_000}).status_code == 200
    assert _get(a, "/api/plan")["buys"] != []


# ---------------------------------------------------------------- g1-1: units logged on a deal


def _buy(qty: int, unit: int, opp_id: int) -> dict[str, Any]:
    return {
        "side": "buy",
        "qty": qty,
        "unit_price": unit,
        "house_id": 111,
        "sku_id": 1,
        "ts": "2026-12-10T12:00:00Z",
        "opp_id": opp_id,
    }


def _bobs_dip(b: TestClient) -> dict[str, Any] | None:
    rows = _get(b, "/api/opportunities?strategy=dip")["rows"]
    return {r["sku_id"]: r for r in rows}.get(1)


def test_units_logged_on_a_deal_count_up_to_the_deals_quantity(two: Two) -> None:  # noqa: F811
    """The user's answer Q2. Book 600 x 30, 700 x 30, 750 x 300, 1,000 x 200: the deal is
    160 units (the share of the sales), 360 units lie under its limit. The admin buys the
    160 and types 1,050: all of them came off the book for everybody, more than the book
    holds under the limit, and bob's deal was gone. Counted are the deal's 160."""
    a, b, db = two
    db.execute("INSERT INTO book_level VALUES (111, 'auctions', 1, 750, 300, 1)")
    generate.run_house(db, 111, NOW)
    opp = db.execute(
        "SELECT opp_id, qty, snapshot_ts FROM opportunity WHERE active AND sku_id = 1"
        " AND strategy = 'dip' AND profile = 'balanced'"
    ).fetchone()
    assert opp is not None and opp[1] == 160
    before = _bobs_dip(b)
    assert before is not None and (before["qty"], before["buy_cost"]) == (160, 114_000)

    r = a.post("/api/trades", json=_buy(1050, 700, opp[0]))
    assert r.status_code == 201, r.text
    assert taken_by_others(db, 2, {opp[2]}) == {(111, 1, opp[2]): 160}
    after = _bobs_dip(b)
    assert after is not None  # 200 units at 750 are still on the book
    assert (after["taken"], after["qty"], after["buy_cost"]) == (160, 160, 120_000)

    # the same through an edit, and through a second trade of the same user on the deal
    tid = r.json()["trade_ids"][0]
    assert a.put(f"/api/trades/{tid}", json=_buy(10_000_000, 1, opp[0])).status_code == 200
    assert a.post("/api/trades", json=_buy(500, 700, opp[0])).status_code == 201
    assert taken_by_others(db, 2, {opp[2]}) == {(111, 1, opp[2]): 160}
    # each user is counted up to the deal: bob's own 100 units are 100 for a third user
    assert b.post("/api/trades", json=_buy(100, 750, opp[0])).status_code == 201
    assert taken_by_others(db, 0, {opp[2]}) == {(111, 1, opp[2]): 260}
    assert taken_by_others(db, 2, {opp[2]}) == {(111, 1, opp[2]): 160}


# ---------------------------------------------------------------- h2-8: dips on Blackwater


def test_a_dip_on_blackwater_is_for_users_whose_home_it_is(two: Two) -> None:  # noqa: F811
    """Spec 07 section 4: "Dip and cycle trades run on the home house" (the user's answer
    Q6). The admin's home is 111. Dips on Blackwater (117) are generated as soon as some
    user has 117 as home house, and the list selected by reachable houses only: the admin
    was shown them or not by bob's setting."""
    a, b, db = two
    db.execute(
        "INSERT INTO item (item_id, name, vendor_sell, class_id) VALUES (7, 'Item 7', 225, 7)"
    )
    db.execute("INSERT INTO sku (sku_id, item_id) VALUES (7, 7)")
    db.execute(
        "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons, vol,"
        " slope_7d, sold_per_day, days_seen) VALUES (117, 7, %s, %s, 'A', %s, %s, %s, %s, %s, %s)",
        (NOW, SNAP, *(GOOD[k] for k in ("fv", "fv_cons", "vol", "slope_7d", "sold_per_day")), 14),
    )
    for price, qty in BOOK:
        db.execute("INSERT INTO book_level VALUES (117, 'auctions', 7, %s, %s, 1)", (price, qty))

    def deals(c: TestClient) -> set[tuple[str, int, int, int]]:
        rows = _get(c, "/api/opportunities")["rows"]
        return {(r["strategy"], r["buy_house"], r["sell_house"], r["sku_id"]) for r in rows}

    generate.run_house(db, 117, NOW)
    for c in (a, b):
        assert c.put("/api/settings", json={"trade_blackwater": True}).status_code == 200
    before = deals(a)
    assert ("route", 111, 117, 6) in before  # the routes between the houses stay
    assert not {d for d in before if d[0] == "dip" and d[1] == 117}  # every home is 111
    assert b.put("/api/settings", json={"home_house": 117}).status_code == 200
    generate.run_house(db, 117, NOW)
    assert deals(a) == before, "the admin's list changed with bob's home house"
    assert ("dip", 117, 117, 7) in deals(b)  # bob's home is Blackwater: the dip is his
    assert not {d for d in deals(b) if d[1] != 117 or d[2] != 117}
    # the plan reads the same rows
    assert a.put("/api/settings", json={"budget": 10_000_000}).status_code == 200
    plan = _get(a, "/api/plan")
    assert not [r for r in plan["buys"] if r["strategy"] == "dip" and r["buy_house"] == 117]


# ---------------------------------------------------------------- h2-9: cycle rows and the clock


def _seed_cycle(db: psycopg.Connection, now: datetime) -> None:
    """Sku 1 on 111 gets a tradable daily cycle whose buy window starts in the hour of
    `now` (the window is that hour, the two after it and one hour either side)."""
    hour = st.realm_hour(now, "daily")
    db.execute(
        "UPDATE sku_stats SET seas_kind = 'daily', seas_amp = 0.5, seas_consistency = 1.0,"
        " seas_buy_how = %s, seas_sell_how = %s, forecast = %s WHERE house_id = 111 AND sku_id = 1",
        (hour, (hour + 12) % 24, Jsonb({"level": 6.9})),  # exp(6.9) is about 992 copper
    )
    high = {(hour + 12 + k) % 24 for k in range(3)}
    for how in range(168):
        db.execute(
            "INSERT INTO seasonal_profile (house_id, sku_id, how, effect, n)"
            " VALUES (111, 1, %s, %s, 5)",
            (how, 0.1 if how % 24 in high else -0.05),
        )


def test_a_cycle_row_ends_for_every_user_when_its_buy_window_ends(
    two: Two,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cycle row is stored inside its buy window and stays active until the next
    generation of the house. A request after the window (as when snapshots stop coming)
    showed it to a user without a budget and dropped it for a user whose row is sized:
    only the re-plan looked at the clock. The window is checked for every user."""
    a, b, db = two
    _seed_cycle(db, NOW)
    generate.run_house(db, 111, NOW)
    real = generate.Replanner

    def at(when: datetime) -> None:
        monkeypatch.setattr(generate, "Replanner", lambda conn: real(conn, now=when))

    def cycle_rows(c: TestClient) -> list[bool]:
        rows = _get(c, "/api/opportunities")["rows"]
        return [bool(r.get("sized")) for r in rows if r["strategy"] == "cycle"]

    assert b.put("/api/settings", json={"budget": 100_000}).status_code == 200  # cap 20,000
    for hours, shown in ((0, True), (3, True), (4, False), (5, False), (22, False), (23, True)):
        at(NOW + timedelta(hours=hours))
        assert cycle_rows(a) == ([False] if shown else []), hours  # no budget: as stored
        assert cycle_rows(b) == ([True] if shown else []), hours  # sized to bob's cap
        counts = _get(a, "/api/opportunities?strategy=dip")["counts"]
        assert ("cycle" in counts) is shown, (hours, counts)


# ---------------------------------------------------------------- X-4: a time without a zone


@pytest.mark.parametrize("res", ["auto", "hour", "day"])
def test_history_reads_a_time_without_a_zone_as_utc(mapi: TestClient, res: str) -> None:  # noqa: F811
    """`from=2026-12-20T07:03:00` and the date-only `from=2026-12-19` were an HTTP 500: the
    value was compared with the times of the database, which carry a zone. T is
    2026-12-20T12:03Z and sku 1 has a row every hour."""
    aware = _get(mapi, f"/api/sku/1/history?from=2026-12-20T07:03:00Z&res={res}")
    naive = _get(mapi, f"/api/sku/1/history?from=2026-12-20T07:03:00&res={res}")
    assert naive == aware and naive["from"] == "2026-12-20T07:03:00Z"
    day = _get(mapi, f"/api/sku/1/history?from=2026-12-19&to=2026-12-20&res={res}")
    assert (day["from"], day["to"]) == ("2026-12-19T00:00:00Z", "2026-12-20T00:00:00Z")
    if res != "day":
        assert len(naive["points"]) == 6
        assert [p["ts"] for p in day["points"]] == [f"2026-12-19T{h:02d}:03:00Z" for h in range(24)]
    until = _get(mapi, f"/api/sku/1/history?to=2026-12-18T02:03:00&res={res}")
    assert until["to"] == "2026-12-18T02:03:00Z"
    if res != "day":
        assert [p["ts"] for p in until["points"]][-1] == "2026-12-18T02:03:00Z"
    _get(mapi, f"/api/sku/1/history?from=2026-12-20&to=2026-12-19T23:00:00Z&res={res}", 400)


def test_history_answers_every_time_in_utc(mapi: TestClient) -> None:  # noqa: F811
    """A `from` with another offset was echoed as given, the one time that left the API
    without a `Z`."""
    body = _get(mapi, "/api/sku/1/history?from=2026-12-20T09:03:00%2B02:00")
    assert body["from"] == "2026-12-20T07:03:00Z" and len(body["points"]) == 6


@pytest.mark.parametrize(
    "query",
    [
        "from=0001-01-01T00:00:00Z&to=9999-12-31T23:59:59Z",
        "from=0001-01-01T00:00:00",
        "to=9999-12-31T23:59:59",
        "from=0001-01-01T00:00:00%2B14:00",  # before year 1 in UTC
        "to=9999-12-31T23:59:59-14:00",  # after year 9999 in UTC
        "from=2026-12-16T00:00:00&to=2026-12-15",  # from after to
        "from=2026-12-15&to=2026-12-15T00:00:00Z",  # an empty range
        "from=1766000000",  # Unix seconds
    ],
)
def test_history_extreme_times_are_no_server_error(mapi: TestClient, query: str) -> None:  # noqa: F811
    for res in ("auto", "hour", "day"):
        r = mapi.get(f"/api/sku/1/history?{query}&res={res}")
        assert r.status_code in (200, 400), (query, res, r.status_code, r.text)


# ---------------------------------------------------------------- h2-10: the chart's "All"


def _days(db: psycopg.Connection, sku: int, n: int) -> None:
    """`n` realm days in `sku_day`, ending on the day of T: the daily rows are kept for
    ever, the hourly rows about 70 days (spec 02 section 7)."""
    db.execute(
        "INSERT INTO sku_day (house_id, sku_id, day, open_mkt, close_mkt, low_mkt, high_mkt,"
        " median_mkt, low_min, avg_qty, sold_qty, sold_value, expired_qty, cancelled_qty,"
        " new_qty, n_snapshots) SELECT 111, %s, %s::date - k, 100, 100, 90, 110, 100, 90, 5, 1,"
        " 100, 0, 0, 1, 24 FROM generate_series(0, %s) k",
        (sku, T.date(), n - 1),
    )


def test_all_range_shows_the_days_before_the_hourly_rows(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
) -> None:
    """Sku 1 has 61 hourly rows (2.5 days) and 200 days in `sku_day`. The chart's "All"
    sends no `from`: the answer was the hourly rows only, so "All" meant "what the
    hourly table still holds"."""
    _days(db, 1, 200)
    body = _get(mapi, "/api/sku/1/history")
    assert (body["res"], body["bucket_hours"], len(body["points"])) == ("day", 24, 200)
    assert body["points"][0]["day"] == "2026-06-04" and body["points"][-1]["day"] == "2026-12-20"
    # the answer's range is that of its rows: the first day's start, the newest snapshot
    assert body["from"] == body["points"][0]["ts"] == "2026-06-03T22:00:00Z"
    assert body["to"] == "2026-12-20T12:03:00Z"
    # a range inside the hourly rows is still hourly, and so is an explicit `res=hour`
    assert _get(mapi, "/api/sku/1/history?from=2026-12-19T00:00:00Z")["res"] == "hour"
    assert len(_get(mapi, "/api/sku/1/history?res=hour")["points"]) == 61


def test_all_range_stays_hourly_while_the_hourly_rows_hold_every_day(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
) -> None:
    """`sku_day` has only the days the hourly rows cover (the first weeks of an
    installation): nothing older to show, the hourly series is the whole history."""
    _days(db, 1, 3)  # 2026-12-18 to 2026-12-20, the days of the 61 hourly rows
    body = _get(mapi, "/api/sku/1/history")
    assert (body["res"], len(body["points"]), body["from"]) == ("hour", 61, "2026-12-18T00:03:00Z")


def test_a_sku_with_daily_history_only_has_a_chart(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
) -> None:
    """Sku 6 was listed months ago: its hourly rows are gone, 200 days are in `sku_day`.
    The answer was `points: []` on every range."""
    _days(db, 6, 200)
    body = _get(mapi, "/api/sku/6/history")
    assert (body["res"], len(body["points"])) == ("day", 200)
    assert (body["from"], body["to"]) == ("2026-06-03T22:00:00Z", "2026-12-19T23:00:00Z")
    part = _get(mapi, "/api/sku/6/history?from=2026-12-01T00:00:00Z")
    assert (part["res"], part["points"][0]["day"], len(part["points"])) == ("day", "2026-12-01", 20)


# ---------------------------------------------------------------- B-3: the bar across a gap


def test_hourly_history_carries_the_minutes_its_flows_cover(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
) -> None:
    """Flows are counted between two snapshots of the stream, `gap_minutes` apart: 60 as
    a rule, 179 across the weekly maintenance, NULL (with the flows) on a first row or
    after a longer gap. The endpoint sent `sold_qty` without the minutes, so the chart
    drew three hours of sales as one hour's bar."""
    db.execute(
        "UPDATE sku_hour SET sold_qty = 6, gap_minutes = 179"
        " WHERE house_id = 111 AND sku_id = 1 AND ts = %s",
        (T,),
    )
    db.execute(
        "UPDATE sku_hour SET sold_qty = NULL, gap_minutes = NULL"
        " WHERE house_id = 111 AND sku_id = 1 AND ts = %s",
        (T - timedelta(hours=60),),
    )
    pts = _get(mapi, "/api/sku/1/history")["points"]
    assert [(p["sold_qty"], p["gap_minutes"]) for p in pts[:2]] == [(None, None), (2, 60)]
    assert (pts[-1]["sold_qty"], pts[-1]["gap_minutes"]) == (6, 179)

    # buckets of two hours: the minutes are summed like the flows, over the same rows
    frm = (T - timedelta(hours=4000)).isoformat().replace("+00:00", "Z")
    body = _get(mapi, f"/api/sku/1/history?from={frm}&res=hour")
    got = [(p["sold_qty"], p["gap_minutes"]) for p in body["points"]]
    assert body["bucket_hours"] == 2
    assert got == [(2, 60)] + [(4, 120)] * 29 + [(6, 179)]

    # a row with the minutes of its stream and no flows of its own does not add minutes
    db.execute(
        "UPDATE sku_hour SET sold_qty = NULL WHERE house_id = 111 AND sku_id = 1 AND ts = %s",
        (T - timedelta(hours=1),),
    )
    last = _get(mapi, f"/api/sku/1/history?from={frm}&res=hour")["points"][-2]
    assert (last["sold_qty"], last["gap_minutes"]) == (2, 60)


# ---------------------------------------------------------------- h2-12: a price as a float


@pytest.mark.parametrize(
    ("cost", "n", "unit"),
    [(1_700, 15, 113), (100, 2, 50), (1_705, 2, 853), (5, 2, 3), (1, 3, 0), (0, 4, 0)],
)
def test_the_unit_cost_of_a_reagent_is_whole_copper(cost: int, n: int, unit: int) -> None:
    """Money is integer copper, rounded half up: 1,700 for 15 units was stored and sent as
    113.33333333333333, 100 for 2 as 50.0."""
    got = cr.part_json(cr.Acquired(item=1, n=n, source="ah", cost=cost))["unit_cost"]
    assert got == unit and type(got) is int


def test_a_reagent_without_a_source_has_no_unit_cost() -> None:
    assert cr.part_json(cr.Acquired(item=1, n=3, source=None, cost=None))["unit_cost"] is None
    assert cr.part_json(cr.Acquired(item=1, n=0, source="ah", cost=0))["unit_cost"] is None


def test_the_recipe_page_gets_no_price_as_a_float(
    ctx: tuple[TestClient, psycopg.Connection],  # noqa: F811
) -> None:
    """`GET /api/recipes/{id}` on the seeded crafting example (the job computed it)."""

    def units(parts: list[dict[str, Any]]) -> list[Any]:
        return [x for p in parts for x in (p["unit_cost"], *units(p.get("parts") or []))]

    c, _ = ctx
    got = units(_get(c, f"/api/recipes/{RECIPE}")["calc"]["details"]["reagents"])
    assert got and all(type(u) is int for u in got if u is not None), got


# ---------------------------------------------------------------- to check: watchlist ties


@pytest.mark.parametrize("sort", ["name", "added_at"])
def test_watchlist_order_is_fixed_when_one_sku_is_watched_on_two_houses(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
    sort: str,
) -> None:
    """The sort ended in the sku id, which two rows share when the sku is watched on two
    houses: their order was left to the database, and pages of one row could show one of
    them twice. The house id is the last key."""
    db.execute(
        "INSERT INTO watchlist (user_id, sku_id, house_id, added_at)"
        " SELECT user_id, 1, h, %s FROM app_user, unnest(ARRAY[114, 111]) h WHERE is_admin",
        (T,),
    )
    for order in ("asc", "desc"):
        url = f"/api/watchlist?sort={sort}&order={order}"
        whole = [(r["sku_id"], r["house_id"]) for r in _get(mapi, url)["items"]]
        assert whole == [(1, 111), (1, 114)], (order, whole)
        pages = [_get(mapi, f"{url}&limit=1&offset={k}")["items"][0]["house_id"] for k in (0, 1)]
        assert pages == [111, 114]


# ---------------------------------------------------------------- to check: <embed> in a tooltip


def test_an_embed_tag_does_not_swallow_the_rest_of_the_tooltip() -> None:
    """`embed` has no content and no end tag. It was counted as an element dropped with
    its content, which never ended: everything after it was lost."""
    assert sanitize("<b>before</b><embed src=x><b>after</b>") == "<b>before</b><b>after</b>"
    assert sanitize("<embed src=x></embed><b>after</b>") == "<b>after</b>"
    # the tag still drops, with its attributes, and opens or closes nothing else
    assert sanitize("<embed src=x onload=alert(1)>") is None
    assert sanitize("<script><embed></script><b>x</b>") == "<b>x</b>"
    assert sanitize("<iframe><embed></embed>inside</iframe><b>x</b>") == "<b>x</b>"
    assert sanitize("<embed><script>alert(1)</script><b>x</b>") == "<b>x</b>"


# ---------------------------------------------------------------- to check: crafting search


def test_the_crafting_search_reads_wildcards_as_text(
    ctx: tuple[TestClient, psycopg.Connection],  # noqa: F811
) -> None:
    """An older point of the review: `%` and `_` in the search text of the crafting table
    matched every recipe. The text is escaped (as on Market); no test said so."""
    c, _ = ctx

    def found(q: str) -> list[int]:
        return sorted(r["recipe_id"] for r in _get(c, f"/api/crafting?q={q}")["rows"])

    assert found("") == sorted([RECIPE, SUB_RECIPE])
    assert found("smelt") == [SUB_RECIPE] and found("SYNTHETIC+BL") == [RECIPE]
    for text in ("%25", "_", "s%25t", "Synthetic_Blade", "%5C"):
        assert found(text) == [], text


# ---------------------------------------------------------------- to check: recipe coverage


def test_recipe_coverage_names_items_listed_within_the_week_on_any_house(
    db: psycopg.Connection,
) -> None:
    """An older point of the review: the report's query for recipes without a product
    joined `sku_hour` by the sku alone, which the table's key (house, sku, time) cannot
    serve: it read the whole week's index once per candidate (172 ms for 40 candidates
    on 3.5 million rows, 2 ms with the house in the join). The answer is the same."""
    migrate(db)
    now = db.execute("SELECT date_trunc('hour', now())").fetchone()
    assert now is not None
    names = {1: "Elixir of Tests", 2: "Old Potion", 3: "Never Listed", 4: "Flask of Two Houses"}
    for item_id, name in names.items():
        db.execute(
            "INSERT INTO item (item_id, name, status) VALUES (%s, %s, 'ok')", (item_id, name)
        )
        db.execute("INSERT INTO sku (sku_id, item_id) VALUES (%s, %s)", (item_id, item_id))
    db.execute("INSERT INTO profession (profession_id, name) VALUES (171, 'Alchemy')")
    for recipe_id, name in ((1, "elixir of tests"), (2, "Old Potion"), (3, "Never Listed")):
        db.execute(
            "INSERT INTO recipe (recipe_id, profession_id, name, source, status)"
            " VALUES (%s, 171, %s, 'blizzard', 'no_product')",
            (recipe_id, name),
        )
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, source, status)"
        " VALUES (4, 171, 'Flask of Two Houses', 'blizzard', 'no_product')"
    )
    seen = ((117, 1, 2), (111, 2, 9), (111, 4, 1), (114, 4, 3))  # house, sku, days ago
    for house, sku, days in seen:
        ts = now[0] - timedelta(days=days)
        db.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
        db.execute(
            "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
            " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct)"
            " VALUES (%s, %s, %s, 1, 100, 100, 100, 5, 1, 0, 5, 5, 5)",
            (house, sku, ts),
        )
    got = [(u["recipe_id"], u["items"]) for u in recipes.coverage(db)["unresolved_traded"]]
    assert sorted(got) == [(1, [1]), (4, [4])]  # item 2 was listed 9 days ago, item 3 never


# ---------------------------------------------------------------- spec 09 section 1, as built


def test_what_the_corrected_spec_sentences_say(mapi: TestClient) -> None:  # noqa: F811
    """Spec 09 section 1 said "an unknown sort is a 400" and "a house that is not
    collected is a 400" for every endpoint. Two exceptions are now written down."""
    _get(mapi, "/api/market?sort=nope", 400)
    _get(mapi, "/api/sku/1/book?sort=nope", 422)  # the book's only sort is a pattern
    _get(mapi, "/api/market?house=999", 400)
    assert mapi.put("/api/watchlist", json={"sku_id": 1}).status_code == 200
    assert len(_get(mapi, "/api/watchlist")["items"]) == 1  # no default house: every row
    assert _get(mapi, "/api/watchlist?house=999")["items"] == []  # only a filter
    # the lists that are not paged ignore `limit`, or take it alone
    assert _get(mapi, "/api/opportunities?limit=5")["truncated"] is False
    assert _get(mapi, "/api/items/search?q=a&limit=51", 422)
