"""The crafting calculation job (spec 08 sections 3 and 4; P09 task 6).

After each snapshot of the home house: load every calculable recipe, the house's books,
vendor prices and product statistics once, evaluate all recipes in one pass, replace the
house's `craft_calc` rows and its `craft` opportunities.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from fah.api.usersettings import professions_of
from fah.db import users
from fah.db.jobs import job
from fah.strategy import crafting as cr
from fah.strategy.generate import load_houses, load_settings, load_stats, newest_snapshot
from fah.strategy.planner import Book, House, SellStats

ALL_TIERS = ("A", "B", "C", "D")


CRAFT_LOCK = 0x0C4AF7  # advisory lock class for writing one house's craft_calc

# Settings whose change makes the API recalculate at once instead of at the next snapshot.
RECALC_KEYS = frozenset({"characters", "allow_subcraft", "cooldowns_ready"})


@dataclass
class CraftSettings:
    professions: dict[int, int | None] = field(default_factory=dict)  # id -> skill or None
    allow_subcraft: bool = True
    cooldowns_ready: bool = False  # sub-craft through cooldown recipes (up to their cap)
    # profession -> the skill of each character with it (None: not entered)
    skills: dict[int, list[int | None]] = field(default_factory=dict)

    def able(self, r: cr.RecipeDef) -> int:
        """Characters able to craft `r` (spec 08 section 2b)."""
        return cr.able_characters(r.required_skill, self.skills.get(r.profession_id, []))

    def able_for(self, profession_id: int, required: int | None) -> bool | None:
        """Can a character craft a recipe needing `required`? None: no character has
        the profession."""
        skills = self.skills.get(profession_id)
        if not skills:
            return None
        return cr.able_characters(required, skills) > 0


def load_craft_settings(conn: psycopg.Connection, user_id: int | None = None) -> CraftSettings:
    """The user's characters and sourcing switches (P09B: per user). No `user_id`: the
    user the shared job runs for (the first admin)."""
    uid = users.generation_user_id(conn) if user_id is None else user_id
    rows: dict[str, Any] = {} if uid is None else users.stored_settings(conn, uid)
    chars = rows.get("characters")
    profs = {p["id"]: p["skill"] for p in professions_of(chars)}
    skills: dict[int, list[int | None]] = {}
    for c in chars if isinstance(chars, list) else []:
        best: dict[int, int | None] = {}
        for p in c.get("professions") or []:
            if not isinstance(p, dict) or not isinstance(p.get("id"), int):
                continue
            s = p.get("skill") if isinstance(p.get("skill"), int) else None
            old = best.get(p["id"])
            best[p["id"]] = s if old is None else (old if s is None else max(old, s))
        for pid, s in best.items():
            skills.setdefault(pid, []).append(s)
    return CraftSettings(
        profs,
        bool(rows.get("allow_subcraft", True)),
        rows.get("cooldowns_ready") is True,
        skills,
    )


def load_recipes(conn: psycopg.Connection) -> list[cr.RecipeDef]:
    reagents: dict[int, list[tuple[int, int]]] = {}
    for rid, item, qty in conn.execute(
        "SELECT recipe_id, item_id, qty FROM recipe_reagent ORDER BY recipe_id, item_id"
    ).fetchall():
        reagents.setdefault(int(rid), []).append((int(item), int(qty)))
    return [
        cr.RecipeDef(
            recipe_id=int(rid),
            profession_id=int(pid),
            name=str(name),
            product=int(prod),
            yield_min=float(lo),
            yield_max=float(hi),
            reagents=tuple(reagents.get(int(rid), ())),
            cooldown_s=cd,
            flags=tuple(flags or ()),
            required_skill=req,
        )
        for rid, pid, name, prod, lo, hi, cd, flags, req in conn.execute(
            "SELECT r.recipe_id, r.profession_id, r.name, r.crafted_item_id, r.yield_min,"
            " r.yield_max, r.cooldown_s, r.flags, s.required_skill"
            " FROM recipe r LEFT JOIN recipe_skill s USING (recipe_id)"
            " WHERE r.status = 'ok' ORDER BY r.recipe_id"
        ).fetchall()
    ]


@dataclass
class HouseInputs:
    house: House
    books: dict[int, Book]  # by item id (base sku)
    vendor: dict[int, int]
    stats: dict[int, SellStats]  # by item id (base sku)
    vendor_sell: dict[int, int | None]  # by item id
    sku_of: dict[int, int]  # item id -> base sku id


def load_inputs(
    conn: psycopg.Connection, house: House, items: set[int], now: datetime
) -> HouseInputs:
    ids = sorted(items)
    sku_of = {
        int(i): int(s)
        for i, s in conn.execute(
            "SELECT item_id, sku_id FROM sku WHERE bonus_key = '' AND item_id = ANY(%s)", (ids,)
        ).fetchall()
    }
    item_of = {s: i for i, s in sku_of.items()}
    books: dict[int, list[tuple[int, int]]] = {}
    for sku, price, qty in conn.execute(
        "SELECT sku_id, unit_price, qty FROM book_level WHERE house_id = %s"
        " AND sku_id = ANY(%s) ORDER BY sku_id, unit_price",
        (house.house_id, sorted(item_of)),
    ).fetchall():
        books.setdefault(item_of[int(sku)], []).append((int(price), int(qty)))
    settings = replace(load_settings(conn), tiers=ALL_TIERS)
    by_sku, _ = load_stats(conn, house, settings, now, sorted(item_of))
    vendor = {int(i): int(p) for i, p in conn.execute("SELECT item_id, price FROM vendor_item")}
    vendor_sell = {
        int(i): (None if v is None else int(v))
        for i, v in conn.execute(
            "SELECT item_id, vendor_sell FROM item WHERE item_id = ANY(%s)", (ids,)
        ).fetchall()
    }
    return HouseInputs(
        house=house,
        books=dict(books),
        vendor=vendor,
        stats={item_of[s]: st for s, st in by_sku.items()},
        vendor_sell=vendor_sell,
        sku_of=sku_of,
    )


@dataclass
class Result:
    calcs: list[cr.CraftCalc]
    opportunities: list[tuple[cr.CraftOpportunity, dict[str, Any]]]
    counts: Counter[str]


def calc_details(calc: cr.CraftCalc, r: cr.RecipeDef, inp: HouseInputs) -> dict[str, Any]:
    st = inp.stats.get(r.product)
    sale = calc.sale
    return {
        "product": {
            "item_id": r.product,
            "sku_id": inp.sku_of.get(r.product),
            "price": calc.sell_price,
            "fv": st.fv if st else None,
            "tier": st.tier if st else None,
            "sold_per_day": st.sold_per_day if st else None,
            "units": calc.units_best,
            "vendor_sell": inp.vendor_sell.get(r.product),
        },
        "reagents": [cr.part_json(p) for p in calc.parts],
        "shopping": cr.shopping_list(calc.parts),
        "sale": None
        if sale is None
        else {
            "duration": sale.duration,
            "q": sale.q,
            "days_to_sell": sale.days_to_sell,
            "deposit": sale.deposit,
            "net_revenue": sale.net_revenue,
        },
        "curve": [list(c) for c in calc.curve],
        "stop": calc.stop,
        "flags": list(calc.flags),
        "yield": [r.yield_min, r.yield_max],
        "cooldown_s": r.cooldown_s,
        **calc.details,
    }


def calculate(
    recipes: list[cr.RecipeDef], inp: HouseInputs, cs: CraftSettings, settings: Any
) -> Result:
    """Pure: every recipe on one house."""
    makers: dict[int, list[cr.RecipeDef]] = {}
    for r in recipes:
        if r.profession_id in cs.professions and cs.able(r) > 0:
            makers.setdefault(r.product, []).append(r)

    def cap(r: cr.RecipeDef) -> int | None:
        return cr.cooldown_cap(r.cooldown_s, cs.able(r), settings.horizon_days)

    limits: dict[int, int] = {}
    if cs.cooldowns_ready:
        for rs in makers.values():
            for r in rs:
                c = cap(r)
                if c is not None:
                    limits[r.recipe_id] = c
    market = cr.Market(
        books=inp.books,
        vendor=inp.vendor,
        makers=makers,
        allow_subcraft=cs.allow_subcraft,
        craft_limit=limits,
    )
    calcs: list[cr.CraftCalc] = []
    opps: list[tuple[cr.CraftOpportunity, dict[str, Any]]] = []
    counts: Counter[str] = Counter()
    for r in recipes:
        book = inp.books.get(r.product, [])
        stats = inp.stats.get(r.product)
        vs = inp.vendor_sell.get(r.product)
        calc = cr.evaluate(
            r,
            market,
            house=inp.house,
            product_book=book,
            stats=stats,
            vendor_sell=vs,
            settings=settings,
            max_crafts=cap(r),
        )
        details = calc_details(calc, r, inp)
        details["today"] = cr.today_estimate(
            calc.cost_one, book, r.expected_yield, inp.house.cut_bps, settings.undercut
        )
        calc = replace(calc, details=details)
        calcs.append(calc)
        counts[calc.stop or "?"] += 1
        if stats is None or r.product not in inp.sku_of:
            continue
        opp = cr.craft_opportunity(
            calc,
            house=inp.house,
            product_book=book,
            stats=stats,
            vendor_sell=vs,
            settings=settings,
        )
        if opp is None:
            continue
        if not opp.emit:
            for f in opp.fail:
                counts[f"reject: {f}"] += 1
            continue
        if cs.professions and r.profession_id not in cs.professions:
            counts["reject: profession not set"] += 1
            continue
        if cs.professions and cs.able(r) == 0:
            counts["reject: skill too low"] += 1
            continue
        opps.append((opp, calc.details))
    return Result(calcs, opps, counts)


def write(
    conn: psycopg.Connection,
    house_id: int,
    snapshot_ts: datetime,
    now: datetime,
    res: Result,
    recipes: dict[int, cr.RecipeDef],
    sku_of: dict[int, int],
) -> None:
    with conn.transaction(), conn.cursor() as cur:
        # The worker and a settings save (API) may both recalculate; one writer at a time.
        cur.execute("SELECT pg_advisory_xact_lock(%s, %s)", (CRAFT_LOCK, house_id))
        cur.execute("DELETE FROM craft_calc WHERE house_id = %s", (house_id,))
        cur.executemany(
            "INSERT INTO craft_calc (house_id, recipe_id, computed_at, cost_one, revenue_one,"
            " profit_one, best_qty, profit_total, profit_per_day, complete, details)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    house_id,
                    c.recipe_id,
                    now,
                    c.cost_one,
                    c.revenue_one,
                    c.profit_one,
                    c.best_qty,
                    c.profit_total,
                    c.profit_per_day,
                    c.complete,
                    Jsonb(c.details),
                )
                for c in res.calcs
            ],
        )
        cur.execute(
            "UPDATE opportunity SET active = false WHERE active AND strategy = 'craft'"
            " AND buy_house = %s",
            (house_id,),
        )
        rows = []
        for o, d in res.opportunities:
            r = recipes[o.recipe_id]
            limit = max((s["limit"] or 0 for s in d["shopping"]), default=0)
            rows.append(
                (
                    now,
                    snapshot_ts,
                    house_id,
                    house_id,
                    sku_of[r.product],
                    o.recipe_id,
                    o.qty,
                    limit,
                    o.buy_cost,
                    o.sell_price,
                    o.exp_profit,
                    o.cons_profit,
                    o.roi,
                    o.days_to_sell,
                    o.confidence,
                    o.score,
                    Jsonb(
                        {
                            "recipe": r.name,
                            "units": d["product"]["units"],
                            "duration": (d["sale"] or {}).get("duration"),
                            "q": (d["sale"] or {}).get("q"),
                            "deposit": (d["sale"] or {}).get("deposit"),
                            "s_cons": o.s_cons,
                            "cost_cons": o.cost_cons,
                            "fv": d["product"]["fv"],
                            "sold_per_day": d["product"]["sold_per_day"],
                            "shopping": d["shopping"],
                            "flags": d["flags"],
                        }
                    ),
                )
            )
        cur.executemany(
            "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
            " sku_id, recipe_id, qty, max_buy_price, buy_cost, sell_price, exp_profit,"
            " cons_profit, roi, days_to_sell, confidence, score, details)"
            " VALUES (%s, %s, 'craft', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
            " %s)",
            rows,
        )


def run_house(
    conn: psycopg.Connection, house_id: int, now: datetime | None = None
) -> dict[str, Any]:
    t0 = time.perf_counter()
    now = now or datetime.now(UTC)
    snap = newest_snapshot(conn, house_id)
    detail: dict[str, Any] = {"house": house_id, "snapshot_ts": snap.isoformat() if snap else None}
    houses = load_houses(conn)
    if snap is None or house_id not in houses:
        return detail
    settings = load_settings(conn)
    cs = load_craft_settings(conn)
    recipes = load_recipes(conn)
    items = {r.product for r in recipes} | {i for r in recipes for i, _ in r.reagents}
    inp = load_inputs(conn, houses[house_id][0], items, now)
    t_load = time.perf_counter()
    res = calculate(recipes, inp, cs, settings)
    t_calc = time.perf_counter()
    write(conn, house_id, snap, now, res, {r.recipe_id: r for r in recipes}, inp.sku_of)
    t_write = time.perf_counter()
    detail.update(
        {
            "recipes": len(recipes),
            "profitable": sum(1 for c in res.calcs if c.best_qty > 0),
            "emitted": len(res.opportunities),
            "stops": dict(res.counts.most_common(12)),
            "seconds": {
                "load": round(t_load - t0, 2),
                "calculate": round(t_calc - t_load, 2),
                "write": round(t_write - t_calc, 2),
            },
        }
    )
    return detail


def craft_due(conn: psycopg.Connection, house_id: int) -> bool:
    snap = newest_snapshot(conn, house_id)
    if snap is None:
        return False
    row = conn.execute(
        "SELECT max((detail->>'snapshot_ts')::timestamptz) FROM job_run"
        " WHERE job = 'crafting' AND status = 'ok' AND (detail->>'house')::int = %s",
        (house_id,),
    ).fetchone()
    return row is None or row[0] is None or snap > row[0]


def run_crafting(conn: psycopg.Connection, house_id: int, *, force: bool = False) -> None:
    """The worker's job after opportunity generation, home house only."""
    if not force and not craft_due(conn, house_id):
        return
    if conn.execute("SELECT 1 FROM recipe WHERE status = 'ok' LIMIT 1").fetchone() is None:
        return
    with job(conn, "crafting") as jr:
        jr.detail = {"house": house_id}
        jr.detail.update(run_house(conn, house_id))
