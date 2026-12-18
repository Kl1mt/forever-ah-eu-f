"""Regression tests for defects found by the P15 review (docs/plan/review-P15.md)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import polars as pl
import psycopg
import pytest

from fah.analytics.latest import refresh_all
from fah.db.migrate import migrate
from fah.pipeline.lifecycle import FLOW_COLUMNS, STATE_SCHEMA, transition
from fah.pipeline.metrics import METRIC_COLUMNS
from fah.pipeline.normalize import SchemaDriftError, normalize
from fah.pipeline.run import ROW_COLUMNS, merge_rows


def test_merge_rows_of_a_stream_that_stays_empty() -> None:
    """A stream with no listing in two snapshots running has an empty flows frame;
    `merge_rows` raised ValueError and the poller's recovery then blocked the stream."""
    metrics = pl.DataFrame(schema={"sku_id": pl.Int32, **dict.fromkeys(METRIC_COLUMNS, pl.Int64)})
    flows = pl.DataFrame(schema={"sku_id": pl.Int32, **dict.fromkeys(FLOW_COLUMNS, pl.Int64)})
    rows = merge_rows(metrics, flows)
    assert rows.height == 0
    assert rows.columns == ["sku_id", *ROW_COLUMNS]


@pytest.mark.db
def test_sku_latest_when_a_sku_is_in_both_streams(db: psycopg.Connection) -> None:
    """Spec 02 section 2: a sku in both streams of a house is skipped for the second
    stream. Without ON CONFLICT the second stream's refresh failed on the primary key
    and its market rows froze."""
    migrate(db)
    streams = (("auctions", datetime(2026, 12, 15, 12, 3, tzinfo=UTC), (1,)),
               ("commodities", datetime(2026, 12, 15, 12, 5, tzinfo=UTC), (1, 2)))  # fmt: skip
    for kind, ts, skus in streams:
        sid = db.execute(
            "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, %s, %s, now())"
            " RETURNING snapshot_id",
            (kind, ts),
        ).fetchone()[0]  # type: ignore[index]
        db.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
        for sku in skus:
            db.execute(
                "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price,"
                " median_price, qty, n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct)"
                " VALUES (111, %s, %s, %s, 100, 100, 100, 5, 1, 0, 5, 5, 5)",
                (sku, ts, sid),
            )
    refresh_all(db)
    rows = db.execute("SELECT sku_id, kind FROM sku_latest ORDER BY 1").fetchall()
    assert rows == [(1, "auctions"), (2, "commodities")]


def test_a_snapshot_whose_rows_all_lose_their_price_is_drift() -> None:
    """Spec 01 section 4: `buyout` is optional, so a renamed key dropped every auction
    row and the stream was stored as an empty market (order book wiped, every listing
    booked as vanished) without a `schema_drift`."""
    row = {"id": 1, "item": {"id": 2589}, "buyout_price": 500, "quantity": 1, "time_left": "LONG"}
    body = {"auctions": [row, {**row, "id": 2}]}
    with pytest.raises(SchemaDriftError, match="dropped for lack of a price"):
        normalize(body, "auctions", prev_n_rows=300)
    frame, stats = normalize(body, "auctions", prev_n_rows=None)  # a first snapshot
    assert frame.height == 0 and stats.dropped_no_price == 2


# -- lifecycle (B-11, B-12, B-13) ------------------------------------------------------

_T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
_SNAP = {"auction_id": pl.Int64, "sku_id": pl.Int32, "unit_price": pl.Int64, "qty": pl.Int32,
         "time_left": pl.UInt8}  # fmt: skip


def _state(rows: list[tuple[int, int, int, int]]) -> pl.DataFrame:
    """rows: (auction_id, sku_id, unit_price, qty); LONG, far from its end."""
    far = (_T0 + timedelta(hours=8), _T0 + timedelta(hours=9))
    return pl.DataFrame(
        [(a, s, p, q, 2, _T0 - timedelta(hours=1), False, *far, q) for a, s, p, q in rows],
        schema=STATE_SCHEMA,
        orient="row",
    )


def _snap(rows: list[tuple[int, int, int, int]]) -> pl.DataFrame:
    return pl.DataFrame([(*r, 2) for r in rows], schema=_SNAP, orient="row")


_BID = {"id": 7, "item": {"id": 6268}, "quantity": 1, "bid": 440, "time_left": "LONG"}


def test_a_repeated_auction_id_is_kept_once() -> None:
    """B-11, as measured on the VPS (FACTS.md): an auctions response now and then holds
    one auction twice (5 of 231 snapshots, each time an auction with a bid, four of the
    five pairs identical). One row is kept and the repeat is counted."""
    row = {**_BID, "buyout": 13989}
    frame, stats = normalize({"auctions": [row, dict(row)]}, "auctions")
    assert frame["auction_id"].to_list() == [7]
    assert (stats.n_rows, stats.duplicate_ids) == (1, 1)


def test_a_repeated_id_whose_copies_differ_in_the_bid_keeps_the_higher_bid() -> None:
    """The fifth pair on the VPS: bid 440 and 540, no buyout. Same auction, read twice
    around a new bid. No number of the tool is computed from `bid`."""
    other = {"id": 8, "item": {"id": 6268}, "quantity": 1, "buyout": 900, "time_left": "LONG"}
    frame, stats = normalize({"auctions": [{**_BID, "bid": 540}, other, _BID]}, "auctions")
    assert frame.sort("auction_id").select("auction_id", "unit_price", "bid").rows() == [
        (7, None, 540),
        (8, 900, None),
    ]
    assert (stats.n_rows, stats.duplicate_ids) == (2, 1)


def test_a_repeated_id_with_different_rows_is_schema_drift() -> None:
    """Never seen: copies that differ in price, quantity, item or time left. Which one
    is the auction cannot be known, so the snapshot is refused."""
    row = {"id": 7, "item": {"id": 2589}, "quantity": 5, "unit_price": 100, "time_left": "LONG"}
    with pytest.raises(SchemaDriftError, match="more than once with different"):
        normalize({"auctions": [row, {**row, "quantity": 4}]}, "commodities")


def test_transition_refuses_a_snapshot_with_a_repeated_id() -> None:
    """B-11: `transition` keys its state by id and cannot take a repeated one. Its
    callers hand it frames from `normalize` or `run.read_norm`, which leave none."""
    with pytest.raises(ValueError, match="more than once"):
        transition(_state([(7, 1, 100, 5)]), _snap([(7, 1, 100, 5), (7, 1, 100, 5)]),
                   _T0, _T0 + timedelta(hours=1), commodity=True)  # fmt: skip


def test_flow_sums_do_not_wrap_at_32_bits() -> None:
    """B-12. The per-sku sums ran on Int32 and were cast afterwards."""
    big = 1_000_000_000
    p = _state([(1, 1, 100, big), (2, 1, 100, big), (3, 1, 100, big), (4, 1, 100, big)])
    c = _snap([(4, 1, 100, 1), (5, 1, 100, big), (6, 1, 100, big), (7, 1, 100, big)])
    tr = transition(p, c, _T0, _T0 + timedelta(hours=1), commodity=True)
    assert tr.flows is not None
    f = tr.flows.row(0, named=True)
    assert f["sold_certain_qty"] == big - 1
    assert f["sold_qty"] == 4 * big - 1
    assert f["sold_value"] == (4 * big - 1) * 100
    assert f["new_qty"] == 3 * big


def test_a_survivor_whose_price_or_sku_changed_is_counted() -> None:
    """B-13. FACTS.md: an auction's price never changes (community knowledge; none in
    738,554 pairs). The survivor is taken at its new values; the change is counted."""
    p = _state([(1, 1, 100, 5), (2, 1, 100, 5), (3, 1, 100, 5)])
    c = _snap([(1, 1, 100, 5), (2, 1, 90, 5), (3, 2, 100, 5)])
    tr = transition(p, c, _T0, _T0 + timedelta(hours=1), commodity=True)
    assert (tr.diagnostics["price_changed"], tr.diagnostics["sku_changed"]) == (1, 1)
    same = transition(p, _snap([(1, 1, 100, 5)]), _T0, _T0 + timedelta(hours=1), commodity=True)
    assert (same.diagnostics["price_changed"], same.diagnostics["sku_changed"]) == (0, 0)
