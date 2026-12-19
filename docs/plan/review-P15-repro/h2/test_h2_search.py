"""H2: item search has no unique tie-break (items with one name)."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_api_market import _get, mapi  # noqa: F401

pytestmark = pytest.mark.db


def test_search_with_a_smaller_limit_is_the_start_of_the_longer_list(
    mapi: TestClient, db: psycopg.Connection
) -> None:
    """Twelve items share the name "Twin Blade" (the game has many such pairs: the same
    name on different item ids). Their order is `rank, sim, name` and nothing else, so
    which of them a short list holds depends on the limit."""
    for k in (7, 3, 11, 1, 9, 5, 12, 2, 10, 4, 8, 6):
        db.execute("INSERT INTO item (item_id, name, status) VALUES (%s, 'Twin Blade', 'ok')", (5000 + k,))
        db.execute("INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, '')", (5000 + k, 5000 + k))
    lists = {
        n: [r["item_id"] for r in _get(mapi, f"/api/items/search?q=twin+blade&limit={n}")["items"]]
        for n in (1, 2, 3, 5, 8, 12)
    }
    full = lists[12]
    for n, got in lists.items():
        assert got == full[:n], lists
