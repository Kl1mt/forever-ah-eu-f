"""Spec 04: expiry bounds (section 3), classification (section 4), with the worked
examples as tests plus the edge cases of phase P04 task 3."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import polars as pl
import pytest

from fah.pipeline.lifecycle import (
    STATE_SCHEMA,
    LifecycleParams,
    expiry_bounds,
    tighten,
    transition,
)
from fah.pipeline.metrics import market_prices
from fah.pipeline.normalize import TIME_LEFT

D = datetime(2026, 12, 15, tzinfo=UTC)


def at(hh: int, mm: int = 0, day: int = 0) -> datetime:
    return D + timedelta(days=day, hours=hh, minutes=mm)


def snap(rows: list[tuple[int, int, int | None, int, str]]) -> pl.DataFrame:
    """rows: (auction_id, sku_id, unit_price, qty, time_left)"""
    return pl.DataFrame(
        [(a, s, p, q, TIME_LEFT[t]) for a, s, p, q, t in rows],
        schema={
            "auction_id": pl.Int64,
            "sku_id": pl.Int32,
            "unit_price": pl.Int64,
            "qty": pl.Int32,
            "time_left": pl.UInt8,
        },
        orient="row",
    )


def state(
    rows: list[tuple[int, int, int | None, int, str, datetime, datetime]],
    first_seen: datetime | None = None,
    censored: bool = False,
) -> pl.DataFrame:
    """rows: (auction_id, sku_id, unit_price, qty, time_left, exp_lo, exp_hi)"""
    fs = first_seen or at(8)
    return pl.DataFrame(
        [(a, s, p, q, TIME_LEFT[t], fs, censored, lo, hi, q) for a, s, p, q, t, lo, hi in rows],
        schema=STATE_SCHEMA,
        orient="row",
    )


# -- section 3: expiry bounds --------------------------------------------------------


@pytest.mark.parametrize(
    ("tl", "prev", "t", "lo", "hi", "anomaly"),
    [
        ("LONG", at(10), at(11), at(18), at(19), False),  # new, 8 h
        ("VERY_LONG", at(10), at(11), at(10, day=1), at(11, day=1), False),  # new, 24 h
        ("MEDIUM", at(10), at(11), at(12), at(13), False),  # new, 2 h
        ("SHORT", at(10), at(11), at(11), at(11, 30), True),  # new, anomaly
        ("LONG", at(10), at(12), at(18), at(20), False),  # after a gap
    ],
)
def test_first_bounds_table(
    tl: str, prev: datetime, t: datetime, lo: datetime, hi: datetime, anomaly: bool
) -> None:
    assert expiry_bounds(tl, t, prev) == (lo, hi, anomaly)


def test_censored_bounds_table() -> None:
    lo, hi, _ = expiry_bounds("LONG", at(10), None)
    assert (lo, hi) == (at(12), at(22))
    for h in (11, 12, 13):
        lo, hi, reset = tighten(lo, hi, "LONG", at(h))
        assert not reset
    assert (lo, hi) == (at(15), at(22))
    lo, hi, reset = tighten(lo, hi, "MEDIUM", at(14))
    assert (lo, hi, reset) == (at(15), at(16), False)


def test_crossing_bounds_reset() -> None:
    # expected to expire by 13:00 but still LONG at 12:00: reset to the bucket
    assert tighten(at(12), at(13), "LONG", at(12)) == (at(14), at(24), True)


def test_table_through_transition() -> None:
    """The same table driven through `transition`: censored row, then the new rows."""
    s0 = snap([(1, 7, 100, 1, "LONG")])
    tr = transition(None, s0, None, at(10), commodity=False)
    assert tr.flows is None
    assert tr.state.row(0, named=True)["censored"] is True
    for h in (11, 12, 13):
        tr = transition(tr.state, s0, at(h - 1), at(h), commodity=False)
    row = tr.state.row(0, named=True)
    assert (row["exp_lo"], row["exp_hi"]) == (at(15), at(22))
    tr = transition(tr.state, snap([(1, 7, 100, 1, "MEDIUM")]), at(13), at(14), commodity=False)
    row = tr.state.row(0, named=True)
    assert (row["exp_lo"], row["exp_hi"]) == (at(15), at(16))

    s1 = snap([(2, 7, 100, 1, "LONG"), (3, 7, 100, 1, "VERY_LONG"), (4, 7, 100, 1, "SHORT")])
    tr = transition(state([]), s1, at(10), at(11), commodity=False)
    rows = {r["auction_id"]: r for r in tr.state.iter_rows(named=True)}
    assert (rows[2]["exp_lo"], rows[2]["exp_hi"]) == (at(18), at(19))
    assert (rows[3]["exp_lo"], rows[3]["exp_hi"]) == (at(10, day=1), at(11, day=1))
    assert (rows[4]["exp_lo"], rows[4]["exp_hi"]) == (at(11), at(11, 30))
    assert all(not r["censored"] for r in rows.values())
    assert tr.diagnostics["d1_anomalies"] == 1
    assert tr.diagnostics["d1_eligible"] == 3
    assert tr.diagnostics["d1_first_time_left"] == {"SHORT": 1, "LONG": 1, "VERY_LONG": 1}


# -- section 4: worked examples ------------------------------------------------------


def test_market_price_of_worked_book() -> None:
    book = pl.DataFrame(
        {
            "sku_id": [1] * 6,
            "unit_price": [100, 104, 105, 110, 120, 500],
            "qty": [10, 3, 20, 5, 7, 1],
        }
    )
    assert market_prices(book, ["sku_id"])["mkt_price"].to_list() == [101]


def test_commodity_worked_example() -> None:
    p = state(
        [
            (1, 1, 100, 10, "LONG", at(20), at(21)),  # A
            (2, 1, 105, 20, "LONG", at(19), at(20)),  # B
            (3, 1, 110, 5, "LONG", at(19), at(20)),  # C1
            (4, 1, 120, 7, "LONG", at(22), at(23)),  # D
            (5, 1, 104, 3, "SHORT", at(12, 30), at(13, 5)),  # E
            (6, 1, 500, 1, "LONG", at(23), at(23, 30)),  # F
        ]
    )
    c = snap([(2, 1, 105, 12, "LONG"), (3, 1, 110, 5, "LONG"), (7, 1, 99, 4, "LONG")])
    tr = transition(p, c, at(12), at(13), commodity=True)
    assert tr.flows is not None
    f = tr.flows.row(0, named=True)
    assert f == {
        "sku_id": 1,
        "sold_qty": 18,
        "sold_value": 1840,
        "sold_certain_qty": 8,
        "ambiguous_qty": 3,
        "cancelled_qty": 8,
        "expired_qty": 0,
        "new_qty": 4,
        "gap_minutes": 60,
    }
    d = tr.diagnostics
    assert d["classes"] == {"sold_likely": 1, "cancelled": 2, "ambiguous": 1, "expired": 0}
    assert d["partial_fills"] == 1
    assert d["d2_violations"] == 0  # C1 (110) is not cheaper than B (105)
    assert sorted(tr.state["auction_id"].to_list()) == [2, 3, 7]
    b = tr.state.filter(pl.col("auction_id") == 2).row(0, named=True)
    assert (b["qty"], b["qty_first"]) == (12, 20)


@pytest.mark.parametrize(
    ("exp_lo", "exp_hi", "gone_at", "cls"),
    [
        (at(18), at(19), at(15), "sold_likely"),  # far from its end: not expirable
        (at(15), at(16), at(15), "sold_likely"),  # gone at its earliest end: not expirable
        (at(15), at(16), at(16), "ambiguous"),  # an hour past its earliest end: expirable
        (at(14, 50), at(16), at(15), "ambiguous"),  # exactly EPS before the snapshot
        (at(14, 51), at(16), at(15), "sold_likely"),  # one minute inside EPS
    ],
)
def test_expirable_examples(
    exp_lo: datetime, exp_hi: datetime, gone_at: datetime, cls: str
) -> None:
    """Spec 04 section 4: `expirable = exp_lo <= ts1 - EPS`. A plausibly priced listing
    that is not expirable is `sold_likely`, an expirable one `ambiguous`."""
    p = state([(1, 1, 100, 1, "LONG", exp_lo, exp_hi)])
    tr = transition(p, snap([]), gone_at - timedelta(hours=1), gone_at, commodity=False)
    classes = dict.fromkeys(("sold_likely", "cancelled", "ambiguous", "expired"), 0)
    assert tr.diagnostics["classes"] == {**classes, cls: 1}


@pytest.mark.parametrize(
    ("first_tl", "end_lo", "end_hi"),
    [("MEDIUM", 12, 13), ("LONG", 18, 19)],  # a 2-hour and an 8-hour auction
)
def test_sale_at_the_earliest_end_is_counted(first_tl: str, end_lo: int, end_hi: int) -> None:
    """Spec 04 section 4, worked example "short auctions": absent at 10:00, first seen at
    11:00. Gone at the first snapshot at which it could have run out, it was bought (it
    was posted after 10:00, so it ends after that snapshot); gone one snapshot later, it
    may have expired."""
    listing = (1, 1, 100, 1, first_tl)
    tr = transition(state([]), snap([listing]), at(10), at(11), commodity=False)
    row = tr.state.row(0, named=True)
    assert (row["exp_lo"], row["exp_hi"]) == (at(end_lo), at(end_hi))
    st = tr.state
    for h in range(12, end_lo):  # still listed: LONG, then MEDIUM in its last two hours
        seen = (1, 1, 100, 1, "LONG" if h < end_lo - 1 else "MEDIUM")
        st = transition(st, snap([seen]), at(h - 1), at(h), commodity=False).state
        row = st.row(0, named=True)
        assert (row["exp_lo"], row["exp_hi"]) == (at(end_lo), at(end_hi))
    sold = transition(st, snap([]), at(end_lo - 1), at(end_lo), commodity=False)
    assert sold.flows is not None
    assert sold.diagnostics["classes"]["sold_likely"] == 1
    assert sold.flows["sold_qty"].to_list() == [1]
    short = snap([(1, 1, 100, 1, "SHORT")])
    last = transition(st, short, at(end_lo - 1), at(end_lo), commodity=False)
    late = transition(last.state, snap([]), at(end_lo), at(end_hi), commodity=False)
    assert late.flows is not None
    assert late.diagnostics["classes"]["ambiguous"] == 1
    assert late.flows["sold_qty"].to_list() == [0]


def _equal_price(vanished_seen: int, survivor_seen: int, *, commodity: bool = True) -> Any:
    """Two listings at 100: one first seen at `vanished_seen` is gone at 13:00, the other
    (first seen at `survivor_seen`) keeps its 10 units."""
    far = (at(20), at(21))
    p = pl.concat(
        [
            state([(1, 1, 100, 10, "LONG", *far)], first_seen=at(vanished_seen)),
            state([(2, 1, 100, 10, "LONG", *far)], first_seen=at(survivor_seen)),
        ]
    )
    tr = transition(p, snap([(2, 1, 100, 10, "LONG")]), at(12), at(13), commodity=commodity)
    assert tr.flows is not None
    return tr.flows.row(0, named=True)


def test_equal_price_worked_example() -> None:
    """Spec 04 section 4, rule c for commodities: at equal price the most recently posted
    listing sells first, so an older one that vanishes beside it was not bought."""
    older = _equal_price(8, 10)  # the vanished listing was posted first
    assert (older["sold_qty"], older["cancelled_qty"]) == (0, 10)
    newer = _equal_price(10, 8)  # the vanished listing was the newer one
    assert (newer["sold_qty"], newer["sold_value"], newer["cancelled_qty"]) == (10, 1000, 0)
    unknown = _equal_price(8, 8)  # first seen together: the order is not known
    assert unknown["sold_qty"] == 10
    single_items = _equal_price(8, 10, commodity=False)  # buyers pick the auction
    assert single_items["sold_qty"] == 10


def test_equal_price_older_listing_that_could_expire_is_expired() -> None:
    p = pl.concat(
        [
            state([(1, 1, 100, 10, "SHORT", at(12, 30), at(13, 5))], first_seen=at(8)),
            state([(2, 1, 100, 10, "LONG", at(20), at(21))], first_seen=at(10)),
        ]
    )
    tr = transition(p, snap([(2, 1, 100, 10, "LONG")]), at(12), at(13), commodity=True)
    assert tr.diagnostics["classes"] == {
        "sold_likely": 0, "cancelled": 0, "ambiguous": 0, "expired": 1
    }  # fmt: skip


def test_newest_first_diagnostic() -> None:
    """Fills that had another survivor at their price, and those that contradict C4."""
    far = (at(20), at(21))
    p = pl.concat(
        [
            state([(1, 1, 100, 10, "LONG", *far), (4, 2, 100, 10, "LONG", *far)], at(8)),
            state([(2, 1, 100, 10, "LONG", *far), (5, 2, 100, 10, "LONG", *far)], at(10)),
            state([(3, 1, 105, 10, "LONG", *far)], at(11)),
        ]
    )
    # sku 1: the newer listing is bought first; sku 2: the older one while the newer is whole
    c = snap(
        [
            (1, 1, 100, 10, "LONG"),
            (2, 1, 100, 4, "LONG"),
            (3, 1, 105, 10, "LONG"),
            (4, 2, 100, 7, "LONG"),
            (5, 2, 100, 10, "LONG"),
        ]
    )
    d = transition(p, c, at(12), at(13), commodity=True).diagnostics
    assert (d["partial_fills"], d["same_price_fills"], d["newest_first_violations"]) == (2, 2, 1)
    d = transition(p, c, at(12), at(13), commodity=False).diagnostics
    assert (d["same_price_fills"], d["newest_first_violations"]) == (0, 0)


def test_non_commodity_worked_example() -> None:
    far = (at(20), at(21))
    p = state(
        [
            (a, 1, price, 1, "LONG", *far)
            for a, price in [(1, 1000), (2, 1040), (3, 1500), (4, 1080)]
        ]
    )
    c = snap([(2, 1, 1040, 1, "LONG")])
    tr = transition(p, c, at(12), at(13), commodity=False)
    assert tr.flows is not None
    f = tr.flows.row(0, named=True)
    assert (f["sold_qty"], f["sold_value"], f["cancelled_qty"]) == (2, 2080, 1)
    assert tr.diagnostics["classes"]["sold_likely"] == 2


def test_commodity_tolerance_is_a_parameter() -> None:
    far = (at(20), at(21))
    p = state([(1, 1, 100, 5, "LONG", *far), (2, 1, 103, 5, "LONG", *far)])
    c = snap([(1, 1, 100, 5, "LONG")])
    strict = transition(p, c, at(12), at(13), commodity=True)
    loose = transition(
        p, c, at(12), at(13), commodity=True, params=LifecycleParams(commodity_tol_bp=500)
    )
    assert strict.flows is not None and loose.flows is not None
    assert strict.flows["cancelled_qty"].to_list() == [5]
    assert loose.flows["sold_qty"].to_list() == [5]


# -- edge cases -----------------------------------------------------------------------


def test_first_snapshot_has_no_flows() -> None:
    tr = transition(None, snap([(1, 1, 10, 3, "LONG")]), None, at(10), commodity=True)
    assert tr.flows is None
    assert tr.diagnostics["mode"] == "first"
    r = tr.state.row(0, named=True)
    assert r["censored"] and (r["exp_lo"], r["exp_hi"]) == (at(12), at(22))


def test_gap_over_180_minutes() -> None:
    p = state([(1, 1, 10, 3, "VERY_LONG", at(20), at(23)), (2, 1, 11, 3, "LONG", at(12), at(14))])
    c = snap([(1, 1, 10, 3, "LONG"), (3, 1, 12, 2, "LONG")])
    tr = transition(p, c, at(10), at(13, 1), commodity=True)
    assert tr.flows is None
    assert tr.diagnostics["mode"] == "gap"
    rows = {r["auction_id"]: r for r in tr.state.iter_rows(named=True)}
    assert set(rows) == {1, 3}
    # survivor keeps its row, bounds tightened by the LONG observation at 13:01
    assert (rows[1]["exp_lo"], rows[1]["exp_hi"]) == (at(20), at(23))
    assert rows[1]["censored"] is False
    # new auction: censored, bucket bounds only, not in D1
    assert rows[3]["censored"] is True
    assert (rows[3]["exp_lo"], rows[3]["exp_hi"]) == (at(15, 1), at(25, 1))
    assert "d1_eligible" not in tr.diagnostics


def test_gap_of_exactly_180_minutes_has_flows() -> None:
    p = state([(1, 1, 10, 3, "LONG", at(20), at(21))])
    tr = transition(p, snap([]), at(10), at(13), commodity=True)
    assert tr.flows is not None and tr.flows["gap_minutes"].to_list() == [180]


def test_quantity_increase_is_counted_and_ignored() -> None:
    p = state([(1, 1, 10, 3, "LONG", at(20), at(21))])
    tr = transition(p, snap([(1, 1, 10, 5, "LONG")]), at(12), at(13), commodity=True)
    assert tr.diagnostics["qty_increase"] == 1
    assert tr.flows is not None
    assert tr.flows.row(0, named=True)["sold_qty"] == 0
    assert tr.state["qty"].to_list() == [5]


def test_bid_only_auction_vanishing_is_never_a_sale() -> None:
    p = state(
        [
            (1, 1, None, 1, "LONG", at(20), at(21)),  # not expirable: cancelled
            (2, 1, None, 1, "SHORT", at(12, 30), at(13)),  # expirable: expired
        ]
    )
    tr = transition(p, snap([]), at(12), at(13), commodity=False)
    assert tr.flows is not None
    f = tr.flows.row(0, named=True)
    assert (f["sold_qty"], f["cancelled_qty"], f["expired_qty"]) == (0, 1, 1)


def test_sku_selling_out_completely() -> None:
    far = (at(20), at(21))
    p = state(
        [(1, 5, 100, 4, "LONG", *far), (2, 5, 101, 6, "LONG", *far), (3, 6, 50, 1, "LONG", *far)]
    )
    c = snap([(3, 6, 50, 1, "LONG")])
    tr = transition(p, c, at(12), at(13), commodity=True)
    assert tr.flows is not None
    f = {r["sku_id"]: r for r in tr.flows.iter_rows(named=True)}
    assert (f[5]["sold_qty"], f[5]["sold_value"]) == (10, 4 * 100 + 6 * 101)
    assert f[6]["sold_qty"] == 0


def test_sku_appearing_for_the_first_time() -> None:
    p = state([(1, 5, 100, 4, "LONG", at(20), at(21))])
    c = snap([(1, 5, 100, 4, "LONG"), (2, 9, 70, 8, "MEDIUM")])
    tr = transition(p, c, at(12), at(13), commodity=True)
    assert tr.flows is not None
    f = {r["sku_id"]: r for r in tr.flows.iter_rows(named=True)}
    assert f[9]["new_qty"] == 8 and f[9]["sold_qty"] == 0
    assert f[5]["new_qty"] == 0
    r = tr.state.filter(pl.col("auction_id") == 2).row(0, named=True)
    assert (r["censored"], r["first_seen_ts"], r["exp_lo"], r["exp_hi"]) == (
        False,
        at(13),
        at(14),
        at(15),
    )


def test_d2_counts_fill_behind_cheaper_untouched_survivor() -> None:
    far = (at(20), at(21))
    p = state([(1, 1, 100, 5, "LONG", *far), (2, 1, 105, 5, "LONG", *far)])
    c = snap([(1, 1, 100, 5, "LONG"), (2, 1, 105, 2, "LONG")])
    tr = transition(p, c, at(12), at(13), commodity=True)
    assert tr.diagnostics["partial_fills"] == 1
    assert tr.diagnostics["d2_violations"] == 1


def test_expired_lifetime_histogram() -> None:
    p = state([(1, 1, 10_000, 1, "SHORT", at(12, 20), at(12, 50))], first_seen=at(5))
    # mkt is 10,000 but a cheaper survivor exists: not plausible, expirable -> expired
    p = pl.concat([p, state([(2, 1, 100, 1, "LONG", at(20), at(21))], first_seen=at(5))])
    tr = transition(p, snap([(2, 1, 100, 1, "LONG")]), at(12), at(13), commodity=False)
    assert tr.diagnostics["classes"]["expired"] == 1
    assert tr.diagnostics["expired_lifetime_hours"] == {"7": 1}
