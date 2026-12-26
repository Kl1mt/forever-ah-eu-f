"""Which characters still wait for a cooldown after a craft (spec 08 section 4, "Who is
waiting"): from the crafts in the user's ledger and the casts the in-game addon recorded.

Neither names the recipe in a way we can rely on (a trade has none, and that the addon's
`ability` is the API's recipe id is ASSUMED, FACTS.md A18), so a craft is recognised by its
product and its reagents. Smelting a Gold Bar is no Transmute: Iron to Gold.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import psycopg

from fah.metadata.recipes import cooldown_groups

DAY = 86_400
MOST = 100  # crafts counted of one line of the ledger: more than anybody has characters


def key_of(recipe_id: Any, group: Any) -> str:
    """What a cooldown blocks: its group (the big transmutes share one, spec 08 section 2) or
    its own recipe."""
    return str(group) if group else f"recipe {recipe_id}"


@dataclass(frozen=True, slots=True)
class Recipe:
    recipe_id: int
    name: str
    product: int  # item id
    cooldown_s: int
    group: str | None
    reagents: Mapping[int, int]  # item id -> units of one craft

    @property
    def key(self) -> str:
        return key_of(self.recipe_id, self.group)


@dataclass(frozen=True, slots=True)
class Made:
    """Crafts of one recipe with a cooldown, at one time."""

    recipe: Recipe
    ts: datetime
    crafts: int = 1
    guid: str | None = None  # the character, when the addon saw it

    @property
    def until(self) -> datetime:
        return self.ts + timedelta(seconds=self.recipe.cooldown_s)


@dataclass(frozen=True, slots=True)
class Waiting:
    """One cooldown of a user. `ends`: when each character that waits is free again, the first
    one first; empty when nobody waits. `last`: the newest craft, also one that is over."""

    ends: tuple[datetime, ...]
    last: Made

    def ready_at(self, characters: int) -> datetime | None:
        """When one more of `characters` can craft again. A log can hold more crafts than they
        can have made (written down later, all with one time): the surplus ends first."""
        if not self.ends:
            return None
        return self.ends[max(0, len(self.ends) - characters)]


def recognise(recipes: Iterable[Recipe], product: int | None, used: Iterable[int]) -> Recipe | None:
    """The recipe with a cooldown that makes `product` of nothing but its own reagents."""
    items = set(used)
    if not items:
        return None
    return next((r for r in recipes if r.product == product and items <= r.reagents.keys()), None)


def crafts_of(r: Recipe, used: Mapping[int, int]) -> int:
    """How many crafts took these units. The addon's entry is less what came back, so the
    reagent that says most counts, rounded up."""
    return max(-(-units // r.reagents[item]) for item, units in used.items())


def waiting(ledger: Iterable[Made], casts: Iterable[Made], now: datetime) -> dict[str, Waiting]:
    """Per cooldown who waits at `now`. The ledger does not say who crafted, so each craft
    holds one character; of the addon's casts each character's last end counts. A cast that was
    booked is in both, so the source with more characters waiting counts, not the sum; the
    addon's when they are equal, since it knows the second."""
    by_hand: dict[str, list[datetime]] = {}
    by_guid: dict[str, dict[str, datetime]] = {}
    last: dict[str, Made] = {}
    for m in ledger:
        by_hand.setdefault(m.recipe.key, []).extend([m.until] * min(m.crafts, MOST))
        _newest(last, m)
    for m in casts:
        ends = by_guid.setdefault(m.recipe.key, {})
        assert m.guid is not None
        ends[m.guid] = max(m.until, ends.get(m.guid, m.until))
        _newest(last, m)
    out: dict[str, Waiting] = {}
    for key, made in last.items():
        seen = sorted(t for t in by_guid.get(key, {}).values() if t > now)
        told = sorted(t for t in by_hand.get(key, []) if t > now)
        out[key] = Waiting(tuple(seen if len(seen) >= len(told) else told), made)
    return out


def _newest(last: dict[str, Made], m: Made) -> None:
    if m.recipe.key not in last or m.ts > last[m.recipe.key].ts:
        last[m.recipe.key] = m


# -- the database ------------------------------------------------------------------------


def load(conn: psycopg.Connection, uid: int, now: datetime) -> dict[str, Waiting]:
    """The cooldowns of a user's crafts; also those that ended within the last day at least,
    which tell the page that a ticked row is a new offer (spec 09 section 2a)."""
    recipes = _recipes(conn)
    if not recipes:
        return {}
    since = now - timedelta(seconds=max(DAY, *(r.cooldown_s for r in recipes)))
    return waiting(_ledger(conn, uid, recipes, since, now), _casts(conn, uid, recipes, since), now)


def _recipes(conn: psycopg.Connection) -> list[Recipe]:
    groups = cooldown_groups()
    return [
        Recipe(int(rid), name, int(product), int(cd), groups.get(int(rid)), dict(reagents))
        for rid, name, product, cd, reagents in conn.execute(
            "SELECT r.recipe_id, r.name, r.crafted_item_id, r.cooldown_s,"
            " array_agg(ARRAY[g.item_id, g.qty]::int[] ORDER BY g.item_id)"
            " FROM recipe r JOIN recipe_reagent g USING (recipe_id)"
            " WHERE r.cooldown_s > 0 AND r.crafted_item_id IS NOT NULL AND g.qty > 0"
            " GROUP BY r.recipe_id ORDER BY r.recipe_id"
        ).fetchall()
    ]


def _ledger(
    conn: psycopg.Connection, uid: int, recipes: Sequence[Recipe], since: datetime, now: datetime
) -> list[Made]:
    batches: dict[int, tuple[datetime, dict[str, dict[int, int]]]] = {}
    for batch, ts, side, item, qty in conn.execute(
        "SELECT t.batch, t.ts, t.side, s.item_id, t.qty FROM trade t JOIN sku s USING (sku_id)"
        " WHERE t.user_id = %s AND t.ts > %s AND t.ts <= %s AND t.batch IS NOT NULL"
        " AND t.side IN ('craft_in', 'craft_out')",
        (uid, since, now),
    ).fetchall():
        _, rows = batches.setdefault(batch, (ts, {"craft_in": {}, "craft_out": {}}))
        rows[side][item] = rows[side].get(item, 0) + int(qty)
    out = []
    for ts, rows in batches.values():
        used = rows["craft_in"]
        r = recognise(recipes, next(iter(rows["craft_out"]), None), used)
        if r is not None:
            out.append(Made(r, ts, crafts_of(r, used)))
    return out


def _casts(
    conn: psycopg.Connection, uid: int, recipes: Sequence[Recipe], since: datetime
) -> list[Made]:
    """The casts the addon saw, booked or not, of the characters the user takes in. The record
    of the recipe is older than its cast, so it is looked for a day further back."""
    rows = conn.execute(
        "SELECT r.guid, r.ts, r.kind, r.payload FROM addon_record r"
        " JOIN addon_character c USING (user_id, guid)"
        " WHERE r.user_id = %s AND r.ts > %s AND r.kind IN ('recipe', 'cast')"
        " AND r.payload IS NOT NULL AND c.include",
        (uid, since - timedelta(days=1)),
    ).fetchall()
    known: dict[int, Recipe] = {}
    for _, _, kind, data in rows:
        if kind == "recipe":
            need = [item for item, _ in data.get("need") or ()]
            r = None if None in need else recognise(recipes, data.get("item"), need)
            if r is not None:
                known[data["spell"]] = r
    return [
        Made(known[data["spell"]], ts, guid=guid)
        for guid, ts, kind, data in rows
        if kind == "cast" and ts > since and data.get("spell") in known
    ]
