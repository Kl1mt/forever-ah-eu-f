"""A visit to a merchant is one record, made of what changed in the bags (spec 12 section 7)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.addon.game import Game, link

SETUP = """
game.npc.guid = "Creature-0-4711-0-1-5134-000012AB"
game.item(858, "Lesser Healing Potion", 25)
game.item(2321, "Fine Thread", 2)
game.item(2580, "White Robe", 30)
game.item(2592, "Wool Cloth", 33)
game.item(2593, "Flask of Port", 50)
game.item(5498, "Small Lustrous Pearl", 200)
game.item(6209, "Old Sword", 5000)
game.item(7073, "Broken Fang", 6, Enum.ItemQuality.Poor)
game.item(9809, "Old Cloak", 413)
"""
WOOL = link(2592)
THREAD = link(2321)
OPEN = "game.open('merchant')"
CLOSE = "game.close('merchant') game.run(2)"


@pytest.fixture
def game() -> Iterator[Game]:
    game = Game(SETUP)
    yield game
    assert game.errors == [] and game.fields("error") == []
    game.do("game.reload()")
    game.upload()  # the server takes every record of these tests


def rows(game: Game) -> list[list[Any]]:
    """The rows of the only visit so far."""
    [shop] = game.fields("shop")
    rows: list[list[Any]] = shop["rows"]
    return rows


# --- the table of section 7 ---------------------------------------------------------------------

VISITS = [
    pytest.param(
        "for slot = 1, 15 do game.bags[5][slot] = { 2592, 20 } end",  # the reagent bag
        "for slot = 1, 15 do game.sell(5, slot) end",
        [2592, WOOL, -300, 33, 0, 0],
        (9900, 0),
        id="wool",
    ),
    pytest.param(
        "game.bags[1][1] = { 2321, 5 } game.merchant.goods = { { 2321, 10, 1 } }",
        "game.restock(1, 2, 1, 20) game.run(1) game.put(1, 2, { 2321, 5 })",
        [2321, THREAD, 5, 0, 10, 1],
        (0, 200),
        id="thread",
    ),
    pytest.param(
        "game.bags[1][1] = { 858, 3 }",
        "game.put(1, 1, { 858, 2 })",
        [858, link(858), -1, 0, 0, 0],
        (0, 0),
        id="potion",
    ),
    pytest.param(
        "game.bags[1][1] = { 5498, 2 }",
        "game.put(1, 1, { 5498, 5 })",
        [5498, link(5498), 3, 0, 0, 0],
        (0, 0),
        id="pearls",
    ),
    pytest.param(
        "game.bags[1][1] = { 6209, 1 }",
        "game.sell(1, 1) game.run(1) game.buyBack(1, 1)",
        [6209, link(6209), 0, 5000, 0, 0],
        (5000, 5000),
        id="sword",
    ),
    pytest.param(
        "for slot = 1, 10 do game.bags[1][slot] = { 2580, 1 } end",
        "for slot = 1, 10 do if slot < 4 then game.sell(1, slot) else game.put(1, slot) end end",
        [2580, link(2580), -10, 30, 0, 0],
        (90, 0),
        id="robes",
    ),
    pytest.param(
        "game.bags[1][1] = { 858, 3 } game.merchant.buyback = { { 858, 1, 25 } }",
        "game.put(1, 1, { 858, 1 })",
        [858, link(858), -2, 25, 0, 0],
        (0, 0),
        id="potions, one sold before",
    ),
    pytest.param(
        "game.merchant.buyback = { { 5498, 2, 400 } }",
        "game.put(1, 1, { 5498, 3 })",
        [5498, link(5498), 3, 200, 0, 0],
        (0, 0),
        id="pearls, two sold before",
    ),
]


@pytest.mark.parametrize(("bags", "visit", "row", "gold"), VISITS)
def test_what_changed_in_the_bags(
    game: Game, bags: str, visit: str, row: list[Any], gold: tuple[int, int]
) -> None:
    game.do(f"{bags} {OPEN} game.run(5) {visit} game.run(5) {CLOSE}")
    [shop] = game.records("shop")
    assert shop["rows"] == [row]
    assert (shop["rise"], shop["fall"]) == gold
    assert shop["npc"] == 5134
    # the window closed after 10 or 11 seconds, and the last count came a second later
    assert shop["from"] == 1798300000 and shop["t"] - shop["from"] in (11, 12)


def test_a_visit_with_sales_a_buyback_and_new_goods(game: Game) -> None:
    game.do(f"""
        game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 20 }}, {{ 6209, 1 }}, {{ 2321, 5 }} }}
        game.merchant.goods = {{ {{ 2321, 10, 1 }}, {{ 2593, 1000, 5 }} }}
        {OPEN} game.run(1)
        game.sell(1, 1) game.sell(1, 3) game.run(1)
        game.buyBack(1, 3) game.sell(1, 2) game.run(1)
        game.restock(1, 1, 2, 2) game.run(1)
        game.restock(1, 2, 1, 3) game.run(1)
        {CLOSE}
    """)
    [shop] = game.fields("shop")
    assert sorted(shop["rows"]) == [
        [2321, THREAD, 3, 0, 10, 1],
        [2592, WOOL, -40, 33, 0, 0],
        [2593, link(2593), 10, 0, 1000, 5],
        [6209, link(6209), 0, 5000, 0, 0],
    ]
    assert (shop["rise"], shop["fall"]) == (660 + 5000 + 660, 5000 + 2000 + 30)


# --- when a record is written -------------------------------------------------------------------


@pytest.mark.parametrize("tells", ["interaction", "own", "both"])
def test_one_record_for_a_visit(game: Game, tells: str) -> None:
    game.do(f"game.tells = '{tells}' game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.sell(1, 1)")
    game.do(f"game.run(1) {CLOSE}")
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]


def test_goods_sold_out_of_the_backpack(game: Game) -> None:
    game.do(f"game.bags[0][1] = {{ 2592, 20 }} {OPEN} game.sell(0, 1) game.run(1) {CLOSE}")
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]


def test_goods_that_leave_the_bags_for_a_moment(game: Game) -> None:
    """A sword that is put on and taken off again has changed, too."""
    game.do("game.bags[1] = { { 6209, 1 }, { 2592, 20 } }")
    game.do(f"{OPEN} game.run(1) game.put(1, 1, nil) game.put(1, 1, {{ 6209, 1 }}) {CLOSE}")
    assert rows(game) == [[6209, link(6209), 0, 0, 0, 0]]


def test_no_record_when_no_goods_changed(game: Game) -> None:
    game.do(f"""
        game.bags[1] = {{ {{ 2592, 20 }}, {{ 7073, 5 }}, {{ 9809, 1, bound = true }} }}
        {OPEN} game.run(1) game.setGold(990000) -- a repair
        game.bags[1][1] = nil game.put(2, 4, {{ 2592, 20 }}) -- moved to another bag
        game.sell(1, 2) game.sell(1, 3) game.run(1) {CLOSE}
    """)
    assert game.fields() == []


def test_bags_that_change_elsewhere_are_no_visit(game: Game) -> None:
    game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.run(1) {CLOSE} game.put(1, 1, nil)")
    game.do("game.fire('MERCHANT_UPDATE') game.setGold(5) game.run(5)")
    assert game.fields("shop") == []


def test_the_last_goods_arrive_after_the_window_has_closed(game: Game) -> None:
    game.do(f"game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 20 }} }} {OPEN} game.run(1)")
    game.do("game.sell(1, 1) game.run(1) game.sell(1, 2) game.close('merchant') game.run(0.9)")
    assert game.fields("shop") == []
    game.do("game.run(0.2)")
    assert rows(game) == [[2592, WOOL, -40, 33, 0, 0]]
    game.do("game.run(5) game.put(1, 1, { 2592, 20 }) game.logout()")
    assert len(game.fields("shop")) == 1


def test_a_sale_that_comes_without_an_event_is_in_the_last_look(game: Game) -> None:
    game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.run(1) game.close('merchant')")
    game.do("game.bags[1][1] = nil game.player.gold = game.player.gold + 660")
    game.do("game.merchant.buyback = { { 2592, 20, 660 } } game.run(2)")
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]
    assert game.fields("shop")[0]["rise"] == 660


@pytest.mark.parametrize("kind", ["auction", "bank", "mail"])
def test_another_window_ends_the_visit(game: Game, kind: str) -> None:
    """The record comes before what is recorded there, with the bags of that moment."""
    game.do(f"""
        game.bags[1][1] = {{ 2592, 20 }}
        {OPEN} game.sell(1, 1) game.run(1) game.close("merchant") game.run(0.3)
        game.bags[1][2] = {{ 2592, 6 }} -- no event so far
        game.open("{kind}") game.put(1, 3, {{ 2592, 8 }}) game.run(5)
    """)
    assert rows(game) == [[2592, WOOL, -14, 33, 0, 0]]
    assert game.fields()[0]["k"] == "shop"


@pytest.mark.parametrize("kind", ["auction", "bank", "mail"])
def test_another_window_can_open_before_the_merchants_closes(game: Game, kind: str) -> None:
    """The client hides the merchant's window to make room for the new one."""
    game.do(f"""
        game.bags[1][1] = {{ 2592, 20 }}
        {OPEN} game.sell(1, 1) game.run(1)
        game.open("{kind}") game.close("merchant") game.put(1, 3, {{ 2592, 8 }}) game.run(5)
    """)
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]


def test_the_record_comes_before_the_first_letter() -> None:
    game = Game(SETUP + "mail.settings.readsEmpty = true")
    game.do(f"""
        mail.send({{ what = "expired", item = 2592, count = 4, goods = {{ {{ 2592, 4 }} }} }})
        CheckInbox() game.run(5)
        game.bags[1][1] = {{ 2592, 20 }}
        {OPEN} game.sell(1, 1) game.run(1) game.close("merchant") mail.open()
    """)
    assert [r["k"] for r in game.fields()] == ["shop", "letter"]


def test_the_next_merchant_begins_a_new_visit(game: Game) -> None:
    game.do(f"""
        game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 12 }} }}
        {OPEN} game.sell(1, 1) game.run(1) game.close("merchant") game.run(0.5)
        game.npc.guid = "Creature-0-4711-0-1-5135-000012AB"
        {OPEN} game.run(0.7) game.sell(1, 2) game.run(1) {CLOSE}
    """)
    first, second = game.records("shop")
    assert (first["npc"], first["from"], first["t"]) == (5134, 1798300000, 1798300001)
    assert first["rows"] == [[2592, WOOL, -20, 33, 0, 0]] and first["rise"] == 660
    assert (second["npc"], second["from"]) == (5135, 1798300001)
    assert second["rows"] == [[2592, WOOL, -12, 33, 0, 0]] and second["rise"] == 396


def test_every_visit_has_a_last_second_of_its_own(game: Game) -> None:
    game.do(f"""
        game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 12 }} }}
        {OPEN} game.sell(1, 1) game.run(1) game.close("merchant") game.run(0.4)
        {OPEN} game.run(0.2) game.close("merchant") -- a second after the first one had closed:
        game.run(0.5) game.bags[1][2] = nil game.run(2)
    """)
    assert [shop["rows"][0][2] for shop in game.fields("shop")] == [-20, -12]


@pytest.mark.parametrize("leave", ["game.reload()", "game.logout()", "game.travel(5)"])
def test_goods_that_came_after_the_closing_count_before_the_world_is_left(
    game: Game, leave: str
) -> None:
    game.do(f"game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 12 }} }} {OPEN} game.sell(1, 1)")
    game.do(f"game.run(1) game.sell(1, 2) game.close('merchant') game.run(0.5) {leave}")
    assert rows(game) == [[2592, WOOL, -32, 33, 0, 0]]
    [shop] = game.fields("shop")
    assert (shop["rise"], shop["fall"]) == (1056, 0)


@pytest.mark.parametrize("leave", ["game.reload()", "game.logout()", "game.travel(5)"])
@pytest.mark.parametrize("closing", ["", "game.close('merchant') game.run(0.5)"])
def test_leaving_the_world_writes_what_was_counted_last(
    game: Game, leave: str, closing: str
) -> None:
    """The bags can read empty by then: 20 of these units are still there."""
    game.do(f"game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 20 }} }} {OPEN} game.sell(1, 1)")
    game.do(f"game.run(1) {closing} {leave}")
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]
    assert [r["k"] for r in game.fields()] in (["shop"], ["shop", "end"])
    [shop] = game.fields("shop")
    assert (shop["rise"], shop["fall"]) == (660, 0)  # and not a million less


def test_a_client_that_only_says_that_the_player_quits() -> None:
    game = Game("game.dropEvent('PLAYER_LEAVING_WORLD')" + SETUP)
    game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.sell(1, 1) game.run(1) game.reload()")
    assert [r["k"] for r in game.fields()] == ["shop", "end"]
    assert game.errors == []


# --- prices -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("units", "paid", "price"),
    [(3, 576, 192), (3, 575, 192), (3, 574, 191), (2, 383, 192), (0, 383, 0)],
)
def test_the_price_is_what_the_merchant_paid(game: Game, units: int, paid: int, price: int) -> None:
    """The item data name another price for some goods [A19]."""
    game.do(f"game.bags[1][1] = {{ 9809, 3 }} {OPEN} game.run(1)")
    game.do(f"game.bags[1][1] = nil game.merchant.buyback = {{ {{ 9809, {units}, {paid} }} }}")
    game.do(f"game.setGold(1000000 + {paid}) game.fire('BAG_UPDATE_DELAYED') {CLOSE}")
    assert rows(game) == [[9809, link(9809), -3, price, 0, 0]]


def test_gold_that_goes_for_a_repair_between_two_sales(game: Game) -> None:
    game.do(f"game.bags[1] = {{ {{ 2592, 20 }}, {{ 2592, 20 }} }} {OPEN} game.sell(1, 1)")
    game.do("game.run(1) game.setGold(game.player.gold - 500) game.sell(1, 2) game.run(1)")
    game.do(CLOSE)
    [shop] = game.fields("shop")
    assert (shop["rise"], shop["fall"]) == (1320, 500)


def test_a_sale_that_has_not_loaded_is_read_again(game: Game) -> None:
    game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.sell(1, 1)")
    game.do("game.after(0.1, function() game.items[2592].loading = true end) game.run(1)")
    game.do("game.items[2592].loading = nil game.fire('MERCHANT_UPDATE')")
    game.do(f"game.merchant.buyback = {{}} {CLOSE}")
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]


@pytest.mark.parametrize("hides", ["price", "link"])
def test_a_price_stays_when_the_list_loads_again(game: Game, hides: str) -> None:
    """An entry can lack its link or its price for a moment [A26]."""
    game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.sell(1, 1) game.run(1)")
    game.do(f"game.merchant.buyback[1].hides = '{hides}' game.fire('MERCHANT_UPDATE') {CLOSE}")
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]


def test_goods_that_never_load_have_no_price(game: Game) -> None:
    game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.sell(1, 1)")
    game.do(f"game.run(0.1) game.items[2592].loading = true {CLOSE}")
    assert rows(game) == [[2592, WOOL, -20, 0, 0, 0]]


def test_goods_of_the_merchant_without_a_link_are_known_by_their_number(game: Game) -> None:
    game.do(f"game.merchant.goods = {{ {{ 2321, 10, 1, loading = true }} }} {OPEN}")
    game.do(f"game.restock(1, 1, 1, 4) game.run(1) {CLOSE}")
    assert rows(game) == [[2321, THREAD, 4, 0, 10, 1]]


def test_goods_of_the_merchant_can_have_a_bonus_id(game: Game) -> None:
    game.do("GetMerchantItemLink = function() return game.link(9809, 12728) end")
    game.do(f"game.merchant.goods = {{ {{ 9809, 700, 1 }} }} {OPEN}")
    game.do(f"game.bags[1][1] = {{ 9809, 1 }} game.put(1, 2, {{ 9809, 1, 12728 }}) {CLOSE}")
    assert rows(game) == [
        [9809, link(9809), 1, 0, 0, 0],
        [9809, link(9809, 12728), 1, 0, 700, 1],
    ]


@pytest.mark.parametrize(
    "missing",
    [
        "game.merchant.goods[1][2] = 0",  # what the client gives where it has nothing to say
        "game.merchant.goods[1][3] = 0",
        "ask(C_MerchantFrame, 'GetItemInfo', nil)",
        "ask(_G, 'GetMerchantItemID', game.secret) game.merchant.goods[1].loading = true",
    ],
)
def test_goods_without_a_price_the_tool_can_use(game: Game, missing: str) -> None:
    """Those behind them in the list still have theirs."""
    game.do(f"""
        local function ask(owner, name, answer) -- for the first goods
          local before = owner[name]
          owner[name] = function(i) if i == 1 then return answer end return before(i) end
        end
        game.merchant.goods = {{ {{ 858, 9, 1 }}, {{ 2321, 10, 1 }} }} {missing}
        {OPEN} game.put(1, 1, {{ 858, 2 }}) game.put(1, 2, {{ 2321, 4 }}) {CLOSE}
    """)
    assert rows(game) == [[858, link(858), 2, 0, 0, 0], [2321, THREAD, 4, 0, 10, 1]]


def test_goods_that_hide_whether_they_cost_something_else(game: Game) -> None:
    game.do(f"game.hide(false) game.merchant.goods = {{ {{ 2321, 10, 1 }} }} {OPEN}")
    game.do(f"game.put(1, 1, {{ 2321, 4 }}) {CLOSE}")
    assert rows(game) == [[2321, THREAD, 4, 0, 0, 0]]


@pytest.mark.parametrize("price", [0, 500])
def test_goods_for_another_currency_have_no_price(game: Game, price: int) -> None:
    game.do(f"game.merchant.goods = {{ {{ 2321, {price}, 5, tokens = 3 }} }} {OPEN}")
    game.do(f"game.restock(1, 1, 1, 2) game.run(1) {CLOSE}")
    assert rows(game) == [[2321, THREAD, 10, 0, 0, 0]]


def test_a_currency_the_merchant_sells_is_no_goods(game: Game) -> None:
    game.do("game.merchant.goods = { { nil, 5, 1, currency = 77 }, { 2321, 10, 1 } }")
    game.do(f"{OPEN} game.restock(1, 1, 2, 4) game.run(1) {CLOSE}")
    assert rows(game) == [[2321, THREAD, 4, 0, 10, 1]]


def test_prices_stay_until_the_visit_ends_and_no_longer(game: Game) -> None:
    game.do(
        f"game.bags[1][1] = {{ 2592, 20 }} game.merchant.goods = {{ {{ 2321, 10, 1 }} }} {OPEN}"
    )
    game.do("game.sell(1, 1) game.run(1) game.merchant.buyback, game.merchant.goods = {}, {}")
    game.do(f"game.put(1, 2, {{ 2321, 2 }}) {CLOSE}")
    assert sorted(rows(game)) == [[2321, THREAD, 2, 0, 10, 1], [2592, WOOL, -20, 33, 0, 0]]
    game.do(f"{OPEN} game.bags[1][2] = nil game.put(1, 1, {{ 2592, 1 }}) {CLOSE}")
    assert sorted(game.fields("shop")[1]["rows"]) == [
        [2321, THREAD, -2, 0, 0, 0],
        [2592, WOOL, 1, 0, 0, 0],
    ]


@pytest.mark.parametrize("wait", [0, 0.5, 1.5])
@pytest.mark.parametrize("early", ["", "game.window.merchant = true game.fire('MERCHANT_UPDATE')"])
def test_goods_have_the_price_of_the_merchant_of_the_visit(
    game: Game, wait: float, early: str
) -> None:
    """The last look can come when the next one has opened, or his goods are already there."""
    game.do(f"""
        game.merchant.goods = {{ {{ 2321, 10, 1 }} }} {OPEN}
        game.restock(1, 1, 1, 5) game.run(1) game.put(1, 2, {{ 5498, 3 }}) -- from a clam
        game.close("merchant") game.run({wait})
        game.npc.guid = "Creature-0-4711-0-1-5135-000012AB"
        game.merchant.goods = {{ {{ 2321, 9, 1 }}, {{ 5498, 500, 1 }} }} {early} {OPEN}
        game.run(1) {CLOSE}
    """)
    [shop] = game.fields("shop")
    assert (shop["npc"], shop["fall"]) == (5134, 50)
    assert shop["rows"] == [[2321, THREAD, 5, 0, 10, 1], [5498, link(5498), 3, 0, 0, 0]]


def test_a_sale_of_an_earlier_visit_can_be_bought_back(game: Game) -> None:
    """At the opening it is still in the list, at the next event no more."""
    game.do(f"game.merchant.buyback = {{ {{ 6209, 1, 5000 }} }} {OPEN} game.buyBack(1, 1)")
    game.do(f"game.run(1) {CLOSE}")
    assert rows(game) == [[6209, link(6209), 1, 5000, 0, 0]]


# --- which goods are the same -------------------------------------------------------------------


def test_other_bonus_ids_are_another_item(game: Game) -> None:
    game.do(f"""
        game.bags[1] = {{ {{ 9809, 1, 12728, " of the Bear" }}, {{ 9809, 1, 12729, " of the Owl" }},
          {{ 9809, 1 }} }}
        {OPEN} game.sell(1, 1) game.run(1) game.items[9809].price = 500 game.sell(1, 3) game.run(1)
        {CLOSE}
    """)
    assert rows(game) == [
        [9809, link(9809, 12728), -1, 413, 0, 0],
        [9809, link(9809), -1, 500, 0, 0],
    ]


def test_the_rest_of_a_link_does_not_make_another_item(game: Game) -> None:
    """A link holds the level of the player, who may reach the next one during a visit."""
    game.do(f"""
        game.bags[1] = {{ {{ 9809, 1, 12728 }}, {{ 2592, 20 }} }}
        {OPEN} game.run(1)
        local link = game.link
        game.link = function(...) return (link(...):gsub(":29:", ":30:")) end
        game.sell(1, 2) game.run(1) game.buyBack(1, 2) game.run(1)
        {CLOSE}
    """)
    assert rows(game) == [[2592, WOOL, 0, 33, 0, 0]]


def test_bound_and_grey_goods_are_left_out(game: Game) -> None:
    game.do(f"""
        game.bags[1] = {{ {{ 9809, 1, bound = true }}, {{ 7073, 5 }}, {{ 9809, 2 }} }} {OPEN}
        game.sell(1, 1) game.sell(1, 2) game.sell(1, 3) game.run(1) {CLOSE}
    """)
    assert rows(game) == [[9809, link(9809), -2, 413, 0, 0]]


@pytest.mark.parametrize("then", ["", "game.sell(1, 1) game.run(1)"])
def test_grey_goods_that_load_late_are_left_out(game: Game, then: str) -> None:
    """They are in the first count and not in the last one, sold or not."""
    game.do(f"game.items[7073].loading = true game.bags[1][1] = {{ 7073, 5 }} {OPEN}")
    game.do("game.run(1) game.items[7073].loading = nil game.put(1, 2, { 2592, 1 })")
    game.do(f"{then} {CLOSE}")
    assert rows(game) == [[2592, WOOL, 1, 0, 0, 0]]


# --- what else goes on --------------------------------------------------------------------------


def test_crafts_and_letters_go_on_during_a_visit(game: Game) -> None:
    """The first craft ends in the second in which the window opens, but before it does. Only the
    numbers of the records can tell that it does not belong to the visit."""
    game.do(f"""
        game.recipes[3275] = {{ name = "Linen Bandage", ability = 7, item = 858, makes = 1,
          slots = {{ {{ 1, 2, {{ 2592 }} }} }} }}
        game.bags[1][1] = {{ 2592, 7 }}
        game.craft(3275) game.put(1, 1, {{ 2592, 5 }}) game.run(0.2)
        {OPEN} game.craft(3275) game.made(858, 1) game.put(1, 1, {{ 2592, 3 }})
        mail.send({{ what = "expired", item = 2592, count = 4 }}) CheckInbox() game.run(2)
        {CLOSE}
    """)
    kinds = [r["k"] for r in game.records()]
    assert kinds == ["recipe", "cast", "cast", "made", "letter", "shop"]
    before, during, shop = game.records("cast", "shop")
    assert before["t"] == shop["from"] and before["n"] == shop["after"] < during["n"] < shop["n"]


def test_the_counts_wait_until_the_client_has_the_bags(game: Game) -> None:
    """Bags without a single slot have not loaded; they are not empty."""
    game.do(f"""
        local slots, none = game.slots, {{ [0] = 0, 0, 0, 0, 0, 0, 0 }}
        game.bags[1][1], game.slots = {{ 2592, 20 }}, none
        {OPEN} game.run(1) game.slots = slots game.fire("BAG_UPDATE_DELAYED")
        game.sell(1, 1) game.run(1) game.slots = none {CLOSE}
    """)
    assert rows(game) == [[2592, WOOL, -20, 33, 0, 0]]


def test_a_hidden_value_counts_as_missing(game: Game) -> None:
    game.do(f"""
        game.npc.guid = game.secret
        game.merchant.goods = {{ {{ 2321, game.secret, 1 }}, {{ 858, 9, game.secret }} }}
        game.bags[1] = {{ {{ 2592, 20, hidden = "hyperlink" }}, {{ 6209, 1, hidden = "itemID" }},
          {{ 9809, 7, hidden = "stackCount" }}, {{ 5498, 2, hidden = "quality" }} }}
        {OPEN} game.sell(1, 1) game.sell(1, 2) game.sell(1, 4) game.run(1)
        game.put(1, 5, {{ 2321, 1 }}) game.put(1, 6, {{ 858, 1 }}) {CLOSE}
    """)
    [shop] = game.fields("shop")
    assert "npc" not in shop
    assert sorted(shop["rows"], key=str) == [
        [2321, THREAD, 1, 0, 0, 0],
        [2592, None, -20, 33, 0, 0],
        [5498, link(5498), -2, 200, 0, 0],
        [858, link(858), 1, 0, 0, 0],
        [None, link(6209), -1, 5000, 0, 0],
    ]


@pytest.mark.parametrize("place", [3, 4])
def test_a_sale_with_a_hidden_price_or_number(game: Game, place: int) -> None:
    """It costs this price and no other."""
    game.do(f"""
        local read = GetBuybackItemInfo
        GetBuybackItemInfo = function(i)
          local out = {{ read(i) }}
          if i == 1 then out[{place}] = game.secret end
          return unpack(out, 1, 7)
        end
        game.bags[1] = {{ {{ 9809, 1 }}, {{ 2592, 20 }} }}
        {OPEN} game.sell(1, 1) game.sell(1, 2) game.run(1) {CLOSE}
    """)
    assert rows(game) == [[9809, link(9809), -1, 0, 0, 0], [2592, WOOL, -20, 33, 0, 0]]


@pytest.mark.parametrize("length", ["nil", "game.secret"])
def test_two_lists_without_a_length(game: Game, length: str) -> None:
    game.do(f"GetNumBuybackItems = function() return {length} end")
    game.do(f"GetMerchantNumItems = GetNumBuybackItems game.bags[1][1] = {{ 2592, 20 }} {OPEN}")
    game.do(f"game.sell(1, 1) game.run(1) {CLOSE}")
    assert rows(game) == [[2592, WOOL, -20, 0, 0, 0]]


@pytest.mark.parametrize("dropped", ["C_MerchantFrame", "GetNumBuybackItems", "GetBuybackItemLink"])
def test_a_function_a_patch_has_dropped_costs_only_the_prices(dropped: str) -> None:
    game = Game(SETUP + f"{dropped} = nil")
    game.do("game.merchant.goods = { { 2321, 10, 1 } }")
    for _ in range(2):
        game.do(f"game.bags[1][1] = {{ 2592, 20 }} {OPEN} game.sell(1, 1) game.run(1) {CLOSE}")
    assert [[row[2] for row in shop["rows"]] for shop in game.fields("shop")] == [[-20], [-20]]
    assert game.fields("error") and game.errors == []
