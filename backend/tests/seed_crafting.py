"""Seed the P08 page-check house (`tests.seed_flips`) with recipes for the P09 page checks
and screenshots. Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_crafting

Replaces the public schema of $DATABASE_URL (through seed_flips). On top of the spec 08
worked example (`tests.craft_seed`: Synthetic Blade, Smelt Synthetic Ore) it adds a
profitable recipe that becomes a craft opportunity (Synthetic Greatsword), one with a
cooldown (Cure Synthetic Hide), one that cannot be supplied (Synthetic Circlet), a
recipe item for the payback line, and two characters. Every name starts "Synthetic".
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import psycopg
from psycopg.types.json import Jsonb

from fah.strategy import craft_job
from tests import seed_flips
from tests.craft_seed import R1, R2, seed_example

BAR, GEM, SWORD, HIDE, CIRCLET, PLANS = 91020, 91021, 91030, 91031, 91032, 91040
SWORD_RECIPE, HIDE_RECIPE, CIRCLET_RECIPE = 990010, 990011, 990012


def _sku(db: psycopg.Connection, item: int) -> int:
    row = db.execute(
        "INSERT INTO sku (item_id, bonus_key) VALUES (%s, '') RETURNING sku_id", (item,)
    ).fetchone()
    assert row is not None
    return int(row[0])


def main() -> None:
    seed_flips.main()
    now = datetime.now(UTC)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        # the earlier seeds insert sku ids by hand; move the sequence past them
        db.execute("SELECT setval(pg_get_serial_sequence('sku', 'sku_id'), max(sku_id)) FROM sku")
        seed_example(db, now)
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
            " class_name, vendor_sell) VALUES"
            " (%s, 'Synthetic Bar', true, 'ok', 1, 7, 'Trade Goods', 500),"
            " (%s, 'Synthetic Gem', true, 'ok', 3, 7, 'Trade Goods', 2000),"
            " (%s, 'Synthetic Greatsword', false, 'ok', 3, 2, 'Weapon', 5000),"
            " (%s, 'Synthetic Cured Hide', true, 'ok', 1, 7, 'Trade Goods', 300),"
            " (%s, 'Synthetic Circlet', false, 'ok', 3, 4, 'Armor', 8000),"
            " (%s, 'Plans: Synthetic Greatsword', false, 'ok', 2, 9, 'Recipe', 2500)",
            (BAR, GEM, SWORD, HIDE, CIRCLET, PLANS),
        )
        sku = {i: _sku(db, i) for i in (BAR, GEM, SWORD, HIDE, CIRCLET, PLANS)}
        books = {
            BAR: [(2_000, 30), (2_500, 40), (3_000, 100)],
            SWORD: [(30_000, 3), (32_000, 5)],
            HIDE: [(1_000, 5), (1_100, 20)],
            PLANS: [(50_000, 1)],
        }
        for item, levels in books.items():
            for price, qty in levels:
                db.execute(
                    "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
                    " VALUES (111, 'commodities', %s, %s, %s, 1)",
                    (sku[item], price, qty),
                )
        for item, tier, fv, fv_cons, sold in (
            (SWORD, "A", 31_000, 29_000, 10.0),
            (HIDE, "B", 900, 820, 3.0),
        ):
            db.execute(
                "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons,"
                " vol, slope_7d, sold_per_day, days_seen) VALUES (111, %s, %s, %s, %s, %s, %s,"
                " 0.05, 0.0, %s, 14)",
                (sku[item], now, now, tier, fv, fv_cons, sold),
            )
        db.execute(
            "INSERT INTO profession (profession_id, name) VALUES (165, 'Leatherworking')"
            " ON CONFLICT DO NOTHING"
        )
        db.execute(
            "INSERT INTO recipe (recipe_id, profession_id, tier, category, name, crafted_item_id,"
            " source, status, product_by, raw, cooldown_s) VALUES"
            " (%s, 164, 'Blacksmithing', 'Blades', 'Synthetic Greatsword', %s, 'blizzard',"
            " 'ok', 'api', %s, NULL),"
            " (%s, 165, 'Leatherworking', 'Materials', 'Cure Synthetic Hide', %s, 'blizzard',"
            " 'ok', 'api', %s, 72000),"
            " (%s, 164, 'Blacksmithing', 'Helms', 'Synthetic Circlet', %s, 'blizzard', 'ok',"
            " 'api', %s, NULL)",
            (
                SWORD_RECIPE,
                SWORD,
                Jsonb({}),
                HIDE_RECIPE,
                HIDE,
                Jsonb({}),
                CIRCLET_RECIPE,
                CIRCLET,
                Jsonb({}),
            ),
        )
        db.execute(
            "INSERT INTO recipe_reagent (recipe_id, item_id, qty) VALUES"
            " (%s, %s, 4), (%s, %s, 2), (%s, %s, 1), (%s, %s, 2), (%s, %s, 1)",
            (
                *(SWORD_RECIPE, BAR, SWORD_RECIPE, R2, HIDE_RECIPE, R1),
                *(CIRCLET_RECIPE, BAR, CIRCLET_RECIPE, GEM),
            ),
        )
        # skills from recipe items (spec 08 section 2b): the sword at 260, the circlet at
        # 310, more than Synthmain's 300
        db.execute(
            "UPDATE item SET skill_profession_id = 164, skill_level = 260 WHERE name ="
            " 'Plans: Synthetic Greatsword'"
        )
        db.execute(
            "INSERT INTO item (item_id, name, status, quality, class_id, class_name, source,"
            " skill_profession_id, skill_level) VALUES"
            " (990109, 'Plans: Synthetic Circlet', 'ok', 2, 9, 'Recipe', 'blizzard', 164, 310)"
            " ON CONFLICT DO NOTHING"
        )
        db.execute(
            "INSERT INTO setting (key, value) VALUES ('characters', %s)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (
                Jsonb(
                    [
                        {
                            "name": "Synthmain",
                            "house_id": 111,
                            "professions": [{"id": 164, "skill": 300}, {"id": 165, "skill": 250}],
                        },
                        {"name": "Synthalt", "house_id": 111, "professions": [{"id": 165}]},
                    ]
                ),
            ),
        )
        print(craft_job.run_house(db, 111, now))


if __name__ == "__main__":
    main()
