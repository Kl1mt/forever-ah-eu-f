"""Seed the P10 ledger house (`tests.seed_ledger`) with alert rules and events for the P11
page checks and screenshots. Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_alerts

Replaces the public schema of $DATABASE_URL (through seed_ledger). For the admin: a price
rule that holds now (it fires), one that does not, a z rule, the default opportunity
rule, a rule on all positions and one turned off; one evaluation of the user rules
and of the built-in rules (no Discord), a test event, and a collector_stale event with
its state so the Dashboard banner shows.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from fah.alerts import channels, engine
from fah.alerts import rules as r
from fah.config import load_settings
from tests import seed_ledger

H = 111


def main() -> None:
    seed_ledger.main()
    settings = load_settings()
    now = datetime.now(UTC)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        uid = int(db.execute("SELECT min(user_id) FROM app_user WHERE is_admin").fetchone()[0])  # type: ignore[index]
        mins: dict[int, int] = dict(
            db.execute(
                "SELECT sku_id, min_price FROM sku_latest WHERE house_id = %s"
                " AND min_price IS NOT NULL ORDER BY sku_id",
                (H,),
            ).fetchall()
        )
        skus = sorted(mins)
        a, b = skus[0], skus[1]
        rules: list[tuple[str, dict[str, object], bool]] = [
            (
                "price_below",
                {"house_id": H, "sku_id": a, "price": mins[a] + 100, "field": "min"},
                True,
            ),
            (
                "price_above",
                {"house_id": H, "sku_id": b, "price": mins[b] * 3, "field": "market"},
                True,
            ),
            (
                "z_below",
                {"house_id": H, "sku_id": b, "z": -2.0, "note": "restock below fair value"},
                True,
            ),
            (
                "opportunity",
                {"min_profit": r.DEFAULT_OPP_PROFIT, "min_confidence": r.DEFAULT_OPP_CONFIDENCE},
                True,
            ),
            ("position", {"gain_pct": 10.0, "loss_pct": 5.0, "falling": True}, True),
            (
                "price_below",
                {"house_id": H, "sku_id": a, "price": max(1, mins[a] // 2), "field": "min"},
                False,
            ),
        ]
        for kind, params, enabled in rules:
            db.execute(
                "INSERT INTO alert_rule (user_id, kind, params, enabled) VALUES (%s, %s, %s, %s)",
                (uid, kind, Jsonb(params), enabled),
            )
        user = engine.run_user_rules(db, settings.houses, now, channels=channels.Channels())
        builtin = engine.run_builtin(db, settings, now, webhook=False)
        engine.add_event(
            db,
            uid,
            "test",
            {"text": "Test message from Forever AH Trader, sent by admin."},
            discord=False,
        )
        # The collector went stale an hour ago (the banner); the timer re-evaluates it.
        stale = db.execute(
            "SELECT rule_id FROM alert_rule WHERE kind = 'collector_stale'"
        ).fetchone()
        if stale is not None and not engine.active_builtin(db):
            since = now - timedelta(hours=1)
            subject = f"{H}:commodities"
            db.execute(
                "INSERT INTO alert_state (rule_id, subject, since) VALUES (%s, %s, %s)",
                (stale[0], subject, since),
            )
            engine.add_event(
                db,
                None,
                "collector_stale",
                {"stream": subject, "newest": None, "age_min": 160},
                rule_id=stale[0],
                subject=subject,
                discord=False,
                now=since,
            )
        print({"user": user, "builtin": builtin})


if __name__ == "__main__":
    main()
