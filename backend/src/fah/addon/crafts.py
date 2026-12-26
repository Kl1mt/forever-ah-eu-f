"""Crafts (spec 13 section 3.6).

The game tells of a craft (`cast`) and of what came out of it (`made`) in two events. Which one it
sends first is not known (check C11), and times are whole seconds. So `casts` first finds the
product of every craft, and `crafts` then joins those that follow each other into one entry.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fah.addon.model import Closed, Found, Note, Proposal, Reading, Reason, Row, State, Stored

NEAR = 3  # seconds at most between a craft and the record of its product
LOOK = 20  # crafts before and after a product: more than an honest file has in these seconds
# What may be recorded between two crafts of one entry: it neither brings goods nor takes them.
QUIET = frozenset({"recipe", "made", "gold", "gone", "notice", "error"})


@dataclass(slots=True)
class Cast:
    """A craft, its recipe and its product."""

    record: Stored
    recipe: Mapping[str, Any]  # the fields of its record; empty when the client showed none
    made: Mapping[str, Any] | None = None  # as `recipe`; None when no product was recorded

    @property
    def product(self) -> tuple[int | None, str | None, int]:
        """Item, link and units: what was recorded, else what the recipe says."""
        if self.made is not None:
            return self.made["item"], self.made.get("link"), self.made["qty"]
        return self.recipe.get("item"), None, self.recipe.get("makes", 0)

    @property
    def used(self) -> list[tuple[int | None, int]]:
        """Reagents with their units; what came back counts below 0, what the client hides not."""
        need, back = self.recipe.get("need", ()), (self.made or {}).get("back", ())
        out = [(item, units or 0) for item, units in need]
        return out + [(item, -(units or 0)) for item, units in back]

    @property
    def reason(self) -> Reason | None:
        """Why this craft cannot be booked."""
        need, back = self.recipe.get("need"), (self.made or {}).get("back", ())
        item, _, units = self.product
        if not need:
            return "no_reagents"
        if any(None in row for row in (*need, *back)):
            return "hidden"
        if self.recipe.get("item", item) != item:
            return "other_product"
        if item is None or not units:
            return "no_product"
        return None


def by_session(done: Iterable[Cast]) -> dict[tuple[str, int], list[Cast]]:
    """The crafts of each session in the order of their numbers."""
    out: dict[tuple[str, int], list[Cast]] = {}
    for cast in done:
        out.setdefault((cast.record.db, cast.record.session), []).append(cast)
    return out


def casts(reading: Reading) -> list[Cast]:
    """All crafts of a character, decided or not. One without a recipe in its session takes the
    newest older one, because a craft can end after a /reload."""
    recipes: dict[int, Mapping[str, Any]] = {}
    out: list[Cast] = []
    products: list[Stored] = []
    for r in reading.records:
        if r.kind == "recipe":
            recipes[r.data["spell"]] = r.data
        elif r.kind == "cast":
            out.append(Cast(r, recipes.get(r.data["spell"], {})))
        elif r.kind == "made" and not r.data.get("ench") and not r.data.get("extra"):
            products.append(r)
    sessions = by_session(out)
    for r in products:
        cast = _maker(r, sessions.get((r.db, r.session), ()))
        if cast is not None:
            cast.made = r.data
    return out


def _maker(made: Stored, session: Sequence[Cast]) -> Cast | None:
    """The craft that a product belongs to: the last one before it that makes this item, else the
    first one after it. Without such a one it is the nearest, which is then listed."""
    at = bisect_left(session, made.n, key=lambda c: c.record.n)
    around = (*reversed(session[max(at - LOOK, 0) : at]), *session[at : at + LOOK])
    near = [c for c in around if c.made is None and abs(c.record.ts - made.ts) <= NEAR]
    fitting = next((c for c in near if c.recipe.get("item") == made.data["item"]), None)
    return fitting or min(
        near,
        key=lambda c: (abs(c.record.ts - made.ts), abs(c.record.n - made.n)),
        default=None,
    )


def crafts(reading: Reading, done: Sequence[Cast]) -> Found:
    """An entry for each run of crafts, or a note that says why it cannot be booked."""
    found = Found()
    for state, run in _runs(reading, done):
        entry = _entry(reading, run)
        if state == "open":
            if isinstance(entry, Note):
                found.notes.append(entry)
            else:
                found.proposals.append(entry)
        elif state != "booked" and isinstance(entry, Proposal):
            found.closed.append(Closed(entry, state))
    return found


def _runs(reading: Reading, done: Iterable[Cast]) -> list[tuple[State, list[Cast]]]:
    """Crafts of one recipe that follow each other in one session, those with the same decision
    and the same reason together. So one of this recipe that is decided otherwise, or cannot be
    booked, ends no run; one of another recipe always does, because it may have used the goods."""
    source = reading.source
    crafted = {c.record.id: c for c in done}
    out: list[tuple[State, list[Cast]]] = []
    recipe: tuple[str, int, int] | None = None  # the one at work, and its runs that can grow
    growing: dict[tuple[State, Reason | int | None], list[Cast]] = {}
    for r in reading.records:
        cast = crafted.get(r.id)
        if cast is None:
            if r.kind not in QUIET:
                growing.clear()
            continue
        if recipe != (r.db, r.session, r.data["spell"]):
            recipe = r.db, r.session, r.data["spell"]
            growing.clear()
        same: Reason | int | None = cast.reason
        if same is None and "item" in cast.recipe:
            # Goods of one item can differ in their bonus ids, and an entry has one product.
            item, link, _ = cast.product
            same = source.catalogue.sku_of(item, link)
        state = source.state([r.id])
        if (state, same) not in growing:
            growing[state, same] = []
            out.append((state, growing[state, same]))
        growing[state, same].append(cast)
    return out


def _entry(reading: Reading, run: Sequence[Cast]) -> Proposal | Note:
    who, sku_of = reading.who, reading.source.catalogue.sku_of
    key, last = f"craft:{run[0].record.id}", run[-1].record
    used: Counter[int | None] = Counter()
    made: Counter[int | None] = Counter()  # by sku
    for cast in run:
        for item, units in cast.used:
            used[item] += units
        item, link, units = cast.product
        made[sku_of(item, link)] += units
    reagents = sorted((i, units) for i, units in used.items() if i is not None and units > 0)
    skus = [sku_of(item, None) for item, _ in reagents]
    product = next(iter(made)) if len(made) == 1 else None
    reason = run[0].reason
    if reason is None:
        if not reagents:
            reason = "no_reagents"
        elif len(made) > 1:
            reason = "other_product"
        elif product is None or None in skus:
            reason = "item"
    if reason is not None:
        units = sum(made.values())
        return Note(key, reason, "craft", who.guid, last.ts, product, None, units, 0)
    rows = [
        Row(last.ts, who.home, sku, "craft_in", units, 0, craft=key, strategy="craft")
        for sku, (_, units) in zip(skus, reagents, strict=True)
    ]
    units = made[product]
    rows.append(Row(last.ts, who.home, product, "craft_out", units, 0, craft=key, strategy="craft"))
    return Proposal(
        key=key,
        kind="craft",
        guid=who.guid,
        home=who.home,
        ts=last.ts,
        place=last.place,
        rows=rows,
        records=[c.record.id for c in run],
        ability=run[0].recipe.get("ability"),
        crafts=len(run),
    )
