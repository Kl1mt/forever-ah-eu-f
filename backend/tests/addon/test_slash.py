"""`/fah` tells the player what was recorded today, and nothing else ever speaks (spec 12
section 10)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.addon.game import Game

# The first session begins at 16:46 on 2026-12-26 of the player's clock, one hour ahead of UTC.
SETUP = """
game.item(2589, "Linen Cloth", 13)
game.item(4306, "Silk Cloth", 150)
game.item(9809, "Old Cloak", 413)
game.bags[1][3] = { 4306, 18 }
game.bags[1][4] = { 9809, 3, 12728, " of the Bear" }
game.recipes[2963] = { name = "Bolt of Linen Cloth", ability = 1, item = 2996, makes = 1,
  slots = { { 1, 2, { 2589 } } } }
AH = C_AuctionHouse
AH.QueryOwnedAuctions = function() end
function buy(item, quantity, total)
  game.click(function() AH.StartCommoditiesPurchase(item, quantity) end)
  game.fire("COMMODITY_PRICE_UPDATED", 0, total)
  AH.ConfirmCommoditiesPurchase(item, quantity)
  game.fire("COMMODITY_PURCHASE_SUCCEEDED")
end
function post(call, ...) -- the Silk Cloth in the bag
  local rest = { n = select("#", ...), ... }
  game.click(function() AH[call]({ bagID = 1, slotIndex = 3 }, 2, unpack(rest, 1, rest.n)) end)
  game.fire("AUCTION_HOUSE_AUCTION_CREATED", 8)
end
function sold(item, count, bid)
  mail.send({ type = "seller", what = "sold", item = item, count = count, bid = bid, buyout = count,
    dep = 60, cut = bid / 20, gold = bid + 60 - bid / 20 })
end
"""
LAST = "Type /reload or log out, then upload the file in the tool."


@pytest.fixture
def game() -> Iterator[Game]:
    game = Game(SETUP)
    yield game
    assert game.errors == []


def fah(game: Game) -> list[str]:
    """What the player sees after typing the command."""
    before = len(game.chat)
    game.do("game.type('/fah')")
    return game.chat[before:]


# --- the lines ----------------------------------------------------------------------------------


def test_what_the_command_says(game: Game) -> None:
    game.do("""
        buy(4306, 20, 19200) game.run(60) buy(2589, 5, 65)
        sold(4306, 2, 40000) CheckInbox() game.run(60)
        post("PostCommodity", 18, 2000) game.run(4 * 3600)
        game.craft(2963)
    """)
    assert fah(game) == [
        f"Forever AH Trader {game.version}",
        "Today: 2 purchases, 1 sale letter, 1 post, 1 craft",
        "16:46 bought 20 Silk Cloth for 1g 92s",
        "16:47 bought 5 Linen Cloth for 65c",
        "16:47 sold 2 Silk Cloth for 4g",
        "16:48 posted 18 Silk Cloth for 20s each",
        "20:48 crafted Bolt of Linen Cloth",
        "Oldest record in the file: 2026-12-26 16:46",
        LAST,
    ]


def test_a_file_without_records(game: Game) -> None:
    assert fah(game) == [
        f"Forever AH Trader {game.version}",
        "Today: 0 purchases, 0 sale letters, 0 posts, 0 crafts",
        LAST,
    ]


def test_only_the_last_five_entries_are_shown(game: Game) -> None:
    game.do("for i = 1, 8 do buy(4306, i, i * 100) end")
    lines = fah(game)
    assert lines[1] == "Today: 8 purchases, 0 sale letters, 0 posts, 0 crafts"
    assert lines[2:-2] == [f"16:46 bought {i} Silk Cloth for {i}s" for i in range(4, 9)]


@pytest.mark.parametrize(
    ("copper", "text"),
    [
        (0, "0c"),
        (5, "5c"),
        (100, "1s"),
        (10_000, "1g"),
        (19_200, "1g 92s"),
        (10_005, "1g 5c"),
        (123_456, "12g 34s 56c"),
        (99_999_999_999_999, "9999999999g 99s 99c"),
    ],
)
def test_how_money_is_said(game: Game, copper: int, text: str) -> None:
    game.do(f"buy(4306, 1, {copper})")
    assert fah(game)[2] == f"16:46 bought Silk Cloth for {text}"


def test_errors_are_a_warning(game: Game) -> None:
    game.do("C_Map.GetBestMapForUnit = function() error('broken') end game.open('auction')")
    assert fah(game)[-2:] == ["Warning: 1 error today. Some trades may be missing.", LAST]
    game.do("game.close('auction') game.open('auction')")
    assert fah(game)[-2] == "Warning: 2 errors today. Some trades may be missing."


def test_the_oldest_record_of_the_file(game: Game) -> None:
    """It can lie in a finished part."""
    game.do("game.run(120) for i = 1, 500 do game.fire('COMMODITY_PRICE_UNAVAILABLE') end")
    game.do("game.run(86400) game.fire('COMMODITY_PRICE_UNAVAILABLE')")
    assert fah(game)[-2] == "Oldest record in the file: 2026-12-26 16:48"


def test_a_session_without_a_character(game: Game) -> None:
    game.do(
        "game.reload() game.logout() game.player.guid = game.secret game.start() buy(4306, 1, 5)"
    )
    assert fah(game) == [
        "Forever AH Trader records nothing: the game does not say which character this is."
        " Try /reload."
    ]


# --- what counts --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("trade", "entry"),
    [
        ("buy(4306, game.secret, 19200)", "bought Silk Cloth for 1g 92s"),
        ("C_Item.GetItemNameByID = hides buy(4306, 2, 100)", "bought 2 something for 1s"),
        ("game.fire('AUCTION_HOUSE_PURCHASE_COMPLETED', 7)", "bought something"),
        ("post('PostCommodity', 1, 2000)", "posted Silk Cloth for 20s"),
        ("post('PostCommodity', game.secret, 2000)", "posted Silk Cloth for 20s"),
        ("post('PostItem', 3, 5000)", "posted 3 Silk Cloth"),  # with a bid only
        ("C_Spell.GetSpellName = hides game.craft(2963)", "crafted something"),
    ],
)
def test_a_trade_of_which_something_is_missing(game: Game, trade: str, entry: str) -> None:
    game.do(f"local hides = function() return game.secret end {trade}")
    assert fah(game)[2] == f"16:46 {entry}"
    assert game.fields("error") == []


def test_a_bid_that_hides_its_auction(game: Game) -> None:
    game.do("game.click(function() AH.PlaceBid(game.secret, 500) end)")
    assert fah(game)[1] == "Today: 0 purchases, 0 sale letters, 0 posts, 0 crafts"
    assert game.fields("error") == []


def test_a_purchase_that_failed_does_not_count_and_names_no_other_one(game: Game) -> None:
    game.do("""
        game.click(function() AH.StartCommoditiesPurchase(4306, 10) end)
        game.fire("COMMODITY_PRICE_UPDATED", 959, 9590)
        AH.ConfirmCommoditiesPurchase(4306, 10)
        game.fire("COMMODITY_PURCHASE_FAILED")
    """)
    assert fah(game)[1] == "Today: 0 purchases, 0 sale letters, 0 posts, 0 crafts"
    game.do("game.fire('COMMODITY_PRICE_UPDATED', 13, 65)")  # one the hooks did not see
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED')")
    assert fah(game)[2] == "16:46 bought something for 65c"


def test_the_next_purchase_can_begin_before_the_answer(game: Game) -> None:
    game.do("""
        game.click(function() AH.StartCommoditiesPurchase(4306, 10) end)
        game.fire("COMMODITY_PRICE_UPDATED", 959, 9590)
        AH.ConfirmCommoditiesPurchase(4306, 10)
        game.click(function() AH.StartCommoditiesPurchase(2589, 3) end)
        game.fire("COMMODITY_PRICE_UPDATED", 13, 39)
        game.fire("COMMODITY_PURCHASE_SUCCEEDED")
        AH.ConfirmCommoditiesPurchase(2589, 3)
        game.fire("COMMODITY_PURCHASE_SUCCEEDED")
    """)
    assert fah(game)[2:4] == [
        "16:46 bought 10 Silk Cloth for 95s 90c",
        "16:46 bought 3 Linen Cloth for 39c",
    ]


def test_a_purchase_the_hooks_did_not_see(game: Game) -> None:
    """Then the player knows that something escapes the addon."""
    game.do("buy(4306, 20, 19200) game.fire('COMMODITY_PRICE_UPDATED', 959, 9590)")
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED')")
    assert fah(game)[1:4] == [
        "Today: 2 purchases, 0 sale letters, 0 posts, 0 crafts",
        "16:46 bought 20 Silk Cloth for 1g 92s",
        "16:46 bought something for 95s 90c",
    ]


def test_a_bid_that_won(game: Game) -> None:
    game.do("""
        game.auction.info[7] = { itemKey = { itemID = 9809 }, buyoutAmount = 90000,
          itemLink = game.link(9809, 12728, " of the Bear") }
        game.click(function() AH.PlaceBid(7, 90000) AH.PlaceBid(8, 500) end)
        game.fire("AUCTION_HOUSE_PURCHASE_COMPLETED", 7)
    """)
    assert fah(game)[1:3] == [
        "Today: 1 purchase, 0 sale letters, 0 posts, 0 crafts",
        "16:46 bought Old Cloak of the Bear for 9g",
    ]


def test_only_sale_letters_count(game: Game) -> None:
    game.do("""
        mail.send({ what = "expired", item = 4306, count = 12, goods = { { 4306, 12 } } })
        mail.send({ type = "buyer", what = "won", item = 4306, count = 5, bid = 100, buyout = 5,
          dep = 0, cut = 0, goods = { { 4306, 5 } } })
        mail.send({ type = "seller_temp_invoice", item = 4306, count = 1, bid = 2000, buyout = 1,
          dep = 30, cut = 100 })
        sold(9809, 0, 90000) CheckInbox() game.run(5)
    """)
    assert len(game.fields("letter")) == 4
    assert fah(game)[1:4] == [
        "Today: 0 purchases, 1 sale letter, 0 posts, 0 crafts",
        "16:46 sold Old Cloak for 9g",
        "Oldest record in the file: 2026-12-26 16:46",
    ]


def test_a_post_of_three_pieces_counts_once_and_a_refused_one_never(game: Game) -> None:
    game.do("""
        game.click(function() AH.PostCommodity({ bagID = 1, slotIndex = 3 }, 2, 18, 2000) end)
        game.fire("AUCTION_HOUSE_SHOW_ERROR", 10)
        local cloaks = { bagID = 1, slotIndex = 4 }
        game.click(function() AH.PostItem(cloaks, 2, 3, nil, 90000) end)
        game.fire("AUCTION_HOUSE_POST_WARNING")
        game.click(function() AH.ConfirmPostItem(cloaks, 2, 3, nil, 90000) end)
        for id = 1, 3 do game.fire("AUCTION_HOUSE_AUCTION_CREATED", id) end
        game.click(function() AH.PostItem(cloaks, 2, 1, 5000) end)
        game.fire("AUCTION_HOUSE_AUCTION_CREATED", 4)
    """)
    assert fah(game)[1:4] == [
        "Today: 0 purchases, 0 sale letters, 2 posts, 0 crafts",
        "16:46 posted 3 Old Cloak of the Bear for 9g each",
        "16:46 posted Old Cloak of the Bear",
    ]


def test_a_post_that_failed_does_not_count_for_another_one(game: Game) -> None:
    game.do("game.click(function() AH.PostCommodity({ bagID = 1, slotIndex = 3 }, 2, 18, 5) end)")
    game.do("game.fire('AUCTION_HOUSE_POST_ERROR') game.fire('AUCTION_HOUSE_AUCTION_CREATED', 1)")
    assert fah(game)[1] == "Today: 0 purchases, 0 sale letters, 0 posts, 0 crafts"


def test_a_craft_that_was_broken_off_does_not_count(game: Game) -> None:
    game.do("game.craft(2963) game.craft(2963, true) game.recipes[2963].name = nil")
    game.do("game.craft(2963)")
    assert fah(game)[1:4] == [
        "Today: 0 purchases, 0 sale letters, 0 posts, 2 crafts",
        "16:46 crafted Bolt of Linen Cloth",
        "16:46 crafted something",
    ]


def test_an_error_while_counting_costs_no_record() -> None:
    game = Game(SETUP + "date = nil")
    game.do("sold(4306, 2, 40000) mail.open() game.run(5) mail.openAll(0.4, game.now + 30, 0)")
    game.do("game.run(9) mail.close()")
    letter, taken = game.records("letter", "taken")
    assert taken["of"] == f"{letter['s']}-{letter['n']}"
    assert game.errors == []


def test_an_error_while_counting_an_error_is_no_second_one() -> None:
    game = Game(SETUP + "date = nil C_Map.GetBestMapForUnit = function() error('broken') end")
    game.do("game.open('auction')")
    assert [e["where"] for e in game.fields("error")] == ["auction begins"]
    assert game.errors == []


def test_a_client_that_does_not_tell_the_version() -> None:
    game = Game(SETUP + "C_AddOns.GetAddOnMetadata = function() end")
    assert fah(game)[0].strip() == "Forever AH Trader"
    assert game.errors == [] and game.fields("error") == []


def test_an_error_of_the_command_is_recorded() -> None:
    game = Game(SETUP + "print = nil")
    game.do("game.type('/fah')")
    assert [e["where"] for e in game.fields("error")] == ["/fah"]
    assert game.errors == []


# --- today --------------------------------------------------------------------------------------


def test_the_day_survives_a_reload_and_another_character(game: Game) -> None:
    game.do("buy(4306, 20, 19200) game.reload() buy(4306, 1, 100) game.logout()")
    game.do("game.player.guid = 'Player-4711-0B' game.start() buy(4306, 2, 200)")
    assert fah(game)[1:5] == [
        "Today: 3 purchases, 0 sale letters, 0 posts, 0 crafts",
        "16:46 bought 20 Silk Cloth for 1g 92s",
        "16:46 bought Silk Cloth for 1s",
        "16:46 bought 2 Silk Cloth for 2s",
    ]


def test_a_new_day_begins_at_the_midnight_of_the_player(game: Game) -> None:
    """23:59 of the player's clock is 22:59 UTC."""
    game.do("C_Map.GetBestMapForUnit = function() error('broken') end game.open('auction')")
    game.do("game.runTo(1798325999) buy(4306, 20, 19200)")
    assert fah(game)[1:3] == [
        "Today: 1 purchase, 0 sale letters, 0 posts, 0 crafts",
        "23:59 bought 20 Silk Cloth for 1g 92s",
    ]
    game.do("game.run(1)")
    assert fah(game)[1:] == [
        "Today: 0 purchases, 0 sale letters, 0 posts, 0 crafts",
        "Oldest record in the file: 2026-12-26 16:46",
        LAST,
    ]
    game.do("buy(4306, 1, 100)")
    assert fah(game)[1:3] == [
        "Today: 1 purchase, 0 sale letters, 0 posts, 0 crafts",
        "00:00 bought Silk Cloth for 1s",
    ]


# --- silence ------------------------------------------------------------------------------------


def test_nothing_is_said_without_the_command(game: Game) -> None:
    game.do("""
        buy(4306, 20, 19200) game.open("auction") game.run(5) game.close("auction") game.craft(2963)
        C_Map.GetBestMapForUnit = function() error("broken") end game.open("auction")
        sold(4306, 2, 40000) mail.open() game.run(5) game.reload() game.run(5) game.logout()
    """)
    assert game.chat == []


@pytest.mark.parametrize("typed", ["/fah", "/FAH", "/fah help", " /fah "])
def test_how_it_can_be_typed(game: Game, typed: str) -> None:
    game.do(f"game.type(({typed!r}):match('^%s*(.-)$'))")
    assert game.chat[-1] == LAST


def test_it_works_in_every_language() -> None:
    game = Game("game.locale = 'deDE'" + SETUP)
    game.do("buy(4306, 20, 19200)")
    assert fah(game)[2] == "16:46 bought 20 Deutsch: Silk Cloth for 1g 92s"
    assert game.errors == [] and game.fields("error") == []
