from __future__ import annotations

import psycopg
import pytest

from fah.api.ledger import _advice_for
from fah.db.migrate import migrate

pytestmark = pytest.mark.db


def test_another_users_craft_row_is_not_advice(db: psycopg.Connection) -> None:
    """P13 security review: a trade naming another user's craft opportunity must not
    copy that user's figures into the caller's advice."""
    migrate(db)
    ids = {}
    for owner in (None, 0, 1, 2):
        row = db.execute(
            "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house,"
            " sell_house, sku_id, qty, max_buy_price, buy_cost, sell_price, exp_profit,"
            " cons_profit, roi, days_to_sell, confidence, score, user_id) VALUES"
            " (now(), now(), 'dip', 111, 111, 5, 3, 100, 300, 200, 150, 100, 0.5, 1, 0.8, 9,"
            " %s) RETURNING opp_id",
            (owner,),
        ).fetchone()
        assert row is not None
        ids[owner] = row[0]
    assert _advice_for(db, 1, ids[2]) is None
    for owner in (None, 0, 1):
        advice = _advice_for(db, 1, ids[owner])
        assert advice is not None and advice["exp_profit"] == 150 and "user_id" not in advice
