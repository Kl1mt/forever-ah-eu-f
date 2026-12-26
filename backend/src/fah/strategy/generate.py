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
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from fah.analytics import seasonality as seas
from fah.analytics import stats as astats
from fah.db.jobs import job
from fah.metadata.vendor_refuses import VENDOR_REFUSES
from fah.strategy import personal
from fah.strategy import strategies as st
from fah.strategy.planner import Book, House, Reject, SellStats, eligible
from fah.strategy.settings import PROFILES, StrategySettings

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
    vendor_buys: bool = True  # False: `vendor_sell` counts for the deposit only
    vendor_price: int | None = None  # vendors sell it without limit at this price


@dataclass(slots=True)
class Result:
    opportunities: list[st.Opportunity]
    rejects: Counter[str]


def reachable(home: int, bw: int | None) -> tuple[int, ...]:
    return (home,) if bw is None or bw == home else (home, bw)


def vendor_undersells(o: st.Opportunity, info: ItemInfo | None) -> bool:
    """The plan wants to sell to players what a vendor sells for as much or less
    (spec 01 section 6)."""
    if o.strategy == "vendor" or info is None or info.vendor_price is None:
        return False
    return o.sell_price >= info.vendor_price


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
        if not isinstance(r, Reject) and vendor_undersells(r, items.get(r.sku_id)):
            r = Reject(st.VENDOR_SOLD)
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
            if not info.vendor_buys:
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
    settings (P09B). No `user_id`: the installation rows alone (balanced, no budget)."""
    rows = {k: v for k, v in conn.execute("SELECT key, value FROM setting").fetchall()}
    if user_id is not None:
        rows.update(
            conn.execute(
                "SELECT key, value FROM user_setting WHERE user_id = %s", (user_id,)
            ).fetchall()
        )
    s = StrategySettings.from_rows(rows)
    if s.trade_blackwater and s.home_house == blackwater(load_houses(conn)):
        return replace(s, trade_blackwater=False)  # at home there: nothing to switch on
    return s


def profile_settings(conn: psycopg.Connection, home: int) -> dict[str, StrategySettings]:
    """The settings generation runs with: every risk profile, no budget (P09B)."""
    rows = {k: v for k, v in conn.execute("SELECT key, value FROM setting").fetchall()}
    rows.update({"home_house": home, "budget": None})
    return {p: StrategySettings.from_rows({**rows, "profile": p}) for p in PROFILES}


def home_houses(conn: psycopg.Connection) -> list[int]:
    """The home houses of the enabled users (the default home house if there are none);
    generation and crafting run for each (P09B)."""
    default = load_settings(conn).home_house
    homes = {
        int(h)
        for (h,) in conn.execute(
            "SELECT coalesce((s.value #>> '{}')::int, %s) FROM app_user u"
            " LEFT JOIN user_setting s ON s.user_id = u.user_id AND s.key = 'home_house'"
            " WHERE NOT u.disabled",
            (default,),
        ).fetchall()
    }
    return sorted(homes) or [default]


def load_houses(conn: psycopg.Connection) -> dict[int, tuple[House, str]]:
    return {
        int(h): (House(int(h), int(c), int(m)), str(f))
        for h, c, m, f in conn.execute(
            "SELECT house_id, cut_bps, deposit_mult, faction FROM house"
        ).fetchall()
    }


def blackwater(houses: dict[int, tuple[House, str]]) -> int | None:
    return next((h for h, (_, f) in houses.items() if f == "blackwater"), None)


def trade_houses(s: StrategySettings, houses: dict[int, tuple[House, str]]) -> tuple[int, ...]:
    """The houses one user's plans may use: the home house, and Blackwater when the user
    trades there (setting `trade_blackwater`, off by default). Generation makes the plans of
    both for every home house, so the switch works at once."""
    return reachable(s.home_house, blackwater(houses) if s.trade_blackwater else None)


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
            level=r[14],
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
        int(s): ItemInfo(
            None if v is None else int(v), str(b or ""), c, i not in VENDOR_REFUSES, price
        )
        for s, v, b, c, i, price in conn.execute(
            "SELECT s.sku_id, i.vendor_sell, s.bonus_key, i.class_id, i.item_id,"
            " v.price::int FROM sku s JOIN item i USING (item_id)"
            " LEFT JOIN vendor_item v USING (item_id) WHERE s.sku_id = ANY(%s)",
            (sorted(skus),),
        ).fetchall()
    }


def newest_snapshot(conn: psycopg.Connection, house_id: int) -> datetime | None:
    row = conn.execute(
        "SELECT max(ts) FROM snapshot WHERE house_id = %s AND processed_at IS NOT NULL",
        (house_id,),
    ).fetchone()
    return row[0] if row else None


def newest_streams(conn: psycopg.Connection, house_id: int) -> dict[str, datetime]:
    """Newest processed snapshot of each stream (kind) of the house."""
    rows = conn.execute(
        "SELECT kind, max(ts) FROM snapshot WHERE house_id = %s AND processed_at IS NOT NULL"
        " GROUP BY kind",
        (house_id,),
    ).fetchall()
    return {str(k): ts for k, ts in rows}


def complete_to(conn: psycopg.Connection, house_id: int) -> datetime | None:
    """The time the house's data is complete to, which the pages show as its age: the
    older of its two streams' newest processed snapshots; a stream that never had one is
    ignored (spec 07 section 7; P15, D2-1)."""
    return min(newest_streams(conn, house_id).values(), default=None)


def run_detail(conn: psycopg.Connection, house_id: int) -> tuple[datetime | None, dict[str, Any]]:
    """The house's newest processed snapshot and the start of a run's `detail`, with the
    newest snapshot of each stream (`streams`), which `unseen_streams` compares."""
    streams = newest_streams(conn, house_id)
    snap = max(streams.values(), default=None)
    return snap, {
        "house": house_id,
        "snapshot_ts": snap.isoformat() if snap else None,
        "streams": {k: ts.isoformat() for k, ts in streams.items()},
    }


def unseen_streams(conn: psycopg.Connection, job_name: str, house_id: int) -> bool:
    """A stream of the house has a processed snapshot that the last successful run of
    `job_name` for the house did not see. The two streams of a house carry the same
    snapshot time and can be processed in different poll cycles, so the house's newest
    time alone would miss the second one (P15, D2-1). A one-user run (crafting after a
    settings save, `user` in its detail) is not the house's run."""
    row = conn.execute(
        "SELECT detail->'streams' FROM job_run WHERE job = %s AND status = 'ok'"
        " AND (detail->>'house')::int = %s AND NOT detail ? 'user'"
        " ORDER BY started_at DESC, job_run_id DESC LIMIT 1",
        (job_name, house_id),
    ).fetchone()
    seen = (row[0] if row else None) or {}
    return any(
        k not in seen or ts > datetime.fromisoformat(seen[k])
        for k, ts in newest_streams(conn, house_id).items()
    )


def generation_due(conn: psycopg.Connection, house_id: int) -> bool:
    """A processed snapshot of either stream that the last successful generation for the
    house did not see."""
    return unseen_streams(conn, "opportunities", house_id)


ALL_PROFILE_TIERS = ("A", "B", "C")  # the tiers of the most permissive profile


def run_house(
    conn: psycopg.Connection, house_id: int, now: datetime | None = None
) -> dict[str, Any]:
    """Regenerate the opportunities of one house; returns timings and counts.

    P09B: once for every home house in use that reaches `house_id`, and for each risk
    profile, without a budget. Vendor flips do not depend on the profile and are stored
    once (`profile` NULL); the API selects and sizes the rows per user."""
    t0 = time.perf_counter()
    now = now or datetime.now(UTC)
    houses = load_houses(conn)
    bw = blackwater(houses)
    homes = [h for h in home_houses(conn) if house_id in reachable(h, bw)]
    snap, detail = run_detail(conn, house_id)
    if snap is None:
        return detail
    data: dict[int, HouseData] = {}
    buy_snaps: dict[int, datetime] = {}  # newest snapshot per house, read before its book
    loader = replace(StrategySettings(), tiers=ALL_PROFILE_TIERS)
    for home in homes:
        for h in reachable(home, bw):
            if h not in houses or h in data:
                continue
            buy_snaps[h] = newest_snapshot(conn, h) or snap
            hd = HouseData(houses[h][0], books=load_books(conn, h))
            hd.stats, hd.cycles = load_stats(conn, hd.house, loader, now)
            data[h] = hd
        if home in data and not data[home].effects:
            data[home].effects = load_effects(
                conn, home, [s for s, c in data[home].cycles.items() if c.tradable]
            )
    skus: set[int] = set()
    for hd in data.values():
        skus.update(hd.books)
    items = load_items(conn, skus)
    t_load = time.perf_counter()
    found: dict[tuple[str | None, str, int, int, int], st.Opportunity] = {}
    rejects: Counter[str] = Counter()
    emitted: dict[str, Counter[str]] = {}
    for home in homes:
        for profile, settings in profile_settings(conn, home).items():
            res = generate(
                house_id, home=home, bw=bw, data=data, items=items, settings=settings, now=now
            )
            if profile == "balanced":
                rejects.update(res.rejects)
            for o in res.opportunities:
                p = None if o.strategy == "vendor" else profile
                found.setdefault((p, o.strategy, o.buy_house, o.sell_house, o.sku_id), o)
                emitted.setdefault(profile, Counter())[o.strategy] += 1
    opps = [(k[0], o) for k, o in found.items()]
    t_gen = time.perf_counter()
    write(conn, house_id, snap, now, opps, buy_snaps)
    t_write = time.perf_counter()
    detail.update(
        {
            "homes": homes,
            "rows": len(opps),
            "emitted": {p: dict(c) for p, c in emitted.items()},
            "rejects": dict(rejects.most_common(12)),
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
    opps: list[tuple[str | None, st.Opportunity]],
    buy_snaps: dict[int, datetime] | None = None,
) -> None:
    """Mark the house's previous set inactive and insert the new one, in one transaction.
    `opps`: (profile or None, opportunity). A row carries the newest snapshot of the house
    it buys on (`buy_snaps`, else `snapshot_ts`), not of the house the run is for: a route
    buys from the other house's book, and units other users bought are matched on the
    book's time (spec 07 section 6b; P15, D2-2)."""
    with conn.transaction():
        replaced = [
            int(r[0])
            for r in conn.execute(
                "UPDATE opportunity SET active = false WHERE active AND strategy <> 'craft'"
                " AND (buy_house = %(h)s OR sell_house = %(h)s) RETURNING opp_id",
                {"h": house_id},
            ).fetchall()
        ]
        if opps:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house,"
                    " sell_house, sku_id, qty, max_buy_price, buy_cost, sell_price, exp_profit,"
                    " cons_profit, roi, days_to_sell, confidence, score, details, profile)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                    " %s)",
                    [
                        (
                            now,
                            (buy_snaps or {}).get(o.buy_house, snapshot_ts),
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
                            profile,
                        )
                        for profile, o in opps
                    ],
                )
            carry_first_seen(conn, replaced, now)


def carry_first_seen(conn: psycopg.Connection, replaced: list[int], now: datetime) -> None:
    """Give the rows written at `now` the `first_seen` of the row each one replaces: the
    same recommendation (strategy, houses, sku, profile, recipe, owner) among the rows
    just made inactive. A row that replaces nothing keeps NULL, which reads as its own
    `generated_at` (spec 02). A recommendation that is absent for one run is new again."""
    if not replaced:
        return
    conn.execute(
        "UPDATE opportunity n SET first_seen = coalesce(p.first_seen, p.generated_at)"
        " FROM opportunity p WHERE p.opp_id = ANY(%s) AND n.active AND n.generated_at = %s"
        " AND n.opp_id <> p.opp_id AND n.strategy = p.strategy AND n.buy_house = p.buy_house"
        " AND n.sell_house = p.sell_house AND n.sku_id = p.sku_id"
        " AND n.profile IS NOT DISTINCT FROM p.profile"
        " AND n.recipe_id IS NOT DISTINCT FROM p.recipe_id"
        " AND n.user_id IS NOT DISTINCT FROM p.user_id",
        (replaced, now),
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


class Replanner:
    """Re-plans stored opportunities with other settings or a capped buy cost (the
    allocator, spec 07 section 6, and the per-user sizing, P09B). Books, statistics and
    item data are loaded once per call of `prefetch` (or lazily per sku), not per plan."""

    def __init__(self, conn: psycopg.Connection, now: datetime | None = None) -> None:
        self.conn = conn
        self.now = now or datetime.now(UTC)
        self.houses = load_houses(conn)
        self._books: dict[tuple[int, int], Book] = {}
        self._stats: dict[tuple[int, int], SellStats] = {}
        self._cycles: dict[tuple[int, int], Cycle] = {}
        self._effects: dict[tuple[int, int], list[float] | None] = {}
        self._items: dict[int, ItemInfo | None] = {}
        self._loaded: set[tuple[str, int, int]] = set()
        # units other users logged as bought per (house, sku) from the current snapshot;
        # taken off the cheap end of the book before re-planning (P10)
        self.taken: dict[tuple[int, int], int] = {}

    def prefetch(self, opps: list[st.Opportunity]) -> None:
        books: dict[int, set[int]] = {}
        stats: dict[int, set[int]] = {}
        for o in opps:
            if o.strategy == "craft":
                continue
            books.setdefault(o.buy_house, set()).add(o.sku_id)
            if o.strategy == "route":
                books.setdefault(o.sell_house, set()).add(o.sku_id)
            if o.strategy != "vendor":
                stats.setdefault(o.sell_house, set()).add(o.sku_id)
        for h, skus in books.items():
            self._load_books(h, skus)
        for h, skus in stats.items():
            self._load_stats(h, skus)
        self._load_items({o.sku_id for o in opps})

    def _load_books(self, h: int, skus: set[int]) -> None:
        want = sorted(s for s in skus if ("b", h, s) not in self._loaded)
        if not want:
            return
        got = load_books(self.conn, h, want)
        for s in want:
            book = got.get(s, [])
            n = self.taken.get((h, s), 0)
            self._books[(h, s)] = personal.take(book, n) if n > 0 else book
            self._loaded.add(("b", h, s))

    def _load_stats(self, h: int, skus: set[int]) -> None:
        want = sorted(s for s in skus if ("s", h, s) not in self._loaded)
        if not want or h not in self.houses:
            return
        loader = replace(StrategySettings(), tiers=ALL_PROFILE_TIERS)
        stats, cycles = load_stats(self.conn, self.houses[h][0], loader, self.now, want)
        for s in want:
            self._loaded.add(("s", h, s))
            if s in stats:
                self._stats[(h, s)] = stats[s]
            if s in cycles:
                self._cycles[(h, s)] = cycles[s]

    def _load_items(self, skus: set[int]) -> None:
        want = {s for s in skus if s not in self._items}
        if want:
            got = load_items(self.conn, want)
            for s in want:
                self._items[s] = got.get(s)

    def open_cycles(self, opps: list[st.Opportunity]) -> set[int]:
        """The `id`s of the stored cycle rows whose buy window is open at `now`, by the
        cycle the statistics carry now. A cycle row is stored inside its window and stays
        active until the next generation of its house, which is hours away when snapshots
        stop; outside the window it is no advice for anybody. Checked here for every row
        because the re-plan alone checked it, so a sized row ended with the window and an
        unsized one did not (P15, h2-9)."""
        by_house: dict[int, set[int]] = {}
        for o in opps:
            by_house.setdefault(o.sell_house, set()).add(o.sku_id)
        for h, skus in by_house.items():
            self._load_stats(h, skus)
        out: set[int] = set()
        for o in opps:
            c = self._cycles.get((o.sell_house, o.sku_id))
            if c is None or c.buy_start is None:
                continue
            if st.in_buy_window(self.now, c.kind, c.buy_start):
                out.add(id(o))
        return out

    def _effect(self, h: int, sku: int) -> list[float] | None:
        if (h, sku) not in self._effects:
            self._effects[(h, sku)] = load_effects(self.conn, h, [sku]).get(sku)
        return self._effects[(h, sku)]

    def replan(
        self, o: st.Opportunity, max_cost: int | None, settings: StrategySettings
    ) -> st.Opportunity | None:
        """The same opportunity planned with `settings` and the buy cost capped at
        `max_cost` (None: no extra cap), or None when that plan is not emitted."""
        if o.buy_house not in self.houses or o.sell_house not in self.houses:
            return None
        if o.strategy == "craft":
            return None
        sku = o.sku_id
        self._load_books(o.buy_house, {sku})
        self._load_items({sku})
        if o.strategy == "route":
            self._load_books(o.sell_house, {sku})
        effect: list[float] | None = None
        if o.strategy != "vendor":
            self._load_stats(o.sell_house, {sku})
            if o.strategy == "cycle" and (o.sell_house, sku) in self._cycles:
                effect = self._effect(o.buy_house, sku)
        return replan_with(
            o,
            max_cost,
            settings,
            buy_house=self.houses[o.buy_house][0],
            sell_house=self.houses[o.sell_house][0],
            buy_book=self._books[(o.buy_house, sku)],
            sell_book=self._books.get((o.sell_house, sku), []),
            stats=self._stats.get((o.sell_house, sku)),
            cycle=self._cycles.get((o.sell_house, sku)),
            effect=effect,
            info=self._items[sku],
            now=self.now,
        )


def replan_with(
    o: st.Opportunity,
    max_cost: int | None,
    settings: StrategySettings,
    *,
    buy_house: House,
    sell_house: House,
    buy_book: Book,
    sell_book: Book,
    stats: SellStats | None,
    cycle: Cycle | None,
    effect: list[float] | None,
    info: ItemInfo | None,
    now: datetime,
) -> st.Opportunity | None:
    """The pure part of `Replanner.replan`: the flip `o` planned again with `settings` and
    its buy cost capped at `max_cost`, or None when that plan is not emitted. The backtest
    calls it with recorded books and statistics."""
    sku = o.sku_id
    vs = info.vendor_sell if info else None
    kw: dict[str, Any] = {} if max_cost is None else {"max_cost": max_cost}
    r: st.Opportunity | Reject
    if o.strategy == "vendor":
        r = st.vendor(
            sku, buy_book, buy_house, vs, info.bonus_key if info else None, settings, **kw
        )
        return None if isinstance(r, Reject) else r
    if stats is None or eligible(stats, settings) is not None:
        return None
    if o.strategy == "dip":
        r = st.dip(sku, buy_book, stats, buy_house, vs, settings, **kw)
    elif o.strategy == "route":
        r = st.route(sku, buy_book, buy_house, sell_book, stats, sell_house, vs, settings, **kw)
    elif o.strategy == "cycle" and cycle is not None:
        r = st.cycle(
            sku,
            buy_book,
            stats,
            buy_house,
            vs,
            settings,
            now=now,
            kind=cycle.kind,
            tradable=cycle.tradable,
            buy_start=cycle.buy_start,
            sell_start=cycle.sell_start,
            effect=effect,
            level=cycle.level,
            **kw,
        )
    else:
        return None
    if isinstance(r, Reject) or vendor_undersells(r, info):
        return None
    if "sell_window" in o.details and "sell_window" not in r.details:
        r.details["sell_window"] = o.details["sell_window"]
    return r


def replan(
    conn: psycopg.Connection,
    o: st.Opportunity,
    max_cost: int,
    settings: StrategySettings,
    now: datetime | None = None,
) -> st.Opportunity | None:
    """The same opportunity with the buy cost capped at `max_cost` (allocator, spec 07
    section 6), or None when the smaller plan no longer meets the emission rules."""
    return Replanner(conn, now).replan(o, max_cost, settings)


def prune(conn: psycopg.Connection, now: datetime) -> int:
    """Delete inactive opportunities older than the retention (daily maintenance)."""
    cur = conn.execute(
        "DELETE FROM opportunity WHERE NOT active AND generated_at < %s",
        (now - timedelta(days=OPP_RETENTION_DAYS),),
    )
    return cur.rowcount
