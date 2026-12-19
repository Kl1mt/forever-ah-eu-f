"""Alert rules as pure predicates (spec 09 section 4).

A rule's condition is evaluated into the set of *subjects* for which it holds now (a
price rule has one subject; an opportunity rule one per opportunity; a position rule one
per position and threshold). `step` turns that set into events: a subject fires when it
becomes true, then not again until it has been false at least once.

No database or network access here; `fah.alerts.engine` loads the state and stores the
results.
"""

from __future__ import annotations

from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

USER_KINDS = ("price_below", "price_above", "z_below", "opportunity", "position")
BUILTIN_KINDS = ("collector_stale", "disk", "schema_drift", "job_failed", "retention_refused")
KINDS = USER_KINDS + BUILTIN_KINDS

PRICE_FIELDS = ("min", "market")
STALE_MINUTES = 100  # collector_stale: a stream's newest processed snapshot is this old
DISK_PCT = 80.0  # disk: used share of the data volume
JOB_FAILS = 2  # job_failed: this many failed runs in a row
MAX_PRICE = 10**12  # copper; guards against nonsense input
MAX_NOTE = 200

# Opportunity rule defaults (P11 hand-off): 1 g conservative profit, confidence 0.6.
DEFAULT_OPP_PROFIT = 10_000
DEFAULT_OPP_CONFIDENCE = 0.6

Payload = dict[str, Any]


class RuleError(ValueError):
    """Bad rule parameters; the message is for the user."""


@dataclass(frozen=True, slots=True)
class Rule:
    rule_id: int
    user_id: int | None  # None: built in (system)
    kind: str
    params: Mapping[str, Any]
    enabled: bool = True


# ---------------------------------------------------------------- validation


def _int(params: Mapping[str, Any], key: str, lo: int, hi: int, *, required: bool = True) -> int:
    v = params.get(key)
    if v is None and not required:
        return 0
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise RuleError(f"{key} must be an integer from {lo} to {hi}")
    return v


def _num(params: Mapping[str, Any], key: str, lo: float, hi: float) -> float:
    v = params.get(key)
    if not isinstance(v, int | float) or isinstance(v, bool) or not lo <= v <= hi:
        raise RuleError(f"{key} must be a number from {lo:g} to {hi:g}")
    return float(v)


def validate(kind: str, params: Any, houses: tuple[int, ...]) -> dict[str, Any]:
    """The parameters to store for a user rule, or `RuleError`."""
    if kind not in USER_KINDS:
        raise RuleError(f"kind must be one of {', '.join(USER_KINDS)}")
    if not isinstance(params, dict):
        raise RuleError("params must be an object")
    out: dict[str, Any] = {}

    def house(required: bool = True) -> None:
        h = params.get("house_id")
        if h is None and not required:
            return
        if not isinstance(h, int) or isinstance(h, bool) or h not in houses:
            raise RuleError(f"house_id must be one of {', '.join(map(str, houses))}")
        out["house_id"] = h

    def sku(required: bool = True) -> None:
        if params.get("sku_id") is None and not required:
            return
        out["sku_id"] = _int(params, "sku_id", 1, 2**31 - 1)

    if kind in ("price_below", "price_above"):
        house()
        sku()
        out["price"] = _int(params, "price", 1, MAX_PRICE)
        field = params.get("field", "min")
        if field not in PRICE_FIELDS:
            raise RuleError("field must be min (lowest price) or market")
        out["field"] = field
    elif kind == "z_below":
        house()
        sku()
        out["z"] = _num(params, "z", -10.0, 10.0)
    elif kind == "opportunity":
        out["min_profit"] = _int(params, "min_profit", 0, MAX_PRICE)
        out["min_confidence"] = _num(params, "min_confidence", 0.0, 1.0)
        strategy = params.get("strategy")
        if strategy is not None:
            if strategy not in ("dip", "route", "vendor", "cycle", "craft"):
                raise RuleError("strategy must be dip, route, vendor, cycle or craft")
            out["strategy"] = strategy
    else:  # position
        house(required=False)
        sku(required=False)
        if ("house_id" in out) != ("sku_id" in out):
            raise RuleError("give both house_id and sku_id for one position, or neither")
        for key in ("gain_pct", "loss_pct"):
            if params.get(key) is not None:
                out[key] = _num(params, key, 0.0, 10_000.0)
        if params.get("falling") is not None:
            if not isinstance(params["falling"], bool):
                raise RuleError("falling must be true or false")
            out["falling"] = params["falling"]
        if "gain_pct" not in out and "loss_pct" not in out and not out.get("falling"):
            raise RuleError("a position rule needs gain_pct, loss_pct or falling")
    note = params.get("note", "")
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise RuleError(f"note must be text of at most {MAX_NOTE} characters")
    if note:
        out["note"] = note
    return out


# ---------------------------------------------------------------- state and predicates


@dataclass(frozen=True, slots=True)
class Market:
    """Current price facts of one (house, sku)."""

    item_id: int
    name: str
    min_price: int | None
    mkt_price: int | None
    z: float | None = None  # None: not enough history


@dataclass(frozen=True, slots=True)
class Opp:
    key: str  # stable across snapshots: strategy, houses, sku, recipe
    strategy: str
    item_id: int
    name: str
    buy_house: int
    sell_house: int
    sku_id: int
    qty: int
    max_buy_price: int
    sell_price: int
    cons_profit: int
    confidence: float
    buy_cost: int | None = None  # a craft: what its reagents cost in all


@dataclass(frozen=True, slots=True)
class Position:
    house_id: int
    sku_id: int
    item_id: int
    name: str
    qty: int
    cost_basis: int
    liquidation: int | None  # None: no price to value it with
    regime: str | None
    list_price: int | None  # the sell advisor's chosen list price, if any


@dataclass(frozen=True, slots=True)
class UserState:
    """What a user's rules are evaluated against."""

    market: Mapping[tuple[int, int], Market]  # (house_id, sku_id)
    opportunities: tuple[Opp, ...] = ()
    positions: tuple[Position, ...] = ()


def _item(house: int, sku: int, item_id: int, name: str) -> Payload:
    return {"house_id": house, "sku_id": sku, "item_id": item_id, "name": name}


def conditions(rule: Rule, state: UserState) -> dict[str, Payload]:
    """Subjects of a user rule whose condition holds now, with their event payloads."""
    p = rule.params
    if rule.kind in ("price_below", "price_above", "z_below"):
        house, sku = int(p["house_id"]), int(p["sku_id"])
        m = state.market.get((house, sku))
        if m is None:
            return {}
        base = _item(house, sku, m.item_id, m.name)
        if rule.kind == "z_below":
            if m.z is None or not m.z < float(p["z"]):
                return {}
            return {"": {**base, "z": round(m.z, 2), "level": p["z"], "price": m.mkt_price}}
        price = m.min_price if p.get("field", "min") == "min" else m.mkt_price
        if price is None:
            return {}
        level = int(p["price"])
        hit = price <= level if rule.kind == "price_below" else price >= level
        if not hit:
            return {}
        return {"": {**base, "price": price, "level": level, "field": p.get("field", "min")}}
    if rule.kind == "opportunity":
        out: dict[str, Payload] = {}
        for o in state.opportunities:
            if p.get("strategy") and o.strategy != p["strategy"]:
                continue
            if o.cons_profit < int(p["min_profit"]) or o.confidence < float(p["min_confidence"]):
                continue
            out[o.key] = opp_payload(o)
        return out
    if rule.kind == "position":
        return _position_conditions(p, state.positions)
    raise ValueError(f"not a user rule kind: {rule.kind}")


def opp_payload(o: Opp) -> Payload:
    return {
        **_item(o.buy_house, o.sku_id, o.item_id, o.name),
        "strategy": o.strategy,
        "sell_house": o.sell_house,
        "qty": o.qty,
        "limit": o.max_buy_price,
        "sell_price": o.sell_price,
        "cons_profit": o.cons_profit,
        "confidence": round(o.confidence, 2),
        **({} if o.buy_cost is None else {"buy_cost": o.buy_cost}),
    }


def gain_pct(pos: Position) -> float | None:
    """Liquidation gain (+) or loss (-) in percent of the cost basis."""
    if pos.liquidation is None or pos.cost_basis <= 0:
        return None
    return (pos.liquidation - pos.cost_basis) * 100.0 / pos.cost_basis


def _position_conditions(
    p: Mapping[str, Any], positions: tuple[Position, ...]
) -> dict[str, Payload]:
    out: dict[str, Payload] = {}
    for pos in positions:
        if "sku_id" in p and (pos.house_id, pos.sku_id) != (p["house_id"], p["sku_id"]):
            continue
        base = {
            **_item(pos.house_id, pos.sku_id, pos.item_id, pos.name),
            "qty": pos.qty,
            "cost_basis": pos.cost_basis,
            "liquidation": pos.liquidation,
            "limit": pos.list_price,
        }
        g = gain_pct(pos)
        subject = f"{pos.house_id}:{pos.sku_id}"
        if g is not None:
            base["gain_pct"] = round(g, 1)
            if "gain_pct" in p and g >= float(p["gain_pct"]):
                out[subject + ":gain"] = {**base, "what": "gain", "level": p["gain_pct"]}
            if "loss_pct" in p and g <= -float(p["loss_pct"]):
                out[subject + ":loss"] = {**base, "what": "loss", "level": p["loss_pct"]}
        if p.get("falling") and pos.regime == "falling":
            out[subject + ":falling"] = {**base, "what": "falling"}
    return out


# ---------------------------------------------------------------- built-in rules


@dataclass(frozen=True, slots=True)
class SystemState:
    """What the built-in rules are evaluated against (`api` timer)."""

    now: datetime
    newest: Mapping[str, datetime | None]  # "house:kind" -> newest processed snapshot
    disk_used_pct: float | None
    drift: Mapping[str, str]  # "house:kind" -> error of an unresolved schema drift
    failed_jobs: Mapping[str, str]  # job -> error of its last failed run (failed twice)
    # `sku_hour` piece -> why the newest daily retention did not drop it
    retention: Mapping[str, str] = field(default_factory=dict)


def stale_streams(newest: Mapping[str, datetime | None], now: datetime) -> dict[str, float | None]:
    """The streams that are `collector_stale` (spec 01 section 2), each with the age in
    minutes of its newest processed snapshot: 100 minutes or more, or None for a stream
    that has no processed snapshot. `newest` is "house:kind" -> that snapshot's time.
    The alert rule, the poller, `/api/health` and `fah status` all ask this function."""
    out: dict[str, float | None] = {}
    for stream, ts in newest.items():
        age = None if ts is None else (now - ts).total_seconds() / 60
        if age is None or age >= STALE_MINUTES:
            out[stream] = age
    return out


def builtin_conditions(kind: str, s: SystemState) -> dict[str, Payload]:
    if kind == "collector_stale":
        out: dict[str, Payload] = {}
        for stream, age in stale_streams(s.newest, s.now).items():
            ts = s.newest[stream]
            out[stream] = {
                "stream": stream,
                "newest": None if ts is None else ts.isoformat(),
                "age_min": None if age is None else round(age),
            }
        return out
    if kind == "disk":
        if s.disk_used_pct is None or s.disk_used_pct <= DISK_PCT:
            return {}
        return {"": {"used_pct": round(s.disk_used_pct, 1), "level": DISK_PCT}}
    if kind == "schema_drift":
        return {k: {"stream": k, "error": e} for k, e in s.drift.items()}
    if kind == "job_failed":
        return {j: {"job": j, "error": e} for j, e in s.failed_jobs.items()}
    if kind == "retention_refused":
        return {k: {"piece": k, "why": why} for k, why in s.retention.items()}
    raise ValueError(f"not a built-in kind: {kind}")


# ---------------------------------------------------------------- firing


def step(
    true_now: Mapping[str, Payload], active: Set[str], *, hold: bool = False
) -> tuple[list[tuple[str, Payload]], set[str]]:
    """`(events to fire, new active set)`.

    A subject fires when its condition holds and it is not active; it stays active (no
    repeats) until its condition is false, which re-arms it. With `hold` (quiet hours) no
    subject fires or becomes active, but cleared subjects still re-arm, so a condition
    that still holds when the quiet hours end fires then.
    """
    if hold:
        return [], {s for s in active if s in true_now}
    fires = [(s, pl) for s, pl in sorted(true_now.items()) if s not in active]
    return fires, set(true_now)


def parse_hhmm(v: Any) -> time:
    if not isinstance(v, str) or len(v) != 5 or v[2] != ":":
        raise ValueError(f"not a HH:MM time: {v!r}")
    h, m = int(v[:2]), int(v[3:])
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"not a HH:MM time: {v!r}")
    return time(h, m)


def in_quiet_hours(now: datetime, quiet: Mapping[str, str] | None, tz: str) -> bool:
    """`quiet` = {"start": "HH:MM", "end": "HH:MM"} in the user's time zone; a window
    may run over midnight. Start is inside, end is outside; start == end is no window."""
    if not quiet:
        return False
    start, end = parse_hhmm(quiet["start"]), parse_hhmm(quiet["end"])
    t = now.astimezone(ZoneInfo(tz)).time().replace(second=0, microsecond=0)
    if start == end:
        return False
    if start < end:
        return start <= t < end
    return t >= start or t < end
