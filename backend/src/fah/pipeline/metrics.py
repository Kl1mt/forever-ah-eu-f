"""Book levels and per-sku price metrics (spec 03 sections 2 to 4).

Pure functions over polars frames, vectorized over every sku of a snapshot. Money is
integer copper throughout; the one float step (the 1.5 sigma outlier test) is checked
exactly with Python integers whenever it is within rounding distance of the boundary.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import polars as pl

DEFAULT_KEYS: tuple[str, ...] = ("item_id", "bonus_key")

METRIC_COLUMNS: tuple[str, ...] = (
    "min_price",
    "mkt_price",
    "median_price",
    "qty",
    "n_auctions",
    "n_bid_only",
    "qty_5pct",
    "qty_10pct",
    "qty_25pct",
)

# Relative distance from the outlier boundary under which the float test is not trusted.
_AMBIGUOUS_REL = 1e-9


def book_levels(listings: pl.DataFrame, keys: Sequence[str] = DEFAULT_KEYS) -> pl.DataFrame:
    """Price levels per sku: `keys..., unit_price, qty, n_auctions` over buyout rows,
    sorted by keys and price. `qty` is Int64 (a level can exceed 2^31 units only in
    theory, but sums must not overflow)."""
    k = list(keys)
    return (
        listings.lazy()
        .filter(pl.col("unit_price").is_not_null())
        .group_by([*k, "unit_price"])
        .agg(pl.col("qty").cast(pl.Int64).sum().alias("qty"), pl.len().alias("n_auctions"))
        .with_columns(pl.col("n_auctions").cast(pl.Int32))
        .sort([*k, "unit_price"])
        .collect()
    )


def _exact_drops(t: list[int], p: list[int]) -> list[bool]:
    """Spec 03 step 4 in exact integers: drop iff |p - m| > 1.5 s, with m = S/T and
    s^2 = W/T^3 where W = sum t (T p - S)^2. Squared and scaled: 4 T (T p - S)^2 > 9 W."""
    total = sum(t)
    s = sum(ti * pi for ti, pi in zip(t, p, strict=True))
    w = sum(ti * (total * pi - s) ** 2 for ti, pi in zip(t, p, strict=True))
    return [4 * total * (total * pi - s) ** 2 > 9 * w for pi in p]


def _market_price(levels: pl.DataFrame, keys: list[str]) -> pl.DataFrame:
    """Market price per sku from sorted levels (spec 03 section 3, steps 1 to 5)."""
    over = keys
    taken = (
        levels.lazy()
        .with_columns(
            n_total=pl.col("qty").sum().over(over),
            c_prev=(pl.col("qty").cum_sum() - pl.col("qty")).over(over),
            prev=pl.col("unit_price").shift(1).over(over),
        )
        .with_columns(
            n15=(pl.col("n_total") * 15 + 99) // 100,  # ceil(0.15 N)
            n30=(pl.col("n_total") * 30 + 99) // 100,  # ceil(0.30 N)
        )
        .with_columns(
            stop=(pl.col("c_prev") >= pl.col("n30"))
            | (
                (pl.col("c_prev") >= pl.col("n15"))
                & (pl.col("unit_price") * 10 > pl.col("prev") * 12).fill_null(False)
            )
        )
        .with_columns(stopped=pl.col("stop").cast(pl.Int32).cum_max().over(over) > 0)
        .filter(~pl.col("stopped"))
        .with_columns(t=pl.min_horizontal(pl.col("qty"), pl.col("n30") - pl.col("c_prev")))
        .select([*keys, "unit_price", "t"])
        .with_columns(
            big_t=pl.col("t").sum().over(over),
            big_s=(pl.col("t") * pl.col("unit_price")).sum().over(over),
        )
        .with_columns(dev=pl.col("unit_price") - pl.col("big_s") / pl.col("big_t"))
        .with_columns(
            sigma=((pl.col("t") * pl.col("dev") ** 2).sum().over(over) / pl.col("big_t")).sqrt()
        )
        .with_columns(margin=pl.col("dev").abs() - 1.5 * pl.col("sigma"))
        .with_columns(
            drop=pl.col("margin") > 0,
            # sigma == 0 is exact (all taken prices equal: S / T is exact, dev is 0)
            ambiguous=(pl.col("sigma") > 0)
            & (
                pl.col("margin").abs()
                <= _AMBIGUOUS_REL * (pl.col("unit_price").abs().cast(pl.Float64) + 1.0)
            ),
        )
        .collect()
    )

    amb_keys = taken.filter(pl.col("ambiguous")).select(keys).unique()
    if amb_keys.height:
        sub = taken.join(amb_keys, on=keys, how="semi")
        fixed: list[pl.DataFrame] = []
        for _, grp in sub.group_by(keys, maintain_order=True):
            drops = _exact_drops(grp["t"].to_list(), grp["unit_price"].to_list())
            fixed.append(grp.with_columns(drop=pl.Series(drops, dtype=pl.Boolean)))
        rest = taken.join(amb_keys, on=keys, how="anti")
        taken = pl.concat([rest, *fixed]).sort([*keys, "unit_price"])

    return (
        taken.lazy()
        .filter(~pl.col("drop"))
        .group_by(keys)
        .agg(
            kept_t=pl.col("t").sum(),
            kept_s=(pl.col("t") * pl.col("unit_price")).sum(),
        )
        # mean rounded half up: floor((2 S + T) / 2 T)
        .select(
            *keys,
            mkt_price=(pl.col("kept_s") * 2 + pl.col("kept_t")) // (pl.col("kept_t") * 2),
        )
        .collect()
    )


def market_prices(listings: pl.DataFrame, keys: Sequence[str] = DEFAULT_KEYS) -> pl.DataFrame:
    """`keys..., mkt_price` for every sku with at least one buyout row (spec 03 section 3)."""
    k = list(keys)
    return _market_price(book_levels(listings, k), k)


def sku_metrics(listings: pl.DataFrame, keys: Sequence[str] = DEFAULT_KEYS) -> pl.DataFrame:
    """One row per sku present in `listings` (buyout or bid-only) with the metric
    columns of spec 03 section 3. Skus with only bid-only rows get `qty = 0`,
    `n_auctions = 0` and NULL prices."""
    k = list(keys)
    levels = book_levels(listings, k)

    base = (
        levels.lazy()
        .group_by(k)
        .agg(
            min_price=pl.col("unit_price").min(),
            qty=pl.col("qty").sum(),
            n_auctions=pl.col("n_auctions").sum(),
        )
        .collect()
    )
    median = (
        levels.lazy()
        .with_columns(
            cum=pl.col("qty").cum_sum().over(k),
            half=(pl.col("qty").sum().over(k) + 1) // 2,
        )
        .filter(pl.col("cum") >= pl.col("half"))
        .group_by(k)
        .agg(median_price=pl.col("unit_price").min())
        .collect()
    )
    depth = (
        levels.lazy()
        .with_columns(min_p=pl.col("unit_price").min().over(k))
        .group_by(k)
        .agg(
            *[
                pl.col("qty")
                .filter(pl.col("unit_price") * 100 <= pl.col("min_p") * (100 + x))
                .sum()
                .alias(f"qty_{x}pct")
                for x in (5, 10, 25)
            ]
        )
        .collect()
    )
    bid_only = (
        listings.lazy().group_by(k).agg(n_bid_only=pl.col("unit_price").is_null().sum()).collect()
    )
    mkt = _market_price(levels, k)

    out = (
        bid_only.join(base, on=k, how="left")
        .join(mkt, on=k, how="left")
        .join(median, on=k, how="left")
        .join(depth, on=k, how="left")
        .with_columns(
            pl.col("qty", "n_auctions", "qty_5pct", "qty_10pct", "qty_25pct").fill_null(0),
        )
        .with_columns(
            pl.col("min_price", "mkt_price", "median_price").cast(pl.Int64),
            pl.col("qty", "n_auctions", "n_bid_only", "qty_5pct", "qty_10pct", "qty_25pct").cast(
                pl.Int64
            ),
        )
        .select([*k, *METRIC_COLUMNS])
        .sort(k)
    )
    return out


# -- book walks (spec 03 section 4) ---------------------------------------------------

Book = Sequence[tuple[int, int]]  # (unit_price, qty), sorted by price ascending


@dataclass(frozen=True)
class BuyCost:
    units: int
    cost: int
    max_price: int | None
    complete: bool


def buy_cost(book: Book, n: int) -> BuyCost:
    """Total cost of the cheapest `n` units and the highest unit price paid. If the
    book holds fewer than `n` units: `complete=False` with the whole book."""
    if n < 0:
        raise ValueError("n must be >= 0")
    units = cost = 0
    max_price: int | None = None
    for price, qty in book:
        if units >= n:
            break
        take = min(qty, n - units)
        units += take
        cost += take * price
        max_price = price
    return BuyCost(units=units, cost=cost, max_price=max_price, complete=units >= n)


def buy_up_to(book: Book, limit: int) -> tuple[int, int]:
    """`(units, cost)` of every unit priced at or below `limit`."""
    units = cost = 0
    for price, qty in book:
        if price > limit:
            break
        units += qty
        cost += qty * price
    return units, cost
