"""L-2: the Inventory totals value a position without a price (or without a fair value)
at its cost, and nothing in the answer says so.

Copy to the worktree's backend/tests/ and run with a database of your own:
  export DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_rev_l
  uv run pytest tests/test_l2_totals_at_cost.py -q
"""

from __future__ import annotations

import pytest

from tests.test_ledger_api import Two, _get, _post, _trade, pair  # noqa: F401
from tests.test_users import two  # noqa: F401

pytestmark = pytest.mark.db


def test_totals_say_which_part_is_only_the_cost(pair: Two) -> None:  # noqa: F811
    a, _, conn = pair
    _post(a, "/api/trades", _trade("buy", 10, 100, ts="2026-12-10T10:00:00Z"))
    # The item is not listed and has no statistics yet (a new item, or the first days).
    conn.execute("DELETE FROM sku_latest WHERE sku_id = 1")
    conn.execute("DELETE FROM sku_stats WHERE sku_id = 1")
    pos = _get(a, "/api/positions")
    (p,) = pos["items"]
    assert p["liquidation"] is None and p["fair"] is None  # the row says "unknown": right
    totals = pos["totals"]
    # What the page shows as "If sold now" and "At fair value" is the cost, 1,000 copper:
    assert (totals["liquidation"], totals["fair"], totals["cost_basis"]) == (1000, 1000, 1000)
    # ... and no field tells the page that these two figures are not prices at all.
    flags = {k for k in totals if k not in ("cost_basis", "liquidation", "fair")}
    assert flags, f"totals carry no 'at cost' or 'unpriced' field: {sorted(totals)}"
