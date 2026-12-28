"""The transmutes with their real recipe ids (so that `recipe_overrides.yaml` gives them their
group) on house 111, at the prices that show the flaws of December 2026: smelting the bars is
cheaper than buying them, and the reagents of Arcanite sell below what they cost."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

ALCHEMY, MINING = 171, 186
ORE, BAR, CRYSTAL, ARCANITE_BAR = 10620, 12359, 12363, 12360
UNDEATH, WATER, RECIPE_ITEM = 12808, 7080, 12958
ARCANITE, SMELT, TO_WATER = 9840, 8796, 9947  # recipe ids
H47, H23 = 169_200, 82_800

_ITEMS = [  # id, name, quality, class, vendor pays
    (ORE, "Thorium Ore", 1, 7, 250),
    (BAR, "Thorium Bar", 1, 7, 600),
    (CRYSTAL, "Arcane Crystal", 2, 7, 1_000),
    (ARCANITE_BAR, "Arcanite Bar", 2, 7, 1_000),
    (UNDEATH, "Essence of Undeath", 2, 7, 400),
    (WATER, "Essence of Water", 2, 7, 400),
]
_BOOKS = {
    ORE: [(3_000, 400)],
    BAR: [(9_400, 200)],
    CRYSTAL: [(142_000, 60)],
    ARCANITE_BAR: [(305_000, 20)],
    UNDEATH: [(20_000, 60)],
    WATER: [(45_000, 20)],
}
_SALES = {  # fair value, the careful one, sold a day
    ORE: (3_000, 2_900, 400.0),
    BAR: (9_400, 9_200, 200.0),
    CRYSTAL: (142_000, 140_000, 40.0),
    ARCANITE_BAR: (303_000, 298_000, 25.0),
    UNDEATH: (20_000, 19_500, 60.0),
    WATER: (45_000, 44_000, 25.0),
}


def alchemist(name: str, skill: int | None = 300, *more: int, house: int = 111) -> dict[str, Any]:
    """A character for the setting `characters`; `more`: ids of further professions."""
    profs = [{"id": ALCHEMY, "skill": skill}, *({"id": p, "skill": 300} for p in more)]
    return {"name": name, "house_id": house, "professions": profs}


def seed_transmutes(db: psycopg.Connection, now: datetime, house: int = 111) -> dict[int, int]:
    """The rows; returns the sku of each item."""
    skus: dict[int, int] = {}
    for item, name, quality, cls, vendor in _ITEMS:
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id,"
            " class_name, vendor_sell) VALUES (%s, %s, true, 'ok', %s, %s, 'Trade Goods', %s)",
            (item, name, quality, cls, vendor),
        )
        row = db.execute(
            "INSERT INTO sku (item_id, bonus_key) VALUES (%s, '') RETURNING sku_id", (item,)
        ).fetchone()
        assert row is not None
        skus[item] = int(row[0])
        for price, qty in _BOOKS[item]:
            db.execute(
                "INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
                " VALUES (%s, 'commodities', %s, %s, %s, 1)",
                (house, skus[item], price, qty),
            )
        fv, cons, sold = _SALES[item]
        db.execute(
            "INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, tier, fv, fv_cons, vol,"
            " slope_7d, sold_per_day, days_seen) VALUES (%s, %s, %s, %s, 'A', %s, %s, 0.05, 0.0,"
            " %s, 14)",
            (house, skus[item], now, now, fv, cons, sold),
        )
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES"
        " (%s, 'auctions', %s, %s), (%s, 'commodities', %s, %s) ON CONFLICT DO NOTHING",
        (house, now, now, house, now, now),
    )
    db.execute(
        "INSERT INTO profession (profession_id, name) VALUES (171, 'Alchemy'), (186, 'Mining')"
        " ON CONFLICT DO NOTHING"
    )
    for rid, prof, name, product, cooldown, reagents in (
        (ARCANITE, ALCHEMY, "Transmute: Arcanite", ARCANITE_BAR, H47, [(BAR, 1), (CRYSTAL, 1)]),
        (TO_WATER, ALCHEMY, "Transmute: Undeath to Water", WATER, H23, [(UNDEATH, 1)]),
        (SMELT, MINING, "Smelt Thorium", BAR, None, [(ORE, 1)]),
    ):
        db.execute(
            "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
            " yield_max, cooldown_s, source, status, product_by, raw)"
            " VALUES (%s, %s, %s, %s, 1, 1, %s, 'blizzard', 'ok', 'api', %s)",
            (rid, prof, name, product, cooldown, Jsonb({})),
        )
        for item, qty in reagents:
            db.execute("INSERT INTO recipe_reagent VALUES (%s, %s, %s)", (rid, item, qty))
    return skus


def teach_arcanite(db: psycopg.Connection, price: int = 1_500_000, house: int = 111) -> None:
    """The item that teaches Arcanite, Alchemy 275, as Blizzard spells it, and one for sale."""
    db.execute(
        "INSERT INTO item (item_id, name, is_commodity, status, quality, class_id, source,"
        " skill_profession_id, skill_level) VALUES (%s, 'Recipe: Transmute Arcanite', false,"
        " 'ok', 1, 9, 'blizzard', %s, 275)",
        (RECIPE_ITEM, ALCHEMY),
    )
    db.execute(
        "WITH s AS (INSERT INTO sku (item_id, bonus_key) VALUES (%s, '') RETURNING sku_id)"
        " INSERT INTO book_level (house_id, kind, sku_id, unit_price, qty, n_auctions)"
        " SELECT %s, 'auctions', sku_id, %s, 1, 1 FROM s",
        (RECIPE_ITEM, house, price),
    )
