"""What the goods held do for a craft. Pure: item ids and units, no prices.

`supply`: "I crafted this" lacks a reagent that the user's professions make of goods they hold
(Thorium Bar of Thorium Ore): the crafts to log, each with what it used (spec 09 section 3).
`reserve`: the units of the stock that a craft of the plan needs, so that the plan does not
offer them for sale (spec 07 section 6).

Both take the sub-crafts that the calculation takes (`crafting.acquire`): the recipes of the
user's professions (`craft_job.sub_crafts`), at most `MAX_DEPTH` deep, never in a circle.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from fah.strategy.crafting import MAX_DEPTH, RecipeDef

Makers = Mapping[int, Sequence[RecipeDef]]  # item id -> the user's recipes that make it
Limits = Mapping[int, int]  # recipe id -> crafts allowed, for recipes with a cooldown
Sub = tuple[RecipeDef, int]  # a recipe and how many crafts of it


@dataclass(frozen=True, slots=True)
class Step:
    """One craft to log: `used` holds all its reagents, `bought` those of them that a vendor
    sells and the user did not hold."""

    recipe: RecipeDef
    crafts: int
    made: int
    used: Mapping[int, int]
    bought: Mapping[int, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Supply:
    steps: tuple[Step, ...]  # in the order to log them, the craft itself last
    short: Mapping[int, int]  # its reagents that nothing gives: item id -> units held


def certain(r: RecipeDef) -> int:
    """The units one craft gives in any case."""
    return max(1, int(r.yield_min or 1))


@dataclass(frozen=True, slots=True)
class _Means:
    """What a craft may draw on besides the stock."""

    makers: Makers
    limits: Limits
    vendor: Collection[int] = ()

    def of(self, item: int, units: int, depth: int, stack: frozenset[int]) -> list[Sub]:
        """The sub-crafts that give `units` of `item`, a reagent `depth` deep."""
        if depth > MAX_DEPTH or item in stack:
            return []
        subs = [(r, -(-units // certain(r))) for r in self.makers.get(item, ())]
        return [(r, n) for r, n in subs if not r.cooldown_s or n <= self.limits.get(r.recipe_id, 0)]


def supply(
    r: RecipeDef,
    crafts: int,
    stock: Mapping[int, int],
    vendor: Collection[int],
    makers: Makers,
    limits: Limits,
) -> Supply:
    """`crafts` of `r` from the `stock`. Units that are missing come from the vendor who sells
    them, else from a sub-craft that gets its reagents in the same way. Of several recipes for
    one item the one that needs the fewest units from a vendor is taken."""
    short: dict[int, int] = {}
    means = _Means(makers, limits, vendor)
    steps = _craft(r, crafts, dict(stock), means, 1, frozenset({r.product}), short)
    return Supply(() if short else tuple(steps), short)


def _craft(
    r: RecipeDef,
    crafts: int,
    left: dict[int, int],
    means: _Means,
    depth: int,
    stack: frozenset[int],
    short: dict[int, int],
) -> list[Step]:
    """The steps for `crafts` of `r`. Their goods are taken off `left`; the reagents that
    nothing gives are put into `short`."""
    steps: list[Step] = []
    used: dict[int, int] = {}
    bought: dict[int, int] = {}
    for item, per in r.reagents:
        need = per * crafts
        if need <= 0:
            continue
        held = left.get(item, 0)
        if held < need and item in means.vendor:
            bought[item] = need - held
            held = need
        elif held < need:
            found: list[tuple[int, list[Step], dict[int, int]]] = []
            for sub, n in means.of(item, need - held, depth, stack):
                trial, missing = dict(left), dict[int, int]()
                made = _craft(sub, n, trial, means, depth + 1, stack | {item}, missing)
                trial[item] = trial.get(item, 0) + made[-1].made
                if not missing and trial[item] >= need:
                    found.append((sum(sum(s.bought.values()) for s in made), made, trial))
            if not found:
                short[item] = held
                continue
            _, made, trial = min(found, key=lambda f: f[0])
            steps += made
            left.update(trial)
            held = trial[item]
        left[item] = held - need
        used[item] = need
    return [*steps, Step(r, crafts, crafts * certain(r), used, bought)]


def reserve(
    r: RecipeDef, crafts: int, left: dict[int, int], makers: Makers, limits: Limits
) -> dict[int, int]:
    """The units that `crafts` of `r` need of what is held, taken off `left`: its reagents and,
    for those that are missing, what the user's professions make them of. A part of a reagent
    counts too: the ore is bought and the crystals are not yet."""
    kept: dict[int, int] = {}
    _reserve(r, crafts, left, _Means(makers, limits), 1, frozenset({r.product}), kept)
    return kept


def _reserve(
    r: RecipeDef,
    crafts: int,
    left: dict[int, int],
    means: _Means,
    depth: int,
    stack: frozenset[int],
    kept: dict[int, int],
) -> float:
    """Adds to `kept` and answers which share of the units that `crafts` of `r` take is there."""
    needed = there = 0.0
    for item, per in r.reagents:
        need = per * crafts
        if need <= 0:
            continue
        units = min(left.get(item, 0), need)
        needed += need
        there += units
        if units:
            left[item] -= units
            kept[item] = kept.get(item, 0) + units
        if units == need:
            continue
        found: list[tuple[float, dict[int, int], dict[int, int]]] = []
        for sub, n in means.of(item, need - units, depth, stack):
            rest, more = dict(left), dict(kept)
            share = _reserve(sub, n, rest, means, depth + 1, stack | {item}, more)
            found.append((share, rest, more))
        if found:
            share, rest, more = max(found, key=lambda f: f[0])
            there += (need - units) * share
            left.update(rest)
            kept.update(more)
    return there / needed if needed else 0.0
