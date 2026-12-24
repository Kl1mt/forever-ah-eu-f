"""Spec 11 section 6: the inferred sales against the sales users logged."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from fah.backtest.truth import MIN_SALES, Flow, Sale, load, summarize, verdict
from fah.db.migrate import migrate

T = datetime(2026, 12, 20, 12, 30, tzinfo=UTC)
SALE = Sale(T, 10, 10_000)  # 10 units at 1,000


def flow(sold: int, price: int, other: int = 0, h: int = 0) -> Flow:
    return Flow(T - timedelta(hours=h), sold, sold * price, other)


def test_verdicts() -> None:
    assert verdict(SALE, []) == "nothing"
    assert verdict(SALE, [flow(0, 0)]) == "nothing"
    assert verdict(SALE, [flow(0, 0, other=10)]) == "not_sold"
    assert verdict(SALE, [flow(3, 1_000)]) == "match"
    assert verdict(SALE, [flow(3, 1_100)]) == "match"  # exactly 10% dearer
    assert verdict(SALE, [flow(3, 1_101)]) == "too_dear"
    assert verdict(SALE, [flow(3, 899)]) == "too_cheap"
    assert verdict(SALE, [flow(3, 500), flow(3, 1_300)]) == "too_dear"  # the nearer one
    assert verdict(SALE, [flow(3, 500), flow(1, 950, h=20)]) == "match"


def test_summary_needs_thirty_sales() -> None:
    rows = [(SALE, [flow(12, 1_000)])] * 20 + [(SALE, [flow(3, 1_000)])] * 4
    rows += [(SALE, [flow(0, 0, other=10)])] * 5
    assert summarize(rows) == {"n": 29, "needed": MIN_SALES, "enough": False}
    s = summarize([*rows, (SALE, [])])
    assert s["enough"] is True and s["n"] == 30
    assert s["matched"] == pytest.approx(24 / 30)
    assert s["verdicts"] == {
        "match": 24, "too_dear": 0, "too_cheap": 0, "not_sold": 5, "nothing": 1,
    }  # fmt: skip
    assert s["low"] == pytest.approx(10 / 30)  # 4 with 3 units, 5 and 1 with none


@pytest.mark.db
def test_the_flows_of_the_day_before_a_logged_sale(db: psycopg.Connection) -> None:
    """Snapshots hourly at :03 for two days; a sale logged at 12:30 on the second day sees
    the flows from 12:30 the day before to 13:03; one logged in the first hours and one
    after the newest snapshot are left out."""
    t0 = datetime(2026, 12, 19, 0, 3, tzinfo=UTC)
    migrate(db)
    with db.transaction():
        db.execute(
            "INSERT INTO item (item_id, name, status) VALUES (1, 'x', 'ok') ON CONFLICT DO NOTHING"
        )
        sku = db.execute(
            "INSERT INTO sku (item_id, bonus_key) VALUES (1, '') RETURNING sku_id"
        ).fetchone()
        assert sku is not None
        uid = db.execute(
            "INSERT INTO app_user (username, password_hash) VALUES ('t', 'x') RETURNING user_id"
        ).fetchone()
        assert uid is not None
        db.execute("SELECT ensure_sku_hour_partitions(%s, %s)", (t0, t0 + timedelta(days=2)))
        for h in range(40):
            ts = t0 + timedelta(hours=h)
            snap = db.execute(
                "INSERT INTO snapshot (house_id, kind, ts, processed_at, flows_done)"
                " VALUES (111, 'commodities', %s, now(), true) RETURNING snapshot_id",
                (ts,),
            ).fetchone()
            assert snap is not None
            db.execute(
                "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, qty, n_auctions,"
                " n_bid_only, qty_5pct, qty_10pct, qty_25pct, sold_qty, sold_value)"
                " VALUES (111, %s, %s, %s, 5, 1, 0, 0, 0, 0, %s, %s)",
                (sku[0], ts, snap[0], h, h * 1_000),
            )
        for at in (t0 + timedelta(hours=2), T, t0 + timedelta(hours=60)):
            db.execute(
                "INSERT INTO trade (user_id, ts, house_id, sku_id, side, qty, unit_price, total)"
                " VALUES (%s, %s, 111, %s, 'sell', 10, 1000, 10000)",
                (uid[0], at, sku[0]),
            )
    [(sale, flows)] = load(db)
    assert sale == Sale(T, 10, 10_000)
    # 13:03 on the 19th (hour 13) to 13:03 on the 20th (hour 37)
    assert [f.sold for f in flows] == list(range(13, 38))
    assert verdict(sale, flows) == "match"
