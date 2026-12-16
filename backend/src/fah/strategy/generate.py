"""Opportunity generation after each snapshot (spec 07 section 7).

`generate` is pure: it takes the frames of the houses involved (books, statistics, item
data, seasonal effects) loaded once, and returns the opportunities. `run_house` loads
them, calls it and replaces the house's active opportunities in one transaction.

Houses: dip and cycle trades on the home house; vendor flips on the home house and
Blackwater (both open to the user's character); routes home -> Blackwater and back
(spec 07 section 4). Opportunities on the other faction's house are not generated.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from fah.analytics import seasonality as seas
from fah.analytics import stats as astats
from fah.db import users
from fah.db.jobs import job
from fah.strategy import strategies as st
from fah.strategy.planner import Book, House, Reject, SellStats, eligible
from fah.strategy.settings import StrategySettings

log = logging.getLogger(__name__)

SALES_WINDOW_DAYS = 7
OPP_RETENTION_DAYS = 90


@dataclass(frozen=True, slots=True)
class Cycle:
    kind: str
    tradable: bool
    buy_start: int | None
    sell_start: int | None
    level: float | None


@dataclass(slots=True)
class HouseData:
    house: House
    books: dict[int, Book] = field(default_factory=dict)
    stats: dict[int, SellStats] = field(default_factory=dict)
    cycles: dict[int, Cycle] = field(default_factory=dict)
    effects: dict[int, list[float]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ItemInfo:
    vendor_sell: int | None
    bonus_key: str
    class_id: int | None


@dataclass(slots=True)
class Result:
    opportunities: list[st.Opportunity]
    rejects: Counter[str]


def reachable(home: int, bw: int | None) -> tuple[int, ...]:
    return (home,) if bw is None or bw == home else (home, bw)


def generate(
    house_id: int,
    *,
    home: int,
    bw: int | None,
    data: dict[int, HouseData],
    items: dict[int, ItemInfo],
    settings: StrategySettings,
    now: datetime,
) -> Result:
    """Every opportunity whose buy or sell house is `house_id`."""
    out: list[st.Opportunity] = []
    rej: Counter[str] = Counter()

    def keep(strategy: str, r: st.Opportunity | Reject) -> None:
        if isinstance(r, Reject):
            rej[f"{strategy}: {r.reason}"] += 1
        else:
            out.append(r)

    if house_id not in reachable(home, bw):
        return Result(out, rej)

    # dip and cycle on the home house
    if house_id == home and home in data:
        hd = data[home]
        for sku, stats in hd.stats.items():
            book = hd.books.get(sku)
            if not book:
                continue
            why = eligible(stats, settings)
            if why is not None:
                rej[f"dip: {why}"] += 1
                continue
            info = items.get(sku)
            vs = info.vendor_sell if info else None
            cyc = hd.cycles.get(sku)
            r = st.dip(sku, book, stats, hd.house, vs, settings)
            if not isinstance(r, Reject) and cyc and cyc.tradable and cyc.sell_start is not None:
                r.details["sell_window"] = st.next_window_start(
                    now, cyc.kind, cyc.sell_start
                ).isoformat()
            keep("dip", r)
            if cyc is not None and cyc.tradable:
                keep(
                    "cycle",
                    st.cycle(
                        sku,
                        book,
                        stats,
                        hd.house,
                        vs,
                        settings,
                        now=now,
                        kind=cyc.kind,
                        tradable=cyc.tradable,
                        buy_start=cyc.buy_start,
                        sell_start=cyc.sell_start,
                        effect=hd.effects.get(sku),
                        level=cyc.level,
                    ),
                )

    # vendor flips on the house just processed
    if house_id in data:
        hd = data[house_id]
        for sku, book in hd.books.items():
            info = items.get(sku)
            if info is None or not info.vendor_sell or not book or book[0][0] >= info.vendor_sell:
                continue
            keep(
                "vendor",
                st.vendor(sku, book, hd.house, info.vendor_sell, info.bonus_key or None, settings),
            )

    # routes between the home house and Blackwater, both directions
    if bw is not None and bw != home and home in data and bw in data:
        for x, y in ((home, bw), (bw, home)):
            bx, hy = data[x], data[y]
            for sku, stats in hy.stats.items():
                book = bx.books.get(sku)
                if not book:
                    continue
                if eligible(stats, settings) is not None:
                    continue
                info = items.get(sku)
                r = st.route(
                    sku,
                    book,
                    bx.house,
                    hy.books.get(sku, []),
                    stats,
                    hy.house,
                    info.vendor_sell if info else None,
                    settings,
                )
                keep("route", r)
    return Result(out, rej)


# -- database layer ----------------------------------------------------------------------


def load_settings(conn: psycopg.Connection, user_id: int | None = None) -> StrategySettings:
    """Installation-wide `setting` rows (strategy overrides) overlaid by the user's own
    settings (P09B). No `user_id`: the user the shared jobs run for (the first admin)."""
    rows = {k: v for k, v in conn.execute("SELECT key, value FROM setting").fetchall()}
    uid = users.generation_user_id(conn) if user_id is None else user_id
    if uid is not None:
        rows.update(
            conn.execute(
                "SELECT key, value FROM user_setting WHERE user_id = %s", (uid,)
            ).fetchall()
        )
    return StrategySettings.from_rows(rows)


def load_houses(conn: psycopg.Connection) -> dict[int, tuple[House, str]]:
    return {
        int(h): (House(int(h), int(c), int(m)), str(f))
        for h, c, m, f in conn.execute(
            "SELECT house_id, cut_bps, deposit_mult, faction FROM house"
        ).fetchall()
    }


def blackwater(houses: dict[int, tuple[House, str]]) -> int | None:
    return next((h for h, (_, f) in houses.items() if f == "blackwater"), None)


def load_books(
    conn: psycopg.Connection, house_id: int, skus: list[int] | None = None
) -> dict[int, Book]:
    books: dict[int, list[tuple[int, int]]] = {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT sku_id, unit_price, qty FROM book_level WHERE house_id = %s"
            " AND (%s::int[] IS NULL OR sku_id = ANY(%s)) ORDER BY sku_id, unit_price",
            (house_id, skus, skus),
        )
        for sku, price, qty in cur:
            books.setdefault(int(sku), []).append((int(price), int(qty)))
    return dict(books)


def load_stats(
    conn: psycopg.Connection,
    house: House,
    settings: StrategySettings,
    now: datetime,
    skus: list[int] | None = None,
) -> tuple[dict[int, SellStats], dict[int, Cycle]]:
    """Statistics of the skus that can be eligible (tier allowed) and their cycles."""
    rows = conn.execute(
        "SELECT sku_id, tier, fv, fv_cons, vol, z, slope_7d, sold_per_day, days_seen,"
        " seas_kind, seas_amp, seas_consistency, seas_buy_how, seas_sell_how,"
        " (forecast->>'level')::float8"
        " FROM sku_stats WHERE house_id = %s AND tier = ANY(%s)"
        " AND (%s::int[] IS NULL OR sku_id = ANY(%s))",
        (house.house_id, list(settings.tiers), skus, skus),
    ).fetchall()
    house_id = house.house_id
    cut = house.cut_bps / 10000
    ids = [int(r[0]) for r in rows]
    sold: dict[int, tuple[float, float]] = {}
    if ids:
        for sku, q, c in conn.execute(
            "SELECT sku_id, coalesce(sum(sold_qty), 0), coalesce(sum(sold_certain_qty), 0)"
            " FROM sku_hour WHERE house_id = %s AND sku_id = ANY(%s) AND ts > %s AND ts <= %s"
            " GROUP BY sku_id",
            (house_id, ids, now - timedelta(days=SALES_WINDOW_DAYS), now),
        ).fetchall():
            sold[int(sku)] = (float(q), float(c))
    stats: dict[int, SellStats] = {}
    cycles: dict[int, Cycle] = {}
    for r in rows:
        sku = int(r[0])
        q, c = sold.get(sku, (0.0, 0.0))
        stats[sku] = SellStats(
            tier=str(r[1]),
            fv=None if r[2] is None else int(r[2]),
            fv_cons=None if r[3] is None else int(r[3]),
            vol=r[4],
            z=r[5],
            slope_7d=r[6],
            sold_per_day=r[7],
            days_seen=r[8],
            regime=astats.regime(r[6]),
            sold_qty_7d=q,
            sold_certain_qty_7d=c,
        )
        if r[9] in ("weekly", "daily"):
            cycles[sku] = Cycle(
                kind=str(r[9]),
                tradable=seas.tradable(r[10], r[11], cut),
                buy_start=r[12],
                sell_start=r[13],
                level=r[14],
            )
    return stats, cycles


def load_effects(
    conn: psycopg.Connection, house_id: int, skus: list[int]
) -> dict[int, list[float]]:
    eff: dict[int, list[float]] = {}
    if not skus:
        return eff
    for sku, how, e in conn.execute(
        "SELECT sku_id, how, effect FROM seasonal_profile WHERE house_id = %s AND sku_id = ANY(%s)",
        (house_id, skus),
    ).fetchall():
        eff.setdefault(int(sku), [0.0] * 168)[int(how)] = float(e)
    return eff


def load_items(conn: psycopg.Connection, skus: set[int]) -> dict[int, ItemInfo]:
    if not skus:
        return {}
    return {
        int(s): ItemInfo(None if v is None else int(v), str(b or ""), c)
        for s, v, b, c in conn.execute(
            "SELECT s.sku_id, i.vendor_sell, s.bonus_key, i.class_id"
            " FROM sku s JOIN item i USING (item_id) WHERE s.sku_id = ANY(%s)",
            (sorted(skus),),
        ).fetchall()
    }


def newest_snapshot(conn: psycopg.Connection, house_id: int) -> datetime | None:
    row = conn.execute(
        "SELECT max(ts) FROM snapshot WHERE house_id = %s AND processed_at IS NOT NULL",
        (house_id,),
    ).fetchone()
    return row[0] if row else None


def generation_due(conn: psycopg.Connection, house_id: int) -> bool:
    """A newer processed snapshot than the last successful generation for the house."""
    snap = newest_snapshot(conn, house_id)
    if snap is None:
        return False
    row = conn.execute(
        "SELECT max((detail->>'snapshot_ts')::timestamptz) FROM job_run"
        " WHERE job = 'opportunities' AND status = 'ok' AND (detail->>'house')::int = %s",
        (house_id,),
    ).fetchone()
    return row is None or row[0] is None or snap > row[0]


def run_house(
    conn: psycopg.Connection, house_id: int, now: datetime | None = None
) -> dict[str, Any]:
    """Regenerate the opportunities of one house; returns timings and counts."""
    t0 = time.perf_counter()
    now = now or datetime.now(UTC)
    settings = load_settings(conn)
    houses = load_houses(conn)
    home = settings.home_house
    bw = blackwater(houses)
    snap = newest_snapshot(conn, house_id)
    detail: dict[str, Any] = {"house": house_id, "snapshot_ts": snap.isoformat() if snap else None}
    if snap is None:
        return detail
    data: dict[int, HouseData] = {}
    if house_id in reachable(home, bw):
        for h in reachable(home, bw):
            if h not in houses:
                continue
            hd = HouseData(houses[h][0], books=load_books(conn, h))
            hd.stats, hd.cycles = load_stats(conn, hd.house, settings, now)
            if h == home:
                hd.effects = load_effects(conn, h, [s for s, c in hd.cycles.items() if c.tradable])
            data[h] = hd
    skus: set[int] = set()
    for hd in data.values():
        skus.update(hd.books)
    items = load_items(conn, skus)
    t_load = time.perf_counter()
    res = generate(house_id, home=home, bw=bw, data=data, items=items, settings=settings, now=now)
    t_gen = time.perf_counter()
    write(conn, house_id, snap, now, res.opportunities)
    t_write = time.perf_counter()
    by = Counter(o.strategy for o in res.opportunities)
    detail.update(
        {
            "profile": settings.profile,
            "emitted": dict(by),
            "rejects": dict(res.rejects.most_common(12)),
            "seconds": {
                "load": round(t_load - t0, 2),
                "generate": round(t_gen - t_load, 2),
                "write": round(t_write - t_gen, 2),
            },
        }
    )
    return detail


def write(
    conn: psycopg.Connection,
    house_id: int,
    snapshot_ts: datetime,
    now: datetime,
    opps: list[st.Opportunity],
) -> None:
    """Mark the house's previous set inactive and insert the new one, in one transaction."""
    with conn.transaction():
        conn.execute(
            "UPDATE opportunity SET active = false WHERE active AND strategy <> 'craft'"
            " AND (buy_house = %(h)s OR sell_house = %(h)s)",
            {"h": house_id},
        )
        if opps:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house,"
                    " sell_house, sku_id, qty, max_buy_price, buy_cost, sell_price, exp_profit,"
                    " cons_profit, roi, days_to_sell, confidence, score, details)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    [
                        (
                            now,
                            snapshot_ts,
                            o.strategy,
                            o.buy_house,
                            o.sell_house,
                            o.sku_id,
                            o.qty,
                            o.max_buy_price,
                            o.buy_cost,
                            o.sell_price,
                            o.exp_profit,
                            o.cons_profit,
                            o.roi,
                            o.days_to_sell,
                            o.confidence,
                            o.score,
                            Jsonb(o.details),
                        )
                        for o in opps
                    ],
                )


def run_generation(
    conn: psycopg.Connection, houses: tuple[int, ...], *, force: bool = False
) -> None:
    """The worker's job after the statistics: every house with a newer snapshot."""
    for h in houses:
        if not force and not generation_due(conn, h):
            continue
        with job(conn, "opportunities") as jr:
            jr.detail = {"house": h}
            jr.detail.update(run_house(conn, h))


def replan(
    conn: psycopg.Connection,
    o: st.Opportunity,
    max_cost: int,
    settings: StrategySettings,
    now: datetime | None = None,
) -> st.Opportunity | None:
    """The same opportunity with the buy cost capped at `max_cost` (allocator, spec 07
    section 6), or None when the smaller plan no longer meets the emission rules."""
    now = now or datetime.now(UTC)
    houses = load_houses(conn)
    if o.buy_house not in houses or o.sell_house not in houses:
        return None
    sku = o.sku_id
    buy_h, sell_h = houses[o.buy_house][0], houses[o.sell_house][0]
    buy_book = load_books(conn, o.buy_house, [sku]).get(sku, [])
    info = load_items(conn, {sku}).get(sku)
    vs = info.vendor_sell if info else None
    r: st.Opportunity | Reject
    if o.strategy == "vendor":
        r = st.vendor(
            sku, buy_book, buy_h, vs, info.bonus_key if info else None, settings, max_cost=max_cost
        )
        return None if isinstance(r, Reject) else r
    stats, cycles = load_stats(conn, sell_h, settings, now, [sku])
    if sku not in stats:
        return None
    if o.strategy == "dip":
        r = st.dip(sku, buy_book, stats[sku], buy_h, vs, settings, max_cost=max_cost)
    elif o.strategy == "route":
        sell_book = load_books(conn, o.sell_house, [sku]).get(sku, [])
        r = st.route(
            sku, buy_book, buy_h, sell_book, stats[sku], sell_h, vs, settings, max_cost=max_cost
        )
    elif o.strategy == "cycle" and sku in cycles:
        c = cycles[sku]
        r = st.cycle(
            sku,
            buy_book,
            stats[sku],
            buy_h,
            vs,
            settings,
            now=now,
            kind=c.kind,
            tradable=c.tradable,
            buy_start=c.buy_start,
            sell_start=c.sell_start,
            effect=load_effects(conn, o.buy_house, [sku]).get(sku),
            level=c.level,
            max_cost=max_cost,
        )
    else:
        return None
    if isinstance(r, Reject):
        return None
    for k in ("sell_window",):
        if k in o.details and k not in r.details:
            r.details[k] = o.details[k]
    return r


def prune(conn: psycopg.Connection, now: datetime) -> int:
    """Delete inactive opportunities older than the retention (daily maintenance)."""
    cur = conn.execute(
        "DELETE FROM opportunity WHERE NOT active AND generated_at < %s",
        (now - timedelta(days=OPP_RETENTION_DAYS),),
    )
    return cur.rowcount
