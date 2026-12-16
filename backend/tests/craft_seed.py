"""The spec 08 worked example as database rows (house 111), for the crafting job and API
tests and the P09 screenshots. Items are named "Synthetic ..."."""

from __future__ import annotations

from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

R1, R2, R3, PRODUCT, SUB = 91001, 91002, 91003, 91010, 91011
RECIPE, SUB_RECIPE = 990001, 990002


def seed_example(db: psycopg.Connection, now: datetime, house: int = 111) -> None:
    """Recipe 990001: 3 x R1 (book 100x5, 120x10) + 1 x R2 (vendor 50) -> 1 product (book
    600x2, 650x10, fv 640, fv_cons 615, 30 sold a day, vendor_sell 40). Recipe 990002
    (Blacksmithing too) makes R1 from 2 x R3 (vendor 30), so sub-crafting R1 costs 60."""
    db.execute(
        "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
        " class_name, vendor_sell) VALUES"
        " (%s, 'Synthetic Ore', true, 'ok', 1, 7, 'Trade Goods', 5),"
        " (%s, 'Synthetic Flux', true, 'ok', 1, 7, 'Trade Goods', 12),"
        " (%s, 'Synthetic Sand', true, 'ok', 1, 7, 'Trade Goods', 7),"
        " (%s, 'Synthetic Blade', false, 'ok', 2, 2, 'Weapon', 40),"
        " (%s, 'Recipe: Synthetic Blade', false, 'ok', 2, 9, 'Recipe', 100)"
        " ON CONFLICT (item_id) DO NOTHING",
        (R1, R2, R3, PRODUCT, SUB),
    )
    skus = {}
    for item in (R1, R2, R3, PRODUCT, SUB):
        row = db.execute(
            "INSERT INTO sku (item_id, bonus_key) VALUES (%s, '')"
            " ON CONFLICT (item_id, bonus_key) DO UPDATE SET bonus_key = ''"
            " RETURNING sku_id",
            (item,),
        ).fetchone()
        assert row is not None
        skus[item] = int(row[0])
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES"
        " (%s, 'auctions', %s, %s), (%s, 'commodities', %s, %s)",
        (house, now, now, house, now, now),
    )
    for item, levels in (
        (R1, [(100, 5), (120, 10)]),
        (PRODUCT, [(600, 2), (650, 10)]),
        (SUB, [(5_000, 1)]),
    ):
        for price, qty in levels:
            db.execute(
                "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
                " VALUES (%s, 'commodities', %s, %s, %s, 1)",
                (house, skus[item], price, qty),
            )
    db.execute(
        "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons, vol,"
        " slope_7d, sold_per_day, days_seen) VALUES (%s, %s, %s, %s, 'A', 640, 615, 0.05,"
        " 0.0, 30.0, 14)",
        (house, skus[PRODUCT], now, now),
    )
    db.execute(
        "INSERT INTO vendor_item (item_id, price) VALUES (%s, 50), (%s, 30)"
        " ON CONFLICT (item_id) DO NOTHING",
        (R2, R3),
    )
    db.execute(
        "INSERT INTO profession (profession_id, name) VALUES (164, 'Blacksmithing')"
        " ON CONFLICT DO NOTHING"
    )
    db.execute(
        "INSERT INTO recipe (recipe_id, profession_id, tier, category, name, crafted_item_id,"
        " source, status, product_by, raw) VALUES"
        " (%s, 164, 'Blacksmithing', 'Blades', 'Synthetic Blade', %s, 'blizzard', 'ok', 'api', %s),"
        " (%s, 164, 'Blacksmithing', 'Materials', 'Smelt Synthetic Ore', %s, 'blizzard', 'ok',"
        " 'api', %s)",
        (RECIPE, PRODUCT, Jsonb({}), SUB_RECIPE, R1, Jsonb({})),
    )
    db.execute(
        "INSERT INTO recipe_reagent (recipe_id, item_id, qty) VALUES"
        " (%s, %s, 3), (%s, %s, 1), (%s, %s, 2)",
        (RECIPE, R1, RECIPE, R2, SUB_RECIPE, R3),
    )
