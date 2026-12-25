"""Seed the P09B page-check users (`tests.seed_users`) for the P18 page check of the import.
Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_addon    # the database
    uv run python -m tests.seed_addon FOLDER                           # what the page check sends

The admin gets what stands behind the two evenings of `tests.addon.example`: their items, the
trades that were in the ledger, a plan for one of the purchases, and trades on Blackwater, without
which no house is asked. The rest happens while the page check runs, and stands in the folder:
`evening-1.lua` is what the game has saved after the first evening, `evening-2.lua` what stands at
the same place a day later, and `by-hand.json` are the trades logged by hand in between.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import psycopg

from fah.db import users
from fah.ledger import store
from tests import seed_users
from tests.addon import records

ADMIN = 1


def evenings() -> ModuleType:
    """The example, moved to the evening of yesterday: its own dates may lie in the future, and
    the server takes no record from there."""
    evening = datetime.now(UTC).replace(hour=18, minute=0, second=0, microsecond=0)
    records.T0 = int((evening - timedelta(days=1)).timestamp())
    from tests.addon import example  # it works out all its times when it is imported

    return example


def write_files(folder: Path) -> None:
    example = evenings()
    first, _ = example.first_evening()
    second = example.second_evening(first)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "evening-1.lua").write_bytes(records.saved(first))
    (folder / "evening-2.lua").write_bytes(records.saved(first, second))
    logged = [
        {
            "ts": t.ts.isoformat(),
            "house_id": t.house_id,
            "item_id": records.CATALOGUE.items[t.sku_id],
            "side": t.side,
            "qty": t.qty,
            "total": t.total,
        }
        for t in example.BY_HAND
    ]
    (folder / "by-hand.json").write_text(json.dumps(logged))


def write_items(db: psycopg.Connection) -> dict[int, int]:
    """The items of the example. Returns the sku that each of its skus has here, because the
    seeded house has the small numbers already."""
    known = records.CATALOGUE
    for item, name in (records.ITEMS | {records.TUNIC: "Tunic"}).items():
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity, status, quality, vendor_sell)"
            " VALUES (%s, %s, %s, 'ok', 1, %s)",
            (item, name, item in known.commodities, known.vendor_sell.get(item)),
        )
    for item, price in known.vendor_prices.items():
        db.execute("INSERT INTO vendor_item (item_id, price) VALUES (%s, %s)", (item, price))
    here: dict[int, int] = {}
    for (item, bonus), sku in records.SKUS.items():
        suffix = records.SUFFIXES[bonus][1].removeprefix("Tunic ") if bonus else None
        row = db.execute(
            "INSERT INTO sku (item_id, bonus_key, suffix_name) VALUES (%s, %s, %s)"
            " RETURNING sku_id",
            (item, bonus, suffix),
        ).fetchone()
        assert row is not None
        here[sku] = int(row[0])
    return here


def write_plan(db: psycopg.Connection, sku: int, made: datetime) -> None:
    """Ten of these at up to 10s each, as the page showed it when they were bought."""
    plan: dict[str, Any] = {
        "generated_at": made,
        "snapshot_ts": made,
        "strategy": "dip",
        "buy_house": 111,
        "sell_house": 111,
        "sku_id": sku,
        "qty": 10,
        "max_buy_price": 1_000,
        "buy_cost": 9_600,
        "sell_price": 1_400,
        "exp_profit": 3_700,
        "cons_profit": 2_900,
        "roi": 0.38,
        "days_to_sell": 1.0,
        "confidence": 0.8,
        "score": 5.0,
        "active": False,  # a newer snapshot has replaced it
    }
    names, places = ", ".join(plan), ", ".join(["%s"] * len(plan))
    db.execute(f"INSERT INTO opportunity ({names}) VALUES ({places})", list(plan.values()))  # noqa: S608


def main() -> None:
    seed_users.main()
    example = evenings()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        here = write_items(db)
        held = [replace(t, sku_id=here[t.sku_id]) for t in example.HELD]
        store.change(db, ADMIN, add=[store.NewTrade(t) for t in held])
        write_plan(db, here[records.BOLT], datetime.fromtimestamp(records.T0 - 600, UTC))
        users.write_settings(db, ADMIN, {"trade_blackwater": True})
    print("addon: two evenings for the admin")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        write_files(Path(sys.argv[1]))
    else:
        main()
