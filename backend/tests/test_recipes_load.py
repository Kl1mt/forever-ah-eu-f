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
    assert all(set(o) == {"cooldown_s", "note"} for o in shipped.values())


def fake_api() -> dict[str, Any]:
    tier = fixture("skill_tier_164_2938")
    api: dict[str, Any] = {
        "/data/wow/profession/index": fixture("profession_index"),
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


def test_walk_skips_test_profession_and_missing() -> None:
    api = fake_api()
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
