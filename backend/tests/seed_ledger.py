"""Seed the P09 page-check house (`tests.seed_crafting`) with a ledger for the P10 page
checks and screenshots. Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_ledger

Replaces the public schema of $DATABASE_URL (through seed_crafting). For the admin: three
weeks of buys and sales on the synthetic skus at prices near their market median, open
positions on four skus (one below cost), a lost deposit, a vendor sale, one purchase
logged from the active dip opportunity ("I bought this") and partly sold, and wallet
entries. Every item is named "Synthetic ...".
"""

from __future__ import annotations

import os
import random
from datetime import UTC, datetime, timedelta

import psycopg

from fah.ledger import core, store
from fah.strategy import fees
from tests import seed_crafting

H = 111
CUT_BPS = 500


def _median(db: psycopg.Connection, sku: int) -> int:
    row = db.execute(
        "SELECT median_mkt FROM sku_day WHERE house_id = %s AND sku_id = %s"
        " AND median_mkt IS NOT NULL ORDER BY day DESC LIMIT 1",
        (H, sku),
    ).fetchone()
    assert row is not None, sku
    return int(row[0])


def _t(ts: datetime, sku: int, side: str, qty: int, unit: int, **kw: object) -> store.NewTrade:
    total = unit * abs(qty)
    cut = fees.cut(total, CUT_BPS) if side == "sell" else 0
    return store.NewTrade(
        core.Trade(0, ts, H, sku, side, qty, unit, total, cut, **kw)  # type: ignore[arg-type]
    )


def main() -> None:
    seed_crafting.main()
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    rnd = random.Random(10)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        uid = int(db.execute("SELECT min(user_id) FROM app_user WHERE is_admin").fetchone()[0])  # type: ignore[index]
        adds: list[store.NewTrade] = []
        # flips that closed: buy under the median, sell near it a day or two later
        for day in range(21, 2, -2):
            for sku in (1, 2, 4, 5):
                med = _median(db, sku)
                ts = now - timedelta(days=day, hours=rnd.randint(0, 10))
                q = rnd.randint(5, 20)
                adds.append(
                    _t(ts, sku, "buy", q, int(med * rnd.uniform(0.85, 0.95)), strategy="dip")
                )
                adds.append(
                    _t(
                        ts + timedelta(hours=rnd.randint(10, 40)),
                        sku,
                        "sell",
                        q,
                        int(med * rnd.uniform(0.95, 1.08)),
                    )
                )
        # open positions: one bought dear (below cost now), two fresh
        adds.append(
            _t(now - timedelta(days=4), 2, "buy", 30, int(_median(db, 2) * 1.3), strategy="cycle")
        )
        adds.append(
            _t(now - timedelta(days=2), 4, "buy", 60, int(_median(db, 4) * 0.9), strategy="dip")
        )
        adds.append(_t(now - timedelta(days=1), 5, "buy", 25, int(_median(db, 5) * 0.92)))
        # as the form stores it: the unit price is the total per unit, never 0 beside a
        # total (the import refuses such a row since P15, and so the page's own export)
        lost = core.Trade(0, now - timedelta(days=3), H, 1, "deposit_lost", 1, 1_800, 1_800, 0)
        adds.append(store.NewTrade(lost))
        # holdings entered at their real cost, and a vendor sale of some of them
        adds.append(
            store.NewTrade(
                core.Trade(
                    0,
                    now - timedelta(days=20),
                    H,
                    9,
                    "adjust",
                    40,
                    900,
                    40 * 900,
                    0,
                    note="held before the ledger",
                )
            )
        )
        adds.append(_t(now - timedelta(days=6), 9, "vendor_sell", 15, 1_100))
        store.change(db, uid, add=adds)
        # "I bought this" from the active dip on sku 6, a third sold since
        opp = db.execute(
            "SELECT opp_id, strategy, profile, snapshot_ts, qty, buy_cost, sell_price,"
            " exp_profit, cons_profit, days_to_sell, max_buy_price FROM opportunity"
            " WHERE active AND sku_id = 6 AND strategy = 'dip' ORDER BY profile = 'balanced' DESC"
            " LIMIT 1"
        ).fetchone()
        if opp is not None:
            keys = (
                "opp_id",
                "strategy",
                "profile",
                "snapshot_ts",
                "qty",
                "buy_cost",
                "sell_price",
                "exp_profit",
                "cons_profit",
                "days_to_sell",
            )
            advice = dict(zip(keys, opp[:10], strict=True))
            q, cost = int(opp[4]), int(opp[5])
            ts = now - timedelta(hours=30)
            buy = core.Trade(
                0, ts, H, 6, "buy", q, cost // q, cost, 0, strategy="dip", opp_id=int(opp[0])
            )
            sell = _t(ts + timedelta(hours=20), 6, "sell", q // 3, int(opp[6]))
            store.change(db, uid, add=[store.NewTrade(buy, advice), sell])
        store.set_wallet(db, uid, 30_000_000, now - timedelta(days=21))
        store.set_wallet(db, uid, 34_125_000, now - timedelta(days=8))
        n = db.execute("SELECT count(*) FROM trade").fetchone()
        print(f"ledger: {n[0] if n else 0} trades for user {uid}")


if __name__ == "__main__":
    main()
