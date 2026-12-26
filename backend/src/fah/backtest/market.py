"""The recorded market, one snapshot after the other, as the live jobs saw it (spec 11
sections 1 and 2): books from the normalized archive, sales from `sku_hour`, statistics
from the production functions.

Statistics are computed once per realm day, at the day's first snapshot: fair value,
volatility, trend, tier, sales rate and cycles. The two inputs that follow the market by
the hour, the price now (`z`) and the last 24 hours' level (`level`), are computed at
every snapshot, because the resale price rests on them (spec 07 section 2 step 1).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path

import numpy as np
import polars as pl
import psycopg

from fah.analytics import forecast as fc
from fah.analytics import seasonality as seas
from fah.analytics import stats as astats
from fah.analytics import stats_job
from fah.analytics.series import build_grid, realm_day, to_utc
from fah.backtest.decide import MarketStep
from fah.backtest.sim import Key, StepView
from fah.collector import archive
from fah.pipeline.metrics import book_levels
from fah.strategy import craft_job, generate
from fah.strategy import crafting as cr
from fah.strategy import strategies as st
from fah.strategy.generate import Cycle, HouseData, ItemInfo
from fah.strategy.planner import Book, House, SellStats
from fah.strategy.settings import StrategySettings

log = logging.getLogger(__name__)

# The streams of one hour are published within seconds of each other; the user acts on
# all of them. A stream's snapshot up to this much after the clock belongs to the step.
STEP_SLACK = timedelta(minutes=10)
KINDS = ("auctions", "commodities")
HISTORY_DAYS = stats_job.DAY_ROWS  # days of history the statistics can need
UNIVERSE_TIERS = ("A", "B")

HOURS_SCHEMA = {
    "sku_id": pl.Int32,
    "us": pl.Int64,
    "mkt_price": pl.Int64,
    "qty": pl.Int64,
    "sold": pl.Int32,
    "certain": pl.Int32,
}
RATES_SCHEMA = {
    "sku_id": pl.Int64,
    "covered_hours": pl.Float64,
    "sold_per_day": pl.Float64,
    "gold_per_day": pl.Float64,
    "avg_sale_price": pl.Int64,
    "sell_through": pl.Float64,
}


@dataclass
class DayStats:
    """A house's statistics as of one snapshot, without `z` and `level`."""

    as_of: datetime
    ids: np.ndarray
    stats: dict[int, SellStats]
    cycles: dict[int, Cycle]
    effects: dict[int, list[float]]
    effect: np.ndarray  # (S, 168), NaN rows without a profile
    vol: dict[int, float]  # unrounded, for `z`


@dataclass
class HouseHistory:
    house: House
    ids: np.ndarray
    hours: pl.DataFrame  # sku_id, ts, mkt_price, qty, sold, certain; sorted by ts
    days: pl.DataFrame  # as `stats_job.load_days`
    rates: dict[date, pl.DataFrame] = field(default_factory=dict)

    def between(self, lo: datetime, hi: datetime) -> pl.DataFrame:
        """The rows with `lo < ts <= hi`."""
        ts = self.hours["ts"]
        a = ts.search_sorted(lo, side="right")
        b = ts.search_sorted(hi, side="right")
        return self.hours.slice(a, b - a)


def load_rates(conn: psycopg.Connection, house_id: int, as_of: datetime) -> pl.DataFrame:
    return stats_job.read_frame(
        conn,
        "SELECT sku_id, covered_hours, sold_per_day, gold_per_day, avg_sale_price,"
        " sell_through FROM sales_rates(%s, %s, 7)",
        (house_id, as_of),
        RATES_SCHEMA,
    )


def num(v: float | None) -> float | None:
    """`v` as the planner reads it back from a REAL column of `sku_stats`."""
    return None if v is None or v != v else float(str(np.float32(v)))


def tiers(rates: pl.DataFrame) -> pl.DataFrame:
    return astats.liquidity(rates, rates.select("sku_id", pl.lit(0).alias("qty")))


def load_history(
    conn: psycopg.Connection, house: House, skus: list[int], lo: datetime, hi: datetime
) -> HouseHistory:
    first = lo - timedelta(days=HISTORY_DAYS)
    price = stats_job._PRICE.format("mkt_price")
    frames = []
    t = first
    while t < hi:  # a week at a time: the CSV text of the whole window would not fit
        end = min(t + timedelta(days=7), hi)
        frames.append(
            stats_job.read_frame(
                conn,
                f"SELECT sku_id, (extract(epoch FROM ts) * 1000000)::bigint, {price}, qty,"  # noqa: S608
                " sold_qty, sold_certain_qty FROM sku_hour WHERE house_id = %s AND ts > %s"
                " AND ts <= %s AND sku_id = ANY(%s) ORDER BY ts",
                (house.house_id, t, end, skus),
                HOURS_SCHEMA,
            )
        )
        t = end
    hours = (
        pl.concat(frames)
        .with_columns(pl.col("us").cast(pl.Datetime("us", "UTC")).alias("ts"))
        .drop("us")
        .set_sorted("ts")
    )
    days = stats_job.load_days(conn, house.house_id, skus, realm_day(first), realm_day(hi))
    return HouseHistory(house, np.array(sorted(skus), dtype=np.int64), hours, days)


def day_stats(conn: psycopg.Connection, h: HouseHistory, as_of: datetime) -> DayStats:
    """What the statistics job computes at `as_of` (`stats_job.run_house`), from frames
    that may hold later rows: every function called takes `as_of`."""
    as_of = to_utc(as_of)
    cut = h.house.cut_bps / 10000
    recent = h.between(as_of - timedelta(days=stats_job.HOURLY_DAYS), as_of)
    daily = astats.daily_medians(recent, h.days, as_of)
    fv = astats.fair_value(recent, daily, as_of)
    tr = astats.trend(daily, as_of)
    rates = h.rates.get(realm_day(as_of))
    if rates is None:
        rates = load_rates(conn, h.house.house_id, as_of)
    ids = pl.DataFrame({"sku_id": h.ids})
    liq = tiers(rates.filter(pl.col("sku_id").is_in(h.ids.tolist())))
    sales = (
        h.between(as_of - timedelta(days=generate.SALES_WINDOW_DAYS), as_of)
        .group_by(pl.col("sku_id").cast(pl.Int64))
        .agg(pl.col("sold").sum().alias("sold_7d"), pl.col("certain").sum().alias("certain_7d"))
    )
    table = (
        ids.join(liq, on="sku_id", how="left")
        .join(fv, on="sku_id", how="left")
        .join(tr, on="sku_id", how="left")
        .join(sales, on="sku_id", how="left")
        .sort("sku_id")
    )

    stats: dict[int, SellStats] = {}
    vol = {int(k): float(v) for k, v in table.select("sku_id", "vol").iter_rows() if v}
    for r in table.iter_rows(named=True):
        slope = num(r["slope_7d"])
        stats[int(r["sku_id"])] = SellStats(
            tier=r["tier"] or "D",
            fv=r["fv"],
            fv_cons=r["fv_cons"],
            vol=num(r["vol"]),
            slope_7d=slope,
            sold_per_day=num(r["sold_per_day"]),
            days_seen=r["days_seen"] or 0,
            regime=astats.regime(slope),
            sold_qty_7d=float(r["sold_7d"] or 0),
            sold_certain_qty_7d=float(r["certain_7d"] or 0),
        )

    effect = np.full((len(h.ids), 168), np.nan)
    cycles: dict[int, Cycle] = {}
    effects: dict[int, list[float]] = {}
    seen = daily.filter(pl.col("covered")).group_by("sku_id").len()
    cand = seen.filter(pl.col("len") >= seas.MIN_DAILY_DAYS)["sku_id"].sort().to_numpy()
    if len(cand):
        row_of = {int(s): i for i, s in enumerate(h.ids)}
        long = h.between(as_of - timedelta(hours=stats_job.SEAS_SLOTS), as_of)
        for i in range(0, len(cand), stats_job.CHUNK):
            chunk = cand[i : i + stats_job.CHUNK]
            mine = long.filter(pl.col("sku_id").is_in(chunk.tolist()))
            days = h.days.filter(pl.col("sku_id").is_in(chunk.tolist()))
            p = stats_job._chunk_profiles(
                conn, h.house.house_id, chunk, as_of, cut, mine.select(_HOUR_COLS), days
            )
            for k, s in enumerate(p.summary().iter_rows(named=True)):
                if s["seas_kind"] is None:
                    continue
                sku = int(s["sku_id"])
                effect[row_of[sku]] = p.effect[k]
                ok = seas.tradable(num(s["seas_amp"]), num(s["seas_consistency"]), cut)
                cycles[sku] = Cycle(s["seas_kind"], ok, s["seas_buy_how"], s["seas_sell_how"], None)
                if ok:
                    effects[sku] = [num(float(x)) or 0.0 for x in p.effect[k]]
    return DayStats(as_of, h.ids, stats, cycles, effects, effect, vol)


_HOUR_COLS = [pl.col("sku_id").cast(pl.Int64), "ts", "mkt_price", "qty"]


def hour_stats(
    h: HouseHistory, d: DayStats, as_of: datetime
) -> tuple[dict[int, SellStats], dict[int, Cycle]]:
    """The day's statistics with `z` and `level` as of this snapshot."""
    as_of = to_utc(as_of)
    recent = h.between(as_of - timedelta(hours=fc.LEVEL_HOURS + 1), as_of).select(_HOUR_COLS)
    grid = build_grid(recent, h.ids, as_of, fc.LEVEL_HOURS)
    level = fc.current_level(grid, d.effect)
    now = {
        int(s): int(p)
        for s, p in recent.filter(
            (pl.col("ts") > as_of - astats.NOW_MAX_AGE) & pl.col("mkt_price").is_not_null()
        )
        .select("sku_id", "mkt_price")
        .iter_rows()  # in time order: the newest price stays
    }
    stats: dict[int, SellStats] = {}
    cycles: dict[int, Cycle] = {}
    for sku_, lv in zip(h.ids, level, strict=True):
        sku = int(sku_)
        s = d.stats[sku]
        lvl = None if math.isnan(lv) else float(lv)
        z = None
        if s.fv and sku in d.vol and sku in now:
            z = num(astats.z_value(now[sku], s.fv, d.vol[sku]))
        stats[sku] = replace(s, z=z, level=lvl)
        if sku in d.cycles:
            cycles[sku] = replace(d.cycles[sku], level=lvl)
    return stats, cycles


@dataclass
class _Stream:
    snapshots: list[archive.ArchivedSnapshot]
    pos: int = -1  # the snapshot in use
    books: dict[int, Book] = field(default_factory=dict)
    fresh: bool = False


def _fair(data: dict[int, HouseData], house: int, sku: int) -> int | None:
    s = data[house].stats.get(sku) if house in data else None
    return s.fv if s else None


class RecordedMarket:
    """`steps()` yields a `MarketStep` per snapshot of the home house's commodity stream in
    `[start, end]`."""

    def __init__(
        self,
        conn: psycopg.Connection,
        data_dir: Path,
        *,
        home: int,
        start: datetime,
        end: datetime,
        crafting: bool = False,
        universe_tiers: tuple[str, ...] = UNIVERSE_TIERS,
        certain_only: bool = False,
        craft_settings: craft_job.CraftSettings | None = None,
        trade_blackwater: bool = False,
    ) -> None:
        """`certain_only`: our postings sell only from the sales the lifecycle calls certain
        (spec 04), the lower bound of what the market bought; the advice is unchanged.
        `trade_blackwater`: as the user's setting, whether plans may use that house."""
        self.conn = conn
        houses = generate.load_houses(conn)
        self.home = home
        self.bw = generate.blackwater(houses) if trade_blackwater else None
        self.houses = {h: houses[h][0] for h in generate.reachable(home, self.bw)}
        self.root = archive.archive_root(data_dir)
        self.clock = [
            s.ts
            for s in archive.list_snapshots(
                self.root, "norm", home, "commodities", after=start - timedelta(microseconds=1)
            )
            if s.ts <= end
        ]
        self.crafting = crafting
        self.craft_settings = craft_settings or craft_job.CraftSettings()
        self.sales = "certain" if certain_only else "sold"
        self.recipes = craft_job.load_recipes(conn) if crafting else []
        if not self.clock:
            raise ValueError("no archived snapshots in the window")
        self._load(universe_tiers)

    # -- loading --------------------------------------------------------------------------

    def _load(self, universe_tiers: tuple[str, ...]) -> None:
        conn = self.conn
        last = self.clock[-1] + STEP_SLACK
        self.day_first: dict[date, datetime] = {}
        for t in self.clock:
            self.day_first.setdefault(realm_day(t), t)
        rates: dict[int, dict[date, pl.DataFrame]] = {}
        universe: set[int] = set()
        for h in self.houses:
            for day, t in self.day_first.items():
                r = load_rates(conn, h, self._as_of(t))
                rates.setdefault(h, {})[day] = r
                good = tiers(r).filter(pl.col("tier").is_in(list(universe_tiers)))
                universe.update(int(s) for s in good["sku_id"])
        wanted = {r.product for r in self.recipes} | {
            i for r in self.recipes for i, _ in r.reagents
        }
        self.base_sku: dict[int, int] = {
            int(i): int(s)
            for i, s in conn.execute(
                "SELECT item_id, sku_id FROM sku WHERE bonus_key = '' AND item_id = ANY(%s)",
                (sorted(wanted),),
            ).fetchall()
        }
        universe.update(self.base_sku.values())
        self.universe = sorted(universe)
        self.history: dict[int, HouseHistory] = {}
        for h, house in self.houses.items():
            hist = load_history(conn, house, self.universe, self.clock[0], last)
            keep = set(self.universe)
            hist.rates = {
                d: r.filter(pl.col("sku_id").is_in(list(keep))) for d, r in rates[h].items()
            }
            self.history[h] = hist
        self.items: dict[int, ItemInfo] = generate.load_items(conn, universe)
        rows = conn.execute(
            "SELECT s.sku_id, s.item_id, s.bonus_key, i.is_commodity FROM sku s"
            " JOIN item i USING (item_id) WHERE s.sku_id = ANY(%s)",
            (self.universe,),
        ).fetchall()
        self.commodity = frozenset(int(r[0]) for r in rows if r[3])
        self.keys = pl.DataFrame(
            [(r[0], r[1], r[2] or "") for r in rows],
            schema={"sku_id": pl.Int64, "item_id": pl.Int32, "bonus_key": pl.String},
            orient="row",
        )
        self.streams = {
            (h, k): _Stream(
                archive.list_snapshots(
                    self.root, "norm", h, k, after=self.clock[0] - timedelta(hours=2), until=last
                )
            )
            for h in self.houses
            for k in KINDS
        }
        if self.crafting:
            self._load_craft_items(wanted)

    def _load_craft_items(self, wanted: set[int]) -> None:
        self.vendor = {
            int(i): int(p)
            for i, p in self.conn.execute("SELECT item_id, price FROM vendor_item").fetchall()
        }
        self.vendor_sell_item: dict[int, int | None] = {
            int(i): (None if v is None else int(v))
            for i, v in self.conn.execute(
                "SELECT item_id, vendor_sell FROM item WHERE item_id = ANY(%s)", (sorted(wanted),)
            ).fetchall()
        }

    def _as_of(self, t: datetime) -> datetime:
        """The newest snapshot of any stream of the step at `t`."""
        row = self.conn.execute(
            "SELECT max(ts) FROM snapshot WHERE house_id = ANY(%s) AND ts <= %s"
            " AND processed_at IS NOT NULL",
            (list(self.houses), t + STEP_SLACK),
        ).fetchone()
        return to_utc(max(t, row[0])) if row and row[0] else t

    # -- replaying ---------------------------------------------------------------------------

    def _advance(self, as_of: datetime) -> None:
        for s in self.streams.values():
            pos = s.pos
            while pos + 1 < len(s.snapshots) and s.snapshots[pos + 1].ts <= as_of:
                pos += 1
            s.fresh = pos != s.pos
            if s.fresh:
                s.pos = pos
                s.books = self._read(s.snapshots[pos].path)

    def _read(self, path: Path) -> dict[int, Book]:
        rows = archive.read_norm(path).join(self.keys, on=["item_id", "bonus_key"])
        levels = book_levels(rows, ["sku_id"]).sort("sku_id", "unit_price")
        books: dict[int, list[tuple[int, int]]] = {}
        for sku, price, qty in levels.select("sku_id", "unit_price", "qty").iter_rows():
            books.setdefault(sku, []).append((price, qty))
        return dict(books)

    def _sold(self, prev: datetime | None, as_of: datetime) -> dict[Key, int]:
        if prev is None:
            return {}
        out: dict[Key, int] = {}
        for h, hist in self.history.items():
            rows = hist.between(prev, as_of).filter(pl.col(self.sales) > 0)
            for sku, n in rows.group_by("sku_id").agg(pl.col(self.sales).sum()).iter_rows():
                out[(h, int(sku))] = int(n)
        return out

    def _crafts(self, data: dict[int, HouseData], now: datetime) -> list[st.Opportunity]:
        """The crafting job's rows on the home house: for the professions given, else every
        recipe, as for a user without professions entered; the most permissive profile,
        which the advisor filters."""
        hd = data[self.home]
        item_of = {s: i for i, s in self.base_sku.items()}
        inp = craft_job.HouseInputs(
            house=hd.house,
            books={item_of[s]: b for s, b in hd.books.items() if s in item_of},
            vendor=self.vendor,
            stats={item_of[s]: x for s, x in hd.stats.items() if s in item_of},
            vendor_sell=self.vendor_sell_item,
            sku_of=self.base_sku,
        )
        settings = StrategySettings.for_profile("aggressive", home_house=self.home)
        res = craft_job.calculate(self.recipes, inp, self.craft_settings, settings)
        by_id = {r.recipe_id: r for r in self.recipes}
        out = []
        for o, d in res.opportunities:
            r = by_id[o.recipe_id]
            out.append(craft_row(o, d, r, self.home, self.base_sku, self.craft_settings.able(r)))
        return out

    def steps(self, after: datetime | None = None) -> Iterator[MarketStep]:
        """Every step, or those after `after` (a resumed run)."""
        prev: datetime | None = None
        day: date | None = None
        ds: dict[int, DayStats] = {}
        for t in self.clock:
            as_of = self._as_of(t)
            if after is not None and t <= after:
                prev = as_of
                continue
            if realm_day(t) != day:
                day = realm_day(t)
                first = self._as_of(self.day_first[day])
                ds = {h: day_stats(self.conn, x, first) for h, x in self.history.items()}
            if prev is not None and after is not None and all(
                s.pos < 0 for s in self.streams.values()
            ):  # fmt: skip
                self._advance(prev)  # the books before the first step, so `fresh` is right
            self._advance(as_of)
            data: dict[int, HouseData] = {}
            for h, hist in self.history.items():
                stats, cycles = hour_stats(hist, ds[h], as_of)
                books: dict[int, Book] = {}
                for k in KINDS:
                    books.update(self.streams[(h, k)].books)
                data[h] = HouseData(hist.house, books, stats, cycles, ds[h].effects)
            crafts = self._crafts(data, t) if self.crafting else []
            view = StepView(
                ts=t,
                books={h: d.books for h, d in data.items()},
                sold=self._sold(prev, as_of),
                stale=self._stale,
                fair=partial(_fair, data),
            )
            yield MarketStep(view, as_of, data, crafts)
            prev = as_of

    def _stale(self, house: int, sku: int) -> bool:
        kind = "commodities" if sku in self.commodity else "auctions"
        return not self.streams[(house, kind)].fresh


def craft_row(
    o: cr.CraftOpportunity,
    d: dict[str, object],
    r: cr.RecipeDef,
    home: int,
    sku_of: dict[int, int],
    characters: int,
) -> st.Opportunity:
    """The `opportunity` row `craft_job.write` stores, as far as the backtest reads it."""
    sale = d["sale"] if isinstance(d["sale"], dict) else {}
    product = d["product"] if isinstance(d["product"], dict) else {}
    return st.Opportunity(
        strategy="craft",
        buy_house=home,
        sell_house=home,
        sku_id=sku_of[r.product],
        qty=o.qty,
        max_buy_price=0,
        buy_cost=o.buy_cost,
        sell_price=o.sell_price,
        exp_profit=o.exp_profit,
        cons_profit=o.cons_profit,
        roi=o.roi,
        days_to_sell=o.days_to_sell,
        confidence=o.confidence,
        score=o.score,
        details={
            "recipe_id": r.recipe_id,
            "cooldown_s": r.cooldown_s,
            "cooldown_group": r.cooldown_group,
            "characters": characters,
            "units": product.get("units"),
            "tier": product.get("tier"),
            "duration": sale.get("duration"),
            "q": sale.get("q"),
            "shopping": d["shopping"],
        },
    )
