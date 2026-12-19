"""G1 review: the size limits of the CSV import (checked and right).
cd wt/backend && uv run pytest tests/test_g1_limits.py -q"""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_users import two  # noqa: F401

Two = tuple[TestClient, TestClient, psycopg.Connection]
pytestmark = pytest.mark.db
HEAD = "ts,house_id,sku_id,side,qty,unit_price\n"


def test_ok_row_and_size_limits(two: Two) -> None:  # noqa: F811
    a, _, db = two
    text = HEAD + "2026-12-10T12:00:00Z,111,1,buy,1,1\n" * 20_001
    r = a.post("/api/trades/import?dry_run=true", content=text.encode())
    assert r.status_code == 400 and "more than 20000 rows" in r.json()["errors"][-1]["message"]
    big = HEAD + ("2026-12-10T12:00:00Z,111,1,buy,1,1," + "x" * 200 + "\n") * 22_000
    assert len(big) > 5_000_000
    r = a.post("/api/trades/import", content=big.encode())
    assert r.status_code == 413
    assert a.post("/api/trades/import", content=b"\xff\xfe").status_code == 400
    assert a.post("/api/trades/import", content=b"").status_code == 400
    assert db.execute("SELECT count(*) FROM trade").fetchone() == (0,)
