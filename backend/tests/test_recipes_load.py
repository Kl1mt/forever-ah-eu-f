"""Recipe loader (spec 08 section 1; P09 task 1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import orjson
import psycopg
import pytest

from fah.db.migrate import migrate
from fah.metadata import recipes as rl

FIX = Path(__file__).parent / "fixtures"


def fixture(name: str) -> Any:
    return orjson.loads((FIX / f"{name}.json").read_bytes())


def parse(
    doc: dict[str, Any], names: dict[str, list[int]] | None = None, faction: str = "alliance"
) -> rl.Recipe:
    return rl.parse_recipe(
        doc,
        profession_id=164,
        tier="Blacksmithing",
        category="Stones",
        faction=faction,
        items_by_name=names or {},
    )


def doc(**kw: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": 9000,
        "name": {"en_US": "Thing", "en_GB": "Thing", "de_DE": "Ding"},
        "reagents": [{"reagent": {"id": 2835, "name": "Rough Stone"}, "quantity": 2}],
        "crafted_quantity": {"value": 1.0},
    }
    d.update(kw)
    return d


def test_fixture_recipes() -> None:
    r = parse(fixture("recipe_1631"))
    assert (r.recipe_id, r.name, r.crafted_item_id, r.product_by) == (
        1631,
        "Rough Sharpening Stone",
        2862,
        "api",
    )
    assert r.reagents == ((2835, 1),)
    assert (r.yield_min, r.yield_max, r.expected_yield, r.status) == (1.0, 1.0, 1.0, "ok")
    assert parse(fixture("recipe_1644")).crafted_item_id == 2871


def test_faction_specific_product() -> None:
    d = doc(alliance_crafted_item={"id": 111}, horde_crafted_item={"id": 222})
    assert (parse(d).crafted_item_id, parse(d).product_by) == (111, "faction")
    assert parse(d, faction="horde").crafted_item_id == 222
    # crafted_item wins over the faction fields
    assert (
        parse(
            doc(crafted_item={"id": 5}, horde_crafted_item={"id": 222}), faction="horde"
        ).crafted_item_id
        == 5
    )


def test_missing_product_resolved_by_exact_name() -> None:
    r = parse(doc(), names={"Thing": [777], "thing": [778]})
    assert (r.crafted_item_id, r.product_by, r.status) == (777, "name", "ok")


def test_ambiguous_or_unknown_name_left_unresolved() -> None:
    r = parse(doc(), names={"Thing": [777, 778]})
    assert (r.crafted_item_id, r.status) == (None, "no_product")
    assert parse(doc(), names={"Other": [1]}).status == "no_product"


def test_service_recipes() -> None:
    assert parse(doc(name="Enchant Bracer - Minor Stamina")).status == "service"
    assert parse(doc(name="Tinker: Teleport")).status == "service"


def test_range_yield() -> None:
    r = parse(doc(crafted_item={"id": 1}, crafted_quantity={"minimum": 1.0, "maximum": 4.0}))
    assert (r.yield_min, r.yield_max, r.expected_yield) == (1.0, 4.0, 2.5)
    assert rl.parse_yield(None) == (1.0, 1.0)
    assert rl.parse_yield({"value": 200.0}) == (200.0, 200.0)


def test_no_reagents_and_duplicate_reagents() -> None:
    assert parse(doc(crafted_item={"id": 1}, reagents=[])).status == "no_reagents"
    r = parse(
        doc(
            crafted_item={"id": 1},
            reagents=[{"reagent": {"id": 5}, "quantity": 1}, {"reagent": {"id": 5}, "quantity": 2}],
        )
    )
    assert r.reagents == ((5, 3),)
    z = parse(
        doc(reagents=[{"reagent": {"id": 5}, "quantity": 0}, {"reagent": {"id": 6}, "quantity": 1}])
    )
    assert (z.reagents, z.flags) == (((6, 1),), ("zero_qty_reagent",))
    with pytest.raises(rl.RecipeLoadError):
        parse(doc(reagents=[{"reagent": {"id": 5}, "quantity": -1}]))


def test_overrides() -> None:
    o = rl.parse_overrides(
        "recipes:\n  9000: {crafted_item_id: 42, yield: [2, 4], cooldown_s: 86400}\n"
        "  9001: {exclude: true}\n  9002: {note: only a note}\n"
    )
    r = rl.apply_override(parse(doc()), o[9000])
    assert (r.crafted_item_id, r.product_by, r.status, r.source) == (
        42,
        "override",
        "ok",
        "override",
    )
    assert (r.yield_min, r.yield_max, r.cooldown_s) == (2.0, 4.0, 86400)
    ex = rl.apply_override(parse(doc(crafted_item={"id": 1})), o[9001])
    assert ex.status == "excluded"
    same = parse(doc(crafted_item={"id": 1}))
    assert rl.apply_override(same, o[9002]) == same
    assert rl.apply_override(same, None) == same
    with pytest.raises(rl.RecipeLoadError):
        rl.parse_overrides("recipes:\n  1: {colour: red}\n")
    with pytest.raises(rl.RecipeLoadError):
        rl.parse_overrides("recipes:\n  1: {yield: [1]}\n")
    shipped = rl.parse_overrides(rl.OVERRIDES_PATH.read_text())
    assert shipped[6020]["cooldown_s"] == 3600 and shipped[10487]["cooldown_s"] == 95 * 3600
    assert all(set(o) - {"cooldown_group"} == {"cooldown_s", "note"} for o in shipped.values())
    for text in ("{cooldown_group: transmute}", "{cooldown_s: 60, cooldown_group: 3}"):
        with pytest.raises(rl.RecipeLoadError, match="cooldown_group"):
            rl.parse_overrides(f"recipes:\n  1: {text}\n")


def test_the_big_transmutes_share_one_cooldown() -> None:
    """FACTS section 5: Arcanite, Legionite and the eight essence transmutes. The hourly
    ones, Elemental Fire and Mooncloth each have their own."""
    groups = rl.cooldown_groups()
    assert set(groups.values()) == {"transmute"}
    assert set(groups) == {9840, 59405, *range(9943, 9951)}


def fake_api() -> dict[str, Any]:
    """Blacksmithing as recorded. The index lists it and the test profession only: a
    listed profession without a document is a load error (P15, F-3)."""
    tier = fixture("skill_tier_164_2938")
    index = fixture("profession_index")
    index["professions"] = [p for p in index["professions"] if p["id"] in (164, 2933)]
    api: dict[str, Any] = {
        "/data/wow/profession/index": index,
        "/data/wow/profession/164": fixture("profession_164"),
        "/data/wow/profession/164/skill-tier/2938": tier,
    }
    for c in tier["categories"]:
        for r in c["recipes"]:
            api[f"/data/wow/recipe/{r['id']}"] = doc(
                id=r["id"], name=r["name"], crafted_item={"id": 50000 + r["id"]}
            )
    for rid in (1631, 1636, 1644):
        api[f"/data/wow/recipe/{rid}"] = fixture(f"recipe_{rid}")
    return api


def test_walk_skips_test_profession() -> None:
    api = fake_api()
    assert "/data/wow/profession/2933" not in api  # skipped by its name, never fetched
    seen = list(rl.walk(api.get))
    assert {p for p, *_ in seen} == {164}
    assert all(name == "Blacksmithing" for _, name, *_ in seen)
    assert len(seen) == sum(
        len(c["recipes"]) for c in api["/data/wow/profession/164/skill-tier/2938"]["categories"]
    )


@pytest.mark.db
def test_load_stores_and_queues(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    api = fake_api()
    ov = tmp_path / "o.yaml"
    ov.write_text("recipes:\n  1631: {cooldown_s: 3600}\n  99: {exclude: true}\n")
    out = rl.load(db, api.get, ov)
    n = len(list(rl.walk(api.get)))
    assert out["recipes"] == n and out["professions"] == 1 and out["overrides"] == 1
    row = db.execute(
        "SELECT name, crafted_item_id, source, status, cooldown_s, tier FROM recipe"
        " WHERE recipe_id = 1631"
    ).fetchone()
    assert row == ("Rough Sharpening Stone", 2862, "override", "ok", 3600, "Blacksmithing")
    assert db.execute(
        "SELECT qty FROM recipe_reagent WHERE recipe_id = 1631 AND item_id = 2835"
    ).fetchone() == (1,)
    assert db.execute("SELECT status FROM item WHERE item_id = 2835").fetchone() == ("pending",)
    assert db.execute("SELECT name FROM profession").fetchall() == [("Blacksmithing",)]
    # a second load replaces everything
    rl.load(db, api.get, ov)
    assert db.execute("SELECT count(*) FROM recipe").fetchone() == (n,)
    assert rl.recipes_due(db)
    db.execute("INSERT INTO job_run (job, finished_at, status) VALUES ('recipes', now(), 'ok')")
    assert not rl.recipes_due(db)


def test_class_items_pages_by_id() -> None:
    """The search caps at 1000 results with one page, so it is paged by id."""
    body = fixture("search_item_class9")
    assert body["resultCountCapped"] is True and body["pageCount"] == 1
    first = body["results"][0]["data"]
    assert first["item_class"]["id"] == 9 and "preview_item" not in first

    all_ids = list(range(1, 2501))
    calls: list[int] = []

    def search(after: int) -> list[dict[str, Any]]:
        calls.append(after)
        page = [i for i in all_ids if i > after][: rl.SEARCH_PAGE]
        return [{"id": i, "name": {"en_US": f"Pattern: R{i}"}} for i in page]

    items = rl.class_items(search)
    assert [i for i, _ in items] == all_ids and calls == [0, 1000, 2000]


def test_match_recipe_items() -> None:
    items = [
        (14526, "Pattern: Mooncloth"),
        (14527, "Pattern: Mooncloth Bag"),
        (7, "Formula: Enchant Bracer - Minor Health"),
        (8, "Mooncloth"),
        (9, "Plans: Golden Scale Coif"),
        (10, "Plans: Golden Scale Coif"),
    ]
    names = {"Mooncloth", "Enchant Bracer - Minor Health", "Golden Scale Coif"}
    assert rl.match_recipe_items(items, names) == [7, 9, 10, 14526]


# The 18 of Blizzard's 1,972 recipe items whose name differs from their recipe's in punctuation
# or case (read on 2026-12-28; all others are equal or teach no known recipe).
SPELLED_OTHERWISE = [
    (9304, "Recipe: Transmute Iron to Gold", "Transmute: Iron to Gold"),
    (9305, "Recipe: Transmute Mithril to Truesilver", "Transmute: Mithril to Truesilver"),
    (12958, "Recipe: Transmute Arcanite", "Transmute: Arcanite"),
    (13482, "Recipe: Transmute Air to Fire", "Transmute: Air to Fire"),
    (13483, "Recipe: Transmute Fire to Earth", "Transmute: Fire to Earth"),
    (13484, "Recipe: Transmute Earth to Water", "Transmute: Earth to Water"),
    (13485, "Recipe: Transmute Water to Air", "Transmute: Water to Air"),
    (13486, "Recipe: Transmute Undeath to Water", "Transmute: Undeath to Water"),
    (13487, "Recipe: Transmute Water to Undeath", "Transmute: Water to Undeath"),
    (13488, "Recipe: Transmute Life to Earth", "Transmute: Life to Earth"),
    (13489, "Recipe: Transmute Earth to Life", "Transmute: Earth to Life"),
    (20761, "Recipe: Transmute Elemental Fire", "Transmute: Elemental Fire"),
    (
        215163,
        "Recipe: Mildly-Irradiated Rejuvenation Potion",
        "Mildly Irradiated Rejuvenation Potion",
    ),
    (
        264233,
        "Schematic: Dimensional Transporter: Mt. Hyjal",
        "Dimensional Transporter - Mt. Hyjal",
    ),
    (
        274391,
        "Formula: Enchant Off Hand - Superior Intellect",
        "Enchant Off-Hand - Superior Intellect",
    ),
    (
        274392,
        "Formula: Enchant Off Hand - Excellent Spirit",
        "Enchant Off-Hand - Excellent Spirit",
    ),
    (274393, "Formula: Enchant Off Hand - Wisdom", "Enchant Off-Hand - Wisdom"),
    (284871, "Recipe: Transmute Legionite", "Transmute: Legionite"),
]


def test_recipe_items_match_whatever_the_punctuation() -> None:
    names = {recipe for _, _, recipe in SPELLED_OTHERWISE} | {"...", "Smelt Iron"}
    items = [(i, item) for i, item, _ in SPELLED_OTHERWISE]
    other = [
        (1, "Recipe: Transmute Arcanite Bar"),
        (2, "Recipe: Arcanite"),
        (3, "Transmute: Arcanite"),  # the part after the colon is the name
        (4, "Transmute Arcanite"),
        (5, "Recipe: -"),
        (6, "Recipe: "),
    ]
    assert rl.match_recipe_items(items + other, names) == sorted(i for i, _ in items)


@pytest.mark.db
def test_the_database_compares_names_by_the_same_rule(db: psycopg.Connection) -> None:
    migrate(db)
    names = [n for _, *two in SPELLED_OTHERWISE for n in two]
    names += ["Recipe: ", ": x", "a:b", "a: b: c", "", "...", "Élune's  Güld_1", "x  -: Y: 'Z'"]
    for name in names:
        row = db.execute("SELECT plain_name(%s), taught_name(%s)", (name, name)).fetchone()
        assert row == (rl.plain_name(name), rl.taught_name(name)), name
    db.execute("INSERT INTO profession VALUES (171, 'Alchemy')")
    for i, item, recipe in SPELLED_OTHERWISE:
        db.execute(
            "INSERT INTO recipe (recipe_id, profession_id, name, source, status, raw)"
            " VALUES (%s, 171, %s, 'blizzard', 'ok', '{}')",
            (i, recipe),
        )
        db.execute(
            "INSERT INTO item (item_id, name, status, class_id, source, skill_profession_id,"
            " skill_level) VALUES (%s, %s, 'ok', 9, 'blizzard', 171, 275)",
            (i, item),
        )
    got = db.execute("SELECT recipe_id, required_skill FROM recipe_skill ORDER BY 1").fetchall()
    assert got == [(i, 275) for i, _, _ in SPELLED_OTHERWISE]


@pytest.mark.db
def test_load_queues_recipe_items(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    api = fake_api()
    ov = tmp_path / "o.yaml"
    ov.write_text("recipes: {}\n")

    def search(after: int) -> list[dict[str, Any]]:
        docs: list[dict[str, Any]] = [
            {"id": 7975, "name": {"en_US": "Plans: Rough Sharpening Stone"}},
            {"id": 7976, "name": {"en_US": "Plans: Something Else"}},
        ]
        return [d for d in docs if d["id"] > after]

    out = rl.load(db, api.get, ov, search=search)
    assert out["recipe_items_queued"] == 1
    assert db.execute("SELECT status FROM item WHERE item_id = 7975").fetchone() == ("pending",)
    assert db.execute("SELECT 1 FROM item WHERE item_id = 7976").fetchone() is None
