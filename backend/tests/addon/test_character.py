"""What a character holds: gold, bags, bank and letters (spec 12 section 8)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.addon.game import Game, link

ME = "Player-4711-0ABCDEF1"
START = 1798300000
SETUP = """
game.item(2592, "Wool Cloth", 33)
game.item(4306, "Silk Cloth", 150)
game.item(7073, "Broken Fang", 6, Enum.ItemQuality.Poor)
game.item(9809, "Old Cloak", 413)
mail.settings.pause = 0
"""
WOOL = link(2592)
SILK = link(4306)
CLOAK = link(9809)
BEAR = link(9809, 12728)


@pytest.fixture
def game() -> Iterator[Game]:
    game = Game(SETUP)
    yield game
    assert game.errors == [] and game.fields("error") == []


def held(game: Game, part: str) -> Any:
    """One part of what the character holds, None when it was never seen."""
    return game.holds()[ME].get(part)


# --- gold ---------------------------------------------------------------------------------------


def test_gold_is_read_when_it_changes(game: Game) -> None:
    game.do("game.run(100) game.setGold(777) game.run(100)")
    assert held(game, "gold") == {"t": START + 100, "gold": 777}


def test_gold_is_read_two_seconds_after_the_world_opened(game: Game) -> None:
    """No event tells it at a login, and at once the client may not know it yet."""
    game.do("game.run(50)")
    assert held(game, "gold") == {"t": START + 2, "gold": 1_000_000}


def test_nothing_is_read_before_that(game: Game) -> None:
    game.do("game.run(1.9)")
    assert game.holds()[ME] == {}


def test_hidden_gold_changes_nothing(game: Game) -> None:
    game.do("game.setGold(777) game.run(5) game.setGold(game.secret) game.run(5)")
    assert held(game, "gold") == {"t": START + 2, "gold": 777}


# --- bags ---------------------------------------------------------------------------------------


def test_equal_goods_are_added_up_and_bound_and_grey_ones_left_out(game: Game) -> None:
    game.do("""
        game.bags[0] = { { 2592, 20 }, { 9809, 1 } }
        game.bags[1] = { { 9809, 1, 12728, " of the Bear" }, { 7073, 5 } }
        game.bags[2] = { { 9809, 1, bound = true } }
        game.bags[5] = { [28] = { 2592, 13 } } -- the last place of the reagent bag
        game.run(50) game.put(4, 16, { 2592, 7 }) game.run(50)
    """)
    assert held(game, "bags") == {
        "t": START + 50,
        "rows": [[2592, WOOL, 40], [9809, CLOAK, 1], [9809, BEAR, 1]],
    }


def test_empty_bags_are_a_state_too(game: Game) -> None:
    game.do("game.put(1, 1, { 2592, 20 }) game.run(9) game.put(1, 1, nil)")
    assert held(game, "bags") == {"t": START + 9, "rows": []}


def test_bags_the_client_has_not_loaded_are_not_empty(game: Game) -> None:
    game.do("game.put(1, 1, { 2592, 20 }) game.run(9)")
    game.do("game.slots = { [0] = 0, 0, 0, 0, 0, 0 } game.fire('BAG_UPDATE_DELAYED')")
    assert held(game, "bags") == {"t": START + 2, "rows": [[2592, WOOL, 20]]}


def test_grey_goods_that_load_late_are_left_out_two_seconds_after_the_login(game: Game) -> None:
    game.do("game.items[7073].loading = true game.put(1, 1, { 7073, 5 })")
    game.do("game.run(1) game.items[7073].loading = nil game.run(2)")
    assert held(game, "bags") == {"t": START + 2, "rows": []}


@pytest.mark.parametrize("size", ["nil", "game.secret"])
def test_a_bag_without_a_size_costs_only_its_own_goods(game: Game, size: str) -> None:
    game.do(
        f"game.slots[1] = {size} game.bags[1][1] = {{ 9809, 1 }} game.put(2, 1, {{ 2592, 20 }})"
    )
    assert held(game, "bags")["rows"] == [[2592, WOOL, 20]]


@pytest.mark.parametrize(
    ("one", "other", "units"),
    [
        ("2:12728:40", "2:12728:41", [1, 1]),
        ("1:12728:1:28:4512", "1:12728:2:28:4512:9:30", [2]),  # what follows, a level for example
    ],
)
def test_goods_are_the_same_when_all_bonus_ids_are(
    game: Game, one: str, other: str, units: list[int]
) -> None:
    game.do(f"game.bags[2][1] = {{ 9809, 1, '{one}' }} game.put(2, 2, {{ 9809, 1, '{other}' }})")
    assert [row[2] for row in held(game, "bags")["rows"]] == units


def test_goods_with_something_hidden_or_no_units(game: Game) -> None:
    game.do("""
        game.bags[1] = { { 2592, 20, hidden = "hyperlink" }, { 9809, 1, hidden = "itemID" },
          { 4306, 7, hidden = "stackCount" }, { 4306, 2, hidden = "isBound" }, { 4306, 0 },
          { 9809, 0, 12728 }, { 7073, 5, hidden = "itemID" } }
        game.fire("BAG_UPDATE_DELAYED")
    """)
    assert held(game, "bags")["rows"] == [
        [2592, None, 20],
        [None, CLOAK, 1],
        [4306, SILK, 2],
        [None, link(7073), 5],
    ]


@pytest.mark.parametrize(
    ("hidden", "row"),
    [
        ("Enum.ItemQuality.Poor", [7073, link(7073), 5]),
        ("game.link(2592)", [2592, None, 5]),
    ],
)
def test_a_hidden_quality_or_link_is_not_used(game: Game, hidden: str, row: list[Any]) -> None:
    game.do(f"game.hide({hidden}) game.put(1, 1, {{ {row[0]}, 5 }})")
    assert held(game, "bags")["rows"] == [row]


# --- bank ---------------------------------------------------------------------------------------


def test_the_bank_is_read_while_it_is_open(game: Game) -> None:
    game.do("""
        game.slots[7] = 16
        game.bags[6] = { { 2592, 20 }, { 7073, 1 }, { 9809, 1, bound = true } }
        game.run(20) game.open("bank") game.run(5)
        game.put(7, 16, { 2592, 5 }) game.run(5) game.close("bank")
        game.bags[6] = {} game.fire("BAG_UPDATE_DELAYED") game.run(5) game.put(1, 1, { 4306, 1 })
    """)
    assert held(game, "bank") == {"t": START + 25, "rows": [[2592, WOOL, 25]]}


def test_goods_in_the_bank_can_load_a_moment_late(game: Game) -> None:
    game.do("""
        game.items[7073].loading = true
        game.bags[6] = { { 7073, 5 }, { 2592, 20 } }
        game.open("bank") game.run(0.5) game.items[7073].loading = nil game.run(5)
    """)
    assert held(game, "bank") == {"t": START + 1, "rows": [[2592, WOOL, 20]]}


def test_a_bank_that_was_open_for_a_moment_is_not_empty(game: Game) -> None:
    """It can read empty before it has loaded, and after the closing it does."""
    game.do("game.open('bank') game.run(0.3) game.bags[6] = { { 2592, 20 } } game.run(0.2)")
    game.do("game.close('bank') game.run(5)")
    assert held(game, "bank") is None


def test_the_bank_has_nine_tabs_and_the_reagent_bag_is_none_of_them(game: Game) -> None:
    game.do("for bag = 5, 14 do game.slots[bag] = 28 game.bags[bag] = { [28] = { 2592, bag } } end")
    game.do("game.open('bank') game.run(5)")
    states = game.holds()[ME]
    assert states["bank"]["rows"] == [[2592, WOOL, sum(range(6, 15))]]
    assert states["bags"]["rows"] == [[2592, WOOL, 5]]


def test_where_only_the_bank_of_the_account_opens_nothing_is_known(game: Game) -> None:
    game.do("game.bags[6] = { { 2592, 20 } } game.open('bank') game.run(5) game.close('bank')")
    game.do("game.run(5) game.bankType = Enum.BankType.Account game.open('bank') game.run(5)")
    game.do("game.fire('BAG_UPDATE_DELAYED') game.close('bank')")
    assert held(game, "bank") == {"t": START + 1, "rows": [[2592, WOOL, 20]]}


def test_a_bank_that_was_never_opened_is_not_empty(game: Game) -> None:
    game.do("game.bags[6] = { { 2592, 20 } } game.put(1, 1, { 2592, 20 }) game.run(50)")
    assert held(game, "bank") is None


# --- outside of the world -----------------------------------------------------------------------


@pytest.mark.parametrize("leave", ["game.logout() game.run(60) game.start()", "game.travel(30)"])
def test_what_was_seen_last_in_play_is_what_is_saved(game: Game, leave: str) -> None:
    """Bags and gold read empty from the moment the character leaves the world [A20]."""
    game.do("game.put(1, 1, { 2592, 20 }) game.bags[6] = { { 2592, 3 } } game.open('bank')")
    game.do(f"game.run(1) game.setGold(777) game.run(5) {leave}")
    assert game.holds()[ME] == {
        "gold": {"t": START + 2, "gold": 777},
        "bags": {"t": START + 2, "rows": [[2592, WOOL, 20]]},
        "bank": {"t": START + 1, "rows": [[2592, WOOL, 3]]},
    }


def test_a_look_that_falls_into_the_next_loading_screen_is_dropped(game: Game) -> None:
    game.do("game.put(1, 1, { 2592, 20 }) game.setGold(777) game.run(1) game.travel(5)")
    states = game.holds()[ME]
    assert states["gold"] == {"t": START, "gold": 777}
    assert states["bags"] == {"t": START, "rows": [[2592, WOOL, 20]]}


def test_two_characters(game: Game) -> None:
    game.do("game.put(1, 1, { 2592, 20 }) game.setGold(777) game.run(5) game.logout()")
    game.do("game.run(60) game.player.guid, game.player.gold = 'Player-4711-0B', 5")
    game.do("game.bags[1] = { { 4306, 3 } } game.start() game.run(5)")
    states = game.holds()
    assert states[ME] == {
        "gold": {"t": START + 2, "gold": 777},
        "bags": {"t": START + 2, "rows": [[2592, WOOL, 20]]},
    }
    assert states["Player-4711-0B"] == {
        "gold": {"t": START + 67, "gold": 5},
        "bags": {"t": START + 67, "rows": [[4306, SILK, 3]]},
    }


# --- letters ------------------------------------------------------------------------------------

LETTERS = """
mail.send({ what = "expired", item = 2592, count = 12, goods = { { 2592, 12 } } })
mail.send({ type = "seller", what = "sold", item = 4306, count = 2, bid = 4000, buyout = 2,
  dep = 60, cut = 200, gold = 3860 })
mail.send({ what = "outbid", item = 4306, gold = 5000 })
mail.send({ type = "seller_temp_invoice", item = 4306, count = 1, bid = 2000, buyout = 1,
  dep = 30, cut = 100 })
mail.send({ subject = "Hello", sender = "Fremder Spieler", canReply = true, gold = 700,
  goods = { { 2592, 8 }, { 9809, 1, 12728, " of the Bear" }, { 4306, 5 } } })
mail.send({ subject = "Pay first", sender = "Fremder Spieler", canReply = true, payment = 900,
  goods = { { 4306, 2 } } })
"""
HELD = [[2592, WOOL, 20], [4306, SILK, 5], [9809, BEAR, 1]]  # without what is not paid for yet


def test_the_goods_of_all_letters_and_the_money_of_the_auction_house(game: Game) -> None:
    game.do(f"{LETTERS} game.run(100) mail.open() game.run(9) mail.close() game.run(9)")
    mail = held(game, "mail")
    assert START + 100 <= mail.pop("t") <= START + 102
    assert sorted(mail.pop("rows"), key=str) == HELD
    assert mail == {"gold": 8860, "more": 0}
    assert b"Fremder" not in game.saved and b"Hello" not in game.saved


def test_what_is_taken_out_of_the_letters_is_gone(game: Game) -> None:
    """The "open all" addon leaves the letters of players alone."""
    game.do(f"{LETTERS} mail.open() game.run(9) mail.openAll(0.4, game.now + 30, 0) game.run(30)")
    mail = held(game, "mail")
    assert sorted(mail["rows"], key=str) == [[2592, WOOL, 8], [4306, SILK, 5], [9809, BEAR, 1]]
    assert (mail["gold"], mail["more"]) == (0, 0)


def test_letters_that_do_not_fit_into_the_list_are_counted(game: Game) -> None:
    game.do("""
        mail.settings.listed, mail.settings.pause = 50, 60
        for i = 1, 53 do mail.send({ what = "expired", item = 2592, goods = { { 2592, 1 } } }) end
        mail.open() game.run(5)
    """)
    mail = held(game, "mail")
    assert (mail["rows"], mail["more"]) == ([[2592, WOOL, 50]], 3)


def test_an_open_mailbox_can_be_empty(game: Game) -> None:
    game.do(f"{LETTERS} mail.open() game.run(9) mail.close() game.run(60) mail.box = {{}}")
    game.do("game.logout() game.start() mail.open() game.run(9) mail.close()")
    mail = held(game, "mail")
    assert START + 69 <= mail.pop("t") <= START + 71
    assert mail == {"rows": [], "gold": 0, "more": 0}


def test_the_last_letter_that_is_taken_leaves_it_empty_at_once(game: Game) -> None:
    game.do("mail.send({ what = 'expired', item = 2592, goods = { { 2592, 1 } } }) mail.open()")
    game.do("game.run(5) TakeInboxItem(1, 1) game.run(0.9) mail.close() game.run(5)")
    assert held(game, "mail")["rows"] == []


@pytest.mark.parametrize(
    "visit",
    [
        "game.fire('MAIL_INBOX_UPDATE')",  # it is closed
        "mail.open() mail.close()",  # before the next list has come
        "mail.settings.pause = 99 mail.open()",  # the client may not ask for one yet
        "mail.open() game.run(9) mail.show({}) mail.close()",  # emptied before it says it closes
    ],
)
def test_an_empty_list_that_says_nothing(game: Game, visit: str) -> None:
    """The client can drop its list when the mailbox closes [A25]."""
    game.do(f"mail.settings.readsEmpty, mail.settings.dropsList = true, true {LETTERS}")
    game.do(f"mail.open() game.run(9) mail.close() game.run(9) {visit} game.run(9)")
    mail = held(game, "mail")
    assert sorted(mail["rows"], key=str) == HELD and mail["gold"] == 8860


def test_a_list_that_comes_while_the_mailbox_is_closed(game: Game) -> None:
    game.do(f"{LETTERS} CheckInbox() game.run(9)")
    assert sorted(held(game, "mail")["rows"], key=str) == HELD


@pytest.mark.parametrize(
    ("numbers", "rows", "more"),
    [
        ("count(), 0", 3, 0),
        ("(count())", 3, 0),
        ("count(), game.secret", 3, 0),
        ("game.secret, 6", 0, 6),  # then nothing is known but that there are letters
    ],
)
def test_what_the_client_says_of_the_number_of_letters(
    game: Game, numbers: str, rows: int, more: int
) -> None:
    game.do(f"local count = GetInboxNumItems GetInboxNumItems = function() return {numbers} end")
    game.do(f"{LETTERS} mail.open() game.run(9)")
    mail = held(game, "mail")
    assert (len(mail["rows"]), mail["more"]) == (rows, more)


@pytest.mark.parametrize(("place", "silk", "gold"), [(5, 5, 0), (6, 7, 8860)])
def test_letters_that_hide_their_money_or_their_payment(
    game: Game, place: int, silk: int, gold: int
) -> None:
    """A payment nobody can see counts as none."""
    game.do(f"""
        local read = GetInboxHeaderInfo
        GetInboxHeaderInfo = function(i)
          local out = {{ read(i) }}
          out[{place}] = game.secret
          return unpack(out, 1, 12)
        end
        {LETTERS} mail.open() game.run(9)
    """)
    mail = held(game, "mail")
    assert sorted(mail["rows"], key=str) == [HELD[0], [4306, SILK, silk], HELD[2]]
    assert mail["gold"] == gold


def test_letters_that_have_not_loaded(game: Game) -> None:
    """Goods count without their link; money only counts once the letter is known to be ours."""
    game.do("""
        mail.send({ what = "expired", item = 2592, goods = { { 2592, 12 } }, gold = 30, late = 99 })
        mail.send({ subject = "", sender = "Fremder Spieler", goods = { { 4306, 5 } }, late = 99,
          canReply = true, gold = 700 })
        mail.open() game.run(5)
    """)
    mail = held(game, "mail")
    assert sorted(mail["rows"]) == [[2592, None, 12], [4306, None, 5]]
    assert mail["gold"] == 0


def test_a_currency_in_a_letter_is_no_goods(game: Game) -> None:
    game.do("""
        mail.send({ subject = "Your reward", goods = { { 77, 5, currency = true }, { 2592, 1 } } })
        mail.open() game.run(5)
    """)
    assert held(game, "mail")["rows"] == [[2592, WOOL, 1]]
