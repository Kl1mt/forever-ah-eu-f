"""P10 endpoints: trades, CSV import and export, positions, profit and loss, net worth,
wallet (spec 09 sections 1 and 3).

Every write replays the user's whole ledger with the change first (`fah.ledger.store`);
a change that would leave it inconsistent (selling more than held) is a 400 naming the
trade. The GET endpoints take `user` for the admin's read-only view of another user's
ledger (P09B decision 2).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

import psycopg
from fastapi import Depends, Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.addon import store as addon_store
from fah.addon.model import GUESS
from fah.api.common import (
    JSON,
    ApiError,
    Page,
    RawBody,
    page_params,
    paged,
    parse_json,
    utc_now,
)
from fah.api.market import _st, _uid
from fah.api.places import OwnPlace
from fah.api.routes import Conn, private
from fah.ledger import core, csvio, store
from fah.metadata.vendor_refuses import VENDOR_REFUSES
from fah.strategy import advisor, craft_job, generate, reagents
from fah.strategy import crafting as cr
from fah.strategy import strategies as st

STRATEGIES = ("dip", "route", "vendor", "cycle", "craft")
MAX_COPPER = 10**15
MAX_QTY = 10**7
NOTE_MAX = 500
NETWORTH_MAX_DAYS = 400
RANGE_FLOOR = date(2000, 1, 1)  # no trade is older; keeps day arithmetic inside the calendar


# -- helpers -----------------------------------------------------------------------------


def target_user(request: Request, user: int | None) -> int:
    """The session user, or (admins only) the user asked for, read-only."""
    me = _uid(request)
    if user is None or user == me:
        return me
    if not request.state.user.is_admin:
        raise ApiError(403, "admin only")
    return user


def _body(raw: bytes) -> dict[str, Any]:
    try:
        body = parse_json(raw)
    except ValueError as exc:
        raise ApiError(400, "body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise ApiError(400, "body must be a JSON object")
    return body


def _int(
    body: dict[str, Any], key: str, *, required: bool = False, lo: int = 0, hi: int = MAX_COPPER
) -> int | None:
    v = body.get(key)
    if v is None or v == "":
        if required:
            raise ApiError(400, f"{key} is required")
        return None
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ApiError(400, f"{key} must be a whole number from {lo} to {hi}")
    return v


def _not_future(ts: datetime) -> datetime:
    """A trade's time, for the form and the CSV import alike: a trade in the future (a
    typo in the year) would show as held and could not be sold today."""
    if ts > utc_now() + timedelta(minutes=5):
        raise ApiError(400, "ts must not be in the future")
    return ts


def _ts(v: Any) -> datetime:
    if v is None or v == "":
        return utc_now()
    if not isinstance(v, str):
        raise ApiError(400, "ts must be an ISO 8601 time")
    try:
        ts = csvio.parse_ts(v)
    except csvio.CsvError as exc:
        raise ApiError(400, str(exc)) from exc
    return _not_future(ts)


def _money(
    side: str, qty: int, unit_price: int | None, total: int | None, cut: int | None, cut_bps: int
) -> tuple[int, int, int]:
    """`core.complete_money` inside the limits of the ledger, for the form and the CSV
    import alike: the quantity up to `MAX_QTY`, and the unit price, the total and the cut
    up to `MAX_COPPER`, also when the total is computed from the unit price. A unit price
    and a total given together must agree (`core.money_agrees`)."""
    if abs(qty) > MAX_QTY:
        raise ApiError(400, f"qty must be a whole number from {-MAX_QTY} to {MAX_QTY}")
    both = unit_price is not None and total is not None
    unit, total, cut = core.complete_money(side, qty, unit_price, total, cut, cut_bps)
    if both and not core.money_agrees(qty, unit, total):
        raise ApiError(
            400,
            f"unit price {unit} x {abs(qty)} is not the total {total}; give one of the two",
        )
    if max(unit, total, cut) > MAX_COPPER:
        raise ApiError(400, "the unit price, the total and the cut must be at most 10^15 copper")
    return unit, total, cut


def base_skus(conn: psycopg.Connection, items: Collection[int]) -> dict[int, int]:
    """The sku without variant of each item, or its first one; none for an item never listed."""
    rows = conn.execute(
        "SELECT DISTINCT ON (item_id) item_id, sku_id FROM sku WHERE item_id = ANY(%s)"
        " ORDER BY item_id, (bonus_key <> ''), sku_id",
        (sorted(items),),
    ).fetchall()
    return {int(i): int(s) for i, s in rows}


def _base_sku(conn: psycopg.Connection, item_id: int) -> int | None:
    return base_skus(conn, [item_id]).get(item_id)


def _sku_exists(conn: psycopg.Connection, sku: int) -> bool:
    return conn.execute("SELECT 1 FROM sku WHERE sku_id = %s", (sku,)).fetchone() is not None


def _ledger_error(exc: core.LedgerError) -> ApiError:
    return ApiError(400, exc.message)


def parse_trade(
    conn: psycopg.Connection,
    body: dict[str, Any],
    houses: tuple[int, ...],
    cuts: dict[int, int],
    *,
    trade_id: int = 0,
    batch: int | None = None,
    source: str = "form",
) -> core.Trade:
    """A trade from a form body; money completed as `core.complete_money`."""
    side = body.get("side")
    if side not in core.SIDES:
        raise ApiError(400, f"side must be one of: {', '.join(core.SIDES)}")
    house = _int(body, "house_id", required=True, hi=10**5)
    assert house is not None
    if house not in houses:
        raise ApiError(400, f"house_id must be one of: {', '.join(map(str, houses))}")
    sku = _int(body, "sku_id", hi=2**31 - 1)
    if sku is None:
        item = _int(body, "item_id", hi=2**31 - 1)
        if item is None:
            raise ApiError(400, "sku_id or item_id is required")
        sku = _base_sku(conn, item)
        if sku is None:
            raise ApiError(400, f"item {item} has never been listed (no sku)")
    elif not _sku_exists(conn, sku):
        raise ApiError(400, f"unknown sku {sku}")
    qty = _int(body, "qty", required=True, lo=-MAX_QTY, hi=MAX_QTY)
    assert qty is not None
    to_house = _int(body, "to_house", hi=10**5)
    if to_house is not None and to_house not in houses:
        raise ApiError(400, f"to_house must be one of: {', '.join(map(str, houses))}")
    strategy = body.get("strategy") or None
    if strategy is not None and strategy not in STRATEGIES:
        raise ApiError(400, f"strategy must be one of: {', '.join(STRATEGIES)}")
    note = body.get("note") or ""
    if not isinstance(note, str) or len(note) > NOTE_MAX or "\x00" in note:
        raise ApiError(400, f"note must be text of at most {NOTE_MAX} characters")
    try:
        unit, total, cut = _money(
            side,
            qty,
            _int(body, "unit_price"),
            _int(body, "total"),
            _int(body, "cut"),
            cuts.get(house, 500),
        )
        t = core.Trade(
            trade_id=trade_id,
            ts=_ts(body.get("ts")),
            house_id=house,
            sku_id=sku,
            side=side,
            qty=qty,
            unit_price=unit,
            total=total,
            cut=cut,
            strategy=strategy,
            opp_id=_int(body, "opp_id", hi=2**62),
            batch=batch,
            to_house=to_house,
            note=note,
            source=source,
        )
        core.check_shape(t)
    except core.LedgerError as exc:
        raise _ledger_error(exc) from exc
    return t


def _trade_json(t: core.Trade) -> dict[str, Any]:
    return {
        "trade_id": t.trade_id,
        "ts": t.ts,
        "house_id": t.house_id,
        "sku_id": t.sku_id,
        "side": t.side,
        "qty": t.qty,
        "unit_price": t.unit_price,
        "total": t.total,
        "cut": t.cut,
        "strategy": t.strategy,
        "opp_id": t.opp_id,
        "batch": t.batch,
        "to_house": t.to_house,
        "note": t.note,
        "source": t.source,
    }


def advice_for(
    conn: psycopg.Connection, uid: int, opp_ids: Collection[int]
) -> dict[int, dict[str, Any]]:
    """The opportunities as this user saw them (selected and sized, P09B), else as stored."""
    from fah.api.opportunities import user_advice  # late: opportunities imports market

    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT opp_id, strategy, profile, snapshot_ts, qty, buy_cost, sell_price,"
            " exp_profit, cons_profit, days_to_sell, sku_id, buy_house, sell_house, recipe_id,"
            " details, user_id, active FROM opportunity WHERE opp_id = ANY(%s)",
            (list(opp_ids),),
        ).fetchall()
    out: dict[int, dict[str, Any]] = {}
    offered = set()  # items of the plans that are not over yet
    for stored in rows:
        owner, active = stored.pop("user_id"), stored.pop("active")
        stored["units"] = _units(stored, stored.pop("details"))
        # Craft rows belong to one user (0: the shared run); another user's is not advice
        # this user saw (P13 security review).
        if owner in (None, 0, uid):
            out[stored["opp_id"]] = stored
            if active:
                offered.add(stored["sku_id"])
    if offered:  # one question for all: each replays the user's whole ledger
        sized = ("qty", "buy_cost", "sell_price", "exp_profit", "cons_profit", "days_to_sell")
        for r in user_advice(conn, uid, skus=offered).rows:
            if r["opp_id"] in out:
                out[r["opp_id"]] |= {k: r[k] for k in sized} | {"units": _units(r, r["details"])}
    return out


def _units(row: Mapping[str, Any], details: Mapping[str, Any] | None) -> int:
    """The units of a plan: a craft's `qty` counts crafts."""
    made = (details or {}).get("units") if row["strategy"] == "craft" else None
    return int(made or row["qty"])


# -- trades ------------------------------------------------------------------------------


@private.get("/trades")
@store.one_at_a_time
def list_trades(
    request: Request,
    conn: Conn,
    page: Annotated[Page, Depends(page_params)],
    user: int | None = Query(None),
    sku: int | None = Query(None),
    house: int | None = Query(None),
    side: str | None = Query(None),
    strategy: str | None = Query(None),
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
) -> Response:
    """The ledger, newest first, with item fields and per trade the realized profit
    (sales) or the computed cost (crafted products). `cut_computed`: the stored cut is
    the one `core.complete_money` computes, not one the user typed; the edit form then
    sends no cut, so that an edit of the price, quantity or house computes it again."""
    uid = target_user(request, user)
    trades = store.load_trades(conn, uid)
    led = core.replay(trades)
    profit: dict[int, int] = {}
    for r in led.realized:
        profit[r.trade_id] = profit.get(r.trade_id, 0) + r.profit
    sel = [
        t
        for t in trades
        if (sku is None or t.sku_id == sku)
        and (house is None or house in (t.house_id, t.to_house))
        and (side is None or t.side == side)
        and (strategy is None or t.strategy == strategy)
        and (date_from is None or core.realm_day(t.ts) >= date_from)
        and (date_to is None or core.realm_day(t.ts) <= date_to)
    ]
    sel.reverse()
    total = len(sel)
    sel = sel[page.offset : page.offset + page.limit]
    items = store.item_fields(conn, sorted({t.sku_id for t in sel}))
    cuts = store.cut_map(conn)
    out = []
    for t in sel:
        row = {**(items.get(t.sku_id) or {}), **_trade_json(t)}
        bps = cuts.get(t.house_id, 500)
        computed = core.complete_money(t.side, t.qty, t.unit_price, t.total, None, bps)[2]
        row["cut_computed"] = t.cut == computed
        row["realized"] = profit.get(t.trade_id)
        row["craft_cost"] = led.craft_cost.get(t.trade_id)
        out.append(row)
    return JSON(paged(out, total, page, user_id=uid))


@private.post("/trades")
def create_trade(request: Request, raw: RawBody, conn: Conn) -> Response:
    """Log a trade. With `opp_id` the prediction is kept for advice scoring; with
    `move_to` a buy is followed by a move of the units to that house (a route)."""
    body = _body(raw)
    uid = _uid(request)
    houses = _st(request).settings.houses
    cuts = store.cut_map(conn)
    t = parse_trade(conn, body, houses, cuts)
    advice = None
    if t.opp_id is not None:
        advice = advice_for(conn, uid, [t.opp_id]).get(t.opp_id)
        if advice is None:
            raise ApiError(400, f"unknown opportunity {t.opp_id}")
        if advice["strategy"] != "craft" and (
            t.sku_id != advice["sku_id"] or (t.side == "buy" and t.house_id != advice["buy_house"])
        ):
            # The link feeds advice scoring and the units other users no longer see.
            raise ApiError(
                400,
                f"opportunity {t.opp_id} is for another item or house; log this trade without it",
            )
        if t.strategy is None:
            t = replace(t, strategy=advice["strategy"])
    adds = [store.NewTrade(t, advice)]
    move_to = _int(body, "move_to", hi=10**5)
    if move_to is not None:
        if t.side != "buy" or move_to == t.house_id or move_to not in houses:
            raise ApiError(400, "move_to needs a buy and another known house")
        mv = replace(
            t, side="move", to_house=move_to, unit_price=0, total=0, cut=0, opp_id=None, note=""
        )
        adds.append(store.NewTrade(mv))
    try:
        ids = store.change(conn, uid, add=adds)
    except core.LedgerError as exc:
        raise _ledger_error(exc) from exc
    return JSON({"trade_ids": ids}, status_code=201)


# `:int`, or "import" would be an id too: a PUT there may send 6 MB and has no `OwnPlace`.
@private.put("/trades/{trade_id:int}")
def update_trade(request: Request, raw: RawBody, conn: Conn, trade_id: int) -> Response:
    """Edit a trade: the body replaces the row, with two exceptions. The trade keeps its
    `opp_id` and the body's is ignored (the prediction was kept when the trade was logged;
    an edit that dropped the link would empty the deal's score). A body without `ts`
    keeps the trade's time: the ledger is ordered by time, so an edit of a note must not
    move the trade ("now" is the default of a new trade only). A trade of the addon becomes
    the user's own word (`form`): no import makes it again (spec 13 section 3.8). The move
    that was logged with a purchase follows it; bought where it leads to, there is none."""
    body = _body(raw)
    uid = _uid(request)
    trades = store.load_trades(conn, uid)
    old = next((t for t in trades if t.trade_id == trade_id), None)
    if old is None:
        raise ApiError(404, "no such trade")
    t = parse_trade(
        conn,
        {**body, "opp_id": None},
        _st(request).settings.houses,
        store.cut_map(conn),
        trade_id=trade_id,
        batch=old.batch,
        source=_own(old),
    )
    ts = old.ts if body.get("ts") in (None, "") else t.ts
    t = replace(t, opp_id=old.opp_id, made_for=old.made_for, ts=ts)
    if old.batch is not None and t.side != old.side:
        raise ApiError(400, "a craft row keeps its side; delete the craft instead")
    update, delete = {trade_id: t}, set()
    move = _move_of(old, trades) if t.side == "buy" else None
    if move and move.to_house == t.house_id:
        delete = {move.trade_id}
    elif move:
        same = {name: getattr(t, name) for name in ("ts", "house_id", "sku_id", "qty", "strategy")}
        update[move.trade_id] = replace(move, **same, source=_own(move))
    try:
        store.change(conn, uid, update=update, delete=delete)
    except core.LedgerError as exc:
        raise _ledger_error(exc) from exc
    except KeyError as exc:  # deleted by another request since it was read above
        raise ApiError(404, "no such trade") from exc
    return JSON({"trade_id": trade_id})


def _own(t: core.Trade) -> str:
    """The `source` of a trade that the user has edited."""
    return "form" if t.source in ("addon", GUESS) else t.source


def _move_of(buy: core.Trade, trades: list[core.Trade]) -> core.Trade | None:
    """The move that was logged with a purchase: by `move_to`, or by the import for a plan that
    sells on another house (spec 13 section 3.10)."""
    mine = [t for t in trades if t.sku_id == buy.sku_id and t.source != GUESS]
    return core.carried(mine).get(buy.trade_id)


def _merchant_sale(conn: psycopg.Connection, trade_id: int) -> set[int]:
    """The rows that the import wrote for a sale to a merchant of which this trade is a row too,
    one for each house: whoever deletes one deletes both (spec 13 section 3.7). Also when the user
    has edited this one: the next booking would make the whole sale again from the row that is
    left. The rows of a sale rest on the same records; two sales share at most a line of buying
    back."""
    rows = conn.execute(
        "SELECT a.trade_id FROM addon_trade mine JOIN addon_trade a USING (user_id, record_id)"
        " JOIN trade t ON t.trade_id = a.trade_id"
        " WHERE mine.trade_id = %(id)s AND t.side = 'vendor_sell' AND t.source = 'addon'"
        " GROUP BY a.trade_id"
        " HAVING count(*) = (SELECT count(*) FROM addon_trade WHERE trade_id = %(id)s)",
        {"id": trade_id},
    )
    return {i for (i,) in rows}


@private.delete("/trades/{trade_id:int}")
def delete_trade(request: Request, conn: Conn, trade_id: int) -> Response:
    """Delete a trade; a craft row deletes its whole craft (the `batch`) and the crafts of its
    reagents that were logged with it (`made_for`), a purchase the move that was logged with it,
    a sale to a merchant what the import wrote for it on the other house. Those crafts of the
    reagents stay when something else has used what they made meanwhile."""
    uid = _uid(request)
    trades = store.load_trades(conn, uid)
    old = next((t for t in trades if t.trade_id == trade_id), None)
    if old is None:
        raise ApiError(404, "no such trade")
    ids = {trade_id} | _merchant_sale(conn, trade_id)
    parts: set[int] = set()
    if old.batch is not None:
        ids |= {t.trade_id for t in trades if t.batch == old.batch}
        parts = {t.trade_id for t in trades if t.made_for == old.batch}
    if move := _move_of(old, trades):
        ids.add(move.trade_id)
    if parts:
        try:
            core.validate(t for t in trades if t.trade_id not in ids | parts)
            ids |= parts
        except core.LedgerError:
            pass
    try:
        store.change(conn, uid, delete=ids)
    except core.LedgerError as exc:
        raise _ledger_error(exc) from exc
    except KeyError as exc:  # a double click: the first request deleted it meanwhile
        raise ApiError(404, "no such trade") from exc
    return JSON({"deleted": sorted(ids)})


@private.post("/trades/craft")
def craft(request: Request, raw: RawBody, conn: Conn) -> Response:
    """ "Crafted k": one `craft_in` row per reagent and one `craft_out` row, tied by a
    batch. "Held" is the stock at the craft's time or the stock now, whichever is smaller. Of a
    reagent that is not held, one that vendors sell is bought at their price first (a `buy`
    row), and one that the user's professions make of goods they hold gets its craft logged
    first, with a batch of its own (`made` in the answer; `made_for` ties it to this craft).
    Any other is a 400 that says what to do. With `opp_id` (the craft plan the user followed)
    the goods are those that the daily plan has put into its row (`goods_of_craft`), and the
    prediction is kept on the product row for advice scoring, as "I bought this" keeps it on
    a buy; an id that is not a craft plan of this recipe is a 400."""
    from fah.api.opportunities import goods_of_craft  # late: opportunities imports this module

    body = _body(raw)
    uid = _uid(request)
    houses = _st(request).settings.houses
    recipe = _int(body, "recipe_id", required=True, hi=2**31 - 1)
    k = _int(body, "crafts", required=True, lo=1, hi=10_000)
    assert recipe is not None and k is not None
    opp_id = _int(body, "opp_id", hi=2**62)
    advice = None
    if opp_id is not None:
        advice = advice_for(conn, uid, [opp_id]).get(opp_id)
        if advice is None:
            raise ApiError(400, f"unknown opportunity {opp_id}")
        if advice["strategy"] != "craft" or advice["recipe_id"] != recipe:
            raise ApiError(
                400,
                f"opportunity {opp_id} is no craft plan of this recipe; log the craft without it",
            )
    house = _int(body, "house_id", hi=10**5) or generate.load_settings(conn, uid).home_house
    if house not in houses:
        raise ApiError(400, f"house_id must be one of: {', '.join(map(str, houses))}")
    ts = _ts(body.get("ts"))
    r = _recipe(conn, recipe)
    if r is None:
        raise ApiError(400, "unknown recipe or a recipe without a product")
    if _base_sku(conn, r.product) is None:
        raise ApiError(400, "the product has never been listed (no sku)")
    out_qty = _int(body, "product_qty", lo=1, hi=MAX_QTY)
    trades = store.load_trades(conn, uid)
    # A back-dated craft: a reagent bought after the craft's time cannot have gone into
    # it, and one sold since is gone. The smaller of the two stocks counts as held.
    now = stock_of(conn, core.replay(trades).open_positions(), house)
    then = stock_of(conn, core.replay(t for t in trades if t.ts <= ts).open_positions(), house)
    held = {item: min(n, then.get(item, 0)) for item, n in now.items()}
    vendor = {int(i): int(p) for i, p in conn.execute("SELECT item_id, price FROM vendor_item")}
    cs = craft_job.load_craft_settings(conn, uid, house)
    horizon = generate.load_settings(conn, uid).horizon_days
    makers, limits = craft_job.sub_crafts(craft_job.load_recipes(conn), cs, horizon)
    # of a row of the plan the goods that the plan has put into it, so that no other row changes
    mine = goods_of_craft(conn, uid, house, recipe, k) if advice is not None else None
    stock = held if mine is None else {i: min(n, held.get(i, 0)) for i, n in mine.items()}
    got = reagents.supply(r, k, stock, vendor, makers, limits)
    if got.short:
        got = reagents.supply(r, k, held, vendor, makers, limits)
    if got.short:
        raise ApiError(400, _short(conn, r, k, got.short, now, ts))

    items = {i for s in got.steps for i in (*s.used, s.recipe.product)}
    skus = base_skus(conn, items)
    if unlisted := items - skus.keys():
        names = ", ".join(sorted(_item_names(conn, unlisted).values()))
        raise ApiError(400, f"never listed so far (no sku): {names}")
    batches = [store.next_batch(conn) for _ in got.steps]
    adds: list[store.NewTrade] = []
    for step, batch in zip(got.steps, batches, strict=True):
        main = batch == batches[-1]
        base = core.Trade(
            trade_id=0,
            ts=ts,
            house_id=house,
            sku_id=skus[step.recipe.product],
            side="craft_in",
            qty=1,
            unit_price=0,
            total=0,
            strategy="craft",
            batch=batch,
            source="craft",
            made_for=None if main else batches[-1],
        )
        for item, n in step.used.items():
            row = replace(base, sku_id=skus[item], qty=n)
            if missing := step.bought.get(item):
                bought = replace(row, side="buy", qty=missing, batch=None, made_for=None)
                price = vendor[item]
                bought = replace(bought, unit_price=price, total=price * missing)
                adds.append(store.NewTrade(replace(bought, note=core.VENDOR_NOTE)))
            adds.append(store.NewTrade(row))
        out = replace(base, side="craft_out", qty=step.made)
        if main:
            out = replace(out, qty=out_qty or step.made, opp_id=opp_id)
        adds.append(store.NewTrade(out, advice if main else None))
    try:
        ids = store.change(conn, uid, add=adds)
    except core.LedgerError as exc:
        raise _ledger_error(exc) from exc
    names_of = _item_names(conn, items)
    made = [
        {
            "recipe_id": s.recipe.recipe_id,
            "recipe": s.recipe.name,
            "crafts": s.crafts,
            "batch": batch,
            "item_id": s.recipe.product,
            "name": names_of[s.recipe.product],
            "qty": s.made,
            "used": [{"item_id": i, "name": names_of[i], "qty": n} for i, n in s.used.items()],
        }
        for s, batch in zip(got.steps[:-1], batches, strict=False)
    ]
    return JSON({"trade_ids": ids, "batch": batches[-1], "made": made}, status_code=201)


def _recipe(conn: psycopg.Connection, recipe_id: int) -> cr.RecipeDef | None:
    """The recipe to log, whatever its status, as long as it has a product."""
    row = conn.execute(
        "SELECT profession_id, name, crafted_item_id, yield_min, yield_max FROM recipe"
        " WHERE recipe_id = %s AND crafted_item_id IS NOT NULL",
        (recipe_id,),
    ).fetchone()
    if row is None:
        return None
    parts = conn.execute(
        "SELECT item_id, qty FROM recipe_reagent WHERE recipe_id = %s AND qty > 0 ORDER BY item_id",
        (recipe_id,),
    ).fetchall()
    profession, name, product, low, high = row
    reagents = tuple((int(i), int(n)) for i, n in parts)
    return cr.RecipeDef(recipe_id, profession, name, product, low, high, reagents)


def base_items(conn: psycopg.Connection, skus: Collection[int]) -> dict[int, int]:
    """By sku the item of those that a craft uses and makes: of one with variants the base one."""
    rows = conn.execute("SELECT item_id FROM sku WHERE sku_id = ANY(%s)", (sorted(skus),))
    base = base_skus(conn, {int(i) for (i,) in rows})
    return {sku: item for item, sku in base.items() if sku in skus}


def stock_of(
    conn: psycopg.Connection, positions: Collection[core.Position], house: int
) -> dict[int, int]:
    """The units held on one house by item id (`base_items`)."""
    held = {p.sku_id: p.qty for p in positions if p.house_id == house}
    return {item: held[sku] for sku, item in base_items(conn, held.keys()).items()}


def _item_names(conn: psycopg.Connection, items: Collection[int]) -> dict[int, str]:
    rows = conn.execute("SELECT item_id, name FROM item WHERE item_id = ANY(%s)", (sorted(items),))
    names = {int(i): str(n) for i, n in rows if n}
    return {i: names.get(i, f"item {i}") for i in items}


def _short(
    conn: psycopg.Connection,
    r: cr.RecipeDef,
    crafts: int,
    short: Mapping[int, int],
    now: Mapping[int, int],
    ts: datetime,
) -> str:
    """Why the craft cannot be logged, and what to do. A reagent may be held in full today and
    not at the craft's time, because its purchase was logged with a later one."""
    names = _item_names(conn, short)
    need = {item: per * crafts for item, per in r.reagents}
    late = [i for i in short if now.get(i, 0) >= need[i]]
    out = []
    if missing := [i for i in short if i not in late]:
        what = "; ".join(f"{names[i]}: need {need[i]}, hold {short[i]}" for i in missing)
        out.append(
            f"not enough reagents held: {what}. Log their purchase first. If you made them"
            " yourself, log that craft first, on the page of its recipe."
        )
    if late:
        what = "; ".join(
            f"{names[i]}: need {need[i]}, held {short[i]} then, {now[i]} now" for i in late
        )
        out.append(
            f"not held yet at the time of the craft: {what}. Give their purchase an earlier"
            " time (edit the trade on Inventory), or the craft a later one."
        )
    return " ".join(out)


# -- CSV ---------------------------------------------------------------------------------


def export_rows(conn: psycopg.Connection, uid: int) -> list[dict[str, Any]]:
    trades = store.load_trades(conn, uid)
    items = store.item_fields(conn, sorted({t.sku_id for t in trades}))
    return [
        {
            **_trade_json(t),
            "item_id": (items.get(t.sku_id) or {}).get("item_id"),
            "item_name": (items.get(t.sku_id) or {}).get("name"),
        }
        for t in trades
    ]


@private.get("/trades/export")
def export_trades(request: Request, conn: Conn, user: int | None = Query(None)) -> Response:
    uid = target_user(request, user)
    text = csvio.export(export_rows(conn, uid))
    return Response(
        text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="trades.csv"'},
    )


def import_csv(
    conn: psycopg.Connection, uid: int, text: str, houses: tuple[int, ...], *, dry_run: bool
) -> dict[str, Any]:
    """Parse, check and (unless `dry_run`) append the rows to the user's ledger in one
    transaction. Nothing is written when any row has an error. `duplicates`: how many of
    the file's rows the ledger already holds (`_same_trade`); the import appends them all
    the same (spec 09), so "Check" can warn before a file is imported a second time."""
    rows, errors = csvio.parse(text)
    n_lines = len(rows) + sum(1 for e in errors if e["line"] > 1)  # data lines read
    cuts = store.cut_map(conn)
    labels: dict[str, int] = {}
    adds: list[store.NewTrade] = []
    lines: list[int] = []
    for r in rows:
        try:
            if r.side not in core.SIDES:
                raise ApiError(400, f"side must be one of: {', '.join(core.SIDES)}")
            if r.house_id not in houses or (r.to_house is not None and r.to_house not in houses):
                raise ApiError(400, f"houses must be among: {', '.join(map(str, houses))}")
            sku = r.sku_id
            if sku is None:
                assert r.item_id is not None
                sku = _base_sku(conn, r.item_id)
                if sku is None:
                    raise ApiError(400, f"item {r.item_id} has never been listed (no sku)")
            elif not _sku_exists(conn, sku):
                raise ApiError(400, f"unknown sku {sku}")
            if r.strategy is not None and r.strategy not in STRATEGIES:
                raise ApiError(400, f"strategy must be one of: {', '.join(STRATEGIES)}")
            if r.opp_id is not None and not 0 <= r.opp_id <= 2**62:
                raise ApiError(400, "opp_id must be a whole number from 0 to 2^62")
            unit, total, cut = _money(
                r.side, r.qty, r.unit_price, r.total, r.cut, cuts.get(r.house_id, 500)
            )
            batch = None
            if r.batch is not None:
                if r.batch not in labels:
                    labels[r.batch] = 0 if dry_run else store.next_batch(conn)
                    labels[r.batch] = labels[r.batch] or -len(labels)
                batch = labels[r.batch]
            t = core.Trade(
                0,
                _not_future(r.ts),
                r.house_id,
                sku,
                r.side,
                r.qty,
                unit,
                total,
                cut,
                r.strategy,
                r.opp_id,
                batch,
                r.to_house,
                r.note[:NOTE_MAX],
                r.source[:40],
            )
            core.check_shape(t)
            adds.append(store.NewTrade(t))
            lines.append(r.line)
        except ApiError as exc:
            errors.append({"line": r.line, "message": exc.detail})
        except core.LedgerError as exc:
            errors.append({"line": r.line, "message": exc.message})
    existing = store.load_trades(conn, uid) if adds else []
    held = Counter(_same_trade(t) for t in existing)
    seen = Counter(_same_trade(n.trade) for n in adds)
    result: dict[str, Any] = {
        "dry_run": dry_run,
        "rows": n_lines,
        "valid": len(adds),
        "duplicates": sum(min(n, held[k]) for k, n in seen.items()),
        "errors": sorted(errors, key=lambda e: e["line"]),
        "imported": 0,
    }
    if errors or not adds:
        return result
    if dry_run:
        try:
            core.validate(
                existing
                + [replace(n.trade, trade_id=store.PROVISIONAL + i) for i, n in enumerate(adds)]
            )
        except core.LedgerError as exc:
            result["errors"] = [_line_of(exc, lines, store.PROVISIONAL)]
        return result
    try:
        ids = store.change(conn, uid, add=adds)
    except core.LedgerError as exc:
        result["errors"] = [_line_of(exc, lines, store.PROVISIONAL)]
        return result
    result["imported"] = len(ids)
    return result


def _same_trade(t: core.Trade) -> tuple[Any, ...]:
    """What makes a row of a file "already in the ledger": the same time, house, item,
    type, quantity and total (the user's answer to question 8 of the P15 review)."""
    return (t.ts, t.house_id, t.sku_id, t.side, t.qty, t.total)


def _line_of(exc: core.LedgerError, lines: list[int], base: int) -> dict[str, Any]:
    tid = exc.trade_id or 0
    if tid >= base and tid - base < len(lines):
        return {"line": lines[tid - base], "message": exc.message}
    return {"line": None, "message": f"an existing trade ({tid}): {exc.message}"}


@private.post("/trades/import")
def import_trades(
    request: Request, _place: OwnPlace, raw: RawBody, conn: Conn, dry_run: bool = Query(False)
) -> Response:
    """Append trades from CSV text (the body; columns in `fah.ledger.csvio`). `dry_run`
    reports what would be imported and writes nothing."""
    if len(raw) > 5_000_000:
        raise ApiError(413, "CSV larger than 5 MB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(400, "CSV must be UTF-8") from exc
    res = import_csv(conn, _uid(request), text, _st(request).settings.houses, dry_run=dry_run)
    return JSON(res, status_code=200 if not res["errors"] else 400)


# -- positions, profit and loss, net worth, wallet ---------------------------------------


def wallet_now(conn: psycopg.Connection, uid: int, led: core.Ledger) -> dict[str, Any]:
    anchors = store.anchors(conn, uid)
    last = anchors[-1] if anchors else None
    return {
        "set": None if last is None else {"copper": last.copper, "ts": last.ts},
        "estimated": core.wallet_at(utc_now() + timedelta(seconds=1), anchors, led.cash),
    }


# -- sell advice (spec 07 section 5) ------------------------------------------------------

ADVICE_TIERS = ("A", "B", "C", "D")  # advice for every sku with statistics


def _advice_json(a: advisor.Advice) -> dict[str, Any]:
    def opt(o: advisor.Option) -> dict[str, Any]:
        return {
            "name": o.name,
            "price": o.price,
            "net": o.net,
            "value": o.value,
            "duration": o.duration,
            "q": o.q,
            "expected_days": o.expected_days,
            "wait_days": o.wait_days,
            "horizon": o.horizon,
        }

    return {
        "option": None if a.option is None else opt(a.option),
        "options": [opt(o) for o in a.options],
        "profit": a.profit,
        "flags": list(a.flags),
        "loss": a.loss,
        "reason": a.reason,
        **a.details,
    }


def _price_then(conn: psycopg.Connection, house: int, p: core.Position) -> int | None:
    """The market median on the day the oldest lot was bought (or the last day before)."""
    if p.first_ts is None:
        return None
    row = conn.execute(
        "SELECT median_mkt FROM sku_day WHERE house_id = %s AND sku_id = %s"
        " AND median_mkt IS NOT NULL AND day <= %s ORDER BY day DESC LIMIT 1",
        (house, p.sku_id, core.realm_day(p.first_ts)),
    ).fetchone()
    return None if row is None else int(row[0])


def advise_positions(
    conn: psycopg.Connection,
    uid: int,
    opens: list[core.Position],
    items: dict[int, dict[str, Any]],
) -> dict[tuple[int, int], advisor.Advice]:
    """Sell advice per open position, from the current book, statistics and forecast."""
    settings = generate.load_settings(conn, uid)
    houses = generate.load_houses(conn)
    now = utc_now()
    loader = replace(settings, tiers=ADVICE_TIERS)
    out: dict[tuple[int, int], advisor.Advice] = {}
    by_house: dict[int, list[core.Position]] = {}
    for p in opens:
        by_house.setdefault(p.house_id, []).append(p)
    for h, ps in by_house.items():
        if h not in houses:
            continue
        skus = sorted({p.sku_id for p in ps})
        books = generate.load_books(conn, h, skus)
        stats, cycles = generate.load_stats(conn, houses[h][0], loader, now, skus)
        extra = {
            int(s): (f, fl)
            for s, f, fl in conn.execute(
                "SELECT sku_id, forecast, flags->'forecast_skill' FROM sku_stats"
                " WHERE house_id = %s AND sku_id = ANY(%s)",
                (h, skus),
            )
        }
        for p in ps:
            cyc = cycles.get(p.sku_id)
            window = None
            if cyc is not None and cyc.tradable and cyc.sell_start is not None:
                start = st.next_window_start(now, cyc.kind, cyc.sell_start)
                window = max(0.0, (start - now).total_seconds() / 3600)
            fc, skill = extra.get(p.sku_id, (None, None))
            out[(h, p.sku_id)] = advisor.advise(
                qty=p.qty,
                cost_basis=p.cost_basis,
                avg_cost=p.avg_cost,
                house=houses[h][0],
                book=books.get(p.sku_id, []),
                stats=stats.get(p.sku_id),
                vendor_sell=(items.get(p.sku_id) or {}).get("vendor_sell"),
                settings=settings,
                forecast=fc,
                skill=skill,
                window_hours=window,
                fv_then=_price_then(conn, h, p),
                vendor_buys=(items.get(p.sku_id) or {}).get("item_id") not in VENDOR_REFUSES,
            )
    return out


@store.one_at_a_time
def positions_body(
    conn: psycopg.Connection, uid: int, kept: Mapping[tuple[int, int], int] | None = None
) -> dict[str, Any]:
    """What `/api/positions` answers. `kept`: units per (house, sku) to leave out, those that the
    crafts of the plan need; of such a position the units that leave first are shown."""
    led = core.replay(store.load_trades(conn, uid))
    opens = led.open_positions()
    if kept:
        less = ((p, p.qty - kept.get((p.house_id, p.sku_id), 0)) for p in opens)
        opens = [core.first_units(p, n) for p, n in less if n > 0]
    cuts = store.cut_map(conn)
    keys = [(p.house_id, p.sku_id) for p in opens]
    prices = store.latest_prices(conn, keys)
    items = store.item_fields(conn, sorted({s for _, s in keys}))
    advice = advise_positions(conn, uid, opens, items)
    rows = []
    liq_total = fair_total = cost_total = 0
    liq_at_cost = fair_at_cost = 0  # the part of each total that is a cost, not a price
    for p in opens:
        pr = prices.get((p.house_id, p.sku_id)) or {}
        v = core.value(p.qty, pr.get("min_price"), pr.get("fv"), cuts.get(p.house_id, 500))
        cost_total += p.cost_basis
        liq_total += p.cost_basis if v.liquidation is None else v.liquidation
        fair_total += p.cost_basis if v.fair is None else v.fair
        liq_at_cost += p.cost_basis if v.liquidation is None else 0
        fair_at_cost += p.cost_basis if v.fair is None else 0
        rows.append(
            {
                **(items.get(p.sku_id) or {}),
                "house_id": p.house_id,
                "sku_id": p.sku_id,
                "qty": p.qty,
                "avg_cost": p.avg_cost,
                "cost_basis": p.cost_basis,
                "first_ts": p.first_ts,
                "strategies": sorted({lot.strategy for lot in p.lots if lot.strategy}),
                "min_price": pr.get("min_price"),
                "fv": pr.get("fv"),
                "liquidation": v.liquidation,
                "fair": v.fair,
                "unrealized": None if v.liquidation is None else v.liquidation - p.cost_basis,
                "advice": _advice_json(a) if (a := advice.get((p.house_id, p.sku_id))) else None,
            }
        )
    rows.sort(key=lambda r: -r["cost_basis"])
    wallet = wallet_now(conn, uid, led)
    return {
        "user_id": uid,
        "items": rows,
        # A position that is not listed (no fair value) counts at its cost, as in the net
        # worth series; `*_at_cost` is that part, so a page never shows it as a price.
        "totals": {
            "cost_basis": cost_total,
            "liquidation": liq_total,
            "fair": fair_total,
            "liquidation_at_cost": liq_at_cost,
            "fair_at_cost": fair_at_cost,
        },
        "wallet": wallet,
        "net_worth": None if wallet["estimated"] is None else wallet["estimated"] + liq_total,
    }


@private.get("/positions")
def positions(request: Request, conn: Conn, user: int | None = Query(None)) -> Response:
    """Open positions (first in, first out) with value and sell advice. `snapshots`: per
    house that holds a position, the time its prices are complete to, its age and the
    stale flag (the block of `/api/opportunities`): the lowest prices, the values and the
    advice are built on that book. `addon_ts`: the time of the newest record of the user's
    addon, also when nothing of it is booked yet; null in the admin's view of another user."""
    from fah.api.opportunities import snapshots  # late: opportunities imports this module

    uid = target_user(request, user)
    body = positions_body(conn, uid)
    body["snapshots"] = snapshots(conn, tuple(sorted({r["house_id"] for r in body["items"]})))
    body["addon_ts"] = addon_store.newest(conn, uid) if uid == _uid(request) else None
    return JSON(body)


def _floor(last: date) -> date:
    """`to`, refused before `RANGE_FLOOR`: the ranges count days back from it."""
    if last < RANGE_FLOOR:
        raise ApiError(400, f"to must not be before {RANGE_FLOOR}")
    return last


def _range(first: date | None, last: date | None, days: int) -> tuple[date, date]:
    today = core.realm_day(utc_now())
    last = _floor(last or today)
    first = first or last - timedelta(days=days - 1)
    if first > last:
        raise ApiError(400, "from must not be after to")
    return first, last


@store.one_at_a_time
def pnl_body(
    conn: psycopg.Connection, uid: int, group: str, first: date, last: date
) -> dict[str, Any]:
    led = core.replay(store.load_trades(conn, uid))
    rows = core.pnl(led.realized, group, first, last)
    out: list[dict[str, Any]] = [
        {
            "key": r.key,
            "qty": r.qty,
            "proceeds": r.proceeds,
            "cost": r.cost,
            "deposits_lost": r.deposits_lost,
            "profit": r.profit,
            "trades": r.trades,
        }
        for r in rows
    ]
    if group == "item":
        items = store.item_fields(conn, sorted(int(r["key"]) for r in out if r["key"] is not None))
        for r in out:
            r.update(items.get(int(r["key"])) or {})
    out.sort(key=lambda r: str(r["key"]) if group == "day" else -r["profit"])
    return {
        "group": group,
        "from": first,
        "to": last,
        "rows": out,
        "total": core.pnl_total(led.realized, first, last),
    }


@private.get("/pnl")
def pnl(
    request: Request,
    conn: Conn,
    group: str = Query("day"),
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    user: int | None = Query(None),
) -> Response:
    """Realized profit by realm day, item, strategy or house (default: the last 30 days);
    the rows add up to `total`."""
    if group not in core.GROUPS:
        raise ApiError(400, f"group must be one of: {', '.join(core.GROUPS)}")
    first, last = _range(date_from, date_to, 30)
    return JSON(pnl_body(conn, target_user(request, user), group, first, last))


@store.one_at_a_time
def advice_scores_body(conn: psycopg.Connection, uid: int) -> dict[str, Any]:
    """Acted-on opportunities (trades logged with `opp_id`): the prediction kept at "I
    bought this" (`trade_advice`, the first per opportunity) against the realized profit
    and days of the units sold so far (P10 task 7; P16 reads the same pairs)."""
    trades = store.load_trades(conn, uid)
    led = core.replay(trades)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT DISTINCT ON (opp_id) opp_id, strategy, coalesce(units, qty) AS units,"
            " exp_profit, cons_profit, days_to_sell FROM trade_advice WHERE user_id = %s"
            " ORDER BY opp_id, trade_id",
            (uid,),
        ).fetchall()
    preds = [
        core.Prediction(
            int(r["opp_id"]),
            r["strategy"],
            int(r["units"]),
            int(r["exp_profit"]),
            int(r["cons_profit"]),
            None if r["days_to_sell"] is None else float(r["days_to_sell"]),
        )
        for r in rows
    ]
    first: dict[int, core.Trade] = {}
    for t in trades:
        if t.opp_id is not None and t.opp_id not in first:
            first[t.opp_id] = t
    items = store.item_fields(conn, sorted({t.sku_id for t in first.values()}))
    out = []
    for s in core.score_advice(preds, trades, led.realized):
        t0 = first.get(s.opp_id)
        out.append(
            {
                **((items.get(t0.sku_id) or {}) if t0 else {}),
                "opp_id": s.opp_id,
                "strategy": s.strategy,
                "sku_id": t0.sku_id if t0 else None,
                "house_id": t0.house_id if t0 else None,
                "ts": t0.ts if t0 else None,
                "bought": s.bought,
                "sold": s.sold,
                "pred_profit": s.pred_profit,
                "realized": s.realized,
                "error": s.error,
                "pred_days": s.pred_days,
                "days": s.days,
                "done": s.done,
            }
        )
    out.sort(key=lambda r: r["ts"] or datetime.min.replace(tzinfo=UTC), reverse=True)
    sold = [r for r in out if r["sold"] > 0]
    return {
        "user_id": uid,
        "items": out,
        "totals": {
            "pred_profit": sum(r["pred_profit"] for r in sold),
            "realized": sum(r["realized"] for r in sold),
        },
    }


@private.get("/advice-scores")
def advice_scores(request: Request, conn: Conn, user: int | None = Query(None)) -> Response:
    """Predicted against realized profit for the opportunities the user acted on."""
    return JSON(advice_scores_body(conn, target_user(request, user)))


@store.one_at_a_time
def networth_body(
    conn: psycopg.Connection, uid: int, first: date | None, last: date | None
) -> dict[str, Any]:
    trades = store.load_trades(conn, uid)
    anchors = store.anchors(conn, uid)
    starts = [core.realm_day(t.ts) for t in trades[:1]] + [
        core.realm_day(a.ts) for a in anchors[:1]
    ]
    today = core.realm_day(utc_now())
    if first is None:
        first = min(starts) if starts else today
    last = _floor(min(last or today, today))  # no point lies after today
    first = max(first, last - timedelta(days=NETWORTH_MAX_DAYS - 1))
    if first > last:
        raise ApiError(400, "from must not be after to")
    houses = {t.house_id for t in trades} | {t.to_house for t in trades if t.to_house is not None}
    lookup = store.close_min_lookup(
        conn, sorted(houses), sorted({t.sku_id for t in trades}), first, last
    )
    pts = core.net_worth_series(trades, anchors, lookup, store.cut_map(conn), first, last)
    return {
        "from": first,
        "to": last,
        "wallet_set": bool(anchors),
        "points": [
            {
                "day": p.day,
                "wallet": p.wallet,
                "positions": p.positions,
                "at_cost": p.at_cost,
                "cost_basis": p.cost_basis,
                "total": p.total,
            }
            for p in pts
        ],
    }


@private.get("/networth")
def networth(
    request: Request,
    conn: Conn,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    user: int | None = Query(None),
) -> Response:
    """One point per realm day: wallet + liquidation value of the positions at the day's
    last lowest price (spec 09 section 3)."""
    return JSON(networth_body(conn, target_user(request, user), date_from, date_to))


@private.get("/wallet")
def get_wallet(request: Request, conn: Conn, user: int | None = Query(None)) -> Response:
    uid = target_user(request, user)
    return JSON(wallet_now(conn, uid, core.replay(store.load_trades(conn, uid))))


@private.put("/wallet")
def put_wallet(request: Request, raw: RawBody, conn: Conn) -> Response:
    """The gold on the user's characters now (copper); the net worth follows the ledger's
    cash flows from here until the next entry."""
    body = _body(raw)
    copper = _int(body, "copper", required=True)
    assert copper is not None
    uid = _uid(request)
    store.set_wallet(conn, uid, copper, datetime.now(UTC))
    return JSON(wallet_now(conn, uid, core.replay(store.load_trades(conn, uid))))
