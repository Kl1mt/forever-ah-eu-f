"""P06 endpoints: item search, market table, sku detail, history, book, houses, watchlist.

All read `sku_latest` for current figures (spec 02 section 2), `sku_hour` and `sku_day`
for history and `book_level` for the order book. Money is integer copper.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import psycopg
from fastapi import Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.analytics import seasonality as seas
from fah.analytics import stats as astats
from fah.analytics.latest import RATE_WINDOW_DAYS
from fah.api import usersettings
from fah.api.common import JSON, MAX_LIMIT, ApiError, RawBody, paged, parse_json
from fah.api.routes import Conn, PageQ, private
from fah.metadata.vendor_refuses import VENDOR_REFUSES
from fah.strategy import fees
from fah.strategy.fees import proceeds

MAX_POINTS = 2000  # spec 09 section 2: longer series are downsampled
STAT_WINDOWS = (7, 30)

_ITEM_COLS = (
    "i.item_id, i.name, i.quality, i.icon, i.icon_status, i.class_id, i.class_name,"
    " i.subclass_id, i.subclass_name, i.item_level, s.bonus_key, s.suffix_name"
)
_LATEST_COLS = (
    "l.kind, l.ts, l.min_price, l.mkt_price, l.median_price, l.qty, l.n_auctions,"
    " l.qty_5pct, l.qty_10pct, l.qty_25pct, l.mkt_24h_ago, l.mkt_7d_ago,"
    " l.covered_hours, l.sold_per_day, l.gold_per_day, l.avg_sale_price, l.sell_through"
)
_CHG = (
    "CASE WHEN l.mkt_24h_ago > 0 THEN (l.mkt_price - l.mkt_24h_ago)::float8 / l.mkt_24h_ago"
    " END AS chg_24h,"
    " CASE WHEN l.mkt_7d_ago > 0 THEN (l.mkt_price - l.mkt_7d_ago)::float8 / l.mkt_7d_ago"
    " END AS chg_7d,"
    " CASE WHEN l.sold_per_day > 0 THEN l.qty / l.sold_per_day END AS days_supply"
)
# P07 statistics (spec 06) of a market row; `sku_stats st` is LEFT JOINed, so a sku the
# statistics job has not seen yet has NULL tier and values.
_STAT_COLS = (
    "st.fv, st.fv_cons, st.vol, st.z, st.tier, st.slope_7d, st.seas_kind, st.seas_amp,"
    " st.seas_consistency, st.flags->'insufficient' AS insufficient"
)
_STAT_JOIN = "LEFT JOIN sku_stats st ON st.house_id = l.house_id AND st.sku_id = l.sku_id"
# Regime and tradable cycle as SQL, with the constants of `fah.analytics` (spec 06
# sections 2 and 4); `%(cut_min)s` = -ln(1 - cut) + margin of the house.
_REGIME_SQL = (
    "CASE WHEN st.slope_7d IS NULL THEN NULL"
    f" WHEN st.slope_7d < -{astats.REGIME_BAND} THEN 'falling'"
    f" WHEN st.slope_7d > {astats.REGIME_BAND} THEN 'rising' ELSE 'flat' END"
)
_TRADABLE_SQL = (
    "coalesce(st.seas_amp > %(cut_min)s"
    f" AND st.seas_consistency >= {seas.TRADABLE_CONSISTENCY}, false)"
)


def _st(request: Request) -> Any:
    return request.app.state


def _uid(request: Request) -> int:
    """The session user's id (P09B; `require_session` sets it on every private route)."""
    return int(request.state.user.user_id)


def _house(request: Request, conn: psycopg.Connection, house: int | None) -> int:
    """The requested house, or the user's home house. Unknown houses are a 400."""
    houses = _st(request).settings.houses
    if house is None:
        row = conn.execute(
            "SELECT value FROM user_setting WHERE user_id = %s AND key = 'home_house'",
            (_uid(request),),
        ).fetchone()
        stored = {"home_house": row[0]} if row else {}
        return int(usersettings.merged(stored, houses)["home_house"])
    if house not in houses:
        raise ApiError(400, f"house must be one of: {', '.join(map(str, houses))}")
    return house


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _is_id(q: str) -> bool:
    """A search text that is an item id: ASCII digits only. `str.isdigit` alone is true
    for "²" and "①", which `int()` refuses (an HTTP 500; P15, h2-2)."""
    return q.isascii() and q.isdigit() and len(q) < 10


def _snapshot_ts(conn: psycopg.Connection, house: int) -> datetime | None:
    row = conn.execute("SELECT max(ts) FROM snapshot WHERE house_id = %s", (house,)).fetchone()
    return row[0] if row else None


# ---------------------------------------------------------------- search


@private.get("/items/search")
def item_search(
    request: Request,
    conn: Conn,
    q: str = Query(..., min_length=1, max_length=100),
    house: int | None = Query(None),
    limit: int = Query(20, ge=1, le=50),
) -> Response:
    """Items by id (exact) or name (substring and trigram similarity). Each result
    carries the sku to open: the most listed one on the house, else the base sku. Items
    of one name are ordered by id, so a shorter list is the start of the longer one."""
    h = _house(request, conn, house)
    q = q.strip()
    if not q:
        raise ApiError(400, "q must not be blank")
    item_id = int(q) if _is_id(q) else None
    rows = conn.execute(
        """
        WITH m AS (
            SELECT i.item_id, i.name, i.quality, i.icon, i.icon_status, i.is_commodity,
                   CASE WHEN i.item_id = %(id)s THEN 3
                        WHEN lower(i.name) = lower(%(q)s) THEN 2
                        WHEN i.name ILIKE %(prefix)s THEN 1 ELSE 0 END AS rank,
                   similarity(i.name, %(q)s) AS sim
            FROM item i
            WHERE (i.item_id = %(id)s OR i.name ILIKE %(like)s OR i.name %% %(q)s)
              AND EXISTS (SELECT 1 FROM sku s WHERE s.item_id = i.item_id)
            ORDER BY rank DESC, sim DESC, i.name, i.item_id
            LIMIT %(limit)s
        )
        SELECT m.*,
               (SELECT s.sku_id FROM sku s
                LEFT JOIN sku_latest l ON l.sku_id = s.sku_id AND l.house_id = %(house)s
                WHERE s.item_id = m.item_id
                ORDER BY l.qty DESC NULLS LAST, (s.bonus_key = '') DESC, s.sku_id LIMIT 1),
               (SELECT count(*) FROM sku s WHERE s.item_id = m.item_id)
        FROM m ORDER BY m.rank DESC, m.sim DESC, m.name, m.item_id
        """,
        {
            "id": item_id,
            "q": q,
            "like": _like(q),
            "prefix": _like(q)[1:],
            "limit": limit,
            "house": h,
        },
    ).fetchall()
    items = [
        {
            "item_id": r[0],
            "name": r[1],
            "quality": r[2],
            "icon": r[3],
            "icon_status": r[4],
            "is_commodity": r[5],
            "sku_id": r[8],
            "n_skus": r[9],
        }
        for r in rows
    ]
    return JSON({"items": items, "house_id": h})


# ---------------------------------------------------------------- market table

MARKET_SORT = {
    "name": "i.name",
    "min_price": "l.min_price",
    "mkt_price": "l.mkt_price",
    "qty": "l.qty",
    "value": "(l.mkt_price * l.qty::bigint)",
    "chg_24h": "chg_24h",
    "chg_7d": "chg_7d",
    "sold_per_day": "l.sold_per_day",
    "days_supply": "days_supply",
    "quality": "i.quality",
    "item_level": "i.item_level",
    # P07: rows without the statistic sort last in both directions
    "fv": "st.fv IS NULL, st.fv",
    "z": "st.z IS NULL, st.z",
    "tier": "st.tier IS NULL, st.tier",
    "seas_amp": "st.seas_amp IS NULL, st.seas_amp",
}


def _cut_min(conn: psycopg.Connection, house: int) -> float:
    """The amplitude a tradable cycle must exceed on this house (spec 06 section 4)."""
    row = conn.execute("SELECT cut_bps FROM house WHERE house_id = %s", (house,)).fetchone()
    cut = (row[0] if row else 500) / 10000
    return seas.cut_threshold(cut) + seas.TRADABLE_MARGIN


@private.get("/market")
def market(
    request: Request,
    conn: Conn,
    page: PageQ,
    house: int | None = Query(None),
    class_: int | None = Query(None, alias="class"),
    subclass: int | None = Query(None),
    quality: int | None = Query(None, ge=0, le=9),
    q: str | None = Query(None, max_length=100),
    kind: str | None = Query(None, pattern="^(commodity|gear)$"),
    min_sold: float | None = Query(None, ge=0),
    watch: bool = Query(False),
    max_z: float | None = Query(None),
    tier: str | None = Query(None, pattern="^[ABCD]{1,4}$"),
    cycle: str | None = Query(None, pattern="^(any|daily|weekly)$"),
) -> Response:
    """Market table rows of one house from `sku_latest` (skus listed in the newest
    snapshot of their stream) with their statistics from `sku_stats`. `kind`: commodity
    or gear (the auctions stream). `max_z`: z below this; `tier`: any of these letters
    (`AB`); `cycle`: a tradable seasonal cycle (spec 06 section 4) of that kind."""
    h = _house(request, conn, house)
    cut_min = _cut_min(conn, h)
    where = ["l.house_id = %s"]
    args: list[Any] = [h]
    if class_ is not None:
        where.append("i.class_id = %s")
        args.append(class_)
    if subclass is not None:
        where.append("i.subclass_id = %s")
        args.append(subclass)
    if quality is not None:
        where.append("i.quality = %s")
        args.append(quality)
    if q and q.strip():
        qs = q.strip()
        if _is_id(qs):
            where.append("(i.item_id = %s OR i.name ILIKE %s)")
            args += [int(qs), _like(qs)]
        else:
            where.append("(i.name ILIKE %s OR s.suffix_name ILIKE %s)")
            args += [_like(qs), _like(qs)]
    if kind:
        where.append("l.kind = %s")
        args.append("commodities" if kind == "commodity" else "auctions")
    if min_sold is not None:
        where.append("l.sold_per_day >= %s")
        args.append(min_sold)
    if watch:
        where.append("w.sku_id IS NOT NULL")
    if max_z is not None:
        where.append("st.z < %s")
        args.append(max_z)
    if tier:
        where.append("st.tier = ANY(%s)")
        args.append(sorted(set(tier)))
    if cycle:
        where.append("st.seas_amp > %s AND st.seas_consistency >= %s")
        args += [cut_min, seas.TRADABLE_CONSISTENCY]
        if cycle != "any":
            where.append("st.seas_kind = %s")
            args.append(cycle)
    cond = " AND ".join(where)
    order = page.order_by(MARKET_SORT, "value")
    base = (
        "FROM sku_latest l JOIN sku s ON s.sku_id = l.sku_id"
        " JOIN item i ON i.item_id = s.item_id"
        " LEFT JOIN watchlist w ON w.sku_id = l.sku_id AND w.house_id = l.house_id"
        f" AND w.user_id = {_uid(request)} {_STAT_JOIN} WHERE {cond}"
    )
    total = conn.execute(f"SELECT count(*) {base}", args).fetchone()[0]
    tradable = _TRADABLE_SQL.replace("%(cut_min)s", "%s")
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"SELECT l.sku_id, {_ITEM_COLS}, {_LATEST_COLS}, {_CHG}, {_STAT_COLS},"
            f" {_REGIME_SQL} AS regime, {tradable} AS tradable,"
            f" w.sku_id IS NOT NULL AS watched {base}"
            f" ORDER BY {order}, l.sku_id LIMIT %s OFFSET %s",
            [cut_min, *args, page.limit, page.offset],
        ).fetchall()
    return JSON(paged(rows, total, page, house_id=h, snapshot_ts=_snapshot_ts(conn, h)))


@private.get("/market/classes")
def market_classes(request: Request, conn: Conn, house: int | None = Query(None)) -> Response:
    """Item classes and subclasses listed on the house, for the market filters."""
    h = _house(request, conn, house)
    rows = conn.execute(
        "SELECT i.class_id, i.class_name, i.subclass_id, i.subclass_name, count(*)"
        " FROM sku_latest l JOIN sku s ON s.sku_id = l.sku_id"
        " JOIN item i ON i.item_id = s.item_id"
        " WHERE l.house_id = %s AND i.class_id IS NOT NULL"
        " GROUP BY 1, 2, 3, 4 ORDER BY 2, 4",
        (h,),
    ).fetchall()
    classes: dict[int, dict[str, Any]] = {}
    for cid, cname, sid, sname, n in rows:
        c = classes.setdefault(cid, {"class_id": cid, "name": cname, "n": 0, "subclasses": []})
        c["n"] += n
        if sid is not None:
            c["subclasses"].append({"subclass_id": sid, "name": sname, "n": n})
    return JSON({"items": list(classes.values()), "house_id": h})


# ---------------------------------------------------------------- sku detail


def _sku_meta(conn: psycopg.Connection, sku_id: int) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            f"SELECT s.sku_id, {_ITEM_COLS}, i.is_commodity, i.required_level,"  # noqa: S608
            " i.inventory_type, i.vendor_sell, v.price AS vendor_buy, i.max_stack,"
            " i.is_stackable, i.source, i.status AS item_status"
            " FROM sku s JOIN item i ON i.item_id = s.item_id"
            " LEFT JOIN vendor_item v ON v.item_id = i.item_id WHERE s.sku_id = %s",
            (sku_id,),
        ).fetchone()
    if row is None:
        raise ApiError(404, f"no sku {sku_id}")
    row["vendor_refuses"] = row["item_id"] in VENDOR_REFUSES
    return row


def _latest(conn: psycopg.Connection, house: int, sku_id: int) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            f"SELECT {_LATEST_COLS}, {_CHG} FROM sku_latest l"  # noqa: S608
            " WHERE l.house_id = %s AND l.sku_id = %s",
            (house, sku_id),
        ).fetchone()


def _stream_ts(conn: psycopg.Connection, house: int, kind: str | None) -> datetime | None:
    if kind is None:
        return _snapshot_ts(conn, house)
    row = conn.execute(
        "SELECT max(ts) FROM snapshot WHERE house_id = %s AND kind = %s", (house, kind)
    ).fetchone()
    return row[0] if row else None


def _kind_of(conn: psycopg.Connection, house: int, sku_id: int) -> str | None:
    row = conn.execute(
        "SELECT sn.kind FROM sku_hour h JOIN snapshot sn ON sn.snapshot_id = h.snapshot_id"
        " WHERE h.house_id = %s AND h.sku_id = %s ORDER BY h.ts DESC LIMIT 1",
        (house, sku_id),
    ).fetchone()
    return row[0] if row else None


def _stats(
    conn: psycopg.Connection, house: int, sku_id: int, as_of: datetime
) -> list[dict[str, Any]]:
    """Sales rates (spec 04 section 6) and flow sums per window, as of `as_of`."""
    out = []
    for days in STAT_WINDOWS:
        with conn.cursor(row_factory=dict_row) as cur:
            rate = cur.execute(
                "SELECT covered_hours, sold_qty, sold_value, sold_per_day, gold_per_day,"
                " avg_sale_price, sell_through FROM sales_rates(%s, %s, %s, %s)",
                (house, as_of, days, sku_id),
            ).fetchone()
            flows = cur.execute(
                "SELECT count(*) AS n_hours, sum(sold_certain_qty) AS sold_certain_qty,"
                " sum(ambiguous_qty) AS ambiguous_qty, sum(cancelled_qty) AS cancelled_qty,"
                " sum(expired_qty) AS expired_qty, sum(new_qty) AS new_qty"
                " FROM sku_hour WHERE house_id = %s AND sku_id = %s"
                " AND ts > %s - make_interval(days => %s) AND ts <= %s",
                (house, sku_id, as_of, days, as_of),
            ).fetchone()
        rate = rate or {"covered_hours": 0.0, "sold_qty": 0, "sold_value": 0}
        out.append(
            {
                "days": days,
                **{k: rate.get(k) for k in ("covered_hours", "sold_qty", "sold_value")},
                "sold_per_day": rate.get("sold_per_day"),
                "gold_per_day": rate.get("gold_per_day"),
                "avg_sale_price": rate.get("avg_sale_price"),
                "sell_through": rate.get("sell_through"),
                "sufficient": rate.get("sold_per_day") is not None,
                **{k: (int(v) if v is not None else None) for k, v in (flows or {}).items()},
            }
        )
    return out


@private.get("/sku/{sku_id}")
def sku_detail(
    request: Request, conn: Conn, sku_id: int, house: int | None = Query(None)
) -> Response:
    h = _house(request, conn, house)
    meta = _sku_meta(conn, sku_id)
    latest = _latest(conn, h, sku_id)
    kind = latest["kind"] if latest else _kind_of(conn, h, sku_id)
    as_of = _stream_ts(conn, h, kind)
    last_seen = None
    if latest is None:
        with conn.cursor(row_factory=dict_row) as cur:
            last_seen = cur.execute(
                "SELECT ts, min_price, mkt_price, qty FROM sku_hour"
                " WHERE house_id = %s AND sku_id = %s AND qty > 0 ORDER BY ts DESC LIMIT 1",
                (h, sku_id),
            ).fetchone()
    with conn.cursor(row_factory=dict_row) as cur:
        variants = cur.execute(
            "SELECT s.sku_id, s.bonus_key, s.suffix_name, l.min_price, l.mkt_price, l.qty,"
            " l.sold_per_day FROM sku s"
            " LEFT JOIN sku_latest l ON l.sku_id = s.sku_id AND l.house_id = %s"
            " WHERE s.item_id = %s ORDER BY l.qty DESC NULLS LAST, s.suffix_name, s.sku_id",
            (h, meta["item_id"]),
        ).fetchall()
        house_row = cur.execute(
            "SELECT house_id, name, faction, cut_bps, deposit_mult FROM house WHERE house_id = %s",
            (h,),
        ).fetchone()
    watched = (
        conn.execute(
            "SELECT 1 FROM watchlist WHERE user_id = %s AND sku_id = %s AND house_id = %s",
            (_uid(request), sku_id, h),
        ).fetchone()
        is not None
    )
    return JSON(
        {
            "sku": meta,
            "house": house_row,
            "kind": kind,
            "latest": latest,
            "last_seen": last_seen,
            "stats": _stats(conn, h, sku_id, as_of) if as_of else [],
            "rate_window_days": RATE_WINDOW_DAYS,
            "variants": variants,
            "watched": watched,
            "snapshot_ts": as_of,
            "analytics": sku_analytics(conn, h, sku_id),
        }
    )


def sku_analytics(conn: psycopg.Connection, house: int, sku_id: int) -> dict[str, Any] | None:
    """The sku's `sku_stats` row (spec 06) with `regime`, `tradable` and the flags, or
    None when the statistics job has not computed it (sku not in the newest snapshot)."""
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT computed_at, as_of, fv, fv_cons, vol, z, slope_7d, slope_14d,"
            " sold_per_day, gold_per_day, sell_through, days_of_supply, avg_sale_price,"
            " days_seen, tier, seas_kind, seas_amp, seas_buy_how, seas_sell_how,"
            " seas_consistency, flags FROM sku_stats WHERE house_id = %s AND sku_id = %s",
            (house, sku_id),
        ).fetchone()
    if row is None:
        return None
    cut_min = _cut_min(conn, house)
    row["regime"] = astats.regime(row["slope_7d"])
    amp, cons = row["seas_amp"], row["seas_consistency"]
    row["tradable"] = bool(
        amp is not None and cons is not None and amp > cut_min and cons >= seas.TRADABLE_CONSISTENCY
    )
    row["tradable_min_amp"] = cut_min
    flags = row.pop("flags") or {}
    row["insufficient"] = flags.get("insufficient", [])
    row["forecast_skill"] = flags.get("forecast_skill", {})
    return row


# ---------------------------------------------------------------- history

_HOUR_FIELDS = (
    "min_price",
    "mkt_price",
    "median_price",
    "qty",
    "sold_qty",
    "expired_qty",
    "cancelled_qty",
    "ambiguous_qty",
    "new_qty",
    # the minutes the row's flows cover (the stream's previous snapshot to this one): 60
    # as a rule, 179 across the weekly maintenance, NULL with the flows on a first row.
    # The chart draws sales per hour from it (P15, B-3)
    "gap_minutes",
)


def _utc(name: str, t: datetime | None) -> datetime | None:
    """A time of the query, in UTC. A value without a zone (`2026-12-15T10:00:00`, or the
    date `2026-12-15`, which the parser reads as its midnight) is read as UTC: it was
    compared with the database's times as it came, an HTTP 500 (P15, X-4). A value with
    another offset becomes UTC too, so every time in the answer ends in `Z`."""
    if t is None:
        return None
    if t.tzinfo is None:
        return t.replace(tzinfo=UTC)
    try:
        return t.astimezone(UTC)
    except OverflowError:  # year 1 or 9999 with an offset that leaves the calendar
        raise ApiError(400, f"{name} is out of range") from None


@private.get("/sku/{sku_id}/history")
def sku_history(
    request: Request,
    conn: Conn,
    sku_id: int,
    house: int | None = Query(None),
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: Annotated[datetime | None, Query()] = None,
    res: str = Query("auto", pattern="^(auto|hour|day)$"),
) -> Response:
    """Series of the sku on one house. `hour` reads `sku_hour` and downsamples to at
    most 2,000 buckets (min of lowest prices, rounded means of the other prices and of
    quantity, sums of flows); `day` reads `sku_day` (realm days); `auto` picks `hour`
    unless the range spans more than 2,000 hours or starts before the hourly data. No
    `from` is the whole history: the hourly rows are kept about 70 days and the days for
    ever, so `auto` answers the days once `sku_day` has one from before the hourly rows
    (P15, h2-10: the chart's "All" showed the hourly rows only, and nothing at all for a
    sku whose hourly rows were gone)."""
    h = _house(request, conn, house)
    _sku_meta(conn, sku_id)
    from_, to = _utc("from", from_), _utc("to", to)
    if from_ and to and from_ >= to:
        raise ApiError(400, "from must be before to")
    first = conn.execute(
        "SELECT min(ts), max(ts) FROM sku_hour WHERE house_id = %s AND sku_id = %s",
        (h, sku_id),
    ).fetchone()
    start: datetime | None = first[0] if first else None
    lo = from_ or start
    hi = to or (first[1] if first else None)
    if res == "auto":
        res = "hour"
        before = from_ is None or start is None or from_ < start - timedelta(days=1)
        if before and _has_days(conn, h, sku_id, from_, start):
            res = "day"
        if lo and hi and (hi - lo).total_seconds() / 3600 > MAX_POINTS:
            res = "day"
    points: list[dict[str, Any]] = []
    bucket_hours = 1
    if res == "hour" and lo is not None and hi is not None:
        span = (hi - lo).total_seconds() / 3600
        bucket_hours = max(1, math.ceil(span / MAX_POINTS))
        with conn.cursor(row_factory=dict_row) as cur:
            if bucket_hours == 1:
                points = cur.execute(
                    f"SELECT ts, {', '.join(_HOUR_FIELDS)} FROM sku_hour"  # noqa: S608
                    " WHERE house_id = %s AND sku_id = %s AND ts >= %s AND ts <= %s"
                    " ORDER BY ts",
                    (h, sku_id, lo, hi),
                ).fetchall()
            else:
                points = cur.execute(
                    "SELECT date_bin(make_interval(hours => %s), ts, %s) AS ts,"
                    " min(min_price) AS min_price,"
                    " round(avg(mkt_price))::bigint AS mkt_price,"
                    " round(avg(median_price))::bigint AS median_price,"
                    " round(avg(qty))::int AS qty,"
                    " sum(sold_qty)::int AS sold_qty, sum(expired_qty)::int AS expired_qty,"
                    " sum(cancelled_qty)::int AS cancelled_qty,"
                    " sum(ambiguous_qty)::int AS ambiguous_qty, sum(new_qty)::int AS new_qty,"
                    # over the rows whose flows are in the sums, never `bucket_hours`: a
                    # sku has no row in an hour without listings and flows
                    " (sum(gap_minutes) FILTER (WHERE sold_qty IS NOT NULL))::int"
                    " AS gap_minutes"
                    " FROM sku_hour WHERE house_id = %s AND sku_id = %s"
                    " AND ts >= %s AND ts <= %s GROUP BY 1 ORDER BY 1",
                    (bucket_hours, lo, h, sku_id, lo, hi),
                ).fetchall()
    elif res == "day":
        bucket_hours = 24
        with conn.cursor(row_factory=dict_row) as cur:
            points = cur.execute(
                "SELECT (day::timestamp AT TIME ZONE 'Europe/Paris') AS ts, day,"
                " low_min AS min_price, close_mkt AS mkt_price, median_mkt AS median_price,"
                " low_mkt, high_mkt, avg_qty AS qty, sold_qty, expired_qty, cancelled_qty,"
                " new_qty FROM sku_day WHERE house_id = %s AND sku_id = %s"
                " AND (%s::timestamptz IS NULL OR day >= (%s AT TIME ZONE 'Europe/Paris')::date)"
                " AND (%s::timestamptz IS NULL OR day <= (%s AT TIME ZONE 'Europe/Paris')::date)"
                " ORDER BY day",
                (h, sku_id, from_, from_, to, to),
            ).fetchall()
        if points:  # a bound that was not given is that of the days answered
            lo = points[0]["ts"] if from_ is None else lo
            hi = points[-1]["ts"] if hi is None else hi
    return JSON(
        {
            "sku_id": sku_id,
            "house_id": h,
            "res": res,
            "bucket_hours": bucket_hours,
            "from": lo,
            "to": hi,
            "points": points,
            "snapshot_ts": _stream_ts(conn, h, _kind_of(conn, h, sku_id)),
        }
    )


def _has_days(
    conn: psycopg.Connection, house: int, sku_id: int, lo: datetime | None, hi: datetime | None
) -> bool:
    """`sku_day` has a realm day from the day of `lo` on (None: from its start) and before
    the day of `hi` (None: no end; `hi` is the first hourly row, None when there is none)."""
    row = conn.execute(
        "SELECT 1 FROM sku_day WHERE house_id = %s AND sku_id = %s"
        " AND (%s::timestamptz IS NULL"
        " OR day >= (%s::timestamptz AT TIME ZONE 'Europe/Paris')::date)"
        " AND (%s::timestamptz IS NULL"
        " OR day < (%s::timestamptz AT TIME ZONE 'Europe/Paris')::date) LIMIT 1",
        (house, sku_id, lo, lo, hi, hi),
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------- book


@private.get("/sku/{sku_id}/book")
def sku_book(
    request: Request,
    conn: Conn,
    sku_id: int,
    house: int | None = Query(None),
    limit: int = Query(50, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    sort: str | None = Query(None, pattern="^price$"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
) -> Response:
    """Price levels of the newest snapshot, cheapest first, with cumulative quantity
    and cost counted from the cheapest level (whatever `order`)."""
    h = _house(request, conn, house)
    _sku_meta(conn, sku_id)
    direction = "ASC" if order == "asc" else "DESC"
    head = conn.execute(
        "SELECT kind, count(*), coalesce(sum(qty), 0), min(unit_price) FROM book_level"
        " WHERE house_id = %s AND sku_id = %s GROUP BY kind",
        (h, sku_id),
    ).fetchone()
    with conn.cursor(row_factory=dict_row) as cur:
        levels = cur.execute(
            "SELECT unit_price, qty, n_auctions,"  # noqa: S608
            " sum(qty) OVER w AS cum_qty, sum(unit_price * qty) OVER w AS cum_cost"
            " FROM book_level WHERE house_id = %s AND sku_id = %s"
            " WINDOW w AS (ORDER BY unit_price)"
            f" ORDER BY unit_price {direction} LIMIT %s OFFSET %s",
            (h, sku_id, limit, offset),
        ).fetchall()
    for lv in levels:
        lv["cum_qty"], lv["cum_cost"] = int(lv["cum_qty"]), int(lv["cum_cost"])
    kind = head[0] if head else _kind_of(conn, h, sku_id)
    cut_row = conn.execute("SELECT cut_bps FROM house WHERE house_id = %s", (h,)).fetchone()
    cut_bps = cut_row[0] if cut_row else None
    low = head[3] if head else None
    return JSON(
        {
            "items": levels,
            "cut_bps": cut_bps,
            # the smallest price that gets back what the cheapest unit costs (spec 05 s. 2)
            "break_even": (
                fees.break_even(low, cut_bps) if low is not None and cut_bps is not None else None
            ),
            "total": head[1] if head else 0,
            "limit": limit,
            "offset": offset,
            "total_qty": int(head[2]) if head else 0,
            "min_price": head[3] if head else None,
            "house_id": h,
            "snapshot_ts": _stream_ts(conn, h, kind),
        }
    )


# ---------------------------------------------------------------- houses


@private.get("/sku/{sku_id}/houses")
def sku_houses(request: Request, conn: Conn, sku_id: int) -> Response:
    """The sku on every collected house, with lowest and market price net of that
    house's cut (spec 05 section 1, one unit)."""
    _sku_meta(conn, sku_id)
    houses = list(_st(request).settings.houses)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"SELECT h.house_id, h.name, h.faction, h.cut_bps, {_LATEST_COLS}, {_CHG}"  # noqa: S608
            " FROM house h LEFT JOIN sku_latest l ON l.house_id = h.house_id AND l.sku_id = %s"
            " WHERE h.house_id = ANY(%s) ORDER BY h.house_id",
            (sku_id, houses),
        ).fetchall()
    for r in rows:
        cut = int(r["cut_bps"])
        r["net_min_price"] = proceeds(r["min_price"], cut) if r["min_price"] is not None else None
        r["net_mkt_price"] = proceeds(r["mkt_price"], cut) if r["mkt_price"] is not None else None
    newest = [r["ts"] for r in rows if r["ts"] is not None]
    return JSON({"items": rows, "snapshot_ts": max(newest) if newest else None})


# ---------------------------------------------------------------- 7-day lines (P14)

SPARK_DAYS = 7
SPARK_BUCKET_HOURS = 4  # 42 points a week: enough for a line 96 px wide
SPARK_MAX_SKUS = 200  # one page of a table (MAX_LIMIT)


@private.get("/sparks")
def sparks(
    request: Request,
    conn: Conn,
    skus: str = Query(..., max_length=2400),
    house: int | None = Query(None),
) -> Response:
    """The small 7-day price line of each row on screen (spec 09 section 1): for every
    sku of `skus` (comma list, at most 200) the market price of the last 7 days up to the
    house's newest snapshot, from `sku_hour` in 4-hour buckets (the rounded mean, as the
    history endpoint downsamples). `series[sku_id]` is a list of `[bucket, copper]` with
    `bucket` 0..41 (bucket b ends at `from` + 4 (b + 1) hours); a sku without a priced
    hour has no entry."""
    h = _house(request, conn, house)
    try:
        ids = sorted({int(x) for x in skus.split(",") if x.strip()})
    except ValueError as exc:
        raise ApiError(400, "skus must be a comma list of sku ids") from exc
    if not ids or len(ids) > SPARK_MAX_SKUS:
        raise ApiError(400, f"skus must name 1 to {SPARK_MAX_SKUS} skus")
    hi = _snapshot_ts(conn, h)
    series: dict[str, list[list[int]]] = {}
    lo = None
    if hi is not None:
        lo = hi - timedelta(days=SPARK_DAYS)
        rows = conn.execute(
            "SELECT sku_id,"
            " ceil(extract(epoch FROM ts - %s) / %s)::int - 1 AS bucket,"
            " round(avg(mkt_price))::bigint"
            " FROM sku_hour WHERE house_id = %s AND sku_id = ANY(%s)"
            " AND ts > %s AND ts <= %s AND mkt_price IS NOT NULL"
            " GROUP BY 1, 2 ORDER BY 1, 2",
            (lo, SPARK_BUCKET_HOURS * 3600, h, ids, lo, hi),
        ).fetchall()
        for sku_id, bucket, price in rows:
            series.setdefault(str(sku_id), []).append([int(bucket), int(price)])
    return JSON(
        {
            "house_id": h,
            "days": SPARK_DAYS,
            "bucket_hours": SPARK_BUCKET_HOURS,
            "from": lo,
            "to": hi,
            "series": series,
            "snapshot_ts": hi,
        }
    )


# ---------------------------------------------------------------- watchlist

WATCH_SORT = {"added_at": "w.added_at", "name": "i.name", "house_id": "w.house_id"}


@private.get("/watchlist")
def watchlist(
    request: Request, conn: Conn, page: PageQ, house: int | None = Query(None)
) -> Response:
    where = "WHERE w.user_id = %s" + (" AND w.house_id = %s" if house is not None else "")
    args: list[Any] = [_uid(request)] + ([house] if house is not None else [])
    order = page.order_by(WATCH_SORT, "added_at")
    base = (
        "FROM watchlist w JOIN sku s ON s.sku_id = w.sku_id JOIN item i ON i.item_id = s.item_id"
        f" LEFT JOIN sku_latest l ON l.sku_id = w.sku_id AND l.house_id = w.house_id {where}"
    )
    total = conn.execute(f"SELECT count(*) {base}", args).fetchone()[0]
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"SELECT w.sku_id, w.house_id, w.note, w.added_at, {_ITEM_COLS},"
            # (sku, house) is the row's key: the sku alone ties when it is watched on two
            # houses, and the pages of a tie are not stable
            f" {_LATEST_COLS}, {_CHG} {base} ORDER BY {order}, w.sku_id, w.house_id"
            " LIMIT %s OFFSET %s",
            [*args, page.limit, page.offset],
        ).fetchall()
    return JSON(paged(rows, total, page))


@private.put("/watchlist")
def watch_add(request: Request, raw: RawBody, conn: Conn) -> Response:
    """Body `{"sku_id": n, "house_id": h (default home house), "note": "..."}`."""
    try:
        body = parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise ApiError(400, "body must be a JSON object")
    sku_id = body.get("sku_id")
    if not isinstance(sku_id, int) or isinstance(sku_id, bool):
        raise ApiError(422, "sku_id must be an integer")
    house = body.get("house_id")
    if house is not None and (not isinstance(house, int) or isinstance(house, bool)):
        raise ApiError(422, "house_id must be an integer")
    note = body.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 500):
        raise ApiError(422, "note must be a string of at most 500 characters")
    h = _house(request, conn, house)
    _sku_meta(conn, sku_id)
    conn.execute(
        "INSERT INTO watchlist (user_id, sku_id, house_id, note) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (user_id, sku_id, house_id) DO UPDATE SET note = EXCLUDED.note",
        (_uid(request), sku_id, h, note),
    )
    return JSON({"ok": True, "sku_id": sku_id, "house_id": h, "watched": True})


@private.delete("/watchlist")
def watch_remove(
    request: Request, conn: Conn, sku_id: int = Query(...), house: int | None = Query(None)
) -> Response:
    h = _house(request, conn, house)
    cur = conn.execute(
        "DELETE FROM watchlist WHERE user_id = %s AND sku_id = %s AND house_id = %s",
        (_uid(request), sku_id, h),
    )
    if cur.rowcount == 0:
        raise ApiError(404, f"sku {sku_id} is not on the watchlist of house {h}")
    return JSON({"ok": True, "sku_id": sku_id, "house_id": h, "watched": False})
