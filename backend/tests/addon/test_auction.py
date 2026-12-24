"""What the addon records at the auction house (spec 12 sections 4 and 5)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.addon.game import Game

SETUP = """
game.item(2589, "Linen Cloth", 13)
game.item(4306, "Silk Cloth", 150)
game.item(9809, "Old Cloak", 413)
game.bags[1][3] = { 4306, 18 }
game.bags[1][4] = { 9809, 1, 12728, " of the Bear" }
AH = C_AuctionHouse
function row(id, quantity, price, sold, left) -- of the own auctions
  return { auctionID = id, itemKey = { itemID = 4306 }, itemLink = game.link(4306),
    quantity = quantity, buyoutAmount = price, status = sold and 1 or 0, timeLeftSeconds = left }
end
function show(...)
  game.auction.own = { ... }
  game.fire("OWNED_AUCTIONS_UPDATED")
end
"""
SILK_LINK = "item:4306::::::::29:1485:::::::"
CLOAK_LINK = "item:9809::::::::29:1485::1:1:12728:::::"


@pytest.fixture
def game() -> Iterator[Game]:
    """The player stands at an auctioneer; what the opening itself records is left out."""
    game = Game(SETUP)
    game.do("game.auction.answers = false game.open('auction') game.run(5)")
    yield game
    assert game.errors == [] and game.fields("error") == []


def seen(game: Game) -> list[dict[str, Any]]:
    return game.fields()[1:]


# --- the house -------------------------------------------------------------------------------


def test_the_opening_tells_which_house_it_is(game: Game) -> None:
    assert game.fields() == [
        {
            "k": "open",
            "npc": 8670,
            "fac": "Alliance",
            "maps": [1453, 1415, 947, 946],
            "gold": 1_000_000,
            "probe": [650, 2600, 7800],  # 1,000 Linen Cloth at 13 copper: 5, 20 and 60 %
        }
    ]


def test_the_opening_is_recorded_again_when_something_was_missing() -> None:
    game = Game(SETUP + "game.items[2589] = nil")
    game.do("game.open('auction') game.item(2589, 'Linen Cloth', 13) game.run(5)")
    assert [r["probe"] for r in game.fields("open")] == [[None, None, None], [650, 2600, 7800]]
    game.do("game.close('auction') game.items[2589] = nil game.open('auction')")
    game.do("game.close('auction') game.run(5)")
    assert len(game.fields("open")) == 3


# --- purchases ---------------------------------------------------------------------------------

START = "game.click(function() AH.StartCommoditiesPurchase(4306, 10) end)"
QUOTE = "game.fire('COMMODITY_PRICE_UPDATED', 959, 9590)"
CONFIRM = "AH.ConfirmCommoditiesPurchase(4306, 10) AH.CancelCommoditiesPurchase()"
BOUGHT = (
    "game.fire('COMMODITY_PURCHASE_SUCCEEDED') game.fire('AUCTION_HOUSE_PURCHASE_COMPLETED', 0)"
)
BUY = {"k": "buy", "item": 4306, "qty": 10}
PRICE = {"k": "quote", "unit": 959, "total": 9590}
YES = {"k": "buy_yes", "item": 4306, "qty": 10}


def test_a_purchase(game: Game) -> None:
    game.do(START + QUOTE + CONFIRM + BOUGHT)
    assert seen(game) == [BUY, PRICE, YES, {"k": "buy_ok"}]


def test_the_same_quote_counts_once_in_an_order(game: Game) -> None:
    """The second of two equal purchases has a price of its own."""
    game.do(START + QUOTE + QUOTE + CONFIRM + QUOTE + BOUGHT)
    game.do(START + QUOTE + CONFIRM + BOUGHT)
    assert seen(game) == [BUY, PRICE, YES, {"k": "buy_ok"}] * 2


def test_a_purchase_that_fails(game: Game) -> None:
    game.do(START + "game.fire('COMMODITY_PRICE_UNAVAILABLE')")
    game.do(START + QUOTE + CONFIRM + "game.fire('COMMODITY_PURCHASE_FAILED')")
    assert seen(game) == [BUY, {"k": "quote_no"}, BUY, PRICE, YES, {"k": "buy_no"}]


def test_a_bid(game: Game) -> None:
    game.do("""
        game.auction.info[77] = { itemKey = { itemID = 9809 }, buyoutAmount = 12000,
          itemLink = game.link(9809, 12728, " of the Bear") }
        game.click(function() AH.PlaceBid(77, 12000) AH.PlaceBid(78, 500) end)
        game.fire("AUCTION_HOUSE_PURCHASE_COMPLETED", 77)
    """)
    assert seen(game) == [
        {
            "k": "bid",
            "id": 77,
            "amount": 12000,
            "item": 9809,
            "link": CLOAK_LINK,
            "name": "Old Cloak of the Bear",
            "buyout": 12000,
        },
        {"k": "bid", "id": 78, "amount": 500},
        {"k": "bid_ok", "id": 77},
    ]


# --- postings ------------------------------------------------------------------------------------

SILK_POST = {
    "k": "post",
    "com": 1,
    "item": 4306,
    "link": SILK_LINK,
    "name": "Silk Cloth",
    "qty": 18,
    "unit": 2000,
    "dur": 3,
    "dep": 1620,  # 18 x 150 x 60 %
}
CLOAK_POST = {
    "k": "post",
    "item": 9809,
    "link": CLOAK_LINK,
    "name": "Old Cloak of the Bear",
    "qty": 3,
    "unit": 90000,
    "bid": 50000,
    "dur": 2,
    "dep": 82,  # of one piece: 413 x 20 %, rounded down
}
SILK = "{ bagID = 1, slotIndex = 3 }"
CLOAK = "{ bagID = 1, slotIndex = 4 }"


def test_posts_read_from_the_bag(game: Game) -> None:
    game.do(f"""game.click(function()
        AH.PostCommodity({SILK}, 3, 18, 2000)
        AH.PostItem({CLOAK}, 2, 3, 50000, 90000)
    end)""")
    assert seen(game) == [SILK_POST, CLOAK_POST]


def test_posts_whose_slot_is_empty_when_the_hook_runs(game: Game) -> None:
    """Then the last question of the sell window for the deposit tells the item."""
    game.do(f"""
        game.answer = function() game.bags[1] = {{}} end
        AH.CalculateCommodityDeposit(4306, 3, 18)
        AH.CalculateItemDeposit({CLOAK}, 2, 3)
        game.click(function() AH.PostItem({CLOAK}, 2, 3, 50000, 90000) end)
        game.click(function() AH.PostCommodity({SILK}, 3, 18, 2000) end)
        game.click(function() AH.PostItem({SILK}, 2, 1, nil, 5) end)
    """)
    silk = {k: v for k, v in SILK_POST.items() if k != "link"}
    unknown = {"k": "post", "qty": 1, "unit": 5, "dur": 2}
    assert seen(game) == [CLOAK_POST, silk, unknown]


def test_an_older_question_for_a_deposit_names_no_other_post(game: Game) -> None:
    """For example when another addon posts without asking."""
    game.do(f"""
        AH.CalculateCommodityDeposit(4306, 3, 18)
        AH.CalculateItemDeposit({CLOAK}, 2, 3)
        game.bags[1] = {{}}
        game.click(function() AH.PostCommodity({SILK}, 3, 7, 2000) end)
        game.click(function() AH.PostCommodity({SILK}, 2, 18, 2000) end)
        game.click(function() AH.PostItem({SILK}, 2, 3, nil, 90000) end)
    """)
    assert [r.get("item") for r in seen(game)] == [None, None, None]


def test_a_post_that_asks_first(game: Game) -> None:
    game.do(f"""
        game.click(function() AH.PostItem({CLOAK}, 2, 3, 50000, 90000) end)
        game.fire("AUCTION_HOUSE_POST_WARNING", 1, 82)
        game.click(function() AH.ConfirmPostItem({CLOAK}, 2, 3, 50000, 90000) end)
        game.click(function() AH.PostCommodity({SILK}, 3, 18, 2000) end)
        game.fire("AUCTION_HOUSE_POST_WARNING", 1, 82)
        game.click(function() AH.ConfirmPostCommodity({SILK}, 3, 18, 2000) end)
    """)
    asked = {"k": "post_ask"}
    want = [CLOAK_POST, asked, CLOAK_POST | {"k": "post_yes"}]
    want += [SILK_POST, asked, SILK_POST | {"k": "post_yes"}]
    assert seen(game) == want


def test_the_auctions_of_a_post(game: Game) -> None:
    game.do("""
        game.auction.info[7] = { itemKey = { itemID = 9809 }, buyoutAmount = 90000,
          itemLink = game.link(9809, 12728, " of the Bear") }
        game.auction.info[8] = { itemKey = { itemID = 4306 }, buyoutAmount = 2000 }
        for id = 7, 9 do game.fire("AUCTION_HOUSE_AUCTION_CREATED", id) end
        game.fire("AUCTION_HOUSE_POST_ERROR")
        game.fire("AUCTION_MULTISELL_FAILURE")
    """)
    assert seen(game) == [
        {
            "k": "post_ok",
            "id": 7,
            "item": 9809,
            "link": CLOAK_LINK,
            "name": "Old Cloak of the Bear",
            "unit": 90000,
        },
        {"k": "post_ok", "id": 8, "item": 4306, "name": "Silk Cloth", "unit": 2000},
        {"k": "post_ok", "id": 9},
        {"k": "post_no"},
        {"k": "post_no"},
    ]


def test_cancellations_and_notices(game: Game) -> None:
    game.do("""
        game.click(function() AH.CancelAuction(7) end)
        game.fire("AUCTION_CANCELED", 7)
        game.fire("AUCTION_CANCELED", 0)
        game.fire("AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", 4, "Sold to somebody", 8)
    """)
    assert seen(game) == [
        {"k": "cancel", "id": 7},
        {"k": "gone", "id": 7},
        {"k": "notice", "what": 4, "id": 8},
    ]


def test_gold_is_recorded_only_at_the_auction_house(game: Game) -> None:
    game.do("game.setGold(999) game.close('auction') game.setGold(5) game.open('mail')")
    game.do("game.setGold(6)")
    assert seen(game) == [{"k": "gold", "gold": 999}, {"k": "close"}]


# --- own auctions ----------------------------------------------------------------------------

HOUR = 3600
RUNNING = "row(7, 20, 2000, false, 80000)"
SOLD = "row(7, 5, 10000, true, 3600)"  # the letter comes in an hour


@pytest.mark.parametrize(
    ("before", "wait", "now", "recorded"),
    [
        (None, 0, RUNNING, 1),
        (RUNNING, 0, RUNNING, 0),
        (RUNNING, 0, f"row(7, 15, 2000, false, 80000), {SOLD}", 2),
        (SOLD, 0, f"{SOLD}, {SOLD}", 1),
        (SOLD, 90 * 60, SOLD, 1),  # the same sale 90 minutes later: another letter
        (SOLD, 30 * 60, "row(7, 5, 10000, true, 1800)", 0),
        (RUNNING, 47 * HOUR, RUNNING, 0),
        (RUNNING, 48 * HOUR, RUNNING, 1),  # forgotten after two days
    ],
)
def test_a_row_is_recorded_once(
    game: Game, before: str | None, wait: int, now: str, recorded: int
) -> None:
    if before:
        game.do(f"show({before})")
    count = len(game.records("own"))
    game.do(f"game.logout() game.run({wait}) game.start() game.open('auction') show({now})")
    assert len(game.records("own")) == count + recorded


def test_the_fields_of_a_row(game: Game) -> None:
    game.do(f"show({RUNNING}, {SOLD})")
    first = {"k": "own", "id": 7, "sold": 0, "item": 4306, "link": SILK_LINK}
    first |= {"name": "Silk Cloth", "qty": 20, "price": 2000, "left": 80000}
    assert seen(game) == [first, first | {"sold": 1, "qty": 5, "price": 10000, "left": 3600}]


def test_a_row_waits_for_its_name(game: Game) -> None:
    game.do(f"game.items[4306].loading = true show({RUNNING}) game.run(1.2)")
    assert game.records("own") == []
    game.do("game.items[4306].loading = nil game.run(0.5)")
    # the link was made while the name was missing, so the name comes from the item
    assert [r["name"] for r in game.records("own")] == ["Silk Cloth"]


def test_a_row_without_a_name_is_recorded_after_ten_looks(game: Game) -> None:
    game.do(f"game.items[4306].loading = true show({RUNNING}) game.run(4.9)")
    assert game.records("own") == []
    game.do("game.run(60)")
    [row] = game.fields("own")
    assert row["id"] == 7 and "name" not in row


def test_the_list_is_read_only_while_the_window_is_open(game: Game) -> None:
    game.do(f"game.auction.own = {{ {RUNNING} }} game.close('auction') game.window.auction = true")
    game.do("game.fire('OWNED_AUCTIONS_UPDATED')")
    assert game.records("own") == []


def questions(code: str) -> list[float]:
    """Seconds after the opening at which the addon asked for the list."""
    game = Game(SETUP)
    game.do(f"""
        asked = {{ n = 0 }}
        local start = game.now
        hooksecurefunc(AH, "QueryOwnedAuctions", function()
          asked.n = asked.n + 1
          asked[asked.n] = game.now - start
        end)
        game.open("auction")
        {code}
        game.runTo(start + 60)
    """)
    assert game.errors == [] and game.fields("error") == []
    asked = game.do("return asked")
    return [round(asked[i + 1], 2) for i in range(asked[b"n"])]


@pytest.mark.parametrize(
    ("code", "want"),
    [
        ("", [2]),
        ("game.auction.answers = false", [2]),  # never twice, even without an answer
        ("game.after(1.9, function() show() end)", []),  # the player opened the tab
        (
            "game.auction.ready = false game.after(7.2, function() game.auction.ready = true end)",
            [7.5],
        ),
        (
            "game.after(1.4, function() game.fire('AUCTION_HOUSE_THROTTLED_MESSAGE_SENT') end)",
            [3.5],
        ),
        (f"game.after(1, function() {START} end) game.after(6.1, function() {QUOTE} end)", [6.5]),
        (f"game.after(1, function() {START} end)", [11]),  # no answer for ten seconds
        (
            f"game.after(1, function() {CONFIRM} end) game.after(4.2, function() {BOUGHT} end)",
            [4.5],
        ),
        ("game.run(1) game.close('auction')", []),
        ("game.run(1) game.close('auction') game.open('auction')", [3]),
        ("game.run(9) game.close('auction') game.run(1) game.open('auction')", [2, 12]),
    ],
)
def test_the_addon_asks_once_in_a_visit_and_disturbs_nobody(code: str, want: list[float]) -> None:
    assert questions(code) == want
