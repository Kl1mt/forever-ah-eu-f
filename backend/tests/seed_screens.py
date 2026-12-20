"""Seed a database with a synthetic house for page screenshots (P07): items with a
weekly cycle, a daily cycle only, and too little history. Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_screens

Replaces the public schema of $DATABASE_URL. The items are named "Synthetic ..." so a
screenshot cannot be mistaken for real market data.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from fah.analytics import rollup, stats_job
from fah.analytics.latest import refresh_all
from fah.db.migrate import migrate
from tests import seed_onboarded
from tests.synth_house import SkuSpec, seed

# Raid nights (Wednesday, Sunday) dearer in the evening; Tuesday evenings cheap.
RAID = (0.0, -0.06, 0.12, 0.02, 0.0, 0.03, 0.10)
SKUS = [
    (
        1,
        "Synthetic Flask (weekly cycle)",
        SkuSpec(1, 40, 450_000, amp=0.05, sold_per_hour=4, week=RAID),
    ),
    (
        2,
        "Synthetic Herb (daily cycle only)",
        SkuSpec(2, 14, 12_000, amp=0.08, drift=-0.01, sold_per_hour=6),
    ),
    # 45 hourly points: two covered days (12 priced snapshots each) at every hour of the
    # day. With 48 the points fell 12 + 24 + 12 on three realm days when the seed ran
    # between 11:00 and 12:00 realm time, and the item had a fair value after all.
    (3, "Synthetic Gem (not enough history)", SkuSpec(3, 1.9, 80_000, sold_per_hour=1)),
    (4, "Synthetic Ore (flat, liquid)", SkuSpec(4, 40, 9_000, noise=0.03, sold_per_hour=30)),
    (5, "Synthetic Cloth (falling)", SkuSpec(5, 30, 4_000, drift=-0.03, sold_per_hour=10)),
    (6, "Synthetic Leather (cheap now)", SkuSpec(6, 30, 25_000, noise=0.02, sold_per_hour=8)),
]


def main() -> None:
    url = os.environ["DATABASE_URL"]
    state = Path(os.environ.get("DATA_DIR", "../data")) / "state"
    end = datetime.now(UTC).replace(minute=3, second=0, microsecond=0)
    if end > datetime.now(UTC):
        end -= timedelta(hours=1)
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(db)
        for sku, name, _ in SKUS:
            db.execute(
                "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
                " subclass_id, class_name, subclass_name) VALUES"
                " (%s, %s, true, 'ok', 1, 7, 5, 'Trade Goods', 'Synthetic')",
                (90000 + sku, name),
            )
            db.execute(
                "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, '')",
                (sku, 90000 + sku),
            )
        seed(db, end, 41 * 24, [s for _, _, s in SKUS])
        # sku 6: the newest price 15% under its week, so z is strongly negative
        db.execute(
            "UPDATE sku_hour SET mkt_price = mkt_price * 85 / 100, min_price = min_price * 85 / 100"
            " WHERE sku_id = 6 AND ts = %s",
            (end,),
        )
        rollup.rollup_range(db, (end - timedelta(days=42)).date(), end.date(), pad_days=1)
        detail = stats_job.run_house(db, 111, state, seasonal=True, full="all")
        refresh_all(db)
        seed_onboarded.finish(db)
    print(f"seeded house 111 up to {end.isoformat()}: {detail.get('seasonality')}")


if __name__ == "__main__":
    main()
