"""P09 endpoints: the recipe table, recipe detail and an item's recipes (spec 08 section 5).

Rows are read as the crafting job stored them in `craft_calc`; names and icons are
joined here. Recipes the job does not calculate (no product, services) are not listed.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Annotated, Any

import psycopg
from fastapi import Path, Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.api.common import JSON, ApiError
from fah.api.market import _house, _like, _st, _uid
from fah.api.opportunities import _OPP_COLS, _numbers, _to_opp, cooldown_view, other_plans
from fah.api.routes import Conn, private
from fah.strategy import cooldowns, craft_job, generate, personal
from fah.strategy.allocator import cooldown_key

RECIPE_CLASS = 9  # item class "Recipe"
PAYBACK_PREFIXES = ("Recipe", "Plans", "Pattern", "Schematic", "Formula", "Manual")
# what the recipe page shows of the recipe's opportunity, beside its shopping list
_OPP_KEYS = ("opp_id", "qty", "buy_cost", "sell_price", "exp_profit", "cons_profit", "roi",
             "days_to_sell", "confidence", "score")  # fmt: skip

_ITEM = (
    "{a}.name AS {p}name, {a}.quality AS {p}quality, {a}.icon AS {p}icon,"
    " {a}.icon_status AS {p}icon_status"
)


def _able(rows: list[dict[str, Any]], cs: craft_job.CraftSettings) -> list[dict[str, Any]]:
    """Add `able` to rows with `profession_id` and `required_skill` (spec 08 section 2b)."""
    for row in rows:
        row["able"] = cs.able_for(int(row["profession_id"]), row["required_skill"])
    return rows


def _professions(conn: psycopg.Connection) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "SELECT p.profession_id, p.name,"
            " count(r.*) FILTER (WHERE r.status = 'ok') AS recipes"
            " FROM profession p LEFT JOIN recipe r USING (profession_id)"
            " GROUP BY p.profession_id, p.name ORDER BY p.name"
        ).fetchall()


@private.get("/crafting")
def crafting(
    request: Request,
    conn: Conn,
    house: int | None = Query(None),
    profession: int | None = Query(None),
    mine: bool = Query(False),
    profitable: bool = Query(False),
    min_sold: float | None = Query(None, ge=0),
    q: str | None = Query(None, max_length=100),
    basis: str = Query("fair", pattern="^(fair|today)$"),
) -> Response:
    """The recipe table of one house (default the home house). `basis=today` filters
    `profitable` and sorts by the estimate at today's lowest listing (spec 08 section 3a)
    instead of the history-based figures."""
    h = _house(request, conn, house)
    cs = craft_job.load_craft_settings(conn, _uid(request), h)
    owner = craft_job.craft_owner(cs, _uid(request))
    where = ["c.house_id = %s", "c.user_id = %s"]
    args: list[Any] = [h, owner]
    mine_ids = cs.professions
    if profession is not None:
        where.append("r.profession_id = %s")
        args.append(profession)
    today_profit = "(c.details->'today'->>'profit_one')::bigint"
    if profitable:
        where.append(f"{today_profit} > 0" if basis == "today" else "c.best_qty > 0")
    if min_sold is not None:
        where.append("(c.details->'product'->>'sold_per_day')::float8 >= %s")
        args.append(min_sold)
    if q:
        where.append("(r.name ILIKE %s OR i.name ILIKE %s)")
        args += [_like(q), _like(q)]  # the typed text, `%` and `_` included (as on Market)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT r.recipe_id, r.name AS recipe, r.profession_id, p.name AS profession,"  # noqa: S608
            " r.category, r.cooldown_s, r.yield_min, r.yield_max, r.crafted_item_id AS item_id,"
            f" {_ITEM.format(a='i', p='')}, s.sku_id, rs.required_skill,"
            " c.computed_at, c.cost_one, c.revenue_one, c.profit_one, c.best_qty,"
            " c.profit_total, c.profit_per_day, c.complete,"
            " (c.details->'product'->>'price')::bigint AS sell_price,"
            " (c.details->'product'->>'sold_per_day')::float8 AS sold_per_day,"
            " c.details->'product'->>'tier' AS tier,"
            " c.details->'flags' AS flags,"
            " (c.details->'today'->>'price')::bigint AS today_price,"
            " (c.details->'today'->>'revenue_one')::bigint AS today_revenue,"
            f" {today_profit} AS today_profit"
            " FROM craft_calc c JOIN recipe r USING (recipe_id)"
            " JOIN profession p USING (profession_id)"
            " LEFT JOIN item i ON i.item_id = r.crafted_item_id"
            " LEFT JOIN sku s ON s.item_id = r.crafted_item_id AND s.bonus_key = ''"
            " LEFT JOIN recipe_skill rs USING (recipe_id)"
            f" WHERE {' AND '.join(where)} ORDER BY "
            + (
                f"{today_profit} DESC NULLS LAST, r.name"
                if basis == "today"
                else "c.profit_total DESC NULLS LAST, c.profit_one DESC NULLS LAST, r.name"
            ),
            args,
        ).fetchall()
    computed = max((r["computed_at"] for r in rows), default=None)
    rows = _able(rows, cs)
    others = other_plans(conn, _st(request).settings.houses, _uid(request))
    for r in rows:
        r["others"] = others.get(("craft", h, h, r["sku_id"], r["recipe_id"]), 0)
    if mine:  # recipes a character of the user can craft
        rows = [r for r in rows if r["able"]]
    return JSON(
        {
            "house": h,
            "computed_at": computed,
            "professions": _professions(conn),
            "mine": [{"id": k, "skill": v} for k, v in mine_ids.items()],
            "snapshot": generate.complete_to(conn, h),
            "rows": rows,
        }
    )


def _items(conn: psycopg.Connection, ids: set[int], house: int) -> dict[int, dict[str, Any]]:
    """Name, icon, quality, base sku, lowest price on the house and vendor price."""
    if not ids:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT i.item_id, i.name, i.quality, i.icon, i.icon_status, i.vendor_sell,"
            " s.sku_id, v.price AS vendor_price,"
            " (SELECT min(b.unit_price) FROM book_level b"
            "   WHERE b.house_id = %s AND b.sku_id = s.sku_id) AS min_price,"
            " (SELECT sum(b.qty)::bigint FROM book_level b"
            "   WHERE b.house_id = %s AND b.sku_id = s.sku_id) AS listed"
            " FROM item i LEFT JOIN sku s ON s.item_id = i.item_id AND s.bonus_key = ''"
            " LEFT JOIN vendor_item v ON v.item_id = i.item_id"
            " WHERE i.item_id = ANY(%s)",
            (house, house, sorted(ids)),
        ).fetchall()
    return {int(r["item_id"]): r for r in rows}


def _tree_items(parts: list[dict[str, Any]], into: set[int]) -> None:
    for p in parts:
        into.add(int(p["item_id"]))
        _tree_items(p.get("parts") or [], into)


def payback(
    conn: psycopg.Connection, name: str, house: int, profit_one: int | None
) -> dict[str, Any] | None:
    """The recipe item (`<Prefix>: <recipe name>`, class Recipe) listed on the house: its
    lowest price and the crafts it takes to pay it back (spec 08 section 5). Names are
    compared as in the view `recipe_skill` (spec 08 section 2b)."""
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT i.item_id, i.name, i.quality, i.icon, i.icon_status, s.sku_id,"
            " min(b.unit_price) AS min_price"
            " FROM item i JOIN sku s ON s.item_id = i.item_id AND s.bonus_key = ''"
            " JOIN book_level b ON b.sku_id = s.sku_id AND b.house_id = %s"
            " WHERE i.class_id = %s AND split_part(i.name, ': ', 1) = ANY(%s)"
            " AND taught_name(i.name) = plain_name(%s)"
            " GROUP BY i.item_id, s.sku_id ORDER BY min(b.unit_price) LIMIT 1",
            (house, RECIPE_CLASS, list(PAYBACK_PREFIXES), name),
        ).fetchone()
    if row is None:
        return None
    crafts = None
    if profit_one is not None and profit_one > 0:
        crafts = math.ceil(row["min_price"] / profit_one)
    return {**row, "crafts_to_pay_back": crafts}


@private.get("/recipes/{recipe_id}")
def recipe_detail(
    request: Request, conn: Conn, recipe_id: int, house: int | None = Query(None)
) -> Response:
    """One recipe on one house: product, reagents with sources and the make-or-buy
    comparison, cost curve, shopping list, recipe-item payback."""
    h = _house(request, conn, house)
    cs = craft_job.load_craft_settings(conn, _uid(request), h)
    owner = craft_job.craft_owner(cs, _uid(request))
    with conn.cursor(row_factory=dict_row) as cur:
        r = cur.execute(
            "SELECT r.recipe_id, r.name, r.profession_id, p.name AS profession, r.tier,"
            " r.category, r.crafted_item_id, r.yield_min, r.yield_max, r.cooldown_s,"
            " r.source, r.status, r.product_by, r.flags, rs.required_skill"
            " FROM recipe r JOIN profession p USING (profession_id)"
            " LEFT JOIN recipe_skill rs USING (recipe_id) WHERE r.recipe_id = %s",
            (recipe_id,),
        ).fetchone()
        if r is None:
            raise ApiError(404, "no such recipe")
        reagents = cur.execute(
            "SELECT item_id, qty FROM recipe_reagent WHERE recipe_id = %s ORDER BY item_id",
            (recipe_id,),
        ).fetchall()
        calc = cur.execute(
            "SELECT computed_at, cost_one, revenue_one, profit_one, best_qty, profit_total,"
            " profit_per_day, complete, details FROM craft_calc"
            " WHERE house_id = %s AND recipe_id = %s AND user_id = %s",
            (h, recipe_id, owner),
        ).fetchone()
        opp = cur.execute(
            f"SELECT {_OPP_COLS} FROM opportunity o"  # noqa: S608 - a fixed column list
            " WHERE o.active AND o.strategy = 'craft' AND o.recipe_id = %s AND o.buy_house = %s"
            " AND o.user_id = %s",
            (recipe_id, h, owner),
        ).fetchone()
        makers = cur.execute(
            "SELECT r.crafted_item_id AS item_id, r.recipe_id, r.name, p.name AS profession"
            " FROM recipe r JOIN profession p USING (profession_id)"
            " WHERE r.status = 'ok' AND r.crafted_item_id = ANY(%s) ORDER BY r.name",
            ([g["item_id"] for g in reagents],),
        ).fetchall()
    # The job emits with the most permissive profile; the page keeps the opportunity by
    # the rule of the feed and the plan (spec 08 section 4).
    cooldown = None
    if opp is not None:
        settings = generate.load_settings(conn, _uid(request))
        fits = personal.craft_for(_to_opp(opp), (opp["details"] or {}).get("tier"), settings)
        if fits and cooldown_key(fits) is not None:
            days = settings.horizon_days
            done = cooldowns.load(conn, _uid(request), h, datetime.now(UTC), days)
            cooldown, fits = cooldown_view(fits, done, days)
        opp = fits and {**opp, **_numbers(fits)}
    ids = {int(g["item_id"]) for g in reagents}
    if r["crafted_item_id"] is not None:
        ids.add(int(r["crafted_item_id"]))
    if calc is not None:
        _tree_items(calc["details"].get("reagents") or [], ids)
    items = _items(conn, ids, h)
    by_item: dict[int, list[dict[str, Any]]] = {}
    for m in makers:
        by_item.setdefault(int(m["item_id"]), []).append(m)
    return JSON(
        {
            "house": h,
            "recipe": r,
            "reagents": [
                {
                    **g,
                    "item": items.get(int(g["item_id"])),
                    "made_by": by_item.get(g["item_id"], []),
                }
                for g in reagents
            ],
            "product": items.get(int(r["crafted_item_id"])) if r["crafted_item_id"] else None,
            "items": {str(k): v for k, v in items.items()},
            "calc": calc,
            "opportunity": opp
            and {**{k: opp[k] for k in _OPP_KEYS}, "shopping": opp["details"]["shopping"]},
            "cooldown": cooldown,
            "payback": payback(conn, r["name"], h, calc["profit_one"] if calc else None),
            "mine": r["profession_id"] in cs.professions,
            "able": cs.able_for(int(r["profession_id"]), r["required_skill"]),
        }
    )


@private.get("/items/{item_id}/recipes")
def item_recipes(
    request: Request,
    conn: Conn,
    item_id: Annotated[int, Path(ge=1, le=2_147_483_647)],
    house: int | None = Query(None),
) -> Response:
    """Recipes that make the item and recipes that use it, with their numbers on the
    house (Item page, spec 08 section 5). The id is echoed without a lookup, so it is
    bounded here: an id over 64 bits could not be written as JSON (P15, h2-5)."""
    h = _house(request, conn, house)
    owner = craft_job.craft_owner(
        craft_job.load_craft_settings(conn, _uid(request), h), _uid(request)
    )
    sql = (
        "SELECT r.recipe_id, r.name, p.name AS profession, r.profession_id,"  # noqa: S608
        " r.crafted_item_id, {qty}, c.cost_one, c.profit_one, c.best_qty, c.profit_total,"
        " c.details->'flags' AS flags, "
        + _ITEM.format(a="i", p="product_")
        + " FROM recipe r JOIN profession p USING (profession_id)"
        " {join}"
        " LEFT JOIN item i ON i.item_id = r.crafted_item_id"
        " LEFT JOIN craft_calc c ON c.recipe_id = r.recipe_id AND c.house_id = %s"
        " AND c.user_id = %s"
        " WHERE r.status = 'ok' AND {where} ORDER BY c.profit_total DESC NULLS LAST, r.name"
        " LIMIT 200"
    )
    with conn.cursor(row_factory=dict_row) as cur:
        made_by = cur.execute(
            sql.format(qty="NULL::int AS qty", join="", where="r.crafted_item_id = %s"),
            (h, owner, item_id),
        ).fetchall()
        used_in = cur.execute(
            sql.format(
                qty="g.qty",
                join="JOIN recipe_reagent g ON g.recipe_id = r.recipe_id",
                where="g.item_id = %s",
            ),
            (h, owner, item_id),
        ).fetchall()
    return JSON(
        {
            "house": h,
            "item_id": item_id,
            "made_by": made_by,
            "used_in": used_in,
            "teaches": teaches(conn, item_id, h, owner),
        }
    )


def teaches(
    conn: psycopg.Connection, item_id: int, house: int, owner: int = craft_job.SHARED
) -> list[dict[str, Any]]:
    """For a recipe item (class Recipe, `<Prefix>: <recipe name>`): the recipes it teaches,
    its lowest price on the house and the crafts it takes to pay it back (spec 08
    section 5)."""
    with conn.cursor(row_factory=dict_row) as cur:
        it = cur.execute(
            "SELECT i.name, (SELECT min(b.unit_price) FROM book_level b JOIN sku s"
            "  ON s.sku_id = b.sku_id AND s.bonus_key = ''"
            "  WHERE b.house_id = %s AND s.item_id = i.item_id) AS min_price"
            " FROM item i WHERE i.item_id = %s AND i.class_id = %s",
            (house, item_id, RECIPE_CLASS),
        ).fetchone()
        if it is None or not it["name"]:
            return []
        prefix, sep, _ = str(it["name"]).partition(": ")
        if not sep or prefix not in PAYBACK_PREFIXES:
            return []
        rows = cur.execute(
            "SELECT r.recipe_id, r.name, p.name AS profession, c.profit_one"
            " FROM recipe r JOIN profession p USING (profession_id)"
            " LEFT JOIN craft_calc c ON c.recipe_id = r.recipe_id AND c.house_id = %s"
            " AND c.user_id = %s"
            " WHERE r.status = 'ok' AND plain_name(r.name) = taught_name(%s) ORDER BY r.recipe_id",
            (house, owner, it["name"]),
        ).fetchall()
    price = it["min_price"]
    for r in rows:
        p1 = r["profit_one"]
        r["min_price"] = price
        r["crafts_to_pay_back"] = (
            math.ceil(price / p1) if price is not None and p1 is not None and p1 > 0 else None
        )
    return rows
