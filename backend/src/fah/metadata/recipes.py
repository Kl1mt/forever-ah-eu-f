"""Professions and recipes (spec 08 section 1; P09 task 1).

Walk `profession/index`, each profession, its skill tiers and their categories, then
`recipe/{id}` for every recipe listed. `parse_recipe` turns one recipe document into a
`recipe` row and its reagents (pure); `apply_override` applies `recipe_overrides.yaml`;
`load` does the walk and replaces the tables. Products and reagents not yet in `item` are
queued for metadata (status `pending`).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg.types.json import Jsonb

from fah.metadata.parse import _name

log = logging.getLogger(__name__)

STATIC = "static-forever"
OVERRIDES_PATH = Path(__file__).with_name("recipe_overrides.yaml")
# Recipes without a tradable product by nature (spec 08: out of scope). Matched on the
# name of a recipe that has no product.
SERVICE_PREFIXES = ("Enchant ", "Tinker: ")

Fetch = Callable[[str], Any]  # path -> JSON document or None (404)
# after_id -> item search results (`data` documents) with id > after_id, ordered by id
SearchPage = Callable[[int], list[dict[str, Any]]]

RECIPE_ITEM_CLASS = 9
# The item search returns at most this many results per query and no further pages
# (`resultCountCapped`), so it is paged by id instead (P09 finding).
SEARCH_PAGE = 1000


class RecipeLoadError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Recipe:
    recipe_id: int
    profession_id: int
    tier: str | None
    category: str | None
    name: str
    crafted_item_id: int | None
    yield_min: float
    yield_max: float
    reagents: tuple[tuple[int, int], ...]  # (item_id, qty)
    status: str
    product_by: str | None
    source: str = "blizzard"
    cooldown_s: int | None = None
    flags: tuple[str, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def expected_yield(self) -> float:
        return (self.yield_min + self.yield_max) / 2


def _id(value: Any) -> int | None:
    if isinstance(value, dict) and isinstance(value.get("id"), int):
        return int(value["id"])
    return None


def parse_yield(cq: Any) -> tuple[float, float]:
    """`crafted_quantity`: `value`, or `minimum` and `maximum`; default 1."""
    if not isinstance(cq, dict):
        return 1.0, 1.0
    if isinstance(cq.get("value"), int | float):
        v = float(cq["value"])
        return v, v
    lo, hi = cq.get("minimum"), cq.get("maximum")
    if isinstance(lo, int | float) and isinstance(hi, int | float):
        return float(lo), float(hi)
    return 1.0, 1.0


def usable_yield(lo: float, hi: float) -> bool:
    """A usable yield: the calculation divides by the expected yield (P15, F-6)."""
    return lo >= 0 and lo + hi > 0


def parse_recipe(
    doc: dict[str, Any],
    *,
    profession_id: int,
    tier: str | None,
    category: str | None,
    faction: str,
    items_by_name: Mapping[str, list[int]],
) -> Recipe:
    """One `recipe/{id}` document. `faction` is the home house's ('alliance' or 'horde');
    `items_by_name` maps exact English item names to their ids (for the name fallback)."""
    if not isinstance(doc, dict) or not isinstance(doc.get("id"), int):
        raise RecipeLoadError("recipe document without an integer id")
    name, _ = _name(doc.get("name"))
    if not name:
        raise RecipeLoadError(f"recipe {doc['id']} has no English name")
    product = _id(doc.get("crafted_item"))
    by: str | None = "api" if product is not None else None
    if product is None:
        product = _id(doc.get(f"{faction}_crafted_item"))
        by = "faction" if product is not None else None
    if product is None:
        ids = items_by_name.get(name, [])
        if len(ids) == 1:
            product, by = ids[0], "name"
    lo, hi = parse_yield(doc.get("crafted_quantity"))
    reagents: dict[int, int] = {}
    flags: list[str] = []
    for r in doc.get("reagents") or []:
        rid = _id(r.get("reagent")) if isinstance(r, dict) else None
        qty = r.get("quantity") if isinstance(r, dict) else None
        if rid is None or not isinstance(qty, int) or qty < 0:
            raise RecipeLoadError(f"recipe {doc['id']}: bad reagent {r!r}")
        if qty == 0:  # 30 Forever tailoring recipes; Wowhead lists no such reagent (P09)
            if "zero_qty_reagent" not in flags:
                flags.append("zero_qty_reagent")
            continue
        reagents[rid] = reagents.get(rid, 0) + qty
    if product is None:
        status = "service" if name.startswith(SERVICE_PREFIXES) else "no_product"
    elif not reagents:
        status = "no_reagents"
    elif not usable_yield(lo, hi):
        status = "no_product"  # a yield of 0 or less: the craft makes nothing
    else:
        status = "ok"
    return Recipe(
        recipe_id=int(doc["id"]),
        profession_id=profession_id,
        tier=tier,
        category=category,
        name=name,
        crafted_item_id=product,
        yield_min=lo,
        yield_max=hi,
        reagents=tuple(sorted(reagents.items())),
        status=status,
        product_by=by,
        flags=tuple(flags),
        raw=doc,
    )


def parse_overrides(text: str) -> dict[int, dict[str, Any]]:
    """`recipe_overrides.yaml`: `{recipes: {id: {crafted_item_id, yield, cooldown_s,
    cooldown_group, exclude, note}}}`. `yield` is a number or `[min, max]`."""
    doc = yaml.safe_load(text) or {}
    entries = doc.get("recipes") or {}
    if not isinstance(entries, dict):
        raise RecipeLoadError("recipes: must be a mapping of recipe id to fields")
    out: dict[int, dict[str, Any]] = {}
    allowed = {"crafted_item_id", "yield", "cooldown_s", "cooldown_group", "exclude", "note"}
    for key, fields_ in entries.items():
        if not isinstance(key, int) or not isinstance(fields_, dict):
            raise RecipeLoadError(f"override {key!r}: recipe id must map to fields")
        bad = set(fields_) - allowed
        if bad:
            raise RecipeLoadError(f"override {key}: unknown fields {sorted(bad)}")
        y = fields_.get("yield")
        if y is not None and not (
            isinstance(y, int | float)
            or (isinstance(y, list) and len(y) == 2 and all(isinstance(v, int | float) for v in y))
        ):
            raise RecipeLoadError(f"override {key}: yield must be a number or [min, max]")
        if y is not None and not usable_yield(*(y if isinstance(y, list) else (y, y))):
            raise RecipeLoadError(f"override {key}: yield must be above 0")
        if "cooldown_group" in fields_ and not (
            isinstance(fields_["cooldown_group"], str) and fields_.get("cooldown_s")
        ):
            raise RecipeLoadError(f"override {key}: cooldown_group is a name beside cooldown_s")
        out[key] = dict(fields_)
    return out


@cache
def cooldown_groups() -> dict[int, str]:
    """Recipe id -> the group whose one cooldown it shares (spec 08 section 2). Read from
    the overrides at run time, not stored: a change needs no recipe load."""
    overrides = parse_overrides(OVERRIDES_PATH.read_text())
    return {rid: o["cooldown_group"] for rid, o in overrides.items() if "cooldown_group" in o}


def apply_override(r: Recipe, o: Mapping[str, Any] | None) -> Recipe:
    """Overrides win; the row is then marked `source='override'`."""
    if not o or set(o) <= {"note", "cooldown_group"}:
        return r
    changes: dict[str, Any] = {"source": "override"}
    if "crafted_item_id" in o:
        changes["crafted_item_id"] = int(o["crafted_item_id"])
        changes["product_by"] = "override"
    if "yield" in o:
        y = o["yield"]
        lo, hi = (y, y) if isinstance(y, int | float) else y
        changes["yield_min"], changes["yield_max"] = float(lo), float(hi)
    if "cooldown_s" in o:
        changes["cooldown_s"] = int(o["cooldown_s"])
    r = replace(r, **changes)
    if o.get("exclude"):
        return replace(r, status="excluded")
    usable = r.crafted_item_id is not None and usable_yield(r.yield_min, r.yield_max)
    if usable and r.status in ("no_product", "service"):
        r = replace(r, status="ok" if r.reagents else "no_reagents")
    return r


def is_test_profession(name: str) -> bool:
    return "[DNT]" in name


def walk(fetch: Fetch) -> Iterable[tuple[int, str, str | None, str | None, int]]:
    """`(profession_id, profession name, tier, category, recipe_id)` for every listed
    recipe, test professions skipped. A profession or skill tier that is listed but not
    found is an error: read as "no recipes", it would empty the tables (P15, F-3)."""
    idx = fetch("/data/wow/profession/index")
    if not idx:
        raise RecipeLoadError("profession index not found")
    for p in idx.get("professions") or []:
        pname, _ = _name(p.get("name"))
        if not pname or is_test_profession(pname):
            continue
        prof = fetch(f"/data/wow/profession/{p['id']}")
        if not prof:
            raise RecipeLoadError(f"profession {p['id']} is listed but not found")
        for t in prof.get("skill_tiers") or []:
            tier = fetch(f"/data/wow/profession/{p['id']}/skill-tier/{t['id']}")
            if not tier:
                raise RecipeLoadError(
                    f"skill tier {t['id']} of profession {p['id']} is listed but not found"
                )
            tname, _ = _name(tier.get("name") or t.get("name"))
            for c in tier.get("categories") or []:
                cname, _ = _name(c.get("name"))
                for r in c.get("recipes") or []:
                    yield int(p["id"]), pname, tname, cname, int(r["id"])


def home_faction(conn: psycopg.Connection) -> str:
    row = conn.execute(
        "SELECT h.faction FROM house h WHERE h.house_id = coalesce("
        " (SELECT (value #>> '{}')::int FROM user_setting WHERE key = 'home_house'"
        "  AND user_id = (SELECT min(user_id) FROM app_user WHERE is_admin AND NOT disabled)),"
        " 111)"
    ).fetchone()
    faction = str(row[0]) if row else "alliance"
    return faction if faction in ("alliance", "horde") else "alliance"


def items_by_name(conn: psycopg.Connection) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for item_id, name in conn.execute(
        "SELECT item_id, name FROM item WHERE name IS NOT NULL"
    ).fetchall():
        out.setdefault(str(name), []).append(int(item_id))
    return out


def load(
    conn: psycopg.Connection,
    fetch: Fetch,
    overrides_path: Path = OVERRIDES_PATH,
    search: SearchPage | None = None,
) -> dict[str, Any]:
    """Walk the API, apply the overrides and replace `profession`, `recipe` and
    `recipe_reagent` in one transaction. With `search`, also queue every recipe item
    (`<Prefix>: <recipe name>`) for metadata: its document holds the skill the recipe
    needs (spec 08 section 2b). Returns counts."""
    overrides = parse_overrides(overrides_path.read_text()) if overrides_path.exists() else {}
    faction = home_faction(conn)
    names = items_by_name(conn)
    professions: dict[int, str] = {}
    recipes: dict[int, Recipe] = {}
    calls = 0
    for pid, pname, tier, cat, rid in walk(fetch):
        professions[pid] = pname
        if rid in recipes:
            continue
        doc = fetch(f"/data/wow/recipe/{rid}")
        calls += 1
        if doc is None:
            log.warning("recipe %d listed but not found", rid)
            continue
        r = parse_recipe(
            doc, profession_id=pid, tier=tier, category=cat, faction=faction, items_by_name=names
        )
        recipes[rid] = apply_override(r, overrides.get(rid))
    recipe_items = 0
    if search is not None:
        wanted = {r.name for r in recipes.values()}
        recipe_items = queue_items(conn, match_recipe_items(class_items(search), wanted))
    unknown = set(overrides) - set(recipes)
    if unknown:
        log.warning("overrides for unknown recipes: %s", sorted(unknown))
    store(conn, professions, list(recipes.values()))
    by_status: dict[str, int] = {}
    for r in recipes.values():
        by_status[r.status] = by_status.get(r.status, 0) + 1
    return {
        "professions": len(professions),
        "recipes": len(recipes),
        "status": by_status,
        "overrides": sum(1 for r in recipes.values() if r.source == "override"),
        "recipe_calls": calls,
        "recipe_items_queued": recipe_items,
    }


def class_items(search: SearchPage) -> list[tuple[int, str]]:
    """`(item id, English name)` of every recipe-class item, paged by id."""
    out: list[tuple[int, str]] = []
    after = 0
    while True:
        docs = search(after)
        for d in docs:
            name, _ = _name(d.get("name"))
            if isinstance(d.get("id"), int) and name:
                out.append((int(d["id"]), name))
        ids = [d["id"] for d in docs if isinstance(d.get("id"), int)]
        if len(docs) < SEARCH_PAGE or not ids or max(ids) <= after:
            return out
        after = max(ids)


def plain_name(name: str) -> str | None:
    """The letters and digits of a name in lower case, None when it has none: Blizzard writes
    "Transmute: Arcanite" for the recipe and "Recipe: Transmute Arcanite" for the item that
    teaches it. The SQL function of this name is the same rule (migration 0024)."""
    return re.sub(r"[^A-Za-z0-9]+", "", name).lower() or None


def taught_name(item_name: str) -> str | None:
    """What a recipe item named `<Prefix>: <recipe name>` teaches, as `plain_name` writes it
    (also in SQL)."""
    _, sep, rest = item_name.partition(": ")
    return plain_name(rest) if sep else None


def match_recipe_items(items: Iterable[tuple[int, str]], recipe_names: set[str]) -> list[int]:
    """Ids of the items named `<Prefix>: <recipe name>` for a known recipe name (pure)."""
    wanted = {plain_name(n) for n in recipe_names} - {None}
    return sorted({item_id for item_id, name in items if taught_name(name) in wanted})


def queue_items(conn: psycopg.Connection, item_ids: list[int]) -> int:
    """Add items the metadata job has not seen yet (status `pending`). Returns how many."""
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO item (item_id) VALUES (%s) ON CONFLICT DO NOTHING",
            [(i,) for i in item_ids],
        )
        return max(cur.rowcount, 0)


def blizzard_class_search(get: Callable[[dict[str, str]], Any]) -> SearchPage:
    """`SearchPage` over `GET /data/wow/search/item` for the recipe class; `get(params)`
    returns the parsed body (fixture `search_item_class9.json`)."""

    def page(after: int) -> list[dict[str, Any]]:
        body = get(
            {
                "item_class.id": str(RECIPE_ITEM_CLASS),
                "id": f"({after},]",
                "orderby": "id",
                "_pageSize": str(SEARCH_PAGE),
            }
        )
        return [x["data"] for x in (body or {}).get("results", []) if "data" in x]

    return page


def store(conn: psycopg.Connection, professions: dict[int, str], recipes: list[Recipe]) -> None:
    items = {r.crafted_item_id for r in recipes if r.crafted_item_id is not None}
    items.update(i for r in recipes for i, _ in r.reagents)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM recipe_reagent")
        cur.execute("DELETE FROM recipe")
        cur.execute("DELETE FROM profession")
        cur.executemany(
            "INSERT INTO profession (profession_id, name) VALUES (%s, %s)",
            sorted(professions.items()),
        )
        cur.executemany(
            "INSERT INTO recipe (recipe_id, profession_id, tier, category, name,"
            " crafted_item_id, yield_min, yield_max, cooldown_s, source, status, product_by,"
            " flags, raw) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    r.recipe_id,
                    r.profession_id,
                    r.tier,
                    r.category,
                    r.name,
                    r.crafted_item_id,
                    r.yield_min,
                    r.yield_max,
                    r.cooldown_s,
                    r.source,
                    r.status,
                    r.product_by,
                    list(r.flags),
                    Jsonb(r.raw),
                )
                for r in recipes
            ],
        )
        cur.executemany(
            "INSERT INTO recipe_reagent (recipe_id, item_id, qty) VALUES (%s, %s, %s)",
            [(r.recipe_id, i, q) for r in recipes for i, q in r.reagents],
        )
        # Queue unknown products and reagents for metadata (P03's queue is `item`).
        cur.executemany(
            "INSERT INTO item (item_id) VALUES (%s) ON CONFLICT DO NOTHING",
            [(i,) for i in sorted(items)],
        )
        # Craft results of recipes that are gone or no longer calculated.
        cur.execute(
            "DELETE FROM craft_calc c WHERE NOT EXISTS (SELECT 1 FROM recipe r"
            " WHERE r.recipe_id = c.recipe_id AND r.status = 'ok')"
        )


def recipes_due(conn: psycopg.Connection, days: int = 7) -> bool:
    """Weekly refresh: no successful `recipes` job in the last `days` days."""
    row = conn.execute(
        "SELECT max(finished_at) FROM job_run WHERE job = 'recipes' AND status = 'ok'"
    ).fetchone()
    if row is None or row[0] is None:
        return True
    last = row[0]
    now = conn.execute("SELECT now()").fetchone()
    assert now is not None
    return bool((now[0] - last).total_seconds() >= days * 86400)


def coverage(conn: psycopg.Connection, days: int = 7) -> dict[str, Any]:
    """The coverage report (spec 08 section 1): per profession the number of recipes,
    services (no tradable product by nature), the share of the others with a product,
    the share whose product and every reagent have item metadata, and the unresolved
    recipes whose name matches an item listed in the last `days` days."""
    rows = conn.execute(
        "SELECT p.name, count(*),"
        " count(*) FILTER (WHERE r.status = 'service'),"
        " count(*) FILTER (WHERE r.crafted_item_id IS NOT NULL),"
        " count(*) FILTER (WHERE r.crafted_item_id IS NOT NULL"
        "   AND EXISTS (SELECT 1 FROM item i"
        "     WHERE i.item_id = r.crafted_item_id AND i.status = 'ok')"
        "   AND NOT EXISTS (SELECT 1 FROM recipe_reagent g LEFT JOIN item i USING (item_id)"
        "     WHERE g.recipe_id = r.recipe_id AND (i.status IS DISTINCT FROM 'ok'))),"
        " count(*) FILTER (WHERE r.status = 'ok')"
        " FROM recipe r JOIN profession p USING (profession_id)"
        " GROUP BY p.name ORDER BY p.name"
    ).fetchall()
    profs = []
    for name, n, services, product, named, ok in rows:
        base = n - services
        profs.append(
            {
                "profession": name,
                "recipes": n,
                "services": services,
                "with_product": product,
                "product_share": product / base if base else None,
                "fully_named": named,
                "named_share": named / base if base else None,
                "calculable": ok,
            }
        )
    unresolved = [
        {"recipe_id": r, "name": n, "profession": p, "items": list(ids)}
        for r, n, p, ids in conn.execute(
            "SELECT r.recipe_id, r.name, p.name, array_agg(DISTINCT i.item_id ORDER BY i.item_id)"
            " FROM recipe r JOIN profession p USING (profession_id)"
            " JOIN item i ON lower(i.name) = lower(r.name)"
            " WHERE r.crafted_item_id IS NULL AND r.status <> 'excluded'"
            # by house too: the key of `sku_hour` is (house, sku, time), and a join by
            # the sku alone reads the whole week's index once per candidate (P15)
            " AND EXISTS (SELECT 1 FROM sku s CROSS JOIN house o JOIN sku_hour h"
            "   ON h.house_id = o.house_id AND h.sku_id = s.sku_id"
            "   WHERE s.item_id = i.item_id AND h.ts > now() - make_interval(days => %s))"
            " GROUP BY r.recipe_id, r.name, p.name ORDER BY p.name, r.name",
            (days,),
        ).fetchall()
    ]
    return {"professions": profs, "unresolved_traded": unresolved}


def render_coverage(cov: dict[str, Any]) -> str:
    def pct(x: float | None) -> str:
        return "-" if x is None else f"{100 * x:.1f}%"

    lines = [
        "| Profession | Recipes | Services | With product | Product and reagents named"
        " | Calculable |",
        "|---|---|---|---|---|---|",
    ]
    for p in cov["professions"]:
        lines.append(
            f"| {p['profession']} | {p['recipes']} | {p['services']}"
            f" | {p['with_product']} ({pct(p['product_share'])})"
            f" | {p['fully_named']} ({pct(p['named_share'])}) | {p['calculable']} |"
        )
    lines.append("")
    if cov["unresolved_traded"]:
        lines.append("Unresolved recipes whose name matches an item listed in the last 7 days:")
        for u in cov["unresolved_traded"]:
            lines.append(f"- {u['recipe_id']} {u['name']} ({u['profession']}): items {u['items']}")
    else:
        lines.append("No unresolved recipe matches an item listed in the last 7 days.")
    return "\n".join(lines)
