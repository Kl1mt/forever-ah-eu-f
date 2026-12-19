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


# ---------------------------------------------------------------- h2-2: digits int() refuses


@pytest.mark.parametrize(
    "url",
    [
        "/api/market?q=%C2%B2",  # "²": str.isdigit() is true, int() refuses it
        "/api/market?q=%E2%91%A0",  # "①"
        "/api/items/search?q=%C2%B2",
        "/api/items/search?q=%E2%91%A0",
        "/api/items/search?q=%D9%A1%D9%A0%D9%A0",  # Arabic-Indic "١٠٠": int() reads it as 100
    ],
)
def test_a_search_text_of_non_ascii_digits_is_a_name_search(mapi: TestClient, url: str) -> None:  # noqa: F811
    """`q.isdigit()` is true for superscripts and circled digits, which `int()` refuses:
    the request ended as an HTTP 500. Only ASCII digits are an item id (the last case was
    read as item 100)."""
    body = _get(mapi, url)
    assert body["items"] == []


def test_ascii_digits_still_find_the_item_by_id(mapi: TestClient) -> None:  # noqa: F811
    assert [r["item_id"] for r in _get(mapi, "/api/items/search?q=100")["items"]] == [100]
    assert [r["sku_id"] for r in _get(mapi, "/api/market?q=100")["items"]] == [1]


# ---------------------------------------------------------------- h2-5: a huge item id


@pytest.mark.parametrize("item_id", ["1000000000000000000000000000000", "2147483648", "0", "-1"])
def test_an_item_id_no_item_can_have_is_a_422(mapi: TestClient, item_id: str) -> None:  # noqa: F811
    """`/api/items/{id}/recipes` echoes the id and never looks the item up: an id over 64
    bits was an HTTP 500 (orjson cannot write it)."""
    r = mapi.get(f"/api/items/{item_id}/recipes")
    assert r.status_code == 422, (r.status_code, r.text)


def test_an_item_without_recipes_still_answers_empty_lists(mapi: TestClient) -> None:  # noqa: F811
    body = _get(mapi, "/api/items/2147483647/recipes")
    assert (body["item_id"], body["made_by"], body["used_in"]) == (2147483647, [], [])

# ---------------------------------------------------------------- h2-11: search ties


def test_search_with_a_smaller_limit_is_the_start_of_the_longer_list(
    mapi: TestClient,  # noqa: F811
    db: psycopg.Connection,
) -> None:
    """Twelve items share one name (the game has such pairs). The search ordered by
    `rank, sim, name` and nothing unique, so which of them a short list held depended on
    the limit: `[5007]` for one row, `[5003, 5007]` for two."""
    for k in (7, 3, 11, 1, 9, 5, 12, 2, 10, 4, 8, 6):
        db.execute(
            "INSERT INTO item (item_id, name, status) VALUES (%s, 'Twin Blade', 'ok')", (5000 + k,)
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, '')",
            (5000 + k, 5000 + k),
        )
    lists = {
        n: [r["item_id"] for r in _get(mapi, f"/api/items/search?q=twin+blade&limit={n}")["items"]]
        for n in (1, 2, 3, 5, 8, 12)
    }
    assert lists[12] == [5000 + k for k in range(1, 13)]
    for n, got in lists.items():
        assert got == lists[12][:n], lists
