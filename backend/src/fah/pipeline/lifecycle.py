"""Listing lifecycle and inferred sales (spec 04 sections 2 to 5).

Pure functions over polars frames: no database, no files, no clock. The pipeline keeps
the state frame in `data/state/{house}_{kind}.parquet` (see `fah.pipeline.state`).

`transition(state, snapshot, prev_ts, ts)` turns the state after the previous snapshot
(`P`, taken at `prev_ts`) and the current snapshot (`C`, at `ts`) into the new state,
the flows per sku (spec 04 section 4) and the diagnostic counters of one transition
(section 5). Times are handled as integer microseconds since the epoch inside, and as
`Datetime("us", "UTC")` in the frames.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import polars as pl

from fah.pipeline.metrics import market_prices
from fah.pipeline.normalize import TIME_LEFT

_US_PER_MIN = 60_000_000
_BP = 10_000  # basis points: tolerances and the price guard are compared in integers
_TS = pl.Datetime("us", "UTC")
_TL_NAMES = {code: name for name, code in TIME_LEFT.items()}

STATE_SCHEMA: dict[str, pl.DataType] = {
    "auction_id": pl.Int64(),
    "sku_id": pl.Int32(),
    "unit_price": pl.Int64(),
    "qty": pl.Int32(),
    "time_left": pl.UInt8(),
    "first_seen_ts": _TS,
    "censored": pl.Boolean(),
    "exp_lo": _TS,
    "exp_hi": _TS,
    "qty_first": pl.Int32(),
}

FLOW_COLUMNS: tuple[str, ...] = (
    "sold_qty",
    "sold_value",
    "sold_certain_qty",
    "ambiguous_qty",
    "cancelled_qty",
    "expired_qty",
    "new_qty",
    "gap_minutes",
)

CLASSES = ("sold_likely", "cancelled", "ambiguous", "expired")


@dataclass(frozen=True)
class LifecycleParams:
    """Spec 04 section 1. Price factors are in basis points so every comparison is an
    integer one: `PRICE_GUARD` 3.0 = 30,000 bp, `ITEM_TOL` 0.05 = 500 bp.
    `commodity_tol_bp` is the commodity tolerance of rule c (spec: 0; kept configurable
    after in-game check C1, diagnostic D2 decides)."""

    # [lo, hi) remaining minutes per time_left code (SHORT, MEDIUM, LONG, VERY_LONG)
    bucket_min: tuple[tuple[int, int], ...] = ((0, 30), (30, 120), (120, 720), (720, 1440))
    durations_min: tuple[int, ...] = (120, 480, 1440)
    eps_min: int = 10  # expirable only when exp_lo is at least this long before the snapshot
    price_guard_bp: int = 30_000
    item_tol_bp: int = 500
    commodity_tol_bp: int = 0
    max_gap_min: int = 180  # longer transitions have no flows
    d1_gap_min: int = 75  # D1 looks at first sightings after gaps up to this


DEFAULT_PARAMS = LifecycleParams()


@dataclass
class Transition:
    state: pl.DataFrame
    flows: pl.DataFrame | None  # `sku_id, *FLOW_COLUMNS`; None when the transition has none
    diagnostics: dict[str, Any] = field(default_factory=dict)


def empty_state() -> pl.DataFrame:
    return pl.DataFrame(schema=STATE_SCHEMA)


def _us(ts: datetime) -> int:
    if ts.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    delta = ts.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def gap_minutes(a: datetime, b: datetime) -> int:
    """Whole minutes from `a` to `b`, rounded half up (snapshot times carry seconds)."""
    return (_us(b) - _us(a) + _US_PER_MIN // 2) // _US_PER_MIN


_minutes = gap_minutes


def _bucket(params: LifecycleParams) -> tuple[pl.Expr, pl.Expr]:
    """`(lo, hi)` minutes of the row's `time_left` bucket as Int64 expressions."""
    lo = {i: b[0] for i, b in enumerate(params.bucket_min)}
    hi = {i: b[1] for i, b in enumerate(params.bucket_min)}
    tl = pl.col("time_left")
    return (
        tl.replace_strict(lo, return_dtype=pl.Int64),
        tl.replace_strict(hi, return_dtype=pl.Int64),
    )


def _first_bounds(
    frame: pl.DataFrame, t_us: int, prev_us: int, params: LifecycleParams
) -> pl.DataFrame:
    """Adds `lo_us, hi_us, anomaly` for first observations of non-censored auctions
    (spec 04 section 3, posting window). `gap` uses the exact times."""
    lo, hi = _bucket(params)
    gap = t_us - prev_us
    lo_us = lo * _US_PER_MIN + t_us
    hi_us = hi * _US_PER_MIN + t_us
    los: list[pl.Expr] = []
    his: list[pl.Expr] = []
    for d in params.durations_min:
        d_us = d * _US_PER_MIN
        feasible = (lo * _US_PER_MIN < d_us) & (pl.lit(d_us) < hi * _US_PER_MIN + gap)
        los.append(pl.when(feasible).then(pl.max_horizontal(pl.lit(prev_us + d_us), lo_us)))
        his.append(pl.when(feasible).then(pl.min_horizontal(pl.lit(t_us + d_us), hi_us)))
    return frame.with_columns(
        f_lo=pl.min_horizontal(*los), f_hi=pl.max_horizontal(*his), b_lo=lo_us, b_hi=hi_us
    ).with_columns(
        anomaly=pl.col("f_lo").is_null(),
        lo_us=pl.coalesce("f_lo", "b_lo"),
        hi_us=pl.coalesce("f_hi", "b_hi"),
    )


def expiry_bounds(
    time_left: str,
    t: datetime,
    prev_ts: datetime | None,
    params: LifecycleParams = DEFAULT_PARAMS,
) -> tuple[datetime, datetime, bool]:
    """First observation of one auction: `(exp_lo, exp_hi, anomaly)`. With `prev_ts`
    None the auction is censored and gets the bucket bounds only."""
    frame = pl.DataFrame({"time_left": [TIME_LEFT[time_left]]}, schema={"time_left": pl.UInt8})
    t_us = _us(t)
    if prev_ts is None:
        lo, hi = _bucket(params)
        row = frame.select(
            lo_us=lo * _US_PER_MIN + t_us, hi_us=hi * _US_PER_MIN + t_us, anomaly=pl.lit(False)
        ).row(0)
    else:
        row = (
            _first_bounds(frame, t_us, _us(prev_ts), params)
            .select("lo_us", "hi_us", "anomaly")
            .row(0)
        )
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    return (
        epoch + timedelta(microseconds=row[0]),
        epoch + timedelta(microseconds=row[1]),
        bool(row[2]),
    )


def tighten(
    exp_lo: datetime,
    exp_hi: datetime,
    time_left: str,
    t: datetime,
    params: LifecycleParams = DEFAULT_PARAMS,
) -> tuple[datetime, datetime, bool]:
    """A later observation: `(exp_lo, exp_hi, reset)`; crossing bounds reset to the
    bucket (spec 04 section 3)."""
    lo_m, hi_m = params.bucket_min[TIME_LEFT[time_left]]
    lo = max(exp_lo, t + timedelta(minutes=lo_m))
    hi = min(exp_hi, t + timedelta(minutes=hi_m))
    if lo > hi:
        return t + timedelta(minutes=lo_m), t + timedelta(minutes=hi_m), True
    return lo, hi, False


def _to_ts(col: str) -> pl.Expr:
    return pl.from_epoch(pl.col(col), time_unit="us").dt.replace_time_zone("UTC").alias(col)


def _epoch(col: str) -> pl.Expr:
    return pl.col(col).dt.epoch("us")


def _new_rows(
    new: pl.DataFrame, t_us: int, prev_us: int | None, params: LifecycleParams
) -> pl.DataFrame:
    """State rows for auctions not in `P`. `prev_us` None: censored, bucket bounds."""
    if prev_us is None:
        lo, hi = _bucket(params)
        out = new.with_columns(
            lo_us=lo * _US_PER_MIN + t_us, hi_us=hi * _US_PER_MIN + t_us, anomaly=pl.lit(False)
        )
    else:
        out = _first_bounds(new, t_us, prev_us, params)
    return out.with_columns(
        first_seen_ts=pl.lit(t_us),
        censored=pl.lit(prev_us is None),
        qty_first=pl.col("qty"),
    )


def _state_frame(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(exp_lo=pl.col("lo_us"), exp_hi=pl.col("hi_us")).select(
        pl.col("auction_id").cast(pl.Int64),
        pl.col("sku_id").cast(pl.Int32),
        pl.col("unit_price").cast(pl.Int64),
        pl.col("qty").cast(pl.Int32),
        pl.col("time_left").cast(pl.UInt8),
        _to_ts("first_seen_ts"),
        pl.col("censored").cast(pl.Boolean),
        _to_ts("exp_lo"),
        _to_ts("exp_hi"),
        pl.col("qty_first").cast(pl.Int32),
    )


def _hist(series: pl.Series, names: dict[int, str] | None = None) -> dict[str, int]:
    counts = series.value_counts(sort=False)
    col = counts.columns[0]
    out: dict[str, int] = {}
    for key, n in counts.sort(col).iter_rows():
        out[names[key] if names else str(key)] = int(n)
    return out


def transition(
    state: pl.DataFrame | None,
    snapshot: pl.DataFrame,
    prev_ts: datetime | None,
    ts: datetime,
    *,
    commodity: bool,
    params: LifecycleParams = DEFAULT_PARAMS,
) -> Transition:
    """One step of spec 04 section 4.

    `snapshot` needs `auction_id, sku_id, unit_price, qty, time_left` (normalized rows
    with their sku). `state` None (first snapshot of the stream, or state lost) rebuilds
    the state as censored and gives no flows. A gap over `max_gap_min` gives no flows
    either: survivors keep their rows and bounds, new auctions are censored.
    """
    t_us = _us(ts)
    snap = snapshot.select(
        pl.col("auction_id").cast(pl.Int64),
        pl.col("sku_id").cast(pl.Int32),
        pl.col("unit_price").cast(pl.Int64),
        pl.col("qty").cast(pl.Int32),
        pl.col("time_left").cast(pl.UInt8),
    )
    if snap["auction_id"].n_unique() != snap.height:
        # FACTS.md: ids are unique within a snapshot. A repeated id would double its
        # state rows at every transition; the normalizer refuses such a snapshot.
        raise ValueError("an auction id appears more than once in the snapshot")
    diag: dict[str, Any] = {"n_auctions": snap.height}
    if state is None or prev_ts is None:
        rows = _new_rows(snap, t_us, None, params)
        diag.update(mode="first", n_new=0, n_censored_new=snap.height)
        return Transition(_state_frame(rows), None, diag)

    gap_min = _minutes(prev_ts, ts)
    prev_us = _us(prev_ts)
    with_flows = gap_min <= params.max_gap_min
    diag.update(mode="flows" if with_flows else "gap", gap_minutes=gap_min)

    p = state.select(
        "auction_id",
        "sku_id",
        "unit_price",
        pl.col("sku_id").alias("sku_p"),
        pl.col("unit_price").alias("price_p"),
        pl.col("qty").cast(pl.Int64).alias("qty_p"),  # Int64: the per-sku sums must not wrap
        _epoch("first_seen_ts").alias("first_seen_ts"),
        "censored",
        _epoch("exp_lo").alias("exp_lo"),
        _epoch("exp_hi").alias("exp_hi"),
        "qty_first",
    )

    # -- survivors: tighten bounds, partial fills ------------------------------------
    lo, hi = _bucket(params)
    surv = (
        snap.join(p.drop("sku_id", "unit_price"), on="auction_id", how="inner")
        .with_columns(b_lo=lo * _US_PER_MIN + t_us, b_hi=hi * _US_PER_MIN + t_us)
        .with_columns(
            n_lo=pl.max_horizontal("exp_lo", "b_lo"), n_hi=pl.min_horizontal("exp_hi", "b_hi")
        )
        .with_columns(reset=pl.col("n_lo") > pl.col("n_hi"))
        .with_columns(
            lo_us=pl.when("reset").then("b_lo").otherwise("n_lo"),
            hi_us=pl.when("reset").then("b_hi").otherwise("n_hi"),
            filled=pl.max_horizontal(pl.col("qty_p") - pl.col("qty"), 0),
            increased=pl.col("qty") > pl.col("qty_p"),
            price_changed=pl.col("unit_price").ne_missing(pl.col("price_p")),
            sku_changed=pl.col("sku_id") != pl.col("sku_p"),
        )
    )
    new = snap.join(p.select("auction_id"), on="auction_id", how="anti")
    new_rows = _new_rows(new, t_us, prev_us if with_flows else None, params)
    state_out = _state_frame(
        pl.concat(
            [
                surv.select(*STATE_SCHEMA.keys() - {"exp_lo", "exp_hi"}, "lo_us", "hi_us"),
                new_rows.select(*STATE_SCHEMA.keys() - {"exp_lo", "exp_hi"}, "lo_us", "hi_us"),
            ],
            how="diagonal_relaxed",
        )
    ).sort("auction_id")

    diag.update(
        n_survivors=surv.height,
        n_new=new.height,
        n_censored_new=0 if with_flows else new.height,
        qty_increase=int(surv["increased"].sum()),
        bounds_reset=int(surv["reset"].sum()),
        # FACTS.md: an auction keeps its item and price for life. A survivor that
        # differs is taken at its new values and counted here.
        price_changed=int(surv["price_changed"].sum()),
        sku_changed=int(surv["sku_changed"].sum()),
        no_feasible_duration=int(new_rows["anomaly"].sum()) if with_flows else 0,
    )
    if with_flows and gap_min <= params.d1_gap_min:
        diag["d1_eligible"] = new.height
        diag["d1_anomalies"] = int(new_rows["anomaly"].sum())
        diag["d1_first_time_left"] = _hist(new["time_left"], _TL_NAMES)
    if not with_flows:
        return Transition(state_out, None, diag)

    # -- vanished: classify -----------------------------------------------------------
    s_min = (
        surv.filter(pl.col("unit_price").is_not_null())
        .group_by("sku_id")
        .agg(s_min=pl.col("unit_price").min())
    )
    # Rule c, second half (commodities): at equal price the most recently posted listing
    # sells first (FACTS.md, in-game check C4), so a listing cannot have been bought
    # while one first seen later still has units at its price.
    s_newest = (
        surv.filter(pl.col("unit_price").is_not_null())
        .group_by("sku_id", "unit_price")
        .agg(s_newest=pl.col("first_seen_ts").max())
    )
    mkt = market_prices(
        p.filter(pl.col("unit_price").is_not_null()).select(
            "sku_id", "unit_price", pl.col("qty_p").alias("qty")
        ),
        ["sku_id"],
    )
    # Rule d: the only priced listing of a sku guards itself against rule b (the market
    # price of the book is its own price). When it is gone and a new listing of the sku
    # stands at or below its price in this snapshot, the seller re-posted it.
    n_priced = (
        p.filter(pl.col("unit_price").is_not_null()).group_by("sku_id").agg(n_priced=pl.len())
    )
    new_min = (
        new.filter(pl.col("unit_price").is_not_null())
        .group_by("sku_id")
        .agg(new_min=pl.col("unit_price").min())
    )
    tol_bp = params.commodity_tol_bp if commodity else params.item_tol_bp
    eps_us = params.eps_min * _US_PER_MIN
    gone = (
        p.join(snap.select("auction_id"), on="auction_id", how="anti")
        .join(s_min, on="sku_id", how="left")
        .join(s_newest, on=["sku_id", "unit_price"], how="left")
        .join(mkt, on="sku_id", how="left")
        .join(n_priced, on="sku_id", how="left")
        .join(new_min, on="sku_id", how="left")
        .with_columns(
            reposted=(
                (pl.col("n_priced") == 1) & (pl.col("new_min") <= pl.col("unit_price"))
            ).fill_null(False)
        )
        .with_columns(
            # It was posted after the snapshot `exp_lo` is counted from, so it ends
            # after `exp_lo`: gone at a snapshot taken at `exp_lo` it cannot have run
            # out. EPS absorbs the jitter of snapshot times on the side of "not expired".
            expirable=pl.col("exp_lo") <= t_us - eps_us,
            plausible=(
                pl.col("unit_price").is_not_null()
                & pl.col("mkt_price").is_not_null()
                & (pl.col("unit_price") * _BP <= pl.col("mkt_price") * params.price_guard_bp)
                & (
                    pl.col("s_min").is_null()
                    | (pl.col("unit_price") * _BP <= pl.col("s_min") * (_BP + tol_bp))
                )
                & (
                    pl.lit(not commodity)
                    | pl.col("s_newest").is_null()
                    | (pl.col("s_newest") <= pl.col("first_seen_ts"))
                )
            ).fill_null(False),
        )
        # Counted for the diagnostics: lone listings that rules a to c alone would have
        # taken as a plausible sale.
        .with_columns(reposted=pl.col("reposted") & pl.col("plausible"))
        .with_columns(plausible=pl.col("plausible") & ~pl.col("reposted"))
        .with_columns(
            cls=pl.when(~pl.col("expirable") & pl.col("plausible"))
            .then(pl.lit("sold_likely"))
            .when(~pl.col("expirable"))
            .then(pl.lit("cancelled"))
            .when(pl.col("plausible"))
            .then(pl.lit("ambiguous"))
            .otherwise(pl.lit("expired"))
        )
    )

    def qty_if(cls: str) -> pl.Expr:
        return pl.when(pl.col("cls") == cls).then(pl.col("qty_p")).otherwise(0)

    gone_flows = gone.group_by("sku_id").agg(
        likely_qty=qty_if("sold_likely").sum(),
        likely_value=(qty_if("sold_likely") * pl.col("unit_price")).sum(),
        ambiguous_qty=qty_if("ambiguous").sum(),
        cancelled_qty=qty_if("cancelled").sum(),
        expired_qty=qty_if("expired").sum(),
    )
    fill_flows = surv.group_by("sku_id").agg(
        sold_certain_qty=pl.col("filled").sum(),
        certain_value=(pl.col("filled") * pl.col("unit_price")).sum(),
    )
    new_flows = new.group_by("sku_id").agg(new_qty=pl.col("qty").cast(pl.Int64).sum())
    skus = pl.concat([p.select("sku_id"), snap.select("sku_id")]).unique()
    flows = (
        skus.join(gone_flows, on="sku_id", how="left")
        .join(fill_flows, on="sku_id", how="left")
        .join(new_flows, on="sku_id", how="left")
        .fill_null(0)
        .select(
            "sku_id",
            sold_qty=(pl.col("sold_certain_qty") + pl.col("likely_qty")).cast(pl.Int64),
            sold_value=(pl.col("certain_value") + pl.col("likely_value")).cast(pl.Int64),
            sold_certain_qty=pl.col("sold_certain_qty").cast(pl.Int64),
            ambiguous_qty=pl.col("ambiguous_qty").cast(pl.Int64),
            cancelled_qty=pl.col("cancelled_qty").cast(pl.Int64),
            expired_qty=pl.col("expired_qty").cast(pl.Int64),
            new_qty=pl.col("new_qty").cast(pl.Int64),
            gap_minutes=pl.lit(gap_min, dtype=pl.Int64),
        )
        .sort("sku_id")
    )

    # -- diagnostics ------------------------------------------------------------------
    # D2: partial fills while a strictly cheaper survivor of the sku kept its quantity.
    untouched_min = (
        surv.filter((pl.col("filled") == 0) & pl.col("unit_price").is_not_null())
        .group_by("sku_id")
        .agg(u_min=pl.col("unit_price").min())
    )
    fills = surv.filter(pl.col("filled") > 0).join(untouched_min, on="sku_id", how="left")
    d2_violations = int((fills["u_min"] < fills["unit_price"]).fill_null(False).sum())
    # The same for C4: fills that had another survivor at their price, and those where a
    # more recently posted one kept its full quantity.
    same_price = surv.group_by("sku_id", "unit_price").agg(
        n_same=pl.len(),
        newest_untouched=pl.col("first_seen_ts").filter(pl.col("filled") == 0).max(),
    )
    same_fills = fills.join(same_price, on=["sku_id", "unit_price"], how="left").filter(
        pl.col("n_same") > 1
    )
    newest_violations = (same_fills["newest_untouched"] > same_fills["first_seen_ts"]).fill_null(
        False
    )
    expired_life = gone.filter((pl.col("cls") == "expired") & ~pl.col("censored")).select(
        hours=(pl.lit(prev_us) - pl.col("first_seen_ts")) // (60 * _US_PER_MIN)
    )
    classes = {c: int((gone["cls"] == c).sum()) for c in CLASSES}
    class_qty = {c: int(gone.filter(pl.col("cls") == c)["qty_p"].sum()) for c in CLASSES}
    diag.update(
        n_vanished=gone.height,
        classes=classes,
        class_qty=class_qty,
        partial_fills=fills.height,
        partial_fill_qty=int(fills["filled"].sum()),
        d2_violations=d2_violations,
        same_price_fills=same_fills.height if commodity else 0,
        newest_first_violations=int(newest_violations.sum()) if commodity else 0,
        lone_reposts=int(gone["reposted"].sum()),
        expired_lifetime_hours=_hist(expired_life["hours"]),
    )
    return Transition(state_out, flows, diag)
