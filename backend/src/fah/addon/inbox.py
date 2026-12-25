"""The JSON of the import page (spec 13 sections 4 to 6): the list, the preview of a booking, and
the answers that come back.

The shapes are the types `AddonInbox`, `AddonPreview` and `AddonBookRequest` in
`frontend/src/lib/api.ts`. A field that is optional there is left out here, never null.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, get_args

from fah.addon.model import (
    DAY,
    Answer,
    AnswerError,
    Character,
    Hand,
    HandAnswer,
    LedgerChange,
    NewRow,
    Note,
    Opened,
    Plan,
    Proposal,
    Question,
    Request,
    Source,
    StockAnswer,
)
from fah.addon.store import UPLOAD_DAYS, Booking, Gap
from fah.ledger.core import LedgerError, Trade, order

NOT_BOOKED = 200  # lines of "Not booked" in one answer
HAND = 5  # trades logged by hand that an entry names when their units do not fit

INT, BIGINT = 2**31 - 1, 2**63 - 1  # what the columns hold
MAX_COST = 4 * 10**9  # of one unit; times the units of any row (INT) it still is a BIGINT
COST_KEY = re.compile(r"([1-9][0-9]{0,4}):([1-9][0-9]{0,9})")
SKU_KEY = re.compile(r"[1-9][0-9]{0,9}")
HANDS: tuple[HandAnswer, ...] = get_args(HandAnswer)


# --- the list ----------------------------------------------------------------------------


def page(
    opened: Opened,
    *,
    plans: Mapping[str, Plan],
    gaps: Sequence[Gap],
    bookings: Sequence[Booking],
    newest: datetime | None,
    offered: str | None,
    items: Mapping[int, Mapping[str, Any]],
) -> dict[str, Any]:
    """`AddonInbox`. `newest`: the time of the user's newest record. `offered`: the version of
    the addon that this server hands out. `items`: the fields of all `skus(opened)`."""
    source = opened.source
    dropped = source.since > source.now - UPLOAD_DAYS * DAY
    body = _list(opened, plans)
    return {
        "rev": opened.rev,
        "addon_ts": newest,
        "version": {"yours": _version(source), "offered": offered},
        "characters": [
            _character(who)
            for who in sorted(source.characters.values(), key=lambda who: (who.name, who.guid))
        ],
        "missing": [
            {"from": _time(gap.start), "to": _time(gap.end), "records": gap.records} for gap in gaps
        ],
        "complete_from": _time(source.since) if dropped else None,
        "behind": source.behind,
        "items": _items(body, items),
        **body,
        "gold": _gold(opened),
        "bookings": [{"booking": b.number, "at": b.at, "entries": b.entries} for b in bookings],
    }


def skus(opened: Opened, change: LedgerChange | LedgerError | None = None) -> set[int]:
    """The items that the list names, or with a `change` its preview."""
    body = _list(opened, {}) if change is None else _changes(opened.source, change)
    return set(_named(body))


def _list(opened: Opened, plans: Mapping[str, Plan]) -> dict[str, Any]:
    """Everything on the page that names items."""
    source = opened.source
    rows = opened.first.rows if opened.first else []
    held: Counter[str] = Counter()
    for new in rows:
        if new.row.side == "vendor_sell":
            held[new.key] += new.row.qty
    shown = [p for p in opened.found.proposals if p.key not in opened.hidden]
    questions: dict[str, Question] = {}
    for p in shown:
        for q in p.questions:
            questions.setdefault(q.id, q)
    different = [line for line in opened.stock if line.ledger != line.game]
    not_booked, not_booked_total = _not_booked(opened)
    return {
        "questions": [
            {
                "id": q.id,
                "what": q.what,
                "choices": list(q.choices),
                "guid": q.guid,
                "ts": _time(q.ts),
                "name": q.name,
            }
            for q in questions.values()
        ],
        "entries": [
            _entry(p, source.trades, held=held.get(p.key), plan=plans.get(p.key)) for p in shown
        ],
        "unknown": _unknown(rows),
        "refused": refusal(source, opened.refused) if opened.refused else None,
        "stock": [
            {"sku_id": line.sku, "ledger": line.ledger, "game": line.game}
            | ({"open": True} if line.open else {})
            for line in different
        ],
        "stock_equal": len(opened.stock) - len(different),
        "not_booked": not_booked,
        "not_booked_total": not_booked_total,
    }


def _entry(
    p: Proposal, trades: Mapping[int, Trade], *, held: int | None, plan: Plan | None
) -> dict[str, Any]:
    """`AddonEntry`. `held`: units that a booking of all ticked entries sells to a merchant."""
    house, sku, qty, total = _about(p, trades)
    reagents: Counter[int | None] = Counter()  # crafts that are one entry share them
    for r in p.rows:
        if r.side == "craft_in":
            reagents[r.sku] += r.qty
    optional = {
        "name": p.name if sku is None else None,
        "cut": sum(r.cut for r in p.rows) if p.kind == "sale" else None,
        "crafts": p.crafts or None,
        "reagents": [{"sku_id": r, "qty": n} for r, n in reagents.items()] or None,
        "letter_units": p.shown,
        "held": held if held is not None and held < qty else None,
        "short": p.short or None,
        "questions": [q.id for q in p.questions] or None,
        "hand": _hand(p.hand, trades) if p.hand else None,
        "after": p.after or None,
        "plan": {"opp_id": plan.opp_id, "strategy": plan.strategy} if plan else None,
        "trade": _trade(trades[p.changes[0].trade_id]) if p.kind == "correction" else None,
    }
    return {
        "key": p.key,
        "kind": p.kind,
        "guid": p.guid,
        "ts": _time(p.ts),
        "house_id": house,
        "sku_id": sku,
        "qty": qty,
        "total": total,
    } | {name: value for name, value in optional.items() if value is not None}


def _about(p: Proposal, trades: Mapping[int, Trade]) -> tuple[int | None, int | None, int, int]:
    """House, item, units and money of an entry; house and item are None while they are asked.
    Of a correction those of the trade that it changes, and by how much it changes."""
    if p.kind == "correction":
        t = trades[p.changes[0].trade_id]
        qty, total = sum(c.qty for c in p.changes), sum(c.total for c in p.changes)
        return t.house_id, t.sku_id, qty, total
    rows = [r for r in p.rows if r.side != "craft_in"]
    return (
        None if any(r.house is None for r in rows) else rows[0].house,
        None if any(r.sku is None for r in rows) else rows[0].sku,
        sum(r.qty for r in rows),
        sum(r.total for r in rows),
    )


def _hand(hand: Hand, trades: Mapping[int, Trade]) -> dict[str, Any]:
    named = hand.trades if hand.answer else hand.trades[:HAND]
    refs = [_trade(trades[i]) for i in named]
    return {
        "trades": [{k: v for k, v in ref.items() if k != "side"} for ref in refs],
        "answer": hand.answer,
    }


def _unknown(rows: Iterable[NewRow]) -> list[dict[str, Any]]:
    """`AddonUnknown`, per house and item. Units that a trade of the ledger lacks have no `key`
    and are left out, because a typed cost holds for the entries of its booking alone."""
    units: Counter[tuple[int, int]] = Counter()
    for new in rows:
        if new.why == "unknown" and new.key:
            t = new.row.trade(0)
            units[t.house_id, t.sku_id] += t.qty
    return [{"house_id": h, "sku_id": sku, "qty": n} for (h, sku), n in sorted(units.items())]


def _not_booked(opened: Opened) -> tuple[list[dict[str, Any]], int]:
    """The newest `AddonNotBooked`, and how many there are. What can be put back and what an
    entry waits for is never cut: the user would look for it."""
    found = opened.found
    awaited = {key for p in found.proposals for key in p.after}
    lines = [
        (n.ts, n.key in awaited, _line(n, n.reason, n.sku, n.qty, n.total)) for n in found.notes
    ]
    for closed in found.closed:
        p = closed.proposal
        if p.kind == "correction" and not any(c.qty or c.total for c in p.changes):
            continue  # it would change nothing; only an undo asks for it
        _, sku, qty, total = _about(p, opened.source.trades)
        lines.append((p.ts, True, _line(p, closed.state, sku, qty, total)))
    lines.sort(key=lambda line: line[0], reverse=True)
    listed = [line for i, (_, stays, line) in enumerate(lines) if stays or i < NOT_BOOKED]
    return listed, len(lines)


def _line(
    what: Note | Proposal, reason: str, sku: int | None, qty: int, total: int
) -> dict[str, Any]:
    return {
        "key": what.key,
        "reason": reason,
        "kind": what.kind,
        "guid": what.guid,
        "ts": _time(what.ts),
        "sku_id": sku,
        "name": what.name,
        "qty": qty,
        "total": total,
    }


def _version(source: Source) -> str | None:
    """The addon that wrote the newest session of an included character."""
    mine = {guid for guid, who in source.characters.items() if who.include}
    sessions = [s for s in source.sessions.values() if s.guid in mine]
    return max(sessions, key=lambda s: (s.number, s.db)).version if sessions else None


def _character(who: Character) -> dict[str, Any]:
    return {
        "guid": who.guid,
        "name": who.name,
        "faction": who.faction,
        "house_id": who.home,
        "include": who.include,
        "gold_ts": _time(who.seen("gold")),
        "bags_ts": _time(who.seen("bags")),
        "bank_ts": _time(who.seen("bank")),
        "mail_ts": _time(who.seen("mail")),
        "more": who.state.get("mail", {}).get("more", 0),
    }


def _gold(opened: Opened) -> dict[str, Any] | None:
    """`AddonGold`, only while it says something newer than the user's wallet."""
    purse = opened.purse
    if purse is None or purse.ts <= opened.source.wallet_ts:
        return None
    return {
        "copper": purse.copper,
        "ts": _time(purse.ts),
        "characters": [
            {
                "guid": line.guid,
                "ts": _time(line.seen),
                "gold": line.gold,
                "letters": line.letters,
                "deposits": line.deposits,
            }
            for line in purse.lines
        ],
    }


# --- the preview -------------------------------------------------------------------------


def preview(
    opened: Opened,
    change: LedgerChange | LedgerError,
    items: Mapping[int, Mapping[str, Any]],
) -> dict[str, Any]:
    """`AddonPreview` of what a booking writes, or of why the ledger refuses it. `items`: the
    fields of all `skus(opened, change)`."""
    body = _changes(opened.source, change)
    return body | {"items": _items(body, items)}


def refusal(source: Source, error: LedgerError) -> dict[str, Any]:
    """`AddonRefusal`; also what a booking or an undo answers that the ledger refuses."""
    trade = None if error.trade_id is None else source.trades.get(error.trade_id)
    return {"error": error.message, "trade": _trade(trade) if trade else None}


def _changes(source: Source, change: LedgerChange | LedgerError) -> dict[str, Any]:
    if isinstance(change, LedgerError):
        nothing: dict[str, Any] = {"rows": [], "changed": [], "deleted": [], "unknown": []}
        return nothing | {"refused": refusal(source, change)}
    # Every booking makes the guesses of the items it touches again. A row that comes back as it
    # was is no news.
    gone: dict[tuple[Any, ...], list[Trade]] = {}
    for i in change.delete:
        gone.setdefault(_says(source.trades[i]), []).append(source.trades[i])
    rows = []
    for new in sorted(change.rows, key=lambda new: new.row.ts):
        if equal := gone.get(_says(new.row.trade(0))):
            equal.pop()
        else:
            rows.append(_row(new))
    before = order(source.trades[i] for i in change.update)
    return {
        "rows": rows,
        "changed": [
            {"before": _trade(t), "after": _trade(change.update[t.trade_id])}
            for t in before
            if t != change.update[t.trade_id]
        ],
        "deleted": [_trade(t) for t in order(t for equal in gone.values() for t in equal)],
        "unknown": _unknown(change.rows),
        "refused": None,
    }


def _says(t: Trade) -> tuple[Any, ...]:
    """What two trades have in common that are the same row for the user."""
    return t.ts, t.house_id, t.to_house, t.sku_id, t.side, t.qty, t.total, t.source, t.note


def _row(new: NewRow) -> dict[str, Any]:
    row = new.row
    optional = {
        "to_house": row.to_house,
        "cut": row.cut if row.side == "sell" else None,
        "key": new.key or None,
        "why": new.why or None,
    }
    return {
        "ts": _time(row.ts),
        "side": row.side,
        "house_id": row.house,
        "sku_id": row.sku,
        "qty": row.qty,
        "total": row.total,
    } | {name: value for name, value in optional.items() if value is not None}


# --- what both need ----------------------------------------------------------------------


def _time(ts: int) -> datetime | None:
    """None for 0, which is "never"."""
    return datetime.fromtimestamp(ts, UTC) if ts else None


def _trade(t: Trade) -> dict[str, Any]:
    """`AddonTradeRef`."""
    return {
        "trade_id": t.trade_id,
        "ts": t.ts,
        "side": t.side,
        "house_id": t.house_id,
        "sku_id": t.sku_id,
        "qty": t.qty,
        "total": t.total,
    }


def _named(part: Any) -> Iterator[int]:
    """The items that an answer names, wherever they stand in it."""
    if isinstance(part, list):
        for one in part:
            yield from _named(one)
    elif isinstance(part, dict):
        if part.get("sku_id") is not None:
            yield part["sku_id"]
        if part.get("what") == "sku":
            yield from part["choices"]
        for one in part.values():
            yield from _named(one)


def _items(body: dict[str, Any], items: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    """`AddonItem` of everything that `body` names. The name can still be on its way."""
    return {
        str(sku): {
            "item_id": items[sku]["item_id"],
            "name": items[sku]["name"] or f"item {items[sku]['item_id']}",
            "suffix_name": items[sku]["suffix_name"],
            "bonus_key": items[sku]["bonus_key"],
            "quality": items[sku]["quality"],
            "icon": items[sku]["icon"],
        }
        for sku in sorted(set(_named(body)))
    }


# --- the answers -------------------------------------------------------------------------


def read_request(body: Mapping[str, Any], plans: Mapping[str, Plan]) -> Request:
    """The answers of an `AddonBookRequest`. `ValueError` for anything that is none, `AnswerError`
    for a plan that was not offered for the entry. What fits this list only `booking` knows, and
    `rev` is the business of the route."""
    _fields(body, "the body", ("rev", "answers", "costs", "stock", "wallet"))
    costs = {}
    for name, cost in _object(body["costs"], "costs").items():
        key = COST_KEY.fullmatch(name)
        if key is None:
            raise ValueError('costs must be named "<house_id>:<sku_id>"')
        if _whole(cost, "a cost", 0, MAX_COST):  # 0 is the same as an empty field
            costs[int(key[1]), int(key[2])] = cost
    stock = {}
    for name, value in _object(body["stock"], "stock").items():
        if not SKU_KEY.fullmatch(name):
            raise ValueError("stock answers must be named by their sku_id")
        said = _fields(value, "a stock answer", ("do",), ("cost",))
        stock[int(name)] = StockAnswer(
            do=_word(said["do"], "do", ("used", "lost", "add")),
            cost=_whole(said.get("cost", 0), "a cost", 0, MAX_COST),
        )
    if type(body["wallet"]) is not bool:
        raise ValueError("wallet must be true or false")
    return Request(
        answers={
            key: _answer(key, value, plans.get(key))
            for key, value in _object(body["answers"], "answers").items()
        },
        costs=costs,
        stock=stock,
        wallet=body["wallet"],
    )


def _answer(key: str, value: Any, plan: Plan | None) -> Answer:
    said = _fields(value, "an answer", ("do",), ("house_id", "sku_id", "hand", "row", "opp_id"))
    opp_id = _id(said, "opp_id", BIGINT)
    if opp_id is None:
        plan = None  # offered, and the user did not take it
    elif plan is None or plan.opp_id != opp_id:
        raise AnswerError(key, "this plan does not belong to the entry")
    return Answer(
        do=_word(said["do"], "do", ("book", "leave")),
        house=_id(said, "house_id", INT),
        sku=_id(said, "sku_id", INT),
        hand=_word(said["hand"], "hand", HANDS) if "hand" in said else None,
        trade=_id(said, "row", BIGINT),
        plan=plan,
    )


def _object(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _fields(
    value: Any, name: str, needed: Collection[str], optional: Collection[str] = ()
) -> Mapping[str, Any]:
    """An object with these fields and no others: one that is misspelled is not passed over."""
    found = _object(value, name)
    if missing := [field for field in needed if field not in found]:
        raise ValueError(f"{name} lacks {missing[0]}")
    if found.keys() - {*needed, *optional}:
        raise ValueError(f"{name} has a field that is not known")
    return found


def _id(fields: Mapping[str, Any], name: str, high: int) -> int | None:
    return _whole(fields[name], name, 1, high) if name in fields else None


def _whole(value: Any, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:  # `true` is an int to isinstance
        raise ValueError(f"{name} must be a whole number from {low} to {high}")
    return value


def _word[W: str](value: Any, name: str, words: tuple[W, ...]) -> W:
    for word in words:
        if value == word:
            return word
    raise ValueError(f"{name} must be one of: {', '.join(words)}")
