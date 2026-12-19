"""H2 reproductions on the market endpoints (seeded like tests/test_api_market.py)."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.test_api_market import _get, mapi, seed  # noqa: F401  (the fixture)

pytestmark = pytest.mark.db


def test_ascending_sort_puts_rows_without_the_value_first(mapi: TestClient) -> None:
    """Spec 09 section 1: "Sorts: ...; NULLs last." Sku 1 is the only one with a sales
    rate; ascending by sold_per_day or days_supply must still start with it."""
    for sort in ("sold_per_day", "days_supply", "chg_24h"):
        rows = _get(mapi, f"/api/market?sort={sort}&order=asc")["items"]
        assert rows[0][sort] is not None, (sort, [r[sort] for r in rows])


@pytest.mark.parametrize(
    "url",
    [
        "/api/market?q=%00",  # a NUL in a text parameter
        "/api/items/search?q=a%00b",
        "/api/crafting?q=%00",
        "/api/market?q=%C2%B2",  # "²": str.isdigit() is true, int() refuses it
        "/api/items/search?q=%E2%91%A0",  # "①"
        "/api/market?offset=9223372036854775808",  # one over bigint
        "/api/sku/1/book?offset=9223372036854775808",
        "/api/watchlist?offset=9223372036854775808",
        "/api/items/1000000000000000000000000000000/recipes",  # orjson: over 64 bits
    ],
)
def test_bad_input_is_a_4xx_not_a_500(mapi: TestClient, url: str) -> None:
    r = mapi.get(url)
    assert 400 <= r.status_code < 500, (r.status_code, r.text)


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("PUT", "/api/watchlist", b'{"sku_id": 1, "note": "a\\u0000b"}'),
        ("PUT", "/api/watchlist", b'{"sku_id": 1, "note": "\\ud800"}'),
        ("PUT", "/api/watchlist", b"[" * 100_000),
        ("POST", "/api/feedback", b'{"body": "a\\u0000b"}'),
        ("POST", "/api/feedback", b'{"body": "ok", "page": "/x\\u0000y"}'),
        ("POST", "/api/feedback", b'{"body": "\\ud800"}'),
    ],
)
def test_bad_body_is_a_4xx_not_a_500(mapi: TestClient, method: str, url: str, body: bytes) -> None:
    r = mapi.request(method, url, content=body, headers={"content-type": "application/json"})
    assert 400 <= r.status_code < 500, (r.status_code, r.text)


def test_watchlist_pages_do_not_repeat_a_row(mapi: TestClient, db: psycopg.Connection) -> None:
    """The same sku watched on two houses ties on name and sku id: the order of the two
    rows is not fixed, so pages of one may show one of them twice."""
    for house in (111, 114):
        assert mapi.put("/api/watchlist", json={"sku_id": 1, "house_id": house}).status_code == 200
    seen = []
    for off in (0, 1):
        page = _get(mapi, f"/api/watchlist?sort=name&order=asc&limit=1&offset={off}")
        seen += [(r["sku_id"], r["house_id"]) for r in page["items"]]
    assert sorted(seen) == [(1, 111), (1, 114)], seen
