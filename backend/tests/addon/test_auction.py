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


def test_at_most_three_parents_of_a_map() -> None:
    game = Game(SETUP + "for i = 1, 8 do game.maps[i] = i + 1 end game.map = 1")
    game.do("game.open('auction')")
    assert game.fields("open")[0]["maps"] == [1, 2, 3, 4]


def test_a_place_without_a_map() -> None:
    game = Game(SETUP + "game.map = nil")
    game.do("game.open('auction')")
    assert "maps" not in game.fields("open")[0]


@pytest.mark.parametrize(
    ("missing", "loads", "field", "first", "second"),
    [
        (
            "game.items[2589] = nil",
            "game.item(2589, 'Linen Cloth', 13)",
            "probe",
            [None, None, None],
            [650, 2600, 7800],
        ),
        ("game.map = nil", "game.map = 1453", "maps", None, [1453, 1415, 947, 946]),
    ],
)
def test_the_opening_is_recorded_again_when_something_was_missing(
    missing: str, loads: str, field: str, first: Any, second: Any
) -> None:
    game = Game(SETUP + missing)
    game.do(f"game.open('auction') {loads} game.run(5)")
    assert [r.get(field) for r in game.fields("open")] == [first, second]
    game.do(f"game.close('auction') {missing} game.open('auction')")
    game.do("game.close('auction') game.run(5)")
    assert len(game.fields("open")) == 3


@pytest.mark.parametrize("nothing", ["nil", "game.secret"])
def test_an_auctioneer_the_client_does_not_name(nothing: str) -> None:
    """It may hide the GUID of everybody who is no player [A23], so a second look brings nothing."""
    game = Game(SETUP + f"game.npc.guid, game.npc.faction = {nothing}, {nothing}")
    game.do("game.open('auction') game.run(5)")
    [opening] = game.fields("open")
    assert opening.keys() == {"k", "maps", "gold", "probe"}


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
        game.click(function() AH.PostItem({{ bagID = 2, slotIndex = 4 }}, 2, 3, nil, 90000) end)
        game.close("auction") game.run(3600) game.open("auction")
        game.click(function() AH.PostItem({CLOAK}, 2, 3, nil, 90000) end)
        AH.CalculateCommodityDeposit(4306, 3, 18)
        game.run(1) -- 18 of something else, posted without a question
        game.click(function() AH.PostCommodity({SILK}, 3, 18, 2000) end)
    """)
    assert [r.get("item") for r in game.fields("post")] == [None] * 6


def test_the_deposit_is_that_of_the_posted_duration(game: Game) -> None:
    """An addon may show those of all three and then post for any of them."""
    game.do(f"""
        AH.CalculateItemDeposit({CLOAK}, 3, 1)
        game.bags[1] = {{}}
        for length = 1, 3 do
          game.click(function() AH.PostItem({CLOAK}, length, 1, nil, 90000) end)
        end
    """)
    assert [(r["item"], r["dep"]) for r in seen(game)] == [(9809, 20), (9809, 82), (9809, 247)]


def test_a_deposit_the_game_refuses_to_name_costs_no_post(game: Game) -> None:
    game.do("AH.CalculateCommodityDeposit = function() error('bad argument #1') end")
    game.do(f"game.click(function() AH.PostCommodity({SILK}, 3, 18, 2000) end)")
    assert seen(game) == [{k: v for k, v in SILK_POST.items() if k != "dep"}]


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
        game.fire("AUCTION_HOUSE_SHOW_ERROR", 10)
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
        {"k": "refused", "code": 10},
    ]


def test_cancellations_and_notices(game: Game) -> None:
    game.do("""
        game.auction.cancelCost[7] = 600
        game.click(function() AH.CancelAuction(7) end)
        game.click(function() AH.CancelAuction(9) end)
        game.fire("AUCTION_CANCELED", 7)
        game.fire("AUCTION_CANCELED", 0)
        game.fire("AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", 4, "Sold to somebody", 8)
    """)
    assert seen(game) == [
        {"k": "cancel", "id": 7, "cost": 600},
        {"k": "cancel", "id": 9, "cost": 0},
        {"k": "gone", "id": 7},
        {"k": "notice", "what": 4, "id": 8},
    ]


@pytest.mark.parametrize("call", ["nil", "function() error('bad argument #1') end"])
def test_a_cost_the_game_does_not_name_loses_no_cancellation(game: Game, call: str) -> None:
    game.do(f"AH.GetCancelCost = {call} game.click(function() AH.CancelAuction(7) end)")
    assert seen(game) == [{"k": "cancel", "id": 7}]


def test_gold_is_recorded_only_at_the_auction_house(game: Game) -> None:
    game.do("game.setGold(999) game.close('auction') game.setGold(5) game.open('mail')")
    game.do("game.setGold(6)")
    assert seen(game) == [{"k": "gold", "gold": 999}, {"k": "close"}]


def test_hidden_gold_is_not_recorded(game: Game) -> None:
    """The reader refuses a record of gold without gold."""
    game.do("game.setGold(game.secret)")
    assert seen(game) == []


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
        (RUNNING, 0, "row(7, 20, 2000, true, 3600)", 1),  # all of them sold
        (RUNNING, 0, "row(7, 20, 2100, false, 80000)", 1),  # another price
        (SOLD, 0, f"{SOLD}, {SOLD}", 1),
        (SOLD, 90 * 60, SOLD, 1),  # the same sale 90 minutes later: another letter
        (SOLD, 30 * 60, "row(7, 5, 10000, true, 1800)", 0),
        (SOLD, 30 * 60, "row(7, 5, 10000, true, 1855)", 0),  # the same letter within 60 seconds
        (SOLD, 30 * 60, "row(7, 5, 10000, true, 1745)", 0),
        (SOLD, 30 * 60, "row(7, 5, 10000, true, 1865)", 1),
        (SOLD, 30 * 60, "row(7, 5, 10000, true, 1735)", 1),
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


def test_the_seconds_left_are_whole(game: Game) -> None:
    """The reader refuses a part of a second, and the row with it."""
    game.do("show(row(7, 20, 2000, false, 80000.5))")
    assert [r["left"] for r in seen(game)] == [80000]


def test_a_bid_is_no_price(game: Game) -> None:
    """Without a buyout there is only the bid, and it can rise."""
    game.do("cloak = row(7, 1, nil, false, 80000) cloak.bidAmount = 500 show(cloak) show(cloak)")
    game.do("cloak.bidAmount = 650 show(cloak)")
    assert [(r.get("price"), r["bid"]) for r in seen(game)] == [(None, 500), (None, 650)]


def test_a_row_waits_for_its_name(game: Game) -> None:
    game.do(f"game.items[4306].loading = true show({RUNNING}) game.run(1.2)")
    assert game.records("own") == []
    game.do("game.items[4306].loading = nil game.run(0.5)")
    # the link was made while the name was missing, so the name comes from the item
    assert [r["name"] for r in game.records("own")] == ["Silk Cloth"]


def test_a_row_without_a_name_is_recorded_after_ten_looks(game: Game) -> None:
    game.do(f"game.items[4306].loading = true show({RUNNING}) game.run(0.1)")
    game.do("for i = 1, 5 do game.fire('OWNED_AUCTIONS_UPDATED') end game.run(4.8)")
    assert game.records("own") == []  # five seconds, however often the client tells of the list
    game.do("game.run(60)")
    [row] = game.fields("own")
    assert row["id"] == 7 and "name" not in row
    # a later list gets ten looks of its own
    game.do("show(row(8, 20, 2000, false, 80000)) game.run(2)")
    game.do("game.items[4306].loading = nil game.run(1)")
    assert [r.get("name") for r in game.fields("own")] == [None, "Silk Cloth"]


def test_the_list_is_read_only_while_the_window_is_open(game: Game) -> None:
    game.do(f"game.auction.own = {{ {RUNNING} }} game.close('auction') game.window.auction = true")
    game.do("game.fire('OWNED_AUCTIONS_UPDATED')")
    assert game.records("own") == []


BID = "game.click(function() AH.PlaceBid(5, 100) end)"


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
        game.runTo(start + 90)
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
        # not while the player reads the price
        (f"{START} {QUOTE} game.after(9, function() {CONFIRM} {BOUGHT} end)", [9]),
        (f"game.run(1) {START} {QUOTE}", [31]),  # they closed the dialog, nobody tells us
        (BID, [30]),  # some get no answer
        *(
            (f"game.after(1, function() {asked} end) game.after(4.2, function() {told} end)", [4.5])
            for asked, told in [
                (CONFIRM, BOUGHT),
                (CONFIRM, "game.fire('COMMODITY_PURCHASE_FAILED')"),
                (START, "game.fire('COMMODITY_PRICE_UNAVAILABLE')"),
                (BID, "game.fire('AUCTION_HOUSE_PURCHASE_COMPLETED', 5)"),
            ]
        ),
        ("game.run(1) game.close('auction')", []),
        ("game.run(1) game.close('auction') game.open('auction')", [3]),
        ("game.run(9) game.close('auction') game.run(1) game.open('auction')", [2, 12]),
    ],
)
def test_the_addon_asks_once_in_a_visit_and_disturbs_nobody(code: str, want: list[float]) -> None:
    assert questions(code) == want
