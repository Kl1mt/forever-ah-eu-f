from __future__ import annotations

import math
import random
from fractions import Fraction

import polars as pl
import pytest

from fah.pipeline.metrics import BuyCost, book_levels, buy_cost, buy_up_to, sku_metrics
from fah.pipeline.normalize import NORM_SCHEMA

Book = list[tuple[int, int]]


def listings(books: dict[int, Book], bid_only: dict[int, int] | None = None) -> pl.DataFrame:
    """Normalized rows for several skus (item ids), one auction per unit-level split
    into two rows when possible so that levels are aggregated."""
    rows: list[dict[str, object]] = []
    aid = 0
    for item, book in books.items():
        for price, qty in book:
            parts = [qty] if qty < 2 else [qty // 2, qty - qty // 2]
            for part in parts:
                aid += 1
                rows.append(
                    dict(
                        auction_id=aid,
                        item_id=item,
                        bonus_key="",
                        qty=part,
                        unit_price=price,
                        bid=None,
                        time_left=2,
                        extra=None,
                    )
                )
    for item, n in (bid_only or {}).items():
        for _ in range(n):
            aid += 1
            rows.append(dict(auction_id=aid, item_id=item, bonus_key="", qty=1,
                             unit_price=None, bid=10, time_left=2, extra=None))  # fmt: skip
    return pl.DataFrame(rows, schema=NORM_SCHEMA)


# Spec 03 section 3 worked examples:
# book, n15, n30, taken, m, s, mkt, median, (qty5, qty10, qty25)
EXAMPLES = [
    ([(100, 2), (105, 3), (110, 5), (200, 10)], 3, 6, [(100, 2), (105, 3), (110, 1)],
     104.1667, 3.4359, 103, 110, (5, 10, 10)),
    ([(10, 1), (50, 4), (52, 15)], 3, 6, [(10, 1), (50, 4), (52, 1)],
     43.6667, 15.0739, 50, 52, (1, 1, 1)),
    ([(777, 1)], 1, 1, [(777, 1)], 777, 0, 777, 777, (1, 1, 1)),
    ([(100, 1), (300, 1)], 1, 1, [(100, 1)], 100, 0, 100, 100, (1, 1, 1)),
    ([(100, 20), (150, 80)], 15, 30, [(100, 20)], 100, 0, 100, 150, (20, 20, 20)),
    ([(100, 5), (101, 5), (150, 90)], 15, 30, [(100, 5), (101, 5), (150, 20)],
     133.5, 23.3363, 134, 150, (10, 10, 10)),
    ([(95, 20), (96, 40), (99, 100), (120, 300), (500, 5)], 70, 140,
     [(95, 20), (96, 40), (99, 80)], 97.5714, 1.6782, 98, 120, (160, 160, 160)),
]  # fmt: skip


def reference(book: Book) -> dict[str, object]:
    """Slow, literal, exact implementation of spec 03 section 3 for one sorted book."""
    n = sum(q for _, q in book)
    n15, n30 = math.ceil(Fraction(15, 100) * n), math.ceil(Fraction(30, 100) * n)
    taken: Book = []
    c, prev = 0, None
    for p, q in book:
        if c >= n30:
            break
        if c >= n15 and prev is not None and p * 10 > prev * 12:
            break
        t = min(q, n30 - c)
        taken.append((p, t))
        c += t
        prev = p
    tot = sum(t for _, t in taken)
    m = Fraction(sum(p * t for p, t in taken), tot)
    var = Fraction(sum(t * (p - m) ** 2 for p, t in taken), tot)
    # |p - m| > 1.5 s  <=>  (p - m)^2 > 2.25 var
    kept = [(p, t) for p, t in taken if (p - m) ** 2 <= Fraction(9, 4) * var]
    mean = Fraction(sum(p * t for p, t in kept), sum(t for _, t in kept))
    mkt = math.floor(mean + Fraction(1, 2))
    cum, median = 0, None
    for p, q in book:
        cum += q
        if cum >= (n + 1) // 2:
            median = p
            break
    lo = book[0][0]
    depth = [sum(q for p, q in book if p * 100 <= lo * (100 + x)) for x in (5, 10, 25)]
    return {
        "n15": n15, "n30": n30, "taken": taken, "m": float(m), "s": math.sqrt(var),
        "mkt": mkt, "median": median, "depth": tuple(depth), "min": lo, "qty": n,
    }  # fmt: skip


@pytest.mark.parametrize("ex", EXAMPLES, ids=[f"ex{i + 1}" for i in range(len(EXAMPLES))])
def test_spec_examples(ex: tuple) -> None:  # type: ignore[type-arg]
    book, n15, n30, taken, m, s, mkt, median, depth = ex
    ref = reference(book)
    assert (ref["n15"], ref["n30"], ref["taken"]) == (n15, n30, taken)
    assert ref["m"] == pytest.approx(m, abs=1e-4)
    assert ref["s"] == pytest.approx(s, abs=1e-4)
    assert (ref["mkt"], ref["median"], ref["depth"]) == (mkt, median, depth)

    out = sku_metrics(listings({1: book})).row(0, named=True)
    assert out["mkt_price"] == mkt
    assert out["median_price"] == median
    assert (out["qty_5pct"], out["qty_10pct"], out["qty_25pct"]) == depth
    assert out["min_price"] == book[0][0]
    assert out["qty"] == sum(q for _, q in book)


def test_all_examples_in_one_frame() -> None:
    books = {i + 1: ex[0] for i, ex in enumerate(EXAMPLES)}
    out = sku_metrics(listings(books))
    assert out["mkt_price"].to_list() == [ex[6] for ex in EXAMPLES]
    assert out["median_price"].to_list() == [ex[7] for ex in EXAMPLES]


def test_levels_and_bid_only() -> None:
    frame = listings({1: [(100, 2), (105, 3)], 2: [(7, 1)]}, bid_only={1: 2, 3: 4})
    levels = book_levels(frame)
    assert levels.select("item_id", "unit_price", "qty", "n_auctions").rows() == [
        (1, 100, 2, 2), (1, 105, 3, 2), (2, 7, 1, 1),
    ]  # fmt: skip
    out = {r["item_id"]: r for r in sku_metrics(frame).iter_rows(named=True)}
    assert out[1]["n_bid_only"] == 2 and out[1]["n_auctions"] == 4 and out[1]["qty"] == 5
    assert out[3]["qty"] == 0 and out[3]["n_auctions"] == 0 and out[3]["n_bid_only"] == 4
    assert out[3]["mkt_price"] is None and out[3]["min_price"] is None


def test_buy_cost_and_up_to() -> None:
    book = [(100, 2), (105, 3), (110, 5)]
    assert buy_cost(book, 4) == BuyCost(units=4, cost=410, max_price=105, complete=True)
    assert buy_up_to(book, 105) == (5, 515)
    assert buy_cost(book, 11) == BuyCost(units=10, cost=1065, max_price=110, complete=False)
    assert buy_up_to(book, 99) == (0, 0)
    assert buy_cost(book, 0) == BuyCost(units=0, cost=0, max_price=None, complete=True)


def _random_book(rng: random.Random) -> Book:
    style = rng.randrange(4)
    n_levels = rng.randint(1, 12)
    if style == 0:  # gear-like: few units, wide prices
        prices = rng.sample(range(1, 2_000_000), n_levels)
        return sorted((p, rng.randint(1, 3)) for p in prices)
    if style == 1:  # commodity-like: clustered prices, big stacks
        base = rng.randint(5, 5000)
        pset = {base + rng.randint(0, base // 2 + 3) for _ in range(n_levels)}
        return sorted((p, rng.choice([1, 5, 20, 200, 1000, 10_000])) for p in pset)
    if style == 2:  # price walls exactly at 1.2x and ties
        p, book = rng.choice([5, 10, 50, 100]), []
        for _ in range(n_levels):
            book.append((p, rng.randint(1, 30)))
            p = p * 6 // 5 if p % 5 == 0 and rng.random() < 0.5 else p + rng.randint(1, 3)
        return book
    tiny = {rng.choice([10, 11, 12, 13, 20, 40]) for _ in range(n_levels)}  # tiny books
    return sorted((p, rng.randint(1, 4)) for p in tiny)


def test_property_matches_reference() -> None:
    rng = random.Random(20261215)
    books = {i: _random_book(rng) for i in range(1, 501)}
    out = sku_metrics(listings(books))
    assert out.height == 500
    for row in out.iter_rows(named=True):
        ref = reference(books[row["item_id"]])
        got = (row["mkt_price"], row["median_price"], row["min_price"], row["qty"])
        assert got == (ref["mkt"], ref["median"], ref["min"], ref["qty"]), row["item_id"]
        depth = (row["qty_5pct"], row["qty_10pct"], row["qty_25pct"])
        assert depth == ref["depth"]


def test_outlier_boundary_is_exact() -> None:
    # Taken 1000x4 and 2000x9: m = 22000/13, s = 6000/13, so |1000 - m| = 9000/13 = 1.5 s
    # exactly. Strictly greater is required to drop, so nothing is dropped: mkt 1692
    # (dropping 1000 would give 2000).
    book = [(1000, 4), (2000, 9), (2100, 30)]
    assert reference(book)["mkt"] == 1692
    assert sku_metrics(listings({1: book}))["mkt_price"].to_list() == [1692]
