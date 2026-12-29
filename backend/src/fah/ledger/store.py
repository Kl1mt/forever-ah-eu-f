"""Database side of the ledger: load a user's trades, apply a change after replaying the
whole ledger with it, wallet entries, prices for valuation. Thin: the rules are in
`fah.ledger.core`."""

from __future__ import annotations

import sys
import threading
from bisect import bisect_right
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import wraps
from typing import Any

import psycopg
from psycopg.rows import dict_row

from fah.ledger import core

LEDGER_LOCK = 7310  # advisory lock class: one ledger write per user at a time
_one = threading.RLock()  # one ledger in memory at a time
CARRY_DAYS = 7  # a position's last daily price counts this long
PROVISIONAL = 2**62  # ids of trades not yet inserted sort after every stored one

TRADE_COLS = (
    "trade_id, ts, house_id, sku_id, side, qty, unit_price, total, cut, strategy, opp_id,"
    " batch, to_house, note, source, made_for"
)
ADVICE_COLS = (
    "opp_id, strategy, profile, snapshot_ts, qty, buy_cost, sell_price, exp_profit,"
    " cons_profit, days_to_sell, units"
)


@dataclass(frozen=True, slots=True)
class NewTrade:
    """A trade to write, with the prediction it followed (`advice`, P10 task 7)."""

    trade: core.Trade  # trade_id is ignored for an insert
    advice: dict[str, Any] | None = None


def to_trade(r: dict[str, Any] | tuple[Any, ...]) -> core.Trade:
    if isinstance(r, dict):
        r = tuple(r[c.strip()] for c in TRADE_COLS.split(","))
    return core.Trade(
        trade_id=int(r[0]),
        ts=r[1],
        house_id=int(r[2]),
        sku_id=int(r[3]),
        side=sys.intern(r[4]),  # every trade names one of the same few
        qty=int(r[5]),
        unit_price=int(r[6]),
        total=int(r[7]),
        cut=int(r[8]),
        strategy=r[9] and sys.intern(r[9]),
        opp_id=None if r[10] is None else int(r[10]),
        batch=None if r[11] is None else int(r[11]),
        to_house=None if r[12] is None else int(r[12]),
        note=r[13] or "",
        source=sys.intern(r[14] or ""),
        made_for=None if r[15] is None else int(r[15]),
    )


def load_trades(
    conn: psycopg.Connection, uid: int, skus: Collection[int] | None = None
) -> list[core.Trade]:
    """All trades of a user in the order of the replay, or those of some `skus`. They come a few at
    a time, because the rows of a ledger of years take more memory than its trades."""
    query = (
        f"SELECT {TRADE_COLS} FROM trade WHERE user_id = %s"  # noqa: S608
        " AND (%s::int[] IS NULL OR sku_id = ANY(%s)) ORDER BY ts, trade_id"
    )
    some = None if skus is None else sorted(skus)
    with conn.cursor() as cur:
        return [to_trade(r) for r in cur.stream(query, (uid, some, some), size=1_000)]


def one_at_a_time[**P, R](view: Callable[P, R]) -> Callable[P, R]:
    """For a function that loads the ledger to answer something small about it. A page asks for
    several of them at once: one after the other they take as long, and the memory is needed only
    once."""

    @wraps(view)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with _one:
            return view(*args, **kwargs)

    return run


@one_at_a_time
def stock_by_use(
    conn: psycopg.Connection,
    uid: int,
    skus: Collection[int],
    use: Callable[[core.Trade], int],
    uses: int,
    since: Mapping[int, datetime],
) -> tuple[core.ByUse, core.ByUse]:
    """`core.stock_by_use` for some `skus` of a user."""
    return core.stock_by_use(load_trades(conn, uid, skus), use, uses, since)


def cut_map(conn: psycopg.Connection) -> dict[int, int]:
    return {int(h): int(c) for h, c in conn.execute("SELECT house_id, cut_bps FROM house")}


def next_batch(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT nextval('trade_batch_seq')").fetchone()
    assert row is not None
    return int(row[0])


def change(
    conn: psycopg.Connection,
    uid: int,
    *,
    add: list[NewTrade] | None = None,
    update: dict[int, core.Trade] | None = None,
    delete: set[int] | None = None,
    trades: Collection[core.Trade] | None = None,
) -> list[int]:
    """Apply a change to a user's ledger in one transaction, after replaying the whole
    ledger with it (`core.LedgerError` when it would not hold; nothing is written then).
    Returns the ids of the inserted trades. Unknown ids in `update` or `delete` raise
    `KeyError`. `trades`: the user's ledger, from a caller who took the lock and loaded it in
    this transaction, because years of trades should not be in memory twice."""
    add, update, delete = add or [], update or {}, delete or set()
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (LEDGER_LOCK, uid))
        existing = load_trades(conn, uid) if trades is None else trades
        ids = {t.trade_id for t in existing}
        unknown = (set(update) | delete) - ids
        if unknown:
            raise KeyError(min(unknown))
        cand = [update.get(t.trade_id, t) for t in existing if t.trade_id not in delete]
        cand += [replace(n.trade, trade_id=PROVISIONAL + i) for i, n in enumerate(add)]
        core.validate(cand)
        if delete:
            conn.execute(
                "DELETE FROM trade WHERE user_id = %s AND trade_id = ANY(%s)",
                (uid, sorted(delete)),
            )
        for tid, t in update.items():
            conn.execute(
                "UPDATE trade SET ts = %s, house_id = %s, sku_id = %s, side = %s, qty = %s,"
                " unit_price = %s, total = %s, cut = %s, strategy = %s, opp_id = %s,"
                " batch = %s, to_house = %s, note = %s, source = %s, made_for = %s"
                " WHERE user_id = %s AND trade_id = %s",
                (*_values(t), uid, tid),
            )
        out: list[int] = []
        for n in add:
            row = conn.execute(
                "INSERT INTO trade (ts, house_id, sku_id, side, qty, unit_price, total, cut,"
                " strategy, opp_id, batch, to_house, note, source, made_for, user_id)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " RETURNING trade_id",
                (*_values(n.trade), uid),
            ).fetchone()
            assert row is not None
            out.append(int(row[0]))
            if n.advice is not None:
                a = n.advice
                conn.execute(
                    f"INSERT INTO trade_advice (trade_id, user_id, {ADVICE_COLS})"  # noqa: S608
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        row[0],
                        uid,
                        *(a.get(c.strip()) for c in ADVICE_COLS.split(",")),
                    ),
                )
    return out


def _values(t: core.Trade) -> tuple[Any, ...]:
    return (
        t.ts,
        t.house_id,
        t.sku_id,
        t.side,
        t.qty,
        t.unit_price,
        t.total,
        t.cut,
        t.strategy,
        t.opp_id,
        t.batch,
        t.to_house,
        t.note,
        t.source,
        t.made_for,
    )


# -- wallet ------------------------------------------------------------------------------


def anchors(conn: psycopg.Connection, uid: int) -> list[core.Anchor]:
    return [
        core.Anchor(ts, int(c))
        for ts, c in conn.execute(
            "SELECT ts, copper FROM wallet_log WHERE user_id = %s ORDER BY ts", (uid,)
        )
    ]


def set_wallet(conn: psycopg.Connection, uid: int, copper: int, ts: datetime) -> None:
    conn.execute(
        "INSERT INTO wallet_log (user_id, ts, copper) VALUES (%s, %s, %s)"
        " ON CONFLICT (user_id, ts) DO UPDATE SET copper = EXCLUDED.copper",
        (uid, ts, copper),
    )


# -- prices ------------------------------------------------------------------------------


def latest_prices(
    conn: psycopg.Connection, keys: list[tuple[int, int]]
) -> dict[tuple[int, int], dict[str, Any]]:
    """`min_price` (sku_latest) and the statistics row (sku_stats) per (house, sku)."""
    if not keys:
        return {}
    houses = [h for h, _ in keys]
    skus = [s for _, s in keys]
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT k.house_id, k.sku_id, l.min_price, l.ts AS price_ts, st.fv, st.fv_cons,"
            " st.vol, st.slope_7d, st.sold_per_day, st.days_seen, st.tier, st.z,"
            " st.flags->>'regime' AS regime, st.forecast, st.seas_kind,"
            " st.seas_sell_how, st.seas_amp"
            " FROM unnest(%s::int[], %s::int[]) AS k(house_id, sku_id)"
            " LEFT JOIN sku_latest l ON l.house_id = k.house_id AND l.sku_id = k.sku_id"
            " LEFT JOIN sku_stats st ON st.house_id = k.house_id AND st.sku_id = k.sku_id",
            (houses, skus),
        ).fetchall()
    return {(int(r["house_id"]), int(r["sku_id"])): r for r in rows}


def close_min_lookup(
    conn: psycopg.Connection, houses: list[int], skus: list[int], first: date, last: date
) -> Callable[[date, int, int], int | None]:
    """`sku_day.close_min` of (day, house, sku) for these houses and skus; a day without
    a price takes the latest earlier day's (from up to `CARRY_DAYS` before `first`). The
    houses are named so that the primary key (house_id, sku_id, day) serves the query:
    without them it read all of `sku_day` (P15, X-3)."""
    series: dict[tuple[int, int], tuple[list[date], list[int]]] = {}
    if skus and houses:
        rows = conn.execute(
            "SELECT day, house_id, sku_id, close_min FROM sku_day"
            " WHERE house_id = ANY(%s) AND sku_id = ANY(%s) AND day BETWEEN %s AND %s"
            " AND close_min IS NOT NULL ORDER BY day",
            (houses, skus, first - timedelta(days=CARRY_DAYS), last),
        ).fetchall()
        for d, h, s, p in rows:
            days, prices = series.setdefault((int(h), int(s)), ([], []))
            days.append(d)
            prices.append(int(p))

    def lookup(day: date, house: int, sku: int) -> int | None:
        got = series.get((house, sku))
        if got is None:
            return None
        i = bisect_right(got[0], day) - 1
        if i < 0 or (day - got[0][i]).days > CARRY_DAYS:
            return None
        return got[1][i]

    return lookup


def item_fields(conn: psycopg.Connection, skus: list[int]) -> dict[int, dict[str, Any]]:
    """Name, quality, icon and class per sku for the pages."""
    if not skus:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT s.sku_id, i.item_id, i.name, i.quality, i.icon, i.icon_status, i.class_id,"
            " i.class_name, s.bonus_key, s.suffix_name, i.vendor_sell"
            " FROM sku s JOIN item i ON i.item_id = s.item_id WHERE s.sku_id = ANY(%s)",
            (skus,),
        ).fetchall()
    return {int(r["sku_id"]): r for r in rows}
