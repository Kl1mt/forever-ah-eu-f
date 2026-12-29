"""P08 endpoints: active opportunities and the daily plan (spec 09 section 1, spec 07).

Opportunities are read as the generation job stored them. The plan runs the allocator
on them at request time with the current budget; a partial fit is re-planned from the
current book (spec 07 section 6).
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from fastapi import Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.addon import store as addon_store
from fah.api.common import JSON, ApiError
from fah.api.market import _ITEM_COLS, _st, _uid
from fah.api.routes import Conn, private
from fah.backtest import track
from fah.ledger import core, store
from fah.strategy import cooldowns, craft_job, generate, personal
from fah.strategy.allocator import Pick, Plan, allocate, cooldown_key, cooldown_rate
from fah.strategy.crafting import RecipeDef
from fah.strategy.goods import Crafted, Done, Goods
from fah.strategy.settings import StrategySettings, track_key
from fah.strategy.strategies import Opportunity

STRATEGIES = ("dip", "route", "vendor", "cycle", "craft")
STALE_MINUTES = 75  # spec 07 section 7
MAX_ROWS = 1000  # rows in one answer of the list; selection, sizing and the plan are not cut

_OPP_COLS = (
    "o.opp_id, o.generated_at, coalesce(o.first_seen, o.generated_at) AS first_seen,"
    " o.snapshot_ts, o.strategy, o.buy_house, o.sell_house,"
    " o.sku_id, o.recipe_id, o.qty, o.max_buy_price, o.buy_cost, o.sell_price, o.exp_profit,"
    " o.cons_profit, o.roi, o.days_to_sell, o.confidence, o.score, o.details"
)


def snapshots(conn: psycopg.Connection, houses: tuple[int, ...]) -> list[dict[str, Any]]:
    """Per house the time its data is complete to (the older of its two streams' newest
    processed snapshots), its age in minutes and the stale flag."""
    now = datetime.now(UTC)
    out = []
    for h in houses:
        ts = generate.complete_to(conn, h)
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


def add_track(
    conn: psycopg.Connection, settings: dict[str, Any], rows: list[dict[str, Any]]
) -> None:
    """On each row the backtest's record of its strategy and tier (spec 11 section 5), or
    None when no run covers it. `settings`: a `settings_view`."""
    if not rows:
        return
    runs = track.latest(conn, settings["home_house"], settings["trade_blackwater"])
    record = track.of_rows(runs.get(settings["profile"]))
    for r in rows:
        tier = (r["details"] or {}).get("tier")
        r["track"] = record.get(track_key(r["strategy"], tier))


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
        "trade_blackwater": s.trade_blackwater,
    }


def _rows(
    conn: psycopg.Connection,
    *,
    profile: str,
    owner: int,
    home: int,
    reach: tuple[int, ...],
    strategy: str | None = None,
    house: int | None = None,
    skus: Collection[int] | None = None,
) -> list[dict[str, Any]]:
    """Stored candidates for one user: flips of the user's profile (vendor flips fit
    every profile) and the crafts of the user's crafting owner, on the houses the user
    trades on (`reach`, from `generate.trade_houses`). All of them: a cut here would be
    made before the user's craft filter and sizing, and the plan would depend on it (P15,
    h2-7). Dip and cycle trades are the home house's only (spec 07 section 4): those on
    Blackwater exist when another user's home is Blackwater, and one user's list must not
    follow another's setting (P15, h2-8)."""
    where = [
        "o.active",
        "o.buy_house = ANY(%s)",
        "o.sell_house = ANY(%s)",
        "((o.strategy <> 'craft' AND (o.profile IS NULL OR o.profile = %s))"
        " OR (o.strategy = 'craft' AND o.user_id = %s))",
        "(o.strategy NOT IN ('dip', 'cycle') OR o.buy_house = %s)",
    ]
    args: list[Any] = [list(reach), list(reach), profile, owner, home]
    if strategy:
        where.append("o.strategy = %s")
        args.append(strategy)
    if house is not None:
        where.append("(o.buy_house = %s OR o.sell_house = %s)")
        args += [house, house]
    if skus is not None:
        where.append("o.sku_id = ANY(%s)")
        args.append(list(skus))
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            f"SELECT {_OPP_COLS}, {_ITEM_COLS}"  # noqa: S608 - fixed column lists
            " FROM opportunity o JOIN sku s ON s.sku_id = o.sku_id"
            " JOIN item i ON i.item_id = s.item_id"
            f" WHERE {' AND '.join(where)} ORDER BY o.score DESC, o.opp_id",
            args,
        ).fetchall()


Row = tuple[dict[str, Any], Opportunity]  # as stored, with the item, and as a plan


@dataclass
class Advice:
    """One user's opportunities, selected and sized (P09B, spec 07 section 6b)."""

    settings: StrategySettings
    rows: list[dict[str, Any]]  # with the sized numbers
    opps: list[Opportunity]  # the sized plans, in the order of `rows`
    replanner: generate.Replanner
    positions: list[core.Position]  # the stock, on every house
    held: dict[int, int]  # its cost basis per sku (P10)
    houses: tuple[int, ...]  # where this user trades
    cooldowns: list[dict[str, Any]]  # those that hold a craft back (`cooldown_view`)
    full: list[dict[str, Any]]  # crafts of which the market takes no more for now
    casts: dict[int, int]  # opp_id of a craft with a cooldown -> one per able character
    held_back: list[Row]  # crafts out for their cooldown or `full`, for as many `casts`
    done: dict[int, int]  # opp_id of such a craft -> how many fewer it is since its prices
    capped: dict[int, int]  # opp_id of a flip -> the units that the position cap took off


def cooldown_view(
    o: Opportunity, done: cooldowns.Crafted, horizon_days: float
) -> tuple[dict[str, Any], Opportunity | None]:
    """The craft `o` as it is advised now (`personal.castable`), and what cut it. Who waits for
    its cooldown: how many of the characters who can make it, when the next of them is free
    again, the user's newest craft that started it, and who says so (`by`: the ledger, the
    addon or both). What the market takes in the horizon: how many crafts of the recipe were
    `made` in it, and when one more can follow if they are all it takes (`full_until`)."""
    n = personal.characters(o)
    key = cooldown_key(o)
    w = done.waits.get(key) if key else None
    made = done.made.get(int(o.details.get("recipe_id") or 0), ())
    waiting = min(n, len(w.ends)) if w else 0
    surplus = len(made) - o.qty
    view = {
        "characters": n,
        "waiting": waiting,
        "ready_at": w.ready_at(n) if w else None,
        "cast_at": w.last.ts if w else None,
        "recipe": w.last.recipe.name if w else None,
        "shared": bool(o.details.get("cooldown_group")),
        "by": w.by if w else None,
        "made": len(made),
        "full_until": made[surplus] + timedelta(days=horizon_days) if surplus >= 0 else None,
    }
    return view, personal.castable(o, waiting, len(made))


def user_settings(conn: psycopg.Connection, uid: int) -> tuple[StrategySettings, int]:
    """The user's strategy settings and crafting owner."""
    cs = craft_job.load_craft_settings(conn, uid)
    return generate.load_settings(conn, uid), craft_job.craft_owner(cs, uid)


def user_advice(
    conn: psycopg.Connection,
    uid: int,
    *,
    min_conf: float | None = None,
    as_priced: bool = False,
    **filters: Any,
) -> Advice:
    """`min_conf` is compared with the user's own confidence (a craft's track record
    depends on the profile), so it is not part of the query. `as_priced`: the crafts with a
    cooldown as if nothing had been made since their prices; what was is in `done`."""
    settings, owner = user_settings(conn, uid)
    reach = generate.trade_houses(settings, generate.load_houses(conn))
    rows = _rows(
        conn,
        profile=settings.profile,
        owner=owner,
        home=settings.home_house,
        reach=reach,
        **filters,
    )
    rp = generate.Replanner(conn)
    picked: list[Row] = []
    cands: list[Row] = []
    crafted: dict[datetime | None, cooldowns.Crafted] = {}  # read when the first craft needs it
    done: dict[int, int] = {}

    def view(o: Opportunity, until: datetime | None) -> tuple[dict[str, Any], Opportunity | None]:
        if until not in crafted:
            crafted[until] = cooldowns.load(
                conn, uid, settings.home_house, datetime.now(UTC), settings.horizon_days, until
            )
        return cooldown_view(o, crafted[until], settings.horizon_days)

    waiting_for: dict[str, dict[str, Any]] = {}
    casts: dict[int, int] = {}
    held_back: list[Row] = []
    for r in rows:
        o = _to_opp(r)
        if o.strategy == "craft":
            mine = personal.craft_for(o, (r["details"] or {}).get("tier"), settings)
            if mine is None:
                continue
            if (key := cooldown_key(mine)) is not None:
                whole = mine
                seen, mine = view(whole, None)
                r = {**r, "cooldown": seen}
                # of a group the recipe that most characters can make speaks for all
                old = waiting_for.get(key)
                if seen["waiting"] and (not old or seen["characters"] > old["characters"]):
                    waiting_for[key] = seen
                casts[r["opp_id"]] = n = min(whole.qty, seen["characters"])
                if mine is None:
                    held_back.append((r, personal.cap_crafts(whole, n) or whole))
                if as_priced:
                    _, before = view(whole, r["snapshot_ts"])
                    if before is not None and before is not mine:
                        done[r["opp_id"]] = before.qty - (mine.qty if mine else 0)
                    mine = before
                if mine is None:
                    continue
            r, o = {**r, **_numbers(mine)}, mine
        cands.append((r, o))
    # a cycle trade is advice while its buy window is open, for every user alike (h2-9)
    is_open = rp.open_cycles([o for _, o in cands if o.strategy == "cycle"])
    cands = [(r, o) for r, o in cands if o.strategy != "cycle" or id(o) in is_open]
    cap = personal.position_cap(settings)
    positions = open_positions(conn, uid)
    held: dict[int, int] = {}
    for p in positions:
        held[p.sku_id] = held.get(p.sku_id, 0) + p.cost_basis
    taken = taken_by_others(conn, uid, {r["snapshot_ts"] for r, _ in cands})
    gone = {
        id(o): n
        for r, o in cands
        if o.strategy != "craft" and (n := taken.get((o.buy_house, o.sku_id, r["snapshot_ts"])))
    }
    # off a book come the units its rows report, not those logged against an older book
    rp.taken = {(o.buy_house, o.sku_id): gone[id(o)] for _, o in cands if id(o) in gone}
    rp.prefetch(
        [
            o
            for _, o in cands
            if id(o) in gone or (cap is not None and o.buy_cost > cap - held.get(o.sku_id, 0))
        ]
    )
    capped: dict[int, int] = {}
    for r, o in cands:
        if id(o) in gone:
            # others bought n units from this book since the snapshot: re-plan without them
            left = rp.replan(o, None, settings)
            if left is None:
                continue
            r, o = {**r, **_numbers(left), "taken": gone[id(o)]}, left
        sized = personal.size(o, settings, rp.replan, held.get(o.sku_id, 0))
        if sized is None:
            continue
        if sized is not o:
            r = {**r, **_numbers(sized), "sized": True}
            capped[r["opp_id"]] = max(0, o.qty - sized.qty)
        if min_conf is None or sized.confidence >= min_conf:
            picked.append((r, sized))
    picked.sort(key=lambda p: (-p[1].score, p[0]["opp_id"]))
    _name_shopping(conn, [r for r, _ in picked])
    return Advice(
        settings=settings,
        rows=[r for r, _ in picked],
        opps=[o for _, o in picked],
        replanner=rp,
        positions=positions,
        held=held,
        houses=reach,
        cooldowns=sorted(waiting_for.values(), key=lambda c: (c["ready_at"], c["recipe"])),
        full=[
            {
                "recipe_id": r["recipe_id"],
                "recipe": o.details.get("recipe"),
                "made": r["cooldown"]["made"],
                "until": r["cooldown"]["full_until"],
            }
            for r, o in held_back
            if r["cooldown"]["full_until"]
        ],
        casts=casts,
        held_back=held_back,
        done=done,
        capped=capped,
    )


def taken_by_others(
    conn: psycopg.Connection, uid: int, snapshots: set[datetime]
) -> dict[tuple[int, int, datetime], int]:
    """Units other users logged as bought ("I bought this") from a flip of these
    snapshots, per (buy house, sku, snapshot): they are gone from that book for everyone
    until the next snapshot shows it (P10; P09B decision). Any flip strategy counts, since
    the units leave the same book; craft purchases are not tracked per reagent. Only a
    buy of the deal's own sku on its buy house counts: the trade row can be edited after
    it was linked, and one user's log must not reach into another deal (P15, X-1). Per
    user and deal at most the deal's stored quantity counts: the quantity of a trade has
    no upper bound, and a typo (1,050 for 60) took more than the book held from everyone
    (P15, g1-1; the user's answer Q2). Units bought beyond the deal were bought above its
    limit price, so the cap hides nothing of the deal."""
    if not snapshots:
        return {}
    rows = conn.execute(
        "SELECT buy_house, sku_id, snapshot_ts, sum(n) FROM ("
        "SELECT o.buy_house, o.sku_id, o.snapshot_ts, LEAST(sum(t.qty), max(o.qty)) AS n"
        " FROM trade t"
        " JOIN trade_advice ad USING (trade_id) JOIN opportunity o ON o.opp_id = ad.opp_id"
        " AND o.sku_id = t.sku_id AND o.buy_house = t.house_id"
        " WHERE t.user_id <> %s AND t.side = 'buy' AND o.strategy <> 'craft'"
        " AND o.snapshot_ts = ANY(%s) GROUP BY o.opp_id, t.user_id, 1, 2, 3"
        ") per_deal GROUP BY 1, 2, 3",
        (uid, sorted(snapshots)),
    ).fetchall()
    return {(int(h), int(s), ts): int(n) for h, s, ts, n in rows}


def own_buys(
    conn: psycopg.Connection, uid: int, snapshots: set[datetime]
) -> dict[tuple[int, int, datetime], tuple[int, int, frozenset[int]]]:
    """What the user logged as bought from a flip of these snapshots, per (buy house, sku,
    snapshot): what was paid, in copper, the units and the flips. The same match as
    `taken_by_others`.
    The daily plan does not charge that part of a row to the budget a second time (P15)."""
    if not snapshots:
        return {}
    rows = conn.execute(
        "SELECT o.buy_house, o.sku_id, o.snapshot_ts, sum(t.total), sum(t.qty), array_agg(o.opp_id)"
        " FROM trade t"
        " JOIN trade_advice ad USING (trade_id) JOIN opportunity o ON o.opp_id = ad.opp_id"
        " AND o.sku_id = t.sku_id AND o.buy_house = t.house_id"
        " WHERE t.user_id = %s AND t.side = 'buy' AND o.strategy <> 'craft'"
        " AND o.snapshot_ts = ANY(%s) GROUP BY 1, 2, 3",
        (uid, sorted(snapshots)),
    ).fetchall()
    return {(int(h), int(s), ts): (int(p), int(n), frozenset(ids)) for h, s, ts, p, n, ids in rows}


# What a unit of the stock is there for (`store.stock_by_use`: a craft takes those of the first use
# first, a sale those of the last): for the crafts, or for sale, because it was crafted since the
# prices, or bought from an earlier flip or from one that is on offer now
FOR_CRAFTS, MADE, TO_SELL, FRESH = range(4)


def goods_held(
    conn: psycopg.Connection, uid: int, adv: Advice, fresh: Collection[int]
) -> Goods | None:
    """The stock on the houses where the user crafts, and what they crafted since the prices; None
    when there is neither and no cooldown was used. `fresh`: the flips of the current snapshots
    from which they bought."""
    from fah.api import ledger  # late: the ledger API imports this module

    rows = [(r, o) for r, o in zip(adv.rows, adv.opps, strict=True) if o.strategy == "craft"]
    since = {o.buy_house: r["snapshot_ts"] for r, o in (*rows, *adv.held_back)}
    crafts, bought = crafts_since(conn, uid, since)

    def use(t: core.Trade) -> int:
        if t.side == "craft_out" and t.house_id in since and t.ts > since[t.house_id]:
            return MADE
        if t.strategy not in (None, "craft"):
            return FRESH if t.opp_id in fresh else TO_SELL
        return FOR_CRAFTS

    skus = {p.sku_id for p in adv.positions if p.house_id in since}
    skus |= {t["sku_id"] for craft in crafts for t in craft}
    items = ledger.base_items(conn, skus)
    held, used = store.stock_by_use(conn, uid, items.keys(), use, 4, since)

    def units(stock: core.ByUse, *uses: int) -> dict[int, Counter[int]]:
        out = {house: Counter[int]() for house in since}
        for (house, sku), n in stock.items():
            if house in since:
                out[house][items[sku]] = sum(n[k] for k in uses)
        return out

    now = units(held, FOR_CRAFTS, MADE, TO_SELL, FRESH)
    if not crafts and not adv.done and not any(n.total() for n in now.values()):
        return None
    recipes = {r.recipe_id: r for r in craft_job.load_recipes(conn)}
    makers, limits = craft_job.sub_crafts(
        list(recipes.values()), craft_job.load_craft_settings(conn, uid), adv.settings.horizon_days
    )
    went_in, made, used_up = units(used, FOR_CRAFTS, TO_SELL), units(held, MADE), units(used, MADE)
    for t in bought:
        went_in[t["house_id"]] -= Counter({t["item_id"]: t["qty"]})
    return Goods(
        held=now,
        recipes=recipes,
        makers=makers,
        limits=limits,
        vendor={int(i): int(p) for i, p in conn.execute("SELECT item_id, price FROM vendor_item")},
        min_profit=adv.settings.min_profit,
        fresh=units(held, FRESH),
        aside=units(held, TO_SELL),
        cut_bps={h: house.cut_bps for h, (house, _) in adv.replanner.houses.items()},
        crafted=Crafted(
            went_in,
            made,
            aside=units(used, TO_SELL),
            fresh=units(used, FRESH),
            bought=sum(t["total"] for t in bought),
        )
        if crafts
        else None,
        done=crafts_done(rows, crafts, recipes, {h: made[h] + used_up[h] for h in since}),
        casts={id(o): n for r, o in rows if (n := adv.done.get(r["opp_id"]))},
    )


Log = list[dict[str, Any]]  # trades


def crafts_since(
    conn: psycopg.Connection, uid: int, since: Mapping[int, datetime]
) -> tuple[list[Log], Log]:
    """The crafts that the user logged on each house `since` a time, and what was bought from
    vendors with them. A reagent that was made on the way is a craft of its own."""
    crafts: dict[int, Log] = {}
    bought: Log = []
    if since:
        with conn.cursor(row_factory=dict_row) as cur:
            for t in cur.execute(
                "SELECT t.house_id, t.sku_id, s.item_id, t.ts, t.side, t.qty, t.total,"
                " coalesce(t.batch, -t.trade_id) AS craft"
                " FROM trade t JOIN sku s USING (sku_id)"
                " WHERE t.user_id = %s AND t.ts > %s"
                " AND (t.side IN ('craft_in', 'craft_out') OR t.side = 'buy' AND t.note = %s)",
                (uid, min(since.values()), core.VENDOR_NOTE),
            ):
                if t["house_id"] in since and t["ts"] > since[t["house_id"]]:
                    if t["side"] == "buy":
                        bought.append(t)
                    else:
                        crafts.setdefault(t["craft"], []).append(t)
    return list(crafts.values()), bought


def crafts_done(
    rows: list[Row],
    crafted: list[Log],
    recipes: Mapping[int, RecipeDef],
    kept: Mapping[int, Mapping[int, int]],
) -> dict[int, Done]:
    """Per craft of the advice (by `id`) what was made of its product since its prices: the next
    snapshot shows whether more of it pays. With a cooldown only its own casts count. `kept`: per
    house and item the units of it that are still there or went into another craft."""
    out = {}
    for r, o in rows:
        crafts = units = 0
        for craft in crafted:
            made = next((t for t in craft if t["side"] == "craft_out"), None)
            if made and (made["house_id"], made["sku_id"]) == (o.buy_house, o.sku_id):
                units += made["qty"]
                if own := _crafts_of(recipes.get(r["recipe_id"]), craft):
                    crafts += own
                elif not o.details.get("cooldown_s"):  # another recipe made it
                    crafts += -(-made["qty"] * o.qty // o.details["units"])
        if crafts:
            sold = max(0, units - kept[o.buy_house].get(r["item_id"], 0))
            # more than the row counts on is there for other crafts
            counted = max(1, crafts * o.details["units"] // o.qty)
            out[id(o)] = Done(crafts, min(units, counted), sold)
    return out


def _crafts_of(r: RecipeDef | None, log: Log) -> int:
    """How many crafts of `r` a log was. Its reagents say it, since the units can vary; 0 when it
    was another recipe."""
    need = dict(r.reagents) if r else {}
    used = {t["item_id"]: t["qty"] for t in log if t["side"] == "craft_in"}
    return cooldowns.crafts_of(need, used) if used and used.keys() <= need.keys() else 0


@dataclass(frozen=True)
class Claim:
    """A craft whose reagents are not for sale: one of the plan, or one that is left out only
    until `ready_at`, when its cooldown is up and the market takes one more."""

    opp: Opportunity
    crafts: int
    goods: Mapping[int, int]  # item id -> units of the stock
    ready_at: datetime | None = None


def claims(adv: Advice, stock: Goods, crafts: list[Pick], waits: list[Row]) -> list[Claim]:
    """The crafts of the plan first, in its order, with the goods that they took and those that
    they need besides: for as many as the market takes, also when the budget allows fewer, and
    with a cooldown for one cast of every character who can make it, the ones who wait included.
    Then those that wait, unless the plan has one of the same cooldown (spec 07 section 6)."""
    row_of = {id(o): r for o, r in zip(adv.opps, adv.rows, strict=True)}
    out, seen = [], set()
    for p in crafts:
        o = p.source
        casts = adv.casts.get(row_of[id(o)]["opp_id"], o.qty - p.done)
        assert p.need is not None  # there is a stock
        units, lacks = Counter(p.need.goods), Counter[int]()
        for line, n in zip(p.opp.details["shopping"], p.need.missing, strict=True):
            lacks[line["item_id"]] += n
        more = stock.keep(o, casts - p.opp.qty, lacks)
        units.update(more)
        out.append(Claim(o, casts if more else p.opp.qty, units))
        seen.add(cooldown_key(o))
    for r, o in waits:
        if cooldown_key(o) not in seen:
            c = r["cooldown"]
            cast = c["ready_at"] if c["waiting"] == c["characters"] else None
            ready_at = max(filter(None, (cast, c["full_until"])))
            out.append(Claim(o, o.qty, stock.keep(o, o.qty, {}), ready_at))
    return out


def waiting(adv: Advice, stock: Goods) -> list[Row]:
    """The crafts that wait, of each cooldown the one that the plan would take."""

    def rate(p: Row) -> float:
        return cooldown_rate(p[1], stock.saved(p[1], stock.need(p[1]).cost))

    best: dict[str | None, Row] = {}
    for r, o in sorted(adv.held_back, key=rate, reverse=True):
        best.setdefault(cooldown_key(o), (r, o))
    return list(best.values())


def kept_rows(conn: psycopg.Connection, stock: Goods, wanted: list[Claim]) -> list[dict[str, Any]]:
    """What the claims take of the stock, one row per house and item: `qty` units kept of the
    `held`, and the `crafts` they are for."""
    from fah.api import ledger  # late: the ledger API imports this module

    uses: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for c in wanted:
        for item, n in c.goods.items():
            recipe = stock.recipes[c.opp.details["recipe_id"]]
            uses.setdefault((c.opp.buy_house, item), []).append(
                {
                    "recipe_id": recipe.recipe_id,
                    "recipe": recipe.name,
                    "crafts": c.crafts,
                    "qty": n,
                    "ready_at": c.ready_at,
                }
            )
    skus = ledger.base_skus(conn, {item for _, item in uses})
    fields = store.item_fields(conn, sorted(skus.values()))
    return [
        {
            **fields[skus[item]],
            "house_id": house,
            "sku_id": skus[item],
            "qty": sum(u["qty"] for u in crafts),
            "held": stock.held[house][item],
            "crafts": crafts,
        }
        for (house, item), crafts in uses.items()
    ]


def sell_list(
    conn: psycopg.Connection, uid: int, kept: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The plan's sell list (spec 07 section 6 step 3): positions with advice, less the units
    that are `kept` for a craft."""
    from fah.api.ledger import positions_body  # late: the ledger API imports this module

    less = {(k["house_id"], k["sku_id"]): k["qty"] for k in kept}
    rows = positions_body(conn, uid, less)["items"]
    rows = [r for r in rows if (r.get("advice") or {}).get("option")]
    rows.sort(key=lambda r: -(r["advice"]["option"]["value"] - r["cost_basis"]))
    return rows


@store.one_at_a_time
def open_positions(conn: psycopg.Connection, uid: int) -> list[core.Position]:
    """What the user holds, on every house (spec 07 section 2 step 4; P10)."""
    return core.replay(store.load_trades(conn, uid)).open_positions()


def _numbers(o: Opportunity) -> dict[str, Any]:
    return {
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
    }


def row_key(r: dict[str, Any]) -> personal.Key:
    return (r["strategy"], r["buy_house"], r["sell_house"], r["sku_id"], r.get("recipe_id"))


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
    vendor, cycle, craft (or empty for all); `house` matches the buy or the sell house.
    `counts` are of all the user's rows, whatever the filters; `rows` holds at most
    `MAX_ROWS` and `truncated` says when more matched."""
    if strategy and strategy not in STRATEGIES:
        raise ApiError(400, f"strategy must be one of: {', '.join(STRATEGIES)}")
    houses = _st(request).settings.houses
    if house is not None and house not in houses:
        raise ApiError(400, f"house must be one of: {', '.join(map(str, houses))}")
    uid = _uid(request)
    skus = None if sku is None else [sku]
    adv = user_advice(conn, uid, strategy=strategy, house=house, min_conf=min_conf, skus=skus)
    rows = adv.rows[:MAX_ROWS]
    add_track(conn, settings_view(adv.settings), rows)
    others = other_plans(conn, houses, uid)
    for r in rows:
        r["others"] = others.get(row_key(r), 0)
    filtered = strategy or house is not None or min_conf is not None or sku is not None
    counts: dict[str, int] = {}
    for r in user_advice(conn, uid).rows if filtered else adv.rows:
        counts[r["strategy"]] = counts.get(r["strategy"], 0) + 1
    return JSON(
        {
            "settings": settings_view(adv.settings),
            "houses": adv.houses,
            "snapshots": snapshots(conn, houses),
            "counts": counts,
            "rows": rows,
            "truncated": len(adv.rows) > len(rows),
            # crafts that pass the rules and have to wait (spec 08 section 4)
            "cooldowns": adv.cooldowns,
            "full": adv.full,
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
    empty until that phase. P09B: the session user's rows, budget and profile, and on each
    row the number of other active users whose plan has it. `addon_ts`: the time of the
    newest record of the user's addon, also when nothing of it is booked yet (spec 13)."""
    uid = _uid(request)
    body = plan_with_others(conn, _st(request).settings.houses, uid)
    body["addon_ts"] = addon_store.newest(conn, uid)
    return JSON(body)


def plan_with_others(conn: psycopg.Connection, houses: tuple[int, ...], uid: int) -> dict[str, Any]:
    """The user's plan with the counter of other plans on each row (also the admin's
    read-only view of it, which shows nothing of the addon)."""
    body = {**build_plan(conn, houses, uid), "addon_ts": None}
    add_track(conn, body["settings"], body["buys"] + body["crafts"])
    others = other_plans(conn, houses, uid)
    for r in body["buys"] + body["crafts"]:
        r["others"] = others.get(row_key(r), 0)
    return body


@dataclass
class Made:
    """The plan of one user, and what it was made of."""

    plan: Plan
    adv: Advice
    goods: Goods | None  # the stock, with what the plan left of it
    waits: list[Row]  # the crafts whose goods are kept until later


def make_plan(conn: psycopg.Connection, uid: int, budget: int) -> Made:
    """The opportunities of a user that fit the `budget` (spec 07 section 6)."""
    from fah.api import ledger  # late: the ledger API imports this module

    adv = user_advice(conn, uid, as_priced=True)
    settings = adv.settings
    row_of = {id(o): r for o, r in zip(adv.opps, adv.rows, strict=True)}
    classes = {r["sku_id"]: r["class_id"] for r in adv.rows}
    cap = personal.position_cap(settings)

    def replan(o: Opportunity, room: int) -> Opportunity | None:
        if cap is not None and o.strategy in personal.SIZED:
            room = min(room, cap - adv.held.get(o.sku_id, 0))
            if room < 1:
                return None
        return adv.replanner.replan(o, room, settings)

    # the budget is the gold tied up in trades: the stock held counts (P15). A purchase
    # logged from a row of the current book is in the stock and in the row until the
    # next snapshot shows the smaller book; the row is charged for the rest only. So is a
    # craft whose goods are held.
    held = sum(adv.held.values())
    own = own_buys(conn, uid, {r["snapshot_ts"] for r in adv.rows})

    fresh = {opp_id for *_, ids in own.values() for opp_id in ids}
    goods = goods_held(conn, uid, adv, fresh)
    reagents = ledger.base_items(conn, {sku for _, sku, _ in own})
    units: Counter[int] = Counter()
    for p in adv.positions:
        units[p.sku_id] += p.qty

    def paid(o: Opportunity) -> int:
        """What was paid for the units bought from the flip `o`, as far as so many are there to be
        sold again or went into crafts since its prices, less those that the position cap has taken
        off the row: what the row does not contain it is not credited with. In units, for a craft
        that makes the same item for less leaves other lots of it."""
        r = row_of[id(o)]
        if (mine := own.get((o.buy_house, o.sku_id, r["snapshot_ts"]))) is None:
            return 0
        cost, bought, _ = mine
        there = units[o.sku_id]
        # no craft takes another variant of an item
        if goods is not None and (item := reagents.get(o.sku_id)) is not None:

            def of(stock: Mapping[int, Mapping[int, int]]) -> int:  # a route brings them home
                return sum(house.get(item, 0) for house in stock.values())

            there -= of(goods.held) - of(goods.fresh) - of(goods.aside)  # those for crafts
            there += of(goods.crafted.fresh) if goods.crafted else 0
        n = min(bought, there) - adv.capped.get(r["opp_id"], 0)
        return core.share(cost, max(0, n), bought)

    waits: list[Row] = []
    if goods is not None:
        waits = waiting(adv, goods)
        # those that waited already at the time of the prices
        goods.waits = [o for r, o in waits if r["opp_id"] not in adv.done]
    plan = allocate(adv.opps, budget, classes.get, replan, spent=held, paid=paid, goods=goods)
    return Made(plan, adv, goods, waits)


def goods_of_craft(
    conn: psycopg.Connection, uid: int, house: int, recipe: int, crafts: int
) -> Mapping[int, int] | None:
    """The units of the stock, by item, that "I crafted this" takes for `crafts` of the plan's row
    of a recipe (`Goods.for_log`). None when the plan has no such row, or one of fewer crafts."""
    settings, _ = user_settings(conn, uid)
    if settings.budget:
        made = make_plan(conn, uid, settings.budget)
        for p in made.plan.buys:
            o = p.opp
            if p.need and (o.buy_house, o.details["recipe_id"]) == (house, recipe):
                assert made.goods is not None  # there is a stock
                return made.goods.for_log(p.source, crafts) if crafts <= o.qty else None
    return None


def build_plan(
    conn: psycopg.Connection, houses: tuple[int, ...], user_id: int, *, with_sells: bool = True
) -> dict[str, Any]:
    """The plan of one user (also the admin's read-only view of it). `sells` (P10): the
    open positions with their sell advice, the best expected profit first, less the units
    `kept` for the crafts of the plan and for those that wait for their cooldown."""
    settings, _ = user_settings(conn, user_id)
    base: dict[str, Any] = {
        "settings": settings_view(settings),
        "snapshots": snapshots(conn, houses),
        "crafts": [],
        "cooldowns": [],
        "full": [],
        "kept": [],
        "sells": [],
    }
    if not settings.budget:
        base["sells"] = sell_list(conn, user_id, []) if with_sells else []
        return {**base, "needs_budget": True, "buys": [], "totals": None, "skipped": {}}
    made = make_plan(conn, user_id, settings.budget)
    result, adv = made.plan, made.adv
    row_of = {id(o): r for o, r in zip(adv.opps, adv.rows, strict=True)}
    buys: list[dict[str, Any]] = []
    crafts: list[dict[str, Any]] = []
    for pick in result.buys:
        o = pick.opp
        row = {**row_of[id(pick.source)], **_numbers(o), "replanned": pick.replanned}
        if o.strategy != "craft":
            buys.append(row)
            continue
        row["to_buy"] = pick.charge
        if pick.need is not None and pick.need.goods:
            lines = zip(o.details["shopping"], pick.need.missing, strict=True)
            shopping = [{**line, "missing": n} for line, n in lines]
            row["details"] = {**o.details, "shopping": shopping}
        crafts.append(row)
    if with_sells:
        if made.goods is not None:
            picks = [p for p in result.buys if p.opp.strategy == "craft"]
            wanted = claims(adv, made.goods, picks, made.waits)
            base["kept"] = kept_rows(conn, made.goods, wanted)
        base["sells"] = sell_list(conn, user_id, base["kept"])
    return {
        **base,
        "needs_budget": False,
        "buys": buys,
        "crafts": crafts,
        "cooldowns": adv.cooldowns,
        "full": adv.full,
        "totals": {
            "budget": result.budget,
            "held": result.spent,
            "used": result.used,
            "capital": result.capital,
            "exp_profit": result.exp_profit,
            "cons_profit": result.cons_profit,
        },
        "skipped": result.skipped,
    }


# -- the counter of other plans (P09B decision 1, spec 09) -------------------------------

ACTIVE_DAYS = 7
PLAN_CACHE_S = 900.0
_plan_cache: dict[int, tuple[tuple[Any, ...], float, frozenset[personal.Key]]] = {}
_cache_lock = threading.Lock()


def active_users(conn: psycopg.Connection) -> list[int]:
    """Users counted in other users' rows: enabled, seen within `ACTIVE_DAYS` days and a
    budget set (a user without a budget has no plan)."""
    return [
        int(u)
        for (u,) in conn.execute(
            "SELECT u.user_id FROM app_user u JOIN user_setting b"
            " ON b.user_id = u.user_id AND b.key = 'budget'"
            " WHERE NOT u.disabled AND u.last_seen_at > now() - make_interval(days => %s)"
            " AND jsonb_typeof(b.value) = 'number' AND (b.value #>> '{}')::numeric > 0"
            " ORDER BY u.user_id",
            (ACTIVE_DAYS,),
        ).fetchall()
    ]


def _stamp(conn: psycopg.Connection, uid: int) -> tuple[Any, ...]:
    row = conn.execute(
        "SELECT (SELECT count(*) FROM opportunity WHERE active),"
        " (SELECT max(opp_id) FROM opportunity WHERE active),"
        " (SELECT max(updated_at) FROM user_setting WHERE user_id = %s),"
        " (SELECT count(*) FROM user_setting WHERE user_id = %s),"
        # the stock counts against the budget (P15) and the crafts use it: an edit of any field
        # of a trade can change the plan
        " (SELECT row(count(*), sum(hash_record_extended(t, 0)))::text FROM trade t"
        " WHERE t.user_id = %s)",
        (uid, uid, uid),
    ).fetchone()
    return tuple(row) if row else ()


def plan_keys(
    conn: psycopg.Connection, houses: tuple[int, ...], uid: int
) -> frozenset[personal.Key]:
    """The rows of a user's current plan, cached until the opportunities or the user's
    settings change (or `PLAN_CACHE_S` passes)."""
    stamp = _stamp(conn, uid)
    now = time.monotonic()
    with _cache_lock:
        hit = _plan_cache.get(uid)
    if hit is not None and hit[0] == stamp and now - hit[1] < PLAN_CACHE_S:
        return hit[2]
    body = build_plan(conn, houses, uid, with_sells=False)
    keys = frozenset(row_key(r) for r in body["buys"] + body["crafts"])
    with _cache_lock:
        _plan_cache[uid] = (stamp, now, keys)
    return keys


def other_plans(
    conn: psycopg.Connection, houses: tuple[int, ...], uid: int
) -> dict[personal.Key, int]:
    """For each row key, how many other active users have it in their current plan."""
    return personal.count_others(plan_keys(conn, houses, u) for u in active_users(conn) if u != uid)
