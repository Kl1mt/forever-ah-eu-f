"""Regression tests for the P15 review of the data endpoints (area H2 of
`docs/plan/review-P15-session3.md`, with g1-1 and X-4). Each failed before its fix for the
reason its docstring names."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_api_market import _get, mapi  # noqa: F401  (the fixture)

pytestmark = pytest.mark.db


# ---------------------------------------------------------------- h2-1: NULLs last


def test_ascending_sort_keeps_rows_without_the_value_last(mapi: TestClient) -> None:  # noqa: F811
    """Spec 09 section 1: "NULLs last". Sku 1 is the only one with a sales rate; the
    ascending order started with the rows that have none (`NULLS FIRST`)."""
    for sort in ("sold_per_day", "days_supply", "chg_24h"):
        for order in ("asc", "desc"):
            rows = _get(mapi, f"/api/market?sort={sort}&order={order}")["items"]
            values = [r[sort] for r in rows]
            assert values[0] is not None, (sort, order, values)
            known = [v for v in values if v is not None]
            assert values == known + [None] * (len(values) - len(known)), (sort, order, values)
            assert known == sorted(known, reverse=order == "desc")
