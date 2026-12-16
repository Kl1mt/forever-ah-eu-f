"""P08 endpoints: active opportunities and the daily plan (spec 09 section 1, spec 07).

Opportunities are read as the generation job stored them. The plan runs the allocator
on them at request time with the current budget; a partial fit is re-planned from the
current book (spec 07 section 6).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import psycopg
from fastapi import Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.api.common import JSON, ApiError
from fah.api.market import _ITEM_COLS, _st, _uid
from fah.api.routes import Conn, private
from fah.strategy import generate
from fah.strategy.allocator import allocate
from fah.strategy.settings import StrategySettings
from fah.strategy.strategies import Opportunity

STRATEGIES = ("dip", "route", "vendor", "cycle", "craft")
STALE_MINUTES = 75  # spec 07 section 7
MAX_ROWS = 1000

_OPP_COLS = (
    "o.opp_id, o.generated_at, o.snapshot_ts, o.strategy, o.buy_house, o.sell_house,"
    " o.sku_id, o.recipe_id, o.qty, o.max_buy_price, o.buy_cost, o.sell_price, o.exp_profit,"
    " o.cons_profit, o.roi, o.days_to_sell, o.confidence, o.score, o.details"
)


def snapshots(conn: psycopg.Connection, houses: tuple[int, ...]) -> list[dict[str, Any]]:
    """Newest processed snapshot per house, its age in minutes and the stale flag."""
    now = datetime.now(UTC)
    out = []
    for h in houses:
        ts = generate.newest_snapshot(conn, h)
        age = None if ts is None else (now - ts).total_seconds() / 60
        out.append(
            {
                "house_id": h,
                "ts": ts,
                "age_minutes": None if age is None else round(age, 1),
                "stale": age is None or age >= STALE_MINUTES,
            }
        )
    return out


def settings_view(s: StrategySettings) -> dict[str, Any]:
    return {
        "profile": s.profile,
        "budget": s.budget,
        "min_roi": s.min_roi,
        "tiers": list(s.tiers),
        "max_position_pct": s.max_position_pct,
        "min_profit": s.min_profit,
        "vendor_min_profit": s.vendor_min_profit,
        "home_house": s.home_house,
    }


def _rows(
    conn: psycopg.Connection,
    *,
    strategy: str | None = None,
    house: int | None = None,
    min_conf: float | None = None,
    sku: int | None = None,
    ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    where = ["o.active"]
    args: list[Any] = []
    if strategy:
        where.append("o.strategy = %s")
        args.append(strategy)
    if house is not None:
        where.append("(o.buy_house = %s OR o.sell_house = %s)")
        args += [house, house]
    if min_conf is not None:
        where.append("o.confidence >= %s")
        args.append(min_conf)
    if sku is not None:
        where.append("o.sku_id = %s")
        args.append(sku)
    if ids is not None:
        where.append("o.opp_id = ANY(%s)")
        args.append(ids)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            f"SELECT {_OPP_COLS}, {_ITEM_COLS}"  # noqa: S608 - fixed column lists
            " FROM opportunity o JOIN sku s ON s.sku_id = o.sku_id"
            " JOIN item i ON i.item_id = s.item_id"
            f" WHERE {' AND '.join(where)} ORDER BY o.score DESC, o.opp_id LIMIT {MAX_ROWS}",
            args,
        ).fetchall()
    _name_shopping(conn, rows)
    return rows


def _name_shopping(conn: psycopg.Connection, rows: list[dict[str, Any]]) -> None:
    """Craft opportunities store their shopping list by item id; add name, quality, icon
    and base sku so the pages can show and copy it."""
    lines = [s for r in rows for s in (r["details"] or {}).get("shopping") or []]
    if not lines:
        return
    with conn.cursor(row_factory=dict_row) as cur:
        found = cur.execute(
            "SELECT i.item_id, i.name, i.quality, i.icon, i.icon_status, s.sku_id"
            " FROM item i LEFT JOIN sku s ON s.item_id = i.item_id AND s.bonus_key = ''"
            " WHERE i.item_id = ANY(%s)",
            (sorted({int(x["item_id"]) for x in lines}),),
        ).fetchall()
    by_id = {int(f["item_id"]): f for f in found}
    for x in lines:
        f = by_id.get(int(x["item_id"])) or {}
        x.update({k: f.get(k) for k in ("name", "quality", "icon", "icon_status", "sku_id")})


@private.get("/opportunities")
def opportunities(
    request: Request,
    conn: Conn,
    strategy: str | None = Query(None),
    house: int | None = Query(None),
    min_conf: float | None = Query(None, ge=0, le=1),
    sku: int | None = Query(None),
) -> Response:
    """Active opportunities by score, with item fields; `strategy` one of dip, route,
    vendor, cycle, craft (or empty for all); `house` matches the buy or the sell house."""
    if strategy and strategy not in STRATEGIES:
        raise ApiError(400, f"strategy must be one of: {', '.join(STRATEGIES)}")
    houses = _st(request).settings.houses
    if house is not None and house not in houses:
        raise ApiError(400, f"house must be one of: {', '.join(map(str, houses))}")
    rows = _rows(conn, strategy=strategy, house=house, min_conf=min_conf, sku=sku)
    counts = dict(
        conn.execute(
            "SELECT strategy, count(*) FROM opportunity WHERE active GROUP BY strategy"
        ).fetchall()
    )
    return JSON(
        {
            "settings": settings_view(generate.load_settings(conn, _uid(request))),
            "snapshots": snapshots(conn, houses),
            "counts": counts,
            "rows": rows,
        }
    )


def _to_opp(r: dict[str, Any]) -> Opportunity:
    return Opportunity(
        strategy=r["strategy"],
        buy_house=r["buy_house"],
        sell_house=r["sell_house"],
        sku_id=r["sku_id"],
        qty=r["qty"],
        max_buy_price=r["max_buy_price"],
        buy_cost=r["buy_cost"],
        sell_price=r["sell_price"],
        exp_profit=r["exp_profit"],
        cons_profit=r["cons_profit"],
        roi=r["roi"],
        days_to_sell=r["days_to_sell"],
        confidence=r["confidence"],
        score=r["score"],
        details=dict(r["details"] or {}),
    )


@private.get("/plan")
def plan(request: Request, conn: Conn) -> Response:
    """The daily plan: the opportunities that fit the budget (spec 07 section 6). Craft
    opportunities (P09) share the budget and are listed under `crafts`; sells (P10) are
    empty until that phase. P09B: with the session user's budget and profile."""
    return JSON(build_plan(conn, _st(request).settings.houses, _uid(request)))


def build_plan(conn: psycopg.Connection, houses: tuple[int, ...], user_id: int) -> dict[str, Any]:
    """The plan of one user (also the admin's read-only view of it)."""
    settings = generate.load_settings(conn, user_id)
    base: dict[str, Any] = {
        "settings": settings_view(settings),
        "snapshots": snapshots(conn, houses),
        "crafts": [],
        "sells": [],
    }
    if not settings.budget:
        return {**base, "needs_budget": True, "buys": [], "totals": None, "skipped": {}}
    rows = _rows(conn)
    pairs = [(_to_opp(r), r) for r in rows]
    row_of = {id(o): r for o, r in pairs}
    classes = {r["sku_id"]: r["class_id"] for r in rows}
    now = datetime.now(UTC)

    def replan(o: Opportunity, room: int) -> Opportunity | None:
        return generate.replan(conn, o, room, settings, now)

    result = allocate([o for o, _ in pairs], settings.budget, classes.get, replan)
    buys: list[dict[str, Any]] = []
    crafts: list[dict[str, Any]] = []
    for pick in result.buys:
        o = pick.opp
        (crafts if o.strategy == "craft" else buys).append(
            {
                **row_of[id(pick.source)],
                "qty": o.qty,
                "max_buy_price": o.max_buy_price,
                "buy_cost": o.buy_cost,
                "sell_price": o.sell_price,
                "exp_profit": o.exp_profit,
                "cons_profit": o.cons_profit,
                "roi": o.roi,
                "days_to_sell": o.days_to_sell,
                "confidence": o.confidence,
                "score": o.score,
                "details": o.details,
                "replanned": pick.replanned,
            }
        )
    return {
        **base,
        "needs_budget": False,
        "buys": buys,
        "crafts": crafts,
        "totals": {
            "budget": settings.budget,
            "capital": result.capital,
            "exp_profit": result.exp_profit,
            "cons_profit": result.cons_profit,
        },
        "skipped": result.skipped,
    }
