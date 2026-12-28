"""Advice per user (P09B; spec 07 section 6b).

Generation stores, per house, the opportunities of every risk profile without a budget,
and the crafting job stores craft opportunities per crafting owner with the most
permissive profile. These pure functions pick a user's rows and size them to the user's
budget, so that the result equals what generation with the user's own settings would
have emitted.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Set
from dataclasses import replace

from fah.strategy.planner import EPS, Book
from fah.strategy.settings import StrategySettings
from fah.strategy.strategies import Opportunity

# (opportunity, max cost or None, settings) -> the re-planned opportunity or None
Replan = Callable[[Opportunity, int | None, StrategySettings], Opportunity | None]

SIZED = ("dip", "route", "cycle")  # the strategies with a position cap (spec 07 section 2)
Key = tuple[str, int, int, int, int | None]


def position_cap(settings: StrategySettings) -> int | None:
    """`MAX_POSITION_PCT * budget` (spec 07 section 2 step 4); None without a budget."""
    if not settings.budget:
        return None
    return math.floor(settings.max_position_pct * settings.budget + EPS)


def craft_for(o: Opportunity, tier: str | None, settings: StrategySettings) -> Opportunity | None:
    """A craft opportunity stored with the most permissive profile as the user's profile
    has it, None when it does not pass: the product's tier allowed, `MIN_ROI` and
    `MIN_PROFIT` (spec 08 section 4), and not switched off by the backtest. The return is
    recomputed from the integers, not read from the stored REAL. The profile's track
    record goes into the confidence and the score here, since the stored row serves every
    profile."""
    if tier is None or tier not in settings.tiers or o.buy_cost <= 0:
        return None
    if o.exp_profit < settings.min_profit or o.exp_profit / o.buy_cost < settings.min_roi:
        return None
    track = settings.track_factor("craft", tier)
    if track <= 0:
        return None
    if track == 1.0 or o.confidence <= 0:
        return o
    conf = min(1.0, o.confidence * track)
    return replace(o, confidence=conf, score=o.score * conf / o.confidence)


def cap_crafts(o: Opportunity, crafts: int) -> Opportunity | None:
    """The craft `o` made only `crafts` times, everything in proportion (reagents rounded
    up, money and units down); None when none is left."""
    if crafts >= o.qty:
        return o
    if crafts < 1:
        return None

    def up(n: int) -> int:
        return -(-n * crafts // o.qty)

    d = dict(o.details)
    d["units"] = math.floor(d["units"] * crafts / o.qty + EPS)
    if d["units"] < 1:
        return None
    d["shopping"] = [{**s, "qty": up(s["qty"]), "cost": up(s["cost"])} for s in d["shopping"]]
    d |= {k: up(d[k]) for k in ("deposit", "cost_cons") if d.get(k) is not None}
    return replace(
        o,
        qty=crafts,
        buy_cost=sum(s["cost"] for s in d["shopping"]),
        exp_profit=o.exp_profit * crafts // o.qty,
        cons_profit=o.cons_profit * crafts // o.qty,
        details=d,
    )


def characters(o: Opportunity) -> int:
    """How many can make this craft: one when no character is entered, and for a row stored
    before `characters` was."""
    return max(1, o.details.get("characters") or 0)


def castable(o: Opportunity, waiting: int = 0, made: int = 0) -> Opportunity | None:
    """A craft cut to the cooldowns that are up: one per character able to make it, less
    those still `waiting`; None when none is left. The stored quantity counts what fits in
    the horizon (spec 08 section 2), which nobody can make at once. The market takes no more
    than that quantity in the horizon, so the crafts of this recipe `made` within it come off
    (the backtest does not count them, spec 11). Without a cooldown as it is."""
    if o.strategy != "craft" or not o.details.get("cooldown_s"):
        return o
    return cap_crafts(o, min(characters(o) - waiting, o.qty - made))


def size(
    o: Opportunity, settings: StrategySettings, replan: Replan, position_cost: int = 0
) -> Opportunity | None:
    """The opportunity as generation with the user's budget would have emitted it: a
    flip over the position cap, less the cost basis the user already holds in the sku
    (`position_cost`, P10), is re-planned with that room (None when that plan is not
    emitted, or no room is left). Vendor flips and crafts have no position cap."""
    cap = position_cap(settings)
    if o.strategy not in SIZED or cap is None:
        return o
    room = cap - position_cost
    if o.buy_cost <= room:
        return o
    if room < 1:
        return None
    return replan(o, room, settings)


def take(book: Book, n: int) -> list[tuple[int, int]]:
    """The book after `n` units were bought from its cheap end (other users' logged
    purchases from the same snapshot, P10)."""
    out: list[tuple[int, int]] = []
    for price, qty in book:
        if n >= qty:
            n -= qty
            continue
        out.append((price, qty - n))
        n = 0
    return out


def key(o: Opportunity, recipe_id: int | None = None) -> Key:
    """What makes two users' rows the same deal (the counter of other plans)."""
    return (o.strategy, o.buy_house, o.sell_house, o.sku_id, recipe_id)


def count_others(plans: Iterable[Set[Key]]) -> dict[Key, int]:
    """In how many of the given plans (the other active users') each key appears."""
    out: dict[Key, int] = {}
    for keys in plans:
        for k in keys:
            out[k] = out.get(k, 0) + 1
    return out
