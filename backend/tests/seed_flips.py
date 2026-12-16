"""Seed the synthetic house of `tests.seed_screens` with order books, vendor prices, a
budget and opportunities, for the P08 page checks and screenshots. Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_flips

Replaces the public schema of $DATABASE_URL (through seed_screens). Every item is named
"Synthetic ...", so a screenshot cannot be mistaken for real advice.
"""

from __future__ import annotations

import os
from pathlib import Path

import orjson
import psycopg
from psycopg.types.json import Jsonb

from fah.analytics.latest import refresh_all
from fah.strategy import generate
from tests import seed_screens

# Book shape per sku: (share of the newest market price, units). sku 6 is the dip.
BOOKS: dict[int, list[tuple[float, int]]] = {
    1: [(0.97, 6), (1.0, 40), (1.04, 80)],
    2: [(0.98, 30), (1.02, 200)],
    4: [(0.99, 400), (1.02, 2_000)],
    5: [(0.98, 100), (1.0, 500)],
    6: [(0.80, 30), (0.84, 25), (0.95, 40), (1.0, 300)],
}
VENDOR_SKU = 7
VENDOR_BOOK = [(3_000, 20), (4_900, 10), (6_000, 50)]  # a vendor pays 5,000
FIXTURES = Path(__file__).parent / "fixtures"


def _tooltip(name: str) -> str:
    return str(orjson.loads((FIXTURES / name).read_bytes())["tooltip"])


def main() -> None:
    seed_screens.main()
    url = os.environ["DATABASE_URL"]
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("UPDATE item SET vendor_sell = 1000 WHERE item_id BETWEEN 90001 AND 90006")
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
            " subclass_id, class_name, subclass_name, vendor_sell) VALUES"
            " (90007, 'Synthetic Dust (vendor flip)', true, 'ok', 2, 7, 5, 'Trade Goods',"
            " 'Synthetic', 5000)"
        )
        db.execute("INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (7, 90007, '')")
        newest = db.execute("SELECT max(ts) FROM sku_hour WHERE house_id = 111").fetchone()
        assert newest is not None
        end = newest[0]
        for sku, levels in BOOKS.items():
            row = db.execute(
                "SELECT mkt_price FROM sku_hour WHERE house_id = 111 AND sku_id = %s AND ts = %s",
                (sku, end),
            ).fetchone()
            assert row is not None
            for share, qty in levels:
                db.execute(
                    "INSERT INTO book_level VALUES (111, 'commodities', %s, %s, %s, 1)",
                    (sku, round(row[0] * share), qty),
                )
        for price, qty in VENDOR_BOOK:
            db.execute(
                "INSERT INTO book_level VALUES (111, 'commodities', %s, %s, %s, 1)",
                (VENDOR_SKU, price, qty),
            )
        for key, value in (("budget", 20_000_000), ("risk_profile", "aggressive")):
            db.execute(
                "INSERT INTO setting (key, value) VALUES (%s, %s)"
                " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, Jsonb(value)),
            )
        # Tooltips (P08 task 13): sku 6 has its item's (a recorded Wowhead fixture), sku 7
        # none, sku 9 is a suffixed sku of the bonus key's sample item (its ?bonus= one).
        db.execute(
            "UPDATE item SET tooltip = %s, tooltip_status = 'ok' WHERE item_id = 90006",
            (_tooltip("wowhead_19019.json"),),
        )
        db.execute("UPDATE item SET tooltip_status = 'none' WHERE item_id = 90007")
        db.execute(
            "INSERT INTO item (item_id, name, status, quality, tooltip_status)"
            " VALUES (90009, 'Synthetic Boots', 'ok', 2, 'none')"
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key, suffix_name)"
            " VALUES (9, 90009, '12742', 'of Frost Protection')"
        )
        db.execute(
            "INSERT INTO bonus_suffix (bonus_key, suffix_name, status, source, sample_item_id,"
            " tooltip, tooltip_at) VALUES ('12742', 'of Frost Protection', 'ok', 'wowhead',"
            " 90009, %s, now())",
            (_tooltip("wowhead_14176_bonus_12742.json"),),
        )
        refresh_all(db)
        print(generate.run_house(db, 111))


if __name__ == "__main__":
    main()
