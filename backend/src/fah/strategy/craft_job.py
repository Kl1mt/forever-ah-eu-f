"""The crafting calculation job (spec 08 sections 3 and 4; P09 task 6; per user in P09B).

After each snapshot of a home house: load every calculable recipe, the house's books,
vendor prices and product statistics once, then evaluate all recipes once per crafting
owner (a user with professions whose home house it is; owner 0 is the shared run of the
users without professions, which has no sub-crafts) and replace that owner's
`craft_calc` rows and `craft` opportunities on the house. Users whose characters and
sourcing switches are the same share one evaluation. Craft opportunities are emitted
with the most permissive profile; the API filters them per user (spec 08 section 4).
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from fah.api.usersettings import crafters, professions_of
from fah.db import users
from fah.db.jobs import job
from fah.metadata.recipes import cooldown_groups
from fah.strategy import crafting as cr
from fah.strategy.generate import (
    blackwater,
    carry_first_seen,
    home_houses,
    load_houses,
    load_settings,
    load_stats,
    profile_settings,
    run_detail,
    unseen_streams,
)
from fah.strategy.planner import Book, House, SellStats
from fah.strategy.strategies import VENDOR_SOLD

ALL_TIERS = ("A", "B", "C", "D")


CRAFT_LOCK = 0x0C4AF7  # advisory lock class for writing one house's craft_calc

# Settings whose change makes the API recalculate at once instead of at the next snapshot.
RECALC_KEYS = frozenset({"characters", "allow_subcraft", "cooldowns_ready", "home_house"})
SHARED = 0  # the crafting owner of every user without professions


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

    def fingerprint(self) -> tuple[Any, ...]:
        """Equal for settings that give the same calculation."""
        return (
            tuple(sorted(self.professions.items(), key=lambda kv: kv[0])),
            self.allow_subcraft,
            self.cooldowns_ready,
            tuple(sorted((k, tuple(sorted(v, key=_skill_key))) for k, v in self.skills.items())),
        )


def _skill_key(s: int | None) -> int:
    return -1 if s is None else s


def load_craft_settings(
    conn: psycopg.Connection, user_id: int, house: int | None = None
) -> CraftSettings:
    """The user's sourcing switches and the characters who craft for `house` (default the
    home house; P09B: per user)."""
    rows: dict[str, Any] = users.stored_settings(conn, user_id)
    if house is None:
        house = load_settings(conn, user_id).home_house
    chars = crafters(rows.get("characters"), house, blackwater(load_houses(conn)))
    profs = {p["id"]: p["skill"] for p in professions_of(chars)}
    skills: dict[int, list[int | None]] = {}
    for c in chars:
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


def craft_owner(cs: CraftSettings, user_id: int) -> int:
    """Whose `craft_calc` rows a user reads: their own with professions on the house, else
    the shared run's."""
    return user_id if cs.professions else SHARED


def owners_of_house(conn: psycopg.Connection, house_id: int) -> dict[int, CraftSettings]:
    """The crafting owners whose home house is `house_id`, with their settings there. The shared
    run is always included, so every house calculated has rows for users without
    professions."""
    default = load_settings(conn).home_house
    out: dict[int, CraftSettings] = {SHARED: CraftSettings()}
    for (uid,) in conn.execute(
        "SELECT u.user_id FROM app_user u"
        " LEFT JOIN user_setting s ON s.user_id = u.user_id AND s.key = 'home_house'"
        " WHERE NOT u.disabled AND coalesce((s.value #>> '{}')::int, %s) = %s"
        " ORDER BY u.user_id",
        (default, house_id),
    ).fetchall():
        cs = load_craft_settings(conn, int(uid), house_id)
        if cs.professions:
            out[int(uid)] = cs
    return out


def load_recipes(conn: psycopg.Connection) -> list[cr.RecipeDef]:
    groups = cooldown_groups()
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
            cooldown_group=groups.get(int(rid)) if cd else None,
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
    settings = replace(load_settings(conn), tiers=ALL_TIERS)  # installation settings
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
        "cooldown_group": r.cooldown_group,
        **calc.details,
    }


def sub_crafts(
    recipes: list[cr.RecipeDef], cs: CraftSettings, horizon_days: float
) -> tuple[dict[int, list[cr.RecipeDef]], dict[int, int]]:
    """The recipes a sub-craft may use (spec 08 section 2), by product, and the crafts allowed of
    those with a cooldown: none unless the user says that the cooldowns are up."""
    makers: dict[int, list[cr.RecipeDef]] = {}
    limits: dict[int, int] = {}
    if not cs.allow_subcraft:
        return makers, limits
    for r in recipes:
        if r.profession_id in cs.professions and (able := cs.able(r)) > 0:
            cap = cr.cooldown_cap(r.cooldown_s, able, horizon_days)
            if cap is not None:
                if not cs.cooldowns_ready:
                    continue
                limits[r.recipe_id] = cap
            makers.setdefault(r.product, []).append(r)
    return makers, limits


def calculate(
    recipes: list[cr.RecipeDef], inp: HouseInputs, cs: CraftSettings, settings: Any
) -> Result:
    """Pure: every recipe on one house."""
    makers, limits = sub_crafts(recipes, cs, settings.horizon_days)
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
            max_crafts=cr.cooldown_cap(r.cooldown_s, cs.able(r), settings.horizon_days),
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
        if opp.sell_price >= inp.vendor.get(r.product, opp.sell_price + 1):
            counts[f"reject: {VENDOR_SOLD}"] += 1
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
    owner: int,
    snapshot_ts: datetime,
    now: datetime,
    res: Result,
    recipes: dict[int, cr.RecipeDef],
    sku_of: dict[int, int],
    fingerprint: tuple[Any, ...],
) -> None:
    """Replace the owner's rows on the house by `res`, calculated with the settings of
    `fingerprint`."""
    with conn.transaction(), conn.cursor() as cur:
        # The worker and a settings save (API) may both recalculate; one writer at a time.
        cur.execute("SELECT pg_advisory_xact_lock(%s, %s)", (CRAFT_LOCK, house_id))
        # Read again under the lock: when the owner's settings changed while this run
        # calculated (or the owner left the house), that save's own run has the newer
        # result and this one is not written.
        cs = owners_of_house(conn, house_id).get(owner)
        if cs is None or cs.fingerprint() != fingerprint:
            return
        cur.execute(
            "DELETE FROM craft_calc WHERE house_id = %s AND user_id = %s", (house_id, owner)
        )
        cur.executemany(
            "INSERT INTO craft_calc (user_id, house_id, recipe_id, computed_at, cost_one,"
            " revenue_one, profit_one, best_qty, profit_total, profit_per_day, complete,"
            " details) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    owner,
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
        replaced = [
            int(r[0])
            for r in cur.execute(
                "UPDATE opportunity SET active = false WHERE active AND strategy = 'craft'"
                " AND buy_house = %s AND user_id = %s RETURNING opp_id",
                (house_id, owner),
            ).fetchall()
        ]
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
                            "tier": d["product"]["tier"],
                            "sold_per_day": d["product"]["sold_per_day"],
                            "shopping": d["shopping"],
                            "flags": d["flags"],
                            "recipe_id": r.recipe_id,
                            "cooldown_s": r.cooldown_s,
                            "cooldown_group": r.cooldown_group,
                            "characters": cs.able(r),
                        }
                    ),
                )
            )
        cur.executemany(
            "INSERT INTO opportunity (generated_at, snapshot_ts, strategy, buy_house, sell_house,"
            " sku_id, recipe_id, qty, max_buy_price, buy_cost, sell_price, exp_profit,"
            " cons_profit, roi, days_to_sell, confidence, score, details, user_id)"
            " VALUES (%s, %s, 'craft', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
            " %s, %s)",
            [(*r, owner) for r in rows],
        )
        carry_first_seen(conn, replaced, now)


def cleanup(conn: psycopg.Connection, house_id: int, owners: list[int] | None = None) -> None:
    """Drop the rows of owners no longer calculated on the house (home house moved,
    professions removed, account disabled). `owners`: the ones to keep; by default the
    house's owners as they are under the lock, not as the run read them before it
    calculated (a user may have become an owner since, with rows of their own)."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (CRAFT_LOCK, house_id))
        if owners is None:
            owners = sorted(owners_of_house(conn, house_id))
        conn.execute(
            "DELETE FROM craft_calc WHERE house_id = %s AND NOT user_id = ANY(%s)",
            (house_id, owners),
        )
        conn.execute(
            "UPDATE opportunity SET active = false WHERE active AND strategy = 'craft'"
            " AND buy_house = %s AND NOT user_id = ANY(%s)",
            (house_id, owners),
        )


def drop_unused_houses(conn: psycopg.Connection) -> None:
    """Drop the rows of the houses that are no enabled user's home house any more. The
    worker calculates only the home houses in use, so such a house has no next full run
    to clean up after it (spec 08 section 4)."""
    homes = home_houses(conn)
    for (house_id,) in conn.execute(
        "SELECT house_id FROM craft_calc WHERE NOT house_id = ANY(%s)"
        " UNION SELECT buy_house FROM opportunity"
        " WHERE active AND strategy = 'craft' AND NOT buy_house = ANY(%s)",
        (homes, homes),
    ).fetchall():
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (CRAFT_LOCK, house_id))
            if house_id in home_houses(conn):  # a save has just moved a user here
                continue
            conn.execute("DELETE FROM craft_calc WHERE house_id = %s", (house_id,))
            conn.execute(
                "UPDATE opportunity SET active = false WHERE active AND strategy = 'craft'"
                " AND buy_house = %s",
                (house_id,),
            )


def run_house(
    conn: psycopg.Connection,
    house_id: int,
    now: datetime | None = None,
    only: set[int] | None = None,
) -> dict[str, Any]:
    """Calculate every crafting owner of the house (`only`: just these owners, after a
    settings save; no cleanup then)."""
    t0 = time.perf_counter()
    now = now or datetime.now(UTC)
    snap, detail = run_detail(conn, house_id)
    houses = load_houses(conn)
    if snap is None or house_id not in houses:
        return detail
    settings = profile_settings(conn, house_id)["aggressive"]  # the API filters per user
    owners = owners_of_house(conn, house_id)
    if only is not None:
        owners = {o: cs for o, cs in owners.items() if o in only}
    groups: dict[tuple[Any, ...], list[int]] = {}
    for o, cs in owners.items():
        groups.setdefault(cs.fingerprint(), []).append(o)
    recipes = load_recipes(conn)
    items = {r.product for r in recipes} | {i for r in recipes for i, _ in r.reagents}
    inp = load_inputs(conn, houses[house_id][0], items, now)
    by_id = {r.recipe_id: r for r in recipes}
    t_load = time.perf_counter()
    runs: list[dict[str, Any]] = []
    t_calc = 0.0
    for ids in groups.values():
        t = time.perf_counter()
        res = calculate(recipes, inp, owners[ids[0]], settings)
        t_calc += time.perf_counter() - t
        for o in ids:
            write(conn, house_id, o, snap, now, res, by_id, inp.sku_of, owners[o].fingerprint())
        runs.append(
            {
                "owners": ids,
                "profitable": sum(1 for c in res.calcs if c.best_qty > 0),
                "emitted": len(res.opportunities),
                "stops": dict(res.counts.most_common(8)),
            }
        )
    if only is None:
        cleanup(conn, house_id)
    detail.update(
        {
            "recipes": len(recipes),
            "runs": runs,
            "seconds": {
                "load": round(t_load - t0, 2),
                "calculate": round(t_calc, 2),
                "write": round(time.perf_counter() - t_load - t_calc, 2),
            },
        }
    )
    return detail


def run_user(conn: psycopg.Connection, user_id: int) -> dict[str, Any]:
    """Recalculate one user's crafting at once (a settings save, spec 09)."""
    home = load_settings(conn, user_id).home_house
    owner = craft_owner(load_craft_settings(conn, user_id), user_id)
    with job(conn, "crafting") as jr:
        jr.detail = {"house": home, "user": user_id}
        jr.detail.update(run_house(conn, home, only={owner}))
    return jr.detail


def craft_due(conn: psycopg.Connection, house_id: int) -> bool:
    """As `generation_due`; a one-user run (settings save) is not the full run."""
    return unseen_streams(conn, "crafting", house_id)


def run_crafting(conn: psycopg.Connection, house_id: int, *, force: bool = False) -> None:
    """The worker's job after opportunity generation, for each home house in use."""
    if not force and not craft_due(conn, house_id):
        return
    if conn.execute("SELECT 1 FROM recipe WHERE status = 'ok' LIMIT 1").fetchone() is None:
        cleanup(conn, house_id, [])  # nothing to calculate: the last run's advice ends
        return
    with job(conn, "crafting") as jr:
        jr.detail = {"house": house_id}
        jr.detail.update(run_house(conn, house_id))
