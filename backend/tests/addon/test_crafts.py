"""What the addon records of a craft (spec 12 section 4: `recipe`, `cast` and `made`)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.addon.game import Game, link

# Slots of a recipe: 0 optional, 1 basic, 2 finishing, 3 automatic.
SETUP = """
game.item(2318, "Light Leather", 15)
game.item(2321, "Fine Thread", 25)
game.item(2319, "Medium Leather", 50)
game.item(6209, "Old Sword", 5000)
game.recipes[3816] = { name = "Cured Light Hide", ability = 1500, item = 2319, makes = 2,
  slots = { { 1, 5, { 2318 } }, { 1, 1, { 2321 } } } }
game.recipes[7420] = { name = "Enchant Chest - Minor Health", ability = 4291, makes = 1,
  slots = { { 1, 1, { 10940 } } } }
"""
MEDIUM = link(2319)
RECIPE = {
    "k": "recipe",
    "spell": 3816,
    "ability": 1500,
    "item": 2319,
    "makes": 2,
    "need": [[2318, 5], [2321, 1]],
}
CAST = {"k": "cast", "spell": 3816}
MADE = {"k": "made", "item": 2319, "link": MEDIUM, "qty": 2, "op": 9}


@pytest.fixture
def game() -> Iterator[Game]:
    game = Game(SETUP)
    yield game
    assert game.errors == [] and game.fields("error") == []
    game.do("game.reload()")
    game.upload()  # the server takes every record of these tests


# --- the recipe ---------------------------------------------------------------------------------


def test_three_crafts_and_one_broken_off(game: Game) -> None:
    game.do("for i = 1, 3 do game.craft(3816) game.made(2319, 2) end game.craft(3816, true)")
    assert game.fields() == [RECIPE, CAST, MADE, CAST, MADE, CAST, MADE]


def test_a_recipe_is_recorded_once_in_a_session(game: Game) -> None:
    game.do("game.craft(3816) game.craft(7420) game.craft(3816) game.reload() game.craft(3816)")
    assert [(r["k"], r.get("spell")) for r in game.fields()] == [
        ("recipe", 3816),
        ("cast", 3816),
        ("recipe", 7420),
        ("cast", 7420),
        ("cast", 3816),
        ("end", None),
        ("recipe", 3816),
        ("cast", 3816),
    ]


def test_an_enchantment_has_no_product(game: Game) -> None:
    game.do("game.craft(7420)")
    assert game.fields("recipe") == [
        {"k": "recipe", "spell": 7420, "ability": 4291, "makes": 1, "need": [[10940, 1]]}
    ]


def test_only_basic_reagents_are_needed(game: Game) -> None:
    game.do("""
        game.recipes[1] = { name = "Test", ability = 2, item = 2319, makes = 1, slots = {
          { 1, 4, { 2318, 2319, 6209 } }, -- one reagent in three qualities
          { 0, 1, { 5498, 5500 } }, { 2, 1, { 858 } }, { 3, 1, { 7073 } },
          { 1, 3, { { currency = 77 } } }, { 1, 0, { 2321 } }, { 1, 2, {} }, { 1, 2, { 2321 } },
        } }
        game.craft(1)
    """)
    assert game.fields("recipe")[0]["need"] == [[2318, 4], [2321, 2]]


def test_a_reagent_whose_slot_hides_its_type_is_not_named(game: Game) -> None:
    game.do("game.hide(Enum.CraftingReagentType.Basic) game.craft(3816)")
    assert game.fields("recipe")[0]["need"] == []


@pytest.mark.parametrize("spell", ["nil", "game.secret", "game.hide(3816) or 3816"])
def test_a_craft_whose_recipe_is_not_named(game: Game, spell: str) -> None:
    game.do(f"game.fire('TRADE_SKILL_CRAFT_BEGIN', {spell})")
    assert game.fields() == []


def test_a_recipe_that_makes_nothing_the_game_could_count(game: Game) -> None:
    game.do("game.recipes[3816].makes = 0 game.recipes[3816].slots = {} game.craft(3816)")
    assert game.fields("recipe") == [
        {"k": "recipe", "spell": 3816, "ability": 1500, "item": 2319, "need": []}
    ]


@pytest.mark.parametrize(
    ("broken", "lost"),
    [
        ("GetRecipeInfo = nil", {"ability"}),
        ("GetRecipeInfo = function() error('broken') end", {"ability"}),
        ("GetRecipeSchematic = nil", {"item", "makes", "need"}),
        ("GetRecipeSchematic = function() error('broken') end", {"item", "makes", "need"}),
    ],
)
def test_a_function_a_patch_has_dropped_costs_only_its_own_fields(
    broken: str, lost: set[str]
) -> None:
    game = Game(SETUP + f"C_TradeSkillUI.{broken}")
    game.do("game.craft(3816) game.craft(3816) game.made(2319, 2)")
    recipe = {name: value for name, value in RECIPE.items() if name not in lost}
    assert game.fields("recipe", "cast", "made") == [recipe, CAST, CAST, MADE]
    assert [e["where"] for e in game.fields("error")] == ["recipe"]
    assert game.errors == []


@pytest.mark.parametrize(
    ("answer", "lost"),
    [("GetRecipeInfo", {"ability"}), ("GetRecipeSchematic", {"item", "makes", "need"})],
)
def test_a_recipe_the_client_does_not_know_costs_only_its_fields(
    game: Game, answer: str, lost: set[str]
) -> None:
    game.do(f"C_TradeSkillUI.{answer} = function() end game.craft(3816)")
    recipe = {name: value for name, value in RECIPE.items() if name not in lost}
    assert game.fields() == [recipe, CAST]


# --- the cast -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "event",
    [
        "'player', 'Cast-1', 116, 1",  # another spell
        "'target', 'Cast-1', 3816, 1",
        "'player', game.secret, game.secret",
        "game.secret, 'Cast-1', 3816",
        "'player', 'Cast-1', 7420",  # a recipe that has no record yet
    ],
)
def test_a_cast_that_is_no_craft_of_the_player(game: Game, event: str) -> None:
    game.do(f"game.craft(3816, true) game.fire('UNIT_SPELLCAST_SUCCEEDED', {event})")
    assert game.fields() == [RECIPE]


@pytest.mark.parametrize("hidden", ["3816", "'player'"])
def test_a_cast_that_is_hidden(game: Game, hidden: str) -> None:
    """The client can hide of what and of whom this event tells."""
    game.do(f"game.craft(3816, true) game.hide({hidden})")
    game.do("game.fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 3816)")
    assert game.fields() == [RECIPE]


def test_a_spell_of_a_character_who_never_made_anything(game: Game) -> None:
    game.do("game.fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 116, 1)")
    assert game.fields() == []


def test_a_craft_can_end_after_a_reload(game: Game) -> None:
    game.do("game.craft(3816, true) game.reload()")
    game.do("game.fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 3816, 1)")
    assert game.fields() == [RECIPE, {"k": "end"}, CAST]


# --- the product --------------------------------------------------------------------------------


def test_what_came_back_is_named(game: Game) -> None:
    game.do("game.craft(3816) game.made(2319, 3, { { 2318, 2 }, { 2321, 1 } })")
    assert game.fields("made") == [MADE | {"qty": 3, "back": [[2318, 2], [2321, 1]]}]


def test_the_product_is_what_the_game_says(game: Game) -> None:
    """An enchanted item, the reward of a first craft, or dust without a recipe: the server decides
    what to do with it."""
    game.do("game.craft(7420) game.made(6209, 1, nil, { isEnchant = true })")
    game.do(
        "game.craft(3816) game.made(2319, 2) game.made(2321, 3, nil, { firstCraftReward = true })"
    )
    game.do("game.made(10940, 4, nil, { hyperlink = '', operationID = 0 })")
    assert game.fields("made") == [
        {"k": "made", "item": 6209, "link": link(6209), "qty": 1, "op": 9, "ench": 1},
        MADE,
        {"k": "made", "item": 2321, "link": link(2321), "qty": 3, "op": 9, "extra": 1},
        {"k": "made", "item": 10940, "qty": 4, "op": 0},
    ]


def test_hidden_flags_of_a_product_count_as_missing(game: Game) -> None:
    game.do("game.made(2319, 2, nil, { isEnchant = game.secret, firstCraftReward = game.secret })")
    assert game.fields("made") == [MADE]


@pytest.mark.parametrize("result", ["0, 1", "2319, 0", "game.secret, 1", "2319, game.secret"])
def test_a_result_without_goods_is_not_recorded(game: Game, result: str) -> None:
    """The game fills in 0 where it has nothing to say."""
    game.do("game.link = function() return '' end")
    game.do(f"game.craft(3816) game.made({result})")
    assert game.fields() == [RECIPE, CAST]


def test_a_returned_currency_and_a_hidden_reagent(game: Game) -> None:
    game.do("""
        game.made(2319, 2, nil, { resourcesReturned = {
          { reagent = { currencyID = 77 }, quantity = 5 },
          { reagent = { itemID = game.secret }, quantity = 1 },
          { reagent = { itemID = 2318 }, quantity = game.secret },
        } })
        game.made(2319, 2, nil, { resourcesReturned = {} })
    """)
    assert game.fields("made") == [MADE | {"back": [[None, 1], [2318, None]]}, MADE]


def test_the_maker_of_goods_is_not_named(game: Game) -> None:
    """The link of crafted goods can hold the id of the character who made them."""
    game.do("""
        local link = game.link
        game.link = function(...) return (link(...):gsub("|h%[", "Player-4711-0ABCDEF9:%0")) end
        game.made(2319, 2)
        game.put(1, 1, { 2319, 2 })
        game.open("merchant") game.sell(1, 1) game.run(1) game.close("merchant") game.run(2)
        game.put(1, 1, { 2319, 5 })
    """)
    goods = "item:2319::::::::29:1485::::::::"
    assert game.holds()["Player-4711-0ABCDEF1"]["bags"]["rows"] == [[2319, goods, 5]]
    made, shop = game.fields("made", "shop")
    assert made["link"] == goods and shop["rows"] == [[2319, goods, -2, 50, 0, 0]]
    assert b"0ABCDEF9" not in game.saved
