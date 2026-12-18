"""Regression tests for defects found by the P15 review (docs/plan/review-P15.md)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import polars as pl
import psycopg
import pytest

from fah.analytics.latest import refresh_all
from fah.db.migrate import migrate
from fah.pipeline.lifecycle import FLOW_COLUMNS, STATE_SCHEMA, transition
from fah.pipeline.metrics import METRIC_COLUMNS
from fah.pipeline.normalize import SchemaDriftError, normalize
from fah.pipeline.run import ROW_COLUMNS, ingest, merge_rows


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


def _body(n: int) -> dict[str, list[dict[str, object]]]:
    row = {"item": {"id": 2589}, "quantity": 5, "unit_price": 100, "time_left": "LONG"}
    return {"auctions": [{**row, "id": i} for i in range(1, n + 1)]}


@pytest.mark.parametrize(
    ("n", "prev_n", "gap", "drift"),
    [
        (149, 300, 60, True),  # under half within the hour
        (150, 300, 60, False),  # exactly half is not under half
        (220, 300, 179, False),  # the maintenance gap: 0.734 was measured on the VPS
        (1, 300, 180, True),  # the longest gap that still has flows
        (1, 300, 181, False),  # no flows across a longer gap: the low count is taken as real
        (1, 300, None, False),  # no gap known (a caller without a previous snapshot time)
        (1, 0, 60, False),  # nothing to compare with
    ],
)
def test_a_snapshot_with_under_half_the_rows_is_drift(
    n: int, prev_n: int, gap: int | None, drift: bool
) -> None:
    """A-12 (decided 2026-12-18): a cut-off response was accepted, and every listing
    missing from it was booked as sold, expired or cancelled. Spec 01 section 4."""
    if drift:
        with pytest.raises(SchemaDriftError, match="under 50% of the 300 rows"):
            normalize(_body(n), "commodities", prev_n_rows=prev_n, prev_gap_min=gap)
    else:
        frame, _ = normalize(_body(n), "commodities", prev_n_rows=prev_n, prev_gap_min=gap)
        assert frame.height == n


@pytest.mark.db
def test_a_cut_off_snapshot_is_refused_and_a_lasting_low_count_is_accepted(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    """A-12 through the pipeline: the cut-off snapshot is recorded as drift and books
    nothing; the same low count more than three hours after the last good snapshot is
    stored, without flows."""
    migrate(db)
    t0 = datetime(2026, 12, 15, 12, 3, tzinfo=UTC)
    root = tmp_path / "raw"

    def run(ts: datetime, n: int) -> str:
        body = orjson.dumps(_body(n))
        result = ingest(db, root, house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
        return result.status

    assert run(t0, 40) == "processed"
    assert run(t0 + timedelta(hours=1), 3) == "drift"
    assert run(t0 + timedelta(hours=2), 38) == "processed"
    # Listings 39 and 40 (10 units) are gone after two hours; the 37 listings missing
    # from the cut-off snapshot were never booked.
    gone = db.execute(
        "SELECT sum(coalesce(sold_qty, 0) + coalesce(ambiguous_qty, 0) + coalesce(expired_qty, 0)"
        " + coalesce(cancelled_qty, 0)), count(*) FROM sku_hour"
    ).fetchone()
    assert gone == (10, 2)
    assert run(t0 + timedelta(hours=3), 3) == "drift"
    assert run(t0 + timedelta(hours=4), 3) == "drift"  # 120 minutes after the last good one
    assert run(t0 + timedelta(hours=5, minutes=1), 3) == "processed"  # 181 minutes: taken as real
    row = db.execute("SELECT qty, sold_qty FROM sku_hour ORDER BY ts DESC LIMIT 1").fetchone()
    assert row == (15, None)
    drifts = db.execute("SELECT count(*) FROM diagnostic WHERE name = 'schema_drift'").fetchone()
    assert drifts == (3,)


def test_a_price_of_zero_is_no_price() -> None:
    """A-13: a commodity `unit_price` of 0 passed as a real price (an auction `buyout` of
    0 already meant "no buyout"). Never seen so far; a market price of 0 would give a
    z-score of minus infinity and, at a quantile boundary, fail a house's whole
    statistics run (E-6). The row is dropped and counted, like an auction without a
    price. Spec 03 section 1."""
    row = {"item": {"id": 2589}, "quantity": 5, "time_left": "LONG"}
    body = {"auctions": [{**row, "id": 1, "unit_price": 0}, {**row, "id": 2, "unit_price": 7}]}
    frame, stats = normalize(body, "commodities")
    assert frame["auction_id"].to_list() == [2]
    assert frame["unit_price"].to_list() == [7]
    assert stats.dropped_no_price == 1
    # an auction whose buyout is less than one copper a unit has no unit price either
    lot = {"id": 3, "item": {"id": 6268}, "quantity": 3, "buyout": 2, "time_left": "LONG"}
    frame, stats = normalize({"auctions": [lot, {**lot, "id": 4, "bid": 1}]}, "auctions")
    assert frame["auction_id"].to_list() == [4]  # kept for its bid, without a price
    assert frame["unit_price"].to_list() == [None]
    assert stats.dropped_no_price == 1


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


# -- lifecycle: a lone listing that was re-posted (B-10) --------------------------------


def _lone(new: list[tuple[int, int, int, int]], *, commodity: bool = False, also: int = 0) -> Any:
    """Sku 1 has one listing at 9,000 in P (plus `also` bid-only ones); it is gone in C,
    which holds `new`. Returns the sku's flows and the diagnostics."""
    rows = [(10, 1, 9_000, 1)]
    state = _state(rows)
    if also:
        bid_only = _state([(20 + i, 1, 1, 1) for i in range(also)]).with_columns(
            unit_price=pl.lit(None, dtype=pl.Int64)
        )
        state = pl.concat([state, bid_only])
    snap = _snap(new)
    if also:
        kept = pl.DataFrame(
            [(20 + i, 1, None, 1, 2) for i in range(also)], schema=_SNAP, orient="row"
        )
        snap = pl.concat([snap, kept])
    out = transition(state, snap, _T0, _T0 + timedelta(hours=1), commodity=commodity)
    assert out.flows is not None
    row = out.flows.filter(pl.col("sku_id") == 1).row(0, named=True)
    return row, out.diagnostics


@pytest.mark.parametrize(
    ("new", "sold", "cancelled", "reposts"),
    [
        ([], 1, 0, 0),  # nothing new: a plausible sale, as before
        ([(11, 1, 8_500, 1)], 0, 1, 1),  # the seller cut the price
        ([(11, 1, 9_000, 1)], 0, 1, 1),  # the same price again
        ([(11, 1, 9_001, 1)], 1, 0, 0),  # dearer: bought, and someone lists above it
        ([(11, 2, 100, 1)], 1, 0, 0),  # a new listing of another item says nothing
        ([(11, 1, 9_500, 1), (12, 1, 8_999, 1)], 0, 1, 1),  # the cheapest new one counts
    ],
)
def test_a_lone_listing_followed_by_a_new_one_at_or_below_its_price_was_reposted(
    new: list[tuple[int, int, int, int]], sold: int, cancelled: int, reposts: int
) -> None:
    """B-10 (decided 2026-12-18): the only listing of an item guards itself against the
    price rule, so a seller who cancelled and re-listed it was booked as a sale at any
    asking price (an epic sword "sold" four times in two days at 3,500 to 8,701 g).
    Spec 04 section 4, rule d and its worked example."""
    row, diag = _lone(new)
    assert (row["sold_qty"], row["cancelled_qty"]) == (sold, cancelled)
    assert row["sold_value"] == 9_000 * sold
    assert diag["lone_reposts"] == reposts


def test_the_repost_rule_holds_for_commodities_and_ignores_bid_only_listings() -> None:
    """B-10: a commodity that is one listing is the same case; a bid-only auction of the
    item is no second seller with a price, so the listing is still the lone one."""
    row, diag = _lone([(11, 1, 9_000, 5)], commodity=True)
    assert (row["sold_qty"], row["cancelled_qty"], diag["lone_reposts"]) == (0, 1, 1)
    row, diag = _lone([(11, 1, 8_000, 1)], also=2)
    assert (row["sold_qty"], row["cancelled_qty"], diag["lone_reposts"]) == (0, 1, 1)


def test_the_repost_rule_needs_a_lone_listing() -> None:
    """B-10: with a second priced listing of the item in P the rule does not apply; rule
    c decides, as before (spec 04 section 4, non-commodity example)."""
    state = _state([(10, 1, 9_000, 1), (13, 1, 9_200, 1)])
    snap = _snap([(13, 1, 9_200, 1), (11, 1, 8_500, 1)])
    out = transition(state, snap, _T0, _T0 + timedelta(hours=1), commodity=False)
    assert out.flows is not None
    row = out.flows.filter(pl.col("sku_id") == 1).row(0, named=True)
    assert (row["sold_qty"], row["cancelled_qty"], out.diagnostics["lone_reposts"]) == (1, 0, 0)


def test_a_reposted_lone_listing_that_could_have_run_out_is_expired() -> None:
    """B-10: like every listing with no plausible sale, it is `expired` when it could
    have run out, not `ambiguous`."""
    near = _state([(10, 1, 9_000, 1)]).with_columns(
        exp_lo=pl.lit(_T0 + timedelta(minutes=20)).cast(pl.Datetime("us", "UTC")),
        exp_hi=pl.lit(_T0 + timedelta(minutes=50)).cast(pl.Datetime("us", "UTC")),
    )
    snap = _snap([(11, 1, 9_000, 1)])
    out = transition(near, snap, _T0, _T0 + timedelta(hours=1), commodity=False)
    assert out.flows is not None
    row = out.flows.filter(pl.col("sku_id") == 1).row(0, named=True)
    assert (row["expired_qty"], row["ambiguous_qty"], row["sold_qty"]) == (1, 0, 0)
