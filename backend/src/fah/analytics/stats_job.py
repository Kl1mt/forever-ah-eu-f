"""The statistics job (spec 06 section 6): loads a house's frames once, calls the pure
functions of `stats`, `seasonality` and `forecast` on one part of its skus after the
other (`part_of`) and writes `sku_stats`, `seasonal_profile`, `seasonal_summary` and the
residual cache.

`as_of` is the newest processed snapshot of the house; nothing after it is read.

Loads, to keep the hourly run small:

- `sku_day` of the last 38 days for the skus of the newest snapshots;
- `sku_hour` of the last 8 days for the skus that can have a volatility or a fair value
  (a covered day in the last six: with today it can hold the 48 points `vol` needs; a
  fair value needs two, so that today can make the third), of the last 26 hours (and
  the current realm day) for the others;
- for the daily seasonality run and the full residual recompute, 68 days of `sku_hour`
  in chunks of skus.

Residual cache: `PARTS` Parquet files per house, `<data>/state/forecast/<house>/<part>.parquet`
(schema `forecast.RESIDUAL_SCHEMA`), each rewritten atomically by each run. Memory: a large
house's table has up to 67 million rows, more than the worker's container holds. Only one
part of it is loaded at a time, and for the pooled quantiles one column of one horizon.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta
from datetime import time as clock_time
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import psycopg
from psycopg.types.json import Jsonb

from fah.analytics import forecast as fc
from fah.analytics import seasonality as seas
from fah.analytics import stats
from fah.analytics.series import (
    REALM_TZ,
    HourGrid,
    build_grid,
    day_start,
    realm_day,
    slot_time,
    to_utc,
)
from fah.db.jobs import job

log = logging.getLogger(__name__)

# Parts of a house's skus. A changed value needs the files of the residual cache dealt out
# anew: `part_of` says which file holds a sku.
PARTS = 32
PART_BLOCK = 100  # neighbouring ids share a part: their rows lie together in `sku_hour`
COPY_PIECE = 8 * 1024 * 1024  # bytes of COPY text parsed at a time
CHUNK = 100  # skus per chunk in the daily runs (memory: about 100 x 720 x 168 floats)
HOURLY_DAYS = 8
DAY_ROWS = 38
SEAS_SLOTS = (30 + 8) * 24
FULL_SLOTS = (fc.KEEP_DAYS + 30 + 10) * 24
SEAS_HOUR = 5  # realm time of the daily run
FULL_ALL_WEEKDAY = 0  # Monday: residuals of every sku; other days tiers A and B
CANDIDATE_PAST_DAYS = 1  # 2 until P15 (finding E-8): `vol` of yesterday and today was lost

# A stored price of 0 or less is no price (P15, findings A-13 and E-6): it is read as
# NULL, which every statistic already leaves out. Its logarithm, -inf, gave z = -inf,
# -inf residuals and a NaN quantile that failed the house's whole run.
_PRICE = "CASE WHEN {0} > 0 THEN {0} END"

HOURS_SCHEMA = {"sku_id": pl.Int32, "us": pl.Int64, "mkt_price": pl.Int64}
DAYS_SCHEMA = {"sku_id": pl.Int64, "day": pl.Date, "median_mkt": pl.Int64, "n_snapshots": pl.Int64}

STAT_COLUMNS = (
    "fv",
    "fv_cons",
    "vol",
    "z",
    "slope_7d",
    "slope_14d",
    "sold_per_day",
    "gold_per_day",
    "sell_through",
    "days_of_supply",
    "avg_sale_price",
    "days_seen",
    "tier",
    "seas_amp",
    "seas_buy_how",
    "seas_sell_how",
    "seas_consistency",
    "seas_kind",
)


def read_frame(
    conn: psycopg.Connection, sql: str, params: tuple[Any, ...], schema: dict[str, Any]
) -> pl.DataFrame:
    """Run `sql` through COPY (much faster than fetching tuples) into a frame. The text is
    parsed in pieces, because it is larger than the frame. A text column must not hold a
    line break."""
    pl_schema = pl.Schema(schema)
    frames = []

    def parse(text: bytes | bytearray) -> None:
        frames.append(pl.read_csv(bytes(text), has_header=False, schema=pl_schema))

    buf = bytearray()
    with conn.cursor() as cur, cur.copy(f"COPY ({sql}) TO STDOUT (FORMAT csv)", params) as cp:
        for block in cp:
            buf += block
            if len(buf) >= COPY_PIECE:
                end = buf.rfind(b"\n") + 1
                parse(buf[:end])
                del buf[:end]
    if buf:
        parse(buf)
    return pl.concat(frames) if frames else pl.DataFrame(schema=schema)


def load_hours(
    conn: psycopg.Connection, house_id: int, skus: list[int], lo: datetime, hi: datetime
) -> pl.DataFrame:
    df = read_frame(
        conn,
        f"SELECT sku_id, (extract(epoch FROM ts) * 1000000)::bigint,"  # noqa: S608
        f" {_PRICE.format('mkt_price')}"
        " FROM sku_hour WHERE house_id = %s AND ts > %s AND ts <= %s AND sku_id = ANY(%s)",
        (house_id, lo, hi, skus),
        HOURS_SCHEMA,
    )
    return df.select("sku_id", pl.col("us").cast(pl.Datetime("us", "UTC")).alias("ts"), "mkt_price")


def load_days(
    conn: psycopg.Connection, house_id: int, skus: list[int] | None, first: Any, last: Any
) -> pl.DataFrame:
    q = (
        f"SELECT sku_id, day, {_PRICE.format('median_mkt')}, n_snapshots"  # noqa: S608
        " FROM sku_day"
        " WHERE house_id = %s AND day >= %s AND day <= %s"
    )
    params: tuple[Any, ...] = (house_id, first, last)
    if skus is not None:
        q += " AND sku_id = ANY(%s)"
        params += (skus,)
    return read_frame(conn, q, params, DAYS_SCHEMA)


def _arr(df: pl.DataFrame, col: str, ids: np.ndarray) -> np.ndarray:
    """`col` of `df` (keyed by sku_id) aligned to `ids`, NaN where missing."""
    a = pl.DataFrame({"sku_id": ids.astype(np.int64)}).join(
        df.select("sku_id", col), on="sku_id", how="left", maintain_order="left"
    )
    return a[col].cast(pl.Float64).fill_null(np.nan).to_numpy()


def profile_matrix(profile: pl.DataFrame, ids: np.ndarray) -> np.ndarray:
    eff = np.full((len(ids), 168), np.nan)
    if profile.height:
        pos = pl.DataFrame({"sku_id": ids.astype(np.int64), "_row": np.arange(len(ids))})
        p = profile.join(pos, on="sku_id")
        eff[p["_row"].to_numpy(), p["how"].to_numpy()] = p["effect"].to_numpy()
    return eff


# ---------------------------------------------------------------- what the runs have done


def _marks(conn: psycopg.Connection, house_id: int) -> dict[str, Any]:
    """What the house's runs have finished: the `setting` row `stats_job:<house>`."""
    row = conn.execute(
        "SELECT value FROM setting WHERE key = %s", (f"stats_job:{house_id}",)
    ).fetchone()
    return dict(row[0]) if row else {}


def _mark(conn: psycopg.Connection, house_id: int, **done: Any) -> None:
    conn.execute(
        "INSERT INTO setting (key, value, updated_at) VALUES (%s, %s, now())"
        " ON CONFLICT (key) DO UPDATE SET value = setting.value || EXCLUDED.value,"
        " updated_at = now()",
        (f"stats_job:{house_id}", Jsonb(done)),
    )


def newest_snapshots(conn: psycopg.Connection, house_id: int) -> list[tuple[str, int, datetime]]:
    """`kind, snapshot_id, ts` of the newest processed snapshot of each stream."""
    return conn.execute(
        "SELECT DISTINCT ON (kind) kind, snapshot_id, ts FROM snapshot"
        " WHERE house_id = %s AND processed_at IS NOT NULL ORDER BY kind, ts DESC",
        (house_id,),
    ).fetchall()


# ---------------------------------------------------------------- seasonality (daily)


def daily_due(conn: psycopg.Connection, house_id: int, as_of: datetime, what: str) -> bool:
    """Once a realm day, at the first run from 05:00 realm time on: true until a run of
    the day has finished `what` ('seasonal' or 'full') and marked it with its `as_of`.
    The mark, not the rows written: a house's first seasonal runs write none (P15)."""
    # 05:00 on the realm's clock, not 5 hours after its midnight: on the two days a year
    # the clock changes those are 06:00 and 04:00 (P15, finding E-7).
    run_at = datetime.combine(realm_day(as_of), clock_time(SEAS_HOUR), REALM_TZ)
    if as_of < run_at:
        return False
    last = _marks(conn, house_id).get(what)
    return last is None or datetime.fromisoformat(last) < run_at


def _chunk_profiles(
    conn: psycopg.Connection,
    house_id: int,
    ids: np.ndarray,
    as_of: datetime,
    cut: float,
    hours: pl.DataFrame | None = None,
    days: pl.DataFrame | None = None,
) -> seas.Seasonality:
    if hours is None:
        hours = load_hours(conn, house_id, ids.tolist(), as_of - timedelta(hours=SEAS_SLOTS), as_of)
    if days is None:
        cur = realm_day(as_of)
        days = load_days(conn, house_id, ids.tolist(), cur - timedelta(days=31), cur)
    grid = build_grid(hours, ids, as_of, SEAS_SLOTS)
    daily = stats.daily_medians(hours, days, as_of)
    covered, n_days = seas.covered_mask(grid, daily)
    return seas.seasonality(grid, covered, n_days, cut)


def run_seasonality(
    conn: psycopg.Connection, house_id: int, as_of: datetime, cut: float
) -> dict[str, Any]:
    """Profiles for every sku of the house with at least 10 covered days in the last
    30 (counting today), replacing the house's stored profiles."""
    cur = realm_day(as_of)
    cand = (
        load_days(conn, house_id, None, cur - timedelta(days=29), cur - timedelta(days=1))
        .filter(pl.col("n_snapshots") >= stats.COVERED_MIN)
        .group_by("sku_id")
        .len()
        .filter(pl.col("len") >= seas.MIN_DAILY_DAYS - 1)["sku_id"]
        .sort()
        .to_numpy()
    )
    summaries, profiles = [], []
    for i in range(0, len(cand), CHUNK):
        p = _chunk_profiles(conn, house_id, cand[i : i + CHUNK], as_of, cut)
        summaries.append(p.summary())
        profiles.append(p.profile())
    summary = pl.concat(summaries) if summaries else pl.DataFrame()
    profile = pl.concat(profiles) if profiles else pl.DataFrame()
    with conn.transaction(), conn.cursor() as c:
        c.execute("DELETE FROM seasonal_profile WHERE house_id = %s", (house_id,))
        c.execute("DELETE FROM seasonal_summary WHERE house_id = %s", (house_id,))
        if profile.height:
            with c.copy(
                "COPY seasonal_profile (house_id, sku_id, how, effect, n) FROM STDIN"
            ) as cp:
                for row in profile.iter_rows():
                    cp.write_row((house_id, *row))
        if summary.height:
            with c.copy(
                "COPY seasonal_summary (house_id, sku_id, computed_at, as_of, seas_kind,"
                " seas_amp, seas_buy_how, seas_sell_how, seas_consistency) FROM STDIN"
            ) as cp:
                now = datetime.now(as_of.tzinfo)
                for r in summary.iter_rows():
                    cp.write_row((house_id, r[0], now, as_of, *r[1:]))
    kinds = summary["seas_kind"].to_list() if summary.height else []
    return {
        "examined": len(cand),
        "weekly": kinds.count("weekly"),
        "daily": kinds.count("daily"),
    }


# ---------------------------------------------------------------- residual cache


def part_of(sku: Any) -> Any:
    """The part of a sku id, an array of them or a polars expression."""
    return sku // PART_BLOCK % PARTS


def part_path(state_dir: Path, house_id: int, part: int) -> Path:
    return state_dir / "forecast" / str(house_id) / f"{part:02d}.parquet"


def load_part(state_dir: Path, house_id: int, part: int) -> pl.DataFrame:
    p = part_path(state_dir, house_id, part)
    if not p.exists():
        return pl.DataFrame(schema=fc.RESIDUAL_SCHEMA)
    return pl.read_parquet(p).cast(pl.Schema(fc.RESIDUAL_SCHEMA))


def save_part(state_dir: Path, house_id: int, part: int, rows: pl.DataFrame) -> None:
    p = part_path(state_dir, house_id, part)
    if not rows.height and not p.exists():
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    # horizon by horizon, so that `cache_rows` can skip the row groups of the others
    pl.concat([rows.filter(pl.col("h") == h) for h in fc.HORIZONS]).write_parquet(
        tmp, compression="zstd"
    )
    tmp.replace(p)


def load_cache(state_dir: Path, house_id: int) -> pl.DataFrame:
    """The whole table in one frame. For small houses and tests: the runs never do this."""
    take_over_cache(state_dir, house_id)
    return pl.concat([load_part(state_dir, house_id, k) for k in range(PARTS)])


def cache_rows(state_dir: Path, house_id: int) -> fc.Rows:
    """The residual cache as `forecast.Rows`: one part after the other, read when it is due."""

    def rows(h: int, cols: Sequence[str]) -> Iterator[pl.DataFrame]:
        for k in range(PARTS):
            p = part_path(state_dir, house_id, k)
            if p.exists():
                yield pl.scan_parquet(p).filter(pl.col("h") == h).select(cols).collect()

    return rows


def take_over_cache(state_dir: Path, house_id: int) -> None:
    """Deal the single file `<house>.parquet` (until 2026-12-27) out to the parts. It is
    removed when every part is written; a run killed before that starts over from it."""
    old = state_dir / "forecast" / f"{house_id}.parquet"
    old.with_suffix(".tmp").unlink(missing_ok=True)  # left by a run killed while it wrote
    if not old.exists():
        return
    for k in range(PARTS):
        rows = pl.scan_parquet(old).filter(part_of(pl.col("sku_id")) == k).collect()
        save_part(state_dir, house_id, k, rows.cast(pl.Schema(fc.RESIDUAL_SCHEMA)))
    old.unlink()
    log.info("house %s: residual cache dealt out to %s files", house_id, PARTS)


def full_residuals(
    conn: psycopg.Connection,
    house_id: int,
    ids: np.ndarray,
    as_of: datetime,
    cut: float,
    beat: Callable[[], None] | None = None,
) -> pl.DataFrame:
    """Walk-forward residuals of the last 28 days for `ids`, recomputed from history.
    The issue slots are cut into four 7-day segments; each uses the seasonal profile
    computed as of its first slot (the daily run refreshes it daily, the recompute
    weekly, to keep the cost down; neither reads data after the issue slot).
    `beat` is called before each chunk: the Monday recompute of a house takes minutes,
    and the worker's health check needs a sign of life more often than that."""
    frames = []
    cur = realm_day(as_of)
    for i in range(0, len(ids), CHUNK):
        if beat is not None:
            beat()
        chunk = ids[i : i + CHUNK]
        hours = load_hours(
            conn, house_id, chunk.tolist(), as_of - timedelta(hours=FULL_SLOTS), as_of
        )
        days = load_days(
            conn, house_id, chunk.tolist(), cur - timedelta(days=FULL_SLOTS // 24), cur
        )
        grid = build_grid(hours, chunk, as_of, FULL_SLOTS)
        t_n = grid.mkt.shape[1]
        segments = []
        for k in range(4):
            start = t_n - (4 - k) * 168
            seg_as_of = slot_time(grid.first_slot + start) + timedelta(minutes=59)
            prof = _chunk_profiles(conn, house_id, chunk, seg_as_of, cut, hours, days)
            segments.append(fc.Segment(start, start + 168, prof.effect))
        frames.append(fc.walk_forward(grid, segments))
    return pl.concat(frames) if frames else pl.DataFrame(schema=fc.RESIDUAL_SCHEMA)


# ---------------------------------------------------------------- the hourly run


def _quality(conn: psycopg.Connection, house_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT result FROM diagnostic WHERE name = 'forecast_quality' AND house_id = %s"
        " ORDER BY run_at DESC LIMIT 1",
        (house_id,),
    ).fetchone()
    return dict(row[0]) if row else {}


def _forecast_json(
    yhat: np.ndarray,
    y_now: np.ndarray,
    ids: np.ndarray,
    tiers: np.ndarray,
    q_model: pl.DataFrame,
    q_naive: pl.DataFrame,
    quality: dict[str, Any],
    level: np.ndarray | None = None,
) -> tuple[list[dict[str, Any] | None], list[dict[str, bool]]]:
    qn = [f"q{q}" for q in fc.QUANTILES]
    lookup: dict[tuple[str, int, int], dict[str, float]] = {}
    for name, frame in (("m", q_model), ("n", q_naive)):
        for r in frame.filter(pl.col("source").is_not_null()).iter_rows(named=True):
            lookup[(name, r["sku_id"], r["h"])] = {k: r[k] for k in qn}
    tq = quality.get("tiers", {})
    out: list[dict[str, Any] | None] = []
    skill: list[dict[str, bool]] = []
    for i, sku in enumerate(ids):
        t = str(tiers[i])
        th = tq.get(t, {})
        skill.append({str(h): bool(th.get(str(h), {}).get("skill", False)) for h in fc.HORIZONS})
        doc: dict[str, Any] = {}
        naive: dict[str, Any] = {}
        for hi, h in enumerate(fc.HORIZONS):
            qm = lookup.get(("m", int(sku), h))
            if qm is not None and not math.isnan(yhat[i, hi]):
                factor = float(th.get(str(h), {}).get("factor", 1.0))
                doc[str(h)] = fc.band(float(yhat[i, hi]), qm, factor)
            qv = lookup.get(("n", int(sku), h))
            if qv is not None and not math.isnan(y_now[i]):
                naive[str(h)] = fc.band(float(y_now[i]), qv)
        if naive:
            doc["naive"] = naive
        if doc and level is not None and not math.isnan(level[i]):
            doc["level"] = float(level[i])
        out.append(doc or None)
    return out, skill


TIER_CODE = {"A": 0, "B": 1, "C": 2, "D": 3}


def pool_groups(conn: psycopg.Connection, ids: np.ndarray, tiers: np.ndarray) -> pl.DataFrame:
    """`sku_id, grp`: the pooling group (house, tier and item class) as one integer; the
    house is implied (one cache per house)."""
    cls = read_frame(
        conn,
        "SELECT s.sku_id, coalesce(i.class_id, -1) FROM sku s JOIN item i USING (item_id)"
        " WHERE s.sku_id = ANY(%s)",
        (ids.tolist(),),
        {"sku_id": pl.Int64, "class_id": pl.Int64},
    )
    return (
        pl.DataFrame({"sku_id": ids.astype(np.int64), "tier": [TIER_CODE[str(t)] for t in tiers]})
        .join(cls, on="sku_id", how="left")
        .select(
            "sku_id",
            (pl.col("tier") * 100_000 + pl.col("class_id").fill_null(-1) + 1)
            .cast(pl.Int32)
            .alias("grp"),
        )
    )


def run_quality(conn: psycopg.Connection, house_id: int, state_dir: Path) -> dict[str, Any]:
    """Skill and calibration of the house's forecasts into `diagnostic`
    ('forecast_quality'); tiers as in the current `sku_stats`."""
    from fah.analytics import quality
    from fah.analytics.series import slot_of
    from fah.db.jobs import record_diagnostic

    st = read_frame(
        conn,
        "SELECT sku_id, tier, as_of FROM sku_stats WHERE house_id = %s",
        (house_id,),
        {"sku_id": pl.Int64, "tier": pl.Utf8, "as_of": pl.Utf8},
    )
    if not st.height:
        return {"skipped": "no sku_stats"}
    row = conn.execute(
        "SELECT max(as_of) FROM sku_stats WHERE house_id = %s", (house_id,)
    ).fetchone()
    assert row is not None
    ids = st["sku_id"].to_numpy()
    groups = pool_groups(conn, ids, st["tier"].to_numpy())
    take_over_cache(state_dir, house_id)
    result = quality.evaluate(
        cache_rows(state_dir, house_id), groups, st.select("sku_id", "tier"), slot_of(row[0])
    )
    record_diagnostic(
        conn, "forecast_quality", result, house_id=house_id, ok=quality.acceptable(result)
    )
    return result


def quality_due(conn: psycopg.Connection, house_id: int) -> bool:
    row = conn.execute(
        "SELECT max(run_at) FROM diagnostic WHERE name = 'forecast_quality' AND house_id = %s",
        (house_id,),
    ).fetchone()
    last = row[0] if row else None
    return last is None or (datetime.now(last.tzinfo) - last) >= timedelta(days=7)


def run_house(
    conn: psycopg.Connection,
    house_id: int,
    state_dir: Path,
    *,
    seasonal: bool | None = None,
    full: str | None = None,
    thresholds: stats.TierThresholds | None = None,
    beat: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """One statistics run for a house. `seasonal` and `full` ('ab', 'all' or 'none')
    default to the schedule: seasonality and the A/B residual recompute at the first run
    from 05:00 realm time, the full recompute of every sku on Mondays. Each of the two
    is marked when it has finished, so a run that fails between them repeats only what
    is missing."""
    t0 = time.monotonic()
    timing: dict[str, float] = {}

    def lap(name: str, since: list[float] = [t0]) -> None:  # noqa: B006
        now = time.monotonic()
        timing[name] = round(timing.get(name, 0.0) + now - since[0], 2)
        since[0] = now

    row = conn.execute("SELECT cut_bps FROM house WHERE house_id = %s", (house_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown house {house_id}")
    cut = row[0] / 10000
    streams = newest_snapshots(conn, house_id)
    if not streams:
        return {"skipped": "no snapshot"}
    # PostgreSQL returns timestamptz in the session's zone (the Docker image: 'Etc/UTC'),
    # which polars will not compare with the 'UTC' columns: work in UTC.
    as_of: datetime = to_utc(max(s[2] for s in streams))
    latest = (
        pl.concat(
            [
                read_frame(
                    conn,
                    "SELECT sku_id, qty, mkt_price FROM sku_hour"
                    " WHERE house_id = %s AND ts = %s AND snapshot_id = %s",
                    (house_id, ts, sid),
                    {"sku_id": pl.Int64, "qty": pl.Int64, "mkt_price": pl.Int64},
                )
                for _kind, sid, ts in streams
            ]
        )
        .unique("sku_id")
        .sort("sku_id")
    )
    ids = latest["sku_id"].to_numpy()
    cur = realm_day(as_of)
    days = load_days(conn, house_id, ids.tolist(), cur - timedelta(days=DAY_ROWS), cur)
    cand = (
        days.filter(
            (pl.col("day") > cur - timedelta(days=stats.FV_DAYS))
            & (pl.col("day") < cur)
            & (pl.col("n_snapshots") >= stats.COVERED_MIN)
        )
        .group_by("sku_id")
        .len()
        .filter(pl.col("len") >= CANDIDATE_PAST_DAYS)["sku_id"]
        .to_list()
    )
    others = sorted(set(ids.tolist()) - set(cand))
    short_lo = min(day_start(cur), as_of - timedelta(hours=26))
    hours = pl.concat(
        [
            load_hours(conn, house_id, cand, as_of - timedelta(days=HOURLY_DAYS), as_of),
            load_hours(conn, house_id, others, short_lo, as_of),
        ]
    )
    lap("load")

    rates = read_frame(
        conn,
        "SELECT sku_id, covered_hours, sold_per_day, gold_per_day, avg_sale_price,"
        " sell_through FROM sales_rates(%s, %s, 7) WHERE sku_id = ANY(%s)",
        (house_id, as_of, ids.tolist()),
        {
            "sku_id": pl.Int64,
            "covered_hours": pl.Float64,
            "sold_per_day": pl.Float64,
            "gold_per_day": pl.Float64,
            "avg_sale_price": pl.Int64,
            "sell_through": pl.Float64,
        },
    )
    liq = stats.liquidity(rates, latest.select("sku_id", "qty"), thresholds)
    lap("rates")

    detail: dict[str, Any] = {"as_of": as_of.isoformat(), "skus": len(ids)}
    if seasonal is None:
        seasonal = daily_due(conn, house_id, as_of, "seasonal")
    if seasonal:
        detail["seasonality"] = run_seasonality(conn, house_id, as_of, cut)
        _mark(conn, house_id, seasonal=as_of.isoformat())
        lap("seasonality")
    summary = read_frame(
        conn,
        "SELECT sku_id, seas_kind, seas_amp, seas_buy_how, seas_sell_how, seas_consistency"
        " FROM seasonal_summary WHERE house_id = %s AND sku_id = ANY(%s)",
        (house_id, ids.tolist()),
        {
            "sku_id": pl.Int64,
            "seas_kind": pl.Utf8,
            "seas_amp": pl.Float64,
            "seas_buy_how": pl.Int64,
            "seas_sell_how": pl.Int64,
            "seas_consistency": pl.Float64,
        },
    )
    tiers = liq.join(pl.DataFrame({"sku_id": ids}), on="sku_id", how="right")["tier"]
    tiers_np = tiers.fill_null("D").to_numpy()
    scheduled = "all" if realm_day(as_of).weekday() == FULL_ALL_WEEKDAY else "ab"
    if full is None:
        full = scheduled if daily_due(conn, house_id, as_of, "full") else "none"
    take_over_cache(state_dir, house_id)
    lap("load")

    # everything that needs only the sku's own history, one part of the skus at a time
    fvs, trends = [], []
    own: dict[str, list[pl.DataFrame]] = {"r": [], "rn": []}
    yhat = np.full((len(ids), len(fc.HORIZONS)), np.nan)
    y_now, level = np.full(len(ids), np.nan), np.full(len(ids), np.nan)
    recomputed = {"skus": 0, "rows": 0}
    n_rows = 0
    for part in range(PARTS):
        at = np.nonzero(part_of(ids) == part)[0]
        p_ids = ids[at]
        p_hours = hours.filter(part_of(pl.col("sku_id")) == part)
        daily = stats.daily_medians(p_hours, days.filter(part_of(pl.col("sku_id")) == part), as_of)
        fvs.append(stats.fair_value(p_hours, daily, as_of))
        tr = stats.trend(daily, as_of)
        trends.append(tr)
        lap("fair_value")

        profile = read_frame(
            conn,
            "SELECT sku_id, how, effect FROM seasonal_profile"
            " WHERE house_id = %s AND sku_id = ANY(%s)",
            (house_id, p_ids.tolist()),
            {"sku_id": pl.Int64, "how": pl.Int64, "effect": pl.Float64},
        )
        grid: HourGrid = build_grid(p_hours, p_ids, as_of, HOURLY_DAYS * 24)
        effect = profile_matrix(profile, p_ids)
        b = fc.damped_b(_arr(tr, "slope_14d", p_ids), _arr(tr, "slope_7d", p_ids))
        yhat[at] = fc.point_forecast(grid, effect, b)
        level[at] = fc.current_level(grid, effect)
        y_now[at] = grid.y[:, -1]
        cache = fc.resolve(load_part(state_dir, house_id, part), grid)
        lap("forecast")
        if full != "none":
            sel = p_ids if full == "all" else p_ids[np.isin(tiers_np[at], ["A", "B"])]
            fresh = full_residuals(conn, house_id, sel, as_of, cut, beat)
            cache = pl.concat([cache.filter(~pl.col("sku_id").is_in(sel.tolist())), fresh])
            recomputed["skus"] += len(sel)
            recomputed["rows"] += fresh.height
            del fresh
            lap("full_residuals")
        # the forecasts issued now replace any issued at this slot by the recompute
        cache = pl.concat(
            [cache.filter(pl.col("u") != grid.last_slot), fc.pending_rows(grid, yhat[at])]
        )
        save_part(state_dir, house_id, part, cache)
        n_rows += cache.height
        for col, frames in own.items():
            frames.append(fc.own_quantiles(cache, col))
        del cache
        lap("forecast")
    del hours, days
    if full != "none":
        detail["full_residuals"] = recomputed
    if full in ("all", scheduled):  # the day's recompute is done once its rows are saved
        _mark(conn, house_id, full=as_of.isoformat())
    fv, tr = pl.concat(fvs), pl.concat(trends)

    # the pooled quantiles need the residuals of all parts
    groups = pool_groups(conn, ids, tiers_np)
    q_model, q_naive = (
        fc.choose_quantiles(
            pl.concat(own[col]),
            fc.pooled_quantiles(cache_rows(state_dir, house_id), groups, col),
            groups,
        )
        for col in ("r", "rn")
    )
    quality = _quality(conn, house_id)
    fcast, skill = _forecast_json(yhat, y_now, ids, tiers_np, q_model, q_naive, quality, level)
    detail["forecasts"] = sum(1 for f in fcast if f and any(k not in ("naive", "level") for k in f))
    detail["cache_rows"] = n_rows
    lap("forecast")

    table = (
        latest.select("sku_id")
        .join(liq, on="sku_id", how="left")
        .join(fv, on="sku_id", how="left")
        .join(tr, on="sku_id", how="left")
        .join(summary, on="sku_id", how="left")
        .with_columns(pl.col("days_seen").fill_null(0), pl.col("tier").fill_null("D"))
        .sort("sku_id")
    )
    assert (table["sku_id"].to_numpy() == ids).all()
    write_stats(conn, house_id, as_of, table, fcast, skill)
    _mark(conn, house_id, snapshots=sorted(s[1] for s in streams))
    lap("write")
    timing["total"] = round(time.monotonic() - t0, 2)
    detail["seconds"] = timing
    detail["tiers"] = dict(table.group_by("tier").len().sort("tier").iter_rows())
    return detail


SUFFICIENCY = ("fv", "vol", "z", "slope_7d", "slope_14d", "sold_per_day")


def write_stats(
    conn: psycopg.Connection,
    house_id: int,
    as_of: datetime,
    table: pl.DataFrame,
    fcast: list[dict[str, Any] | None],
    skill: list[dict[str, bool]],
) -> None:
    now = datetime.now(as_of.tzinfo)
    cols = ", ".join(STAT_COLUMNS)
    rows = []
    for i, r in enumerate(table.iter_rows(named=True)):
        insufficient = [k for k in SUFFICIENCY if r[k] is None or r[k] != r[k]]
        if r["seas_kind"] is None:
            insufficient.append("seasonality")
        f = fcast[i]
        if not f or all(k == "naive" for k in f):
            insufficient.append("forecast")
        flags = {"insufficient": insufficient, "forecast_skill": skill[i]}
        vals = [
            None if isinstance(r[c], float) and math.isnan(r[c]) else r[c] for c in STAT_COLUMNS
        ]
        rows.append(
            (house_id, r["sku_id"], now, as_of, *vals, Jsonb(f) if f else None, Jsonb(flags))
        )
    ph = ", ".join(["%s"] * (len(STAT_COLUMNS) + 6))
    with conn.transaction(), conn.cursor() as c:
        c.execute("DELETE FROM sku_stats WHERE house_id = %s", (house_id,))
        c.executemany(
            f"INSERT INTO sku_stats (house_id, sku_id, computed_at, as_of, {cols},"  # noqa: S608
            f" forecast, flags) VALUES ({ph})",
            rows,
        )


def stats_due(conn: psycopg.Connection, house_id: int) -> bool:
    """A stream of the house has a processed snapshot the last run did not read. Told by
    the snapshots, not by their time: a house's two streams carry the same time, and the
    second may be processed a poll cycle after the first (P15)."""
    newest = sorted(s[1] for s in newest_snapshots(conn, house_id))
    return bool(newest) and newest != _marks(conn, house_id).get("snapshots")


def run_stats(
    conn: psycopg.Connection,
    houses: tuple[int, ...],
    state_dir: Path,
    *,
    force: bool = False,
    seasonal: bool | None = None,
    full: str | None = None,
    beat: Callable[[], None] | None = None,
) -> None:
    """The worker's hourly job: every house with a newer snapshot (or all with `force`).
    `beat` is the worker's heartbeat, written during the long residual recompute."""
    for h in houses:
        if not force and not stats_due(conn, h):
            continue
        with job(conn, "stats") as jr:
            jr.detail = {"house": h}
            jr.detail.update(run_house(conn, h, state_dir, seasonal=seasonal, full=full, beat=beat))
        if quality_due(conn, h):
            with job(conn, "model_quality") as jq:
                jq.detail = {"house": h, **run_quality(conn, h, state_dir)}
