"""G1 review: two writes at the same moment.

cd wt/backend && uv run pytest tests/test_g1_conc.py -q
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.ledger import core, store
from tests import conftest
from tests.test_users import two  # noqa: F401

Two = tuple[TestClient, TestClient, psycopg.Connection]
pytestmark = pytest.mark.db
TS = datetime(2026, 12, 10, 12, tzinfo=UTC)


@pytest.fixture
def pair(two: Two) -> Two:  # noqa: F811
    return two


def _t(side: str, qty: int, unit: int) -> core.Trade:
    return core.Trade(0, TS, 111, 1, side, qty, unit, unit * qty)


def test_ok_parallel_sales_never_oversell(pair: Two) -> None:
    """10 held, 8 connections each sell 5 at the same moment: exactly 2 are stored."""
    _, _, db = pair
    store.change(db, 1, add=[store.NewTrade(_t("buy", 10, 100))])
    url = conftest.require_db_url()
    results: list[str] = []
    start = threading.Barrier(8)

    def sell() -> None:
        with psycopg.connect(url, autocommit=True) as c:
            start.wait()
            try:
                store.change(c, 1, add=[store.NewTrade(_t("sell", 5, 150))])
                results.append("ok")
            except core.LedgerError:
                results.append("refused")

    threads = [threading.Thread(target=sell) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(results) == ["ok"] * 2 + ["refused"] * 6
    led = core.replay(store.load_trades(db, 1))
    assert led.open_positions() == [] and len(led.realized) == 2


def test_ok_parallel_edits_leave_one_consistent_row(pair: Two) -> None:
    _, _, db = pair
    (tid,) = store.change(db, 1, add=[store.NewTrade(_t("buy", 10, 100))])
    store.change(db, 1, add=[store.NewTrade(core.Trade(0, TS, 111, 1, "sell", 10, 150, 1500, 75))])
    url = conftest.require_db_url()
    out: list[str] = []
    start = threading.Barrier(2)

    def edit(qty: int) -> None:
        with psycopg.connect(url, autocommit=True) as c:
            start.wait()
            try:
                store.change(c, 1, update={tid: core.Trade(tid, TS, 111, 1, "buy", qty, 100, 100 * qty)})
                out.append("ok")
            except core.LedgerError:
                out.append("refused")

    ths = [threading.Thread(target=edit, args=(q,)) for q in (5, 12)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    # the edit to 5 units would leave the sale of 10 without stock: always refused
    assert sorted(out) == ["ok", "refused"]
    assert db.execute("SELECT qty, total FROM trade WHERE trade_id = %s", (tid,)).fetchone() == (12, 1200)


def _soft(a: TestClient) -> TestClient:
    return TestClient(
        a.app,
        base_url=str(a.base_url),
        headers=dict(a.headers),
        cookies=a.cookies,
        raise_server_exceptions=False,
    )


@pytest.mark.parametrize("verb", ["delete", "put"])
def test_double_click_on_delete_is_a_404_not_a_500(
    pair: Two, monkeypatch: pytest.MonkeyPatch, verb: str
) -> None:
    """Two requests for the same trade: the second reads the trade before the first
    commits its delete, then waits for the ledger lock. The interleaving is forced here:
    the trade is deleted right after the handler has read it.
    Expected: 404 "no such trade"."""
    a, _, db = pair
    body: dict[str, Any] = {
        "side": "buy", "qty": 1, "unit_price": 1, "house_id": 111, "sku_id": 1,
        "ts": "2026-12-10T12:00:00Z",
    }  # fmt: skip
    tid = a.post("/api/trades", json=body).json()["trade_ids"][0]
    real = store.load_trades
    calls = {"n": 0}

    def racing(conn: psycopg.Connection, uid: int) -> list[core.Trade]:
        got = real(conn, uid)
        calls["n"] += 1
        if calls["n"] == 1:  # the other request's delete commits now
            db.execute("DELETE FROM trade WHERE trade_id = %s", (tid,))
        return got

    monkeypatch.setattr(store, "load_trades", racing)
    c = _soft(a)
    r = c.delete(f"/api/trades/{tid}") if verb == "delete" else c.put(f"/api/trades/{tid}", json=body)
    assert r.status_code == 404, r.text  # FAILS: 500 internal error (KeyError)
